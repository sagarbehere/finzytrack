#!/usr/bin/env python3
"""A second fix round starts only after an options note that offers to simplify or remove (PROCESS.md §3.5 item 3;
IMP-0148, S1047).

The rule "simplify before a second fix round; a second fix round on one mechanism needs the owner's options note"
was in force from IMP-0051 (2026-11-01) and was not applied in S1510 until its sixth round. This check makes it
mechanical over the slice journals (`design/journal/*.md`):

A journal whose headings name a fix round of number 2 or more ("Fix round 2", "Decisions, fix round 3",
"Hand-off, fix round 2", "Round 2 fixes") must hold, in its text before the first such heading, a record of the
options note:
1. a line `Options note: <the note's path or a quote>` (a list dash and bold allowed) naming an option that
   simplifies or removes (the words "simplif…" or "remov…"); or
2. the owner's question quoted with its answer: one paragraph or list item holding "Asked" and "Answer" and naming
   a simplify or remove option; or
3. a line `Options note: not needed: <reason>` (a reason of at least 20 characters), for a second fix round on
   another mechanism than the first's; the verifier judges the reason.

Stated limits: a fix round under a heading in another form (not "fix round N" or "round N fixes") is not seen, so
the journal template names the form; the check reads words, not meaning, so whether the option really simplifies is
the verifier's. Journals written before this check are listed in `GRANDFATHERED` with the reason, by name.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JOURNALS = ROOT / "design" / "journal"

_HEADING = re.compile(r"^#{2,4} [^\n]*?\b(?:fix round (\d+)|round (\d+) fixes)\b", re.IGNORECASE | re.MULTILINE)
_NOTE = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?Options note(?:\*\*)?:\s*(.*)$", re.MULTILINE)
_SIMPLIFY = re.compile(r"\bsimplif|\bremov", re.IGNORECASE)
_NOT_NEEDED = re.compile(r"^(?:\*\*)?not needed(?:\*\*)?:\s*(.{20,})", re.IGNORECASE)
_PARAGRAPHS = re.compile(r"\n\s*\n|\n(?=\s*[-*] )")

_BEFORE = "written before IMP-0148's check (S1047, 2026-12-28)"
# Journals whose second fix round came before this check: by name, each with the reason (no pattern).
GRANDFATHERED: dict[str, str] = {
    name: _BEFORE
    for name in (
        "S0033-seeded-misses-2.md",
        "S0045-one-workspace-at-a-time.md",
        "S0290-skip-counts-physical-lines.md",
        "S0296-xls-xlsx-reader.md",
        "S0299-waiting-connection-cap.md",
        "S0304-ofx-reader.md",
        "S0305-e2e-free-ports-held-reads.md",
        "S0307-session-store.md",
        "S0330-txn-batch-1.md",
        "S0334-parent-reconciled-through.md",
        "S1010-txn-batch-postings.md",
        "S1012-staged-drafts.md",
        "S1013-propose-changes.md",
        "S1033-heavy-gate-three-slots.md",
        "S0052-query-runner.md",
        "S0065-no-swap-fallback.md",
        "S0151-windows-folder-rule.md",
        "S2000-add-balance-check.md",
        # On the lanes when this check landed, read from their branches (they reach `next` at the lane merge):
        "S0320-sheet-amount-at-shown-scale.md",
        "S0321-dr-word-under-flip.md",
        "S0332-old-xls-reader.md",
        "S1500-import-parse-ofx-statement-check.md",
        "S1509-import-parse-tabular-by-rule.md",
        "S1510-import-matcher.md",
        "S1512-em1-email-text-core.md",
        "S2500-recipe-v3-checker.md",
    )
}


def first_second_round(text: str) -> int | None:
    """The offset of the first heading of a fix round numbered 2 or more, or None."""
    for m in _HEADING.finditer(text):
        if int(m.group(1) or m.group(2)) >= 2:
            return m.start()
    return None


def has_note(before: str) -> bool:
    for m in _NOTE.finditer(before):
        rest = m.group(1).strip()
        if _SIMPLIFY.search(rest) or _NOT_NEEDED.match(rest):
            return True
    return any(
        "Asked" in p and "Answer" in p and _SIMPLIFY.search(p) is not None for p in _PARAGRAPHS.split(before)
    )


def problem_in(text: str, name: str) -> str | None:
    at = first_second_round(text)
    if at is None or has_note(text[:at]):
        return None
    line = text.count("\n", 0, at) + 1
    return (
        f"{name}:{line}: a second fix round with no options note before it that offers to simplify or remove "
        "(`Options note: …`, or the owner's question and answer quoted; PROCESS.md §3.5 item 3, IMP-0148)"
    )


def check(folder: Path = JOURNALS) -> list[str]:
    out: list[str] = []
    for path in sorted(folder.glob("*.md")):
        if path.name in GRANDFATHERED:
            continue
        found = problem_in(path.read_text(encoding="utf-8"), path.name)
        if found:
            out.append(found)
    return out


def main(argv: list[str]) -> int:
    folder = Path(argv[0]).resolve() if argv else JOURNALS
    if not folder.is_dir():
        print(f"check_fix_rounds: no such folder: {folder}", file=sys.stderr)
        return 1
    found = check(folder)
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
