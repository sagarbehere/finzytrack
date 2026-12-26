"""The preview's cost per error is its own, never its entry's (S1022, the S1021 red team's RT-1; the owner's "B" of
2026-12-19): one transaction of k postings, each drawing its own Beancount error (here a commodity the accounts'
`open` does not allow), is k errors that each carry the whole k-posting entry. Before S1022 the preview serialised
that entry once per error, twice (`rows.error_rows` and the error keys), so 2,000 postings took 16 s.

Relative, never a fixed number of seconds or bytes (the owner's rule: relative hang detection): four times the postings
take at most 8 times the time and 6 times the memory (linear is about 4, quadratic 16). Every producer that can add
such a transaction is here: `txn.add` and `txn.batch`'s adds (`import.commit` is not built; it will reach the same
contract through `txn_build`). The timing runs in a process of its own, with the rule and its odds in
`tests.ledger.scaling` (S1037, BL-1130)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.ledger.scaling import PREVIEWS, measured

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.inv("INV-10")]


@pytest.mark.parametrize("producer", PREVIEWS)
def test_s1022_the_preview_of_per_posting_errors_grows_linearly(tmp_path: Path, producer: str) -> None:
    out = measured(producer, tmp_path)
    assert out["linear"], f"four times the postings cost 8 times the time or more on every try: {out['tries']}"
    small, large = out["peak"]
    assert large < 6 * small, ("peak bytes", small, large)


def test_the_cost_rule_fails_a_quadratic_preview(tmp_path_factory: pytest.TempPathFactory) -> None:
    """BL-1130's must-not-pass: the preview with S1022's regression put back (an error's entry serialised again for
    every 4th error), measured in processes of its own, is failed by the rule in at least two of three. The rule is
    probabilistic per run (`tests.ledger.scaling`'s docstring; owner, 2026-12-26, on BL-0521's: "Test states odds
    (Rec.)"): one noisy try among six can pass a quadratic, so one run of three may. It stops at the second run
    caught."""
    outs: list[dict[str, Any]] = []
    for _ in range(3):
        outs.append(measured("txn.add", tmp_path_factory.mktemp("quadratic"), "quadratic"))
        if sum(not out["linear"] for out in outs) >= 2:
            break
    assert sum(not out["linear"] for out in outs) >= 2, outs
