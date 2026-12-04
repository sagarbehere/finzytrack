"""Red team S0236 (data safety): the Proposal's diff must be the plan's on files whose text holds a line break other
than `\\n` that `str.splitlines` splits at (form feed, U+2028, U+0085, a lone CR): Beancount and the splices count lines
at `\\n` only. Brief High: "a false outcome in the answer (a ... diff that is not the plan's)"."""

from __future__ import annotations

import pytest

from app.platform.engine import PreviewSplice
from app.workspaces.diff import hunks

TXN = '2024-02-03 * "Corner Bistro" "Dinner"\n  Expenses:Food  45.00 USD\n  Liabilities:Card\n'

OLDS = {
    "a form feed page break": (
        '; header\n\x0c\n2024-01-01 open Assets:Cash\n2024-01-05 * "a"\n  Expenses:Food 1 USD\n  Assets:Cash\n'
    ),
    "a line separator in a narration": '2024-01-05 * "a\u2028b"\n  Expenses:Food 1 USD\n  Assets:Cash\n; last\n',
    "a NEL in a comment": "; a\x85b\n2024-01-01 open Assets:Cash\n",
    "a lone CR": "2024-01-01 open Assets:Cash\r; x\n2024-01-02 open Expenses:Food\n",
}


@pytest.mark.parametrize("old", OLDS.values(), ids=list(OLDS))
def test_an_insert_at_the_end_shows_exactly_the_inserted_lines(old: str) -> None:
    piece = "\n" + TXN
    out = hunks(old + piece, [PreviewSplice(len(old), len(old), "", piece, len(old))])
    added = [line[1:] for h in out for line in h.splitlines(keepends=True)[1:] if line.startswith("+")]
    assert "".join(added) == piece, out
    assert not any("No newline" in h for h in out), out
