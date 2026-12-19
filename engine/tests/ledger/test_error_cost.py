"""The preview's cost per error is its own, never its entry's (S1022, the S1021 red team's RT-1; the owner's "B" of
2026-12-19): one transaction of k postings, each drawing its own Beancount error (here a commodity the accounts'
`open` does not allow), is k errors that each carry the whole k-posting entry. Before S1022 the preview serialised
that entry once per error, twice (`rows.error_rows` and the error keys), so 2,000 postings took 16 s.

Relative, never a fixed number of seconds or bytes (the owner's rule: relative hang detection): four times the postings
take at most 8 times the time and 6 times the memory (linear is about 4, quadratic 16). Every producer that can add
such a transaction is here: `txn.add` and `txn.batch`'s adds (`import.commit` is not built; it will reach the same
contract through `txn_build`)."""

from __future__ import annotations

import time
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ledger_engine.ledger import contract
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.core import txn_add, txn_batch
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger.test_contract import baseline
from tests.ledger.test_txn_batch import Ledger

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.inv("INV-10")]

HEAD = 'option "operating_currency" "USD"\n2024-01-01 open Assets:Cash USD\n2024-01-01 open Expenses:Food USD\n'


def legs(k: int, amount: str) -> list[dict[str, Any]]:
    pairs = [
        [
            {"account": "Expenses:Food", amount: "1", "commodity": "ZZZ"},
            {"account": "Assets:Cash", amount: "-1", "commodity": "ZZZ"},
        ]
        for _ in range(k // 2)
    ]
    return [leg for pair in pairs for leg in pair]


def by_txn_add(folder: Path, k: int) -> Callable[[], contract.Prepared | contract.Refused]:
    root = folder / "main.beancount"
    root.write_text(HEAD, encoding="utf-8")
    current = {str(root): root.read_bytes()}
    request: dict[str, Any] = {
        "date": "2024-02-03",
        "flag": "*",
        "payee": None,
        "narration": "split",
        "tags": [],
        "links": [],
    }
    made = txn_add.produce(se.Snapshot(current), {**request, "postings": legs(k, "amount")}, str(root))
    assert isinstance(made, sd.Produced), made
    base = baseline(str(root))
    return lambda: contract.prepare(current, made, str(root), base, DESKTOP, baseline_sums={})


def by_txn_batch(folder: Path, k: int) -> Callable[[], contract.Prepared | contract.Refused]:
    lg = Ledger.make(folder, {"main.beancount": HEAD})
    add = {"date": "2024-02-03", "flag": "*", "narration": "split", "postings": legs(k, "units")}
    made = txn_batch.produce(se.Snapshot(lg.files), {"adds": [add]}, lg.root, lg.mirror().lookup)
    assert isinstance(made, sd.Produced), made
    base = baseline(lg.root)
    return lambda: contract.prepare(lg.files, made, lg.root, base, DESKTOP, baseline_sums={})


def cost(prepare: Callable[[], contract.Prepared | contract.Refused], k: int) -> tuple[float, int]:
    """The fastest of two runs, and the peak memory Python's allocator traced in a third."""
    seconds: list[float] = []
    for _ in range(2):
        start = time.perf_counter()
        out = prepare()
        seconds.append(time.perf_counter() - start)
        assert isinstance(out, contract.Prepared), out
        assert len(out.new_errors) == k  # one per posting: the commodity, never a balance error
    tracemalloc.start()
    try:
        prepare()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return min(seconds), peak


@pytest.mark.parametrize("producer", [by_txn_add, by_txn_batch], ids=["txn.add", "txn.batch"])
def test_s1022_the_preview_of_per_posting_errors_grows_linearly(
    tmp_path_factory: pytest.TempPathFactory, producer: Callable[[Path, int], Callable[[], Any]]
) -> None:
    small_k, large_k = 200, 800
    small = cost(producer(tmp_path_factory.mktemp("small"), small_k), small_k)
    large = cost(producer(tmp_path_factory.mktemp("large"), large_k), large_k)
    assert large[0] < 8 * small[0], ("seconds", small[0], large[0])
    assert large[1] < 6 * small[1], ("peak bytes", small[1], large[1])
