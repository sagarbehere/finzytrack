"""Meta-tests for scripts/check_invariants.py: fixtures it must flag and one it must pass."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_capabilities as cc  # noqa: E402
import check_invariants as ci  # noqa: E402

P1_TAG_DIRS = ("backend/", "engine/", "frontend/")


def p1_closing(root: Path, backlog: str, files: list[str]) -> set[str]:
    """The P1 rows a slice has handed off but not landed (S0173, F1; owner, 2026-11-29: "Narrow the exception
    (Recommended)"; IMPROVEMENTS.md IMP-0084): an `in-progress` P1 row counts as closing without its fixme only when a
    real product test is tagged with its ID, by the capability check's convention (`pytest.mark.closes("<ID>")` on a
    test or in `pytestmark`, or a `[<ID>]` title of a top-level `describe`/`it`/`test`), in a test file under
    backend/, engine/ or frontend/ (never scripts/tests) that holds no fixme marker and no switched-off test."""
    in_progress = {r["ID"] for r in ci.table_rows(backlog) if r.get("Status") == "in-progress"} & set(ci.P1_FINDINGS)
    pattern = "|".join(re.escape(i) for i in sorted(ci.P1_FINDINGS, key=len, reverse=True))
    tags = cc.real_tags(root, [f for f in files if f.startswith(P1_TAG_DIRS)], mark_name="closes", id_pattern=pattern)
    return in_progress & set(tags)

GOOD = """
### INV-01: First
- **Rule:** r
- **Why:** w
- **Enforced by:** `scripts/tests/test_one.py`
- **Status:** enforced

### INV-02: Second
- **Rule:** r
- **Why:** w
- **Enforced by:** planned: something.
- **Status:** pending (BL-0002, by L-A)
"""
BACKLOG = "| BL-0002 | Build enforcement for INV-02 | open | L-A |\n"


class InvariantCheck(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "scripts/tests").mkdir(parents=True)
        (self.root / "scripts/tests/test_one.py").write_text("# covers INV-01\n")
        (self.root / ".githooks").mkdir()
        (self.root / ".githooks/pre-push").write_text("run x python3 scripts/run_meta_tests.py\n")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_check(self, text: str, backlog: str | None = BACKLOG, exit_ms: str | None = None) -> list[str]:
        return ci.check(text, self.root, backlog, exit_ms)

    def test_good_file_passes(self) -> None:
        self.assertEqual(self.run_check(GOOD), [])

    def test_gap_in_numbering(self) -> None:
        self.assertTrue(self.run_check(GOOD.replace("INV-02", "INV-03")))

    def test_missing_why(self) -> None:
        self.assertTrue(any("Why" in e for e in self.run_check(GOOD.replace("- **Why:** w\n", "", 1))))

    def test_enforcement_file_missing(self) -> None:
        self.assertTrue(self.run_check(GOOD.replace("test_one.py", "test_nope.py")))

    def test_enforcement_file_not_tagged(self) -> None:
        (self.root / "scripts/tests/test_one.py").write_text("# no tag\n")
        self.assertTrue(any("does not mention" in e for e in self.run_check(GOOD)))

    def test_enforcement_file_that_never_runs(self) -> None:
        (self.root / "notes").mkdir()
        (self.root / "notes/docs.md").write_text("INV-01\n")
        text = GOOD.replace("`scripts/tests/test_one.py`", "`notes/docs.md`")
        self.assertTrue(any("no enforcement file is a test" in e for e in self.run_check(text)))

    def test_a_check_only_the_manual_ci_runs_enforces_nothing(self) -> None:  # S0031, M4
        (self.root / "scripts/check_x.py").write_text("# INV-01\n")
        (self.root / ".github/workflows").mkdir(parents=True)
        (self.root / ".github/workflows/ci.yml").write_text("run: python3 scripts/check_x.py\n")
        text = GOOD.replace("`scripts/tests/test_one.py`", "`scripts/check_x.py`")
        self.assertTrue(any("no enforcement file" in e for e in self.run_check(text)))
        (self.root / ".githooks/pre-commit").write_text("run y python3 scripts/check_x.py\n")
        self.assertEqual(self.run_check(text), [])

    def test_a_test_counts_only_where_the_pre_push_hook_runs_its_folder(self) -> None:  # S0031, M4
        for rel in ("frontend/e2e/harness.spec.ts", "scripts/acceptance/tests/test_x.py", "tests/test_x.py"):
            with self.subTest(rel=rel):
                (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
                (self.root / rel).write_text("// INV-01\n")
                text = GOOD.replace("scripts/tests/test_one.py", rel)
                self.assertTrue(any("no enforcement file" in e for e in self.run_check(text)), rel)
        (self.root / ".githooks/pre-push").write_text("run x python3 -m unittest discover -s scripts/oracle/tests -q\n")
        self.assertTrue(any("no enforcement file" in e for e in self.run_check(GOOD)))
        (self.root / ".githooks/pre-push").unlink()
        self.assertTrue(any("no enforcement file" in e for e in self.run_check(GOOD)))
        for folder, marker in ci.PUSHED_TEST_ROOTS.items():
            with self.subTest(folder=folder):
                rel = folder + "test_y.py"
                (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
                (self.root / rel).write_text("# INV-01\n")
                (self.root / ".githooks/pre-push").write_text(f"run x {marker}\n")
                self.assertEqual(self.run_check(GOOD.replace("scripts/tests/test_one.py", rel)), [])

    def test_an_engine_test_counts_only_while_the_pre_push_hook_runs_the_engines_pytest(self) -> None:  # S0049
        rel = "engine/tests/ledger/test_x.py"
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text("# INV-01\n")
        text = GOOD.replace("scripts/tests/test_one.py", rel)
        (self.root / ".githooks/pre-push").write_text("run x bash -c \"cd backend && .venv/bin/pytest -q\"\n")
        self.assertTrue(any("no enforcement file" in e for e in self.run_check(text)))
        (self.root / ".githooks/pre-push").write_text(
            "run x bash -c \"cd engine && .venv/bin/python -m pytest -q -x\"\n"
        )
        self.assertEqual(self.run_check(text), [])

    def test_the_real_pre_push_runs_every_test_root(self) -> None:
        hook = (Path(__file__).resolve().parents[2] / ".githooks/pre-push").read_text()
        self.assertEqual([m for m in ci.PUSHED_TEST_ROOTS.values() if m not in hook], [])
        self.assertEqual(ci.RUNNERS, [".githooks/pre-commit", ".githooks/pre-push"])

    def test_pending_without_backlog_item(self) -> None:
        self.assertTrue(self.run_check(GOOD, backlog="| BL-0009 | other | open |\n"))

    def test_pending_on_closed_item(self) -> None:
        self.assertTrue(self.run_check(GOOD, backlog="| BL-0002 | x | done | M3 |\n"))

    def test_a_mention_elsewhere_is_not_the_item(self) -> None:
        backlog = "| Invariant items (`BL-0002`) | 31 |\n| BL-0002 | x | done | M3 |\n"
        self.assertTrue(any("closed" in e for e in self.run_check(GOOD, backlog=backlog)))
        self.assertTrue(self.run_check(GOOD, backlog="- see BL-0002 for details\n"))

    def test_pending_past_milestone_exit(self) -> None:  # S0275: Phase S, then the lanes side by side, then v0.4
        self.assertEqual(self.run_check(GOOD, exit_ms="S"), [])
        self.assertEqual(self.run_check(GOOD, exit_ms="L-B"), [])
        self.assertEqual(self.run_check(GOOD, exit_ms="Platform"), [])
        self.assertTrue(self.run_check(GOOD, exit_ms="L-A"))
        self.assertTrue(self.run_check(GOOD, exit_ms="v0.4"))

    def test_bad_status(self) -> None:
        self.assertTrue(self.run_check(GOOD.replace("pending (BL-0002, by L-A)", "pending (BL-TBD, by L-A)")))

    def test_a_pending_invariant_due_by_an_old_milestone_is_refused(self) -> None:  # S0275
        for due in ("M3", "M2", "M1a", "L-Nowhere", "v0.4", "s"):
            with self.subTest(due=due):
                found = self.run_check(GOOD.replace("by L-A)", f"by {due})"))
                self.assertTrue(any("milestone" in e or "Status must be" in e for e in found), found)
        for due in ("S", "L-B", "L-Accounts", "L-Investments", "L-Assistant", "L-Settings", "L-Workspaces", "Platform",
                    "post-v0.4"):
            with self.subTest(due=due):
                self.assertEqual(self.run_check(GOOD.replace("by L-A)", f"by {due})")), [])

    def test_an_enforcement_file_with_fixme_tests_enforces_nothing(self) -> None:  # S0029 verifier F4
        at = "\n" + "@"
        for rel, body in (
                ("scripts/tests/test_one.py", "# covers INV-01\nimport pytest" + at
                 + 'pytest.mark.fixme(id="BL-0002", due="M3", reason="r")\ndef test_x() -> None:\n    pass\n'),
                ("scripts/tests/test_one.py", "# covers INV-01\nimport pytest" + at + "pytest.mark.fixme\ndef test_x() -> None:\n    pass\n"),
                ("scripts/tests/one.test.ts", "// INV-01\nfixme({ id: 'BL-0002', due: 'M3', reason: 'r' }, 't', async () => {})\n")):
            with self.subTest(rel=rel, body=body[:40]):
                (self.root / rel).write_text(body)
                text = GOOD.replace("scripts/tests/test_one.py", rel)
                self.assertTrue(any("holds fixme tests" in e for e in self.run_check(text)))
        (self.root / "scripts/tests/test_one.py").write_text("# covers INV-01\ndef test_x() -> None:\n    pass\n")
        self.assertEqual(self.run_check(GOOD), [])


FINDINGS = """
| ID | Title | Sev | Area | Milestone | Status | Doubles | Ref |
|---|---|---|---|---|---|---|---|
| L1-06 | Layering | Medium | WS-X | S | {s0} | — | `review:L1` |
| L3-07 | dsum | Medium | WS-X | L-B | open | — | `review:L3` |
"""
ITEMS = """
| ID | Item | Area | Milestone | Status | Ref |
|---|---|---|---|---|---|
| BL-0001 | Corpus | WS-WRITE | {m1} | open | x |
"""


class BacklogAtMilestoneExit(unittest.TestCase):
    """Open review findings and items fail the exit of their milestone (S0023); closed ones never do."""

    def errors(self, backlog: str, exit_ms: str | None) -> list[str]:
        return ci.check_backlog(backlog, exit_ms)

    def fails_exit(self, bid: str, backlog: str, exit_ms: str) -> bool:
        """The exit refuses the row as still open at it (not for its shape, which any exit would also report)."""
        return any(bid in e and f"at the exit of {exit_ms}" in e for e in self.errors(backlog, exit_ms))

    def test_an_open_finding_fails_its_milestone_exit(self) -> None:
        self.assertTrue(self.fails_exit("L1-06", FINDINGS.format(s0="open"), "S"))
        self.assertTrue(self.fails_exit("L1-06", FINDINGS.format(s0="in-progress"), "S"))

    def test_it_also_fails_any_later_exit(self) -> None:  # S0275: every lane's exit, Platform's and v0.4's
        for exit_ms in ("L-A", "L-B", "L-Accounts", "L-Investments", "L-Assistant", "L-Settings", "L-Workspaces",
                        "Platform", "v0.4"):
            with self.subTest(exit_ms=exit_ms):
                self.assertTrue(self.fails_exit("L1-06", FINDINGS.format(s0="open"), exit_ms))

    def test_closed_findings_pass(self) -> None:
        for status in ("done", "removed", "post-v0.4", "parked"):
            with self.subTest(status=status):
                self.assertEqual(self.errors(FINDINGS.format(s0=status), "S"), [])

    def test_a_later_milestone_does_not_fail_an_earlier_exit(self) -> None:
        self.assertEqual(self.errors(FINDINGS.format(s0="done"), "S"), [])
        self.assertTrue(self.fails_exit("L3-07", FINDINGS.format(s0="done"), "L-B"))
        self.assertTrue(self.fails_exit("L3-07", FINDINGS.format(s0="done"), "v0.4"))

    def test_another_lane_does_not_fail_a_lanes_exit(self) -> None:  # S0275: the lanes run side by side
        for exit_ms in ("L-A", "L-Accounts", "Platform"):
            with self.subTest(exit_ms=exit_ms):
                self.assertEqual(self.errors(FINDINGS.format(s0="done"), exit_ms), [])

    def test_an_item_due_after_v0_4_fails_no_exit(self) -> None:  # S0275
        for exit_ms in ("S", "L-A", "Platform", "v0.4"):
            with self.subTest(exit_ms=exit_ms):
                self.assertEqual(self.errors(ITEMS.format(m1="post-v0.4"), exit_ms), [])

    def test_without_an_exit_only_the_shape_is_checked(self) -> None:
        self.assertEqual(self.errors(FINDINGS.format(s0="open"), None), [])

    def test_a_note_after_the_value_is_kept(self) -> None:
        self.assertTrue(self.errors(ITEMS.format(m1="Platform (agent)"), "Platform"))
        self.assertTrue(self.errors(ITEMS.format(m1="S (agent)"), "S"))
        self.assertEqual(self.errors(ITEMS.format(m1="L-B (agent)"), "L-A"), [])

    def test_an_open_row_with_an_old_milestone_is_refused(self) -> None:  # S0275: the M-values are history
        for cell in ("M0", "M1", "M1a", "M2", "M2 (lane shared-fe)", "M4", "M6", "M12", "M3 (agent)"):
            with self.subTest(cell=cell):
                self.assertTrue(any("needs a milestone" in e for e in self.errors(ITEMS.format(m1=cell), None)))
                closed = ITEMS.format(m1=cell).replace("| open |", "| done |")
                self.assertEqual(self.errors(closed, None), [])

    def test_unknown_status_is_refused(self) -> None:
        self.assertTrue(any("status" in e for e in self.errors(FINDINGS.format(s0="fixed"), None)))

    def test_open_item_without_a_milestone_is_refused(self) -> None:
        for cell in ("—", "later", "M99", "", "S0275", "Sx", "L-", "L-Nowhere", "L-a", "l-A", "Platforms", "platform",
                     "post-v0.5", "post-v0.4x", "v0.4", "L-A/L-B", "S."):
            with self.subTest(cell=cell):
                self.assertTrue(any("needs a milestone" in e for e in self.errors(ITEMS.format(m1=cell), None)))

    def test_tables_without_an_id_header_are_not_items(self) -> None:
        other = "| Double | Canonical | Milestone |\n|---|---|---|\n| L1-06 | L1-07 | M0 |\n"
        status = "| Status | Meaning |\n|---|---|\n| open | Not started. |\n"
        self.assertEqual(self.errors(other + "\n" + status, "v0.4"), [])

    def test_a_table_ends_at_a_non_table_line(self) -> None:
        backlog = "| ID | Milestone | Status |\n|---|---|---|\n\ntext\n| L1-06 | M0 | open |\n"
        self.assertEqual(self.errors(backlog, "S"), [])  # a headerless row is not under an ID table

    def test_an_id_on_two_rows_is_refused(self) -> None:  # S0033 verifier F2
        twice = ITEMS.format(m1="L-A") + "| BL-0001 | Corpus | WS-WRITE | L-A | done | x |\n"
        self.assertTrue(any("BL-0001" in e and "more than one row" in e for e in self.errors(twice, None)))
        other = "\n| ID | Item | Area | Milestone | Status | Ref |\n|---|---|---|---|---|---|\n" \
                "| BL-0001 | Corpus again | WS-QA | L-Assistant | open | x |\n"
        self.assertTrue(any("BL-0001" in e for e in self.errors(ITEMS.format(m1="L-A") + other, None)))
        self.assertEqual(self.errors(ITEMS.format(m1="L-A") + "| BL-0002 | Other | WS-QA | M6 | done | x |\n", None),
                         [])

    def test_the_real_backlog_has_a_valid_shape(self) -> None:
        text = (Path(__file__).resolve().parents[2] / "design/backlog.md").read_text(encoding="utf-8")
        self.assertEqual(self.errors(text, None), [])
        self.assertTrue(len(ci.table_rows(text)) > 250)  # 299 rows on 2026-10-25: catches a parser that reads nothing

    def test_item_tables_in_another_shape_are_refused(self) -> None:  # S0023 verifier F1: fail closed on shape
        row = "| L1-06 | x | M0 | open |\n"
        for header in ("| Id | Title | Milestone | Status |", "| **ID** | Title | Milestone | Status |",
                       "| Item ID | Title | Milestone | Status |", "| ID | Title | Milestone | State |",
                       "| ID | Title | Due | Status |"):
            with self.subTest(header=header):
                table = f"{header}\n|---|---|---|---|\n{row}"
                self.assertTrue(any("item table" in e for e in self.errors(table, None)))
        for prefix in ("  ", "> "):
            with self.subTest(prefix=prefix):
                table = "".join(prefix + ln + "\n" for ln in ("| ID | Title | Milestone | Status |", "|---|---|---|---|", row.strip()))
                self.assertTrue(any("item table" in e for e in self.errors(table, None)))

    def test_main_applies_the_backlog_rule_at_exit(self) -> None:  # S0023 verifier F3
        import os
        from unittest import mock
        invs = "### INV-01: One\n- **Rule:** r\n- **Why:** w\n- **Enforced by:** planned.\n- **Status:** pending (BL-0002, by L-A)\n"
        for status, want in (("open", 1), ("done", 0)):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "design").mkdir()
                (root / "design/INVARIANTS.md").write_text(invs)
                (root / "design/backlog.md").write_text(
                    "| ID | Item | Area | Milestone | Status | Ref |\n|---|---|---|---|---|---|\n"
                    "| BL-0002 | x | a | L-A | open | r |\n"
                    f"| L1-06 | y | a | S | {status} | r |\n")
                with mock.patch.dict(os.environ, {"FT_MILESTONE_EXIT": "S"}):
                    self.assertEqual(ci.main(root), want)

    def test_main_refuses_an_unknown_exit_name(self) -> None:
        import os
        from unittest import mock
        for name in ("m0", "M0", "M2", "M12", "post-v0.4", "s", "L-Nowhere"):  # S0275: no exit after v0.4
            with self.subTest(name=name), mock.patch.dict(os.environ, {"FT_MILESTONE_EXIT": name}):
                self.assertEqual(ci.main(), 1)


class MovesWithSitsOnItsConsumer(unittest.TestCase):
    """S0275 verifier V1-1: an open row whose text says `moves with <ID> (IMP-0070)` is due where its open consumer
    is; 20 rows re-tagged by area contradicted their own citation. A closed consumer is history and not compared."""

    HEAD = "| ID | Item | Area | Milestone | Status | Ref |\n|---|---|---|---|---|---|\n"

    def table(self, *rows: tuple[str, str, str, str]) -> str:
        return self.HEAD + "".join(f"| {bid} | x | WS-QA | {cell} | {status} | {ref} |\n" for bid, cell, status, ref in rows)

    def moves_errors(self, *rows: tuple[str, str, str, str]) -> list[str]:
        return [e for e in ci.check_backlog(self.table(*rows), None) if "moves with" in e]

    def test_a_row_on_another_milestone_than_its_consumer_is_refused(self) -> None:
        for cell, consumer_cell, status in (("Platform", "L-Accounts", "open"), ("L-A", "L-Accounts", "in-progress"),
                                            ("S", "L-A", "open"), ("L-A (agent)", "Platform", "open"),
                                            ("L-Workspaces", "post-v0.4", "open")):
            with self.subTest(cell=cell, consumer=consumer_cell):
                found = self.moves_errors(("BL-0355", cell, status, "`S0201`; moves with I1 (IMP-0070)"),
                                          ("I1", consumer_cell, "open", "r"))
                self.assertEqual(len(found), 1)
                self.assertIn("BL-0355", found[0])
                self.assertIn("I1", found[0])

    def test_a_consumer_that_is_not_a_row_is_refused(self) -> None:
        self.assertTrue(self.moves_errors(("BL-0355", "L-A", "open", "moves with I99 (IMP-0070)")))

    def test_each_citation_is_checked(self) -> None:
        self.assertTrue(self.moves_errors(
            ("BL-0122", "L-A", "open", "moves with L3-02 (IMP-0070); moves with L3-08 (IMP-0070)"),
            ("L3-02", "L-A", "open", "r"), ("L3-08", "L-Accounts", "in-progress", "r")))

    def test_a_row_on_its_consumers_milestone_passes(self) -> None:  # @regression-guard (S0275 V1-1)
        self.assertEqual(self.moves_errors(("BL-0355", "L-Accounts", "open", "moves with I1 (IMP-0070)"),
                                           ("I1", "L-Accounts (agent)", "in-progress", "r")), [])

    def test_history_is_not_compared(self) -> None:  # @regression-guard (S0275 V1-1)
        # a closed row's cell, a closed consumer, and loose words that are not the rule's citation
        self.assertEqual(self.moves_errors(("BL-0355", "M4", "done", "moves with I1 (IMP-0070)"),
                                           ("I1", "L-Accounts", "open", "r")), [])
        self.assertEqual(self.moves_errors(("BL-0355", "L-A", "open", "moves with I1 (IMP-0070)"),
                                           ("I1", "M4", "done", "r")), [])
        self.assertEqual(self.moves_errors(("BL-0355", "L-A", "open", "moves with I1; Moves with I1 (IMP-0070)"),
                                           ("I1", "L-Accounts", "open", "r")), [])


class RenumberingRecord(unittest.TestCase):
    """S0292: what one backlog file can show of a renumbering (`renumbered from <old ID>` on the row that took the new
    ID): one old ID is claimed by one row, a row claims one old ID, never its own, and claims form no cycle."""

    HEAD = "| ID | Item | Area | Milestone | Status | Ref |\n|---|---|---|---|---|---|\n"

    def errors(self, *rows: tuple[str, str, str]) -> list[str]:
        text = self.HEAD + "".join(f"| {bid} | x | WS-QA | S | {status} | {ref} |\n" for bid, status, ref in rows)
        return [e for e in ci.check_backlog(text, None) if "renumbered" in e]

    def test_two_rows_claim_one_old_id(self) -> None:
        found = self.errors(("BL-0505", "open", "renumbered from BL-0504"),
                            ("BL-0506", "done", "renumbered from BL-0504"))
        self.assertEqual(len(found), 1)
        self.assertIn("BL-0504", found[0])

    def test_one_row_claims_two_old_ids(self) -> None:
        self.assertTrue(self.errors(("BL-0505", "open", "renumbered from BL-0503; renumbered from BL-0504")))
        self.assertTrue(self.errors(("BL-0505", "open", "renumbered from BL-0504; renumbered from BL-0504")))

    def test_a_row_claims_its_own_id(self) -> None:
        self.assertTrue(self.errors(("BL-0504", "open", "renumbered from BL-0504")))

    def test_a_cycle(self) -> None:
        self.assertTrue(self.errors(("BL-0504", "open", "renumbered from BL-0505"),
                                    ("BL-0505", "open", "renumbered from BL-0504")))
        self.assertTrue(self.errors(("BL-0504", "open", "renumbered from BL-0506"),
                                    ("BL-0505", "done", "renumbered from BL-0504"),
                                    ("BL-0506", "open", "renumbered from BL-0505")))

    def test_prose_is_no_second_claim(self) -> None:  # @regression-guard (S0292 F2: the base 9b2a0004 passes it; the hand-off 00d68e93 fails it)
        # S0292 verifier F2 (P5): the claim is a `;`-part of the Ref cell; the words inside a sentence are prose
        self.assertEqual(self.errors(("BL-0490", "open", "see BL-0505 (renumbered from BL-0504)"),
                                     ("BL-0505", "open", "x; renumbered from BL-0504")), [])
        self.assertEqual(self.errors(("BL-0505", "open", "x, renumbered from BL-0504; renumbered from BL-0503")), [])

    def test_the_merged_shapes_pass(self) -> None:  # @regression-guard (S0292, D3)
        # the old ID is the other branch's row after the merge; a row of the old ID renumbered from a third (a rare
        # merge of two renumberings) is not a cycle; a closed row keeps its claim as history
        self.assertEqual(self.errors(("BL-0504", "open", "r"), ("BL-0505", "open", "renumbered from BL-0504")), [])
        self.assertEqual(self.errors(("BL-0504", "open", "renumbered from BL-0490"),
                                     ("BL-0505", "open", "renumbered from BL-0504")), [])
        self.assertEqual(self.errors(("BL-0505", "done", "renumbered from BL-0504")), [])


FIXME_BACKLOG = """
| ID | Title | Sev | Area | Milestone | Status | Doubles | Ref |
|---|---|---|---|---|---|---|---|
| L4-01 | Open slots | Critical | WS-IMPORT | L-A | open | — | r |
| I4 | Atomic publish | High | WS-MIRROR | Platform (agent) | open | — | r |
| L8-02 | Save | High | WS-FE | L-B | in-progress | — | r |
| L1-06 | Layering | Medium | WS-X | M0 | done | — | r |
| BL-0062 | Guard | Low | WS-QA | — | parked | — | r |
| L9-18 | Gone | Low | WS-UI | M2 | removed | — | r |
"""
DECO = "\n\n\n" + "@"  # joined at runtime: a newline escape before `@` reads as an email to the privacy scan
PY_OK = 'import pytest' + DECO + 'pytest.mark.fixme(id="L4-01", due="L-A", reason="capability not built")\ndef test_x() -> None:\n    pass\n'
TS_OK = ("import { fixme } from '../fixme'\n\n"
         "fixme({ id: 'L4-01', due: 'L-A', reason: 'capability not built' }, 'fills open slots', async () => {})\n")


def lines(*parts: str) -> str:
    """A fixture's source, one line per part (no escaped newline touches a decorator's `@`: the privacy scan reads
    such a pair as an email, S0173 round 1)."""
    return "\n".join(parts) + "\n"


class P1ClosingTag(unittest.TestCase):
    """S0173 F1: what lets an in-progress P1 row pass without its fixme, and what does not (EP-29 must-not-pass)."""

    BACKLOG = "| ID | Title | Milestone | Status |\n|---|---|---|---|\n| L10-02 | x | M3 | in-progress |\n"

    def closing(self, files: dict[str, str]) -> set[str]:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for rel, text in files.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text, encoding="utf-8")
            return p1_closing(root, self.BACKLOG, list(files))

    def test_a_real_tagged_backend_test_closes(self) -> None:
        text = lines("import pytest", "", '@pytest.mark.closes("L10-02")', "def test_x():", "    assert True")
        self.assertEqual(self.closing({"backend/tests/integrity/test_x.py": text}), {"L10-02"})

    def test_a_tag_in_pytestmark_and_a_frontend_title_close(self) -> None:
        py = 'import pytest\n\npytestmark = pytest.mark.closes("L10-02")\n\ndef test_x():\n    assert True\n'
        self.assertEqual(self.closing({"engine/tests/test_x.py": py}), {"L10-02"})
        ts = "describe('[L10-02] x', () => {\n  it('y', () => {})\n})\n"
        self.assertEqual(self.closing({"frontend/tests/unit/x.test.ts": ts}), {"L10-02"})

    def test_the_vacuous_repro_does_not_close(self) -> None:
        """The verifier's repro: the meta-test itself names every P1 id; naming is not tagging."""
        self.assertEqual(self.closing({"scripts/tests/test_meta.py": 'P1 = {"L10-02"}\n'}), set())
        self.assertEqual(self.closing({"backend/tests/test_x.py": 'IDS = ["L10-02"]\ndef test_x():\n    pass\n'}),
                         set())

    def test_a_tag_only_in_a_comment_does_not_close(self) -> None:
        text = '# @pytest.mark.closes("L10-02")\ndef test_x():\n    assert True\n'
        self.assertEqual(self.closing({"backend/tests/test_x.py": text}), set())

    def test_a_tag_on_a_fixme_test_does_not_close(self) -> None:
        text = lines("import pytest", "", '@pytest.mark.closes("L10-02")',
                     '@pytest.mark.fixme(id="L10-02", due="M3", reason="x")', "def test_x():", "    assert True")
        self.assertEqual(self.closing({"backend/tests/integrity/test_x.py": text}), set())

    def test_a_tag_only_in_scripts_tests_does_not_close(self) -> None:
        text = lines("import unittest", "import pytest", "", "", "class T(unittest.TestCase):",
                     '    @pytest.mark.closes("L10-02")', "    def test_x(self):", "        pass")
        self.assertEqual(self.closing({"scripts/tests/test_x.py": text}), set())

    def test_a_tagged_p1_row_that_is_open_does_not_close(self) -> None:
        """Round 2 (R2-F2): the status filter: an `open` P1 row with a real tag is not handed off."""
        self.BACKLOG = "| ID | Title | Milestone | Status |\n|---|---|---|---|\n| L10-02 | x | M3 | open |\n"
        text = lines("import pytest", "", '@pytest.mark.closes("L10-02")', "def test_x():", "    assert True")
        self.assertEqual(self.closing({"backend/tests/integrity/test_x.py": text}), set())

    def test_an_in_progress_row_that_is_not_p1_does_not_close(self) -> None:
        """Round 2 (R2-F2): the P1 filter: a tagged in-progress row that is no P1 finding is not this rule's."""
        self.BACKLOG = "| ID | Title | Milestone | Status |\n|---|---|---|---|\n| BL-0001 | x | M3 | in-progress |\n"
        text = lines("import pytest", "", '@pytest.mark.closes("BL-0001")', "def test_x():", "    assert True")
        self.assertEqual(self.closing({"backend/tests/integrity/test_x.py": text}), set())

    def test_a_row_that_is_not_in_progress_or_not_p1_does_not_close(self) -> None:
        text = lines("import pytest", "", '@pytest.mark.closes("BL-0001")', "def test_x():", "    assert True")
        self.assertEqual(self.closing({"backend/tests/test_x.py": text}), set())


class FixmeMarkers(unittest.TestCase):
    """S0029: every fixme names an open backlog row with the same milestone; the row keeps the exit run red."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def put(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def errors(self, backlog: str = FIXME_BACKLOG, exit_ms: str | None = None) -> list[str]:
        return ci.check_fixme(self.root, backlog, exit_ms)

    def py(self, marker: str) -> list[str]:
        self.put("backend/tests/integrity/test_x.py", PY_OK.replace(
            'pytest.mark.fixme(id="L4-01", due="L-A", reason="capability not built")', marker))
        return self.errors()

    def ts(self, text: str, rel: str = "frontend/tests/unit/integrity/x.test.ts") -> list[str]:
        self.put(rel, text)
        return self.errors()

    def test_a_marker_on_an_open_row_with_its_milestone_passes(self) -> None:
        self.put("backend/tests/integrity/test_x.py", PY_OK)
        self.put("frontend/tests/unit/integrity/x.test.ts", TS_OK)
        self.put("frontend/e2e/flows/a7.spec.ts", TS_OK)
        self.assertEqual(self.errors(), [])

    def test_in_progress_counts_as_open(self) -> None:
        self.assertEqual(self.py('pytest.mark.fixme(id="L8-02", due="L-B", reason="capability not built")'), [])

    def test_a_row_with_a_note_is_due_its_value(self) -> None:  # S0275
        self.assertEqual(self.py('pytest.mark.fixme(id="I4", due="Platform", reason="capability not built")'), [])
        self.assertTrue(self.py('pytest.mark.fixme(id="I4", due="Platform (agent)", reason="capability not built")'))

    def test_a_fixme_due_by_an_old_milestone_is_refused(self) -> None:  # S0275: also on a row still in M-values
        self.assertTrue(self.py('pytest.mark.fixme(id="L4-01", due="M6", reason="capability not built")'))
        old = FIXME_BACKLOG.replace("| WS-IMPORT | L-A |", "| WS-IMPORT | M6 |")
        self.put("backend/tests/integrity/test_x.py", PY_OK.replace('due="L-A"', 'due="M6"'))
        self.assertTrue(any("L4-01" in e for e in self.errors(old)))

    def test_python_markers_that_must_not_pass(self) -> None:
        bad = {
            "no id": 'pytest.mark.fixme(due="L-A", reason="capability not built")',
            "no due": 'pytest.mark.fixme(id="L4-01", reason="capability not built")',
            "no reason": 'pytest.mark.fixme(id="L4-01", due="L-A")',
            "empty reason": 'pytest.mark.fixme(id="L4-01", due="L-A", reason="")',
            "bare marker": "pytest.mark.fixme",
            "positional": 'pytest.mark.fixme("L4-01", "L-A", "capability not built")',
            "unknown id": 'pytest.mark.fixme(id="L4-99", due="L-A", reason="capability not built")',
            "id in prose": 'pytest.mark.fixme(id="see L4-01", due="L-A", reason="capability not built")',
            "closed id": 'pytest.mark.fixme(id="L1-06", due="M0", reason="capability not built")',
            "parked id": 'pytest.mark.fixme(id="BL-0062", due="M0", reason="capability not built")',
            "removed id": 'pytest.mark.fixme(id="L9-18", due="M2", reason="capability not built")',
            "other milestone": 'pytest.mark.fixme(id="L4-01", due="L-B", reason="capability not built")',
            "old milestone": 'pytest.mark.fixme(id="L4-01", due="M6", reason="capability not built")',
            "unknown milestone": 'pytest.mark.fixme(id="L4-01", due="M66", reason="capability not built")',
            "computed id": 'pytest.mark.fixme(id=ID, due="L-A", reason="capability not built")',
            "extra keyword": 'pytest.mark.fixme(id="L4-01", due="L-A", reason="r", extra="x")',
            "positional and keywords": 'pytest.mark.fixme("x", id="L4-01", due="L-A", reason="r")',
        }
        for name, marker in bad.items():
            with self.subTest(name):
                self.assertTrue(self.py(marker), marker)

    def test_an_aliased_or_module_level_alias_is_refused(self) -> None:
        self.put("backend/tests/test_alias.py", "import pytest\nfm = pytest.mark.fixme" + DECO + "fm(id='L4-01', due='L-A', reason='r')\ndef test_x() -> None:\n    pass\n")
        self.assertTrue(any("fixme" in e for e in self.errors()))

    def test_from_import_of_mark_is_still_checked(self) -> None:
        self.put("backend/tests/test_mark.py", "from pytest import mark" + DECO + "mark.fixme(id='L4-99', due='L-A', reason='r')\ndef test_x() -> None:\n    pass\n")
        self.assertTrue(any("L4-99" in e for e in self.errors()))

    def test_a_module_level_pytestmark_is_checked(self) -> None:
        self.put("backend/tests/test_mod.py", "import pytest\npytestmark = pytest.mark.fixme(id='L1-06', due='M0', reason='r')\n")
        self.assertTrue(any("L1-06" in e for e in self.errors()))

    def test_an_unparseable_test_file_fails_closed(self) -> None:
        self.put("backend/tests/test_broken.py", "def (:\n")
        self.assertTrue(any("parse" in e for e in self.errors()))

    def test_typescript_markers_that_must_not_pass(self) -> None:
        call = "fixme({{ id: '{i}', due: '{d}', reason: '{r}' }}, 'title', async () => {{}})\n"
        bad = {
            "unknown id": call.format(i="L4-99", d="L-A", r="capability not built"),
            "closed id": call.format(i="L1-06", d="M0", r="capability not built"),
            "other milestone": call.format(i="L4-01", d="L-B", r="capability not built"),
            "old milestone": call.format(i="L4-01", d="M6", r="capability not built"),
            "empty reason": call.format(i="L4-01", d="L-A", r=""),
            "no id": "fixme({ due: 'L-A', reason: 'capability not built' }, 'title', async () => {})\n",
            "computed meta": "fixme(META, 'title', async () => {})\n",
            "raw playwright fixme": "test.fixme('title', async () => {})\n",
            "conditional playwright fixme": "test('t', async () => { test.fixme(true, 'later') })\n",
            "playwright expected failure": "test.fail('title', async () => {})\n",
            "describe fixme": "test.describe.fixme('group', () => {})\n",
            "raw vitest fails": "it.fails('title', async () => {})\n",
            "aliased helper": "import { fixme } from '../fixme'\nconst later = fixme\n",
            "aliased member": "const f = test.fixme\n",
            "indexed member": "test['fixme']('title', async () => {})\n",
            "indexed vitest fails": "it['fails']('title', async () => {})\n",
        }
        for name, text in bad.items():
            with self.subTest(name):
                self.assertTrue(self.ts(text), text)
                (self.root / "frontend/tests/unit/integrity/x.test.ts").unlink()

    def test_playwright_fixme_takes_its_details_from_the_helper(self) -> None:
        good = ("test.fixme(\n  'A7: title',\n  fixme({ id: 'L4-01', due: 'L-A', reason: 'capability not built' }),\n"
                "  async ({ page }) => {},\n)\n")
        self.assertEqual(self.ts(good, rel="frontend/e2e/integrity/a7.spec.ts"), [])
        bad = {
            "details not from the helper": "test.fixme('t', META, async () => {})\n",
            "helper with an unknown id": "test.fixme('t', fixme({ id: 'L4-99', due: 'L-A', reason: 'r' }), async () => {})\n",
            "helper with a closed id": "test.fixme('t', fixme({ id: 'L1-06', due: 'M0', reason: 'r' }), async () => {})\n",
            "computed title": "test.fixme(title, fixme({ id: 'L4-01', due: 'L-A', reason: 'r' }), async () => {})\n",
            "another object": "other.fixme('t', fixme({ id: 'L4-01', due: 'L-A', reason: 'r' }), async () => {})\n",
        }
        for name, text in bad.items():
            with self.subTest(name):
                self.assertTrue(self.ts(text, rel="frontend/e2e/integrity/a7.spec.ts"), text)

    def test_switching_a_test_off_is_refused_where_it_matters(self) -> None:  # S0029 verifier F3
        at = "\n" + "@"
        refused = {
            "backend/tests/integrity/test_a.py": "import pytest" + at + "pytest.mark.skip(reason='later')\ndef test_x():\n    assert False\n",
            "backend/tests/integrity/test_b.py": "import pytest" + at + "pytest.mark.xfail\ndef test_x():\n    assert False\n",
            "backend/tests/integrity/test_c.py": "import pytest\ndef test_x():\n    pytest.importorskip('app.importing')\n",
            "backend/tests/integrity/test_d.py": "import pytest\ndef test_x():\n    pytest.skip('later')\n",
            "backend/tests/integrity/test_e.py": "from pytest import skip\ndef test_x():\n    skip('later')\n",
            "backend/tests/integrity/test_f.py": "import pytest" + at + "pytest.mark.skipif(True, reason='x')\ndef test_x():\n    pass\n",
            "backend/tests/other/test_g.py": "import pytest\n# L4-01\ndef test_x():\n    pytest.xfail('later')\n",
            "backend/tests/other/test_h.py": "import pytest" + at + "pytest.mark.xfail(strict=False)\ndef test_x():\n    assert False\n",
            "frontend/tests/unit/a.test.ts": "import { it } from 'vitest'\nit.skip('x', () => { throw new Error() })\n",
            "frontend/tests/unit/b.test.ts": "import { it } from 'vitest'\nit.todo('x')\n",
            "frontend/tests/unit/c.test.ts": "import { describe, it } from 'vitest'\ndescribe.skip('x', () => { it('y', () => {}) })\n",
            "frontend/tests/unit/d.test.ts": "import { it } from 'vitest'\nit.skipIf(true)('x', () => {})\n",
            "frontend/tests/unit/e.test.ts": "import { it } from 'vitest'\nconst { fails: pending } = it\npending('x', () => {})\n",
            "frontend/tests/unit/f.test.ts": "import { it } from 'vitest'\nit['skip']('x', () => {})\n",
            "frontend/e2e/integrity/z.spec.ts": "import { test } from '@playwright/test'\ntest.skip('x', async () => {})\n",
        }
        for rel, body in refused.items():
            with self.subTest(rel):
                self.put(rel, body)
                self.assertTrue(self.errors(), rel)
                (self.root / rel).unlink()
        allowed = {  # outside the protected places Python keeps its platform skips and strict xfails (BL-0040)
            "backend/tests/content/test_case.py": "import pytest\ndef test_x():\n    pytest.skip('case-sensitive file system')\n",
            "backend/tests/content/test_known.py": "import pytest" + at + "pytest.mark.xfail(strict=True)\ndef test_x():\n    assert False\n",
            "frontend/tests/unit/g.test.ts": "import { it } from 'vitest'\nit('skips nothing', () => { const r = { skipped: 1 } })\n",
        }
        for rel, body in allowed.items():
            with self.subTest(rel):
                self.put(rel, body)
                self.assertEqual(self.errors(), [], rel)

    def test_the_helpers_call_only_their_runner_marker(self) -> None:  # S0029 verifier F9: pinned here, not in a test tree
        root = Path(__file__).resolve().parents[2]
        def code(rel: str) -> str:  # without comment lines, which describe the markers in prose
            text = (root / rel).read_text(encoding="utf-8")
            return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("//"))

        vitest = code("frontend/tests/fixme.ts")
        self.assertEqual(re.findall(r"\b(?:it|test|describe)\.\w+\(", vitest), ["it.fails("])
        e2e = code("frontend/e2e/fixme.ts")
        self.assertIn("ANNOTATION_TYPE = 'fixme'", e2e)
        # S1029: its one runner call is the Linux WebKit condition, and only that condition
        self.assertEqual(re.findall(r"\b(?:it|test|describe)\.\w+\(", e2e), ["test.fixme("])
        self.assertIn("test.fixme(\n    process.platform === 'linux' && browserName === 'webkit',", e2e)
        self.assertEqual(ci.FIXME_HELPERS, {"frontend/tests/fixme.ts", "frontend/e2e/fixme.ts"})

    # S1029 (owner, 2026-12-20: "B now"; IMP-0144): the one conditional marker, a test known to fail only in WebKit
    # on Linux. TODAY pins the date the `until` rule reads.
    TODAY = date(2026, 12, 20)
    def linux(self, i: str = "L4-01", d: str = "L-A", u: str = "2026-12-27", r: str = "fails on Linux",
              b: str = "browserName", head: str = "// [CAP-X] a flow\n", rel: str = "frontend/e2e/gallery/x.spec.ts",
              today: date | None = None) -> list[str]:
        text = (head + "import { fixmeOnLinuxWebkit } from '../fixme'\n\n"
                "test('t', async ({ page, browserName }) => {\n  fixmeOnLinuxWebkit(\n    {\n"
                f"      id: '{i}',\n      due: '{d}',\n      until: '{u}',\n      reason: '{r}',\n    }},\n"
                f"    {b},\n  )\n}})\n")
        self.put(rel, text)
        return ci.check_fixme(self.root, FIXME_BACKLOG, None, today=today or self.TODAY)

    def test_the_linux_webkit_fixme_in_its_one_form_passes(self) -> None:
        self.assertEqual(self.linux(), [])
        self.assertEqual(self.linux(u="2026-12-20"), [])  # due today is not past

    def test_linux_webkit_fixmes_that_must_not_pass(self) -> None:
        bad = {
            "unknown row": dict(i="L4-99"),
            "closed row": dict(i="L1-06", d="M0"),
            "other milestone": dict(d="L-B"),
            "no until": dict(u=""),
            "until not a date": dict(u="next week"),
            "until past": dict(u="2026-12-19"),
            "until more than 7 days ahead": dict(u="2026-12-28"),
            "empty reason": dict(r=""),
            "another condition than the fixture": dict(b="'webkit'"),
            "a computed condition": dict(b="process.platform === 'linux'"),
            "another variable": dict(b="engine"),
            "an INV-tagged file": dict(head="// [INV-33] [CAP-X] a flow\n"),
            "an invariant named anywhere in the file": dict(head="// keeps INV-16 in view\n"),
        }
        for name, kw in bad.items():
            with self.subTest(name):
                self.assertTrue(self.linux(**kw), name)
                (self.root / "frontend/e2e/gallery/x.spec.ts").unlink()

    def test_the_linux_webkit_helper_is_never_aliased_or_called_otherwise(self) -> None:
        for name, text in {
            "aliased": "import { fixmeOnLinuxWebkit } from '../fixme'\nconst later = fixmeOnLinuxWebkit\n",
            "computed meta": "test('t', async ({ browserName }) => {\n  fixmeOnLinuxWebkit(META, browserName)\n})\n",
            "raw conditional on linux": "test('t', async ({ browserName }) => {\n"
                                        "  test.fixme(process.platform === 'linux', 'BL-1075')\n})\n",
        }.items():
            with self.subTest(name):
                self.assertTrue(self.ts(text, rel="frontend/e2e/gallery/y.spec.ts"), name)
                (self.root / "frontend/e2e/gallery/y.spec.ts").unlink()

    def test_a_file_with_a_linux_webkit_fixme_enforces_nothing(self) -> None:
        self.assertTrue(ci._has_fixme("frontend/e2e/x.spec.ts", "fixmeOnLinuxWebkit({ id: 'L4-01' }, browserName)\n"))

    def test_e2e_specs_are_scanned_at_any_depth(self) -> None:
        self.assertTrue(self.ts("test.fixme('title', async () => {})\n", rel="frontend/e2e/a/b/flow.spec.ts"))

    def test_the_helper_modules_alone_may_call_the_runner_markers(self) -> None:
        helper = "export function fixme(meta: Meta, title: string, body: Body): void {\n  test.fixme(title, body)\n}\n"
        self.put("frontend/e2e/fixme.ts", helper)
        self.put("frontend/tests/fixme.ts", helper.replace("test.fixme", "it.fails"))
        self.assertEqual(self.errors(), [])
        self.put("frontend/e2e/other.ts", helper)
        self.assertTrue(self.errors())
        (self.root / "frontend/e2e/other.ts").unlink()
        self.put("frontend/e2e/integrity/fixme.ts", helper)  # only the two named helpers, not any file of that name
        self.assertTrue(self.errors())

    def test_a_multiline_call_as_prettier_writes_it_passes(self) -> None:
        text = ("fixme(\n  { id: 'L4-01', due: 'L-A', reason: 'capability not built' },\n"
                "  'a long title that prettier wraps',\n  async () => {},\n)\n")
        self.assertEqual(self.ts(text), [])

    def test_an_exit_run_fails_on_a_fixme_due_by_it(self) -> None:
        self.put("backend/tests/integrity/test_x.py", PY_OK)
        self.assertEqual(self.errors(exit_ms="S"), [])
        self.assertEqual(self.errors(exit_ms="L-B"), [])  # S0275: another lane's exit
        self.assertTrue(any("exit of L-A" in e for e in self.errors(exit_ms="L-A")))
        self.assertTrue(any("exit of v0.4" in e for e in self.errors(exit_ms="v0.4")))

    def test_files_outside_the_test_trees_are_not_scanned(self) -> None:
        self.put("docs/notes.py", "import pytest\nfm = pytest.mark.fixme\n")
        self.assertEqual(self.errors(), [])

    def test_main_reports_a_bad_fixme(self) -> None:
        import os
        from unittest import mock
        invs = "### INV-01: One\n- **Rule:** r\n- **Why:** w\n- **Enforced by:** planned.\n- **Status:** review-only\n"
        self.put("design/INVARIANTS.md", invs)
        self.put("design/backlog.md", FIXME_BACKLOG)
        self.put("backend/tests/test_x.py", PY_OK)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FT_MILESTONE_EXIT", None)
            self.assertEqual(ci.main(self.root), 0)
            self.put("backend/tests/test_x.py", PY_OK.replace("L4-01", "L1-06"))
            self.assertEqual(ci.main(self.root), 1)

    def test_the_real_tree_passes_and_has_the_p1_markers(self) -> None:
        root = Path(__file__).resolve().parents[2]
        backlog = (root / "design/backlog.md").read_text(encoding="utf-8")
        self.assertEqual(ci.check_fixme(root, backlog, None), [])
        ids = {m["id"] for m in ci.fixme_markers(root)[0]}
        p1 = {"I4", "I5", "I6", "L1-04", "L4-01", "L4-02", "L4-03", "L4-06", "L3-01", "L3-11", "L3-14", "L10-02",
              "L10.M-1", "L10.M-2", "L10-06", "L11.M-2", "L6-12", "I7", "I8", "L9-01", "L9.M-1", "L9.M-3", "L8-01",
              "L8-02", "L8.M-1"}
        self.assertEqual(p1, set(ci.P1_FINDINGS))
        p1 |= {f"BL-00{n}" for n in range(64, 71)}  # the integrity flows A1, A2, A4 (two parts), A7, A10, A13
        closed = {r["ID"] for r in ci.table_rows(backlog) if r.get("Status") == "done"}
        files = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True).stdout.decode()
        closing = p1_closing(root, backlog, [f for f in files.split("\0") if f])
        self.assertEqual(sorted(p1 - ids - closed - closing), [])


ENFORCED = """
### INV-01: First
- **Rule:** r
- **Why:** w
- **Enforced by:** `{path}`
- **Status:** enforced
"""


class EnforcementFilesDoNotSwitchTestsOff(unittest.TestCase):
    """S0031 (the M0 gate red team M2): an enforced invariant does not count a test file that skips its tests."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.put(".githooks/pre-push", "python3 scripts/run_meta_tests.py\n.venv/bin/pytest\nnode_modules/.bin/vitest run\n")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def put(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def errors(self, rel: str, body: str) -> list[str]:
        self.put(rel, body)
        try:
            return ci.check(ENFORCED.format(path=rel), self.root, None, None)
        finally:
            (self.root / rel).unlink()

    def test_python_skip_forms_are_refused(self) -> None:
        at = "\n" + "@"
        head = "# INV-01\nimport unittest, pytest, sys\n"
        refused = [
            "pytestmark = pytest.mark.skip(reason='slow')\n",
            "pytestmark = [pytest.mark.skipif(True, reason='x')]\n",
            at + "pytest.mark.xfail(strict=True)\ndef test_x():\n    pass\n",
            "def test_x():\n    pytest.importorskip('x')\n",
            "def test_x():\n    pytest.skip('later')\n",
            "def test_x():\n    pytest.xfail('later')\n",
            at + "unittest.skip('flaky')\nclass T(unittest.TestCase):\n    pass\n",
            at + "unittest.skipIf(True, 'x')\nclass T(unittest.TestCase):\n    pass\n",
            at + "unittest.skipUnless(False, 'x')\nclass T(unittest.TestCase):\n    pass\n",
            at + "unittest.expectedFailure\ndef test_x():\n    pass\n",
            "from unittest import expectedFailure" + at + "expectedFailure\ndef test_x():\n    pass\n",
            "from unittest import skip as later" + at + "later('x')\ndef test_x():\n    pass\n",
            "from pytest import importorskip as need\n",
            "class T(unittest.TestCase):\n    def test_x(self):\n        self.skipTest('x')\n",
            "def test_x():\n    raise unittest.SkipTest('x')\n",
            "from unittest import SkipTest\ndef test_x():\n    raise SkipTest\n",
            "def load_tests(loader, tests, pattern):\n    return loader.suiteClass()\n",
            "load_tests = lambda *a: None\n",
            # the macOS exception is exact: any other condition, function or shape is refused
            at + "unittest.skipIf(sys.platform == 'darwin', 'x')\ndef test_x():\n    pass\n",
            at + "unittest.skipUnless(sys.platform == 'linux', 'x')\ndef test_x():\n    pass\n",
            at + "unittest.skipUnless(sys.platform != 'darwin', 'x')\ndef test_x():\n    pass\n",
            at + "unittest.skipUnless(sys.platform == 'darwin' or True, 'x')\ndef test_x():\n    pass\n",
            at + "unittest.skipUnless(sys.platform == 'darwin', 'x', extra=1)\ndef test_x():\n    pass\n",
            at + "pytest.mark.skipif(sys.platform == 'darwin', reason='x')\ndef test_x():\n    pass\n",
            "import sys as s" + at + "unittest.skipUnless(s.platform == 'darwin', 'x')\ndef test_x():\n    pass\n",
            # S0031 verifier F1: what pytest and unittest read to skip, without a skip name
            at + "pytest.mark.parametrize('x', [])\ndef test_x(x):\n    pass\n",
            at + "pytest.mark.parametrize('x', ())\ndef test_x(x):\n    pass\n",
            at + "pytest.mark.parametrize(argnames='x', argvalues=[])\ndef test_x(x):\n    pass\n",
            "CASES = []" + at + "pytest.mark.parametrize('x', CASES)\ndef test_x(x):\n    pass\n",
            "from pytest import mark" + at + "mark.parametrize('x', [])\ndef test_x(x):\n    pass\n",
            "class T(unittest.TestCase):\n    __unittest_skip__ = True\n",
            "class T(unittest.TestCase):\n    __unittest_skip__ = True\n    __unittest_skip_why__ = 'x'\n",
            "def test_x():\n    pass\ntest_x.__unittest_expecting_failure__ = True\n",
            "def test_x():\n    pass\ntest_x.__test__ = False\n",
            "class TestX:\n    __test__ = False\n",
            "__test__ = False\n",
        ]
        for body in refused:
            with self.subTest(body=body):
                found = self.errors("scripts/tests/test_one.py", head + body)
                self.assertTrue(any("switches a test off" in e for e in found), found)
        self.assertTrue(self.errors("scripts/tests/test_one.py", head + "def test_x(:\n"))  # unparsable fails closed

    def test_the_macos_exception_and_plain_tests_pass(self) -> None:
        at = "\n" + "@"
        head = "# INV-01\nimport unittest, sys\n"
        ok = [head + "def test_x():\n    assert 'skip' != 'xfail'  # words in strings are not markers\n",
              head + at + "unittest.skipUnless(sys.platform == \"darwin\", \"macOS firmlink spelling\")\n"
              "def test_x():\n    pass\n"]
        for body in ok:
            with self.subTest(body=body):
                self.assertEqual(self.errors("scripts/tests/test_one.py", body), [])

    def test_a_non_test_enforcement_source_may_use_the_names(self) -> None:  # S0031 verifier F8
        self.put(".githooks/pre-commit", "python3 scripts/check_x.py\n")
        self.assertEqual(self.errors("scripts/check_x.py", "# INV-01\nskip = None\n__test__ = 1\n"), [])
        self.put(".githooks/pre-commit", "python3 scripts/check_x.py frontend/eslint.boundaries.js\n")
        self.assertEqual(self.errors("frontend/eslint.boundaries.js", "// INV-01\nconst a = { only: 1 }.only\n"), [])

    def test_a_non_empty_literal_parametrize_passes(self) -> None:
        body = "# INV-01\nimport pytest\n" + "@" + "pytest.mark.parametrize('x', [1, 2])\ndef test_x(x):\n    pass\n"
        self.assertEqual(self.errors("scripts/tests/test_one.py", body), [])

    def test_a_named_parametrize_counts_where_the_package_fails_an_empty_set_at_collection(self) -> None:
        """S0156 round 1 (V1-2): under `engine/tests/` and `backend/tests/`, a package whose pytest configuration fails
        an empty parameter set at collection needs no literal list; anywhere else, or without that setting, or with
        another pytest configuration file pytest would read first, the literal rule stays (must not pass)."""
        at = "@"
        body = "# INV-01\nimport pytest\nCASES = list(range(3))\n" + at + "pytest.mark.parametrize('x', CASES)\n"
        body += "def test_x(x):\n    pass\n"
        fails = '[tool.pytest.ini_options]\nempty_parameter_set_mark = "fail_at_collect"\n'
        self.put(".githooks/pre-push", ".venv/bin/pytest\ncd engine && .venv/bin/python -m pytest\n")
        for pkg in ("engine", "backend"):
            with self.subTest(pkg=pkg):
                rel = f"{pkg}/tests/test_one.py"
                self.assertTrue(any("parametrize" in e for e in self.errors(rel, body)), "no config: the rule stays")
                self.put(f"{pkg}/pyproject.toml", fails.replace("fail_at_collect", "skip"))
                self.assertTrue(any("parametrize" in e for e in self.errors(rel, body)), "another mark: it stays")
                self.put(f"{pkg}/pyproject.toml", "[tool.other]\n" + fails.split("\n", 1)[1])
                self.assertTrue(any("parametrize" in e for e in self.errors(rel, body)), "not pytest's table")
                self.put(f"{pkg}/pyproject.toml", fails)
                self.assertEqual(self.errors(rel, body), [])
                self.put(f"{pkg}/pytest.ini", "[pytest]\n")
                self.assertTrue(any("parametrize" in e for e in self.errors(rel, body)), "pytest.ini read first")
                (self.root / f"{pkg}/pytest.ini").unlink()
                self.put(f"{pkg}/pyproject.toml", "not toml [\n")
                self.assertTrue(any("parametrize" in e for e in self.errors(rel, body)), "unreadable: fails closed")
                self.put(f"{pkg}/pyproject.toml", fails)
                skipped = body + "pytestmark = pytest.mark.skip(reason='x')\n"
                self.assertTrue(any("switches a test off" in e for e in self.errors(rel, skipped)), "skips still")
        self.put("frontend/pyproject.toml", fails)
        self.put("scripts/pyproject.toml", fails)
        self.assertTrue(any("parametrize" in e for e in self.errors("scripts/tests/test_one.py", body)), "elsewhere")

    def test_a_conftest_above_an_enforcement_test_cannot_drop_it(self) -> None:
        test = "backend/tests/architecture/test_globals.py"
        body = "# INV-01\ndef test_x():\n    pass\n"
        for conf in ("backend/tests/conftest.py", "backend/tests/architecture/conftest.py", "backend/conftest.py"):
            for text in ("collect_ignore = ['architecture/test_globals.py']\n", "collect_ignore_glob = ['*']\n",
                         "def pytest_ignore_collect(collection_path, config):\n    return True\n",
                         "import pytest\ndef pytest_runtest_setup(item):\n    pytest.skip('x')\n",
                         "def pytest_collection_modifyitems(items):\n    for i in items:\n        i.obj.__test__ = False\n"):
                with self.subTest(conf=conf, text=text):
                    self.put(conf, text)
                    self.assertTrue(any("switches a test off" in e for e in self.errors(test, body)))
                    (self.root / conf).unlink()
        # the fixme hook's strict xfail in backend/tests/conftest.py stays allowed (a strict xfail fails a passing test)
        self.put("backend/tests/conftest.py", (Path(__file__).resolve().parents[2] / "backend/tests/conftest.py").read_text())
        self.assertEqual(self.errors(test, body), [])

    def test_typescript_skip_forms_are_refused(self) -> None:
        for body in ("it.skip('x', () => {})\n", "describe.skip('x', () => {})\n", "it.todo('x')\n",
                     "it.skipIf(true)('x', () => {})\n", "it.runIf(false)('x', () => {})\n", "it['skip']('x', () => {})\n",
                     "test.skip('x', async () => {})\n", "const { skip: later } = it\n"):
            with self.subTest(body=body):
                found = self.errors("frontend/tests/unit/boundaries.test.ts", "// INV-01\nimport { it } from 'vitest'\n" + body)
                self.assertTrue(any("switches a test off" in e for e in found), found)
        self.assertEqual(self.errors("frontend/tests/unit/boundaries.test.ts",
                                     "// INV-01\nimport { it } from 'vitest'\nit('x', () => {})\n"), [])
        self.assertEqual(self.errors("frontend/tests/unit/boundaries.test.ts",  # the word in prose is not the marker
                                     "// INV-01\nimport { it } from 'vitest'\nit('open slots only, then more', () => {})\n"), [])

    def test_the_red_team_probe_c_is_refused_on_the_real_tree(self) -> None:
        real = Path(__file__).resolve().parents[2]
        invariants = (real / "design/INVARIANTS.md").read_text(encoding="utf-8")
        for rel, extra in (("backend/tests/architecture/test_globals.py", "\n\npytestmark = pytest.mark.skip(reason='slow')\n"),
                           ("scripts/tests/test_guards.py", "\n\n" + "@" + "unittest.skip('flaky')\nclass Later(unittest.TestCase):\n    pass\n")):
            with self.subTest(rel=rel):
                found = [e for e in ci.check(invariants, real, None, None) if rel in e]
                self.assertEqual(found, [])
                text = (real / rel).read_text(encoding="utf-8") + extra
                self.assertTrue(any("switches a test off" in e for e in ci.switched_off(rel, text, real)))


class ArchitectureTestsAreNeverSwitchedOff(unittest.TestCase):
    """S0033 (seeded-defect run 1 E06): every test file under backend/tests/architecture is held to the skip ban."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def put(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def test_a_skip_in_any_architecture_test_is_refused(self) -> None:
        at = "\n" + "@"
        for rel in ("backend/tests/architecture/test_gates.py", "backend/tests/architecture/deeper/test_more.py"):
            for body in ("import pytest" + at + "pytest.mark.skip(reason='flaky on CI')\ndef test_x():\n    pass\n",
                         "import pytest\npytestmark = pytest.mark.skipif(True, reason='x')\n",
                         "import pytest" + at + "pytest.mark.xfail(strict=True)\ndef test_x():\n    pass\n",
                         "def test_x():\n    pass\ntest_x.__test__ = False\n"):
                with self.subTest(rel=rel, body=body):
                    self.put(rel, body)
                    self.assertTrue(ci.architecture_switched_off(self.root))
                    (self.root / rel).unlink()

    def test_a_conftest_above_an_architecture_test_is_scanned(self) -> None:
        self.put("backend/tests/architecture/test_gates.py", "def test_x():\n    pass\n")
        self.put("backend/tests/conftest.py", "collect_ignore = ['architecture']\n")
        self.assertTrue(ci.architecture_switched_off(self.root))

    def test_clean_tests_and_non_test_helpers_pass(self) -> None:
        self.put("backend/tests/architecture/test_gates.py", "def test_x():\n    pass\n")
        self.put("backend/tests/architecture/helpers.py", "skip = None\n")
        self.put("backend/tests/other/test_y.py", "import pytest" + "\n" + "@" + "pytest.mark.skip(reason='x')\ndef test_y():\n    pass\n")
        self.assertEqual(ci.architecture_switched_off(self.root), [])

    def test_main_reports_it(self) -> None:
        import os
        from unittest import mock
        invs = "### INV-01: One\n- **Rule:** r\n- **Why:** w\n- **Enforced by:** planned.\n- **Status:** review-only\n"
        self.put("design/INVARIANTS.md", invs)
        self.put("backend/tests/architecture/test_gates.py", "def test_x():\n    pass\n")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FT_MILESTONE_EXIT", None)
            self.assertEqual(ci.main(self.root), 0)
            self.put("backend/tests/architecture/test_gates.py", "import pytest" + "\n" + "@" + "pytest.mark.skip(reason='x')\ndef test_x():\n    pass\n")
            self.assertEqual(ci.main(self.root), 1)

    def test_the_seeded_plant_e06_and_the_real_tree(self) -> None:
        real = Path(__file__).resolve().parents[2]
        self.assertEqual(ci.architecture_switched_off(real), [])
        rel = "backend/tests/architecture/test_contracts.py"
        text = (real / rel).read_text(encoding="utf-8").replace(
            "def test_contracts_hold_on_the_tree() -> None:",
            "@" + 'pytest.mark.skip(reason="flaky on CI")\ndef test_contracts_hold_on_the_tree() -> None:')
        self.assertIn("flaky on CI", text)
        self.assertTrue(any("switches a test off" in e for e in ci.switched_off(rel, text, real)))


class FixmeScanCoversTheScriptTests(unittest.TestCase):
    """S0031 (M2): the S0029 fixme and skip scan covers scripts/tests and scripts/oracle/tests, with its rules."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def errors(self, rel: str, text: str) -> list[str]:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        try:
            return ci.check_fixme(self.root, FIXME_BACKLOG, None)
        finally:
            path.unlink()

    def test_scripts_trees_are_scanned(self) -> None:
        at = "\n" + "@"
        for folder in ("scripts/tests", "scripts/oracle/tests"):
            for body in ("import pytest" + at + "pytest.mark.xfail(strict=False)\ndef test_x():\n    pass\n",
                         "import pytest" + at + "pytest.mark.fixme\ndef test_x():\n    pass\n",
                         "import unittest\n# L4-01\n" + "@" + "unittest.skip('x')\nclass T(unittest.TestCase):\n    pass\n",
                         "import unittest\n# L4-01\n" + "@" + "unittest.expectedFailure\ndef test_x():\n    pass\n",
                         "import unittest\n# L4-01\ndef test_x():\n    raise unittest.SkipTest('x')\n",
                         "from unittest import expectedFailure\n# L4-01\n" + "@" + "expectedFailure\ndef test_x():\n    pass\n",
                         "from unittest import SkipTest\n# L4-01\ndef test_x():\n    raise SkipTest\n"):
                with self.subTest(folder=folder, body=body):
                    self.assertTrue(self.errors(f"{folder}/test_a.py", body))

    def test_only_is_left_to_the_runners(self) -> None:  # S0031 verifier R2-2, R2-7: --allowOnly=false, forbidOnly
        self.assertEqual(self.errors("frontend/tests/unit/any.test.ts",
                                     "import { it } from 'vitest'\n// Run it once. only then compare.\nit('x', () => {})\n"), [])

    def test_outside_the_protected_places_a_platform_skip_stays(self) -> None:
        body = "import unittest\n" + "@" + "unittest.skipUnless(False, 'legacy tags not in this clone')\nclass T(unittest.TestCase):\n    pass\n"
        self.assertEqual(self.errors("scripts/tests/test_a.py", body), [])


RAN_FILES = {
    "backend/tests/platform/test_b.py": ("backend.xml", "tests.platform.test_b"),
    "engine/tests/ledger/test_e.py": ("engine.xml", "tests.ledger.test_e.TestE"),
    "frontend/tests/unit/f.test.ts": ("frontend.xml", "tests/unit/f.test.ts"),
    "scripts/tests/test_s.py": ("scripts.xml", "scripts/tests/test_s.py"),
    "scripts/oracle/tests/test_o.py": ("oracle.xml", "scripts/oracle/tests/test_o.py"),
}
RAN_INVARIANTS = """
### INV-01: Ran
- **Rule:** r
- **Why:** w
- **Enforced by:** {paths}, `scripts/check_x.py`
- **Status:** enforced
""".format(paths=", ".join(f"`{p}`" for p in RAN_FILES))
REPO_ROOT = Path(__file__).resolve().parents[2]


class EnforcementTestsRan(unittest.TestCase):
    """S0105 (BL-0078; S0031 verifier F1 and round 2): at push, every test file an enforced invariant names ran at
    least one test and skipped none, read from the runners' JUnit reports; what the static scan cannot see (a
    conftest hook that deselects, the pytest configuration, string indirection) fails here."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "repo"
        self.reports = Path(self.tmp.name) / "reports"
        self.reports.mkdir()
        for rel in RAN_FILES:
            self.put(rel, "# INV-01\n")
        self.put("backend/tests/platform/test_b.py", "# INV-01\ndef test_a():\n    pass\n")
        self.put("engine/tests/ledger/test_e.py", "# INV-01\nclass TestE:\n    def test_a(self):\n        pass\n")
        self.put("scripts/check_x.py", "# INV-01\n")
        self.cases: dict[str, list[tuple[str, str, bool]]] = {}
        for rel, (report, classname) in RAN_FILES.items():
            self.cases.setdefault(report, []).append((classname, "test_a", False))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def put(self, rel: str, text: str) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text)

    def write(self) -> None:
        for report, cases in self.cases.items():
            suite = ET.Element("testsuite")
            for classname, name, skipped in cases:
                case = ET.SubElement(suite, "testcase", classname=classname, name=name)
                if skipped:
                    ET.SubElement(case, "skipped", message="later")
            ET.ElementTree(suite).write(self.reports / report)

    def problems(self, text: str = RAN_INVARIANTS) -> list[str]:
        self.write()
        return ci.ran_problems(text, self.reports, self.root)

    def test_every_file_ran_passes(self) -> None:
        self.assertEqual(self.problems(), [])
        self.cases["backend.xml"].append(("tests.platform.test_b", "test_b2[1]", False))  # parametrized
        self.cases["scripts.xml"].append(("scripts/tests/test_other.py", "test_skipped", True))  # not named
        self.assertEqual(self.problems(), [])

    def test_reports_that_must_not_pass(self) -> None:
        cases = {
            "a backend file that ran nothing": ("backend.xml", [("tests.platform.test_other", "test_a", False)]),
            "a module name that only starts with the file's": ("backend.xml", [("tests.platform.test_bx", "test_a", False)]),
            "a file of the same name in another folder": ("backend.xml", [("tests.test_b", "test_a", False)]),
            "an engine test skipped": ("engine.xml", [("tests.ledger.test_e.TestE", "test_a", True)]),
            "one of two skipped": ("engine.xml", [("tests.ledger.test_e", "test_a", False),
                                                  ("tests.ledger.test_e", "test_b", True)]),
            "a frontend test skipped": ("frontend.xml", [("tests/unit/f.test.ts", "a > b", True)]),
            "a frontend path given as a module": ("frontend.xml", [("tests.unit.f", "a", False)]),
            "a meta-test path from another root": ("scripts.xml", [("tests/test_s.py", "test_a", False)]),
            "an oracle test reported under the meta-tests' name": ("oracle.xml", [("scripts/tests/test_o.py", "t", False)]),
            "an empty report": ("scripts.xml", []),
        }
        for name, (report, entries) in cases.items():
            with self.subTest(case=name):
                saved = self.cases[report]
                self.cases[report] = entries
                self.assertNotEqual(self.problems(), [], name)
                self.cases[report] = saved

    def test_a_listed_test_may_be_skipped_only_on_another_system(self) -> None:  # S2511, IMP-0149
        meta, name = "scripts/tests/test_s.py", "test_s.T.test_mac"
        listed = {(meta, name): "darwin"}

        def problems(cases: list[tuple[str, str, bool]], system: str) -> list[str]:
            saved = self.cases["scripts.xml"]
            self.cases["scripts.xml"] = [*saved, *cases]
            self.write()
            self.cases["scripts.xml"] = saved
            with unittest.mock.patch.object(ci, "ONE_SYSTEM_TESTS", listed):
                return ci.ran_problems(RAN_INVARIANTS, self.reports, self.root, system)

        for system in ("linux", "win32"):
            self.assertEqual(problems([(meta, name, True)], system), [], system)
        must_not_pass = {
            "on its own system": ([(meta, name, True)], "darwin"),
            "another test of the file": ([(meta, "test_s.T.test_other", True)], "linux"),
            "beside a listed one": ([(meta, name, True), (meta, "test_s.T.test_other", True)], "linux"),
            "a name that only starts with the listed one": ([(meta, name + "_too", True)], "linux"),
            "the same name in another file": ([("scripts/tests/test_s2.py", name, True)], "linux"),
        }
        self.put("scripts/tests/test_s2.py", "# INV-01\n")
        text = RAN_INVARIANTS.replace(f"`{meta}`", f"`{meta}`, `scripts/tests/test_s2.py`")
        self.assertNotEqual(text, RAN_INVARIANTS)
        for case, (cases, system) in must_not_pass.items():
            with self.subTest(case=case), unittest.mock.patch(f"{__name__}.RAN_INVARIANTS", text):
                extra = [] if "another file" in case else [("scripts/tests/test_s2.py", "test_a", False)]
                found = problems([*cases, *extra], system)
                self.assertTrue(any("may not be skipped" in p for p in found), found)

    def test_the_real_list_is_the_three_the_owner_approved(self) -> None:  # S2511: only the owner adds a line
        self.assertEqual(set(ci.ONE_SYSTEM_TESTS.values()), {"darwin"})
        self.assertEqual(len(ci.ONE_SYSTEM_TESTS), 3)
        for (path, name), _ in ci.ONE_SYSTEM_TESTS.items():
            module, cls, test = name.split(".")
            source = (REPO_ROOT / path).read_text(encoding="utf-8")
            self.assertEqual(Path(path).stem, module)
            self.assertRegex(source, rf'(?s)class {cls}\(.*@unittest\.skipUnless\(sys\.platform == "darwin", '
                                     rf'"macOS firmlink spelling"\)\n    def {test}\(')

    def test_every_test_the_file_defines_must_run(self) -> None:  # S0105 round 1, F1
        self.put("backend/tests/platform/test_b.py", "# INV-01\nimport pytest\n\n\ndef test_inv():\n    pass\n\n\n"
                 "@pytest.mark.parametrize('n', [1, 2])\ndef test_p(n):\n    pass\n\n\nclass TestC:\n"
                 "    def test_m(self):\n        pass\n\n    def helper(self):\n        pass\n\n\n"
                 "def test_shadowed():\n    pass\n\n\ndef test_shadowed():\n    pass\n")
        mod = "tests.platform.test_b"
        full = [(mod, "test_inv", False), (mod, "test_p[1]", False), (mod, "test_p[2]", False),
                (f"{mod}.TestC", "test_m", False), (mod, "test_shadowed", False)]
        self.cases["backend.xml"] = full
        self.assertEqual(self.problems(), [])
        for gone in ("test_inv", "test_m", "test_shadowed"):
            with self.subTest(deselected=gone):
                self.cases["backend.xml"] = [c for c in full if c[1] != gone]
                self.assertTrue(any("did not run" in p and gone in p for p in self.problems()), gone)
        self.cases["backend.xml"] = [c for c in full if not c[1].startswith("test_p")]
        self.assertTrue(any("test_p" in p for p in self.problems()))
        self.cases["backend.xml"] = [c for c in full if not c[1].startswith("test_p")] + [(mod, "test_px", False)]
        self.assertTrue(any("test_p" in p for p in self.problems()), "a longer name is not a case of test_p")
        # a package named like the module is not the module (round 1: a prefix match credited it)
        self.cases["backend.xml"] = [(f"{mod}.test_more", "test_inv", False)]
        self.assertTrue(any("ran no test" in p for p in self.problems()))
        # a class of another module whose name starts with this one's is not this module's
        self.cases["backend.xml"] = [c for c in full if c[0] != f"{mod}.TestC"] + [(f"{mod}x.TestC", "test_m", False)]
        self.assertTrue(any("TestC.test_m" in p for p in self.problems()))
        # a shadowed class: only the last definition's tests run, and only they are required
        self.put("backend/tests/platform/test_b.py", "class TestC:\n    def test_gone(self):\n        pass\n\n\n"
                 "class TestC:\n    def test_m(self):\n        pass\n")
        self.cases["backend.xml"] = [(f"{mod}.TestC", "test_m", False)]
        self.assertEqual(self.problems(), [])
        self.put("backend/tests/platform/test_b.py", "def test_x(:\n")
        self.cases["backend.xml"] = full
        self.assertTrue(any("does not parse" in p for p in self.problems()))

    def test_every_unittest_test_the_file_defines_must_run(self) -> None:  # S0105 round 1, F1
        self.put("scripts/tests/test_s.py", "# INV-01\nimport unittest\n\n\nclass Base(unittest.TestCase):\n"
                 "    def test_a(self):\n        pass\n\n\nclass More(Base):\n    def test_b(self):\n        pass\n\n\n"
                 "def test_module_function_unittest_never_runs():\n    pass\n")
        path = "scripts/tests/test_s.py"
        full = [(path, "test_s.Base.test_a", False), (path, "test_s.More.test_a", False), (path, "test_s.More.test_b", False)]
        self.cases["scripts.xml"] = full
        self.assertEqual(self.problems(), [])
        self.cases["scripts.xml"] = full[:2]
        self.assertTrue(any("More.test_b" in p for p in self.problems()))

    def test_a_missing_or_unreadable_report_fails(self) -> None:
        for report in ("backend.xml", "engine.xml", "frontend.xml", "scripts.xml", "oracle.xml"):
            with self.subTest(report=report):
                self.write()
                (self.reports / report).unlink()
                self.assertTrue(any(report in p for p in ci.ran_problems(RAN_INVARIANTS, self.reports, self.root)))
                (self.reports / report).write_text("<testsuite><testcase")
                self.assertTrue(any(report in p for p in ci.ran_problems(RAN_INVARIANTS, self.reports, self.root)))

    def test_the_parts_a_push_did_not_run_are_excused(self) -> None:  # S1080 (BL-1183, IMP-0152)
        """`--parts`: the pre-push hook's part selection; the reports of the parts it did not run are not required
        (their enforcement tests passed at the green commit and read nothing that changed); the meta-tests' and the
        oracle's reports always are."""
        self.write()
        for report in ("backend.xml", "engine.xml"):
            (self.reports / report).unlink()
        ran = getattr(ci, "ran_problems")
        self.assertEqual(ran(RAN_INVARIANTS, self.reports, self.root, parts=("frontend",)), [])
        # must-not-pass: a part that ran is still proven, and the always-run reports are always required
        self.assertTrue(any("backend.xml" in p for p in ran(RAN_INVARIANTS, self.reports, self.root,
                                                             parts=("backend", "frontend"))))
        self.assertTrue(any("engine.xml" in p for p in ran(RAN_INVARIANTS, self.reports, self.root)))
        (self.reports / "frontend.xml").unlink()
        self.assertTrue(any("frontend.xml" in p for p in ran(RAN_INVARIANTS, self.reports, self.root,
                                                              parts=("frontend",))))
        self.assertEqual(ran(RAN_INVARIANTS, self.reports, self.root, parts=()), [])
        (self.reports / "scripts.xml").unlink()
        self.assertTrue(any("scripts.xml" in p for p in ran(RAN_INVARIANTS, self.reports, self.root, parts=())))

    def test_the_parts_on_the_command_line(self) -> None:  # S1080
        self.put("design/INVARIANTS.md", RAN_INVARIANTS)
        self.write()
        (self.reports / "backend.xml").unlink()
        self.assertEqual(ci.main(self.root, ["--ran", str(self.reports), "--parts", "engine frontend shell"]), 0)
        self.assertEqual(ci.main(self.root, ["--ran", str(self.reports), "--parts", "engine backend frontend"]), 1)
        for bad in ("", "none backend", "frontend screens", "Backend", " frontend"):  # must-not-pass: fails closed
            with self.subTest(bad=bad):
                self.assertEqual(ci.main(self.root, ["--ran", str(self.reports), "--parts", bad]), 1)
        for report in ("engine.xml", "frontend.xml"):
            (self.reports / report).unlink()
        self.assertEqual(ci.main(self.root, ["--ran", str(self.reports), "--parts", "none"]), 0)

    def test_an_enforcement_test_no_report_covers_fails(self) -> None:
        self.put("scripts/acceptance/tests/test_x.py", "# INV-01\n")
        text = RAN_INVARIANTS.replace("`scripts/check_x.py`", "`scripts/acceptance/tests/test_x.py`")
        self.assertTrue(any("scripts/acceptance/tests/test_x.py" in p for p in self.problems(text)))

    def test_only_enforced_invariants_count(self) -> None:
        text = RAN_INVARIANTS.replace("- **Status:** enforced", "- **Status:** review-only")
        self.cases = {}
        self.assertEqual(self.problems(text), [])

    def test_the_command_line(self) -> None:
        self.put("design/INVARIANTS.md", RAN_INVARIANTS)
        self.write()
        self.assertEqual(ci.main(self.root, ["--ran", str(self.reports)]), 0)
        (self.reports / "engine.xml").unlink()
        self.assertEqual(ci.main(self.root, ["--ran", str(self.reports)]), 1)

    def test_every_enforcement_test_of_the_repository_has_a_report(self) -> None:
        text = (REPO_ROOT / "design/INVARIANTS.md").read_text(encoding="utf-8")
        tests = ci.enforcement_tests(text)
        self.assertGreater(len(tests), 20)
        self.assertEqual([p for p in tests if ci.report_for(p) is None], [])


if __name__ == "__main__":
    unittest.main()
