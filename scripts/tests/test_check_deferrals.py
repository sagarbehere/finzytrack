"""Meta-tests for the deferral check (S0033, seeded-defect run 1 E10): an open backlog item pushed to a later
milestone, parked, deferred, removed or deleted must cite a decision in the same push."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import check_deferrals as cd  # noqa: E402
import git_env  # noqa: E402

HEADER = "| ID | Title | Area | Milestone | Status | Ref |\n|---|---|---|---|---|---|\n"


def backlog(*rows: str) -> str:
    return "# Backlog\n\n" + HEADER + "".join(r + "\n" for r in rows)


def row(bid: str, milestone: str, status: str = "open", title: str = "A thing", ref: str = "`review:1`") -> str:
    return f"| {bid} | {title} | WS-QA | {milestone} | {status} | {ref} |"


ADRS = {"ADR-0058"}


def problems(base_rows: list[str], tip_rows: list[str] | None) -> list[str]:
    tip = backlog(*tip_rows) if tip_rows is not None else None
    return cd.problems(backlog(*base_rows), tip, lambda adr: adr in ADRS)


class Refused(unittest.TestCase):
    """@regression-guard: S0033's refusals, carried to S0275's values (the base refuses them too, reading every
    new value as no milestone); the new behaviour is pinned by Allowed and the S0275-marked tests."""

    def test_a_later_milestone_without_a_citation(self) -> None:  # plant E10, in S0275's values
        self.assertTrue(problems([row("L4-03", "S")], [row("L4-03", "L-A")]))
        self.assertTrue(problems([row("L4-03", "S")], [row("L4-03", "Platform")]))
        self.assertTrue(problems([row("L4-03", "L-A", "in-progress")], [row("L4-03", "post-v0.4", "in-progress")]))
        self.assertTrue(problems([row("L4-03", "Platform (agent)")], [row("L4-03", "post-v0.4")]))

    def test_an_old_milestone_moved_past_v0_4(self) -> None:  # S0275: the re-tag may not hide a deferral
        self.assertTrue(problems([row("I2", "M6")], [row("I2", "post-v0.4")]))
        self.assertTrue(problems([row("I2", "—")], [row("I2", "post-v0.4 (agent)")]))

    def test_a_move_back_to_an_old_milestone(self) -> None:  # S0275: no longer a milestone, so no exit at all
        for cell in ("M2", "M6", "M1a", "M12"):
            with self.subTest(cell=cell):
                self.assertTrue(problems([row("BL-0001", "L-A")], [row("BL-0001", cell)]))

    def test_parking_deferring_or_removing_without_a_citation(self) -> None:
        for status, cell in (("parked", "—"), ("post-v0.4", "—"), ("removed", "S"), ("parked", "S")):
            with self.subTest(status=status):
                self.assertTrue(problems([row("BL-0001", "S")], [row("BL-0001", cell, status)]))

    def test_an_open_item_losing_its_milestone(self) -> None:
        self.assertTrue(problems([row("BL-0001", "S")], [row("BL-0001", "—")]))
        self.assertTrue(problems([row("BL-0001", "S")], [row("BL-0001", "later")]))
        self.assertTrue(problems([row("BL-0001", "L-A")], [row("BL-0001", "L-Nowhere")]))

    def test_a_deleted_row_even_with_a_citation_elsewhere(self) -> None:
        self.assertTrue(problems([row("BL-0001", "S"), row("BL-0002", "S")],
                                 [row("BL-0002", "S", ref='owner: "drop BL-0001", `ADR-0058`')]))

    def test_a_deleted_backlog_file(self) -> None:
        self.assertTrue(problems([row("BL-0001", "S")], None))

    def test_a_citation_already_on_the_row_is_not_new(self) -> None:
        self.assertTrue(problems([row("BL-0001", "S", ref="`ADR-0058`")], [row("BL-0001", "L-A", ref="`ADR-0058`")]))
        quote = 'owner: "keep it in S"'
        self.assertTrue(problems([row("BL-0001", "S", ref=quote)], [row("BL-0001", "L-A", ref=quote)]))

    def test_an_adr_that_does_not_exist_or_a_quote_that_is_not_one(self) -> None:
        for ref in ("`ADR-0099`", "ADR-58", "owner", 'owner: ""', "owner: later", "(owner, 2026-10-26)", 'Owner says "ok"'):
            with self.subTest(ref=ref):
                self.assertTrue(problems([row("BL-0001", "S")], [row("BL-0001", "L-A", ref=ref)]))

    def test_a_citation_on_another_row_does_not_count(self) -> None:
        self.assertTrue(problems([row("BL-0001", "S"), row("BL-0002", "S")],
                                 [row("BL-0001", "L-A"), row("BL-0002", "S", ref="`ADR-0058`")]))

    def test_an_id_on_two_rows_at_the_tip(self) -> None:  # S0033 verifier F2
        # a done row first and an open duplicate at a later milestone: whichever row a reader keeps, refused
        self.assertTrue(problems([row("L4-03", "L-A")], [row("L4-03", "L-A", "done"), row("L4-03", "post-v0.4")]))
        self.assertTrue(problems([row("L4-03", "L-A")], [row("L4-03", "post-v0.4"), row("L4-03", "L-A", "done")]))
        self.assertTrue(any("more than one row" in p for p in problems(
            [row("L4-03", "L-A")], [row("L4-03", "L-A"), row("L4-03", "L-A")])))
        self.assertTrue(problems([row("L4-03", "L-A")], [row("L4-03", "L-A"), row("BL-0002", "L-A", "done"),
                                                        row("BL-0002", "L-A", "done")]))

    def test_every_deferred_item_is_named(self) -> None:
        found = problems([row("BL-0001", "S"), row("BL-0002", "S")], [row("BL-0001", "L-A"), row("BL-0002", "L-B")])
        self.assertEqual(len(found), 2)
        self.assertIn("BL-0001", found[0])
        self.assertIn("BL-0002", found[1])


class LaneMovesRefused(unittest.TestCase):
    """S0275 verifier V1-2 (owner, 2026-12-09: "Count it as later (Cleanest, Recommended)"): the lanes run side by
    side, but a row moved off its lane leaves that lane's exit run, so the move needs a citation like any deferral."""

    def test_a_move_to_another_lane_or_to_platform_without_a_citation(self) -> None:
        for was, now in (("L-A", "L-B"), ("L-A", "Platform"), ("L-A", "L-Settings"), ("L-Accounts", "L-Workspaces"),
                         ("L-Investments", "L-Settings"), ("L-Assistant", "L-Workspaces (agent)"),
                         ("L-B (agent)", "Platform (agent)"), ("L-Workspaces", "L-A")):
            with self.subTest(was=was, now=now):
                found = problems([row("BL-0473", was)], [row("BL-0473", now)])
                self.assertTrue(found)
                self.assertIn("BL-0473", found[0])

    def test_a_lane_move_behind_a_consumer_on_another_lane(self) -> None:
        self.assertTrue(problems([row("BL-0355", "L-A"), row("I1", "L-Accounts")],
                                 [row("BL-0355", "L-B", ref=moves_with("I1")), row("I1", "L-Accounts")]))
        # a consumer that itself left its lane uncited anchors nothing
        found = problems([row("BL-0355", "L-A"), row("I1", "L-A")],
                         [row("BL-0355", "Platform", ref=moves_with("I1")), row("I1", "Platform")])
        self.assertTrue(any("BL-0355" in p for p in found))
        self.assertTrue(any("I1" in p for p in found))


class Allowed(unittest.TestCase):
    def test_a_later_move_citing_a_new_adr_or_owner_quote(self) -> None:
        self.assertEqual(problems([row("BL-0001", "S")], [row("BL-0001", "L-A", ref="`review:1`, `ADR-0058`")]), [])
        self.assertEqual(problems([row("BL-0001", "L-A")],
                                  [row("BL-0001", "post-v0.4", title='A thing; owner: "after v0.4"')]), [])
        self.assertEqual(problems([row("BL-0001", "S")], [row("BL-0001", "—", "parked", ref="`ADR-0058`")]), [])

    def test_earlier_closed_new_and_untouched_rows(self) -> None:
        self.assertEqual(problems([row("BL-0001", "L-A")], [row("BL-0001", "S")]), [])
        self.assertEqual(problems([row("BL-0001", "post-v0.4")], [row("BL-0001", "Platform")]), [])
        self.assertEqual(problems([row("BL-0001", "S")], [row("BL-0001", "S", "done")]), [])
        self.assertEqual(problems([row("BL-0001", "S")], [row("BL-0001", "S"), row("BL-0002", "post-v0.4")]), [])
        self.assertEqual(problems([row("BL-0001", "—", "parked")], [row("BL-0001", "post-v0.4", "parked")]), [])
        self.assertEqual(problems([row("BL-0001", "S", "done")], [row("BL-0001", "post-v0.4", "done")]), [])
        self.assertEqual(problems([row("BL-0001", "S", "in-progress")], [row("BL-0001", "S", "open")]), [])

    def test_a_move_into_s_or_from_platform_to_a_lane_is_not_later(self) -> None:  # @regression-guard (S0275 V1-2)
        # into Phase S is earlier; Platform work is scheduled when a lane needs it (roadmap §1), so a lane may take it
        for was, now in (("L-A", "S"), ("Platform", "S (agent)"), ("post-v0.4", "S"), ("Platform", "L-Accounts"),
                         ("Platform (agent)", "L-Workspaces"), ("post-v0.4", "L-B"), ("L-A", "L-A (agent)")):
            with self.subTest(was=was, now=now):
                self.assertEqual(problems([row("BL-0001", was)], [row("BL-0001", now)]), [])

    def test_a_move_to_another_lane_with_its_consumer_or_a_decision(self) -> None:  # @regression-guard (S0275 V1-2)
        consumer = row("I1", "L-Accounts")
        self.assertEqual(problems([row("BL-0355", "L-A"), consumer],
                                  [row("BL-0355", "L-Accounts", ref=moves_with("I1")), consumer]), [])
        self.assertEqual(problems([row("BL-0001", "L-A")], [row("BL-0001", "Platform", ref='owner: "not lane work"')]),
                         [])
        self.assertEqual(problems([row("BL-0001", "L-B")], [row("BL-0001", "L-Settings", ref="`ADR-0058`")]), [])

    def test_the_one_time_re_tag_from_an_old_milestone(self) -> None:  # S0275: M-values become phases and lanes
        for was, now in (("M2", "S"), ("M2 (lane shared-fe)", "S"), ("M6", "L-A"), ("M3 (agent)", "L-Workspaces (agent)"),
                         ("M11", "Platform"), ("M12", "Platform"), ("M1", "L-A")):
            with self.subTest(was=was, now=now):
                self.assertEqual(problems([row("BL-0001", was)], [row("BL-0001", now)]), [])

    def test_no_backlog_at_the_base(self) -> None:
        self.assertEqual(cd.problems(None, backlog(row("BL-0001", "S")), lambda adr: False), [])


RULE = "IMP-0070"  # PROCESS.md §5: a row moves with its first consumer by rule (P6, owner 2026-11-12)


def moves_with(consumer: str, imp: str = RULE) -> str:
    return f"`review:1`; moves with {consumer} ({imp})"


class MovesWithItsConsumer(unittest.TestCase):
    """P6 (IMP-0070): a row may move to the milestone of its first consumer, a named open backlog row."""

    def test_a_row_follows_its_consumer_to_the_consumers_milestone(self) -> None:
        consumer = row("BL-0126", "L-A")
        self.assertEqual(problems([row("BL-0114", "S"), consumer],
                                  [row("BL-0114", "L-A", ref=moves_with("BL-0126")), consumer]), [])
        self.assertEqual(problems([row("BL-0114", "S", "in-progress"), consumer],
                                  [row("BL-0114", "L-A", "in-progress", ref=moves_with("BL-0126")), consumer]), [])

    def test_a_review_id_consumer_and_an_old_milestone(self) -> None:
        consumer = row("L4-03", "post-v0.4")
        self.assertEqual(problems([row("BL-0082", "M1"), consumer],
                                  [row("BL-0082", "post-v0.4", ref=moves_with("L4-03")), consumer]), [])

    def test_a_consumer_that_moved_later_on_a_decision_of_its_own(self) -> None:
        self.assertEqual(problems([row("BL-0114", "S"), row("BL-0126", "L-A")],
                                  [row("BL-0114", "post-v0.4", ref=moves_with("BL-0126")),
                                   row("BL-0126", "post-v0.4", ref='owner: "after v0.4"')]), [])

    def test_the_citation_already_on_the_row_still_follows_the_consumer(self) -> None:
        # it can only ever follow its consumer, whose own move is checked
        self.assertEqual(problems([row("BL-0114", "L-A", ref=moves_with("BL-0126")), row("BL-0126", "L-A")],
                                  [row("BL-0114", "post-v0.4", ref=moves_with("BL-0126")),
                                   row("BL-0126", "post-v0.4", ref="`ADR-0058`")]), [])


class MovesWithRefused(unittest.TestCase):
    """Must not pass: every shape of the rule's citation that does not tie the row to an anchored consumer.
    @regression-guard since S0275 moved the fixtures to the new values (the base refuses those values outright)."""

    def refused(self, base_rows: list[str], tip_rows: list[str]) -> None:
        self.assertTrue(problems(base_rows, tip_rows), (base_rows, tip_rows))

    def test_a_consumer_on_another_milestone(self) -> None:
        self.refused([row("BL-0114", "S"), row("BL-0126", "L-A")],
                     [row("BL-0114", "post-v0.4", ref=moves_with("BL-0126")), row("BL-0126", "L-A")])
        self.refused([row("BL-0114", "S"), row("BL-0126", "L-A")],
                     [row("BL-0114", "L-B", ref=moves_with("BL-0126")), row("BL-0126", "L-A")])

    def test_a_consumer_that_is_missing(self) -> None:
        self.refused([row("BL-0114", "S")], [row("BL-0114", "L-A", ref=moves_with("BL-0126"))])

    def test_a_consumer_that_is_new_in_the_range(self) -> None:
        self.refused([row("BL-0114", "S")],
                     [row("BL-0114", "post-v0.4", ref=moves_with("BL-0999")), row("BL-0999", "post-v0.4")])

    def test_a_consumer_that_is_not_open(self) -> None:
        for base_status, tip_status, cell in (("open", "done", "L-A"), ("open", "parked", "L-A"),
                                              ("open", "removed", "L-A"), ("parked", "open", "L-A"),
                                              ("done", "open", "L-A"), ("open", "post-v0.4", "L-A")):
            with self.subTest(base=base_status, tip=tip_status):
                self.refused([row("BL-0114", "S"), row("BL-0126", "L-A", base_status)],
                             [row("BL-0114", "L-A", ref=moves_with("BL-0126")),
                              row("BL-0126", cell, tip_status, ref='owner: "closed"')])

    def test_a_consumer_that_itself_moved_by_the_rule(self) -> None:
        # two rows naming each other could otherwise move anywhere
        self.refused([row("BL-0001", "L-A"), row("BL-0002", "L-A")],
                     [row("BL-0001", "post-v0.4", ref=moves_with("BL-0002")),
                      row("BL-0002", "post-v0.4", ref=moves_with("BL-0001"))])
        self.refused([row("BL-0001", "L-A"), row("BL-0002", "L-A"), row("BL-0003", "L-A")],
                     [row("BL-0001", "post-v0.4", ref=moves_with("BL-0002")),
                      row("BL-0002", "post-v0.4", ref=moves_with("BL-0003")), row("BL-0003", "L-A")])

    def test_a_consumer_that_moved_later_without_any_citation(self) -> None:
        found = problems([row("BL-0114", "S"), row("BL-0126", "L-A")],
                         [row("BL-0114", "post-v0.4", ref=moves_with("BL-0126")), row("BL-0126", "post-v0.4")])
        self.assertTrue(any("BL-0126" in p for p in found))
        self.assertTrue(any("BL-0114" in p for p in found))

    def test_the_row_naming_itself(self) -> None:
        self.refused([row("BL-0114", "S")], [row("BL-0114", "L-A", ref=moves_with("BL-0114"))])

    def test_a_wrong_or_missing_rule_id_or_a_loose_wording(self) -> None:
        consumer = row("BL-0126", "L-A")
        for ref in (moves_with("BL-0126", "IMP-0069"), "moves with BL-0126", "moves with BL-0126 IMP-0070",
                    "moves with `BL-0126` (IMP-0070)", "Moves With BL-0126 (IMP-0070)", "moves along BL-0126 (IMP-0070)",
                    "moves with (IMP-0070)"):
            with self.subTest(ref=ref):
                self.refused([row("BL-0114", "S"), consumer], [row("BL-0114", "L-A", ref=ref), consumer])

    def test_a_status_change_is_not_a_move(self) -> None:
        consumer = row("BL-0126", "L-A")
        for status, cell in (("parked", "L-A"), ("post-v0.4", "L-A"), ("removed", "L-A"), ("parked", "—")):
            with self.subTest(status=status):
                self.refused([row("BL-0114", "S"), consumer],
                             [row("BL-0114", cell, status, ref=moves_with("BL-0126")), consumer])

    def test_a_row_losing_its_milestone(self) -> None:
        consumer = row("BL-0126", "—")
        self.refused([row("BL-0114", "S"), consumer], [row("BL-0114", "—", ref=moves_with("BL-0126")), consumer])

    def test_to_no_milestone_behind_a_consumer_that_went_there_on_a_decision(self) -> None:  # S0107 verifier F4
        # the consumer may lose its milestone on the owner's words; a row may not follow it there by the rule
        self.refused([row("BL-0114", "S"), row("BL-0126", "L-A")],
                     [row("BL-0114", "—", ref=moves_with("BL-0126")), row("BL-0126", "—", ref='owner: "later"')])

    def test_to_an_old_milestone_behind_a_consumer_that_went_there_on_a_decision(self) -> None:  # S0275
        self.refused([row("BL-0114", "S"), row("BL-0126", "L-A")],
                     [row("BL-0114", "M6", ref=moves_with("BL-0126")), row("BL-0126", "M6", ref='owner: "later"')])

    def test_a_look_alike_word_before_with(self) -> None:  # S0107 verifier F4
        consumer = row("BL-0126", "L-A")
        for ref in ("removes with BL-0126 (IMP-0070)", "re-moves with BL-0126 (IMP-0070)"):
            with self.subTest(ref=ref):
                self.refused([row("BL-0114", "S"), consumer], [row("BL-0114", "L-A", ref=ref), consumer])

    def test_a_deleted_row(self) -> None:
        self.refused([row("BL-0114", "S"), row("BL-0126", "L-A")], [row("BL-0126", "L-A", ref=moves_with("BL-0114"))])

    def test_the_citation_on_the_consumer_not_the_moved_row(self) -> None:
        self.refused([row("BL-0114", "S"), row("BL-0126", "L-A")],
                     [row("BL-0114", "L-A"), row("BL-0126", "L-A", ref=moves_with("BL-0126") + " BL-0114")])


class TheRuleIsWritten(unittest.TestCase):
    """The citation's IMP id is the entry that records the owner's approval, and PROCESS.md states the form."""

    def test_the_rule_id_names_the_improvements_entry_and_the_process_states_the_form(self) -> None:
        root = SCRIPTS.parent
        self.assertEqual(cd.MOVES_WITH_RULE, RULE)
        self.assertIn(f"## {RULE}:", (root / "design/process/IMPROVEMENTS.md").read_text())
        self.assertIn(f"moves with <ID> ({RULE})", (root / "design/process/PROCESS.md").read_text())


def renum(old: str) -> str:
    return f"`S0288`; renumbered from {old}"


class Renumbered(unittest.TestCase):
    """S0292 (owner, 2026-12-11: "Yes to the tooling slice"): an ID given out on two branches is settled by moving one
    branch's open row to a new ID; the row says `renumbered from <old ID>`, and the old ID is free for the other
    branch's row after the merge (journal D1-D3). The tests marked @regression-guard have no gone row, so the base
    passes them too: they pin the merges."""

    def test_an_open_row_takes_a_new_id_on_its_milestone(self) -> None:
        self.assertEqual(problems([row("BL-0504", "S")], [row("BL-0505", "S", ref=renum("BL-0504"))]), [])
        self.assertEqual(problems([row("BL-0504", "L-A", "in-progress")],
                                  [row("BL-0505", "L-A (agent)", "in-progress", ref=renum("BL-0504"))]), [])
        # beside other rows, and with another row's move in the same push
        self.assertEqual(problems([row("BL-0001", "S"), row("BL-0504", "S")],
                                  [row("BL-0001", "S"), row("BL-0505", "S", ref=renum("BL-0504"))]), [])

    def test_prose_about_the_renumbering_is_no_second_claim(self) -> None:
        # S0292 verifier F2 (P5): another row that mentions the renumbering in prose is not a second claim
        self.assertEqual(problems([row("BL-0490", "S"), row("BL-0504", "S")],
                                  [row("BL-0490", "S", ref="see BL-0505 (renumbered from BL-0504)"),
                                   row("BL-0505", "S", ref=renum("BL-0504"))]), [])
        self.assertEqual(problems([row("BL-0490", "S"), row("BL-0504", "S")],
                                  [row("BL-0490", "S", title="BL-0505, renumbered from BL-0504, first"),
                                   row("BL-0505", "S", ref=renum("BL-0504"))]), [])

    def test_the_claim_rests_on_its_row_in_later_pushes(self) -> None:  # @regression-guard (S0292, D3)
        self.assertEqual(problems([row("BL-0505", "S", ref=renum("BL-0504"))],
                                  [row("BL-0505", "S", ref=renum("BL-0504"))]), [])
        self.assertEqual(problems([row("BL-0505", "S", ref=renum("BL-0504"))],
                                  [row("BL-0505", "S", "done", ref=renum("BL-0504"))]), [])

    def test_the_lane_merging_next_keeps_its_own_row_of_the_old_id(self) -> None:  # @regression-guard (S0292, D3)
        lane = row("BL-0504", "L-A", title="The lane's own item")
        # the lane's push of its merge of next (shared-layer §7.2: a lane merges next, never rebases)
        self.assertEqual(problems([lane], [lane, row("BL-0505", "S", ref=renum("BL-0504"))]), [])
        # next's fast-forward to the merged lane
        self.assertEqual(problems([row("BL-0505", "S", ref=renum("BL-0504"))],
                                  [lane, row("BL-0505", "S", ref=renum("BL-0504"))]), [])
        # a third branch merging next, which never had either BL-0504
        self.assertEqual(problems([row("BL-0482", "Platform")],
                                  [row("BL-0482", "Platform"), row("BL-0505", "S", ref=renum("BL-0504"))]), [])


class RenumberedRefused(unittest.TestCase):
    """S0292: every malformed renumbering is refused, and the gone row is named. The base refuses every gone row, so
    the tests marked @regression-guard pass there too: they pin the shapes the new rule must still refuse."""

    def refused(self, base: list[str], tip: list[str], name: str = "BL-0504") -> None:
        found = problems(base, tip)
        self.assertTrue(found)
        self.assertTrue(any(name in p for p in found), found)

    def test_no_row_claims_the_gone_row(self) -> None:  # @regression-guard (S0292)
        self.refused([row("BL-0504", "S")], [row("BL-0505", "S")])
        # the claim's words exactly, on a BL ID: loose wording claims nothing
        for ref in ("Renumbered from BL-0504", "renumbered BL-0504", "renumbered from BL-504", "renumbered to BL-0505",
                    "renumbered from BL-05041", "renumbered from xBL-0504"):
            with self.subTest(ref=ref):
                self.refused([row("BL-0504", "S")], [row("BL-0505", "S", ref=ref)])

    def test_a_review_id_is_never_renumbered(self) -> None:  # @regression-guard (S0292)
        self.refused([row("L4-03", "S")], [row("BL-0505", "S", ref=renum("L4-03"))], name="L4-03")

    def test_the_new_row_is_closed(self) -> None:  # @regression-guard (S0292)
        for status in ("done", "parked", "post-v0.4", "removed"):
            with self.subTest(status=status):
                self.refused([row("BL-0504", "S")], [row("BL-0505", "S", status, ref=renum("BL-0504") + ", `ADR-0058`")])

    def test_the_new_id_was_already_a_row(self) -> None:
        # onto another open item, onto a closed one, and a swap of two IDs (a cycle)
        self.refused([row("BL-0504", "S"), row("BL-0505", "S")], [row("BL-0505", "S", ref=renum("BL-0504"))])
        self.refused([row("BL-0504", "S"), row("BL-0505", "S", "done")], [row("BL-0505", "S", ref=renum("BL-0504"))])
        found = problems([row("BL-0504", "S"), row("BL-0505", "S")],
                         [row("BL-0505", "S", ref=renum("BL-0504")), row("BL-0504", "S", ref=renum("BL-0505"))])
        self.assertTrue(found)

    def test_a_changed_milestone_even_with_a_citation(self) -> None:  # @regression-guard (S0292)
        for was, now in (("S", "L-A"), ("L-A", "S"), ("L-A", "Platform"), ("Platform", "L-A"), ("S", "—")):
            with self.subTest(was=was, now=now):
                self.refused([row("BL-0504", was)], [row("BL-0505", now, ref=renum("BL-0504"))])
                self.refused([row("BL-0504", was)], [row("BL-0505", now, ref=renum("BL-0504") + ', owner: "move it"')])

    def test_a_chain(self) -> None:  # @regression-guard (S0292)
        # a row renumbered once is not renumbered again
        self.refused([row("BL-0505", "S", ref=renum("BL-0504"))], [row("BL-0506", "S", ref=renum("BL-0505"))],
                     name="BL-0505")
        # in one push: BL-0504 to an ID that never was a row, then on
        self.refused([row("BL-0504", "S")], [row("BL-0506", "S", ref=renum("BL-0505"))])

    def test_two_rows_claim_one_old_id(self) -> None:  # @regression-guard (S0292)
        self.refused([row("BL-0504", "S")],
                     [row("BL-0505", "S", ref=renum("BL-0504")), row("BL-0506", "S", ref=renum("BL-0504"))])

    def test_one_row_claims_two_old_ids(self) -> None:  # @regression-guard (S0292)
        self.refused([row("BL-0503", "S"), row("BL-0504", "S")],
                     [row("BL-0505", "S", ref=renum("BL-0503") + "; " + renum("BL-0504"))])

    def test_a_row_claims_its_own_id(self) -> None:
        self.refused([row("BL-0504", "S")], [row("BL-0504", "S", ref=renum("BL-0504"))])

    def test_a_claim_in_prose_is_no_claim(self) -> None:  # @regression-guard (S0292 F2: the base 9b2a0004 passes it; the hand-off 00d68e93 fails it)
        # S0292 verifier F2 (P6): the words outside the Ref cell, or inside a sentence there, do not renumber
        self.refused([row("BL-0504", "S")], [row("BL-0507", "S", ref="unrelated; note: BL-0505 was renumbered from BL-0504")])
        self.refused([row("BL-0504", "S")], [row("BL-0505", "S", title="renumbered from BL-0504")])
        self.refused([row("BL-0504", "S")], [row("BL-0505", "S", ref="`S0288` (renumbered from BL-0504)")])

    def test_a_pushed_claim_is_dropped_or_changed(self) -> None:
        was = [row("BL-0505", "S", ref=renum("BL-0504"))]
        self.refused(was, [row("BL-0505", "S")], name="BL-0505")
        self.refused(was, [row("BL-0505", "S", ref=renum("BL-0503"))], name="BL-0505")


class TheRenumberingRuleIsWritten(unittest.TestCase):
    """S0292: the backlog states the claim's form and IMPROVEMENTS.md records the loosening."""

    def test_the_backlog_states_the_form_and_the_entry_exists(self) -> None:
        root = SCRIPTS.parent
        self.assertIn("`renumbered from BL-nnnn`", (root / "design/backlog.md").read_text())
        self.assertIn("## IMP-0119:", (root / "design/process/IMPROVEMENTS.md").read_text())


class OnARange(unittest.TestCase):
    """The script reads the backlog at the range's base and tip, as the pre-push hook runs it."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        (base / "gitconfig").write_text("")
        self.repo = base / "repo"
        self.repo.mkdir()
        self.env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(base / "gitconfig"),
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
                    "GIT_COMMITTER_EMAIL": "t@example.com"}
        for k in (*git_env.LOCATING, *git_env.KEPT):  # S0229: every variable that points git at a repository
            self.env.pop(k, None)
        self.git("init", "-q", "-b", "next")
        self.base = self.commit(backlog(row("L4-03", "S")), "first", adr=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True,
                              text=True).stdout

    def commit(self, text: str, msg: str, adr: bool = False) -> str:
        (self.repo / "design").mkdir(exist_ok=True)
        (self.repo / "design/backlog.md").write_text(text)
        if adr:
            (self.repo / "design/decisions").mkdir(exist_ok=True)
            (self.repo / "design/decisions/ADR-0058-process-overhead-trim.md").write_text("# ADR-0058\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)
        return self.git("rev-parse", "HEAD").strip()

    def check(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPTS / "check_deferrals.py"), *args], cwd=self.repo,
                              env=self.env, capture_output=True, text=True)

    def test_a_move_in_the_range_is_refused_and_a_cited_one_passes(self) -> None:
        moved = self.commit(backlog(row("L4-03", "L-A")), "move")
        r = self.check("--range", f"{self.base}..{moved}")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("L4-03", r.stderr)
        cited = self.commit(backlog(row("L4-03", "L-A", ref="`ADR-0058`")), "cite")
        self.assertEqual(self.check("--range", f"{self.base}..{cited}").returncode, 0)  # cited later in the same push

    def test_the_adr_must_exist_at_the_tip(self) -> None:
        cited = self.commit(backlog(row("L4-03", "L-A", ref="`ADR-0059`")), "cite a missing ADR")
        self.assertEqual(self.check("--range", f"{self.base}..{cited}").returncode, 1)

    def test_a_move_undone_inside_the_range_passes(self) -> None:
        self.commit(backlog(row("L4-03", "L-A")), "move")
        back = self.commit(backlog(row("L4-03", "S")), "back")
        self.assertEqual(self.check("--range", f"{self.base}..{back}").returncode, 0)

    def test_a_whole_history_spec_has_no_base_and_a_bad_spec_is_an_error(self) -> None:
        moved = self.commit(backlog(row("L4-03", "L-A")), "move")
        self.assertEqual(self.check("--range", moved).returncode, 0)
        self.assertEqual(self.check("--range", "next").returncode, 2)


if __name__ == "__main__":
    unittest.main()
