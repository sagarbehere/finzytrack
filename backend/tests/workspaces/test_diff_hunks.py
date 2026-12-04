"""A planned file's diff from its splices (S0236; `design/specs/shared-layer.md` §2.4 item 3: "`diff` is per-file hunks
derived from the splices"; `app.workspaces.diff`).

The oracle is `difflib.unified_diff` over the old and the new text split at `\\n` only (S0236 round 1; the hunks, the
format of `diff -u`), on changes whose alignment has one answer; and, for every case, applying the hunks to the old text
gives the new text. Splices that do not hold together over the new text raise (fail closed, INV-22): a diff that is not
the plan's is never shown.
"""

from __future__ import annotations

import difflib
import re

import pytest

from app.platform.engine import PreviewSplice
from app.workspaces.diff import hunks, old_text

pytestmark = pytest.mark.inv("INV-22")

OLD = "".join(f"line {n}\n" for n in range(1, 21))


def splice(old: str, start: int, end: int, new: str, at: int) -> PreviewSplice:
    assert old_text  # the module under test is imported
    return PreviewSplice(start, end, old[start:end], new, at)


def nl_lines(text: str) -> list[str]:
    """`text`'s lines ended by `\\n` only (S0236 round 1, F1/DS-2: never `str.splitlines`, which also breaks at a form
    feed, U+2028 and others): written independently of the module."""
    parts = text.split("\n")
    return [p + "\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def apply_hunks(old: str, out: list[str]) -> str:
    """The hunks applied to `old`, written independently of the module (each hunk's old lines checked)."""
    lines = nl_lines(old)
    result: list[str] = []
    at = 0
    for h in out:
        header, *body = nl_lines(h)
        m = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@\n", header)
        assert m is not None, header
        start, count = int(m[1]), int(m[2] or 1)
        first = start - 1 if count else start
        result += lines[at:first]
        at = first
        for i, line in enumerate(body):
            if line.startswith("\\"):
                continue
            no_end = i + 1 < len(body) and body[i + 1].startswith("\\")
            text = line[1:-1] if no_end else line[1:]
            if line[0] in " -":
                assert lines[at] == text, (lines[at], text)
                at += 1
            if line[0] in " +":
                result.append(text)
    return "".join(result + lines[at:])


def unified(old: str, new: str) -> list[str]:
    """`difflib`'s hunks, one string each, with `diff`'s marker after a last line with no line end."""
    out: list[str] = []
    for line in list(difflib.unified_diff(nl_lines(old), nl_lines(new), n=3))[2:]:
        text = line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
        if text.startswith("@@"):
            out.append(text)
        else:
            out[-1] += text
    return out


ADD = 'X * "new"\n  A  1 USD\n  B\n'
END = len(OLD)
MID = OLD.index("line 11\n")

CASES: list[tuple[str, str, list[PreviewSplice]]] = [
    ("an insert at the end", OLD + ADD, [splice(OLD, END, END, ADD, END)]),
    ("an insert at the start", ADD + OLD, [splice(OLD, 0, 0, ADD, 0)]),
    ("an insert in the middle", OLD[:MID] + ADD + OLD[MID:], [splice(OLD, MID, MID, ADD, MID)]),
    (
        "a replace of one line",
        OLD.replace("line 11\n", "LINE 11\n"),
        [splice(OLD, MID, MID + 8, "LINE 11\n", MID)],
    ),
    ("a delete of two lines", OLD[:MID] + OLD[MID + 16 :], [splice(OLD, MID, MID + 16, "", MID)]),
    (
        "two splices far apart: two hunks",
        ADD + OLD + ADD,
        [splice(OLD, 0, 0, ADD, 0), splice(OLD, END, END, ADD, END + len(ADD))],
    ),
    (
        "two splices whose context meets: one hunk",
        OLD[:MID] + ADD + OLD[MID : MID + 24] + ADD + OLD[MID + 24 :],
        [splice(OLD, MID, MID, ADD, MID), splice(OLD, MID + 24, MID + 24, ADD, MID + 24 + len(ADD))],
    ),
    ("a change inside a line", OLD.replace("line 11", "line 1x1"), [splice(OLD, MID + 6, MID + 6, "x", MID + 6)]),
]


@pytest.mark.parametrize(("why", "new", "splices"), CASES, ids=[w for w, _, _ in CASES])
def test_the_hunks_are_difflibs_and_apply_to_the_old_text(why: str, new: str, splices: list[PreviewSplice]) -> None:
    assert old_text(new, splices) == OLD, why
    out = hunks(new, splices)
    assert out == unified(OLD, new), why
    assert apply_hunks(OLD, out) == new, why


def test_a_file_without_a_final_line_end_gets_the_marker() -> None:
    old = "a\nb"
    new = "a\nb\n" + ADD
    out = hunks(new, [PreviewSplice(3, 3, "", "\n" + ADD, 3)])
    assert out == unified(old, new)
    assert "\\ No newline at end of file\n" in out[0]
    assert apply_hunks(old, out) == new


def test_an_empty_file_gets_its_first_lines() -> None:
    out = hunks(ADD, [PreviewSplice(0, 0, "", ADD, 0)])
    assert out == unified("", ADD)
    assert out[0].startswith("@@ -0,0 +1,3 @@\n")


def test_a_splice_that_changes_nothing_shows_nothing() -> None:
    assert hunks(OLD, [PreviewSplice(5, 5, "", "", 5)]) == []


@pytest.mark.parametrize(
    ("why", "splices"),
    [
        ("new text not where it says", [PreviewSplice(END, END, "", "nope\n", END)]),
        ("new text other than the file holds there", [PreviewSplice(0, 0, "", "XXXX", 0)]),
        ("past the end", [PreviewSplice(0, 0, "", "x", len(OLD) + 1)]),
        ("old start off", [PreviewSplice(1, 1, "", OLD[:4], 0)]),
        ("old end off", [PreviewSplice(0, 2, "x", OLD[:4], 0)]),
        ("out of order", [PreviewSplice(10, 10, "", OLD[10:12], 10), PreviewSplice(0, 0, "", OLD[:2], 0)]),
    ],
)
def test_splices_that_do_not_hold_together_raise(why: str, splices: list[PreviewSplice]) -> None:
    with pytest.raises(ValueError, match="splice"):
        hunks(OLD, splices)
