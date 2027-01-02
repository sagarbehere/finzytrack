"""The `import.commit` mutator's edit producer: one new transaction per finished draft of an import (intent-table row
`import.commit`; A-import B.2 "The import key", B.3, I7; ADR-0009, ADR-0026, ADR-0027; INV-14; S1538). Pure over the
snapshot: Beancount's parser only, nothing read or written. It only inserts.

**The request** (`Request`; on the wire `protocol.messages.ImportCommitRequest`, the one model of it, which
`protocol.preview` turns into this value: BL-1173): one or more drafts. Example, one draft:

    Draft("2026-11-03", None, "*", "SWIGGY", "dinner", "UPI/SWIGGY/8841", (), (),
          Anchor("Assets:Bank:Checking", "-450.00", "INR", ("v1:h:0123456789abcdef", "v1:upi:8841")),
          (Other("Expenses:Food", "450.00", "INR"),))

is written

    2026-11-03 * "SWIGGY" "dinner"
      memo: "UPI/SWIGGY/8841"
      Assets:Bank:Checking  -450.00 INR
        import-key: "v1:h:0123456789abcdef v1:upi:8841"
      Expenses:Food  450.00 INR

**The text** is the engine's one transaction builder's (`txn_build`, its key policy `allowed` holding `import-key`):
the anchor posting first, then the others in the draft's order, every amount as written (INV-06), Beancount reading
the text back as exactly the draft (INV-02). **The metadata is `import-key` on the anchor posting, `txn-date` and
`memo` on the transaction, and nothing else**: the request has no field for any other (ADR-0026).

**The keys** of a draft, in the order they are written: first one element unique to its line (`UNIQUE`: `ofx`,
`email`, `emailh`, `h`), then the bank references read from it (`REFERENCES`), each kind once (ADR-0026, amendment of
2026-12-17, item 3). Each element `v1:<kind>:<ref>`, or with `~dup<n>` from 2 on. Investments' kinds are not Import's.

**What is refused**, before anything is planned; the detail names the draft by its place, `drafts[<i>]`:
- `draft_incomplete`: no other posting, or one without its account, amount or currency. An amount left empty is never
  written for Beancount to fill in (BL-1570, the owner, 2026-12-31: "A");
- `import_key_in_ledger`: the draft's unique element, plain, is held by the ledger on the draft's own anchor account
  (INV-14); or an element of any kind with the very `~dup<n>` is. A plain element kept on purpose is sent with a free
  `~dup<n>`, which is what "forced" means: the plain one in the ledger does not refuse it;
- `import_key_twice`: the same, held by an earlier draft of the request on the same account;
- `bad_request`: keys of another shape, a `txn-date` equal to the date, an empty memo, and all the builder refuses.
**What the ledger holds** (`held`) is stated by its text only: the elements of each written posting's `import-key`, on
that posting's account; and a legacy OFX id (`ofx_id`, `external_id` of type `OFX`; INV-21) of a transaction, on the
account its own `source_account` names, when one of its postings is on it.
**What is not refused, because nothing states that it is the same line** (I8's matcher shows it to the user): the same
element on another account; a plain bank reference held already (a payment and its reversal carry one); a legacy id
with no such `source_account`; an `import-key` on the transaction itself; the same date, amount and payee.

**What is not seen** (a stated limit; the owner, 2027-01-02, chose to warn before the save, not to refuse: the
warning is I8's, BL-1595). A key counts only while Beancount reads it on its account, so
the same line can be committed again when
- the file that holds it is absent: an `include` of a file that is not there, or a pattern that matches nothing;
- it stands in an entry or a line Beancount does not read (a syntax error, a date that is none);
- it is the second `import-key` line of one posting, or the second `ofx_id` line of one entry: Beancount
  keeps the first;
- the posting was moved to another account since.
Beancount lists an error for the first three.

**The state read is the state saved, up to the save's gate:** `held` reads the snapshot the plan is made from, whose
hashes are in the plan's fingerprint, and the gate compares every ledger file with it. A key added outside between the
preview and the gate refuses the save (BL-0014), and the next preview refuses the draft. Between the gate and the last
swap only the files the save writes are checked again: a key another program adds in that moment to a file the save does
not write is not seen, and both stand in the ledger.

Accounting is not checked (ADR-0067): an account not open on the date, a draft that does not balance, a `balance` of any
account it breaks, a pad or a lot of an older entry it changes are planned, and the contract lists the errors Beancount
then has. Beancount has none for a draft that is off within its tolerance. Whether an account is one the
ledger declares (INV-15) and the anchor's kind are the operation's checks.

**Where it goes:** each transaction where Fava's `insert-entry` options route it, else at the root's end, all in one
plan; a place inside a `pushtag` or `pushmeta` region is refused (`insert_in_push_region`). **Cost:** each ledger file
parsed once (the snapshot keeps it), then one draft's own work per draft.
**Stated limits:** transactions that go to one place stand by date, then text (`source_edit` rule 5), not in the
statement's order; the builder's own (an account under a renamed root is refused, BL-0402).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Final

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys, txn_build
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se

MUTATOR: Final = "import.commit"
KEY: Final = "import-key"
UNIQUE: Final = frozenset({"ofx", "email", "emailh", "h"})
"""The kinds of an element that is unique to its line: the first of every draft's keys."""
REFERENCES: Final = frozenset({"upi", "imps", "neft", "rrn"})
"""The bank's payment references: appended after it, never a line's identity."""
_HEX: Final = {"h": 16, "email": 32, "emailh": 32}
"""The kinds whose reference is a hash, with its hex digits (ADR-0026, frozen)."""
_REF: Final = re.compile(r"[A-Za-z0-9._/-]+")
_ELEMENT: Final = re.compile(r"v1:([a-z]+):([A-Za-z0-9._/-]+)(~dup(?:[2-9]|[1-9][0-9]+))?")
SHAPE: Final = (
    "its keys are one element unique to the line (ofx, email, emailh or h), then its bank references, each kind once"
)
IN_LEDGER: Final = "its import key is already in the ledger on this account"
TWICE: Final = "an earlier draft of the request has its import key on this account"
INCOMPLETE: Final = "it needs another posting, each with its account, amount and currency"


@dataclass(frozen=True, slots=True)
class Anchor:
    """The statement line's own posting, with its key's elements in the order they are written."""

    account: str
    amount: str
    currency: str
    keys: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Other:
    """Another posting; a part is None while the draft does not have it (`draft_incomplete`)."""

    account: str | None
    amount: str | None
    currency: str | None


@dataclass(frozen=True, slots=True)
class Draft:
    date: str
    txn_date: str | None
    flag: str
    payee: str | None
    narration: str
    memo: str | None
    tags: tuple[str, ...]
    links: tuple[str, ...]
    anchor: Anchor
    others: tuple[Other, ...]


@dataclass(frozen=True, slots=True)
class Request:
    drafts: tuple[Draft, ...]


def _bad(detail: str) -> se.Refusal:
    return se.Refusal(se.Reason.BAD_REQUEST, None, detail)


def legacy_element(fitid: str) -> str:
    """A v0.3 OFX id as the element an import of its line gives today (ADR-0026: a reference outside
    `[A-Za-z0-9._/-]` is hashed). The sidecar's `app.domain.match.ref_element`, whose frozen vectors the tests hold
    this to."""
    if _REF.fullmatch(fitid):
        return f"v1:ofx:{fitid}"
    return "v1:ofx:" + hashlib.sha256(fitid.encode("utf-8", "surrogatepass")).hexdigest()[:32]


def _legacy(meta: Mapping[str, object]) -> set[str]:
    """The OFX ids a transaction's legacy keys state (the module's docstring), as elements."""
    ids: list[object] = [meta.get("ofx_id")]
    kind = meta.get("external_id_type")
    if isinstance(kind, str) and kind.strip().casefold() == "ofx":
        ids.append(meta.get("external_id"))
    return {legacy_element(i) for i in ids if isinstance(i, str) and i}


def held(snapshot: se.Snapshot, accounts: Collection[str]) -> dict[str, set[str]] | se.Refusal:
    """Each of `accounts` -> the elements the ledger's text states on it, as far as Beancount reads that text: not a key
    in an absent file, in an entry or line it does not read, or on a second line of its name (the module's docstring,
    "What is not seen")."""
    out: dict[str, set[str]] = {a: set() for a in accounts}
    for path in snapshot.files:
        parsed = snapshot.parsed(path)
        if isinstance(parsed, se.Refusal):  # a file that cannot be read may hold any key: never taken for none
            return parsed
        for entry in parsed.order:
            if not isinstance(entry, port.Transaction):
                continue
            for p in entry.postings:
                value: object = (p.meta or {}).get(KEY)
                if p.account in out and isinstance(value, str):
                    out[p.account].update(value.split())
            source: object = entry.meta.get("source_account")
            if isinstance(source, str) and source in out and any(p.account == source for p in entry.postings):
                out[source] |= _legacy(entry.meta)
    return out


def identities(keys: tuple[str, ...]) -> frozenset[str] | None:
    """The elements of a draft's keys no other line of its account may hold: its unique one, and every one that
    carries a `~dup<n>`. None when the keys have another shape."""
    kinds: list[str] = []
    out: set[str] = set()
    for i, element in enumerate(keys):
        m = _ELEMENT.fullmatch(element)
        if m is None:
            return None
        kind, ref, dup = m.groups()
        if kind not in (REFERENCES if i else UNIQUE) or kind in kinds:
            return None
        if kind in _HEX and not re.fullmatch(f"[0-9a-f]{{{_HEX[kind]}}}", ref):
            return None
        kinds.append(kind)
        if i == 0 or dup is not None:
            out.add(element)
    return frozenset(out) or None


def _complete(d: Draft) -> bool:
    return bool(d.others) and all(None not in (o.account, o.amount, o.currency) for o in d.others)


def builder_request(d: Draft) -> dict[str, object]:
    """The draft as the one transaction builder's request."""
    meta: list[object] = []
    if d.txn_date is not None:
        meta.append({"key": "txn-date", "kind": "date", "value": d.txn_date})
    if d.memo is not None:
        meta.append({"key": "memo", "kind": "text", "value": d.memo})
    a = d.anchor
    key = {"key": KEY, "kind": "text", "value": " ".join(a.keys)}
    legs: list[object] = [{"account": a.account, "units": a.amount, "commodity": a.currency, "meta": [key]}]
    legs += [{"account": o.account, "units": o.amount, "commodity": o.currency} for o in d.others]
    return {
        "date": d.date,
        "flag": d.flag,
        "payee": d.payee,
        "narration": d.narration,
        "tags": list(d.tags),
        "links": list(d.links),
        "meta": meta,
        "postings": legs,
    }


def _refused(d: Draft, ledger: Collection[str], earlier: set[str]) -> se.Refusal | None:
    """Why the draft is not written (the module's rules before the builder's), else None; its identities then join
    `earlier`."""
    if not _complete(d):
        return se.Refusal(se.Reason.DRAFT_INCOMPLETE, None, INCOMPLETE)
    mine = identities(d.anchor.keys)
    if mine is None:
        return _bad(SHAPE)
    if not mine.isdisjoint(ledger):
        return se.Refusal(se.Reason.KEY_IN_LEDGER, None, IN_LEDGER)
    if not mine.isdisjoint(earlier):
        return se.Refusal(se.Reason.KEY_TWICE, None, TWICE)
    if d.txn_date == d.date:
        return _bad("a transaction date is sent only when it is not the date")
    if d.memo == "":
        return _bad("an empty memo is sent as none")
    earlier |= mine
    return None


def _written(snapshot: se.Snapshot, d: Draft, root: str) -> tuple[se.Insert, sd.Insertion] | se.Refusal:
    built = txn_build.build(builder_request(d), root, frozenset({KEY}))
    if isinstance(built, se.Refusal):
        return built
    _, text = built
    insert = se.route_insert(snapshot, text, root)
    if isinstance(insert, se.Refusal):
        return insert
    key = entry_keys.key_of_text(text, insert.path)
    if key is None:  # never: the text was read back alone as one transaction
        return _bad("the text does not parse as one entry in its file")
    return insert, sd.Insertion(insert.path, key)


def produce(snapshot: se.Snapshot, request: Request, root: str) -> sd.Produced | se.Refusal:
    """The plan and the intended change of the drafts (the module's docstring); `root` is the ledger's root file, the
    default file of the inserts."""
    if not request.drafts:
        return _bad("the request has one draft or more")
    ledger = held(snapshot, {d.anchor.account for d in request.drafts})
    if isinstance(ledger, se.Refusal):
        return ledger
    earlier: dict[str, set[str]] = {a: set() for a in ledger}
    inserts: list[se.Insert] = []
    keys: list[sd.Insertion] = []
    for i, d in enumerate(request.drafts):
        made = _refused(d, ledger[d.anchor.account], earlier[d.anchor.account]) or _written(snapshot, d, root)
        if isinstance(made, se.Refusal):
            return se.Refusal(made.reason, made.path, f"drafts[{i}]: {made.detail}")
        inserts.append(made[0])
        keys.append(made[1])
    plan = se.EditPlan.of(snapshot, {x.path for x in inserts}, inserts)
    return sd.Produced(plan, sd.IntendedChange(inserts=tuple(keys)))
