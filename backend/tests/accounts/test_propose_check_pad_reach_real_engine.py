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
from tests.ops.test_operations_real_engine import LINEAGE
from tests.transactions.test_totals_oracle import call, running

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
"""


@pytest.fixture(scope="module")
def user(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    root = tmp_path_factory.mktemp("padreach")
    books = root / "Books"
    books.mkdir()
    (books / "main.beancount").write_text(LEDGER, encoding="utf-8")
    (books / ".finzytrack").mkdir()
    (books / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}',
        encoding="utf-8",
    )
    with running(books, root) as container:
        yield container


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


def test_a_pad_on_a_parent_that_fills_a_sub_accounts_currency_is_advice(user: main.UserContainer) -> None:
    """Case H: the parent checked for EUR with Pad; a sub-account's later USD check fails today. Beancount's pad puts
    5.00 USD into the parent: advice naming it."""
    plan = propose(user, "Assets:H", [("80.00", "EUR")], pad=True)
    assert kinds(plan) == [("PadFillsMore", "Assets:H")]
    assert "+5.00 USD" in plan.new_errors[0].message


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
