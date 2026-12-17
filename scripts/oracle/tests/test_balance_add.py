"""The oracle's `balance_add` (S2001; ADR-0014: compared with the old app before promotion): its model, its adapter
and its case generator, without starting the legacy app."""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from helpers import LedgerDir

import adapters
import harness
import model
import semantic_diff as sd

LEDGER = """
2020-01-01 open Assets:Bank:Checking USD
2020-01-01 open Assets:Cash USD
2020-01-01 open Assets:Broker
2020-01-01 open Assets:Old USD
2020-01-01 open Expenses:Food USD
2020-01-01 open Equity:Opening-Balances USD
2020-01-01 open Equity:Euros EUR
2021-01-01 close Assets:Old

2020-01-02 * "Shop" "lunch"
  Expenses:Food  10.5 USD
  Assets:Bank:Checking

2020-02-03 * "Shop" "dinner"
  Expenses:Food  20.25 USD
  Assets:Bank:Checking

2020-03-01 balance Assets:Bank:Checking  -30.75 USD

2020-01-05 * "Cash" "out"
  Assets:Cash  100 USD
  Equity:Opening-Balances

2020-01-06 * "Buy" "fund"
  Assets:Broker  2 VTI {10 USD}
  Equity:Opening-Balances

2020-01-07 * "Old" "x"
  Assets:Old  1 USD
  Equity:Opening-Balances

2020-04-01 pad Assets:Cash Equity:Opening-Balances
2020-04-02 balance Assets:Cash  150 USD
"""


class BalanceAddModelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.d = LedgerDir({"main.beancount": LEDGER})
        self.before = sd.parse_set(self.d.path, "main.beancount")

    def tearDown(self) -> None:
        self.d.close()

    def test_the_check_and_its_pad_the_day_before_are_appended_to_the_root(self) -> None:
        e = model.balance_add(self.before, "Assets:Bank:Checking", date(2020, 5, 2), "-18.41", "USD", "Equity:Opening-Balances")
        added = list(e.files["main.beancount"].added)
        self.assertEqual(sorted(k.split()[1] for k in added), ["balance", "pad"])
        self.assertTrue(any(k.startswith("2020-05-01 pad Assets:Bank:Checking Equity:Opening-Balances") for k in added))
        self.assertTrue(any(k.startswith("2020-05-02 balance Assets:Bank:Checking") and "-18.41 USD" in k for k in added))
        self.assertEqual(sum(e.files["main.beancount"].removed.values()), 0)
        self.assertEqual([k.split()[1] for _, k, _ in e.appended], ["pad", "balance"])  # v0.4's order: date, then kind
        self.assertEqual(len(e.created), 2)

    def test_without_a_pad_only_the_check(self) -> None:
        e = model.balance_add(self.before, "Assets:Bank:Checking", date(2020, 2, 4), "-30.75", "USD", None)
        self.assertEqual([k.split()[1] for k in e.files["main.beancount"].added], ["balance"])

    def test_an_account_the_ledger_does_not_open_is_not_a_write(self) -> None:
        for account, pad in (("Assets:Nope", None), ("Assets:Cash", "Equity:Nope")):
            with self.subTest(account=account, pad=pad), self.assertRaises(model.NonComparable):
                model.balance_add(self.before, account, date(2020, 5, 2), "1.00", "USD", pad)

    def test_a_routed_insert_is_not_modelled(self) -> None:
        self.d.write({"main.beancount": LEDGER + '2020-01-01 custom "fava-option" "insert-entry" ".*"\n'})
        before = sd.parse_set(self.d.path, "main.beancount")
        with self.assertRaises(model.NonComparable):
            model.balance_add(before, "Assets:Cash", date(2020, 5, 2), "1.00", "USD", None)

    def test_the_intent_row_is_balance_add(self) -> None:
        self.assertEqual(model.INTENT_ROWS["balance_add"], "balance.add")


class BalanceAddAdapterTest(unittest.TestCase):
    def test_the_v03_request(self) -> None:
        req = adapters.balance_add({"account": "Assets:Bank:Checking", "date": "2020-05-02", "amount": "-18.41",
                                    "currency": "USD", "pad_from": "Equity:Opening-Balances"}, {})
        self.assertEqual((req.method, req.path), ("POST", "/api/accounts/Assets%3ABank%3AChecking/balance-directives"))
        self.assertEqual(req.body, {"date": "2020-05-02", "currency": "USD", "amount": "-18.41", "include_pad": True,
                                    "pad_source_account": "Equity:Opening-Balances"})

    def test_no_pad(self) -> None:
        req = adapters.balance_add({"account": "Assets:Cash", "date": "2020-05-02", "amount": "1.00", "currency": "USD",
                                    "pad_from": None}, {})
        self.assertEqual((req.body["include_pad"], req.body["pad_source_account"]), (False, None))


class BalanceAddCasesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.d = LedgerDir({"main.beancount": LEDGER})
        self.before = sd.parse_set(self.d.path, "main.beancount")
        self.facts = sd.load_facts(self.d.path, "main.beancount")

    def tearDown(self) -> None:
        self.d.close()

    def cases(self, n: int = 10, seed: int = 9) -> list[dict]:
        return harness.generate_cases(self.before, n, seed, self.facts.booked, ("balance_add",))

    def test_only_leaf_cash_accounts_with_postings_no_pad_and_no_close(self) -> None:
        """Must not pass: a check on the broker (a cost), on a closed account, or on one with a `pad` (a new check
        between a pad and its check changes what the pad fills)."""
        self.assertEqual({c["params"]["account"] for c in self.cases()}, {"Assets:Bank:Checking"})

    def test_the_amount_is_beancounts_own_balance_before_the_day_at_two_decimals(self) -> None:
        for seed in range(12):
            for c in self.cases(seed=seed):
                p = c["params"]
                with self.subTest(seed=seed, case=p):
                    day = date.fromisoformat(p["date"])
                    held = sum((Decimal(x) for d, x in (("2020-01-02", "-10.5"), ("2020-02-03", "-20.25"))
                                if date.fromisoformat(d) < day), Decimal(0))
                    if p["pad_from"] is not None:
                        held += Decimal("12.34")
                    self.assertEqual(Decimal(p["amount"]), held)
                    self.assertEqual(len(p["amount"].split(".")[1]), 2)
                    self.assertEqual(p["currency"], "USD")

    def test_a_padded_check_comes_after_the_accounts_last_entry_from_an_equity_account_allowing_the_currency(self) -> None:
        padded = [c["params"] for seed in range(12) for c in self.cases(seed=seed) if c["params"]["pad_from"]]
        self.assertTrue(padded)
        for p in padded:
            self.assertEqual(p["pad_from"], "Equity:Opening-Balances")  # never Equity:Euros, which allows EUR only
            self.assertGreater(date.fromisoformat(p["date"]), date(2020, 3, 2))  # after the existing check

    def test_the_cases_are_ones_beancount_accepts(self) -> None:
        """v0.3 refuses a write that brings a new Beancount error, so every generated case must bring none."""
        for c in self.cases():
            p = c["params"]
            text = (self.d.path / "main.beancount").read_text()
            pad = p["pad_from"]
            day = date.fromisoformat(p["date"])
            extra = f"\n{day.isoformat()} balance {p['account']}  {p['amount']} {p['currency']}\n"
            if pad:
                extra += f"{date.fromordinal(day.toordinal() - 1).isoformat()} pad {p['account']} {pad}\n"
            d = LedgerDir({"main.beancount": text + extra})
            try:
                self.assertEqual(sum(sd.load_facts(d.path, "main.beancount").errors.values()), 0, p)
            finally:
                d.close()

    def test_the_default_keeps_the_earlier_mutators_cases(self) -> None:
        """The runs before S2001 generate the same cases for the same seed."""
        self.assertNotIn("balance_add", {c["mutator"] for c in harness.generate_cases(self.before, 3, 9, self.facts.booked)})


if __name__ == "__main__":
    unittest.main()

