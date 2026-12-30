"""What a balance check's pad fills, and the scale it is written at, on the real engine (S2000 fix round 2; the finance
red team's RF-1 to RF-3; A-accounts §2 "Add balance check…" and Finance meaning 8).

Beancount's `pad` stays active on its account until the account's next `pad`, and fills the next failing check of
**every** commodity on the account and the accounts under it, not only the commodities the new check names. Owner,
2026-12-16: "Ask Beancount, then refuse/advise (Recommended)": the plan's own Beancount load says what the pad fills; a
security is refused, any other commodity or account is advice to acknowledge. And "ISO for currencies (Recommended)":
money is written at its ISO 4217 minor unit, whatever the ledger's most common precision. Every case is the red team's,
decided by Beancount's own load of the plan (its new errors and balance changes), never by this test's arithmetic.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from app import main
from app.domain.errors import DomainError
from app.platform.errors import ErrorCode
from tests.ops.operations_real_engine_support import LINEAGE
from tests.transactions.totals_oracle_support import call, running

pytestmark = [
    pytest.mark.needs_process_control,
    pytest.mark.op("reconcile.propose_check"),
    pytest.mark.cap("CAP-ACCT-ASSERTIONS"),
]

PAD = "Equity:Adj"
LEDGER = """option "operating_currency" "EUR"

2020-01-01 open Equity:Adj
2020-01-01 open Income:X
2020-01-01 open Assets:A
2020-01-01 open Assets:C
2020-01-01 open Assets:D
2020-01-01 open Assets:G
2020-01-01 open Assets:G:XYZ
2020-01-01 open Assets:H
2020-01-01 open Assets:H:X
2020-01-01 open Equity:Old
2020-01-01 open Assets:T1
2020-01-01 open Assets:T2
2020-01-01 open Assets:Z
2020-01-01 open Assets:ZV
2020-01-01 open Assets:PP
2020-01-01 open Assets:PP:X

2026-01-05 * "in"
  Assets:A  100.00 EUR
  Income:X  -100.00 EUR
2026-01-05 * "in"
  Assets:A  50.00 USD
  Income:X  -50.00 USD
2026-12-10 balance Assets:A  70.00 USD

2026-01-05 * "in"
  Assets:C  300.00 EUR
  Income:X  -300.00 EUR
2026-12-10 balance Assets:C  25 VTI

2026-01-05 * "in"
  Assets:D  100 CHF
  Income:X  -100 CHF
2026-01-06 * "in"
  Assets:D  200 CHF
  Income:X  -200 CHF
2026-01-07 * "fee"
  Assets:D  -8.42 CHF
  Income:X  8.42 CHF

2026-01-05 * "in"
  Assets:G  1000.00 GBP
  Income:X  -1000.00 GBP
2026-02-01 * "buy"
  Assets:G:XYZ  3 XYZ {1.2345 GBP}
  Assets:G
2026-01-01 price XYZ 1.2345 GBP
2026-01-02 price XYZ 1.2346 GBP
2026-01-03 price XYZ 1.2347 GBP
2026-01-04 price XYZ 1.2348 GBP
2026-01-05 price XYZ 1.2349 GBP

2026-01-05 * "in"
  Assets:H:X  80.00 EUR
  Income:X  -80.00 EUR
2026-01-05 * "in"
  Assets:H:X  40.00 USD
  Income:X  -40.00 USD
2026-12-10 balance Assets:H:X  45.00 USD

2026-01-05 * "in"
  Assets:T1  90.00 EUR
  Income:X  -90.00 EUR
2026-01-05 * "in"
  Assets:T1  50.00 USD
  Income:X  -50.00 USD
2026-06-01 pad Assets:T1 Equity:Adj
2026-07-01 balance Assets:T1  100.00 EUR
2026-12-10 balance Assets:T1  70.00 USD

2026-01-05 * "in"
  Assets:T2  90.00 EUR
  Income:X  -90.00 EUR
2026-01-05 * "in"
  Assets:T2  50.00 USD
  Income:X  -50.00 USD
2026-06-01 pad Assets:T2 Equity:Old
2026-07-01 balance Assets:T2  100.00 EUR
2026-12-10 balance Assets:T2  70.00 USD

2026-01-05 * "in"
  Assets:Z  100.00 EUR
  Income:X  -100.00 EUR
2026-06-01 pad Assets:Z Equity:Adj
2026-07-01 balance Assets:Z  100.00 EUR

2026-01-05 * "in"
  Assets:ZV  100.00 EUR
  Income:X  -100.00 EUR
2026-06-01 pad Assets:ZV Equity:Adj
2026-07-01 balance Assets:ZV  100.00 EUR

2026-01-05 * "in"
  Assets:PP:X  40.00 USD
  Income:X  -40.00 USD
2026-06-01 pad Assets:PP Equity:Adj
"""

NO_FINAL_NEWLINE = """option "operating_currency" "EUR"

2020-01-01 open Equity:Adj
2020-01-01 open Income:X
2020-01-01 open Assets:L
2020-01-01 open Assets:O
2026-01-05 * "in"
  Assets:L  90.00 EUR
  Income:X  -90.00 EUR
2026-01-05 * "in"
  Assets:O  10.00 EUR
  Income:X  -10.00 EUR
2026-06-01 pad Assets:L Equity:Adj"""

UNENDED_CHECK = NO_FINAL_NEWLINE + "\n2026-07-01 balance Assets:L  100.00 EUR"
"""Red team RF3-2's shape (verifier V5-2): the root's last line, with no final newline, is an older check that the June
pad fills (+10.00 EUR)."""

PARENTS = """option "operating_currency" "EUR"

2020-01-01 open Equity:Adj
2020-01-01 open Income:X
2020-01-01 open Assets:Bank
2020-01-01 open Assets:Bank:Old
2020-02-01 * "old"
  Assets:Bank:Old  10.00 EUR
  Income:X  -10.00 EUR
2020-03-01 * "move"
  Assets:Bank:Old  -10.00 EUR
  Assets:Bank  10.00 EUR
2021-01-01 close Assets:Bank:Old
2020-01-01 open Assets:U
2026-01-05 * "a sub-account with no open"
  Assets:U:Sub  40.00 EUR
  Income:X  -40.00 EUR
2020-01-01 open Assets:Fut
2027-01-01 open Assets:Fut:Later
2026-01-05 * "in"
  Assets:Fut  50.00 EUR
  Income:X  -50.00 EUR
"""
"""Round 5 (owner, 2026-12-17: "Count only open ones (Recommended)"): the finance red team's PR2 (a sub-account closed
in 2021), verifier V5-1 (a sub-account with postings and no `open`) and PR3 (a sub-account opened after the pad)."""


def opened(tmp_path_factory: pytest.TempPathFactory, text: str) -> Iterator[main.UserContainer]:
    root = tmp_path_factory.mktemp("padreach")
    books = root / "Books"
    books.mkdir()
    (books / "main.beancount").write_text(text, encoding="utf-8")
    (books / ".finzytrack").mkdir()
    (books / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}',
        encoding="utf-8",
    )
    with running(books, root) as container:
        yield container


@pytest.fixture(scope="module")
def user(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    yield from opened(tmp_path_factory, LEDGER)


@pytest.fixture(scope="module")
def unended(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    """Red team RF3-1: the root file's last line, with no final newline, is Assets:L's dangling pad."""
    yield from opened(tmp_path_factory, NO_FINAL_NEWLINE)


@pytest.fixture(scope="module")
def unended_check(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    yield from opened(tmp_path_factory, UNENDED_CHECK)


@pytest.fixture(scope="module")
def parents(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    yield from opened(tmp_path_factory, PARENTS)


def propose(user: main.UserContainer, account: str, amounts: list[tuple[str, str]], pad: bool) -> Any:
    inp: dict[str, Any] = {
        "account": account,
        "day_end": "2026-11-30",
        "amounts": [{"number": n, "commodity": c} for n, c in amounts],
    }
    if pad:
        inp["pad_from"] = PAD
    return call(user, "reconcile.propose_check", inp).data


def kinds(plan: Any) -> list[tuple[str, str]]:
    return [(e.type, str(e.account)) for e in plan.new_errors]


def test_a_pad_that_also_fills_another_currency_is_advice_to_acknowledge(user: main.UserContainer) -> None:
    """Case A: a EUR check that agrees, with Pad; a later USD check on the account fails today. Beancount's pad fills
    20.00 USD for it: advice, `ack_required`, never a silent save."""
    plan = propose(user, "Assets:A", [("100.00", "EUR")], pad=True)
    assert kinds(plan) == [("PadFillsMore", "Assets:A")]
    assert "+20.00 USD" in plan.new_errors[0].message
    assert plan.new_errors[0].advice is True
    assert plan.ack_required is True


def test_a_pad_that_would_create_a_security_is_refused(user: main.UserContainer) -> None:
    """Case C: a EUR check that agrees, with Pad; a later check of 25 VTI fails today. Beancount's pad would create
    25 VTI from equity with no cost: refused (the owner's rule), with its own reason."""
    with pytest.raises(DomainError) as refused:
        propose(user, "Assets:C", [("300.00", "EUR")], pad=True)
    assert refused.value.code == ErrorCode.PAD_NOT_OFFERED
    assert getattr(refused.value.details, "why", None) == "pads_security"


def test_pad_on_a_parent_is_refused(user: main.UserContainer) -> None:
    """Case H (owner, 2026-12-16: "No Pad on a parent (Recommended)"): Beancount would book the parent's fill on
    Assets:H itself, which never meets Assets:H:X's check: Pad is refused at its field; without it the check plans."""
    with pytest.raises(DomainError) as refused:
        propose(user, "Assets:H", [("80.00", "EUR")], pad=True)
    assert refused.value.code == ErrorCode.VALIDATION_FAILED
    assert propose(user, "Assets:H", [("80.00", "EUR")], pad=False).new_errors == []


def test_an_earlier_pad_on_a_parent_says_it_does_not_meet_a_sub_accounts_check(user: main.UserContainer) -> None:
    """Verifier F1, red team PP1: the parent's earlier pad (written by hand) still fills around a sub-account's new
    check: the advice says the fill lands on the parent and does not meet the check, beside Beancount's own failure."""
    plan = propose(user, "Assets:PP:X", [("45.00", "USD")], pad=False)
    assert sorted(kinds(plan)) == [("BalanceError", "Assets:PP:X"), ("EarlierPadFills", "Assets:PP")]
    [advice] = [e.message for e in plan.new_errors if e.advice]
    assert advice == (
        "An earlier pad of the parent account Assets:PP, dated 2026-06-01 from Equity:Adj, adds +5.00 USD to Assets:PP"
        " itself for this USD balance check at the end of 2026-11-30. It does not change Assets:PP:X; Assets:PP then"
        " holds +5.00 USD that no account under it holds."
    )


def test_naming_every_commodity_or_no_pad_gives_no_fill_advice(user: main.UserContainer) -> None:
    """The controls: the check names EUR and USD (the pad fills nothing; Beancount's unused-pad error), and the same
    EUR check without a pad (nothing padded)."""
    both = propose(user, "Assets:A", [("100.00", "EUR"), ("50.00", "USD")], pad=True)
    assert [t for t, _ in kinds(both)] == ["PadError"]
    alone = propose(user, "Assets:A", [("100.00", "EUR")], pad=False)
    assert alone.new_errors == []
    assert alone.ack_required is False


def test_money_is_written_at_its_iso_scale_whatever_the_ledgers_habit(user: main.UserContainer) -> None:
    """RF-2: the ledger writes CHF mostly as whole numbers (Beancount's most common precision 0); the balance is
    291.58. `291.5` is written `291.50` and fails by 0.08, as it must (written as typed it would pass)."""
    plan = propose(user, "Assets:D", [("291.5", "CHF")], pad=False)
    assert kinds(plan) == [("BalanceError", "Assets:D")]
    assert any("291.50 CHF" in line for f in plan.diff for h in f.hunks for line in str(h).splitlines())


def test_price_lines_do_not_make_a_currency_check_stricter_than_its_cents(user: main.UserContainer) -> None:
    """RF-3: five price lines at 4 decimals make GBP's most common precision 4; the balance is 996.2965. `996.30` is
    written at GBP's 2 decimals and agrees within Beancount's tolerance, as typed."""
    plan = propose(user, "Assets:G", [("996.30", "GBP")], pad=False)
    assert plan.new_errors == []
    assert plan.ack_required is False


def test_a_pad_taking_over_an_older_pads_fill_is_advice(user: main.UserContainer) -> None:
    """Red team RF2-1: the June pad (same source) filled the later USD check; the new pad takes it over, moving 20.00
    USD to 2026-11-30. The summed balances do not move, but Beancount's padding entry says it: advice."""
    plan = propose(user, "Assets:T1", [("100.00", "EUR")], pad=True)
    assert kinds(plan) == [("PadFillsMore", "Assets:T1")]
    assert plan.new_errors[0].message == (
        "The pad also adds +20.00 USD to Assets:T1 from Equity:Adj, to meet the USD balance check of Assets:T1 at the"
        " end of 2026-12-09."
    )
    assert plan.ack_required is True


def test_a_takeover_from_another_source_names_the_account_filled_not_the_old_source(user: main.UserContainer) -> None:
    """Red team RF2-2 (verifier X3): the advice names what Beancount's entry fills (Assets:T2 from Equity:Adj), not
    the old pad's source whose balance moves back."""
    plan = propose(user, "Assets:T2", [("100.00", "EUR")], pad=True)
    assert [e.message for e in plan.new_errors if e.advice] == [
        "The pad also adds +20.00 USD to Assets:T2 from Equity:Adj, to meet the USD balance check of Assets:T2 at the"
        " end of 2026-12-09."
    ]


def test_an_earlier_pad_filling_a_check_proposed_without_a_pad_is_advice(user: main.UserContainer) -> None:
    """Verifier X1 (owner, 2026-12-16: "Refuse, same as a new pad (Recommended)"): no pad asked, but the June pad is
    still active for USD and fills the new 50.00 USD check: "Save anyway?" advice naming the fill and that pad."""
    plan = propose(user, "Assets:Z", [("50.00", "USD")], pad=False)
    assert kinds(plan) == [("EarlierPadFills", "Assets:Z")]
    assert plan.new_errors[0].message == (
        "An earlier pad of Assets:Z, dated 2026-06-01 from Equity:Adj, adds +50.00 USD to meet this USD balance check"
        " at the end of 2026-11-30."
    )
    assert plan.ack_required is True


def test_an_earlier_pad_that_would_create_a_security_refuses_naming_that_pad(user: main.UserContainer) -> None:
    """Verifier X1's security form: no pad asked, the June pad would create 25 VTI at no cost: refused, naming it."""
    with pytest.raises(DomainError) as refused:
        propose(user, "Assets:ZV", [("25", "VTI")], pad=False)
    assert refused.value.code == ErrorCode.EARLIER_PAD_FILLS_SECURITY
    d = refused.value.details
    assert (getattr(d, "pad_date", None), getattr(d, "source", None), getattr(d, "commodity", None)) == (
        "2026-06-01",
        "Equity:Adj",
        "VTI",
    )


def test_an_earlier_pad_on_the_unended_last_line_still_refuses_a_security(unended: main.UserContainer) -> None:
    """RF3-1: the check is appended after the old last line (no final newline), which holds Assets:L's pad; that pad
    is an earlier one, so a 25 VTI fill is refused, never taken as the check's own."""
    with pytest.raises(DomainError) as refused:
        propose(unended, "Assets:L", [("25", "VTI")], pad=False)
    assert refused.value.code == ErrorCode.EARLIER_PAD_FILLS_SECURITY


@pytest.mark.parametrize(
    ("number", "commodity", "amount"), [("50.00", "USD", "+50.00 USD"), ("100.00", "EUR", "+10.00 EUR")]
)
def test_an_earlier_pad_on_the_unended_last_line_is_advice(
    unended: main.UserContainer, number: str, commodity: str, amount: str
) -> None:
    plan = propose(unended, "Assets:L", [(number, commodity)], pad=False)
    assert kinds(plan) == [("EarlierPadFills", "Assets:L")]
    assert amount in plan.new_errors[0].message
    assert plan.ack_required is True


def test_a_check_elsewhere_is_not_told_about_the_unended_last_line(unended_check: main.UserContainer) -> None:
    """RF3-2 (verifier V5-2): the old last line, an older check the June pad fills, is not the plan's, so a check on
    another account gets no advice about that fill."""
    plan = propose(unended_check, "Assets:O", [("10.00", "EUR")], pad=False)
    assert plan.new_errors == []
    assert plan.ack_required is False


def test_pad_on_a_parent_whose_only_sub_account_was_closed_before_is_planned(parents: main.UserContainer) -> None:
    """Red team RF4-2's PR2: Assets:Bank:Old was closed in 2021, so no check of it can follow the pad; Beancount books
    +5.00 EUR on Assets:Bank and its check agrees."""
    plan = propose(parents, "Assets:Bank", [("15.00", "EUR")], pad=True)
    assert plan.new_errors == []
    assert plan.ack_required is False
    assert any("pad Assets:Bank Equity:Adj" in line for f in plan.diff for h in f.hunks for line in str(h).splitlines())


@pytest.mark.parametrize(
    "account",
    [
        "Assets:U",  # verifier V5-1: Assets:U:Sub has postings but no open
        "Assets:Fut",  # PR3: Assets:Fut:Later opens in 2027; the pad would stay active and reach its later checks
    ],
)
def test_pad_on_a_parent_whose_sub_account_the_pad_can_reach_is_refused(
    parents: main.UserContainer, account: str
) -> None:
    with pytest.raises(DomainError) as refused:
        propose(parents, account, [("60.00", "EUR")], pad=True)
    assert refused.value.code == ErrorCode.VALIDATION_FAILED
    assert [(i.path, i.message) for i in refused.value.issues] == [
        ("/pad_from", f"{account} has accounts under it. Check and pad the sub-account the difference belongs to.")
    ]
