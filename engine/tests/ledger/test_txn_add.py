"""The `txn.add` producer (`ledger.core.txn_add`; intent-table row `txn.add`; ADR-0009; S0235) and the plan's effect
the contract reads from its load (protocol v3, `ledger.core.effect`), against Beancount itself (INV-02).

The text and the request rules are tested on the producer alone; the plans through `contract.prepare` on hand-written
ledgers; the D1 write corpus at the end, every `load` case with two additions, each checked against an oracle
independent of prepare: Beancount's own loader on a copy of the case with the candidate written (its new errors,
its balances by `realization`, the added transaction as Beancount parses and books it).
"""

from __future__ import annotations

import datetime
import decimal
import shutil
import unicodedata
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

import beancount.core.realization as realization
import pytest
from beancount import loader
from beancount.core import data
from beancount.parser import parser

from ledger_engine.kernel import booked as bk
from ledger_engine.kernel import values
from ledger_engine.ledger import contract, preview
from ledger_engine.ledger.core import (
    account_edit,
    balance_add,
    effect,
    entry_keys,
    postings,
    txn_add,
    txn_batch,
    txn_build,
    undo,
)
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger import producer as pr
from tests.ledger.test_contract import (
    CORPUS,
    LOAD_CASES,
    SUFFIXES,
    baseline,
    forget_plugins,
    ok,
    oracle_new_errors,
    refused,
    strip_entries,
)

pytestmark = [
    pytest.mark.inv("INV-01"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-06"),
    pytest.mark.inv("INV-22"),
]

MAIN = (
    'option "operating_currency" "USD"\n'
    "2024-01-01 open Assets:Cash USD\n"
    "2024-01-01 open Expenses:Food USD\n"
    "2024-01-01 open Liabilities:Card USD\n"
    "\n"
    '2024-01-05 * "Shop" "lunch"\n'
    "  Expenses:Food  10.50 USD\n"
    "  Assets:Cash  -10.50 USD\n"
)


def req(**over: Any) -> dict[str, Any]:
    """A 45.00 USD dinner paid by card, with the card's amount left out (the module docstring's example)."""
    base: dict[str, Any] = {
        "date": "2024-02-03",
        "flag": "*",
        "payee": "Corner Bistro",
        "narration": "Dinner",
        "tags": [],
        "links": [],
        "postings": [
            {"account": "Expenses:Food", "amount": "45.00", "commodity": "USD"},
            {"account": "Liabilities:Card", "amount": None, "commodity": None},
        ],
    }
    return {**base, **over}


def write(tmp_path: Path, files: Mapping[str, str] | None = None) -> tuple[str, dict[str, bytes]]:
    folder = tmp_path / "L"
    folder.mkdir()
    texts = {"main.beancount": MAIN, **(files or {})}
    for name, text in texts.items():
        (folder / name).write_bytes(text.encode())
    root = str(folder / "main.beancount")
    return root, {str(folder / n): (folder / n).read_bytes() for n in texts}


def beancount_sums(root: str) -> bk.Sums:
    """Independent of `core.effect`: Beancount's own loader and its realization, each account's balance per
    commodity (the units of every position)."""
    entries, _, _ = loader.load_file(root)
    out: bk.Sums = {}

    def walk(real: realization.RealAccount) -> None:
        for pos in real.balance:
            key = (real.account, pos.units.currency)
            assert pos.units.number is not None
            out[key] = out.get(key, Decimal(0)) + pos.units.number
        for child in list(real.values()):
            walk(child)

    walk(realization.realize(entries))
    return out


def oracle_deltas(before: bk.Sums, after: bk.Sums) -> dict[tuple[str, str], Decimal]:
    keys = set(before) | set(after)
    deltas = {k: after.get(k, Decimal(0)) - before.get(k, Decimal(0)) for k in keys}
    return {k: v for k, v in deltas.items() if v != 0}


def ours(net: tuple[effect.Delta, ...] | None) -> dict[tuple[str, str], Decimal]:
    assert net is not None
    return {(d.account, d.commodity): Decimal(d.delta) for d in net}


def prepare(
    root: str, current: Mapping[str, bytes], request: Mapping[str, Any]
) -> contract.Prepared | contract.Refused:
    made = txn_add.produce(se.Snapshot(current), request, root)
    if isinstance(made, se.Refusal):
        return contract.Refused("plan", str(made.reason), made.path, made.detail)
    return contract.prepare(current, made, root, baseline(root), DESKTOP, baseline_sums=beancount_sums(root))


def written(tmp_path: Path, out: contract.Prepared) -> str:
    """The candidate written over a copy of the ledger; its root."""
    src = Path(out.files[0].path).parent
    dst = tmp_path / "written"
    shutil.copytree(src, dst)
    for f in out.files:
        (dst / Path(f.path).relative_to(src)).write_bytes(f.text.encode())
    return str(dst / "main.beancount")


# ---- the text ------------------------------------------------------------------------------------------------------


def parsed_txn(t: str) -> data.Transaction:
    """Beancount's parse of `t`: one transaction, no error."""
    entries, errors, _ = parser.parse_string(t)
    assert not errors, errors
    (entry,) = entries
    assert isinstance(entry, data.Transaction)
    return entry


def text(**over: Any) -> str:
    """The text `txn.add` writes: the one builder's (`txn_build.text_of`) of the adapted request (S1021)."""
    r = txn_add.request_of(req(**over))
    assert isinstance(r, txn_build.Txn), r
    return txn_build.text_of(r)


def test_the_text_is_one_transaction_with_each_posting_on_its_own_line() -> None:
    assert text() == '2024-02-03 * "Corner Bistro" "Dinner"\n  Expenses:Food  45.00 USD\n  Liabilities:Card\n'


def test_no_payee_writes_the_narration_alone_and_an_empty_payee_is_kept_apart() -> None:
    assert text(payee=None).splitlines()[0] == '2024-02-03 * "Dinner"'
    assert text(payee="").splitlines()[0] == '2024-02-03 * "" "Dinner"'
    for payee in (None, ""):
        assert parsed_txn(text(payee=payee)).payee == payee


def test_tags_and_links_are_written_sorted_after_the_narration() -> None:
    line = text(flag="!", tags=["trip", "food"], links=["inv-7"]).splitlines()[0]
    assert line == '2024-02-03 ! "Corner Bistro" "Dinner" #food #trip ^inv-7'


@pytest.mark.parametrize(
    ("payee", "narration"),
    [('Joe "the" Cook', "a \\ b"), ("ends with \\", '"'), ("é ü 日本", "tab-free")],
)
def test_quotes_and_backslashes_are_read_back_by_beancount_as_given(payee: str, narration: str) -> None:
    t = parsed_txn(text(payee=payee, narration=narration))
    assert (t.payee, t.narration) == (payee, narration)


def test_an_amount_is_written_exactly_as_given() -> None:
    t = text(
        postings=[
            {"account": "Expenses:Food", "amount": "45.000", "commodity": "USD"},
            {"account": "Liabilities:Card", "amount": "-45.000", "commodity": "USD"},
        ]
    )
    assert "  Expenses:Food  45.000 USD\n  Liabilities:Card  -45.000 USD\n" in t


# ---- the request's refusals ------------------------------------------------------------------------------------------


def leg(account: str = "Expenses:Food", amount: str | None = "1.00", commodity: str | None = "USD") -> dict[str, Any]:
    return {"account": account, "amount": amount, "commodity": commodity}


BAD_REQUESTS: list[tuple[str, dict[str, Any]]] = [
    ("a missing key", {k: v for k, v in req().items() if k != "tags"}),
    ("an unknown key", {**req(), "meta": {}}),
    ("not a date", req(date="2024-2-3")),
    ("no such day", req(date="2024-02-30")),
    ("a flag other than * or !", req(flag="P")),
    ("a newline in the narration", req(narration="two\nlines")),
    ("a carriage return in the payee", req(payee="a\rb")),
    ("a line separator", req(narration="a\u2028b")),
    ("a bell", req(payee="a\x07b")),
    ("a narration that is not text", req(narration=None)),
    ("a tag with a space", req(tags=["a b"])),
    ("a tag twice", req(tags=["a", "a"])),
    ("a link that is not text", req(links=[1])),
    ("a flag that is not text", req(flag=["*"])),
    ("a payee that is not text", req(payee=["x"])),
    ("one posting", req(postings=[leg()])),
    (
        "two amounts left out",
        req(postings=[leg(), leg("Assets:Cash", None, None), leg("Liabilities:Card", None, None)]),
    ),
    ("an amount without its commodity", req(postings=[leg(commodity=None), leg("Assets:Cash")])),
    ("a commodity without an amount", req(postings=[leg(amount=None), leg("Assets:Cash")])),
    ("a posting key too many", req(postings=[{**leg(), "price": "1"}, leg("Assets:Cash")])),
    # S1021 verifier F-1: the posting's keys are exactly these three, never a subset
    (
        "a posting without its commodity key",
        req(postings=[{"account": "Expenses:Food", "amount": "1.00"}, leg("Liabilities:Card", None, None)]),
    ),
    ("an account with a space", req(postings=[leg("Expenses:Food Out"), leg("Assets:Cash")])),
    ("an amount with a space", req(postings=[leg(amount="1 000"), leg("Assets:Cash")])),
    ("an amount given as a number", req(postings=[{**leg(), "amount": 1}, leg("Assets:Cash")])),
    ("postings not a list", req(postings={"a": 1})),
    ("a comment in the account", req(postings=[leg("Expenses:Food;x"), leg("Assets:Cash")])),
    ("an amount with an exponent", req(postings=[leg(amount="1e2"), leg("Assets:Cash")])),
    ("an amount that is an expression", req(postings=[leg(amount="(1+2)"), leg("Assets:Cash")])),
    ("an amount that is two numbers", req(postings=[leg(amount="1-2"), leg("Assets:Cash")])),
    ("an amount that is not a number", req(postings=[leg(amount="abc"), leg("Assets:Cash")])),
    # S1021: the one builder reads a commodity with Beancount's currency grammar at the shape (`postings._commodity`)
    ("a commodity Beancount's grammar refuses", req(postings=[leg(commodity="usd"), leg("Assets:Cash")])),
]
"""Each refused by the request's shape, before any text is made."""

UNREAD_REQUESTS: list[tuple[str, dict[str, Any]]] = [
    ("an account Beancount's grammar refuses", req(postings=[leg("Expenses:food"), leg("Assets:Cash")])),
    ("an account outside the default roots", req(postings=[leg("Spending:Food"), leg("Assets:Cash")])),
]
"""Each passes the shape and is refused because Beancount does not read the text back as the request (`matches`)."""


@pytest.mark.parametrize(
    ("why", "asked"), BAD_REQUESTS + UNREAD_REQUESTS, ids=[w for w, _ in BAD_REQUESTS + UNREAD_REQUESTS]
)
def test_a_request_that_is_not_one_valid_transaction_is_refused_and_nothing_is_planned(
    why: str, asked: dict[str, Any], tmp_path: Path
) -> None:
    root, current = write(tmp_path)
    out = txn_add.produce(se.Snapshot(current), asked, root)
    assert isinstance(out, se.Refusal), (why, out)
    assert out.reason == se.Reason.BAD_REQUEST, (why, out)


@pytest.mark.parametrize(("why", "asked"), UNREAD_REQUESTS, ids=[w for w, _ in UNREAD_REQUESTS])
def test_the_unread_requests_pass_the_shape_check(why: str, asked: dict[str, Any]) -> None:
    """The must-not-pass list above is refused by `matches`, Beancount's reading, not by the shape alone."""
    assert isinstance(txn_add.request_of(asked), txn_build.Txn), why


def test_the_one_read_back_refuses_a_text_read_otherwise() -> None:
    """S1021: `txn.add`'s text is held by the one builder's read-back (`txn_build.reads`), which keeps every refusal
    `txn_add.matches` had (its must-not-pass list, unchanged): each field Beancount reads differently is refused."""
    r = txn_add.request_of(req())
    assert isinstance(r, txn_build.Txn)
    good = txn_build.text_of(r)

    def read(t: str) -> bool:
        return txn_build.reads(t, "/x/main.beancount", r) is None

    assert read(good)
    for wrong in (
        good.replace("2024-02-03", "2024-02-04"),
        good.replace(" * ", " ! "),
        good.replace('"Corner Bistro" ', ""),
        good.replace('"Corner Bistro"', '""'),
        good.replace("Dinner", "Dinner "),
        good.replace('"Dinner"', '"Dinner" #t'),
        good.replace('"Dinner"', '"Dinner" ^l'),
        good.replace("45.00", "45.0"),
        good.replace("45.00", "+45.00"),
        good.replace("45.00", "045.00"),
        good.replace("45.00", "(45.00)"),
        good.replace("45.00", "40.00 + 5.00"),
        good.replace("45.00 USD", "45.00 EUR"),
        good.replace("45.00 USD", "45.00 USD {1 EUR}"),
        good.replace("45.00 USD", "45.00 USD @ 1 EUR"),
        good.replace("  Expenses", "  ! Expenses"),
        good.replace("Liabilities:Card\n", 'Liabilities:Card\n    memo: "x"\n'),
        good.replace('"Dinner"\n', '"Dinner"\n  memo: "x"\n'),
        good.replace("Liabilities:Card\n", "Liabilities:Card  -45.00 USD\n"),
        good + "  Assets:Cash\n",
        good.replace("  Liabilities:Card\n", ""),
        good + good,
    ):
        assert not read(wrong), wrong


@pytest.mark.parametrize(
    "amount",
    [
        "-11111111111111111111111111111",  # 29 digits: Beancount negates it in 28 digits, booking ...110
        "-12345678901.123456789012345678",  # 29 significant digits: one lost, and the scale with it
        "--5",  # an expression: two signs
        "(5)",  # brackets
        "-(5)",
        "+5",  # a sign Beancount drops
        "1,000",  # grouping
        "5.",  # no digit after the point
        ".5",
    ],
)
def test_an_amount_that_is_not_a_plain_number_booked_exactly_is_refused(amount: str, tmp_path: Path) -> None:
    """S0235 round 1 (DS-F1, DS-F2): the number Beancount books must be the written number, digits and scale; an
    amount that is not a plain number never reaches the text."""
    root, current = write(tmp_path)
    out = txn_add.produce(
        se.Snapshot(current), req(postings=[leg(amount=amount), leg("Liabilities:Card", None, None)]), root
    )
    assert isinstance(out, se.Refusal), amount
    assert out.reason == se.Reason.BAD_REQUEST


def test_the_one_read_back_holds_the_booked_number_to_the_written_one() -> None:
    """The read-back alone (the shape check passed over; S0235 round 1, DS-F1, kept by S1021): a negative number of 29
    digits that Beancount rounds is refused, and a positive one Beancount keeps exactly is accepted (INV-06)."""
    for amount, read in (("-11111111111111111111111111111", False), ("11111111111111111111111111111", True)):
        t = txn_build.Txn(
            datetime.date(2024, 2, 3),
            "*",
            None,
            "x",
            (),
            (),
            (),
            (
                postings.Add("Expenses:Food", amount, "USD", None, None),
                postings.Add("Liabilities:Card", None, None, None, None),
            ),
        )
        text = txn_build.text_of(t)
        assert (txn_build.reads(text, "/x/main.beancount", t) is None) is read, amount


@pytest.mark.parametrize(
    "text",
    [
        "Caf\u00e9 \U0001f468\u200d\U0001f469\u200d\U0001f467",  # an emoji family: zero-width joiners
        "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",  # Persian with a zero-width non-joiner
        "\u0915\u094d\u200d\u0937",  # Devanagari with a zero-width joiner
    ],
)
def test_the_zero_width_joiners_are_written_and_read_back_exactly(text: str, tmp_path: Path) -> None:
    root, current = write(tmp_path)
    out = ok(prepare(root, current, req(payee=text, narration=text)))
    assert out.entries is not None
    assert (out.entries[0].payee, out.entries[0].narration) == (text, text)


@pytest.mark.parametrize(
    "char",
    ["\u202e", "\u202a", "\u2066", "\u2069", "\u200e", "\u200f", "\ufeff", "\U000e0041", "\u00ad", "\u200b", "\ud800"],
)
@pytest.mark.parametrize("where", ["payee", "narration", "account", "commodity"])
def test_an_invisible_format_character_is_refused_wherever_it_is(char: str, where: str, tmp_path: Path) -> None:
    """S0235 round 1 (V-F5, DS-F4; the orchestrator's ruling): bidi controls, marks and isolates, the byte-order mark,
    tag characters, the soft hyphen, other format characters and a lone surrogate are refused as `bad_request` in the
    texts and in the names, never a `fault`."""
    root, current = write(tmp_path)
    p1 = leg("Expenses:Food", "1.00", "USD")
    if where == "account":
        p1["account"] = "Expenses:Fo" + char + "od"
    if where == "commodity":
        p1["commodity"] = "US" + char + "D"
    asked = req(postings=[p1, leg("Liabilities:Card", None, None)])
    if where in ("payee", "narration"):
        asked[where] = "a" + char + "b"
    out = txn_add.produce(se.Snapshot(current), asked, root)
    assert isinstance(out, se.Refusal), (where, repr(char))
    assert out.reason == se.Reason.BAD_REQUEST


def test_the_root_is_the_one_named_whatever_the_snapshots_order(tmp_path: Path) -> None:
    """S0235 round 1 (DS-F3): the caller names the root; a snapshot listing another file first does not move it."""
    root, current = write(tmp_path, {"other.beancount": "2024-01-01 open Assets:Other\n"})
    other = next(p for p in current if p != root)
    reordered = {other: current[other], root: current[root]}
    made = txn_add.produce(se.Snapshot(reordered), req(), root)
    assert isinstance(made, sd.Produced), made
    assert made.intent.inserts[0].path == root


def test_a_root_without_a_final_newline_ending_in_a_one_line_directive_gets_the_transaction(tmp_path: Path) -> None:
    """S0235 round 1 (V-F1): the insert first ends the old last line; the added entry is still found, exactly once."""
    root, current = write(tmp_path)
    body = MAIN + "2024-03-01 balance Assets:Cash  -10.50 USD"
    Path(root).write_text(body)
    current[root] = body.encode()
    out = ok(prepare(root, current, req()))
    assert out.files[0].text == body + "\n\n" + text().removesuffix("\n")
    assert out.entries is not None
    assert [e.narration for e in out.entries] == ["Dinner"]


DROP = """from beancount.core import data
__plugins__ = ["drop"]
def drop(entries, options):
    return [e for e in entries if not (isinstance(e, data.Transaction) and e.narration == "Dinner")], []
"""
COPY = """from beancount.core import data
__plugins__ = ["copy"]
def copy(entries, options):
    out = []
    for e in entries:
        out.append(e)
        if isinstance(e, data.Transaction) and e.narration == "Dinner":
            out.append(e._replace(narration="Dinner copy"))
    return out, []
"""


def with_plugin(tmp_path: Path, name: str, source: str) -> tuple[str, dict[str, bytes]]:
    body = 'option "insert_pythonpath" "TRUE"\n' + f'plugin "{name}"\n' + MAIN
    root, current = write(tmp_path, {f"{name}.py": source})
    Path(root).write_text(body)
    current = {p: b for p, b in current.items() if p.endswith(".beancount")}
    current[root] = body.encode()
    return root, current


def test_a_plugin_that_drops_the_new_transaction_leaves_no_hash_and_no_effect(tmp_path: Path) -> None:
    """S0235 round 1 (V-F2): no loaded transaction stands at the entry's place: no `content_hash`, the parsed postings
    (the amount left out stays None), and nothing moves."""
    root, current = with_plugin(tmp_path, "s0235drop", DROP)
    try:
        out = ok(prepare(root, current, req()))
    finally:
        forget_plugins(Path(root).parent)
    assert out.entries is not None
    (e,) = out.entries
    assert e.content_hash is None
    assert e.postings == (effect.Leg("Expenses:Food", "45.00", "USD"), effect.Leg("Liabilities:Card", None, None))
    assert out.net_effect == ()


def test_a_plugin_that_copies_the_new_transaction_counts_both_and_names_no_hash(tmp_path: Path) -> None:
    """S0235 round 1 (V-F2): two loaded transactions stand at the place: no `content_hash` (neither can be named),
    and the net effect counts both, as the books will."""
    root, current = with_plugin(tmp_path, "s0235copy", COPY)
    try:
        out = ok(prepare(root, current, req()))
    finally:
        forget_plugins(Path(root).parent)
    assert out.entries is not None
    (e,) = out.entries
    assert e.content_hash is None
    assert e.postings == (effect.Leg("Expenses:Food", "45.00", "USD"), effect.Leg("Liabilities:Card", None, None))
    assert ours(out.net_effect) == {
        ("Expenses:Food", "USD"): Decimal("90.00"),
        ("Liabilities:Card", "USD"): Decimal("-90.00"),
    }


# ---- plans through the contract ----------------------------------------------------------------------------------


def test_a_transaction_goes_to_the_root_files_end_and_nothing_else_changes(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    out = ok(prepare(root, current, req()))
    (f,) = out.files
    assert f.path == root
    assert f.text == MAIN + "\n" + text()
    assert f.splices == (se.Splice(len(MAIN), len(MAIN), "", "\n" + text(), len(MAIN)),)
    assert out.new_errors == ()


def test_an_insert_entry_option_routes_the_transaction_to_its_file(tmp_path: Path) -> None:
    option = '2024-01-01 custom "fava-option" "insert-entry" "Liabilities:Card"\n'
    card = "; the card\n" + option
    main = MAIN + 'include "card.beancount"\n'
    root, current = write(tmp_path, {"card.beancount": card})
    Path(root).write_text(main)
    current[root] = main.encode()
    out = ok(prepare(root, current, req()))
    (f,) = out.files
    assert f.path.endswith("card.beancount")
    assert f.text == "; the card\n" + text() + "\n" + option  # before the option line, as Fava puts it


def test_a_root_that_ends_in_a_pushtag_region_is_refused(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    body = MAIN + "pushtag #trip\n"
    Path(root).write_text(body)
    current[root] = body.encode()
    refused(prepare(root, current, req()), "plan", "insert_in_push_region")


def test_in_a_ledger_that_renames_a_root_an_account_under_it_is_refused(tmp_path: Path) -> None:
    """Stated limit (BL-0402, refuse first): the text is read alone with Beancount's default root names, so an account
    under a renamed root is refused, never written as text Beancount would read otherwise; accounts under roots the
    ledger did not rename plan normally (S0235 round 1, V-F6)."""
    root, current = write(tmp_path)
    body = 'option "name_assets" "Activos"\n2024-01-01 open Activos:Caja\n' + MAIN.replace(
        "Assets:Cash", "Activos:Caja"
    )
    Path(root).write_text(body)
    current[root] = body.encode()
    out = prepare(root, current, req(postings=[leg("Expenses:Food", "1.00"), leg("Activos:Caja", None, None)]))
    refused(out, "plan", "bad_request")
    ok(prepare(root, current, req()))  # Expenses and Liabilities keep their names


def test_an_unbalanced_transaction_is_planned_and_beancounts_error_listed(tmp_path: Path) -> None:
    """ADR-0067: accounting advises. A transaction that does not balance is prepared; its error is listed, with no
    one account (a transaction's error) and the transaction's date."""
    root, current = write(tmp_path)
    out = ok(prepare(root, current, req(postings=[leg("Expenses:Food", "45.00"), leg("Liabilities:Card", "-40.00")])))
    (e,) = out.new_errors
    assert e.type == "ValidationError"
    assert "does not balance" in e.message
    assert (e.account, str(e.date)) == (None, "2024-02-03")


def test_an_account_not_open_on_the_date_is_planned_with_the_error_listed(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    out = ok(prepare(root, current, req(date="2023-12-31")))
    assert {e.type for e in out.new_errors} == {"ValidationError"}
    assert len(out.new_errors) == 2  # both accounts open on 2024-01-01


def test_a_broken_balance_assertion_names_its_account_and_date(tmp_path: Path) -> None:
    """Protocol v3: the guard (shared-layer §3.4) reads the balance entry's account and date from the new error."""
    root, current = write(tmp_path)
    body = MAIN + "2024-03-01 balance Liabilities:Card  0.00 USD\n"
    Path(root).write_text(body)
    current[root] = body.encode()
    out = ok(prepare(root, current, req()))
    (e,) = out.new_errors
    assert e.type == "BalanceError"
    assert (e.account, str(e.date)) == ("Liabilities:Card", "2024-03-01")


# ---- the plan's effect --------------------------------------------------------------------------------------------


def test_the_net_effect_of_a_dinner_on_the_card(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    out = ok(prepare(root, current, req()))
    assert out.net_effect == (
        effect.Delta("Expenses:Food", "USD", "45.00"),
        effect.Delta("Liabilities:Card", "USD", "-45.00"),
    )


def test_a_pad_the_new_transaction_changes_is_in_the_net_effect(tmp_path: Path) -> None:
    """Shared-layer §3.4: a dinner dated before a `pad` and its `balance` changes the pad's own transaction too; the
    whole ledger's change is listed, as Beancount's balances say."""
    root, current = write(tmp_path)
    body = (
        MAIN
        + "2024-01-01 open Equity:Opening USD\n"
        + "2024-01-31 pad Liabilities:Card Equity:Opening\n"
        + "2024-03-01 balance Liabilities:Card  -100.00 USD\n"
    )
    Path(root).write_text(body)
    current[root] = body.encode()
    before = beancount_sums(root)
    out = ok(prepare(root, current, req(date="2024-01-20")))
    got = ours(out.net_effect)
    assert got == oracle_deltas(before, beancount_sums(written(tmp_path, out)))
    # the card's balance is held by its assertion: the pad now pads 45.00 less, so the card's change is zero and only
    # the pad's other account moves with the dinner
    assert got == {("Expenses:Food", "USD"): Decimal("45.00"), ("Equity:Opening", "USD"): Decimal("-45.00")}


def test_a_change_with_no_net_effect_lists_nothing(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    out = ok(prepare(root, current, req(postings=[leg("Expenses:Food", "0.00"), leg("Liabilities:Card", "0.00")])))
    assert out.net_effect == ()


def test_the_added_entry_is_as_the_mirror_will_show_it(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    out = ok(prepare(root, current, req(tags=["t"], links=["l"])))
    assert out.entries is not None
    (e,) = out.entries
    loaded = [x for x in loader.load_file(written(tmp_path, out))[0] if isinstance(x, data.Transaction)]
    booked = next(t for t in loaded if t.narration == "Dinner")
    assert e.content_hash == values.content_hash(booked)
    assert e.key_digest == entry_keys.digest(entry_keys.key_of_text(text(tags=["t"], links=["l"]), root) or "")
    assert (str(e.date), e.flag, e.payee, e.narration, e.tags, e.links) == (
        "2024-02-03",
        "*",
        "Corner Bistro",
        "Dinner",
        ("t",),
        ("l",),
    )
    assert e.postings == (
        effect.Leg("Expenses:Food", "45.00", "USD"),
        effect.Leg("Liabilities:Card", "-45.00", "USD"),  # Beancount filled the amount left out
    )


def test_entries_are_absent_when_the_plan_does_more_than_add_transactions(tmp_path: Path) -> None:
    """Exact or absent: a delete, a replace or a non-transaction insert gives no `entries` (BL-0401), never a
    partial list."""
    root, current = write(tmp_path)
    snapshot = se.Snapshot(current)
    lunch = se.Target(root, 6, datetime.date(2024, 1, 5), "txn")
    note = pr.InsertReq('2024-02-01 note Assets:Cash "n"\n', root)
    for requests in ([pr.DeleteReq(lunch)], [note], [pr.ReplaceReq(lunch, text())]):
        made = pr.produce(snapshot, requests)
        assert isinstance(made, sd.Produced)
        out = ok(contract.prepare(current, made, root, baseline(root), DESKTOP, baseline_sums=beancount_sums(root)))
        assert out.entries is None, requests
        assert out.net_effect is not None


def test_a_delete_has_a_negative_net_effect(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    lunch = se.Target(root, 6, datetime.date(2024, 1, 5), "txn")
    made = pr.produce(se.Snapshot(current), [pr.DeleteReq(lunch)])
    assert isinstance(made, sd.Produced)
    out = ok(contract.prepare(current, made, root, baseline(root), DESKTOP, baseline_sums=beancount_sums(root)))
    assert ours(out.net_effect) == {
        ("Assets:Cash", "USD"): Decimal("10.50"),
        ("Expenses:Food", "USD"): Decimal("-10.50"),
    }


def test_without_baseline_sums_the_net_effect_is_absent(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    made = txn_add.produce(se.Snapshot(current), req(), root)
    assert isinstance(made, sd.Produced)
    out = ok(contract.prepare(current, made, root, baseline(root), DESKTOP))
    assert out.net_effect is None
    assert out.entries is not None


def test_a_sum_that_would_round_refuses_the_step(tmp_path: Path) -> None:
    """INV-06: 64 digits in the exact context; one more refuses (`errors`, `fault`), never a rounded number."""
    root, current = write(tmp_path)
    made = txn_add.produce(se.Snapshot(current), req(), root)
    assert isinstance(made, sd.Produced)
    huge = {("Expenses:Food", "USD"): Decimal("1" + "0" * 63 + ".13")}  # 55.50 minus it needs 66 digits
    out = contract.prepare(current, made, root, baseline(root), DESKTOP, baseline_sums=huge)
    refused(out, "errors", "fault")


def test_the_baseline_sums_of_the_mirrors_rows() -> None:
    rows_ = [("A:B", "USD", "1.50"), ("A:B", "USD", "-0.50"), ("A:C", "EUR", None), ("A:C", "EUR", "2")]
    assert bk.sums_of_rows(rows_) == {("A:B", "USD"): Decimal("1.00"), ("A:C", "EUR"): Decimal(2)}
    big = "9" * 64
    with pytest.raises(decimal.Inexact):  # 65 digits would round in the exact context: never a rounded balance
        bk.sums_of_rows([("A:B", "USD", big), ("A:B", "USD", "0.1")])
    with pytest.raises(decimal.Inexact):
        effect.sums_of_entries(parser.parse_string(f'2024-01-01 * "x"\n  A:B  {big} USD\n  A:B  0.1 USD\n')[0])
    with pytest.raises(TypeError):
        bk.sums_of_rows([("A:B", "USD", 1)])
    with pytest.raises(ArithmeticError):
        bk.sums_of_rows([("A:B", "USD", "1,0")])


def test_the_shipped_producers_are_exactly_the_built_mutators() -> None:
    assert {
        "txn.add": txn_add.produce,
        "data.undo": undo.produce,
        "txn.batch": preview.Resolving(txn_batch.produce),
        "account.edit": account_edit.produce,
        "balance.add": balance_add.produce,
    } == preview.PRODUCERS


# ---- the D1 write corpus ------------------------------------------------------------------------------------------


def corpus_requests(current: Mapping[str, bytes]) -> list[tuple[str, dict[str, Any]]]:
    """Two additions per case on the first two accounts the case opens: one late (after every entry, its card leg left
    out), one on the first open's date (both amounts given; it may break assertions and pads, which the oracle then
    lists)."""
    opens = [e for p, b in current.items() for e in parser.parse_string(b.decode(), p)[0] if isinstance(e, data.Open)]
    first = opens[0]
    second = next(o for o in opens if o.account != first.account)
    commodity = (first.currencies or second.currencies or ["USD"])[0]
    late = req(
        date="2099-01-01",
        narration="s0235 late",
        postings=[leg(first.account, "12.34", commodity), leg(second.account, None, None)],
    )
    early = req(
        date=first.date.isoformat(),
        narration="s0235 early",
        payee=None,
        postings=[leg(first.account, "-7.5", commodity), leg(second.account, "7.5", commodity)],
    )
    return [("late", late), ("early", early)]


def oracle_entry(written_root: str, narration: str) -> tuple[data.Transaction, list[data.Transaction]]:
    """The added transaction as Beancount parses it in the written copy, and the loaded ones at its place."""
    folder = Path(written_root).parent
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.name.endswith(SUFFIXES):
            for e in parser.parse_file(str(path))[0]:
                if isinstance(e, data.Transaction) and e.narration == narration:
                    forget_plugins(folder)
                    loaded = loader.load_file(written_root)[0]
                    forget_plugins(folder)
                    place = (e.meta["filename"], e.meta["lineno"])
                    at = [
                        t
                        for t in loaded
                        if isinstance(t, data.Transaction) and (t.meta.get("filename"), t.meta.get("lineno")) == place
                    ]
                    return e, at
    raise AssertionError(narration)


def booked_leg(p: data.Posting) -> effect.Leg:
    units = p.units
    assert units is not None
    return effect.Leg(p.account, values.number(units.number), units.currency)


def corpus_case(case: str, tmp_path: Path) -> int:
    case_dir = tmp_path / "case"
    shutil.copytree(CORPUS / case, case_dir, ignore=shutil.ignore_patterns("__pycache__"))
    current = {str(p): p.read_bytes() for p in sorted(case_dir.rglob("*")) if p.is_file() and p.name.endswith(SUFFIXES)}
    root = str(case_dir / "main.beancount")
    current = {root: current.pop(root), **current}  # the root first, as the preview's snapshot
    count = 0
    for name, request in corpus_requests(current):
        forget_plugins(case_dir)
        base = baseline(root)
        forget_plugins(case_dir)
        before = beancount_sums(root)
        forget_plugins(case_dir)
        made = txn_add.produce(se.Snapshot(current), request, root)
        assert isinstance(made, sd.Produced), (case, name, made)
        out = contract.prepare(current, made, root, base, DESKTOP, baseline_sums=before)
        assert isinstance(out, contract.Prepared), (case, name, out)
        files = {f.path: f.text for f in out.files}
        expected = oracle_new_errors(case_dir, tmp_path / f"{name}-errors", files)
        assert strip_entries(out.new_errors) == expected, (case, name)
        copy = tmp_path / f"{name}-written"
        shutil.copytree(case_dir, copy)
        for path, t in files.items():
            (copy / Path(path).relative_to(case_dir)).write_bytes(t.encode())
        forget_plugins(case_dir)
        after = beancount_sums(str(copy / "main.beancount"))
        forget_plugins(copy)
        assert ours(out.net_effect) == oracle_deltas(before, after), (case, name)
        parsed, at = oracle_entry(str(copy / "main.beancount"), request["narration"])
        assert out.entries is not None, (case, name)
        (e,) = out.entries
        assert e.key_digest == entry_keys.digest(entry_keys.entry_key(parsed)), (case, name)
        if len(at) == 1:
            assert e.content_hash == values.content_hash(at[0]), (case, name)
            booked = tuple(booked_leg(p) for p in at[0].postings)
            assert e.postings == booked, (case, name)
        else:
            assert e.content_hash is None, (case, name)
        count += 1
    return count


def test_the_d1_corpus_additions_match_beancounts_errors_balances_and_entry(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Every `load` case of the D1 write corpus (no parametrize: a case cannot be switched off by an empty list); the
    counts are the population recorded in the S0235 journal's Hand-off."""
    failures: list[str] = []
    runs = 0
    for case in LOAD_CASES:
        try:
            runs += corpus_case(case, tmp_path_factory.mktemp(case))
        except AssertionError as e:
            failures.append(f"{case}: {e}")
    assert failures == []
    assert (len(LOAD_CASES), runs) == (17, 34)


# -- S0236 (BL-0400's must-dos): names admit no invisible or look-alike code point; the amount's digits and sign ------

INVISIBLE_IN_NAMES: list[tuple[str, str]] = [
    ("a zero-width joiner suffix", "\u200d"),
    ("a zero-width non-joiner suffix", "\u200c"),
    ("the combining grapheme joiner U+034F", "\u034f"),
    ("the variation selector U+FE0F", "\ufe0f"),
    ("the variation selector U+E0100", "\U000e0100"),
    ("the Hangul filler U+3164", "\u3164"),
    ("the half-width Hangul filler U+FFA0", "\uffa0"),
    ("the Hangul choseong filler U+115F", "\u115f"),
    ("the Braille blank U+2800", "\u2800"),
]
"""DS-F6's must-not-pass code points (S0235 round 2; the orchestrator's correction of 2026-12-04): each is refused in
an account and in a commodity, at the end of the name, by the shape check."""


def _named(account: str = "Expenses:Food", commodity: str = "USD") -> dict[str, Any]:
    return req(postings=[leg(account, "1.00", commodity), leg("Liabilities:Card", None, None)])


@pytest.mark.parametrize(("why", "char"), INVISIBLE_IN_NAMES, ids=[w for w, _ in INVISIBLE_IN_NAMES])
@pytest.mark.parametrize("where", ["account", "commodity"])
def test_a_name_with_an_invisible_or_look_alike_code_point_is_refused_by_the_shape(
    why: str, char: str, where: str
) -> None:
    asked = _named(account="Expenses:Food" + char) if where == "account" else _named(commodity="USD" + char)
    out = txn_add.request_of(asked)
    assert isinstance(out, se.Refusal), (why, where)
    assert out.reason == se.Reason.BAD_REQUEST
    assert "invisible" in out.detail, out.detail


def test_a_name_not_in_nfc_is_refused_by_the_shape() -> None:
    """An NFD spelling of `Expenses:Caf\u00e9` (e + U+0301) looks the same as the NFC one a ledger opens, and is another
    name to Beancount: refused, never normalized."""
    nfd = unicodedata.normalize("NFD", "Expenses:Caf\u00e9")
    assert nfd != "Expenses:Caf\u00e9"
    out = txn_add.request_of(_named(account=nfd))
    assert isinstance(out, se.Refusal)
    assert out.reason == se.Reason.BAD_REQUEST
    assert "NFC" in out.detail, out.detail


def test_an_nfc_name_with_letters_beyond_ascii_passes_the_shape() -> None:
    """The rule refuses invisible code points and other spellings, not scripts: an NFC accented name and a Devanagari
    one (whose vowel signs are combining marks with a glyph) pass."""
    for account in (
        "Expenses:Caf\u00e9",
        "Expenses:\u0916\u093e\u0928\u093e",
        "Expenses:\u0939\u093f\u0902\u0926\u0940",
    ):
        assert isinstance(txn_add.request_of(_named(account=account)), txn_build.Txn), account


@pytest.mark.parametrize(("why", "char"), INVISIBLE_IN_NAMES[:2], ids=["zwj", "zwnj"])
def test_the_joiners_stay_allowed_in_payee_and_narration(why: str, char: str) -> None:
    assert isinstance(txn_add.request_of(req(payee="Shop" + char, narration="a" + char + "b")), txn_build.Txn), why


def test_an_amount_of_more_than_the_exact_contexts_digits_is_refused_by_the_shape() -> None:
    """S0235 round 2 (V2-F1): more than 64 digits never reaches the sums (a `fault` there); 64 pass the shape."""
    for amount in ("9" * 65, "-" + "9" * 65, "1." + "0" * 64, "9" * 200):
        out = txn_add.request_of(req(postings=[leg(amount=amount), leg("Liabilities:Card", None, None)]))
        assert isinstance(out, se.Refusal), amount
        assert out.reason == se.Reason.BAD_REQUEST
        assert "64 digits" in out.detail, out.detail
    for amount in ("9" * 64, "-" + "9" * 32 + "." + "9" * 32):
        asked = req(postings=[leg(amount=amount), leg("Liabilities:Card", None, None)])
        assert isinstance(txn_add.request_of(asked), txn_build.Txn), amount


@pytest.mark.parametrize("amount", ["-0", "-0.00", "-000", "-0.0"])
def test_a_negative_zero_is_refused_by_the_shape_with_its_own_text(amount: str) -> None:
    """S0235 round 2 (V2-F2): Beancount books `-0.00` as `0.00`, so the written amount could never be the booked one;
    refused with words that say why (accepting it as zero would write other text than given)."""
    out = txn_add.request_of(req(postings=[leg(amount=amount), leg("Liabilities:Card", None, None)]))
    assert isinstance(out, se.Refusal), amount
    assert out.reason == se.Reason.BAD_REQUEST
    assert "zero" in out.detail, out.detail


@pytest.mark.parametrize("amount", ["0", "0.00", "-0.01", "-10"])
def test_a_zero_or_a_negative_amount_is_planned(amount: str, tmp_path: Path) -> None:
    root, current = write(tmp_path)
    ok(prepare(root, current, req(postings=[leg(amount=amount), leg("Liabilities:Card", None, None)])))


# -- S1021 (BL-0493, broad review R-19): `txn.add` over the one transaction builder, without its caps -----------------


def test_s1021_a_transaction_past_the_old_caps_is_planned_and_reads_back(tmp_path: Path) -> None:
    """The owner's Q3 (2026-12-10, "Remove all four"): 150 postings and a payee and narration of 1,500 characters are
    planned, and Beancount's own parse of the written file holds them as asked (INV-02)."""
    root, current = write(tmp_path)
    legs = [leg("Expenses:Food", "0.30", "USD") for _ in range(149)]
    asked = req(payee="p" * 1500, narration="n" * 1500, postings=[*legs, leg("Liabilities:Card", None, None)])
    out = ok(prepare(root, current, asked))
    parsed = [e for e in parser.parse_file(written(tmp_path, out))[0] if isinstance(e, data.Transaction) and e.payee]
    added = next(t for t in parsed if t.narration == "n" * 1500)
    assert added.payee == "p" * 1500
    assert len(added.postings) == 150
    assert out.entries is not None
    assert len(out.entries[0].postings) == 150


def _builder_request(asked: Mapping[str, Any]) -> dict[str, Any]:
    """The builder's request a `txn.add` request means: each posting's `amount` is its `units` (A-3's Q1 (b))."""
    return {
        **{k: v for k, v in asked.items() if k != "postings"},
        "postings": [
            {"account": p["account"], "units": p["amount"], "commodity": p["commodity"]} for p in asked["postings"]
        ],
    }


@pytest.mark.parametrize(
    "over",
    [
        {},
        {"payee": None},
        {"payee": ""},
        {"flag": "!", "tags": ["trip", "food"], "links": ["inv-7"]},
        {"payee": 'Joe "the" Cook', "narration": "a \\ b"},
        {
            "postings": [
                {"account": "Expenses:Food", "amount": "45.000", "commodity": "USD"},
                {"account": "Liabilities:Card", "amount": "-45.000", "commodity": "USD"},
            ]
        },
    ],
)
def test_s1021_txn_add_writes_through_the_one_builder(over: dict[str, Any], tmp_path: Path) -> None:
    """R-19: the text `txn.add` inserts is the one builder's (`txn_build.build`) for the same transaction, byte for
    byte; `txn_add` keeps no text writer, read-back, posting value or cap of its own."""
    root, current = write(tmp_path)
    asked = req(**over)
    made = txn_add.produce(se.Snapshot(current), asked, root)
    assert isinstance(made, sd.Produced), made
    built = txn_build.build(_builder_request(asked), root)
    assert not isinstance(built, se.Refusal), built
    (edit,) = made.plan.edits
    assert isinstance(edit, se.Insert)
    assert edit.text == built[1]
    for gone in ("text_of", "matches", "Request", "Leg", "MAX_TEXT", "MAX_POSTINGS", "quoted", "safe_text"):
        assert not hasattr(txn_add, gone), gone


@pytest.mark.parametrize("flag", [["*"], {"f": 1}, 42, None])
def test_s1021_a_flag_of_another_type_is_refused_never_a_fault(flag: object, tmp_path: Path) -> None:
    """D5: a flag that is not text is the caller's error (`bad_request`), never a `TypeError` in the producer."""
    root, current = write(tmp_path)
    out = txn_add.produce(se.Snapshot(current), req(flag=flag), root)
    assert isinstance(out, se.Refusal), flag
    assert out.reason == se.Reason.BAD_REQUEST
