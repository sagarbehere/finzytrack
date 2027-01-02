"""Every producer passes one property test (A-transactions B.2.4; owner, 2026-12-12: "Yes, fold the shared producer
test into TS2"; S0309, S0330; ARCHITECTURE.md §8.1's "D1 corpus + Hypothesis property tests" row, from the contract's
test producer to every real one).

One Hypothesis test runs over every producer registered in `ledger_engine.ledger.preview.PRODUCERS`, each with its own
generator of requests (`GENERATORS`); a registered producer with no generator fails, so each new producer adds its
generator in its own slice (lane/accounts' `account.edit` added its own when it merged `next`, BL-0620; S2000's
`balance.add` its own; S2006's `balance.edit` and `balance.delete` theirs, each on a check `balance.add` saved first;
S1538's `import.commit` its own).

**The ledgers** are generated here from blocks whose exact place the generator records (it never asks the code under
test where an entry is): a root file with the options, the opens and an optional `include`, and an optional second
file with an optional Fava `insert-entry` option; each `open` with up to two metadata lines (text, a bank id, a
number), recorded as an `open` block for `account.edit`; each file LF or CRLF, with or without a final newline;
transactions with or without a payee (quotes, backslashes and non-ASCII among them), a narration over two lines,
tags, links, a comment on the first line, a line of tags of its own, typed metadata, comment lines, postings with an
amount left out, a total cost with a date and a label and a total price (`{{...}} @@`), a price per unit (`@`),
posting metadata, inline comments; column-0 comments, org headings and blank lines between them; an optional
`pushtag` and an optional `pushmeta` region (the D1 corpus's shapes among them, B.2.4; S0330 round 1, V7).
`txn.batch`'s requests also edit those postings (S1010, TS3: `posting_ops`): account, units, commodity, cost, price,
an amount left out, a posting removed and one added; and delete other generated transactions, or add one by the
builder (S1011, TS4: `added`).

**Two tiers** (as `test_write_sequence_model.py`'s): 40 examples per producer at every push and in T1;
`FT_PRODUCERS_PROPERTY=deep` runs 400 per producer (about 3 s each) for T2 and the owner's long runs.

**The properties**, per generated ledger and request, on the plan `contract.prepare` accepts (the save writes exactly
its texts):
1. Beancount parses every changed file with no parser error (the generated ledgers have none);
2. only the targeted entries' bytes change: for an insert, the old text is the new text with one inserted run, at a
   point inside no entry's text; for a replace, every byte outside the generator's own record of each target's lines
   is the old byte (the replaced runs are the plan's own texts); for an undo, the bytes before the undone change;
3. applying the plan, then undoing it through `data.undo` (its trail record built as the save records it), gives the
   original bytes exactly; for `data.undo` itself, its result is the bytes before the change it undoes;
4. the prepared texts are the plan's bytes (`source_edit.apply_edits`), and each changed file's parse holds exactly
   the old entries' keys less the intent's replaced and removed ones, plus its new and inserted ones.
"""

from __future__ import annotations

import dataclasses
import datetime
import difflib
import os
import tempfile
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

import pytest
from beancount.core import data as bdata
from beancount.parser import parser
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from ledger_engine.kernel import values
from ledger_engine.ledger import contract, preview
from ledger_engine.ledger.core import (
    account_edit,
    balance_add,
    balance_edit,
    entry_keys,
    import_commit,
    text_rules,
    txn_add,
    txn_batch,
    undo,
)
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger.lookup import Mirror, mirror_of
from tests.ledger.producers_property_support import record

pytestmark = [pytest.mark.inv("INV-01"), pytest.mark.inv("INV-22")]

ACCOUNTS = ("Assets:Cash", "Assets:Bank:Checking", "Expenses:Food", "Expenses:Coffee", "Liabilities:Card")
PAYEES = ("Shop", "Café Zürich", "日本の店", 'Say "hi" \\ there', "")
TAGS = ("food", "trip", "work", "x-1")
LINKS = ("r1", "inv/2")
BROKER = "Assets:Broker"
"""Opened with no currency: it holds the costs' and prices' commodities."""
EXAMPLES = 400 if os.environ.get("FT_PRODUCERS_PROPERTY") == "deep" else 40
OPEN_META = (("memo", '"m"'), (account_edit.BANK_IDS, '"AB1 CD2"'), ("rate", "4.50"))
"""An `open`'s generated metadata lines: a text, a bank-id set and a number."""
OPTION = '2000-01-01 custom "fava-option" "insert-entry" "Expenses:Food"'
ROOT = "main.beancount"
MORE = "more.beancount"


@dataclasses.dataclass
class Block:
    """A generated transaction: its file, its characters in the final text, its narration (unique) and what it
    holds."""

    name: str
    start: int
    end: int
    narration: str
    tags: tuple[str, ...]  # on the first line (a line of tags of its own holds `cont`, never removed here)
    links: tuple[str, ...]
    keys: tuple[str, ...]
    pushed: bool
    shape: str = "plain"  # the first posting: `plain`, `cost` (`{{...}} @@`) or `price` (`@`); S1010


@dataclasses.dataclass
class Gen:
    texts: dict[str, str]
    blocks: list[Block]
    opens: list[Block]
    """Each account's `open` in the root file (`narration` holds the account's name, `keys` its metadata keys)."""


def q(text: str) -> str:
    return text_rules.quoted(text)


@st.composite
def txn_lines(
    draw: st.DrawFn, narration: str, indent: str
) -> tuple[list[str], tuple[str, ...], tuple[str, ...], tuple[str, ...], str]:
    date = datetime.date(2024, 1, 1) + datetime.timedelta(days=draw(st.integers(0, 300)))
    flag = draw(st.sampled_from(["*", "!", "txn"]))
    head = [date.isoformat(), flag]
    if draw(st.booleans()):
        head.append(q(draw(st.sampled_from(PAYEES))))
    two_lines = draw(st.booleans())
    head.append(q(f"{narration}\n  more") if two_lines else q(narration))
    tags = tuple(sorted(draw(st.sets(st.sampled_from([t for t in TAGS if t != "trip"]), max_size=2))))
    links = tuple(sorted(draw(st.sets(st.sampled_from(LINKS), max_size=1))))
    head += [f"#{t}" for t in tags] + [f"^{link}" for link in links]
    line = " ".join(head) + (" ; about it" if draw(st.booleans()) else "")
    lines = line.split("\n")
    if draw(st.booleans()):
        lines.append(f"{indent}#cont")
    keys: list[str] = []
    for key, value in draw(
        st.lists(st.sampled_from([("memo", q("m")), ("amt", "4.50"), ("due", "2024-03-01")]), max_size=2, unique=True)
    ):
        lines.append(f"{indent}{key}: {value}")
        keys.append(key)
    if draw(st.booleans()):
        lines.append(f"{indent}; a comment line")
    first, second = draw(st.lists(st.sampled_from(ACCOUNTS), min_size=2, max_size=2, unique=True))
    amount = f"{draw(st.integers(1, 999))}.{draw(st.integers(0, 99)):02d}"
    shape = draw(st.sampled_from(["plain", "cost", "price"]))
    if shape == "cost":
        first = f'{BROKER}  10 HOO {{{{{amount} USD, 2024-01-02, "lot"}}}} @@ 101 USD'
    elif shape == "price":
        first = f"{BROKER}  5 EUR @ 1.10 USD"
    else:
        first = f"{first}  -{amount} USD"
    if shape != "plain":
        second = "Assets:Cash"  # its amount left out: Beancount fills the cost or the price in
    lines.append(f"{indent}{first}" + (" ; inline" if draw(st.booleans()) else ""))
    if draw(st.booleans()):
        lines.append(f'{indent}{indent}pm: "p"')
    lines.append(f"{indent}{second}" + ("" if shape != "plain" or draw(st.booleans()) else f"  {amount} USD"))
    return lines, tags, links, tuple(keys), shape


@st.composite
def ledgers(draw: st.DrawFn) -> Gen:
    two = draw(st.booleans())
    names = [ROOT, MORE] if two else [ROOT]
    texts: dict[str, str] = {}
    blocks: list[Block] = []
    opens: list[Block] = []
    count = 0
    for name in names:
        nl = draw(st.sampled_from(["\n", "\r\n"]))
        parts: list[str] = []
        offset = 0

        def put(line: str) -> int:
            nonlocal offset
            at = offset
            parts.append(line + nl)  # noqa: B023 (each file's own list, used before the next file starts)
            offset += len(line) + len(nl)  # noqa: B023
            return at

        if name == ROOT:
            put('option "operating_currency" "USD"')
            for a in (*ACCOUNTS, BROKER):
                start = offset
                put(f"2020-01-01 open {a}" + ("" if a == BROKER else " USD"))
                open_keys: list[str] = []
                for key, value in draw(st.lists(st.sampled_from(OPEN_META), max_size=2, unique=True)):
                    put(f"  {key}: {value}")
                    open_keys.append(key)
                opens.append(Block(name, start, offset, a, (), (), tuple(open_keys), pushed=False))
            if two:
                put(f'include "{MORE}"')
        elif draw(st.booleans()):
            put(OPTION)
        pushing = pushing_meta = False
        for _ in range(draw(st.integers(1, 4))):
            sep = draw(st.sampled_from(["blank", "comment", "heading", "push", "pushmeta", "none"]))
            if sep == "blank":
                put("")
            elif sep == "comment":
                put("; a column-0 comment")
            elif sep == "heading":
                put("* Heading")
            elif sep == "push" and not pushing:
                put("pushtag #trip")
                pushing = True
            elif sep == "pushmeta" and not pushing_meta:
                put('pushmeta src: "bank"')
                pushing_meta = True
            else:
                put("")
            indent = draw(st.sampled_from(["  ", "\t", "    "]))
            narration = f"t{count}"
            count += 1
            lines, tags, links, keys, shape = draw(txn_lines(narration, indent))
            start = offset
            for line in lines:
                put(line)
            blocks.append(Block(name, start, offset, narration, tags, links, keys, pushing, shape))
        if pushing:
            put("poptag #trip")
        if pushing_meta:
            put("popmeta src:")
        text = "".join(parts)
        if not draw(st.booleans()):
            text = text.removesuffix(nl)
            for b in (*blocks, *opens):
                if b.name == name:
                    b.end = min(b.end, len(text))
        texts[name] = text
    return Gen(texts, blocks, opens)


@dataclasses.dataclass
class World:
    """A generated ledger on disk (a fresh temporary folder per example)."""

    folder: Path
    gen: Gen

    @property
    def root(self) -> str:
        return str(self.folder / ROOT)

    def path(self, name: str) -> str:
        return str(self.folder / name)

    def files(self) -> dict[str, bytes]:
        out = {self.path(n): t.encode() for n, t in self.gen.texts.items()}
        return {self.root: out.pop(self.root), **out}


# ---- the generators, one per producer -------------------------------------------------------------------------------

type Made = tuple[sd.Produced | se.Refusal, str]
"""What a generator's run gives: the producer's answer, and the kind of change (`insert`, `replace` or `undo`)."""


def gen_add(draw: st.DrawFn, w: World, files: dict[str, bytes]) -> Made:
    date = datetime.date(2024, 1, 1) + datetime.timedelta(days=draw(st.integers(0, 400)))
    first, second = draw(st.lists(st.sampled_from(ACCOUNTS), min_size=2, max_size=2, unique=True))
    request = {
        "date": date.isoformat(),
        "flag": draw(st.sampled_from(["*", "!"])),
        "payee": draw(st.one_of(st.none(), st.sampled_from(PAYEES))),
        "narration": "added",
        "tags": sorted(draw(st.sets(st.sampled_from(TAGS), max_size=2))),
        "links": [],
        "postings": [
            {"account": first, "amount": "12.30", "commodity": "USD"},
            {"account": second, "amount": None, "commodity": None},
        ],
    }
    return txn_add.produce(se.Snapshot(files), request, w.root), "insert"


def target_of(m: Mirror, narration: str) -> dict[str, str | None]:
    """The window's reference to the generated transaction whose narration (its first line) is `narration`."""
    r = next(r for r in m.rows if r["transaction_narration"].split("\n")[0].rstrip("\r") == narration)
    return {
        "id": r["transaction_id"],
        "content_hash": r["transaction_content_hash"],
        "base": r["transaction_key_digest"],
    }


def gen_batch(draw: st.DrawFn, w: World, files: dict[str, bytes]) -> Made:
    """Edits of one to three generated transactions with deletes of some of the others, deletes alone, adds alone (one
    is an insert, so property 2 is the insert's: one inserted run; two are checked as a mixed plan), or edits and
    deletes with adds in one plan (S1011, TS4; round 1, F5)."""
    m = mirror_of(w.root, files)
    mode = draw(st.sampled_from(["edits", "deletes", "adds", "mixed"]))
    adds = [draw(added()) for _ in range(draw(st.integers(1, 2)))] if mode in ("adds", "mixed") else []
    if mode == "adds":
        made = txn_batch.produce(se.Snapshot(files), {"adds": adds}, w.root, m.lookup)
        return made, "insert" if len(adds) == 1 else "replace"
    chosen = draw(st.lists(st.sampled_from(w.gen.blocks), min_size=1, max_size=3, unique_by=lambda b: b.narration))
    if mode == "deletes":
        request = {"deletes": [target_of(m, b.narration) for b in chosen]}
        return txn_batch.produce(se.Snapshot(files), request, w.root, m.lookup), "replace"
    deletes = [target_of(m, b.narration) for b in chosen[1:] if draw(st.booleans())]
    deleted = {d["id"] for d in deletes}
    chosen = [b for b in chosen if target_of(m, b.narration)["id"] not in deleted]
    edits: list[dict[str, Any]] = []
    for b in chosen:
        fields: dict[str, Any] = {}
        if draw(st.booleans()):
            fields["narration"] = f"{b.narration} edited"
        if draw(st.booleans()):
            day = datetime.date(2024, 6, 1) + datetime.timedelta(days=draw(st.integers(0, 30)))
            fields["date"] = day.isoformat()
        if draw(st.booleans()):
            fields["flag"] = draw(st.sampled_from(["*", "!", "P"]))
        if draw(st.booleans()):
            fields["payee"] = draw(st.one_of(st.none(), st.sampled_from(PAYEES)))
        if draw(st.booleans()):
            remove = sorted(draw(st.sets(st.sampled_from(b.tags), max_size=len(b.tags))) if b.tags else [])
            add = sorted(
                draw(st.sets(st.sampled_from([t for t in TAGS if t not in remove and t != "trip"]), max_size=2))
            )
            fields["tags"] = {"add": add, "remove": remove}
        if draw(st.booleans()):
            fields["links"] = {"set": sorted(draw(st.sets(st.sampled_from(LINKS), max_size=2)))}
        meta: list[dict[str, Any]] = []
        for key in b.keys:
            if draw(st.booleans()):
                meta.append({"remove": key})
        if draw(st.booleans()):
            kind, value = draw(st.sampled_from([("text", "new é"), ("number", "-0.010"), ("date", "2025-01-31")]))
            meta.append({"set": draw(st.sampled_from(["note", "memo", "amt"])), "kind": kind, "value": value})
        if meta and len({op.get("set", op.get("remove")) for op in meta}) == len(meta):
            fields["meta"] = meta
        if not fields:
            fields["narration"] = f"{b.narration} edited"
        if draw(st.booleans()):
            fields["meta"] = [*fields.get("meta", []), {"set": "src", "kind": "text", "value": "mine"}]
        if draw(st.booleans()):
            fields["postings"] = draw(posting_ops(b))
        edits.append({"target": target_of(m, b.narration), **fields})
    request: dict[str, Any] = {"edits": edits}
    if deletes:
        request["deletes"] = deletes
    if adds:
        request["adds"] = adds
    return txn_batch.produce(se.Snapshot(files), request, w.root, m.lookup), "replace"


@st.composite
def added(draw: st.DrawFn) -> dict[str, Any]:
    """A transaction for `txn.batch` to add (S1011, TS4): typed metadata, a cost or a price, one leg left out."""
    date = datetime.date(2024, 1, 1) + datetime.timedelta(days=draw(st.integers(0, 400)))
    first: dict[str, Any] = {"account": draw(st.sampled_from(ACCOUNTS)), "units": draw(st.sampled_from(NUMBERS))}
    shape = draw(st.sampled_from(["plain", "cost", "price"]))
    if shape == "plain":
        first["commodity"] = "USD"
    elif shape == "cost":
        first = {"account": BROKER, "units": "10", "commodity": "HOO", "cost": draw(st.sampled_from(COSTS))}
    else:
        first = {**first, "account": BROKER, "commodity": "EUR", "price": draw(st.sampled_from(PRICES[:2]))}
        if first["price"]["form"] == "@@" and not first["units"].strip("-0."):
            first["units"] = "0.010"
    if draw(st.booleans()):
        first["meta"] = [{"key": "rate", "kind": "number", "value": "1.50"}]
    value: dict[str, Any] = {
        "date": date.isoformat(),
        "flag": draw(st.sampled_from(["*", "!", "P"])),
        "narration": "added",
        "postings": [first, {"account": draw(st.sampled_from(["Assets:Cash", "Liabilities:Card"]))}],
    }
    if draw(st.booleans()):
        value["payee"] = draw(st.sampled_from(PAYEES))
    if draw(st.booleans()):
        value["tags"] = sorted(draw(st.sets(st.sampled_from(TAGS), max_size=2)))
    if draw(st.booleans()):
        value["meta"] = [{"key": "memo", "kind": "text", "value": "new é"}]
    return value


NUMBERS = ("12.50", "-3", "0.000", "1500.10", "7")
COSTS: tuple[dict[str, str], ...] = (
    {"form": "{{}}", "total": "1046.10", "currency": "USD", "date": "2024-01-02"},
    {"form": "{}", "per": "100.5", "currency": "USD", "label": "lot b"},
    {"form": "{}", "per": "10", "total": "5.00", "currency": "USD", "date": "2023-12-31"},
)
PRICES: tuple[dict[str, str] | None, ...] = (
    {"form": "@", "number": "1.25", "currency": "USD"},
    {"form": "@@", "number": "99.90", "currency": "USD"},
    None,
)


@st.composite
def posting_ops(draw: st.DrawFn, b: Block) -> list[dict[str, Any]]:
    """Posting edits on a generated transaction's two written postings (S1010; TS3): the account, the units (Q4:
    under a `@@` total, the total stays), the commodity, the cost, the price, an amount left out, a posting removed
    and one added."""
    ops: list[dict[str, Any]] = []
    first: dict[str, Any] = {}
    if b.shape == "plain" and draw(st.booleans()):
        first["account"] = draw(st.sampled_from(ACCOUNTS))
    if b.shape == "price" and draw(st.booleans()):
        first["commodity"] = draw(st.sampled_from(["GBP", "EUR"]))
    if b.shape == "cost" and draw(st.booleans()):
        first["cost"] = draw(st.sampled_from(COSTS))
    if b.shape != "cost" and draw(st.booleans()):
        first["price"] = draw(st.sampled_from(PRICES))
    if draw(st.booleans()):
        units = draw(st.sampled_from(NUMBERS))
        price = first.get("price")
        total = b.shape == "cost" or (price is not None and price["form"] == "@@")
        # zero under a total is refused (S1010 round 1, F6); zero elsewhere is legal and drawn (round 2, V2-5)
        first["units"] = "0.010" if total and not units.strip("-0.") else units
    if first:
        ops.append({"index": 0, **first})
    second = draw(st.sampled_from(["keep", "units", "account", "remove", "leave out"]))
    if second == "units":
        ops.append({"index": 1, "units": draw(st.sampled_from(NUMBERS)), "commodity": "USD"})
    elif second == "account":
        ops.append({"index": 1, "account": draw(st.sampled_from(ACCOUNTS))})
    elif second == "remove":
        ops.append({"remove": 1})
    elif second == "leave out":
        ops.append({"index": 1, "units": None, "commodity": None})
    if second == "remove" or draw(st.booleans()):
        ops.append({"add": {"account": draw(st.sampled_from(ACCOUNTS)), "units": "1.00", "commodity": "USD"}})
    if not ops:
        ops.append({"index": 0, "units": "4.20"})
    return ops


def gen_account(draw: st.DrawFn, w: World, files: dict[str, bytes]) -> Made:
    """One account's `open` edited (S0326's request; BL-0620): its metadata set, overwritten or removed, its bank ids
    added or removed, its currencies, booking method or date changed. The generated ledgers have no `close`, so a
    close-date edit is left to `test_account_edit.py`."""
    b = draw(st.sampled_from(w.gen.opens))
    entries = parser.parse_string(files[w.root].decode(), w.root)[0]
    found = [
        got.digest
        for (cls, _), got in entry_keys.parse_keys(entries, {}).items()
        if cls is bdata.Open and got is not None and got.names is not None and got.names[0] == b.narration
    ]
    assert len(found) == 1, found  # the generator's own record of the open, read by Beancount's parse
    request: dict[str, Any] = {"account": b.narration, "open": found[0]}
    sets: list[dict[str, Any]] = []
    if draw(st.booleans()):
        key, kind, value = draw(
            st.sampled_from(
                [
                    ("memo", "text", "new é"),
                    ("rate", "number", "-0.010"),
                    ("due", "date", "2025-01-31"),
                    ("closed-ok", "bool", "TRUE"),
                    ("payer", "account", "Assets:Cash"),
                ]
            )
        )
        sets.append({"key": key, "kind": kind, "value": value})
        request["overwrite"] = True
    if sets:
        request["set_meta"] = sets
    removable = [k for k in b.keys if k != account_edit.BANK_IDS and k not in {s["key"] for s in sets}]
    if removable and draw(st.booleans()):
        request["remove_meta"] = [draw(st.sampled_from(removable))]
    if draw(st.booleans()):
        request["add_bank_ids"] = sorted(draw(st.sets(st.sampled_from(["EF3", "GH4"]), min_size=1, max_size=2)))
    if account_edit.BANK_IDS in b.keys and draw(st.booleans()):
        request["remove_bank_ids"] = [draw(st.sampled_from(["AB1", "CD2"]))]
    if draw(st.booleans()):
        request["currencies"] = draw(st.sampled_from([["USD"], ["USD", "EUR"], []]))
    if draw(st.booleans()):
        request["booking"] = draw(st.sampled_from(["FIFO", "STRICT", None]))
    if draw(st.booleans()):
        day = datetime.date(2019, 1, 1) + datetime.timedelta(days=draw(st.integers(0, 600)))
        request["open_date"] = day.isoformat()
    if len(request) == 2:
        request["set_meta"] = [{"key": "note", "kind": "text", "value": "added"}]
    return account_edit.produce(se.Snapshot(files), request, w.root), "replace"


def gen_undo(draw: st.DrawFn, w: World, files: dict[str, bytes]) -> Made:
    """A change made by another producer and saved, then its undo: the producer under test is `data.undo`."""
    made, _ = draw(st.sampled_from([gen_add, gen_batch, gen_account]))(draw, w, files)
    assume(isinstance(made, sd.Produced))
    assert isinstance(made, sd.Produced)
    first = contract.prepare(files, made, w.root, Counter(), DESKTOP)
    assert isinstance(first, contract.Prepared), first
    for f in first.files:
        files[f.path] = f.text.encode()  # the change saved: the undo runs on its bytes
        Path(f.path).write_bytes(files[f.path])
    request: dict[str, object] = {"change": record("c" * 32, first), "later": []}
    return undo.produce(se.Snapshot(files), request, w.root), "undo"


def gen_balance(draw: st.DrawFn, w: World, files: dict[str, bytes]) -> Made:
    """A balance check (S2000's request): one or two commodities on a generated account, with or without a pad from
    another; the pad routed by its account or its source, so the check and its pad may land in two files."""
    date = datetime.date(2024, 1, 1) + datetime.timedelta(days=draw(st.integers(0, 400)))
    account, source = draw(st.lists(st.sampled_from(ACCOUNTS), min_size=2, max_size=2, unique=True))
    commodities = draw(st.lists(st.sampled_from(["USD", "EUR"]), min_size=1, max_size=2, unique=True))
    numbers = draw(st.lists(st.sampled_from(["0", "12.30", "-7.5", "1000.000"]), min_size=2, max_size=2))
    request = {
        "account": account,
        "date": date.isoformat(),
        "amounts": [{"number": n, "commodity": c} for n, c in zip(numbers, commodities, strict=False)],
        "pad_from": draw(st.one_of(st.none(), st.just(source))),
    }
    # a check alone is one entry, routed once: one file; with its pad, each entry is routed on its own (Fava's rule)
    return balance_add.produce(se.Snapshot(files), request, w.root), "insert" if request[
        "pad_from"
    ] is None else "inserts"


def _saved_check(draw: st.DrawFn, w: World, files: dict[str, bytes]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """A check of one commodity, with or without its pad, added by `balance.add` and saved (as `gen_undo` saves its
    change), each entry recorded as a block by its exact text (the generator's own record, never the code's answer);
    the references of the check and its pad as the mirror gives them (S2006)."""
    date = datetime.date(2024, 1, 2) + datetime.timedelta(days=draw(st.integers(0, 400)))
    account, source = draw(st.lists(st.sampled_from(ACCOUNTS), min_size=2, max_size=2, unique=True))
    number = draw(st.sampled_from(["0", "12.30", "-7.5", "1000.000"]))
    pad_from = draw(st.one_of(st.none(), st.just(source)))
    request = {"account": account, "date": date.isoformat(), "amounts": [{"number": number, "commodity": "USD"}]}
    made = balance_add.produce(se.Snapshot(files), {**request, "pad_from": pad_from}, w.root)
    assert isinstance(made, sd.Produced), made
    first = contract.prepare(files, made, w.root, Counter(), DESKTOP)
    assert isinstance(first, contract.Prepared), first
    for f in first.files:
        files[f.path] = f.text.encode()
        Path(f.path).write_bytes(files[f.path])
    lines = [f"{date.isoformat()} balance {account}  {number} USD"]
    if pad_from is not None:
        lines.append(f"{(date - datetime.timedelta(days=1)).isoformat()} pad {account} {pad_from}")
    for line in lines:
        for path, data in files.items():
            text = data.decode()
            at = text.find(line)
            if at < 0:
                continue
            nl = "\r\n" if text[at + len(line) :].startswith("\r\n") else "\n"
            name = Path(path).name
            w.gen.blocks.append(Block(name, at, min(at + len(line) + len(nl), len(text)), line, (), (), (), False))
    parsed = [e for path, data in files.items() for e in parser.parse_string(data.decode(), path)[0]]
    (check,) = [e for e in parsed if isinstance(e, bdata.Balance) and e.date == date]
    ref = {
        "date": date.isoformat(),
        "key_digest": entry_keys.digest(entry_keys.entry_key(check)),
        "number": values.number(check.amount.number),
        "commodity": "USD",
    }
    pads = [e for e in parsed if isinstance(e, bdata.Pad)]
    pad = None
    if pads:
        (p,) = pads
        pad = {"date": p.date.isoformat(), "key_digest": entry_keys.digest(entry_keys.entry_key(p)), "source": source}
    return {"account": account, "check": ref, "pad": pad, "source": source}, pad


def gen_balance_edit(draw: st.DrawFn, w: World, files: dict[str, bytes]) -> Made:
    """A saved check (`_saved_check`) edited: its day, its number, its pad kept, moved, given another source, removed
    or added (S2006's request)."""
    saved, pad = _saved_check(draw, w, files)
    old = datetime.date.fromisoformat(saved["check"]["date"])
    day = old + datetime.timedelta(days=draw(st.sampled_from([0, 0, 1, 30, -1])))
    number = draw(st.sampled_from([saved["check"]["number"], "99.99", "-0.5", "100"]))
    sources = [a for a in ACCOUNTS if a != saved["account"]]
    choice = draw(st.sampled_from(["keep", "remove", "source", "add"]))
    before = (day - datetime.timedelta(days=1)).isoformat()
    new_pad: dict[str, Any] | None
    if choice == "remove" or (choice == "keep" and pad is None):
        new_pad = None
    elif choice == "keep" and pad is not None and day == old:
        new_pad = {"date": pad["date"], "source": pad["source"]}
    else:
        source = draw(st.sampled_from(sources)) if choice in {"source", "add"} else saved["source"]
        new_pad = {"date": before, "source": source}
    request = {
        "account": saved["account"],
        "check": saved["check"],
        "new": {"date": day.isoformat(), "number": number},
        "pad": pad,
        "new_pad": new_pad,
    }
    return balance_edit.produce_edit(se.Snapshot(files), request, w.root), "replace"


def gen_balance_delete(draw: st.DrawFn, w: World, files: dict[str, bytes]) -> Made:
    """A saved check deleted, with its pad or without it (S2006)."""
    saved, pad = _saved_check(draw, w, files)
    with_pad = pad is not None and draw(st.booleans())
    request = {"account": saved["account"], "check": saved["check"], "pad": pad if with_pad else None}
    return balance_edit.produce_delete(se.Snapshot(files), request, w.root), "replace"


def gen_import(draw: st.DrawFn, w: World, files: dict[str, bytes]) -> Made:
    """An import of one to four drafts (S1538), each on a drawn account and so perhaps in another file; the drafts'
    keys are all their own. Its transactions for one file go to one place: one inserted run per file."""

    def one(i: int) -> import_commit.Draft:
        date = datetime.date(2024, 1, 1) + datetime.timedelta(days=draw(st.integers(0, 400)))
        first, second = draw(st.lists(st.sampled_from(ACCOUNTS), min_size=2, max_size=2, unique=True))
        reference = draw(st.sampled_from([(), ("v1:upi:77",)]))
        return import_commit.Draft(
            date=date.isoformat(),
            txn_date=draw(st.sampled_from([None, "2023-12-31"])),
            flag=draw(st.sampled_from(["*", "!"])),
            payee=draw(st.one_of(st.none(), st.sampled_from(PAYEES))),
            narration=f"line {i}",
            memo=draw(st.sampled_from([None, 'raw "text" \\ é'])),
            tags=tuple(sorted(draw(st.sets(st.sampled_from(TAGS), max_size=2)))),
            links=tuple(sorted(draw(st.sets(st.sampled_from(LINKS), max_size=1)))),
            anchor=import_commit.Anchor(first, draw(st.sampled_from(NUMBERS)), "USD", (f"v1:ofx:F{i}", *reference)),
            others=(import_commit.Other(second, draw(st.sampled_from(NUMBERS)), "USD"),),
        )

    drafts = tuple(one(i) for i in range(draw(st.integers(1, 4))))
    return import_commit.produce(se.Snapshot(files), import_commit.Request(drafts), w.root), "inserts"


GENERATORS: Mapping[str, Callable[[st.DrawFn, World, dict[str, bytes]], Made]] = {
    txn_add.MUTATOR: gen_add,
    undo.MUTATOR: gen_undo,
    txn_batch.MUTATOR: gen_batch,
    account_edit.MUTATOR: gen_account,
    balance_add.MUTATOR: gen_balance,
    balance_edit.EDIT: gen_balance_edit,
    balance_edit.DELETE: gen_balance_delete,
    import_commit.MUTATOR: gen_import,
}


def test_every_registered_producer_has_a_generator() -> None:
    """A producer registered without a generator fails here: its slice adds one (B.2.4)."""
    assert set(GENERATORS) == set(preview.PRODUCERS)


# ---- the properties -----------------------------------------------------------------------------------------------


def keys_of(data: bytes, path: str) -> Counter[str]:
    entries, errors, _ = parser.parse_string(data.decode(), path)
    assert not errors, errors
    return Counter(entry_keys.entry_key(e) for e in entries)


def content_ranges(w: World, name: str) -> list[tuple[int, int]]:
    """Each generated entry's characters in `name`'s old text without its last line end (where an insert may not
    fall strictly inside)."""
    text = w.gen.texts[name]
    out: list[tuple[int, int]] = []
    for b in w.gen.blocks:
        if b.name == name:
            end = b.end - (2 if text[: b.end].endswith("\r\n") else 1 if text[: b.end].endswith("\n") else 0)
            out.append((b.start, end))
    return out


def check_insert(w: World, old: Mapping[str, bytes], new: Mapping[str, bytes], most: int = 1) -> None:
    """Each changed file is its old text with one inserted run, at a point inside no entry's text; at most `most`
    files change: one for a producer that routes one insert point (`txn.add`, a check with no pad), two for
    `balance.add`'s pad and checks and `import.commit`'s drafts, each routed on its own (kind `inserts`; S2000 round 1,
    Q2; S1538)."""
    changed = [p for p in new if new[p] != old[p]]
    assert 1 <= len(changed) <= most, changed
    for path in changed:
        a, b = old[path].decode(), new[path].decode()
        extra = len(b) - len(a)
        assert extra > 0
        pre = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), len(a))
        points = [p for p in range(max(0, pre - extra), pre + 1) if b[:p] == a[:p] and b[p + extra :] == a[p:]]
        assert points, "the new text is not the old one with one inserted run"
        name = Path(path).name
        assert any(not any(s < p < e for s, e in content_ranges(w, name)) for p in points)


def check_replace(w: World, made: sd.Produced, old: Mapping[str, bytes], new: Mapping[str, bytes]) -> None:
    by_name: dict[str, list[tuple[Block, se.Replace | se.Delete]]] = {}
    inserts: dict[str, list[str]] = {}
    for edit in made.plan.edits:
        if isinstance(edit, se.Insert):
            inserts.setdefault(Path(edit.path).name, []).append(edit.text)
            continue
        assert isinstance(edit, se.Replace | se.Delete), edit
        name = Path(edit.span.target.path).name
        block = next(b for b in (*w.gen.blocks, *w.gen.opens) if b.name == name and b.start == edit.span.start)
        assert block.end == edit.span.end, (block, edit.span)
        by_name.setdefault(name, []).append((block, edit))
    for path, data in new.items():
        name = Path(path).name
        text = old[path].decode()
        nl = "\r\n" if text.split("\n", 1)[0].endswith("\r") else "\n"
        expected: list[str] = []
        pos = 0
        for block, edit in sorted(by_name.get(name, []), key=lambda x: x[0].start):
            expected.append(text[pos : block.start])
            replaced = edit.text.replace("\n", nl) if isinstance(edit, se.Replace) else ""
            if block.end == len(text) and not text.endswith("\n"):
                replaced = replaced.removesuffix(nl)
            expected.append(replaced)
            pos = block.end
        expected.append(text[pos:])
        if name not in inserts:
            assert data.decode() == "".join(expected), name
        else:
            check_inserted("".join(expected), data.decode(), inserts[name], name)


def check_inserted(expected: str, got: str, texts: list[str], name: str) -> None:
    """A mixed plan's file (round 1, F5): `got` is `expected` (the old text with its replaced and deleted entries)
    with runs inserted only, and the inserted runs hold exactly the plan's inserted texts' lines (and blank lines,
    the separators). Stated limit: where a run goes is Fava's routing (`route_insert`'s tests), not checked here."""
    ops = difflib.SequenceMatcher(None, expected, got, autojunk=False).get_opcodes()
    assert all(op in ("equal", "insert") for op, *_ in ops), name
    added = "".join(got[j1:j2] for op, _, _, j1, j2 in ops if op == "insert")
    lines = Counter(line.rstrip("\r") for line in added.split("\n") if line.strip())
    want = Counter(line for t in texts for line in t.split("\n") if line.strip())
    assert lines == want, name


def undone(w: World, out: contract.Prepared, after: dict[str, bytes]) -> dict[str, bytes]:
    made = undo.produce(se.Snapshot(after), {"change": record("d" * 32, out), "later": []}, w.root)
    assert isinstance(made, sd.Produced), made
    back = contract.prepare(after, made, w.root, Counter(), DESKTOP)
    assert isinstance(back, contract.Prepared), back
    return {**after, **{f.path: f.text.encode() for f in back.files}}


@pytest.mark.parametrize("mutator", sorted(GENERATORS))
@settings(
    max_examples=EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much]
)
@given(data=st.data())
def test_every_producer_keeps_the_four_properties(mutator: str, data: st.DataObject) -> None:
    gen = data.draw(ledgers())
    with tempfile.TemporaryDirectory() as tmp:
        w = World(Path(tmp) / "L", gen)
        w.folder.mkdir()
        for name, text in gen.texts.items():
            (w.folder / name).write_bytes(text.encode())
        files = w.files()
        for path, b in files.items():
            assert not parser.parse_string(b.decode(), path)[1], "a generated ledger has no parser error"
        made, kind = GENERATORS[mutator](cast("st.DrawFn", data.draw), w, files)
        if isinstance(made, se.Refusal):
            assert made.reason is se.Reason.NOTHING_TO_CHANGE, made
            assume(False)
        assert isinstance(made, sd.Produced)
        before = dict(files)
        out = contract.prepare(before, made, w.root, Counter(), DESKTOP)
        assert isinstance(out, contract.Prepared), out
        new = {**before, **{f.path: f.text.encode() for f in out.files}}
        # (4) the prepared texts are the plan's bytes; the new parse holds exactly the intended keys
        applied = se.apply_edits(se.Snapshot(before), made.plan)
        assert isinstance(applied, se.Applied), applied
        assert {p: b for p, b in applied.files.items()} == {f.path: f.text.encode() for f in out.files}
        intent = made.intent
        for path in {f.path for f in out.files}:
            want = keys_of(before[path], path)
            want -= Counter(r.old for r in intent.replaces if r.target.path == path)
            want -= Counter(r.old for r in intent.removes if r.target.path == path)
            want += Counter(r.new for r in intent.replaces if r.target.path == path)
            want += Counter(i.key for i in intent.inserts if i.path == path)
            # (1) no parser error (keys_of asserts it)
            assert keys_of(new[path], path) == want, path
        # (2) only the targeted entries' bytes change
        if kind == "insert":
            check_insert(w, before, new)
        elif kind == "inserts":
            check_insert(w, before, new, most=2)
        elif kind == "replace":
            check_replace(w, made, before, new)
        # (3) applied, then undone: the original bytes; for an undo, its result is the bytes before its change
        if kind == "undo":
            original = {w.path(n): t.encode() for n, t in gen.texts.items()}
            assert new == original
        else:
            assert undone(w, out, new) == before
