#!/usr/bin/env python3
"""Deferral check (S0033, seeded-defect run 1 E10): a pushed change may not move an open item's exit gate later
without citing a decision.

Usage: python3 scripts/check_deferrals.py --range BASE..TIP | TIP     (the pre-push hook, per pushed range)

`design/backlog.md` at BASE (what the remote has) is compared with TIP (what is pushed). An item that was `open` or
`in-progress` at BASE is refused at TIP when it
  - has a later milestone, or none (S0275, IMP-0116; owner, 2026-12-09: "Count it as later (Cleanest,
    Recommended)"): any move off Phase S, off a lane (to another lane or to Platform), or to post-v0.4 is later,
    since it takes the row out of that milestone's exit run; free are a move into Phase S, from Platform to a lane
    (a lane takes up the platform work it needs, roadmap §1), and any move from post-v0.4,
  - is now `parked`, `post-v0.4` or `removed`,
  - is gone (rows are never deleted; `removed` keeps the record; a renumbering is checked as below), or the whole
    file is gone,
unless the item's row at TIP carries a citation it did not carry at BASE: an `ADR-nnnn` whose file exists in
`design/decisions/` at TIP, or an owner quote written `owner: "<words>"`. A deleted row cannot carry one, so it is
always refused.

A row that stays `open` or `in-progress` may instead move by rule with its first consumer (PROCESS.md §5, P6 of the
2026-11-12 reflection, IMP-0070): its text at TIP holds `moves with <ID> (IMP-0070)`, where <ID> is another row that
was `open` or `in-progress` at BASE and still is at TIP, whose milestone at TIP equals the row's new one, and which did
not itself move later on such a citation (a decision of its own is needed, so two rows naming each other cannot move
anywhere). This form needs no newness: the row can only follow its consumer, whose own move is checked here.

A gone row may instead have been renumbered, to settle a `BL-nnnn` ID given out on two branches (S0292, IMP-0119;
owner, 2026-12-11: "Yes to the tooling slice"): exactly one TIP row's Ref cell has a `;`-part that starts
`renumbered from <its ID>` (prose elsewhere claims nothing, S0292 verifier F2), and that row
is new (its ID on no row at BASE), `open` or `in-progress`, on the gone row's milestone, and the gone row was not
itself renumbered (no chains). The row moves: no tombstone stays under the old ID, which after a merge belongs to the
other branch's item (S0292 journal D1). A claim pushed once stays on its row. A claim that covers no open row gone in
the range (one that came in by a merge of `next`, or one naming a closed row) is not checked as a renumbering. Stated limits (S0292 journal D2):
whether the old ID is given out again later is not checked (the backlog's allocation rule prevents it on its own
branch, and the merge reuses it on purpose); whether the new row is the same item is read in review; and two
branches that each renumber the same clash leave two claims on one old ID after the merge, which the record check
refuses; a pushed claim cannot be dropped, so the merge stays refused (a stated limit: the backlog's rule has the
renumbering branch check every other branch for a claim on that ID first; S0292 verifier F1).

An ID on more than one row at TIP is refused, cited or not (S0033 verifier F2: a reader keeping
the first row and one keeping the last would disagree, so a done row could hide an open duplicate). A fixme test's
`due` must equal its row's milestone (scripts/check_invariants.py, S0029), so moving a fixme later needs this row
move and is refused here.

The one-time re-tag (S0275): a row whose BASE cell names no milestone of today's (an old M0-M12 value, or none) moved
to `S`, a lane or Platform is not checked here (the record check refuses an open row left in an old value), but moved
to post-v0.4 it is a deferral like any other. Stated limit (S0275 verifier V1-3): the exemption holds for every push
range whose BASE predates S0275: a branch cut before it (lane/engine, lane/import) passes its re-tag unchecked in the
push that brings S0275 in, and so does a new branch whose remote base is a commit before S0275; whether such a re-tag
follows the roadmap is read in review. The record check (check_invariants.py, S0275 V1-1) still holds every open row
that cites `moves with <ID>` on its open consumer's milestone.

Only BASE and TIP are compared: a move undone inside the range passes. A bare TIP (no base: a push with no remote
`next` below the v0.4 floor) has nothing to compare and passes. Stated limit: whether the cited ADR or quote says what
the row claims, and whether a `moves with` row is really the first consumer, is read in review, not here.
Exit 0 = ok, 1 = refused, 2 = the range cannot be read.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable

import git_range
from check_invariants import (LANES, MILESTONES, MOVES_WITH, MOVES_WITH_RULE, due_milestone, duplicate_ids,
                              renumber_claims, renumber_problems, table_rows)

BACKLOG = "design/backlog.md"
OPEN = ("open", "in-progress")
DEFERRED = ("parked", "post-v0.4", "removed")
ADR = re.compile(r"(?<![\w-])ADR-(\d{4})(?!\d)")
OWNER_QUOTE = re.compile(r"(?<![\w-])owner:\s*\"([^\"\n|]*[^\"\s|][^\"\n|]*)\"")


def citations(line: str, adr_exists: Callable[[str], bool]) -> set[str]:
    """The decisions a row's text cites: existing ADRs and owner quotes."""
    found = {f"ADR-{m.group(1)}" for m in ADR.finditer(line) if adr_exists(f"ADR-{m.group(1)}")}
    return found | {f'owner: "{m.group(1).strip()}"' for m in OWNER_QUOTE.finditer(line)}


def later(base_cell: str, tip_cell: str) -> bool:
    base_due, tip_due = due_milestone(base_cell), due_milestone(tip_cell)
    if tip_due is None:
        return True
    if base_due is None:  # the one-time re-tag from an old value (S0275): only a move past v0.4 is a deferral
        return tip_due == "post-v0.4"
    if tip_due == base_due or tip_due == "S" or base_due == "post-v0.4":
        return False
    if base_due == "Platform" and tip_due in LANES:  # a lane takes up platform work it needs (roadmap §1)
        return False
    return True  # off Phase S, off a lane (to another lane or to Platform), or past v0.4 (S0275 V1-2)


def problems(base: str | None, tip: str | None, adr_exists: Callable[[str], bool]) -> list[str]:
    if base is None:
        return []
    base_rows = [r for r in table_rows(base) if r.get("Status") in OPEN]
    if not base_rows:
        return []
    if tip is None:
        return [f"{BACKLOG} is gone, with {len(base_rows)} open item(s); rows are never deleted"]
    tip_table = table_rows(tip)
    # an ID on two rows would let one row be read and the other hide (S0033 verifier F2); never compare such a tip
    out = [f"{bid}: the ID is on more than one row of {BACKLOG}; an item has exactly one"
           for bid in duplicate_ids(tip_table)]
    out += renumber_problems(tip_table)  # S0292: two claims on one old ID, two old IDs on one row, a cycle
    if out:
        return out
    tip_rows = {r.get("ID", ""): r for r in tip_table}
    base_open = {r.get("ID", ""): r for r in base_rows}
    base_table = table_rows(base)
    base_ids = {r.get("ID", "") for r in base_table}
    base_claims, tip_claims = renumber_claims(base_table), renumber_claims(tip_table)
    renumbered_to = {olds[0]: bid for bid, olds in tip_claims.items() if olds}  # one each, by renumber_problems

    # a renumbering's record stays on its row (S0292): a claim pushed once is never dropped or changed
    for bid, olds in base_claims.items():
        if bid in tip_rows and olds and tip_claims.get(bid) != olds:
            out.append(f"{bid}: said `renumbered from {olds[0]}` and no longer does; the record of a renumbering "
                       "stays on its row")

    def renumbering_flaws(bid: str, new: str) -> list[str]:
        """S0292 (IMP-0119): why the gone base-open row `bid` is not renumbered to `new` (the tip row claiming it)."""
        flaws, was, now = [], base_open[bid], tip_rows[new]
        if new in base_ids:
            flaws.append(f"{new} was already a row before this push (a renumbered row takes an ID no row had)")
        if now.get("Status") not in OPEN:
            flaws.append(f"{new} is {now.get('Status')!r} (the renumbered row stays open or in-progress)")
        if due_milestone(was.get("Milestone", "")) is None \
                or due_milestone(now.get("Milestone", "")) != due_milestone(was.get("Milestone", "")):
            flaws.append(f"{new} is on {now.get('Milestone')!r}, not on {was.get('Milestone')!r} (a renumbering "
                         "keeps the milestone; move it in a push of its own)")
        if base_claims.get(bid):
            flaws.append(f"{bid} was itself renumbered from {base_claims[bid][0]} (a row is renumbered once)")
        return flaws

    def decided(bid: str) -> bool:
        """The base-open row `bid` carries at TIP a decision (ADR or owner quote) it did not carry at BASE."""
        now, was = tip_rows[bid], base_open[bid]
        return bool(citations(" | ".join(now.values()), adr_exists) - citations(" | ".join(was.values()), adr_exists))

    def moved_later(bid: str) -> bool:
        now = tip_rows.get(bid)
        return now is not None and later(base_open[bid].get("Milestone", ""), now.get("Milestone", ""))

    def follows_consumer(now: dict[str, str]) -> bool:
        """P6 (IMP-0070): the row names an anchored consumer on the milestone it moved to."""
        for m in MOVES_WITH.finditer(" | ".join(now.values())):
            cid = m.group(1)
            consumer = tip_rows.get(cid)
            # the row naming itself needs no clause: it moved later on this citation, so the anchor test refuses it
            if cid not in base_open or consumer is None or consumer.get("Status") not in OPEN:
                continue
            due = due_milestone(consumer.get("Milestone", ""))
            if due not in MILESTONES or due != due_milestone(now.get("Milestone", "")):
                continue
            if moved_later(cid) and not decided(cid):
                continue
            return True
        return False

    for r in base_rows:
        bid, was = r.get("ID", ""), f"{r.get('Status')} at {r.get('Milestone')}"
        now = tip_rows.get(bid)
        if now is None:
            new = renumbered_to.get(bid)
            if new is None:
                out.append(f"{bid}: was {was} and is gone from {BACKLOG}; rows are never deleted (status `removed`, "
                           "with the owner's decision cited, keeps the record; an ID given out on two branches is "
                           f"settled by a new row that says `renumbered from {bid}`)")
            elif flaws := renumbering_flaws(bid, new):
                out.append(f"{bid}: was {was} and is gone, renumbered to {new}, but " + "; ".join(flaws))
            continue
        status, cell = now.get("Status", ""), now.get("Milestone", "")
        if status in DEFERRED:
            change = f"is now {status}"
        elif status in OPEN and later(r.get("Milestone", ""), cell):
            if follows_consumer(now):
                continue
            change = f"moved to {cell!r}"
        else:
            continue
        if not decided(bid):
            out.append(f"{bid}: was {was} and {change}, which moves its milestone exit; cite the decision on the row "
                       'in the same push (an existing `ADR-nnnn`, or the owner\'s words as owner: "..."), or, for '
                       f"a move to the milestone of its first consumer, `moves with <ID> ({MOVES_WITH_RULE})` "
                       "(PROCESS.md §5)")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--range", required=True, help="BASE..TIP or TIP (40-hex commit names)")
    args = ap.parse_args(argv)
    try:
        base, tip = git_range.parse_spec(args.range)
        if base is None:
            return 0
        base_text, tip_text = (git_range.blob_at(c, BACKLOG) for c in (base, tip))
        decisions = git_range.tree_names(tip, "design/decisions")
    except git_range.RangeError as exc:
        print(f"check-deferrals: {exc}", file=sys.stderr)
        return 2

    def adr_exists(adr: str) -> bool:
        return any(name.startswith(f"{adr}-") and name.endswith(".md") for name in decisions)

    found = problems(*(t.decode("utf-8", errors="replace") if t is not None else None for t in (base_text, tip_text)),
                     adr_exists)
    for p in found:
        print(f"check-deferrals: REFUSED {p}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
