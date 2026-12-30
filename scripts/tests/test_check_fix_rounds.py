"""Meta-tests for scripts/check_fix_rounds.py (PROCESS.md §3.5 item 3; IMP-0148, S1047).

The rule, from the spec: a second fix round on one mechanism needs the owner's options note, one option simplifying
or removing the mechanism; a journal records that note before its second fix round's section. Each planted journal
that must not pass sits beside the form that must (EP-29); the last tests run the check on the real journals.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_fix_rounds as cfr  # noqa: E402

ROUND_1 = "# S9999: x\n\n## Brief\n- Goal: x\n\n## Fix round 1\n- Fixed V1.\n\n"


def journal(middle: str, heading: str = "## Fix round 2") -> str:
    return ROUND_1 + middle + f"\n\n{heading}\n- Fixed V2.\n"


class SecondRoundNeedsANote(unittest.TestCase):
    def test_a_second_fix_round_with_no_note_is_refused(self) -> None:
        for heading in (
            "## Fix round 2",
            "### Fix round 3",
            "## Decisions, fix round 2",
            "## Hand-off, fix round 2",
            "## Round 2 fixes",
            "#### fix round 12 (the last)",
        ):
            with self.subTest(heading=heading):
                found = cfr.problem_in(journal("## Verifier round 2\n- FAIL.", heading), "S9999.md")
                self.assertIsNotNone(found)
                assert found is not None
                self.assertIn("S9999.md:", found)

    def test_a_note_without_a_simplify_or_remove_option_is_refused(self) -> None:
        for middle in (
            "- Options note: design/inbox/x.md, options Stricter exact and Group copies first",
            "- **Q2.** Asked: \"How should we go on?\" Answer: \"Fix round 3's findings (Rec.)\"",
            "- Options note: not needed: other",  # a reason under 20 characters
            "- Options note:",
        ):
            with self.subTest(middle=middle):
                self.assertIsNotNone(cfr.problem_in(journal(middle), "S9999.md"))

    def test_a_note_after_the_second_rounds_heading_does_not_count(self) -> None:
        text = ROUND_1 + "## Fix round 2\n- Fixed.\n\n- Options note: offered Simplify the matcher\n"
        self.assertIsNotNone(cfr.problem_in(text, "S9999.md"))

    def test_the_words_split_across_paragraphs_do_not_make_a_note(self) -> None:
        middle = "- Asked the owner about the order.\n\n- Answer: keep it.\n\n- We will simplify later."
        self.assertIsNotNone(cfr.problem_in(journal(middle), "S9999.md"))

    def test_a_recorded_note_passes(self) -> None:
        for middle in (
            "- Options note: design/inbox/20261227-matcher.md, option A Simplify: show, don't pair",
            "Options note: offered Remove the bulk buttons (Rec.)",
            "- **Options note**: design/inbox/x.md (simplify first)",
            "- **Q4.** Asked (question dialog): \"How should we go on?\" Answer: **\"Simplify: best effort (Rec.)\"**",
            "- Options note: not needed: round 2 fixes the parser, round 1 fixed the cap (another mechanism)",
        ):
            with self.subTest(middle=middle):
                self.assertIsNone(cfr.problem_in(journal(middle), "S9999.md"))

    def test_one_fix_round_or_only_verifier_rounds_need_no_note(self) -> None:
        self.assertIsNone(cfr.problem_in(ROUND_1 + "## Verifier round 2\n- PASS.\n", "S9999.md"))
        self.assertIsNone(cfr.problem_in("# S9999\n\n## Brief\n- Goal: x\n", "S9999.md"))


class RealJournals(unittest.TestCase):
    def test_the_check_refuses_a_planted_folder_and_names_the_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "S9999-planted.md").write_text(journal(""), encoding="utf-8")
            Path(tmp, "S9998-fine.md").write_text(ROUND_1, encoding="utf-8")
            self.assertEqual(cfr.main([tmp]), 1)
            self.assertEqual([f.split(":")[0] for f in cfr.check(Path(tmp))], ["S9999-planted.md"])

    def test_every_grandfathered_journal_on_this_tree_would_fail_without_the_list(self) -> None:
        for name in cfr.GRANDFATHERED:
            path = cfr.JOURNALS / name
            if path.exists():  # the lanes' journals reach this tree at their merge
                with self.subTest(name=name):
                    self.assertIsNotNone(cfr.problem_in(path.read_text(encoding="utf-8"), name))

    def test_the_real_journals_pass(self) -> None:
        self.assertEqual(cfr.check(), [])


if __name__ == "__main__":
    unittest.main()
