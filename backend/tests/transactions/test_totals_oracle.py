"""`transactions.totals` against Beancount's own sums (S0231; Full weight: money; INV-02; `design/specs/shared-layer.md`
§5: "checked against Beancount's own sum (INV-02) through a BQL `SUM` over the same filter on the corpus").

The corpus is `corpora/vectors/totals/`: synthetic ledgers (interpolated amounts, costs, prices, padding, many digits,
an unbalanced transaction, a shared legacy id, custom root names; since S0234 a plugin's transactions alike in id,
content hash and metadata, and transactions off in one and in two commodities) and `cases.toml`, each case a
`transactions.totals` input and the same selection written by hand in BQL. `scripts/oracle/gen_totals_vectors.py`
ran bean-query on them (`totals.json`, checked by `scripts/check_generated.py`). Here the product's own engine opens
each ledger as a workspace and publishes its mirror (`app.main.build_user_container`, as
`tests/ops/test_operations_real_engine.py`), and every case is asked through the dispatcher: the sums, per root and
commodity and for the account, the count and the unbalanced count (Beancount's "Transaction does not balance" errors
among the selected transactions) must equal Beancount's, and the list's `total` must equal the count.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import threading
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from anyio import to_thread

from app import main
from app.main import REGISTRY
from app.ops.dispatcher import Dispatcher
from app.platform.adapters.app_folder import AppFolder
from tests.ops.test_operations_real_engine import DEADLINE, ENGINE_VENV, LINEAGE, TEST, no_log

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.op("transactions.totals"),
    pytest.mark.op("transactions.list"),
    pytest.mark.cap("CAP-TXN-SUMMARY"),
    pytest.mark.inv("INV-02"),
]

CORPUS = Path(__file__).resolve().parents[3] / "corpora" / "vectors" / "totals"
VECTORS: dict[str, Any] = json.loads((CORPUS / "totals.json").read_text(encoding="utf-8"))["cases"]
LEDGERS = sorted({v["ledger"] for v in VECTORS.values()})


def workspace(root: Path, ledger: str) -> Path:
    folder = root / "Books"
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    shutil.copyfile(CORPUS / ledger, folder / "main.beancount")
    for plugin in CORPUS.glob("*.py"):  # a ledger's local plugin (`insert_pythonpath`), beside it as in the corpus
        shutil.copyfile(plugin, folder / plugin.name)
    return folder


@pytest.fixture(params=LEDGERS)
def opened(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[str, main.UserContainer]]:
    ledger: str = request.param
    with running(workspace(tmp_path, ledger), tmp_path) as container:
        yield ledger, container


@contextmanager
def running(books: Path, tmp_path: Path) -> Generator[main.UserContainer]:
    """The product's container with the real engine, `books` open as its workspace and its mirror published (S0324:
    shared with the balances oracle)."""
    data, cache = tmp_path / "local", tmp_path / "cache"
    data.mkdir()
    cache.mkdir()
    folders = ["--app-local-data", str(data), "--app-cache", str(cache)]
    args = main.parse_args([*folders, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV)])
    container = main.build_user_container(args, AppFolder.of(args.app_local_data), no_log, "9.9.9-test")
    try:
        container.boot.start(container.jobs.start(hold_window=True))
        end = time.monotonic() + DEADLINE
        tick = threading.Event()
        while container.current_workspace().key is None and time.monotonic() < end:
            tick.wait(0.05)
        assert container.current_workspace().key is not None, container.boot.state()
        yield container
    finally:
        try:
            container.jobs.close()
        finally:
            container.engine.close()


def call(user: main.UserContainer, name: str, payload: dict[str, Any]) -> Any:
    key = user.current_workspace().key
    dispatcher = Dispatcher(REGISTRY, user, to_thread.run_sync, strict=True)
    return asyncio.run(dispatcher.call(name, key, payload, TEST)).envelope


def test_every_case_equals_beancounts_own_sums(opened: tuple[str, main.UserContainer]) -> None:
    ledger, user = opened
    cases = {name: v for name, v in VECTORS.items() if v["ledger"] == ledger}
    assert cases
    for name, vector in cases.items():
        answer = call(user, "transactions.totals", vector["input"])
        data = answer.data
        got_roots = sorted([r.root, r.commodity, r.total] for r in data.by_root)
        assert got_roots == vector["by_root"], name
        got_account = None if data.account is None else sorted([a.commodity, a.total] for a in data.account)
        assert got_account == vector["account"], name
        assert data.transactions == vector["transactions"], name
        assert data.unbalanced == vector["unbalanced"], name
        listed = call(user, "transactions.list", {**vector["input"], "limit": 1})
        assert listed.data.total == vector["transactions"], name
        assert listed.meta.ledger_version == answer.meta.ledger_version


def test_the_vectors_cover_every_filter_of_the_input() -> None:
    """The population: every field of `transactions.totals`' input (built from the model, not by name) is used by at
    least one case."""
    from app.transactions.operations import TransactionFilters

    used = {k for v in VECTORS.values() for k in v["input"]}
    assert set(TransactionFilters.model_fields) <= used


@pytest.mark.op("accounts.list")
def test_the_real_build_lists_every_parent_once_not_declared_in_the_one_name_order(
    opened: tuple[str, main.UserContainer],
) -> None:
    """S0243 (BL-0421): the engine's build derives the parents; the oracle here is the ledger's own `open` lines read
    as text, each name's prefixes up to a `:` (a test may take a name apart; the product asks the engine)."""
    ledger, user = opened
    text = (CORPUS / ledger).read_text(encoding="utf-8")
    opens = {line.split()[2] for line in text.splitlines() if line[:1].isdigit() and line.split()[1:2] == ["open"]}
    parents = {name.rsplit(":", k)[0] for name in opens for k in range(1, name.count(":") + 1)} - opens
    items = call(user, "accounts.list", {"limit": 1000}).data.items
    assert {i.name for i in items if i.declared} == opens
    assert sorted(i.name for i in items if not i.declared) == sorted(parents)
    assert all(i.open_date is None and i.close_date is None for i in items if not i.declared)
    assert all(i.account_kind is not None for i in items)
    assert [i.name for i in items] == sorted(i.name for i in items)  # the names are ASCII: code point order
