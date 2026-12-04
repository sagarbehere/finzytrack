"""S0236 verifier: the Proposal's diff must be the plan's for texts Beancount accepts (shared-layer §2.4 item 3:
"`diff` is per-file hunks derived from the splices"; brief High: "a diff that is not the plan's").

A file line is ended by "\\n" only (Beancount, `diff -u`); a form feed in a comment or U+2028/U+0085 in a narration
are text inside a line. The oracle splits on "\\n" only.
"""

from __future__ import annotations

import difflib

import pytest

from app.platform.engine import PreviewSplice
from app.workspaces.diff import hunks


def lines(text: str) -> list[str]:
    parts = text.split("\n")
    out = [p + "\n" for p in parts[:-1]]
    return out + ([parts[-1]] if parts[-1] else [])


INSERT = '\n2026-12-03 * "Corner Bistro" "Dinner"\n  Expenses:Food  45.00 USD\n  Assets:Bank\n'


@pytest.mark.parametrize(
    "inside",
    [
        "; page break \x0c here",  # a comment with a form feed (Beancount loads it without error)
        '2026-01-02 * "Cafe\u2028Bar" "x"',  # a line separator inside a narration
        '2026-01-02 * "Cafe\u0085Bar" "x"',  # NEL
        "; a vertical tab \x0b in a comment",
        "; a group separator \x1d in a comment",
    ],
)
def test_a_text_line_holding_a_python_line_boundary_still_diffs_as_one_line(inside: str) -> None:
    old = (
        "2026-01-01 open Assets:Bank\n"
        + inside
        + "\n"
        + "".join(f"2026-01-0{i} open Expenses:E{i}\n" for i in range(3, 9))
    )
    new = old + INSERT
    got = "".join(hunks(new, [PreviewSplice(len(old), len(old), "", INSERT, len(old))]))
    want = "".join(list(difflib.unified_diff(lines(old), lines(new), n=3))[2:])
    assert got == want
