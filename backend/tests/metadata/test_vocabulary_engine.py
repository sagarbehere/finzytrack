"""`metadata.vocabulary` on mirrors the real engine builds, and its booking methods against Beancount's own (S0327;
A-accounts AC1d, G3; ADR-0031; INV-02).

The synthetic suite (`test_vocabulary.py`) writes the `booking_method` option row as the build writes it; this file
checks that assumption against the build itself, on two small synthetic ledgers (INV-23): one that sets
`option "booking_method" "FIFO"` and opens an account with each listed method (each loads without an error), and one
that sets none (Beancount's default, STRICT). The list itself is asked of Beancount in the engine's own interpreter
(the main sidecar never imports Beancount, ADR-0054): exactly its `Booking` members, in its order.
"""

from __future__ import annotations

import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import main
from app.domain import booking
from app.platform.adapters.engine_client import venv_python
from tests.ops.operations_real_engine_support import ENGINE_VENV, LINEAGE
from tests.transactions.totals_oracle_support import call, running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, and the engine's interpreter
    pytest.mark.op("metadata.vocabulary"),
    pytest.mark.cap("CAP-INV-SETUP-META"),
    pytest.mark.inv("INV-02"),
]

ASK_BEANCOUNT = "from beancount.core.data import Booking\nprint(' '.join(b.name for b in Booking))"


def ledger(option: str) -> str:
    opens = "".join(f'2020-01-01 open Assets:Held:M{i} EUR "{m.method}"\n' for i, m in enumerate(booking.METHODS))
    return f'option "operating_currency" "EUR"\n{option}\n{opens}2020-01-01 open Assets:Bank:Checking EUR\n'


def start(root: Path, text: str) -> Iterator[main.UserContainer]:
    books = root / "Books"
    books.mkdir()
    (books / "main.beancount").write_text(text, encoding="utf-8")
    (books / ".finzytrack").mkdir()
    (books / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    with running(books, root) as container:
        yield container


@pytest.fixture(scope="module")
def fifo(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    yield from start(tmp_path_factory.mktemp("fifo"), ledger('option "booking_method" "FIFO"'))


@pytest.fixture(scope="module")
def unset(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    yield from start(tmp_path_factory.mktemp("unset"), ledger(""))


def test_the_methods_are_beancounts_own_in_its_order() -> None:
    out = subprocess.run(  # noqa: S603 (the engine's interpreter, a fixed program)
        [str(venv_python(ENGINE_VENV)), "-I", "-c", ASK_BEANCOUNT],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    assert [m.method for m in booking.METHODS] == out.stdout.split()


def test_the_ledgers_option_is_the_default(fifo: main.UserContainer, unset: main.UserContainer) -> None:
    assert call(fifo, "metadata.vocabulary", {}).data.default_booking == "FIFO"
    assert call(unset, "metadata.vocabulary", {}).data.default_booking == "STRICT"


def test_each_listed_method_loads_on_an_open(fifo: main.UserContainer) -> None:
    assert call(fifo, "ledger.errors", {}).data.total == 0
    got = [
        call(fifo, "accounts.get", {"account": f"Assets:Held:M{i}"}).data.open.booking
        for i in range(len(booking.METHODS))
    ]
    assert got == [m.method for m in booking.METHODS]


def test_an_unavailable_default_is_answered_as_the_ledger_set_it(tmp_path: Path) -> None:
    # S0327 verifier r1 V3: Beancount loads `option "booking_method" "AVERAGE"` without an error (every sale under it
    # fails later), so the answer names AVERAGE as the default while the list marks it unavailable. The answer stays
    # honest; the window must not offer the default as usable then (UI2a's row in A-accounts B.10).
    for c in start(tmp_path, ledger('option "booking_method" "AVERAGE"')):
        got = call(c, "metadata.vocabulary", {}).data
        assert call(c, "ledger.errors", {}).data.total == 0
        assert got.default_booking == "AVERAGE"
        average = next(m for m in got.booking if m.method == "AVERAGE")
        assert (average.available, average.why_not) == (
            False,
            "Average cost is not offered: Finzytrack keeps each lot's own cost.",
        )
