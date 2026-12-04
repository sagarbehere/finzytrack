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
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

import beancount.core.realization as realization
import pytest
from beancount import loader
from beancount.core import data
from beancount.parser import parser

from ledger_engine.ledger import contract, preview
from ledger_engine.ledger.core import effect, entry_keys, txn_add
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.core import rows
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


def beancount_sums(root: str) -> effect.Sums:
    """Independent of `core.effect`: Beancount's own loader and its realization, each account's balance per
    commodity (the units of every position)."""
    entries, _, _ = loader.load_file(root)
    out: effect.Sums = {}

    def walk(real: realization.RealAccount) -> None:
        for pos in real.balance:
            key = (real.account, pos.units.currency)
            assert pos.units.number is not None
            out[key] = out.get(key, Decimal(0)) + pos.units.number
        for child in list(real.values()):
            walk(child)

    walk(realization.realize(entries))
    return out


def oracle_deltas(before: effect.Sums, after: effect.Sums) -> dict[tuple[str, str], Decimal]:
    keys = set(before) | set(after)
    deltas = {k: after.get(k, Decimal(0)) - before.get(k, Decimal(0)) for k in keys}
    return {k: v for k, v in deltas.items() if v != 0}


def ours(net: tuple[effect.Delta, ...] | None) -> dict[tuple[str, str], Decimal]:
    assert net is not None
    return {(d.account, d.commodity): Decimal(d.delta) for d in net}


def prepare(
    root: str, current: Mapping[str, bytes], request: Mapping[str, Any]
) -> contract.Prepared | contract.Refused:
    made = txn_add.produce(se.Snapshot(current), request)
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
    r = txn_add.request_of(req(**over))
    assert isinstance(r, txn_add.Request), r
    return txn_add.text_of(r)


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
    ("a text too long", req(narration="x" * (txn_add.MAX_TEXT + 1))),
    ("a narration that is not text", req(narration=None)),
    ("a tag with a space", req(tags=["a b"])),
    ("a tag twice", req(tags=["a", "a"])),
    ("a link that is not text", req(links=[1])),
    ("one posting", req(postings=[leg()])),
    ("too many postings", req(postings=[leg()] * (txn_add.MAX_POSTINGS + 1))),
    (
        "two amounts left out",
        req(postings=[leg(), leg("Assets:Cash", None, None), leg("Liabilities:Card", None, None)]),
    ),
    ("an amount without its commodity", req(postings=[leg(commodity=None), leg("Assets:Cash")])),
    ("a commodity without an amount", req(postings=[leg(amount=None), leg("Assets:Cash")])),
    ("a posting key too many", req(postings=[{**leg(), "price": "1"}, leg("Assets:Cash")])),
    ("an account with a space", req(postings=[leg("Expenses:Food Out"), leg("Assets:Cash")])),
    ("an amount with a space", req(postings=[leg(amount="1 000"), leg("Assets:Cash")])),
    ("an amount given as a number", req(postings=[{**leg(), "amount": 1}, leg("Assets:Cash")])),
    ("postings not a list", req(postings={"a": 1})),
    ("a comment in the account", req(postings=[leg("Expenses:Food;x"), leg("Assets:Cash")])),
]
"""Each refused by the request's shape, before any text is made."""

UNREAD_REQUESTS: list[tuple[str, dict[str, Any]]] = [
    ("an account Beancount's grammar refuses", req(postings=[leg("Expenses:food"), leg("Assets:Cash")])),
    ("an account outside the default roots", req(postings=[leg("Spending:Food"), leg("Assets:Cash")])),
    ("a commodity Beancount's grammar refuses", req(postings=[leg(commodity="usd"), leg("Assets:Cash")])),
    ("an amount with an exponent", req(postings=[leg(amount="1e2"), leg("Assets:Cash")])),
    ("an amount that is an expression", req(postings=[leg(amount="(1+2)"), leg("Assets:Cash")])),
    ("an amount that is two numbers", req(postings=[leg(amount="1-2"), leg("Assets:Cash")])),
    ("an amount that is not a number", req(postings=[leg(amount="abc"), leg("Assets:Cash")])),
]
"""Each passes the shape and is refused because Beancount does not read the text back as the request (`matches`)."""


@pytest.mark.parametrize(
    ("why", "asked"), BAD_REQUESTS + UNREAD_REQUESTS, ids=[w for w, _ in BAD_REQUESTS + UNREAD_REQUESTS]
)
def test_a_request_that_is_not_one_valid_transaction_is_refused_and_nothing_is_planned(
    why: str, asked: dict[str, Any], tmp_path: Path
) -> None:
    _, current = write(tmp_path)
    out = txn_add.produce(se.Snapshot(current), asked)
    assert isinstance(out, se.Refusal), (why, out)
    assert out.reason == se.Reason.BAD_REQUEST, (why, out)


@pytest.mark.parametrize(("why", "asked"), UNREAD_REQUESTS, ids=[w for w, _ in UNREAD_REQUESTS])
def test_the_unread_requests_pass_the_shape_check(why: str, asked: dict[str, Any]) -> None:
    """The must-not-pass list above is refused by `matches`, Beancount's reading, not by the shape alone."""
    assert isinstance(txn_add.request_of(asked), txn_add.Request), why


def test_matches_refuses_a_text_read_otherwise() -> None:
    """`matches` itself (its must-not-pass): each field Beancount reads differently from the request is refused."""
    r = txn_add.request_of(req())
    assert isinstance(r, txn_add.Request)
    good = txn_add.text_of(r)

    def read(t: str) -> bool:
        entries, errors, _ = parser.parse_string(t)
        return txn_add.matches(entries, errors, t, r)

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


def test_a_ledger_with_custom_root_names_is_refused(tmp_path: Path) -> None:
    """Stated limit (BL-0402, refuse first): the text is read alone with Beancount's default root names, so an
    account under a renamed root is refused, never written as text Beancount would read otherwise."""
    root, current = write(tmp_path)
    body = 'option "name_assets" "Activos"\n2024-01-01 open Activos:Caja\n' + MAIN.replace(
        "Assets:Cash", "Activos:Caja"
    )
    Path(root).write_text(body)
    current[root] = body.encode()
    out = prepare(root, current, req(postings=[leg("Expenses:Food", "1.00"), leg("Activos:Caja", None, None)]))
    refused(out, "plan", "bad_request")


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
    assert e.content_hash == rows.content_hash(booked)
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
    made = txn_add.produce(se.Snapshot(current), req())
    assert isinstance(made, sd.Produced)
    out = ok(contract.prepare(current, made, root, baseline(root), DESKTOP))
    assert out.net_effect is None
    assert out.entries is not None


def test_a_sum_that_would_round_refuses_the_step(tmp_path: Path) -> None:
    """INV-06: 64 digits in the exact context; one more refuses (`errors`, `fault`), never a rounded number."""
    root, current = write(tmp_path)
    made = txn_add.produce(se.Snapshot(current), req())
    assert isinstance(made, sd.Produced)
    huge = {("Expenses:Food", "USD"): Decimal("1" + "0" * 63 + ".13")}  # 55.50 minus it needs 66 digits
    out = contract.prepare(current, made, root, baseline(root), DESKTOP, baseline_sums=huge)
    refused(out, "errors", "fault")


def test_the_baseline_sums_of_the_mirrors_rows() -> None:
    rows_ = [("A:B", "USD", "1.50"), ("A:B", "USD", "-0.50"), ("A:C", "EUR", None), ("A:C", "EUR", "2")]
    assert effect.sums_of_rows(rows_) == {("A:B", "USD"): Decimal("1.00"), ("A:C", "EUR"): Decimal(2)}
    big = "9" * 64
    with pytest.raises(decimal.Inexact):  # 65 digits would round in the exact context: never a rounded balance
        effect.sums_of_rows([("A:B", "USD", big), ("A:B", "USD", "0.1")])
    with pytest.raises(decimal.Inexact):
        effect.sums_of_entries(parser.parse_string(f'2024-01-01 * "x"\n  A:B  {big} USD\n  A:B  0.1 USD\n')[0])
    with pytest.raises(TypeError):
        effect.sums_of_rows([("A:B", "USD", 1)])
    with pytest.raises(ArithmeticError):
        effect.sums_of_rows([("A:B", "USD", "1,0")])


def test_the_shipped_producers_are_exactly_the_built_mutators() -> None:
    assert {"txn.add": txn_add.produce} == preview.PRODUCERS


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
    return effect.Leg(p.account, rows.number(units.number), units.currency)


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
        made = txn_add.produce(se.Snapshot(current), request)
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
            assert e.content_hash == rows.content_hash(at[0]), (case, name)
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
