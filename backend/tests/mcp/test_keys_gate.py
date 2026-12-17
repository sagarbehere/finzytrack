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
import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final

import pytest
from anyio.from_thread import BlockingPortal, start_blocking_portal
from pydantic import BaseModel

from app.domain.dates import civil_date
from app.mcp.server import INSTRUCTIONS, KEYLESS_INSTRUCTIONS
from app.ops.op import NoInput, query
from app.ops.registry import Registry
from app.platform.adapters.app_files import ReplaceFailedError, replace_app_file
from app.platform.adapters.app_folder import AppFolder
from app.platform.agent_keys import KEYS_FILE, AgentKeys, Blocked, Created, KeyEntry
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

    def quick(self, ctx: Any, inp: NoInput) -> Out:
        self.ran += 1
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
    finished: list[int]
    done: threading.Condition
    loop: BlockingPortal

    def agent(self, key: str | None, client: str | None = "Tallyfox Desktop") -> Agent:
        app = create_app(lambda: self.container, routers=(), ops=self.runs.registry())
        return Agent(app, key=key, client=client, loop=self.loop)

    def wrote(self, n: int) -> bool:
        """Whether the keys file's `n`th write (the create's is the first) has finished, written or failed; waits for
        it. `HANG` bounds a hang, not the work: the write is a few file calls on the rig's loop, which outlives each
        call as the app's does, so a write asked for always runs (S1501)."""
        with self.done:
            return self.done.wait_for(lambda: self.finished[0] >= n, timeout=HANG)

    def listed(self) -> tuple[KeyEntry, ...]:
        state = self.keys.state()
        assert isinstance(state, tuple), state
        return state

    def entry(self) -> dict[str, Any]:
        (entry,) = json.loads((self.folder / KEYS_FILE).read_text(encoding="utf-8"))["keys"]
        return entry


HANG: Final = 60.0
"""Seconds after which a write that has not finished is a hang (a test's failure), never a time the work may take."""


@pytest.fixture
def loop() -> Iterator[BlockingPortal]:
    """An event loop for the test's calls that outlives each call, as the app's loop does (S1501)."""
    with start_blocking_portal() as portal:
        yield portal


def rig(
    tmp_path: Path,
    loop: BlockingPortal,
    *,
    agents: bool = True,
    fails: bool = False,
    hold: threading.Event | None = None,
) -> Rig:
    folder = tmp_path / "local"
    folder.mkdir(mode=0o700)
    clock = Clock(datetime(2026, 12, 14, 18, 0, tzinfo=UTC))
    writes: list[bytes] = []
    finished = [0]
    done = threading.Condition()
    failing = [fails]

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        try:
            if hold is not None and writes:  # the create's write passes; a later one waits for the test
                assert hold.wait(HANG)
            writes.append(data)
            if failing[0] and len(writes) > 1:
                raise ReplaceFailedError(errno.EIO, replaced=False)
            replace_app_file(app, name, data)
        finally:
            with done:
                finished[0] += 1
                done.notify_all()

    keys = AgentKeys.load(AppFolder.of(folder), clock, replace)
    made = keys.create("Tallyfox", "change")
    assert isinstance(made, Created), made
    runs = Runs()
    container = FakeContainer(FixedAccess(Unknown()), agents=agents, keys=keys)
    return Rig(keys, made.key, made.entry.id, runs, container, folder, clock, writes, finished, done, loop)


# --- a valid key, and every way of having none ---


def test_a_call_with_a_key_the_list_admits_runs_its_tool(tmp_path: Path, loop: BlockingPortal) -> None:
    r = rig(tmp_path, loop)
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
def test_a_call_without_a_key_the_list_admits_is_told_so_and_nothing_runs(
    tmp_path: Path, loop: BlockingPortal, given: Any
) -> None:
    r = rig(tmp_path, loop)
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
def test_a_key_blocked_by_a_failed_write_is_no_key(tmp_path: Path, loop: BlockingPortal) -> None:
    r = rig(tmp_path, loop, fails=True)
    assert isinstance(r.keys.change(r.key_id, per_hour=5), Blocked)
    assert error_of(r.agent(r.key).call("test_quick"))["code"] == "AGENT_NO_KEY"
    assert r.runs.ran == 0


def test_a_key_revoked_between_two_calls_is_refused_at_the_next(tmp_path: Path, loop: BlockingPortal) -> None:
    r = rig(tmp_path, loop)
    agent = r.agent(r.key)
    assert data_of(agent.call("test_quick")) == {"n": 1}
    r.keys.revoke(r.key_id)
    assert error_of(agent.call("test_quick"))["code"] == "AGENT_NO_KEY"
    assert r.runs.ran == 1


@pytest.mark.error_code("AGENT_ACCESS_OFF")
@pytest.mark.parametrize("keyed", [True, False])
def test_allow_ai_apps_off_is_told_first_with_or_without_a_key(
    tmp_path: Path, loop: BlockingPortal, keyed: bool
) -> None:
    r = rig(tmp_path, loop, agents=False)
    assert error_of(r.agent(r.key if keyed else None).call("test_quick"))["code"] == "AGENT_ACCESS_OFF"
    assert r.runs.ran == 0


def test_a_keyless_call_is_served_the_public_catalogue_and_ping(tmp_path: Path, loop: BlockingPortal) -> None:
    r = rig(tmp_path, loop)
    assert r.agent(None).result("tools/list") == r.agent(r.key).result("tools/list")
    assert [t["name"] for t in r.agent(None).result("tools/list")["tools"]] == ["test_quick"]
    assert r.agent(None).result("ping") == {}


def test_a_keyless_initialize_carries_the_keyless_instructions(tmp_path: Path, loop: BlockingPortal) -> None:
    r = rig(tmp_path, loop)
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


def test_a_keyed_call_notes_the_day_and_the_claimed_name_and_the_days_first_writes_them(
    tmp_path: Path, loop: BlockingPortal
) -> None:
    r = rig(tmp_path, loop)
    day = civil_date(r.clock.at).isoformat()
    assert data_of(r.agent(r.key).call("test_quick")) == {"n": 1}
    (entry,) = r.listed()
    assert (entry.last_used_on, entry.last_seen_as) == (day, "Tallyfox Desktop")
    assert r.wrote(2)
    assert r.entry()["last_used_on"] == day
    assert r.entry()["last_seen_as"] == "Tallyfox Desktop"
    written = len(r.writes)
    for _ in range(3):  # the same day: in memory only
        assert data_of(r.agent(r.key, client="Other").call("test_quick")) == {"n": 1}
    assert len(r.writes) == written
    assert r.listed()[0].last_seen_as == "Other"
    assert r.entry()["last_seen_as"] == "Tallyfox Desktop"
    r.clock.at += timedelta(days=1)  # the next day's first call writes again, with the name seen since
    assert data_of(r.agent(r.key, client=None).call("test_quick")) == {"n": 1}
    after = civil_date(r.clock.at).isoformat()
    assert r.wrote(3)
    assert r.entry()["last_used_on"] == after
    assert r.entry()["last_seen_as"] == "Other"  # a call that claims no name keeps the one seen before
    assert r.key not in (r.folder / KEYS_FILE).read_text(encoding="utf-8")


def test_a_keyless_call_notes_no_use(tmp_path: Path, loop: BlockingPortal) -> None:
    r = rig(tmp_path, loop)
    error_of(r.agent(None).call("test_quick"))
    error_of(r.agent(r.key + "x").call("test_quick"))
    assert r.listed()[0].last_used_on is None
    assert len(r.writes) == 1  # the create only


def test_the_call_never_waits_for_the_uses_write(tmp_path: Path, loop: BlockingPortal) -> None:
    hold = threading.Event()
    r = rig(tmp_path, loop, hold=hold)
    try:
        assert data_of(r.agent(r.key).call("test_quick")) == {"n": 1}  # answered while the write is held
        assert r.entry()["last_used_on"] is None
    finally:
        hold.set()
    assert r.wrote(2)
    assert r.entry()["last_used_on"] is not None


def test_a_failed_uses_write_never_fails_the_call_and_changes_nothing(tmp_path: Path, loop: BlockingPortal) -> None:
    r = rig(tmp_path, loop, fails=True)
    before = (r.folder / KEYS_FILE).read_bytes()
    assert data_of(r.agent(r.key).call("test_quick")) == {"n": 1}
    assert r.wrote(2)  # the write was tried, and failed
    assert data_of(r.agent(r.key).call("test_quick")) == {"n": 1}  # not blocked, not asked again today
    assert len(r.writes) == 2
    assert (r.folder / KEYS_FILE).read_bytes() == before
    assert r.listed()[0].last_used_on == civil_date(r.clock.at).isoformat()
    assert r.keys.check(r.key) is not None


def test_a_use_whose_write_starts_after_the_answer_is_still_written(
    tmp_path: Path, loop: BlockingPortal, monkeypatch: pytest.MonkeyPatch
) -> None:
    # S1501 (the CI run on 22295f3f): the use's write is a task the call never waits for; one that starts only after the
    # call is answered (its worker picked up late on a loaded machine) is still written, on a loop that lives on
    from app.api import mcp_route

    start = threading.Event()
    real = mcp_route.run_in_threadpool

    async def late(func: Any, *args: Any, **kwargs: Any) -> Any:
        if getattr(func, "__func__", None) is AgentKeys.save_uses:
            while not start.is_set():
                await asyncio.sleep(0.005)
        return await real(func, *args, **kwargs)

    monkeypatch.setattr(mcp_route, "run_in_threadpool", late)
    r = rig(tmp_path, loop)
    assert data_of(r.agent(r.key).call("test_quick")) == {"n": 1}
    assert len(r.writes) == 1  # answered; the use's write not started
    start.set()
    assert r.wrote(2)
    assert r.entry()["last_used_on"] == civil_date(r.clock.at).isoformat()
