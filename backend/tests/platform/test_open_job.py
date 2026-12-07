"""The open job, the sidecar's side (`app.platform.engine_jobs.opening`; `design/specs/engine-jobs.md` §2's `open`,
§4, §5.1, §5.3, §7, §11; ADR-0059; S0088, BL-0152), over the fake engine port with a real scheduler. Written from the
spec's lines:

- §2: `open` is waited-for (the switch, the boot), runs user code, and Cancel stops it;
- §7: "A moved fingerprint discards the result and runs the job again, at most 3 times in a row; then
  `LEDGER_CHANGING` (§11) with Try again"; "A `.open` journal refuses the job with `WRITES_PAUSED {unfinished_save}`";
- §5.1: each try after the first gets a fresh engine (the last ran user code); §5.3: a waited-for job's engine death
  counts as a stop and ends it `ENGINE_STOPPED` with Try again (only the rebuild after a save is sent uncounted);
- ADR-0059: an encrypted file is refused and named, never read;
- INV-23: the log lines carry counts and names of outcomes, never a path.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from jsonschema import Draft202012Validator

from app.platform.clock import FrozenClock
from app.platform.engine import EngineRefusal, FolderIdentity, OpenDrive
from app.platform.engine_jobs import opening
from app.platform.engine_jobs.opening import (
    MAX_TRIES,
    CacheOnShare,
    CloudOnly,
    EncryptedFile,
    FolderOpen,
    FolderTarget,
    HoldsAppFolder,
    NotLoadable,
    NotOpened,
    NotPrepared,
    Opened,
    OpenTarget,
    Vetoed,
    folder_open_work,
    open_spec,
    submit_folder_open,
    submit_open,
)
from app.platform.engine_jobs.queue import JobSpec
from app.platform.engine_jobs.recovery import NotRecovered
from app.platform.engine_jobs.scheduler import Done, EngineJobs, Failed, JobContext, JobTicket, WorkResult
from app.platform.errors import ErrorCode, WritesPausedDetails, error
from app.platform.observability import Event as LogEvent
from tests.host_paths import host
from tests.platform.fake_job_engine import CRASH, FakeEngine

DEADLINE = 20.0
REPO = Path(__file__).resolve().parents[3]
W1 = "ws-1"
W2 = "ws-2"
MAIN = host("/L/main.bean")
ALD = Path(host("/app"))
LV = "1/sha256:" + "1" * 64
CLOCK = FrozenClock(datetime(2026, 11, 9, 3, 30, tzinfo=UTC))
TZ = "America/Los_Angeles"  # west of UTC: there it is still 8 November
TODAY = "2026-11-08"  # the civil date where the app runs, not UTC's 9 November (INV-07; S0088 round 1, verifier F3)
TARGET = OpenTarget(workspace_key="k2", root=MAIN, lineage="lin2", app_local_data=ALD)
PARAMS: dict[str, object] = {
    "root": MAIN,
    "app_local_data": str(ALD),
    "workspace_key": "k2",
    "lineage": "lin2",
    "floor": 0,
    "today": TODAY,
    "built_at": CLOCK.now().isoformat(),
}
NOTHING: dict[str, object] = {
    "entries": 0,
    "errors": 0,
    "publish": None,
    "number": None,
    "ledger_version": None,
    "removed": 0,
    "remove_failed": 0,
    "refused": None,
    "refusal": None,
    "line": None,
    "drives": [],
}


def loaded(**kw: object) -> dict[str, object]:
    out: dict[str, object] = {**NOTHING, "outcome": "loaded", "entries": 7, "publish": "published", "number": 1}
    return {**out, "ledger_version": LV, **kw}


def outcome(name: str, **kw: object) -> dict[str, object]:
    return {**NOTHING, "outcome": name, **kw}


class Rig:
    def __init__(self, scripted: dict[str, list[object]]) -> None:
        self.engine = FakeEngine(scripted=scripted)
        self.logged: list[tuple[str, dict[str, object]]] = []
        self.jobs = EngineJobs(self.engine, wait_engine_lock=lambda: None, log=self._sink)
        self.engine.spawned = self.jobs.engine_spawned
        self.engine.ended = self.jobs.engine_ended
        boot = self.jobs.start()
        assert isinstance(boot, JobTicket)
        assert boot.wait(DEADLINE) is not None
        self.jobs.workspace_opened(W1)
        # a switch from W1 past its close (§9.1 steps 4-6; BL-0154): only the switch's own jobs start (§3)
        self.jobs.workspace_closed()
        self.jobs.exclusive_began()

    def _sink(self, event: LogEvent, /, **fields: object) -> None:
        self.logged.append((event.name, fields))

    def lines(self) -> list[tuple[str, dict[str, object]]]:
        return [(n, f) for n, f in self.logged if n.startswith("open.")]

    def open(self, target: OpenTarget = TARGET) -> object:
        ticket = submit_open(self.jobs, W2, target, clock=CLOCK)
        assert isinstance(ticket, JobTicket), ticket
        out = ticket.wait(DEADLINE)
        assert out is not None, "the job never ended"
        return out

    def value(self) -> object:
        out = self.open()
        assert isinstance(out, Done), out
        return out.value

    def ops(self) -> list[str]:
        return [op for _, op in self.engine.calls]


@pytest.fixture(autouse=True)
def zone(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The app's machine in a time zone west of UTC (the engine reads no clock: the sidecar sends the civil date)."""
    if sys.platform == "win32":  # the suite already runs there in Los Angeles' zone, set before Python started
        yield  # (`PST8PDT`, tests/conftest.py; Windows has no `time.tzset`), so nothing moves
        return
    monkeypatch.setenv("TZ", TZ)
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def make() -> Iterator[Any]:
    rigs: list[Rig] = []

    def build(scripted: dict[str, list[object]]) -> Rig:
        rigs.append(Rig(scripted))
        return rigs[-1]

    yield build
    for r in rigs:
        r.jobs.close()


def test_the_open_is_waited_for_and_the_switchs_own_job() -> None:
    spec = open_spec(W2)
    assert (spec.kind, spec.workspace, spec.waited_for, spec.confirmed, spec.owner) == (
        "open",
        W2,
        True,
        False,
        "switch",
    )


def test_the_open_sends_the_root_where_to_publish_and_the_civil_date(make: Any) -> None:
    rig = make({"open": [loaded()]})
    rig.value()
    ((_, op, params),) = rig.engine.params
    assert (op, params) == ("open", PARAMS)


def test_the_request_is_what_the_engine_protocol_takes() -> None:
    schema = json.loads((REPO / "contracts" / "engine-protocol.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator({"$ref": "#/$defs/OpenRequest", "$defs": schema["$defs"]})
    request: Any = {"v": 5, "id": 1, "op": "open", "params": PARAMS}
    assert list(validator.iter_errors(request)) == []  # pyright: ignore[reportUnknownMemberType]
    bad: Any = {**request, "params": {**PARAMS, "fingerprint": "{}"}}  # the open finds the ledger set itself
    assert list(validator.iter_errors(bad)) != []  # pyright: ignore[reportUnknownMemberType]


def test_a_loaded_open_is_opened_with_its_published_mirror_and_logs_counts_only(make: Any) -> None:
    rig = make({"open": [loaded(entries=9, errors=2, removed=1)]})
    value = rig.value()
    assert value == Opened(9, 2, 1, "published", 1, LV, removed=1)
    ((name, fields),) = rig.lines()
    assert name == "open.loaded"
    assert {k: v for k, v in fields.items() if k != "job"} == {
        "workspace_key": "k2",
        "entries": 9,
        "errors": 2,
        "tries": 1,
        "published": "published",
        "number": 1,
        "removed": 1,
        "remove_failed": 0,
    }  # nothing of the ledger (INV-23)


def test_a_fresh_generation_is_opened_without_a_load(make: Any) -> None:
    lv4 = "4/sha256:" + "4" * 64
    rig = make({"open": [outcome("fresh", publish="fresh", number=4, ledger_version=lv4)]})
    value = rig.value()
    assert value == Opened(0, 0, 1, "fresh", 4, lv4)


@pytest.mark.parametrize("why", ["inexact", "incomplete", "replaced"])
def test_a_build_not_published_refuses_the_open_with_its_reason(make: Any, why: str) -> None:
    """S0205 (owner, 2026-12-01: "W1: refuse the open (Recommended)"; ADR-0015 amendment): an open whose build could
    not be put in place is refused with its reason, never opened `WARMING`; no try again (the same ledger builds the
    same way); logged with the reason only."""
    rig = make({"open": [loaded(publish=why, number=None, ledger_version=None), loaded()]})
    assert rig.value() == NotPrepared(why)  # type: ignore[arg-type]
    assert rig.ops() == ["open"]
    assert [(n, f["why"]) for n, f in rig.lines()] == [("open.not_loaded", why)]


# -- §7: the tries -----------------------------------------------------------------------------------------------------


def test_a_moved_disk_tries_again_in_a_fresh_engine(make: Any) -> None:
    rig = make({"open": [outcome("moved"), loaded()]})
    assert rig.value() == Opened(7, 0, 2, "published", 1, LV)
    (s1, _, p1), (s2, _, p2) = rig.engine.params
    assert p1 == p2 == PARAMS  # the open finds the ledger set itself each time
    assert s2 != s1  # §5.1: the first try ran user code


def test_a_disk_that_keeps_moving_stops_after_three_tries_with_ledger_changing(make: Any) -> None:
    rig = make({"open": [outcome("moved"), outcome("moved"), outcome("moved"), loaded()]})
    assert MAX_TRIES == 3
    value = rig.value()
    assert isinstance(value, NotOpened)
    assert value.error.code == ErrorCode.LEDGER_CHANGING
    assert rig.ops() == ["open"] * 3
    assert [(n, f["why"]) for n, f in rig.lines()] == [("open.not_loaded", "changing")]


def test_an_unfinished_save_is_writes_paused_and_not_tried_again(make: Any) -> None:
    rig = make({"open": [outcome("paused"), loaded()]})
    value = rig.value()
    assert isinstance(value, NotOpened)
    assert value.error.code == ErrorCode.WRITES_PAUSED
    assert value.error.details == WritesPausedDetails("unfinished_save", None)
    assert rig.ops() == ["open"]
    assert [(n, f["why"]) for n, f in rig.lines()] == [("open.not_loaded", "paused")]


def test_an_encrypted_file_is_refused_and_named_but_never_logged(make: Any) -> None:
    rig = make({"open": [outcome("refused", refused=host("/L/secret.bean.gpg"), refusal="encrypted")]})
    assert rig.value() == EncryptedFile(host("/L/secret.bean.gpg"))
    assert rig.ops() == ["open"]
    ((name, fields),) = rig.lines()
    assert (name, fields["why"]) == ("open.not_loaded", "encrypted")
    assert host("/L/secret.bean.gpg") not in repr(fields)


@pytest.mark.parametrize(
    "bad",
    [
        loaded(publish=None),  # a loaded answer always says what became of it
        loaded(publish="fresh"),  # only a fresh answer is fresh
        outcome("fresh", publish="published", number=1, ledger_version=LV),
        outcome("refused"),  # a refusal names its file
        outcome("refused", refusal="encrypted"),  # and its file
        outcome("refused", refused=host("/L/x.gpg")),  # and why
        loaded(refused=host("/L/x.gpg")),  # only a refusal does
        loaded(refusal="number_failed"),  # only a refusal says why
        outcome("refused", refused=host("/L/x.gpg"), refusal="encrypted", line=3),  # an encrypted file has no line
        outcome("refused", refused=host("/C/cache"), refusal="cache_on_share", line=3),  # nor a cache folder (S0134)
        loaded(line=3),  # only a refusal of the ledger names a line
        loaded(number=None),  # S0088 round 1 (verifier F5): a published generation is named by its number
        loaded(ledger_version=None),  # and by its version
        loaded(number=2),  # whose N is that number (LV is 1/...)
        outcome("fresh", publish="fresh", number=None, ledger_version=None),
        loaded(publish="inexact"),  # a build not published names no generation
        outcome("refused", refused=host("/L/x.gpg"), refusal="encrypted", drives=["best_effort"]),  # S0212: only an
        outcome("paused", drives=["network_share"]),  # open that loaded or found its generation fresh tells
        outcome("moved", drives=["best_effort"]),  # the drives
        {"outcome": "pass"},
    ],
)
def test_an_answer_that_does_not_hold_together_is_internal(make: Any, bad: dict[str, object]) -> None:
    rig = make({"open": [bad]})
    value = rig.value()
    assert isinstance(value, NotOpened)
    assert value.error.code == ErrorCode.INTERNAL
    assert [(n, f["why"]) for n, f in rig.lines()] == [("open.not_loaded", "violation")]


@pytest.mark.parametrize(("why", "line"), [("number_failed", 4), ("beancount_failed", None)])
def test_a_ledger_beancount_cannot_load_is_named_tried_once_and_never_logged(
    make: Any, why: str, line: int | None
) -> None:
    """S0098 (BL-0123): Beancount's own load raised; bean-check fails the same way, so no try again."""
    rig = make({"open": [outcome("refused", refused=host("/L/main.bean"), refusal=why, line=line)]})
    assert rig.value() == NotLoadable(why, host("/L/main.bean"), line)  # type: ignore[arg-type]
    assert rig.ops() == ["open"]
    ((name, fields),) = rig.lines()
    assert (name, fields["why"]) == ("open.not_loaded", why)
    assert host("/L/main.bean") not in repr(fields)


def test_a_cache_folder_on_a_network_share_is_named_tried_once_and_never_logged(make: Any) -> None:
    """S0134 (BL-0298; owner, 2026-11-19: "Ok. Option 1 for Bl-0298."): the engine refused a cache folder on a network
    share before any effect; the same folder refuses the same way, so no try again. The open's screen names the folder
    (`msg:open.cache_on_share`); the log says only why (INV-23)."""
    from app.platform.engine_jobs.text import cache_on_share_text

    rig = make({"open": [outcome("refused", refused=host("/C/cache"), refusal="cache_on_share")]})
    value = rig.value()
    assert value == CacheOnShare(host("/C/cache"))
    assert rig.ops() == ["open"]
    ((name, fields),) = rig.lines()
    assert (name, fields["why"]) == ("open.not_loaded", "cache_on_share")
    assert host("/C/cache") not in repr(fields)
    text = cache_on_share_text(value.folder)
    assert host("/C/cache") in text
    assert "network share" in text
    assert "local disk" in text


def test_S0149_a_ledger_file_windows_could_not_download_is_named_and_never_logged(make: Any) -> None:
    """S0149 (BL-0283): the engine refused a ledger file only in the cloud that Windows could not download; the open's
    value names it (`msg:open.cloud_unavailable`), never as an encrypted file; the log says only why (INV-23)."""
    from app.platform.engine_jobs.text import cloud_unavailable_text

    rig = make({"open": [outcome("refused", refused=host("/L/main.bean"), refusal="cloud_unavailable")]})
    value = rig.value()
    assert value == CloudOnly(host("/L/main.bean"))
    assert not isinstance(value, EncryptedFile)
    ((name, fields),) = rig.lines()
    assert (name, fields["why"]) == ("open.not_loaded", "cloud_unavailable")
    assert host("/L/main.bean") not in repr(fields)
    assert cloud_unavailable_text(value.path) == (
        "Finzytrack cannot open this workspace. main.bean is only in the cloud (OneDrive or another sync app), and "
        "Windows could not download it. Check that you are online and that the sync app is running, then try again. "
        "Your ledger files are not changed."
    )


def test_a_refusal_from_the_engine_is_internal(make: Any) -> None:
    rig = make({"open": [EngineRefusal("engine.internal", "an I/O error")]})
    value = rig.value()
    assert isinstance(value, NotOpened)
    assert value.error.code == ErrorCode.INTERNAL


# -- §5.3: the engine's death -----------------------------------------------------------------------------------------


def test_a_death_of_the_opens_engine_is_engine_stopped_and_counted(make: Any) -> None:
    rig = make({"open": [CRASH]})
    out = rig.open()
    assert isinstance(out, Failed), out
    assert out.error.code == ErrorCode.ENGINE_STOPPED
    assert rig.engine.uncounted == []  # a waited-for read: its engine's death is a stop (§5.3)


def test_every_try_is_sent_counted(make: Any) -> None:
    rig = make({"open": [outcome("moved"), loaded()]})
    rig.value()
    assert rig.engine.uncounted == []


def test_the_open_waits_for_the_switchs_window(make: Any) -> None:
    """§3: a switch's own job starts only in the switch's or the boot's window, never beside the open workspace's
    jobs (INV-31)."""
    rig = make({"open": [loaded()]})
    rig.jobs.exclusive_ended()
    rig.jobs.workspace_opened(W1)
    ticket = submit_open(rig.jobs, W2, TARGET, clock=CLOCK)
    assert isinstance(ticket, JobTicket)
    assert ticket.wait(0.2) is None
    assert rig.ops() == []
    rig.jobs.workspace_closed()
    rig.jobs.exclusive_began()
    assert isinstance(ticket.wait(DEADLINE), Done)


def test_the_floor_is_sent(make: Any) -> None:
    rig = make({"open": [loaded()]})
    rig.open(replace(TARGET, floor=41))
    assert rig.engine.params[0][2]["floor"] == 41


# -- the open of a folder (S0184): identify, the key from its path_key, then the open ---------------------------------

FOLDER = host("/Books/Personal")
CACHE = Path(host("/cache"))
FOLDER_TARGET = FolderTarget(
    folder=FOLDER, root="ledger/main.bean", lineage="lin2", app_local_data=ALD, app_cache=CACHE
)
IDENTITY = {"canonical": host("/Books/Personal"), "key": host("/books/personal")}
IDENTITY_OBJ = FolderIdentity(host("/Books/Personal"), host("/books/personal"))
APP_IDS = [{"canonical": str(ALD), "key": str(ALD)}, {"canonical": str(CACHE), "key": str(CACHE)}]
"""The app's own folders' identities, answered after the folder's (S0184 round 1, RT-F6)."""


def open_folder(rig: Rig, keys: dict[str, str]) -> object:
    ticket = submit_folder_open(rig.jobs, FOLDER_TARGET, lambda k: keys.get(k, "fresh0000000key0"), clock=CLOCK)
    assert isinstance(ticket, JobTicket), ticket
    out = ticket.wait(DEADLINE)
    assert out is not None, "the job never ended"
    return out


def test_a_folder_is_identified_first_and_opened_with_the_key_for_its_path_key(make: Any) -> None:
    rig = make({"identify": [IDENTITY, *APP_IDS], "open": [loaded()]})
    out = open_folder(rig, {host("/books/personal"): "k-known"})
    assert isinstance(out, Done)
    value = out.value
    assert isinstance(value, FolderOpen)
    assert isinstance(value.value, Opened)
    assert value.identity == FolderIdentity(host("/Books/Personal"), host("/books/personal"))
    assert value.key == "k-known"
    assert rig.ops() == ["identify", "identify", "identify", "open"]
    (_, _, identify), (_, _, ald), (_, _, cache), (_, _, opened) = rig.engine.params
    assert identify == {"path": FOLDER}
    assert (ald, cache) == ({"path": str(ALD)}, {"path": str(CACHE)})
    assert opened["workspace_key"] == "k-known"
    assert opened["root"] == str(Path(host("/Books/Personal")).joinpath("ledger", "main.bean"))


def test_the_folder_open_is_the_boots_own_job_with_no_workspace_yet(make: Any) -> None:
    rig = make({"identify": [IDENTITY, *APP_IDS], "open": [loaded()]})
    rig.jobs.exclusive_ended()
    rig.jobs.workspace_opened(W1)
    ticket = submit_folder_open(rig.jobs, FOLDER_TARGET, lambda k: "k", clock=CLOCK)
    assert isinstance(ticket, JobTicket)
    assert ticket.wait(0.2) is None  # §3: only in the boot's (or a switch's) window
    assert rig.ops() == []
    rig.jobs.workspace_closed()
    rig.jobs.exclusive_began()
    assert isinstance(ticket.wait(DEADLINE), Done)


@pytest.mark.parametrize(
    "reply", [EngineRefusal("engine.internal", "no"), {"canonical": "relative", "key": "x"}], ids=["refused", "bad"]
)
def test_an_identify_that_fails_is_not_opened_and_nothing_is_loaded(make: Any, reply: object) -> None:
    rig = make({"identify": [reply], "open": [loaded()]})
    out = open_folder(rig, {})
    assert isinstance(out, Done)
    value = out.value
    assert isinstance(value, FolderOpen)
    assert value.identity is None
    assert value.key is None
    assert isinstance(value.value, NotOpened)
    assert value.value.error.code == ErrorCode.INTERNAL
    assert rig.ops() == ["identify"]
    assert ("open.not_loaded", {"why": "unidentified", "job": 2}) in rig.lines()


def test_an_engine_death_at_identify_ends_the_folder_open_engine_stopped(make: Any) -> None:
    rig = make({"identify": [CRASH], "open": [loaded()]})
    out = open_folder(rig, {})
    assert isinstance(out, Failed)
    assert out.error.code == ErrorCode.ENGINE_STOPPED


def test_the_identify_request_is_what_the_engine_protocol_takes() -> None:
    schema = json.loads((REPO / "contracts" / "engine-protocol.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator({"$ref": "#/$defs/IdentifyRequest", "$defs": schema["$defs"]})
    request: Any = {"v": 5, "id": 1, "op": "identify", "params": {"path": FOLDER}}
    assert validator.is_valid(request)  # pyright: ignore[reportUnknownMemberType]


def test_a_held_boot_window_keeps_other_jobs_out_until_it_is_ended() -> None:
    """§3 (S0184): with the boot's window held, after the boot's recover-all only the boot's own jobs start, until
    the boot ends it; an app-scoped job waits."""
    engine = FakeEngine(scripted={"identify": [IDENTITY, *APP_IDS], "open": [loaded()]})
    jobs = EngineJobs(engine, wait_engine_lock=lambda: None)
    engine.spawned = jobs.engine_spawned
    engine.ended = jobs.engine_ended
    try:
        boot = jobs.start(hold_window=True)
        assert isinstance(boot, JobTicket)
        assert boot.wait(DEADLINE) is not None
        assert jobs.status().queue.exclusive
        other = jobs.submit(
            JobSpec(kind="create", workspace=None, waited_for=True, confirmed=True, owner="user"),
            lambda ctx: WorkResult("created"),
        )
        assert isinstance(other, JobTicket)
        assert other.wait(0.2) is None
        own = submit_folder_open(jobs, FOLDER_TARGET, lambda k: "k", clock=CLOCK)
        assert isinstance(own, JobTicket)
        assert isinstance(own.wait(DEADLINE), Done)
        assert other.wait(0) is None
        jobs.exclusive_ended()
        assert other.wait(DEADLINE) == Done("created")
    finally:
        jobs.close()


def test_R2_F1_a_folder_open_that_ran_the_open_retires_its_engine(make: Any) -> None:
    """§5.1 (S0184 round 2, F1): the engine that ran the folder's `open` loaded the ledger with its plugins (user
    code), so it is retired after the job and never serves the next one."""
    rig = make({"identify": [IDENTITY, *APP_IDS], "open": [loaded()]})
    out = open_folder(rig, {})
    assert isinstance(out, Done)
    assert isinstance(out.value, FolderOpen)
    assert isinstance(out.value.value, Opened)
    (serial, _), *_ = rig.engine.calls
    end, step = time.monotonic() + DEADLINE, threading.Event()
    while (serial, "retire") not in rig.engine.ends and time.monotonic() < end:
        step.wait(0.01)  # the retire follows the job's end (the scheduler's `Finished`, then its engine's end)
    assert (serial, "retire") in rig.engine.ends


@pytest.mark.parametrize(
    ("value", "ran"),
    [
        (FolderOpen(Opened(1, 0, 1, "published"), IDENTITY_OBJ, "k"), True),
        (FolderOpen(Vetoed(NotRecovered(None, None)), IDENTITY_OBJ, "k"), False),
        (FolderOpen(HoldsAppFolder(host("/Books")), IDENTITY_OBJ, None), False),
        (FolderOpen(NotOpened(error(ErrorCode.INTERNAL)), None, None), False),
        (None, False),
    ],
    ids=["opened", "vetoed", "app-folder", "unidentified", "engine-failed"],
)
def test_R2_F1_only_a_folder_open_whose_open_ran_reports_user_code(
    monkeypatch: pytest.MonkeyPatch, value: FolderOpen | None, ran: bool
) -> None:
    """§5.1 (S0184 round 2, F1), both ways: `ran_user_code` is true exactly when the engine's `open` ran; a refusal
    before it (`identify`, the app's folders, the caller's vet) ran no user code, so its engine may serve on."""

    def ran_to(*_a: object, **_k: object) -> FolderOpen | None:
        return value

    monkeypatch.setattr(opening, "run_folder_open", ran_to)
    res = folder_open_work(FOLDER_TARGET, lambda _: "k", CLOCK)(cast("JobContext", None))
    assert res.ran_user_code is ran


def test_R2_F2_an_app_folder_the_engine_cannot_identify_fails_closed(make: Any) -> None:
    """S0176, S0184 round 1 RT-F6 (round 2, F2): when an app folder's identity is unknown the open does not go ahead
    (fail closed): no key is chosen and the engine's `open` is never sent."""
    rig = make({"identify": [IDENTITY, EngineRefusal("engine.internal", "cannot resolve")], "open": [loaded()]})
    out = open_folder(rig, {})
    assert isinstance(out, Done)
    value = out.value
    assert isinstance(value, FolderOpen)
    assert isinstance(value.value, NotOpened)
    assert value.value.error.code == ErrorCode.INTERNAL
    assert value.key is None
    assert rig.ops() == ["identify", "identify"]
    assert ("open.not_loaded", {"why": "unidentified", "job": 2}) in rig.lines()


# -- S0212 (BL-0166): the kinds of drive the open found, for the notice ------------------------------------------------


@pytest.mark.parametrize("drives", [["best_effort"], ["network_share"], ["best_effort", "network_share"]])
def test_S0212_a_loaded_or_fresh_open_carries_the_kinds_of_drive(make: Any, drives: list[str]) -> None:
    lv4 = "4/sha256:" + "4" * 64
    fresh = outcome("fresh", publish="fresh", number=4, ledger_version=lv4, drives=drives)
    rig = make({"open": [loaded(drives=drives)]})
    assert rig.value() == Opened(7, 0, 1, "published", 1, LV, drives=cast("tuple[OpenDrive, ...]", tuple(drives)))
    rig = make({"open": [fresh]})
    assert rig.value() == Opened(0, 0, 1, "fresh", 4, lv4, drives=cast("tuple[OpenDrive, ...]", tuple(drives)))


def test_S0212_a_regular_disk_carries_none(make: Any) -> None:
    rig = make({"open": [loaded()]})
    value = rig.value()
    assert isinstance(value, Opened)
    assert value.drives == ()


def test_S0212_a_moved_then_loaded_open_carries_the_last_tries_drives(make: Any) -> None:
    rig = make({"open": [outcome("moved"), loaded(drives=["network_share"])]})
    value = rig.value()
    assert isinstance(value, Opened)
    assert (value.tries, value.drives) == (2, ("network_share",))


def test_S0212_the_drives_are_never_logged(make: Any) -> None:
    """INV-23 and the open's line as it was: counts only; the kinds decide nothing the log needs."""
    rig = make({"open": [loaded(drives=["best_effort"])]})
    assert isinstance(rig.value(), Opened)
    ((_, fields),) = rig.lines()
    assert "drives" not in fields
    assert "best_effort" not in repr(fields)


# -- S0259 (BL-0423): settling the trail inside the open, after recovery and before the engine's `open` ----------------


class Settles:
    """A settling hook that asks the engine once, as the trail's settler does, and records the key it was given."""

    def __init__(self) -> None:
        self.keys: list[str] = []

    def __call__(self, ctx: JobContext, key: str) -> None:
        self.keys.append(key)
        ctx.call("save_outcome", {"workspace_key": key})


SETTLED = {"record": "closed", "unchanged": None, "path": None, "errno": None}


def test_S0259_the_folder_open_settles_the_trail_with_its_key_before_the_engines_open(make: Any) -> None:
    """INV-32: the boot's and the switch's open runs after recover-all; the settling runs inside it, with the key the
    open runs with, before `open` (that engine has run no user code yet) and after the folder's checks."""
    rig = make({"identify": [IDENTITY, *APP_IDS], "save_outcome": [SETTLED], "open": [loaded()]})
    settle = Settles()
    ticket = submit_folder_open(
        rig.jobs, FOLDER_TARGET, lambda k: {host("/books/personal"): "k-known"}[k], clock=CLOCK, settle=settle
    )
    assert isinstance(ticket, JobTicket)
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Done)
    assert isinstance(out.value, FolderOpen)
    assert isinstance(out.value.value, Opened)
    assert settle.keys == ["k-known"]
    assert rig.ops() == ["identify", "identify", "identify", "save_outcome", "open"]


@pytest.mark.parametrize(
    "scripted",
    [
        pytest.param({"identify": [EngineRefusal("engine.internal", "no")]}, id="unidentified"),
        pytest.param(
            {"identify": [IDENTITY, {"canonical": host("/Books/Personal/app"), "key": host("/books/personal/app")}]},
            id="holds-an-app-folder",
        ),
        pytest.param({"identify": [IDENTITY, *APP_IDS]}, id="vetoed"),
    ],
)
def test_S0259_an_open_refused_before_the_engines_open_settles_nothing(
    make: Any, scripted: dict[str, list[object]]
) -> None:
    rig = make({**scripted, "save_outcome": [SETTLED], "open": [loaded()]})
    settle = Settles()
    ticket = submit_folder_open(
        rig.jobs,
        FOLDER_TARGET,
        lambda _k: "k",
        clock=CLOCK,
        vet=lambda _k: NotRecovered(None, None),
        settle=settle,
    )
    assert isinstance(ticket, JobTicket)
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Done)
    assert settle.keys == []
    assert "save_outcome" not in rig.ops()
    assert "open" not in rig.ops()


def test_S0259_the_open_of_a_known_target_settles_its_trail_before_the_engines_open(make: Any) -> None:
    rig = make({"save_outcome": [SETTLED], "open": [outcome("moved"), loaded()]})
    settle = Settles()
    ticket = submit_open(rig.jobs, W2, TARGET, clock=CLOCK, settle=settle)
    assert isinstance(ticket, JobTicket)
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Done)
    assert isinstance(out.value, Opened)
    assert settle.keys == ["k2"]  # once, before the first try (a moved disk's later tries settle nothing again)
    assert rig.ops() == ["save_outcome", "open", "open"]
