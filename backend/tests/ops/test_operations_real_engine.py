"""Every product operation through `Dispatcher.call`, on a copy of the demo ledger with the real engine (S0228;
`design/specs/shared-layer.md` §2.6: "`Dispatcher.call(name, ws, input, caller=TEST)` runs on a copy of a demo ledger
with a real engine (the `test_main.py` and harness fixtures), with no HTTP or MCP in between").

The composition root's own container (`app.main.build_user_container`) boots and opens a workspace holding the demo
generator's ledger (`app.content.demo`, size `demo`); the engine loads it and publishes its mirror; then each
operation runs through a strict dispatcher (an undeclared code raises). The answers agree with each other: the
version the focus check answers is the generation the reads were served from, and `query.sql` counts the postings the
engine published.
"""

from __future__ import annotations

import asyncio
import dataclasses
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from anyio import to_thread

from app import main
from app.content.demo import Size, anchor_from_iso, default_fragments, generate
from app.domain.errors import DomainError
from app.main import REGISTRY
from app.ops.dispatcher import Answered, Dispatcher
from app.platform.adapters.app_folder import AppFolder
from app.platform.callers import Caller
from app.platform.errors import ErrorCode
from app.platform.observability import Event, EventSink
from tests.workspaces.test_diff_hunks import nl_lines, unified

pytestmark = pytest.mark.needs_process_control  # the real engine, through an EngineClient the container holds

REPO = Path(__file__).resolve().parents[3]
ENGINE_VENV = REPO / "engine" / ".venv"
DEADLINE = 60.0
LINEAGE = "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6"
TEST = Caller("window", client="tests")


def no_log(event: Event, /, **fields: object) -> None:
    """An `EventSink` that drops every event."""


def demo_workspace(root: Path) -> Path:
    folder = root / "Demo"
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    demo = generate(anchor_from_iso("2026-11-01"), Size("demo"), default_fragments())
    for name, text in demo.files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return folder


def started(
    tmp_path: Path, root_bytes: Callable[[bytes], bytes] | None = None, log: EventSink | None = None
) -> main.UserContainer:
    """The composition root's container booted on a demo copy (its root file's bytes changed by `root_bytes`), its
    events dropped or handed to `log` (S0317)."""
    data, cache = tmp_path / "local", tmp_path / "cache"
    data.mkdir()
    cache.mkdir()
    books = demo_workspace(tmp_path)
    if root_bytes is not None:
        root = books / "main.beancount"
        root.write_bytes(root_bytes(root.read_bytes()))
    folders = ["--app-local-data", str(data), "--app-cache", str(cache)]
    args = main.parse_args([*folders, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV)])
    container = main.build_user_container(args, AppFolder.of(args.app_local_data), log or no_log, "9.9.9-test")
    container.boot.start(container.jobs.start(hold_window=True))
    end = time.monotonic() + DEADLINE
    tick = threading.Event()
    while container.current_workspace().key is None and time.monotonic() < end:
        tick.wait(0.05)
    assert container.current_workspace().key is not None, container.boot.state()
    return container


def stopped(container: main.UserContainer) -> None:
    try:
        container.jobs.close()
    finally:
        container.engine.close()


@pytest.fixture
def user(tmp_path: Path) -> Iterator[main.UserContainer]:
    container = started(tmp_path)
    try:
        yield container
    finally:
        stopped(container)


def call(user: main.UserContainer, name: str, ws: str | None, payload: dict[str, Any]) -> Answered:
    dispatcher = Dispatcher(REGISTRY, user, to_thread.run_sync, strict=True)
    return asyncio.run(dispatcher.call(name, ws, payload, TEST))


@pytest.mark.op("workspaces.current")
@pytest.mark.op("ledger.errors")
@pytest.mark.op("workspace.version")
@pytest.mark.op("query.schema")
@pytest.mark.op("query.sql")
@pytest.mark.inv("INV-28")
@pytest.mark.cap("CAP-DATA-MIRROR")
def test_every_operation_through_the_dispatcher_on_a_demo_copy_with_the_real_engine(user: main.UserContainer) -> None:
    current = call(user, "workspaces.current", None, {}).envelope.data
    key = current.workspace
    assert key is not None
    assert current.switching is False

    errors = call(user, "ledger.errors", key, {"limit": 5}).envelope
    assert errors.meta.workspace_id == key
    version = errors.meta.ledger_version
    assert version is not None
    assert errors.data.total == len(errors.data.errors) or errors.data.total > 5

    checked = call(user, "workspace.version", key, {}).envelope
    assert checked.data.ledger_version == version  # nothing changed on disk: the engine's fresh answer
    assert checked.meta.ledger_version == version

    schema = call(user, "query.schema", None, {}).envelope.data
    assert "r_postings" in {t.name for t in schema.tables}

    rows = call(user, "query.sql", key, {"sql": "SELECT COUNT(*) AS n, COUNT(DISTINCT transaction_id) FROM r_postings"})
    assert rows.envelope.meta.ledger_version == version
    [[postings, transactions]] = rows.envelope.data.rows
    assert isinstance(postings, int)
    assert isinstance(transactions, int)
    assert postings >= 2 * transactions > 0  # the engine published the demo's transactions

    with pytest.raises(DomainError) as e:
        call(user, "query.sql", key, {"sql": "PRAGMA table_info(m_postings)"})
    assert e.value.code == ErrorCode.QUERY_REFUSED

    with pytest.raises(DomainError) as e:
        call(user, "ledger.errors", "ffffffffffffffff", {})
    assert e.value.code == ErrorCode.WORKSPACE_UNKNOWN


@pytest.mark.op("accounts.list")
@pytest.mark.op("transactions.list")
@pytest.mark.op("transactions.totals")
@pytest.mark.cap("CAP-TXN-QUERY")
def test_the_list_reads_agree_with_the_published_mirror(user: main.UserContainer) -> None:
    """S0231: on the demo copy, `accounts.list` gives every declared account, `transactions.list` pages through every
    transaction once (its `total` the mirror's count of transactions) and `transactions.totals` counts the same.
    S0234: every block a hand-written entry makes carries its key digest (the demo has no `pad` and no plugin), the
    transactions are counted by the mirror's ordinal, and the demo has no unbalanced transaction."""
    key = user.current_workspace().key
    assert key is not None
    [[declared, transactions]] = call(
        user,
        "query.sql",
        key,
        {
            "sql": "SELECT (SELECT COUNT(*) FROM r_accounts),"
            " (SELECT COUNT(DISTINCT transaction_ordinal) FROM r_postings)"
        },
    ).envelope.data.rows
    accounts: list[str] = []
    opened: list[str] = []
    payload: dict[str, Any] = {"limit": 1000}
    while True:
        page = call(user, "accounts.list", key, payload).envelope.data
        accounts += [a.name for a in page.items]
        opened += [a.name for a in page.items if a.declared]
        if page.next_cursor is None:
            break
        payload = {"limit": 1000, "cursor": page.next_cursor}
    assert len(opened) == declared  # the parents no `open` names are listed too, not declared (S0243)
    assert accounts == sorted(accounts)
    seen = 0
    digests: set[str | None] = set()
    payload = {"limit": 1000}
    while True:
        answer = call(user, "transactions.list", key, payload).envelope
        seen += len(answer.data.items)
        digests |= {b.key_digest for b in answer.data.items}
        assert all(b.unbalanced is None for b in answer.data.items)
        assert answer.data.total == transactions
        if answer.data.next_cursor is None:
            break
        payload = {"limit": 1000, "cursor": answer.data.next_cursor}
    assert seen == transactions
    # none missing; two entries written alike share one (the key leaves the place out, `entry_keys`)
    assert all(d is not None and len(d) == 64 for d in digests)
    assert len(digests) > transactions * 0.99
    totals = call(user, "transactions.totals", key, {}).envelope.data
    assert (totals.transactions, totals.unbalanced) == (transactions, 0)


def ledger_bytes(folder: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file() and ".finzytrack" not in p.parts}


def newline_of(data: bytes) -> str:
    """The line ending a write keeps in a file (the engine's rule: its first line's; CRLF in a Windows checkout of the
    demo ledger, which git converts; S0247)."""
    return "\r\n" if data.split(b"\n", 1)[0].endswith(b"\r") else "\n"


@pytest.mark.op("transactions.add")
@pytest.mark.inv("INV-13")
@pytest.mark.inv("INV-15")
@pytest.mark.cap("CAP-AI-LEDGER-WRITES")
def test_transactions_add_proposes_on_the_demo_copy_and_writes_nothing(
    user: main.UserContainer, tmp_path: Path
) -> None:
    """S0236: a proposal of the real engine says what its kept plan does (one hunk adding the transaction, the two
    balances it moves, the entry as the mirror will show it) and no ledger byte changes; an unbalanced transaction and
    an account not open on the date are proposed with Beancount's error to acknowledge (ADR-0067); an account the
    ledger does not declare is refused before planning (INV-15)."""
    key = user.current_workspace().key
    assert key is not None
    names = [a.name for a in call(user, "accounts.list", key, {"limit": 1000}).envelope.data.items if a.declared]
    spend = next(n for n in names if n.startswith("Expenses:"))
    pay = next(n for n in names if n.startswith(("Assets:", "Liabilities:")))
    folder = tmp_path / "Demo"
    before = ledger_bytes(folder)
    dinner: dict[str, Any] = {
        "date": "2026-11-20",
        "payee": "Corner Bistro",
        "narration": "Dinner",
        "postings": [{"account": spend, "amount": "45.00", "commodity": "USD"}, {"account": pay}],
    }
    answer = call(user, "transactions.add", key, dinner).envelope
    data = answer.data
    assert answer.meta.ledger_version is not None
    assert ledger_bytes(folder) == before  # a propose writes nothing (INV-13)
    assert user.plans.find(key, data.plan_id) is not None
    assert user.plans.find(key, data.plan_id).preview_hash == data.preview_hash  # type: ignore[union-attr]
    assert {(d.account, d.commodity, d.delta) for d in data.net_effect} == {
        (spend, "USD", "45.00"),
        (pay, "USD", "-45.00"),
    }
    assert data.entries is not None
    [entry] = data.entries
    assert (entry.change, entry.date, entry.payee, entry.narration) == (
        "added",
        "2026-11-20",
        "Corner Bistro",
        "Dinner",
    )
    assert [(p.account, p.amount, p.commodity) for p in entry.postings] == [
        (spend, "45.00", "USD"),
        (pay, "-45.00", "USD"),
    ]
    assert entry.content_hash is not None
    assert len(entry.key_digest) == 64
    assert_diff_is_the_plans(user, key, data, before)
    [hunk] = data.diff[0].hunks
    nl = newline_of(before[data.diff[0].path])
    assert f'+2026-11-20 * "Corner Bistro" "Dinner"{nl}' in hunk
    assert f"+  {spend}  45.00 USD{nl}" in hunk
    assert (data.new_errors, data.ack_required) == ([], False)

    unbalanced = {
        **dinner,
        "postings": [
            {"account": spend, "amount": "45.00", "commodity": "USD"},
            {"account": pay, "amount": "-40.00", "commodity": "USD"},
        ],
    }
    data = call(user, "transactions.add", key, unbalanced).envelope.data
    assert data.ack_required is True
    assert [e.type for e in data.new_errors] == ["ValidationError"]

    too_early = {**dinner, "date": "1990-01-01"}
    data = call(user, "transactions.add", key, too_early).envelope.data
    assert data.ack_required is True
    assert data.new_errors

    with pytest.raises(DomainError) as e:
        call(
            user,
            "transactions.add",
            key,
            {
                **dinner,
                "postings": [{"account": "Expenses:NotInTheDemo", "amount": "1", "commodity": "USD"}, {"account": pay}],
            },
        )
    assert e.value.code == ErrorCode.ACCOUNT_UNKNOWN
    assert ledger_bytes(folder) == before


@pytest.mark.op("transactions.add")
@pytest.mark.cap("CAP-AI-LEDGER-WRITES")
def test_s1021_a_transaction_past_the_old_caps_is_proposed_on_the_real_engine(
    user: main.UserContainer, tmp_path: Path
) -> None:
    """BL-0493 (the owner's Q3, 2026-12-10, "Remove all four"): 150 postings and a 1,500-character payee and narration
    are proposed through the real engine's `txn.add` (now over the one builder, R-19), every posting in the entry and
    in the diff, and nothing is written."""
    key = user.current_workspace().key
    assert key is not None
    names = [a.name for a in call(user, "accounts.list", key, {"limit": 1000}).envelope.data.items if a.declared]
    spend = next(n for n in names if n.startswith("Expenses:"))
    pay = next(n for n in names if n.startswith(("Assets:", "Liabilities:")))
    before = ledger_bytes(tmp_path / "Demo")
    big: dict[str, Any] = {
        "date": "2026-11-20",
        "payee": "p" * 1500,
        "narration": "n" * 1500,
        "postings": [{"account": spend, "amount": "0.30", "commodity": "USD"} for _ in range(149)] + [{"account": pay}],
    }
    data = call(user, "transactions.add", key, big).envelope.data
    assert ledger_bytes(tmp_path / "Demo") == before
    assert data.entries is not None
    [entry] = data.entries
    assert (entry.payee, entry.narration, len(entry.postings)) == ("p" * 1500, "n" * 1500, 150)
    assert {(d.account, d.delta) for d in data.net_effect} == {(spend, "44.70"), (pay, "-44.70")}
    assert_diff_is_the_plans(user, key, data, before)


@pytest.mark.op("transactions.add")
@pytest.mark.inv("INV-13")
@pytest.mark.inv("INV-22")
def test_s1060_a_change_too_large_for_one_record_is_refused_at_its_propose_on_the_real_engine(
    user: main.UserContainer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1060 (BL-1137; ADR-0072 amendment of 2026-12-27, T6): with the activity-list record's bound lowered below the
    dinner's record (measured without its list), `transactions.add` on the real engine, through a strict dispatcher
    (an undeclared code raises), answers `CHANGE_TOO_LARGE`; no plan is kept and no ledger byte changes."""
    from app.workspaces import records

    key = user.current_workspace().key
    assert key is not None
    names = [a.name for a in call(user, "accounts.list", key, {"limit": 1000}).envelope.data.items if a.declared]
    spend = next(n for n in names if n.startswith("Expenses:"))
    pay = next(n for n in names if n.startswith(("Assets:", "Liabilities:")))
    dinner: dict[str, Any] = {
        "date": "2026-11-20",
        "payee": "Corner Bistro",
        "narration": "Dinner",
        "postings": [{"account": spend, "amount": "45.00", "commodity": "USD"}, {"account": pay}],
    }
    first = call(user, "transactions.add", key, dinner).envelope.data
    plan = user.plans.find(key, first.plan_id)
    assert plan is not None
    bare = records.measured(dataclasses.replace(plan, binding=dataclasses.replace(plan.binding, entries=None)), LINEAGE)
    assert bare > 1000
    held = len(user.plans)
    before = ledger_bytes(tmp_path / "Demo")
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", records.APPLY_ROOM + bare - 200)  # 200: the time's and id's width
    with pytest.raises(DomainError) as e:
        call(user, "transactions.add", key, dinner)
    assert e.value.code == ErrorCode.CHANGE_TOO_LARGE
    assert len(user.plans) == held
    assert ledger_bytes(tmp_path / "Demo") == before


def assert_diff_is_the_plans(user: main.UserContainer, key: str, data: Any, before: dict[str, bytes]) -> None:
    """S0236 round 1 (F1/DS-1): the whole diff is `diff -u`'s of the kept plan's file before and after, lines ended by
    `\\n` only (`tests.workspaces.test_diff_hunks.unified`), never compared by substrings."""
    plan = user.plans.find(key, data.plan_id)
    assert plan is not None
    assert [d.path for d in data.diff] == [f.path for f in plan.files]
    for d, f in zip(data.diff, plan.files, strict=True):
        assert d.hunks == unified(before[f.path].decode("utf-8"), f.text)


@pytest.mark.op("transactions.add")
@pytest.mark.inv("INV-13")
def test_a_page_break_before_the_change_leaves_the_diff_the_plans(tmp_path: Path) -> None:
    """S0236 round 1 (F1/DS-1, the red team's real-engine case): a form feed near the top of the root file (an Emacs
    page break, which Beancount loads) is text inside a line; the proposal adds exactly the plan's lines and removes
    none."""
    container = started(tmp_path, lambda b: b"; page one\n\x0c\n" + b)
    try:
        key = container.current_workspace().key
        assert key is not None
        names = [
            a.name for a in call(container, "accounts.list", key, {"limit": 1000}).envelope.data.items if a.declared
        ]
        spend = next(n for n in names if n.startswith("Expenses:"))
        pay = next(n for n in names if n.startswith(("Assets:", "Liabilities:")))
        before = ledger_bytes(tmp_path / "Demo")
        dinner: dict[str, Any] = {
            "date": "2026-11-20",
            "payee": "Corner Bistro",
            "narration": "Dinner",
            "postings": [{"account": spend, "amount": "45.00", "commodity": "USD"}, {"account": pay}],
        }
        data = call(container, "transactions.add", key, dinner).envelope.data
        assert ledger_bytes(tmp_path / "Demo") == before
        assert_diff_is_the_plans(container, key, data, before)
        plan = container.plans.find(key, data.plan_id)
        assert plan is not None
        [f] = plan.files
        old = before[f.path].decode("utf-8")
        assert f.text.startswith(old)
        lines = [x for h in data.diff[0].hunks for x in nl_lines(h)[1:]]
        assert [x for x in lines if x.startswith("-")] == []
        assert "".join(x[1:] for x in lines if x.startswith("+")) == f.text[len(old) :]
    finally:
        stopped(container)
