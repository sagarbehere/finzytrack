"""The oracle's `balance_add` (S2001; ADR-0014: compared with the old app before promotion): its model, its adapter
and its case generator, without starting the legacy app."""

from __future__ import annotations

import unittest
from collections import Counter
from datetime import date
from decimal import Decimal

from helpers import LedgerDir

import adapters
import classify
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

    def all_cases(self) -> list[dict]:
        return [c for seed in range(12) for c in self.cases(seed=seed)]

    def test_every_kind_is_generated(self) -> None:
        self.assertEqual({c["kind"] for c in self.all_cases()}, set(harness.BALANCE_KINDS))

    def test_the_amount_is_beancounts_own_balance_before_the_day_at_two_decimals(self) -> None:
        offsets = {"agrees": Decimal(0), "unused_pad": Decimal(0), "padded": Decimal("12.34"), "fails": Decimal("7.77")}
        for c in self.all_cases():
            p = c["params"]
            with self.subTest(case=c):
                day = date.fromisoformat(p["date"])
                held = sum((Decimal(x) for d, x in (("2020-01-02", "-10.5"), ("2020-02-03", "-20.25"))
                            if date.fromisoformat(d) < day), Decimal(0))
                self.assertEqual(Decimal(p["amount"]), held + offsets[c["kind"]])
                self.assertEqual(len(p["amount"].split(".")[1]), 2)
                self.assertEqual(p["currency"], "USD")
                self.assertEqual(p["pad_from"] is not None, c["kind"] in ("padded", "unused_pad"))

    def test_a_padded_check_comes_after_the_accounts_last_entry_from_an_equity_account_allowing_the_currency(self) -> None:
        padded = [c["params"] for c in self.all_cases() if c["params"]["pad_from"]]
        self.assertTrue(padded)
        for p in padded:
            self.assertEqual(p["pad_from"], "Equity:Opening-Balances")  # never Equity:Euros, which allows EUR only
            self.assertGreater(date.fromisoformat(p["date"]), date(2020, 3, 2))  # after the existing check

    def test_each_kind_brings_exactly_its_own_beancount_error(self) -> None:
        """A check that does not agree brings one BalanceError, an unused pad one PadError, the others none (the
        intended change's own errors, the intent row's `ack`; must not pass: any other error)."""
        expected = {"agrees": [], "padded": [], "fails": ["BalanceError"], "unused_pad": ["PadError"]}
        for c in self.all_cases():
            p = c["params"]
            text = (self.d.path / "main.beancount").read_text()
            pad = p["pad_from"]
            day = date.fromisoformat(p["date"])
            extra = f"\n{day.isoformat()} balance {p['account']}  {p['amount']} {p['currency']}\n"
            if pad:
                extra += f"{date.fromordinal(day.toordinal() - 1).isoformat()} pad {p['account']} {pad}\n"
            d = LedgerDir({"main.beancount": text + extra})
            try:
                errors = sd.load_facts(d.path, "main.beancount").errors
            finally:
                d.close()
            with self.subTest(case=c):
                self.assertEqual(sorted(k.split("|", 1)[0] for k in errors.elements()), expected[c["kind"]])

    def test_the_default_keeps_the_earlier_mutators_cases(self) -> None:
        """The runs before S2001 generate the same cases for the same seed."""
        self.assertNotIn("balance_add", {c["mutator"] for c in harness.generate_cases(self.before, 3, 9, self.facts.booked)})


SMALL = """2020-01-01 open Assets:Cash USD
2020-01-01 open Equity:Open USD
2020-01-05 * "x"
  Assets:Cash  100.00 USD
  Equity:Open
"""


def compared(written: str, day: date, amount: str, pad: str | None = None) -> classify.Report:
    """`classify.compare` of a v0.3 result (*written* appended to the root) against `model.balance_add`'s intent,
    restricted to the `balance.add` row's classes, as the harness reports it."""
    b, a = LedgerDir({"main.beancount": SMALL}), LedgerDir({"main.beancount": SMALL + "\n" + written})
    try:
        before, after = sd.parse_set(b.path, "main.beancount"), sd.parse_set(a.path, "main.beancount")
        exp = model.balance_add(before, "Assets:Cash", day, amount, "USD", pad)
        report = classify.compare(before, after, exp, sd.load_facts(b.path, "main.beancount"),
                                  sd.load_facts(a.path, "main.beancount"))
        return classify.restricted(report, harness.row_classes("balance_add"))
    finally:
        b.close()
        a.close()


class BalanceAddCompareTest(unittest.TestCase):
    """The comparison itself, offline (S2001 verifier F5): a v0.3 write that is the intended one matches, and each
    wrong one blocks."""

    def test_the_intended_check_written_matches(self) -> None:
        self.assertEqual(compared("2020-02-01 balance Assets:Cash  100.00 USD\n", date(2020, 2, 1), "100.00").verdict, "MATCH")

    def test_a_check_that_does_not_agree_written_as_intended_is_explained(self) -> None:
        """ADR-0014 amendment of 2026-12-17 (owner: "Count it as explained (Recommended)"): the BalanceError is the
        intended ledger's own. Before it: UNEXPLAINED ("new Beancount error")."""
        r = compared("2020-02-01 balance Assets:Cash  107.77 USD\n", date(2020, 2, 1), "107.77")
        self.assertEqual(r.verdict, "MATCH", r.divergences)

    def test_an_unused_pad_written_as_intended_is_explained(self) -> None:
        text = "2020-01-31 pad Assets:Cash Equity:Open\n\n2020-02-01 balance Assets:Cash  100.00 USD\n"
        r = compared(text, date(2020, 2, 1), "100.00", "Equity:Open")
        self.assertEqual(r.verdict, "MATCH", r.divergences)

    def test_an_amount_a_cent_off_blocks(self) -> None:
        r = compared("2020-02-01 balance Assets:Cash  100.01 USD\n", date(2020, 2, 1), "100.00")
        self.assertEqual(r.verdict, "UNEXPLAINED")
        self.assertIn("NOT_APPLIED", r.class_counts())

    def test_a_pad_on_the_checks_own_day_blocks(self) -> None:
        text = "2020-02-01 pad Assets:Cash Equity:Open\n\n2020-02-01 balance Assets:Cash  112.34 USD\n"
        r = compared(text, date(2020, 2, 1), "112.34", "Equity:Open")
        self.assertEqual(r.verdict, "UNEXPLAINED")
        self.assertIn("NOT_APPLIED", r.class_counts())

    def test_a_class_the_row_does_not_name_blocks(self) -> None:
        """S2001 verifier F2: v0.3 writing the check with metadata is M28, which `balance.add`'s row does not name.
        Must not pass: EXPECTED_DIVERGENCE {M28}."""
        r = compared('2020-02-01 balance Assets:Cash  100.00 USD\n  id: "abc"\n', date(2020, 2, 1), "100.00")
        self.assertEqual(r.verdict, "UNEXPLAINED")
        self.assertTrue(any("not named by the intent row" in d.note for d in r.divergences))

    def test_a_tag_is_named_only_when_every_class_in_it_is(self) -> None:
        named = frozenset({"I10", "I2"})
        r = classify.restricted(classify.Report([classify.Divergence("I10+I2", "m", None, None),
                                                 classify.Divergence("I10+M28", "m", None, None),
                                                 classify.Divergence("NOT_APPLIED", "m", None, None)]), named)
        self.assertEqual([d.cls for d in r.divergences], ["I10+I2", "UNEXPLAINED", "NOT_APPLIED"])

    def test_the_row_names_its_classes(self) -> None:
        self.assertEqual(harness.row_classes("balance_add"), {"I10", "I2", "I3", "CUSTOM-ACCT"})
        self.assertIn("M28", harness.row_classes("import_append"))


class HarnessVerdictTest(unittest.TestCase):
    """S2001 verifier round 2, F-A: the harness's own verdict holds every class to the row, the stray files' too.
    Must not pass: `harness.verdict_of` without `classify.restricted`."""

    def verdict(self, written: str, strays: list[classify.Divergence]) -> classify.Report:
        b, a = LedgerDir({"main.beancount": SMALL}), LedgerDir({"main.beancount": SMALL + "\n" + written})
        try:
            before, after = sd.parse_set(b.path, "main.beancount"), sd.parse_set(a.path, "main.beancount")
            run = harness.Run(b.path, "main.beancount", before, sd.load_facts(b.path, "main.beancount"), {}, b.path,
                              b.path, 0)
            exp = model.balance_add(before, "Assets:Cash", date(2020, 2, 1), "100.00", "USD", None)
            return harness.verdict_of("balance_add", run, exp, after, sd.load_facts(a.path, "main.beancount"), strays,
                                      201, None)
        finally:
            b.close()
            a.close()

    def test_a_class_the_row_does_not_name_blocks_in_the_harness(self) -> None:
        r = self.verdict('2020-02-01 balance Assets:Cash  100.00 USD\n  id: "abc"\n', [])
        self.assertEqual(r.verdict, "UNEXPLAINED")

    def test_a_stray_files_class_is_held_to_the_row_too(self) -> None:
        stray = classify.Divergence("FIX-L3-02", "other.beancount", None, None, "a stand-in class")
        r = self.verdict("2020-02-01 balance Assets:Cash  100.00 USD\n", [stray])
        self.assertEqual(r.verdict, "UNEXPLAINED")
        ok = classify.Divergence("I2", "other.beancount", None, None, "created an empty file named after a glob")
        self.assertEqual(self.verdict("2020-02-01 balance Assets:Cash  100.00 USD\n", [ok]).verdict,
                         "EXPECTED_DIVERGENCE")


class IntendedErrorPlusAnUndoneOneTest(unittest.TestCase):
    """S2001 verifier round 2, F-B (its repro, `test_r2_combo.py`): a must-pass of the ADR-0014 amendment of
    2026-12-17. v0.3 writes the intended failing check and copies a glob file's `open` into the root (I2, a duplicate
    open the undo removes): the intended error is the change's own, the copy's is tagged I2. Must not pass: the undo
    also asked to remove the intended error (UNEXPLAINED)."""

    def test_the_intended_error_and_an_i2_error_the_undo_removes(self) -> None:
        head, glob = 'include "y/*.beancount"\n\n', "2020-01-01 open Assets:Glob USD\n"
        b = LedgerDir({"main.beancount": head + SMALL, "y/a.beancount": glob})
        a = LedgerDir({"main.beancount": head + SMALL + "\n2020-02-01 balance Assets:Cash  107.77 USD\n" + glob,
                       "y/a.beancount": glob})
        try:
            before, after = sd.parse_set(b.path, "main.beancount"), sd.parse_set(a.path, "main.beancount")
            exp = model.balance_add(before, "Assets:Cash", date(2020, 2, 1), "107.77", "USD", None)
            bf, af = sd.load_facts(b.path, "main.beancount"), sd.load_facts(a.path, "main.beancount")
            r = classify.restricted(classify.compare(before, after, exp, bf, af), harness.row_classes("balance_add"))
            errs = [d.cls for d in r.divergences if "new Beancount error" in (d.note or "")]
            self.assertEqual((r.verdict, errs), ("EXPECTED_DIVERGENCE", ["I2"]), r.divergences)
        finally:
            b.close()
            a.close()


def facts(errors: dict[str, int]) -> sd.LoadFacts:
    return sd.LoadFacts(frozenset(), {}, {}, Counter(errors))


class IntendedErrorsTest(unittest.TestCase):
    """ADR-0014 amendment of 2026-12-17: only a new error the intended ledger has new too is explained."""

    def run_it(self, before: dict[str, int], after: dict[str, int], ref: dict[str, int]) -> list[str]:
        def never() -> classify.Rebooked:
            raise AssertionError("no undo was asked for")
        out, _ = classify.errors_after_undo(facts(before), facts(after), Counter(ref), [], never, lambda _: never(),
                                            "main.beancount")
        return [d.cls for d in out]

    def test_an_error_the_intended_ledger_has_is_explained(self) -> None:
        self.assertEqual(self.run_it({}, {"A": 1}, {"A": 1}), [])

    def test_an_error_the_intended_ledger_does_not_have_stays_unexplained(self) -> None:
        """Must not pass: every new error explained because one of them is intended."""
        self.assertEqual(self.run_it({}, {"A": 1, "B": 1}, {"A": 1}), ["UNEXPLAINED"])

    def test_one_more_of_an_intended_error_stays_unexplained(self) -> None:
        self.assertEqual(self.run_it({}, {"A": 2}, {"A": 1}), ["UNEXPLAINED"])

    def test_an_error_the_source_had_is_not_intended_by_the_change(self) -> None:
        """The source had A once; the intended ledger keeps it once, v0.3 has it twice: the second is not the
        change's."""
        self.assertEqual(self.run_it({"A": 1}, {"A": 2}, {"A": 1}), ["UNEXPLAINED"])


if __name__ == "__main__":
    unittest.main()

