"""An AI app's key at the MCP server (S0331, BL-0518 K1b).

Spec: `design/specs/verticals/S-K-ai-app-keys.md` §3 ("When it is checked": after `Callers.call` has used up the
challenge and found the signature good, only then does the key go into the request's scope and its "last used"
change; "Last used and 'last seen as'": kept in memory on each admitted call; written to the file only when the day
changes, on a worker thread; a failed write never fails the call), §4.1 step 4 ("Missing, unknown or revoked key: the
call is still admitted ... Every `tools/call` answers one signed tool error: 'This AI app has no valid Finzytrack key.
In Finzytrack, open Settings, AI apps, and connect it again.' `tools/list` keeps the public catalogue; `initialize`
answers a keyless variant of the instructions carrying the same sentence"), §11 ("Allow AI apps" checked first),
INV-22 (no key admitted unless the list admits it now), INV-07 (the day is the civil day). Through the app, with a
real `AgentKeys` over a temporary app folder; each refusal sits beside the call that must pass (EP-29).
"""

from __future__ import annotations

import asyncio
import errno
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from app.api import mcp_route
from app.domain.dates import civil_date
from app.mcp.server import INSTRUCTIONS, KEYLESS_INSTRUCTIONS, McpServer
from app.ops.op import NoInput, query
from app.ops.registry import Registry
from app.platform.adapters.app_files import ReplaceFailedError, replace_app_file
from app.platform.adapters.app_folder import AppFolder
from app.platform.agent_keys import KEYS_FILE, AgentKeys, Blocked, Created, KeyEntry, read_keys
from app.platform.callers import Caller
from app.workspaces.access import Unknown
from tests.api.support import FakeContainer, FixedAccess, create_app
from tests.mcp.support import Agent, data_of, error_of

pytestmark = [pytest.mark.cap("CAP-MCP-KEYS"), pytest.mark.inv("INV-22")]

NO_KEY_MESSAGE = "This AI app has no valid Finzytrack key."
NO_KEY_NEXT = "In Finzytrack, open Settings, AI apps, and connect it again."


class Out(BaseModel, frozen=True):
    n: int


@dataclass
class Clock:
    """The store's clock, moved by the test."""

    at: datetime

    def now(self) -> datetime:
        return self.at


class Runs:
    """One app operation, `test.quick`, that records each run."""

    def __init__(self) -> None:
        self.ran = 0
        self.callers: list[Any] = []

    def quick(self, ctx: Any, inp: NoInput) -> Out:
        self.ran += 1
        self.callers.append(ctx.caller)
        return Out(n=1)

    def registry(self) -> Registry:
        return Registry(
            (query(name="test.quick", version=1, scope="app", summary="s", input=NoInput, output=Out, errors=(),
                   run=self.quick),)
        )  # fmt: skip


@dataclass
class Rig:
    keys: AgentKeys
    key: str
    key_id: str
    runs: Runs
    container: FakeContainer
    folder: Path
    clock: Clock
    writes: list[bytes]
    finished: list[bytes]

    def agent(self, key: str | None, client: str | None = "Tallyfox Desktop") -> Agent:
        app = create_app(lambda: self.container, routers=(), ops=self.runs.registry())
        return Agent(app, key=key, client=client)

    def listed(self) -> tuple[KeyEntry, ...]:
        state = self.keys.state()
        assert isinstance(state, tuple), state
        return state

    def stored(self) -> KeyEntry:
        """The key as the file holds it, read through the keys store's own read and only while no write is under way:
        a read that meets a replace is refused on Windows (`PermissionError`, BL-1522), so a test that reads the file
        must first wait for the write it expects (`after_writes`)."""
        assert len(self.writes) == len(self.finished), "the keys file is read while a write is under way (BL-1522)"
        state = read_keys(AppFolder.of(self.folder))
        assert isinstance(state, tuple), state
        (entry,) = state
        return entry

    def after_writes(self, count: int) -> KeyEntry:
        """The key as stored once `count` writes (the create's included) have finished, tried and done or failed."""
        assert settled(lambda: len(self.finished) >= count), f"{len(self.finished)} of {count} writes finished"
        return self.stored()


def rig(tmp_path: Path, *, agents: bool = True, fails: bool = False, hold: threading.Event | None = None) -> Rig:
    folder = tmp_path / "local"
    folder.mkdir(mode=0o700)
    clock = Clock(datetime(2026, 12, 14, 18, 0, tzinfo=UTC))
    writes: list[bytes] = []
    finished: list[bytes] = []
    failing = [fails]

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if hold is not None and writes:  # the create's write passes; a later one waits for the test
            assert hold.wait(30)
        writes.append(data)
        try:
            if failing[0] and len(writes) > 1:
                raise ReplaceFailedError(errno.EIO, replaced=False)
            replace_app_file(app, name, data)
        finally:
            finished.append(data)  # the write's finish notice: the file may be read now (BL-1522)

    keys = AgentKeys.load(AppFolder.of(folder), clock, replace)
    made = keys.create("Tallyfox", "change")
    assert isinstance(made, Created), made
    runs = Runs()
    container = FakeContainer(FixedAccess(Unknown()), agents=agents, keys=keys)
    return Rig(keys, made.key, made.entry.id, runs, container, folder, clock, writes, finished)


SETTLE_BOUND = 30.0  # seconds: a hang bound on work the call does not wait for, never a time budget


def settled(predicate: Any) -> bool:
    """A hang bound on a write the call did not wait for, not a time budget."""
    tick = threading.Event()
    for _ in range(round(SETTLE_BOUND / 0.05)):
        if predicate():
            return True
        tick.wait(0.05)
    return False


# --- a valid key, and every way of having none ---


def test_a_call_with_a_key_the_list_admits_runs_its_tool(tmp_path: Path) -> None:
    r = rig(tmp_path)
    assert data_of(r.agent(r.key).call("test_quick")) == {"n": 1}
    assert r.runs.ran == 1


def no_key(r: Rig) -> str | None:
    return None


def malformed(r: Rig) -> str | None:
    return r.key + "x"


def unknown(r: Rig) -> str | None:
    return "ftk_" + "Z" * 11 + "_" + r.key[-43:]


def wrong_secret(r: Rig) -> str | None:
    return r.key[:-4] + ("AAAA" if not r.key.endswith("AAAA") else "BBBB")


def revoked(r: Rig) -> str | None:
    r.keys.revoke(r.key_id)
    return r.key


@pytest.mark.error_code("AGENT_NO_KEY")
@pytest.mark.parametrize("given", [no_key, malformed, unknown, wrong_secret, revoked])
def test_a_call_without_a_key_the_list_admits_is_told_so_and_nothing_runs(tmp_path: Path, given: Any) -> None:
    r = rig(tmp_path)
    key = given(r)
    agent = r.agent(key)
    refused = error_of(agent.call("test_quick"))
    assert (refused["code"], refused["message"], refused["next_step"]) == ("AGENT_NO_KEY", NO_KEY_MESSAGE, NO_KEY_NEXT)
    assert refused["retryable"] is False
    assert refused["data_safe"] is True
    assert error_of(agent.call("no_such_tool"))["code"] == "AGENT_NO_KEY"  # learns no tool name
    assert r.runs.ran == 0
    assert r.listed()[0].last_used_on is None


@pytest.mark.error_code("AGENT_NO_KEY")
def test_a_key_blocked_by_a_failed_write_is_no_key(tmp_path: Path) -> None:
    r = rig(tmp_path, fails=True)
    assert isinstance(r.keys.change(r.key_id, per_hour=5), Blocked)
    assert error_of(r.agent(r.key).call("test_quick"))["code"] == "AGENT_NO_KEY"
    assert r.runs.ran == 0


def test_a_key_revoked_between_two_calls_is_refused_at_the_next(tmp_path: Path) -> None:
    r = rig(tmp_path)
    agent = r.agent(r.key)
    assert data_of(agent.call("test_quick")) == {"n": 1}
    r.keys.revoke(r.key_id)
    assert error_of(agent.call("test_quick"))["code"] == "AGENT_NO_KEY"
    assert r.runs.ran == 1


# --- the key checked again at the dispatch (S1006, BL-0552: S0331's security red team RT-1, its probe P2) ---


def _revoke(r: Rig) -> None:
    r.keys.revoke(r.key_id)


def _block(r: Rig) -> None:
    assert isinstance(r.keys.change(r.key_id, per_hour=5), Blocked)


def _remove(r: Rig) -> None:
    r.keys.revoke(r.key_id)
    r.keys.remove(r.key_id)


@pytest.mark.error_code("AGENT_NO_KEY")
@pytest.mark.parametrize("change", [_revoke, _block, _remove])
def test_a_key_revoked_after_the_routes_check_stops_the_call_before_it_runs(
    tmp_path: Path, change: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must not pass (BL-0552): the route admitted the key; while the server prepares the call (on a worker, before
    the dispatch) the key is revoked, blocked by a failed write, or removed. The dispatch asks the list again and the
    call answers `AGENT_NO_KEY` with nothing run, as switching "Allow AI apps" off at that point answers
    `AGENT_ACCESS_OFF`."""
    r = rig(tmp_path, fails=change is _block)
    agent = r.agent(r.key)
    assert data_of(agent.call("test_quick")) == {"n": 1}  # must pass: admitted
    prepare = McpServer._prepare  # pyright: ignore[reportPrivateUsage]

    def prepared(self: McpServer, *args: Any) -> Any:
        change(r)
        return prepare(self, *args)

    monkeypatch.setattr(McpServer, "_prepare", prepared)
    refused = error_of(agent.call("test_quick"))
    assert (refused["code"], refused["message"]) == ("AGENT_NO_KEY", NO_KEY_MESSAGE)
    assert r.runs.ran == 1


@pytest.mark.error_code("AGENT_ACCESS_OFF")
def test_allow_ai_apps_turned_off_at_the_same_point_is_told_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The neighbour the re-check sits beside: the switch turned off while the server prepares the call."""
    r = rig(tmp_path)
    agent = r.agent(r.key)
    prepare = McpServer._prepare  # pyright: ignore[reportPrivateUsage]

    def prepared(self: McpServer, *args: Any) -> Any:
        r.container.agents = False
        return prepare(self, *args)

    monkeypatch.setattr(McpServer, "_prepare", prepared)
    assert error_of(agent.call("test_quick"))["code"] == "AGENT_ACCESS_OFF"
    assert r.runs.ran == 0


# --- who the caller is (S1006, K1c: design S-K §10; conventions §1 as amended) ---


def test_a_keyed_call_is_the_keys_caller_named_by_the_key_and_never_by_the_apps_claim(tmp_path: Path) -> None:
    """The operation sees the key's id and the name the user chose for it; what the app calls itself is only "last
    seen as". Must not pass: the app's claimed name as the caller's name, or no key id on the caller."""
    r = rig(tmp_path)
    assert data_of(r.agent(r.key, client="Some Other Name").call("test_quick")) == {"n": 1}
    assert r.runs.callers == [Caller("agent", "Tallyfox", None, r.key_id)]
    assert r.listed()[0].last_seen_as == "Some Other Name"


def test_a_renamed_key_is_the_same_caller_under_its_new_name(tmp_path: Path) -> None:
    r = rig(tmp_path)
    agent = r.agent(r.key)
    assert data_of(agent.call("test_quick")) == {"n": 1}
    r.keys.change(r.key_id, name="Ledger helper")
    assert data_of(agent.call("test_quick")) == {"n": 1}
    first, second = r.runs.callers
    assert (first.client, second.client) == ("Tallyfox", "Ledger helper")
    assert first.same(second)


@pytest.mark.error_code("AGENT_ACCESS_OFF")
@pytest.mark.parametrize("keyed", [True, False])
def test_allow_ai_apps_off_is_told_first_with_or_without_a_key(tmp_path: Path, keyed: bool) -> None:
    r = rig(tmp_path, agents=False)
    assert error_of(r.agent(r.key if keyed else None).call("test_quick"))["code"] == "AGENT_ACCESS_OFF"
    assert r.runs.ran == 0


def test_a_keyless_call_is_served_the_public_catalogue_and_ping(tmp_path: Path) -> None:
    r = rig(tmp_path)
    assert r.agent(None).result("tools/list") == r.agent(r.key).result("tools/list")
    assert [t["name"] for t in r.agent(None).result("tools/list")["tools"]] == ["test_quick"]
    assert r.agent(None).result("ping") == {}


def test_a_keyless_initialize_carries_the_keyless_instructions(tmp_path: Path) -> None:
    r = rig(tmp_path)
    keyless = r.agent(None).result("initialize", {"protocolVersion": "2025-11-25"})
    keyed = r.agent(r.key).result("initialize", {"protocolVersion": "2025-11-25"})
    assert keyless["instructions"] == KEYLESS_INSTRUCTIONS
    assert keyed["instructions"] == INSTRUCTIONS
    assert keyless["serverInfo"] == keyed["serverInfo"]
    flat = " ".join(KEYLESS_INSTRUCTIONS.split())
    assert f"{NO_KEY_MESSAGE} {NO_KEY_NEXT}" in flat
    assert "workspaces_current" not in flat  # no tool works keyless: none is named
    assert len(KEYLESS_INSTRUCTIONS.splitlines()) <= 25


# --- last used and "last seen as" ---


def test_a_keyed_call_notes_the_day_and_the_claimed_name_and_the_days_first_writes_them(tmp_path: Path) -> None:
    r = rig(tmp_path)
    day = civil_date(r.clock.at).isoformat()
    assert data_of(r.agent(r.key).call("test_quick")) == {"n": 1}
    (entry,) = r.listed()
    assert (entry.last_used_on, entry.last_seen_as) == (day, "Tallyfox Desktop")
    stored = r.after_writes(2)  # the create's and this day's
    assert (stored.last_used_on, stored.last_seen_as) == (day, "Tallyfox Desktop")
    written = len(r.writes)
    for _ in range(3):  # the same day: in memory only
        assert data_of(r.agent(r.key, client="Other").call("test_quick")) == {"n": 1}
    assert len(r.writes) == written
    assert r.listed()[0].last_seen_as == "Other"
    assert r.stored().last_seen_as == "Tallyfox Desktop"
    r.clock.at += timedelta(days=1)  # the next day's first call writes again, with the name seen since
    assert data_of(r.agent(r.key, client=None).call("test_quick")) == {"n": 1}
    after = civil_date(r.clock.at).isoformat()
    stored = r.after_writes(3)
    # a call that claims no name keeps the one seen before
    assert (stored.last_used_on, stored.last_seen_as) == (after, "Other")
    assert r.key not in (r.folder / KEYS_FILE).read_text(encoding="utf-8")


def test_the_rig_never_reads_the_keys_file_while_a_write_is_under_way(tmp_path: Path) -> None:
    """BL-1522's must-not-pass: a read of the keys file that could meet a replace (refused on Windows with
    `PermissionError`) fails on every platform, so a test that forgets to wait for its write is caught here."""
    r = rig(tmp_path)
    r.writes.append(b"")  # a write that has started and not finished
    with pytest.raises(AssertionError, match="BL-1522"):
        r.stored()
    r.finished.append(b"")
    assert r.stored().id == r.key_id


def test_a_keyless_call_notes_no_use(tmp_path: Path) -> None:
    r = rig(tmp_path)
    error_of(r.agent(None).call("test_quick"))
    error_of(r.agent(r.key + "x").call("test_quick"))
    assert r.listed()[0].last_used_on is None
    assert len(r.writes) == 1  # the create only


def test_the_call_never_waits_for_the_uses_write(tmp_path: Path) -> None:
    hold = threading.Event()
    r = rig(tmp_path, hold=hold)
    try:
        assert data_of(r.agent(r.key).call("test_quick")) == {"n": 1}  # answered while the write is held
        assert r.stored().last_used_on is None  # the write waits before it starts: none is under way
    finally:
        hold.set()
    assert r.after_writes(2).last_used_on is not None


def test_a_uses_write_still_waiting_for_its_worker_when_the_answer_is_complete_is_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1001 (the CI run of 2026-12-15 on lane/accounts): the served app's loop runs on after an answer, so a use's
    write that has not yet reached a worker thread when the answer is complete (a loaded machine) is still made. The
    rig once ended each call with `asyncio.run`, which cancels such a task: the write was never made and the day was
    not asked again. Here the write waits, deterministically, until the call has returned."""
    answered = threading.Event()
    waited_out = threading.Event()
    real = mcp_route.run_in_threadpool

    async def late(func: Any, *args: Any) -> Any:
        if getattr(func, "__name__", None) == "save_uses":
            deadline = time.monotonic() + SETTLE_BOUND
            while not answered.is_set():  # the worker's turn comes only after the answer
                if time.monotonic() > deadline:  # a route that waits for the write: fail, never hang (round 1, F1)
                    waited_out.set()
                    break
                await asyncio.sleep(0.01)
        return await real(func, *args)

    monkeypatch.setattr(mcp_route, "run_in_threadpool", late)
    r = rig(tmp_path)
    assert data_of(r.agent(r.key).call("test_quick")) == {"n": 1}
    assert not waited_out.is_set(), "the call waited for the uses' write"
    assert r.stored().last_used_on is None
    answered.set()
    assert r.after_writes(2).last_used_on == civil_date(r.clock.at).isoformat()


def test_a_failed_uses_write_never_fails_the_call_and_changes_nothing(tmp_path: Path) -> None:
    r = rig(tmp_path, fails=True)
    before = (r.folder / KEYS_FILE).read_bytes()
    assert data_of(r.agent(r.key).call("test_quick")) == {"n": 1}
    assert settled(lambda: len(r.writes) == 2)  # the write was tried, and failed
    assert data_of(r.agent(r.key).call("test_quick")) == {"n": 1}  # not blocked, not asked again today
    assert len(r.writes) == 2
    assert (r.folder / KEYS_FILE).read_bytes() == before
    assert r.listed()[0].last_used_on == civil_date(r.clock.at).isoformat()
    assert r.keys.check(r.key) is not None
