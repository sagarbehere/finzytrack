"""Meta-tests for scripts/retro_tally.py (BL-1025, S1028; PROCESS.md §9 "Retro" and "Periodic reflection").

The tally reads the slice journals' `## Retro` sections. Its must-not-pass cases (EP-29): a malformed check clause
is listed as not parsed and never counted; a check-name typo stays its own name, marked unknown, never merged into
a known check; a field stated twice with different values is listed as ambiguous and not counted; a journal without
a Retro section is counted out by name. The inventory's counts in and out add up. The known spellings of the older
retro lines parse to the right numbers. The last test runs the tool on the real journals.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import retro_tally as rt  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def journal(retro: str | None, title: str = "# S0000: x\n\n## Brief\n- Goal: x\n") -> str:
    """A journal's text with the given Retro section body (None: no Retro section)."""
    if retro is None:
        return title + "\n## Verifier\n- Round 1: PASS\n"
    return title + "\n## Retro\n" + retro + "\n"


def parse(retro: str | None) -> rt.Retro:
    return rt.parse_journal(journal(retro))


class TheTemplateLine(unittest.TestCase):
    def test_the_template_line_parses_every_field(self):
        r = parse(
            "- Build 40 min, fix 10 min, 1 verifier round, findings 0H/1M/2L. Cheaper gate: none. "
            "Process checks: invariants 1 catch / 0 false positive, privacy scan 0 catch / 2 false positives"
        )
        self.assertEqual((r.build_min, r.fix_min, r.rounds, r.findings), (40, 10, 1, (0, 1, 2)))
        self.assertEqual(
            [(c.name, c.known, c.catch, c.fp) for c in r.checks],
            [("invariants", True, 1, 0), ("privacy scan", True, 0, 2)],
        )
        self.assertEqual(r.problems, [])

    def test_the_template_comment_line_is_not_read(self):
        r = parse(
            "(The template's line, plus at most one line; findings 9H/9M/9L, invariants 9 catch / 9 false "
            "positive)\n- Build 5 min, fix 0 min, 1 verifier round, findings 0H/0M/0L. Process checks: none "
            "fired."
        )
        self.assertEqual((r.build_min, r.fix_min, r.rounds, r.findings), (5, 0, 1, (0, 0, 0)))
        self.assertEqual(r.checks, [])
        self.assertTrue(r.checks_none_fired)


class OlderSpellings(unittest.TestCase):
    """Each spelling below is one the inventory holds (S0200-S1027)."""

    def test_hours_tildes_and_approximations(self):
        self.assertEqual(
            parse("- Build about 6 h, fix about 40 min, 1 verifier round, findings 0H/1M/3L.").build_min, 360
        )
        self.assertEqual(parse("- Build ~49 min, fix ~15 min, rounds 1, findings H0/M1/L4.").build_min, 49)
        self.assertEqual(parse("- Build about 1.5 h, fix about 2.5 h, 1 verifier round.").fix_min, 150)
        self.assertEqual(parse("- Build about 2 h 30 min, fix 5 min.").build_min, 150)

    def test_findings_spellings(self):
        self.assertEqual(parse("- rounds 1, findings H0/M1/L4.").findings, (0, 1, 4))
        self.assertEqual(parse("- findings 0H / 6M / 7L (round 1: V1 M, V2 M).").findings, (0, 6, 7))
        self.assertEqual(parse("- findings 1H (T1, latent)/2M (V1, F1)/7L.").findings, (1, 2, 7))
        self.assertEqual(parse("- Build 35 min, no verifier round (records), findings 0.").findings, (0, 0, 0))

    def test_round_spellings(self):
        self.assertEqual(parse("- Verifier rounds 1, findings H0/M0/L1.").rounds, 1)
        self.assertEqual(parse("- Build ~49 min, rounds 1, findings H0/M1/L4.").rounds, 1)
        self.assertEqual(parse("- Build 35 min, no verifier round (records), findings 0.").rounds, 0)
        self.assertEqual(parse("- One verifier round, findings 1H/0M/2L.").rounds, 1)
        self.assertEqual(parse("- 3 verifier rounds (round 1, a fresh round, round 2), findings 0H/5M/8L.").rounds, 3)
        self.assertEqual(parse("- Build about 2 h, no fix round, 1 verifier round.").fix_min, 0)

    def test_check_spellings(self):
        r = parse(
            "- Build 1 min. Checks fired: generated 0 catch / 0 false positive, invariants 0/0, "
            "deferrals 0 / 0, push gate 0 / 0."
        )
        self.assertEqual(
            [(c.name, c.catch, c.fp) for c in r.checks],
            [("generated", 0, 0), ("invariants", 0, 0), ("deferrals", 0, 0), ("push gate", 0, 0)],
        )
        self.assertEqual(r.problems, [])

    def test_a_parenthetical_inside_a_check_clause_is_read_through(self):
        r = parse(
            "- Build 35 min. Process checks: check_staged 1 catch (Account board, invented rows) / 1 false "
            "positive (canvas.json inventory ranges)."
        )
        self.assertEqual(
            [(c.name, c.canonical, c.catch, c.fp) for c in r.checks], [("check_staged", "staged-file guard", 1, 1)]
        )

    def test_a_check_clause_outside_a_checks_label_counts_only_in_full_form(self):
        r = parse(
            "- Build ~49 min, rounds 1, findings H0/M1/L4. verifier 5 catch / 0 false positive. "
            "The classes were 1/0/3/2/5."
        )
        self.assertEqual([(c.name, c.catch, c.fp) for c in r.checks], [("verifier", 5, 0)])
        self.assertEqual(r.problems, [])

    def test_aliases_map_to_one_check(self):
        r = parse(
            "- Process checks: check_invariants 1 catch / 0 false positive, `check_capabilities` 0 / 1, "
            "retired-terms 1 catch / 0 false positive"
        )
        self.assertEqual([c.canonical for c in r.checks], ["invariants", "capabilities", "retired terms"])


class MustNotPass(unittest.TestCase):
    def test_a_malformed_check_clause_is_reported_and_not_counted(self):
        for clause in (
            "invariants 1 catch / false positive",
            "invariants one catch / 0 false positive",
            "invariants catch 1 / 0 false positive",
            "invariants 1 catch so far",
            "invariants 1 catch / 0 / 2",
            "invariants 1 / 0 false positive",
        ):
            with self.subTest(clause=clause):
                r = parse(f"- Build 5 min. Process checks: generated 1 catch / 0 false positive, {clause}.")
                self.assertEqual([c.name for c in r.checks], ["generated"])
                self.assertEqual(len(r.problems), 1, r.problems)
                self.assertIn("not parsed", r.problems[0])
                self.assertIn(clause.split(" ")[0], r.problems[0])

    def test_a_half_stated_clause_counts_one_number_and_is_listed(self):
        r = parse("- Build 5 min. Process checks: pyright 1 catch, mutants 4 catches, privacy scan 2 false positives")
        self.assertEqual(
            [(c.canonical, c.catch, c.fp, c.half) for c in r.checks],
            [("pyright", 1, None, True), ("mutants", 4, None, True), ("privacy scan", None, 2, True)],
        )
        t = rt.Tally()
        t.add("S0001-a.md", r)
        self.assertEqual((t.checks["mutants"].catch, t.checks["mutants"].fp, t.checks["mutants"].half), (4, 0, 1))
        self.assertEqual(len(t.half["S0001-a.md"]), 3)
        self.assertIn("false positives not stated", t.half["S0001-a.md"][0])

    def test_the_pair_forms(self):
        r = parse(
            "- Process checks: generated 1 catch / 0, privacy scan 4 false positives / 0 catch, "
            "mutants 2 catch at the fix / 0 false positive, meta-tests 0 / 0"
        )
        self.assertEqual(
            [(c.canonical, c.catch, c.fp) for c in r.checks],
            [("generated", 1, 0), ("privacy scan", 0, 4), ("mutants", 2, 0), ("meta-tests", 0, 0)],
        )
        self.assertEqual(r.problems, [])

    def test_a_long_prose_clause_is_not_a_check_name(self):
        r = parse("- Cheaper gate: a test that the brief should have named for the second key in the list 1 catch.")
        self.assertEqual(r.checks, [])
        self.assertEqual(len(r.problems), 1)

    def test_a_shorthand_clause_after_a_checks_label_that_does_not_parse_is_reported(self):
        r = parse("- Process checks: generated 0 / 0, invariants 0 /, push gate 0 / 0")
        self.assertEqual([c.name for c in r.checks], ["generated", "push gate"])
        self.assertEqual(len(r.problems), 1, r.problems)

    def test_a_check_name_typo_is_not_merged_into_another(self):
        r = parse("- Process checks: invarients 1 catch / 0 false positive, invariants 0 catch / 1 false positive")
        self.assertEqual(
            [(c.name, c.canonical, c.known) for c in r.checks],
            [("invarients", "invarients", False), ("invariants", "invariants", True)],
        )
        t = rt.Tally()
        t.add("S0001-a.md", r)
        self.assertEqual(t.checks["invariants"].catch, 0)
        self.assertEqual(t.checks["invarients"].catch, 1)
        self.assertFalse(t.checks["invarients"].known)

    def test_near_names_stay_apart(self):
        for typo in ("invariant", "capability", "generate", "privacy scans", "push-gate2", "retired term"):
            with self.subTest(typo=typo):
                r = parse(f"- Process checks: {typo} 1 catch / 0 false positive")
                self.assertEqual([(c.canonical, c.known) for c in r.checks], [(typo, False)])

    def test_a_field_stated_twice_with_different_values_is_ambiguous(self):
        r = parse("- Build 3 verifier rounds; findings round 1 0H/1M/5L, round 2 0H/1M/3L.")
        self.assertIsNone(r.findings)
        self.assertTrue(any("findings" in p and "ambiguous" in p for p in r.problems), r.problems)
        r = parse("- Build about 40 min, fix 5 min. Landed: build about 75 min, fix 20 min.")
        self.assertIsNone(r.build_min)
        self.assertTrue(any("build" in p and "ambiguous" in p for p in r.problems), r.problems)

    def test_the_same_value_twice_is_not_ambiguous(self):
        r = parse("- 1 verifier round, findings 0H/0M/1L. One verifier round in all.")
        self.assertEqual(r.rounds, 1)
        self.assertEqual(r.problems, [])

    def test_a_journal_without_a_retro_section(self):
        r = parse(None)
        self.assertFalse(r.has_section)
        r = parse("")
        self.assertTrue(r.has_section)
        self.assertTrue(r.empty)


class VerifierRoundOne(unittest.TestCase):
    """S1028 verifier round 1: F-1 (prose numbers are not verifier rounds), F-5 (a name list sharing one count),
    F-6 (a shared trailing false-positive count), F-3 (the finding tables, read reproducibly)."""

    def test_prose_rounds_are_not_verifier_rounds(self):
        for text in (
            "- Build 40 min, fix 30 min, findings 0H/1M/2L. Cheaper gate: one table would have saved rounds 2 and 3.",
            "- Build 40 min, fix 30 min, red team rounds 2, findings 0H/1M/2L.",
            "- Build 40 min, verifier rounds 2 to 5 in all.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(parse(text).rounds)

    def test_a_bare_rounds_clause_still_counts(self):
        self.assertEqual(parse("- Build ~49 min, rounds 1, findings H0/M1/L4.").rounds, 1)

    def test_real_journals_with_prose_round_numbers(self):
        folder = REPO / "design/journal"
        for name, allowed in (("S0264", (5, None)), ("S0282", (10, None)), ("S0290", (4, None))):
            with self.subTest(name=name):
                path = next(folder.glob(name + "-*.md"))
                self.assertIn(rt.parse_journal(path.read_text(encoding="utf-8")).rounds, allowed)

    def test_a_name_list_shares_the_next_count(self):
        r = parse("- Build 5 min. Process checks: invariants, capabilities, gate timer 0 / 0.")
        self.assertEqual(
            [(c.canonical, c.catch, c.fp) for c in r.checks],
            [("invariants", 0, 0), ("capabilities", 0, 0), ("gate timer", 0, 0)],
        )
        self.assertEqual(r.problems, [])

    def test_prose_before_a_count_outside_a_checks_label_is_not_a_name_list(self):
        r = parse("- Cheaper gate: none, a review, invariants 1 catch / 0 false positive.")
        self.assertEqual([c.canonical for c in r.checks], ["invariants"])

    def test_a_name_list_starts_only_at_the_label_or_after_a_count(self):
        r = parse(
            "- Process checks: invariants, capabilities, generated, push gate 0 catch / 0 false positive; the "
            "backlog ID clash was caught by the orchestrator, not a check; check_deferrals 1 catch / 0 false "
            "positive."
        )
        self.assertEqual(
            [(c.canonical, c.catch) for c in r.checks],
            [("invariants", 0), ("capabilities", 0), ("generated", 0), ("push gate", 0), ("deferrals", 1)],
        )

    def test_a_shared_zero_false_positive_count(self):
        r = parse("- Process checks: pyright 1 catch, concept_counters 1 catch, 0 false positives.")
        self.assertEqual(
            [(c.canonical, c.catch, c.fp, c.half) for c in r.checks],
            [("pyright", 1, 0, False), ("concept counters", 1, 0, False)],
        )
        self.assertEqual(r.problems, [])

    def test_a_shared_nonzero_false_positive_count_is_listed_not_split(self):
        r = parse("- Process checks: pyright 1 catch, concept_counters 1 catch, 2 false positives.")
        self.assertEqual([c.fp for c in r.checks], [None, None])
        self.assertEqual(len(r.problems), 1)
        self.assertIn("not split", r.problems[0])

    def test_finding_table_rows(self):
        text = journal("- Build 1 min.") + (
            "| ID | Severity | Class | Disposition |\n|---|---|---|---|\n"
            "| F1 | High | a | fixed |\n| F2 | Medium | (c) | row |\n| F1 | High | a | again |\n"
            "| DS-1 | High | a | = F1 |\n| F3 | Low | e | dropped |\n| F4 | Highish | a | no |\n"
        )
        r = rt.parse_journal(text)
        self.assertEqual(
            [(i, s, c, p) for i, s, c, p in r.rows],
            [
                ("F1", "High", "a", False),
                ("F2", "Medium", "c", False),
                ("DS-1", "High", "a", True),
                ("F3", "Low", "e", False),
            ],
        )
        t = rt.Tally()
        t.add("S0001-a.md", r)
        tc = t.table_counts()
        self.assertEqual(tc["severity"], {"High": 2, "Medium": 1, "Low": 1})
        self.assertEqual(tc["highs"], ["S0001 F1 (a)"])


class Inventory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        files = {
            "S0001-full.md": journal(
                "- Build 10 min, fix 5 min, 1 verifier round, findings 0H/1M/0L. Process "
                "checks: invariants 1 catch / 0 false positive"
            ),
            "S0002-partial.md": journal(
                "- Build not timed, 1 verifier round, findings 0H/0M/2L. Process checks: "
                "invarients 0 catch / 1 false positive, generated 1 catch / false positive"
            ),
            "S0003-none.md": journal(None),
            "S0004-empty.md": journal(""),
            "S0005-prose.md": journal("- A good slice; nothing to count here."),
            "S1000-lane.md": journal(
                "- Build 1 h, fix 0 min, 1 verifier round, findings 0H/0M/0L. Process checks: none fired."
            ),
            "G2-broad-review.md": journal("- Build 99 min"),
            "README.md": "# Slice journal\n",
            "notes.txt": "x",
        }
        for name, text in files.items():
            (self.dir / name).write_text(text, encoding="utf-8")

    def run_tool(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = rt.main(["--journal-dir", str(self.dir), *args])
        return code, out.getvalue()

    def test_counts_in_and_out_add_up(self):
        t = rt.tally_dir(self.dir)
        inv = t.inventory
        self.assertEqual(inv["slice_journals"], 6)
        self.assertEqual(sorted(inv["outside"]), ["G2-broad-review.md", "README.md"])
        self.assertEqual(inv["no_retro"], ["S0003-none.md"])
        self.assertEqual(inv["empty_retro"], ["S0004-empty.md"])
        self.assertEqual(inv["full"], ["S0001-full.md", "S1000-lane.md"])
        self.assertEqual(inv["partial"], ["S0002-partial.md"])
        self.assertEqual(inv["unparsed"], ["S0005-prose.md"])
        parts = (
            len(inv["no_retro"])
            + len(inv["empty_retro"])
            + len(inv["full"])
            + len(inv["partial"])
            + len(inv["unparsed"])
        )
        self.assertEqual(parts, inv["slice_journals"])

    def test_totals_count_only_what_parsed(self):
        t = rt.tally_dir(self.dir)
        self.assertEqual(t.field_sum("build_min"), (70, 2))
        self.assertEqual(t.field_sum("rounds"), (3, 3))
        self.assertEqual(t.findings_sum(), ((0, 1, 2), 3))
        self.assertEqual((t.checks["invariants"].catch, t.checks["invariants"].fp), (1, 0))
        self.assertEqual((t.checks["invarients"].catch, t.checks["invarients"].fp), (0, 1))
        self.assertEqual((t.checks["generated"].catch, t.checks["generated"].fp), (0, 0))
        self.assertEqual(t.checks["generated"].slices, [])
        self.assertEqual(len(t.problems["S0002-partial.md"]), 1)

    def test_the_range_selects_by_slice_number(self):
        t = rt.tally_dir(self.dir, lo=2, hi=999)
        self.assertEqual(t.inventory["slice_journals"], 4)
        self.assertEqual(t.inventory["out_of_range"], 2)

    def test_the_report_names_what_did_not_parse(self):
        code, out = self.run_tool()
        self.assertEqual(code, 0)
        self.assertIn("S0002-partial.md", out)
        self.assertIn("generated 1 catch / false positive", out)
        self.assertIn("invarients", out)
        self.assertIn("unknown", out)
        self.assertIn("S0003-none.md", out)

    def test_json_gives_the_same_numbers(self):
        code, out = self.run_tool("--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["totals"]["build_min"], {"sum": 70, "slices": 2})
        self.assertEqual(data["checks"]["invariants"]["catch"], 1)
        self.assertEqual(data["inventory"]["slice_journals"], 6)
        self.assertEqual(len(data["slices"]), 6)

    def test_a_missing_folder_is_an_error_that_names_it(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = rt.main(["--journal-dir", str(self.dir / "gone")])
        self.assertEqual(code, 2)
        self.assertIn("gone", err.getvalue())


class TheRealJournals(unittest.TestCase):
    def test_every_journal_is_accounted_for(self):
        folder = REPO / "design/journal"
        t = rt.tally_dir(folder)
        inv = t.inventory
        names = sorted(p.name for p in folder.glob("*.md"))
        slices = [n for n in names if rt.slice_number(n) is not None]
        self.assertEqual(inv["slice_journals"], len(slices))
        self.assertEqual(sorted(inv["outside"]), sorted(set(names) - set(slices)))
        parts = (
            len(inv["no_retro"])
            + len(inv["empty_retro"])
            + len(inv["full"])
            + len(inv["partial"])
            + len(inv["unparsed"])
        )
        self.assertEqual(parts, inv["slice_journals"])


if __name__ == "__main__":
    unittest.main()
