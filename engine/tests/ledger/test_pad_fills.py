"""What a plan's pads fill, as Beancount's own load of the plan says (S2000 fix round 3; `contract.Prepared.pads`,
`ledger_engine.ledger.core.pads`; the owner, 2026-12-16: "Warn from Beancount's own pad entries (Recommended)" and
"Refuse, same as a new pad (Recommended)").

Beancount's `pad` stays active on its account until the account's next `pad`, and fills the next failing check of every
commodity on the account and the accounts under it: its padding transactions (flag `P`) carry the pad's place in their
meta and the check's place in their postings' meta. The plan's fills are those padding transactions whose pad or whose
check the plan inserted, each with the pad's date, account and source, the amount and commodity, and the check's
account and date. Expected values are Beancount's rule worked by hand from the ledgers below.
"""

from __future__ import annotations

import datetime
from collections.abc import Callable
from pathlib import Path

import pytest
from beancount import loader
from beancount.parser import parser

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import balance_edit, pads
from ledger_engine.ledger.core import source_edit as se
from tests.beancount_text import escaped
from tests.ledger.balance_add_support import MAIN, amt, prepare, req, write
from tests.ledger.contract_support import ok, refused

pytestmark = [pytest.mark.inv("INV-22")]

PAD = "Equity:Adjustments"
TWO = (
    'option "operating_currency" "EUR"\n'
    "2024-01-01 open Assets:Bank\n"
    "2024-01-01 open Equity:Adjustments\n"
    "2024-01-01 open Equity:Old\n"
    "2024-01-01 open Income:Salary\n"
    "\n"
    '2024-01-05 * "Employer" "pay"\n'
    "  Assets:Bank  100.00 EUR\n"
    "  Income:Salary  -100.00 EUR\n"
    '2024-01-05 * "Employer" "pay"\n'
    "  Assets:Bank  50.00 USD\n"
    "  Income:Salary  -50.00 USD\n"
)
D = datetime.date


def claim(path: str) -> str:
    """A `filename:` metadata line naming `path`, written so Beancount reads back `path` itself: its lexer unescapes a
    string (`\\t` is a tab, `\\U` is `U`), so a Windows path's backslashes are doubled (`tests.beancount_text`). Checked
    here, so a claim the product never sees cannot make a test pass or fail by accident (S1076: the claims were read
    as other paths on Windows)."""
    line = f'  filename: "{escaped(path)}"\n'
    read, _, _ = parser.parse_string(f'2024-01-01 note Assets:A "x"\n{line}')
    assert [e.meta["filename"] for e in read] == [path]
    return line


def claiming_folder(tmp_path: Path) -> Path:
    """The ledger's folder, its name holding a backslash: on macOS and Linux a character of the name, on Windows a
    separator, so on every OS the root's path holds one and a claim must be written escaped to name it (S1076)."""
    folder = tmp_path / "L\\tab"
    folder.mkdir(parents=True)
    return folder


def fills(tmp_path: Path, main: str, **asked: object) -> tuple[pads.Fill, ...]:
    root, current = write(tmp_path, main=main)
    return ok(prepare(root, current, req(**asked))).pads


def test_a_new_pad_filling_its_own_check_is_listed_as_both_new(tmp_path: Path) -> None:
    got = fills(tmp_path, TWO, amounts=[amt("130.00")], pad_from=PAD)
    assert got == (
        pads.Fill(D(2024, 1, 31), "Assets:Bank", PAD, "30.00", "EUR", "Assets:Bank", D(2024, 2, 1), True, True),
    )


def test_a_new_pad_also_fills_a_later_failing_check_of_another_commodity(tmp_path: Path) -> None:
    """Red team RF-1's A: the EUR check agrees, the pad fills the later USD check (70.00 against 50.00): +20.00."""
    main = TWO + "2024-03-10 balance Assets:Bank  70.00 USD\n"
    got = fills(tmp_path, main, amounts=[amt("100.00")], pad_from=PAD)
    assert got == (
        pads.Fill(D(2024, 1, 31), "Assets:Bank", PAD, "20.00", "USD", "Assets:Bank", D(2024, 3, 10), True, False),
    )


def test_a_new_pad_taking_over_an_older_pads_fill_is_listed(tmp_path: Path) -> None:
    """Red team RF2-1 (and X3): an older pad filled the later USD check; the new pad, after it, now does. Its fill is
    listed (the net balance change is zero, so only the padding entries say it)."""
    main = (
        TWO
        + "2024-01-10 pad Assets:Bank Equity:Old\n"
        + "2024-01-15 balance Assets:Bank  100.00 EUR\n"
        + "2024-03-10 balance Assets:Bank  70.00 USD\n"
    )
    got = fills(tmp_path, main, amounts=[amt("100.00")], pad_from=PAD)
    assert got == (
        pads.Fill(D(2024, 1, 31), "Assets:Bank", PAD, "20.00", "USD", "Assets:Bank", D(2024, 3, 10), True, False),
    )


def test_an_older_active_pad_filling_a_new_check_without_a_pad_is_listed(tmp_path: Path) -> None:
    """Verifier X1: the check is proposed without a pad; the account's older pad is still active for USD (its own
    checks never named USD), so Beancount fills the new USD check from it."""
    main = TWO + "2024-01-10 pad Assets:Bank Equity:Old\n" + "2024-01-15 balance Assets:Bank  100.00 EUR\n"
    got = fills(tmp_path, main, amounts=[amt("80.00", "USD")])
    assert got == (
        pads.Fill(
            D(2024, 1, 10), "Assets:Bank", "Equity:Old", "30.00", "USD", "Assets:Bank", D(2024, 2, 1), False, True
        ),
    )


def test_a_pad_on_a_parent_filling_a_sub_accounts_later_check_names_both(tmp_path: Path) -> None:
    main = (
        'option "operating_currency" "EUR"\n'
        "2024-01-01 open Assets:H\n"
        "2024-01-01 open Assets:H:X\n"
        "2024-01-01 open Equity:Adjustments\n"
        "2024-01-01 open Income:Salary\n"
        '2024-01-05 * "in"\n'
        "  Assets:H:X  80.00 EUR\n"
        "  Income:Salary  -80.00 EUR\n"
        '2024-01-05 * "in"\n'
        "  Assets:H:X  40.00 USD\n"
        "  Income:Salary  -40.00 USD\n"
        "2024-03-10 balance Assets:H:X  45.00 USD\n"
    )
    got = fills(tmp_path, main, account="Assets:H", amounts=[amt("80.00")], pad_from=PAD)
    assert got == (
        pads.Fill(D(2024, 1, 31), "Assets:H", PAD, "5.00", "USD", "Assets:H:X", D(2024, 3, 10), True, False),
    )


PARENT = (
    'option "operating_currency" "EUR"\n'
    "2024-01-01 open Assets:H\n"
    "2024-01-01 open Equity:Adjustments\n"
    "2024-01-01 open Income:Salary\n"
    '2024-01-05 * "in"\n'
    "  Assets:H  80.00 EUR\n"
    "  Income:Salary  -80.00 EUR\n"
)


def test_a_parents_pad_reaches_a_sub_account_opened_after_it(tmp_path: Path) -> None:
    """The fact behind counting a sub-account opened after the pad's day (S2000 round 5, owner 2026-12-17: "Count only
    open ones (Recommended)"; the finance red team's PR3): Beancount's pad stays active and fills the later check of a
    sub-account opened after it, booking the fill on the parent."""
    main = PARENT + '2024-03-01 open Assets:H:Late\n2024-03-02 * "in"\n  Assets:H:Late  40.00 USD\n  Income:Salary\n'
    main += "2024-03-10 balance Assets:H:Late  45.00 USD\n"
    got = fills(tmp_path, main, account="Assets:H", amounts=[amt("80.00")], pad_from=PAD)
    assert got == (
        pads.Fill(D(2024, 1, 31), "Assets:H", PAD, "5.00", "USD", "Assets:H:Late", D(2024, 3, 10), True, False),
    )


def test_a_parents_pad_reaches_no_sub_account_closed_by_its_day(tmp_path: Path) -> None:
    """The fact behind not counting a sub-account closed by the pad's day (red team RF4-2): its last valid check is
    dated on or before its close, and a check on the pad's own day sorts before the pad, so the pad fills only the
    parent's own check."""
    main = PARENT + "2024-01-01 open Assets:H:Old\n2024-01-31 balance Assets:H:Old  0.00 EUR\n"
    main += "2024-01-31 close Assets:H:Old\n"
    got = fills(tmp_path, main, account="Assets:H", amounts=[amt("85.00")], pad_from=PAD)
    assert got == (pads.Fill(D(2024, 1, 31), "Assets:H", PAD, "5.00", "EUR", "Assets:H", D(2024, 2, 1), True, True),)


def test_no_fill_when_no_pad_reaches_the_plan(tmp_path: Path) -> None:
    assert fills(tmp_path, TWO, amounts=[amt("100.00")]) == ()
    old_fill = TWO + "2024-01-10 pad Assets:Bank Equity:Old\n" + "2024-01-15 balance Assets:Bank  110.00 EUR\n"
    (tmp_path / "b").mkdir()
    assert fills(tmp_path / "b", old_fill, amounts=[amt("110.00")]) == ()  # the older pad's fill is not the plan's


def test_a_transaction_the_ledger_flags_p_itself_is_no_fill(tmp_path: Path) -> None:
    """Beancount's padding flag `P` may also be written by hand on a transaction: it is no pad's fill, never a fault
    (the producers' property found it: a generated ledger's `P` transaction refused every plan)."""
    main = TWO + '2024-01-06 P "by hand"\n  Assets:Bank  1.00 EUR\n  Income:Salary  -1.00 EUR\n'
    assert fills(tmp_path, main, amounts=[amt("101.00")]) == ()


# ---- which lines the plan inserted (finance red team RF3-1, RF3-2; verifier F2) ------------------------------------


def test_an_older_pad_on_the_last_line_of_a_file_without_a_final_newline_stays_older(tmp_path: Path) -> None:
    """RF3-1: the append to a file with no final newline begins inside its old last line; that line (the account's
    older pad) is not the plan's, so the fill is an older pad's fill of the new check (advice or refusal), never the
    check's own."""
    main = TWO + "2024-01-10 pad Assets:Bank Equity:Old"  # no final newline
    got = fills(tmp_path, main, amounts=[amt("80.00", "USD")])
    assert got == (
        pads.Fill(
            D(2024, 1, 10), "Assets:Bank", "Equity:Old", "30.00", "USD", "Assets:Bank", D(2024, 2, 1), False, True
        ),
    )


def test_an_older_check_on_the_last_line_without_a_final_newline_is_not_the_plans(tmp_path: Path) -> None:
    """RF3-2: an older pad fills the file's last line, an older check; a new check elsewhere does not make that fill
    the plan's."""
    main = TWO + "2024-01-10 pad Assets:Bank Equity:Old\n2024-01-15 balance Assets:Bank  110.00 EUR"
    assert fills(tmp_path, main, account="Assets:Bank", amounts=[amt("50.00", "USD")]) == ()


@pytest.mark.parametrize(
    ("text", "splice", "expected"),
    [
        # an append after a final newline: the blank line before the entry is not counted, the entry's lines are
        ("a\nb\n", se.Splice(4, 4, "", "\nc\nd\n", 4), {4, 5}),
        # an append to a file with no final newline begins inside line 2: line 2 is not the plan's
        ("a\nb", se.Splice(3, 3, "", "\n\nc\n", 3), {4}),
        ("a\r\nb", se.Splice(4, 4, "", "\r\n\r\nc\r\n", 4), {4}),
        # an insert before an existing line: that line (after the insert) is not the plan's (verifier F2)
        ("a\nz\n", se.Splice(2, 2, "", "c\n\n", 2), {2}),
        ("a\n", se.Splice(2, 2, "", "", 2), set[int]()),
    ],
)
def test_the_inserted_lines_are_the_new_entries_lines_only(text: str, splice: se.Splice, expected: set[int]) -> None:
    new = text[: splice.start] + splice.new + text[splice.end :]
    assert pads.inserted_lines({"/L/main": new}, {"/L/main": (splice,)}) == {("/L/main", n) for n in expected}


# ---- Beancount's padding as it states it (S1070, broad review BR-8: A-1, A-2) ----------------------------------------


def test_a_check_whose_lineno_a_user_line_sets_is_told(tmp_path: Path) -> None:
    """Broad review A-1: an older pad fills an older check that carries a user's `lineno:` line (its place is not
    Beancount's own line). The padding's postings carry that same place, so the older pad's fill of the new USD check is
    listed as before, never a fault."""
    main = TWO + "2024-01-10 pad Assets:Bank Equity:Old\n" + "2024-01-15 balance Assets:Bank  110.00 EUR\n  lineno: 7\n"
    got = fills(tmp_path, main, amounts=[amt("80.00", "USD")])
    assert got == (
        pads.Fill(
            D(2024, 1, 10), "Assets:Bank", "Equity:Old", "30.00", "USD", "Assets:Bank", D(2024, 2, 1), False, True
        ),
    )


SHARED_PLACE = (
    TWO.replace("2024-01-01 open Income:Salary\n", "2024-01-01 open Income:Salary\n2024-01-01 open Assets:Cash\n")
    + "2024-03-10 balance Assets:Bank  70.00 USD\n  lineno: 50\n"
    + "2024-03-11 balance Assets:Cash  0.00 USD\n  lineno: 50\n"
)
"""Two USD checks of two accounts that claim one line (50): a padding at that place cannot say which it fills."""


def test_a_fill_of_the_plans_pad_whose_check_is_not_told_is_refused_by_name(tmp_path: Path) -> None:
    """The new pad also fills the later USD check, which shares its place with Assets:Cash's check: the fill the plan
    needs is unknown, so the plan is refused by name (`fills_unknown`), never a fault and never the first or last."""
    root, current = write(tmp_path, main=SHARED_PLACE)
    got = prepare(root, current, req(amounts=[amt("100.00")], pad_from=PAD))
    assert refused(got, "errors", "fills_unknown").path is None


def test_a_padding_the_plan_does_not_touch_is_not_read_even_when_not_told(tmp_path: Path) -> None:
    """An older pad fills the shared-place USD check (untold); a check on another account with no pad does not touch
    that padding, so it is not read and the plan prepares (before S1070 every such plan was a fault)."""
    main = SHARED_PLACE.replace("2024-03-10 balance", "2024-02-15 pad Assets:Bank Equity:Old\n2024-03-10 balance")
    main += "2024-01-01 open Assets:Other\n"
    got = fills(tmp_path, main, account="Assets:Other", amounts=[amt("0.00")])
    assert got == ()


# ---- S1070 fix round 1 (verifier V2, V3; red team RT1-3) ------------------------------------------------------------

LINES = "2020-01-01 open Assets:Cash\n2020-01-01 open Assets:Bank\n2020-01-01 open Equity:Opening\n"  # lines 1-3


def _loaded(text: str) -> list[port.Directive]:
    entries, _, _ = loader.load_string(text)
    return entries


def test_a_watched_pads_untold_fill_is_refused() -> None:
    """V2: a fill the plan needs because its pad's account is watched (`balance.edit`/`delete`), not because it
    inserted it, whose check is not told: refused, never skipped."""
    entries = _loaded(
        LINES
        + "2020-01-02 pad Assets:Cash Equity:Opening\n"
        + "2020-01-05 balance Assets:Cash  100.00 USD\n  lineno: 50\n"
        + "2020-01-06 balance Assets:Bank  0.00 USD\n  lineno: 50\n"
    )
    with pytest.raises(pads.FillsUnknown):
        pads.plan_fills(entries, frozenset(), frozenset({"Assets:Cash"}))
    assert pads.plan_fills(entries, frozenset(), frozenset({"Assets:Bank"})) == ()  # not watched: not read


def test_the_plans_own_check_at_a_place_another_check_claims_is_refused() -> None:
    """V2: the plan's check (line 5, Beancount's own place) and an older check whose `lineno: 5` claims it."""
    entries = _loaded(
        LINES
        + "2020-01-02 pad Assets:Cash Equity:Opening\n"  # line 4
        + "2020-01-05 balance Assets:Cash  100.00 USD\n"  # line 5: the plan's
        + "2020-01-06 balance Assets:Bank  0.00 USD\n  lineno: 5\n"
    )
    with pytest.raises(pads.FillsUnknown):
        pads.plan_fills(entries, frozenset({("<string>", 5)}), frozenset())


def test_the_plans_pad_is_new_whichever_of_its_twins_comes_first() -> None:
    """V3: a user's pad whose `lineno: 5` claims the plan's pad's line, alike in day, account and source, comes first
    among the padding's pads; the plan's pad is still the padding's, so its fill is listed as the plan's."""
    entries = _loaded(
        "2020-01-01 open Assets:Cash\n2020-01-01 open Equity:Opening\n"  # lines 1-2
        "2020-01-02 pad Assets:Cash Equity:Opening\n  lineno: 5\n"  # lines 3-4
        "2020-01-02 pad Assets:Cash Equity:Opening\n"  # line 5: the plan's
        "2020-01-05 balance Assets:Cash  50.00 USD\n"
    )
    got = pads.plan_fills(entries, frozenset({("<string>", 5)}), frozenset())
    assert [(f.amount, f.new_pad, f.new_check) for f in got] == [("50.00", True, False)]


@pytest.mark.parametrize("claimed", ["pad", "check"])
def test_an_older_entry_whose_filename_line_claims_the_plans_line_is_refused(tmp_path: Path, claimed: str) -> None:
    """RT1-3: an older pad (or check) in an included file whose `filename:` line names the root file, at the very line
    the plan's new pad (or check) lands on there: two entries claim one line the plan wrote, so which is the plan's is
    not told, and the plan is refused by name (before S1070's round 1 the older one counted as the plan's: false
    advice)."""
    folder = claiming_folder(tmp_path)
    root = str(folder / "main.beancount")
    main = (
        'option "operating_currency" "EUR"\ninclude "bank.beancount"\n'  # the plan appends at line 4 (pad), 6 (check)
    )
    older = (
        "2024-01-10 pad Assets:Savings Equity:Old\n" + claim(root)  # line 4 of bank.beancount
        if claimed == "pad"
        else "2024-01-10 pad Assets:Savings Equity:Old\n; x\n"
        + "2024-01-15 balance Assets:Savings  50.00 USD\n"  # line 6 of bank.beancount
        + claim(root)
    )
    bank = (
        "2024-01-01 open Assets:Savings\n2024-01-01 open Equity:Old\n2024-01-01 open Assets:Bank EUR,USD\n"
        + older
        + ("" if claimed == "check" else "2024-01-15 balance Assets:Savings  50.00 EUR\n")
        + "2024-01-01 open Equity:Adjustments\n2024-01-01 open Income:Salary\n"
        + '2024-01-05 * "Employer" "pay"\n  Assets:Bank  100.00 EUR\n  Income:Salary  -100.00 EUR\n'
    )
    (folder / "main.beancount").write_text(main)
    (folder / "bank.beancount").write_text(bank)
    current = {str(folder / n): (folder / n).read_bytes() for n in ("main.beancount", "bank.beancount")}
    got = prepare(root, current, req(amounts=[amt("130.00")], pad_from=PAD))
    assert refused(got, "errors", "fills_unknown").path is None


def test_an_older_pad_claiming_a_blank_line_inside_the_plan_is_not_the_plans(tmp_path: Path) -> None:
    """RT1-3's near miss: the older pad's `filename:` line names the root file at line 5, the blank line between the
    plan's pad (4) and check (6); no entry of the plan's begins there, so the older pad is not the plan's: its fill
    of its own check is not listed, and the plan prepares."""
    folder = claiming_folder(tmp_path)
    root = str(folder / "main.beancount")
    (folder / "main.beancount").write_text('option "operating_currency" "EUR"\ninclude "bank.beancount"\n')
    (folder / "bank.beancount").write_text(
        "2024-01-01 open Assets:Savings\n2024-01-01 open Equity:Old\n2024-01-01 open Assets:Bank EUR,USD\n"
        "; x\n"
        "2024-01-10 pad Assets:Savings Equity:Old\n"
        + claim(root)  # line 5 of bank.beancount
        + "2024-01-15 balance Assets:Savings  50.00 EUR\n"
        "2024-01-01 open Equity:Adjustments\n2024-01-01 open Income:Salary\n"
        '2024-01-05 * "Employer" "pay"\n  Assets:Bank  100.00 EUR\n  Income:Salary  -100.00 EUR\n'
    )
    current = {str(folder / n): (folder / n).read_bytes() for n in ("main.beancount", "bank.beancount")}
    got = ok(prepare(root, current, req(amounts=[amt("130.00")], pad_from=PAD))).pads
    assert [(f.account, f.amount, f.new_pad, f.new_check) for f in got] == [("Assets:Bank", "30.00", True, True)]


@pytest.mark.parametrize(
    ("text", "lines", "expected"),
    [
        ("a\n\n2024-01-31 pad A B\n\n2024-02-01 balance A 1 EUR\n", {3, 4, 5}, {3, 5}),
        ('a\r\n2024-01-31 pad A B\r\n  memo: "x"\r\n', {2, 3}, {2}),  # a metadata line begins no entry
        ("a\n", {7}, set[int]()),  # no such line
    ],
)
def test_the_plans_entries_begin_on_their_dated_lines(text: str, lines: set[int], expected: set[int]) -> None:
    got = pads.entry_heads({"/L/main": text}, frozenset(("/L/main", n) for n in lines))
    assert got == {("/L/main", n) for n in expected}


# ---- S1070 verifier round 2 (V2-1, V2-2, V2-3) -------------------------------------------------------------------


def test_a_shared_place_the_plan_did_not_write_does_not_refuse_a_told_watched_fill() -> None:
    """V2-1: an older pad of another account claims the watched check's line (Beancount's own `int` line, as a
    `filename:` line in another file would give). The plan wrote neither, and the check is told (one balance at its
    place in USD), so the watched fill is listed, never refused."""
    entries = _loaded(
        "2019-01-01 open Assets:Cash\n2019-01-01 open Assets:Bank\n2019-01-01 open Equity:Opening\n"
        "2020-01-02 pad Assets:Cash Equity:Opening\n"  # 4
        "2020-01-05 balance Assets:Cash  100.00 USD\n"  # 5: the watched account's check
        "2019-12-01 pad Assets:Bank Equity:Opening\n"  # 6: claims line 5 below
        "2019-12-05 balance Assets:Bank  10.00 USD\n"
    )
    moved = [
        e._replace(meta={**e.meta, "lineno": 5}) if isinstance(e, port.Pad) and e.account == "Assets:Bank" else e
        for e in entries
    ]
    got = pads.plan_fills(moved, frozenset(), frozenset({"Assets:Cash"}))
    assert [(f.account, f.amount, f.check_account) for f in got] == [("Assets:Cash", "100.00", "Assets:Cash")]


def test_the_plans_lines_are_counted_as_beancount_counts_them(tmp_path: Path) -> None:
    """V2-2: a narration holding a Unicode line separator (U+2028) and a comment holding a form feed, above the plan's
    append. Beancount counts lines by line feeds only, so the plan's own pad and check are still the plan's."""
    odd = MAIN.replace('"pay"', '"pay\u2028slip"') + "; page\x0cbreak\n"
    got = fills(tmp_path, odd, amounts=[amt("130.00")], pad_from=PAD)
    assert [(f.account, f.amount, f.new_pad, f.new_check) for f in got] == [("Assets:Bank", "30.00", True, True)]


_PLAN = (
    "2019-01-01 open Assets:Cash\n2019-01-01 open Equity:Opening\n"
    "2020-01-04 pad Assets:Cash Equity:Opening\n"  # line 3: the plan's pad
    "2020-01-05 balance Assets:Cash  50.00 USD\n"  # line 4: the plan's check
)


def _reshaped(change: Callable[[port.Transaction], port.Transaction]) -> list[port.Directive]:
    return [change(e) if isinstance(e, port.Transaction) and e.flag == "P" else e for e in _loaded(_PLAN)]


def _reordered(e: port.Transaction) -> port.Transaction:
    return e._replace(postings=[e.postings[1], e.postings[0]])


def _prepended(e: port.Transaction) -> port.Transaction:
    return e._replace(postings=[e.postings[1]._replace(account="Equity:Opening"), *e.postings])


def _appended(e: port.Transaction) -> port.Transaction:
    return e._replace(postings=[*e.postings, e.postings[0]])


def _one_posting(e: port.Transaction) -> port.Transaction:
    return e._replace(postings=[e.postings[0]])


@pytest.mark.parametrize(
    "change",
    [_reordered, _prepended, _appended, _one_posting],
    ids=["reordered", "prepended", "appended", "one posting"],
)
def test_a_padding_a_plugin_reshaped_is_refused_where_the_plan_needs_it(
    change: Callable[[port.Transaction], port.Transaction],
) -> None:
    """V2-3: a plugin that reorders, adds to or cuts Beancount's padding of the plan's own pad and check: what the pad
    fills is not what Beancount stated, so the fill is unknown and refused, never dropped or understated."""
    entries = _reshaped(change)
    with pytest.raises(pads.FillsUnknown):
        pads.plan_fills(entries, frozenset({("<string>", 3), ("<string>", 4)}), frozenset())
    with pytest.raises(pads.FillsUnknown):  # the pad's account watched, whatever posting comes first
        pads.plan_fills(entries, frozenset(), frozenset({"Assets:Cash"}))
    assert pads.plan_fills(entries, frozenset(), frozenset()) == ()  # not the plan's: not read


# ---- S1070 verifier round 3 (V3-1, V3-2, V3-4) --------------------------------------------------------------------

TRANSFER = (
    "2019-01-01 open Assets:Cash\n2019-01-01 open Assets:Bank:Checking\n2019-01-01 open Assets:Bank:Savings\n"
    "2020-01-04 pad Assets:Cash Assets:Bank:Checking\n"  # an ordinary pad: cash padded from checking
    "2020-01-05 balance Assets:Cash  50.00 USD\n"
    "2020-01-10 balance Assets:Bank:Checking  -50.00 USD\n"
)


def test_a_pad_whose_source_is_watched_is_not_the_edits_fill() -> None:
    """V3-1: the watched pads are those ON the check's account or above it (S2006's M4; the sidecar's
    `listing.padding_of` reads the generation's padding the same way). A check edit on Assets:Bank:Checking lists no
    fill of the Assets:Cash pad, whose source it only is."""
    entries = _loaded(TRANSFER)
    assert pads.plan_fills(entries, frozenset(), balance_edit.watched("Assets:Bank:Checking")) == ()


def test_a_plugin_leg_on_a_watched_account_does_not_refuse_an_unrelated_check_edit() -> None:
    """V3-2: a plugin appends a leg on Assets:Bank:Savings to the Assets:Cash padding; a check edit on Savings is not
    about Cash's pad (its pad's account is not watched), so the reshaped padding is not read and the edit plans."""
    legged = [
        e._replace(postings=[*e.postings, e.postings[0]._replace(account="Assets:Bank:Savings")])
        if isinstance(e, port.Transaction) and e.flag == "P"
        else e
        for e in _loaded(TRANSFER)
    ]
    assert pads.plan_fills(legged, frozenset(), balance_edit.watched("Assets:Bank:Savings")) == ()


def _legs_moved(e: port.Transaction) -> port.Transaction:
    """A plugin that books both legs of the padding on other accounts: no posting stays on the pad's account."""
    return e._replace(
        postings=[e.postings[0]._replace(account="Assets:Bank:Savings"), e.postings[1]._replace(account="Equity:X")]
    )


def test_a_reshaped_padding_of_a_watched_pad_is_refused_whatever_its_postings_name() -> None:
    """V3-4: only the pad's own account is watched (no posting is on it any more); the pad is the change's, so its
    reshaped padding is refused, never skipped."""
    entries = [_legs_moved(e) if isinstance(e, port.Transaction) and e.flag == "P" else e for e in _loaded(TRANSFER)]
    with pytest.raises(pads.FillsUnknown):
        pads.plan_fills(entries, frozenset(), balance_edit.watched("Assets:Cash"))


# ---- S1070 verifier round 4 (V4-1, V4-2) --------------------------------------------------------------------------

V4_OPENS = (
    "2019-01-01 open Assets:Cash\n2019-01-01 open Assets:Bank\n2019-01-01 open Equity:Opening\n"
    "2019-01-01 open Equity:Other\n2019-01-01 open Assets:Other\n"  # lines 1-5
)


def test_two_same_day_pads_at_one_place_under_a_reshaped_padding_are_refused_for_either_account() -> None:
    """V4-2: the day preference cannot tell two pads of one day apart; each reshaped padding names both, and an edit
    of either account's check is refused (`PAD_FILLS_UNKNOWN`), whichever pad comes first."""
    entries = _loaded(
        V4_OPENS
        + "2020-01-02 pad Assets:Bank Equity:Other\n  lineno: 8\n"  # lines 6-7, claims line 8
        + "2020-01-02 pad Assets:Cash Equity:Opening\n"  # line 8
        + "2020-01-05 balance Assets:Cash  10.00 USD\n"
        + "2020-01-06 balance Assets:Bank  3.00 USD\n"
    )
    entries = [_reordered(e) if isinstance(e, port.Transaction) and e.flag == "P" else e for e in entries]
    for account in ("Assets:Bank", "Assets:Cash"):
        with pytest.raises(pads.FillsUnknown):
            pads.plan_fills(entries, frozenset(), balance_edit.watched(account))
    assert pads.plan_fills(entries, frozenset(), balance_edit.watched("Assets:Other")) == ()


def test_a_padding_a_plugin_redated_onto_another_pads_day_is_refused_for_its_own_pad() -> None:
    """V4-1: a plugin re-dates the Assets:Bank padding onto the day of the Assets:Cash pad whose line the Bank pad's
    `lineno:` claims. The padding is reshaped, so an edit of the Bank check needs it and is refused, whichever pad the
    day preference names (every pad at its place is watched)."""
    entries = _loaded(
        V4_OPENS
        + "2020-01-03 pad Assets:Bank Equity:Other\n  lineno: 8\n"
        + "2020-01-02 pad Assets:Cash Equity:Opening\n"
        + "2020-01-05 balance Assets:Cash  10.00 USD\n"
        + "2020-01-06 balance Assets:Bank  3.00 USD\n"
    )
    redated = [
        e._replace(date=e.date.replace(day=2))
        if isinstance(e, port.Transaction) and e.flag == "P" and e.postings[0].account == "Assets:Bank"
        else e
        for e in entries
    ]
    with pytest.raises(pads.FillsUnknown):
        pads.plan_fills(redated, frozenset(), balance_edit.watched("Assets:Bank"))


def test_an_exact_padding_at_a_shared_place_is_not_another_accounts_fill() -> None:
    """Verifier round 5, V5-2: two pads at one place (the Bank pad's `lineno: 8` claims the Cash pad's line), both
    paddings in Beancount's shape: an edit of the Bank check lists the Bank fill only; the Cash padding is not about
    Bank (an exact padding is watched through its own pads, never every pad at its place)."""
    fills = pads.plan_fills(
        _loaded(
            V4_OPENS
            + "2020-01-03 pad Assets:Bank Equity:Other\n  lineno: 8\n"
            + "2020-01-02 pad Assets:Cash Equity:Opening\n"
            + "2020-01-05 balance Assets:Cash  10.00 USD\n"
            + "2020-01-06 balance Assets:Bank  3.00 USD\n"
        ),
        frozenset(),
        balance_edit.watched("Assets:Bank"),
    )
    assert [(f.account, f.amount) for f in fills] == [("Assets:Bank", "3.00")]
