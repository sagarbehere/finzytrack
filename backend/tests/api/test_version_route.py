"""`GET /api/w/{ws}/version`, the focus check (S0205, BL-0215; `app.api.version`, `app.workspaces.containers`).

Spec: ADR-0037 (the focus-time version check; `ledger_version` never back within a session), ADR-0015 (reads keep the
previous generation while a rebuild runs; the version is answered only once a generation fresh against the disk is
found or published), ADR-0054 (freshness is the engine's check), ADR-0018 and ADR-0063 decision 1 step 3 (the gate
before anything; at a switch the check's rebuild ends and its answer is the gate's), engine-jobs §2 (`rebuild`
waited-for after the focus check; "Limit (no usable mirror)": nothing is queued without a stamp of this ledger), §7
(`LEDGER_CHANGING` after 3 tries, `WRITES_PAUSED`, a refusal naming its file and line), §11, publish.md §3 (the floor)
and §8 (`ledger_version`). The owner's picks (2026-12-01): "F2: on focus and ⌘R (Recommended)" (the check is a
waited-for rebuild and the workspace stays ready) and "W1: refuse the open (Recommended)".

The engine is the fake job engine behind a real scheduler (`tests/platform/fake_job_engine.py`); the mirror is a
synthetic one built from the build's DDL (`tests/mirror/support.py`); the workspace container is the product's. Each
refusal sits beside the case that must not pass (EP-29).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from app.api.version import VersionData
from app.mirror.files import mirror_dir
from app.platform.engine import EngineRefusal
from app.platform.engine_jobs.scheduler import EngineJobs, JobTicket
from app.platform.observability.events import API_INTERNAL_ERROR, MIRROR_READ_UNAVAILABLE
from app.workspaces.access import NotOpen, Open, Unknown, WorkspaceKey
from app.workspaces.containers import Checks, GenerationFloors, WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from tests.api.support import FakeContainer, body, client, create_app
from tests.api.test_ledger_errors_route import Everyone, Gate
from tests.host_paths import host
from tests.mirror.support import META, make_mirror
from tests.platform.fake_job_engine import BLOCK, CRASH, FakeEngine
from tests.platform.test_rebuild_job import CLOCK

pytestmark = [pytest.mark.cap("CAP-DATA-EXTERNAL-EDIT"), pytest.mark.inv("INV-28")]

K = WorkspaceKey("000000000000000a")
ROOT = host("/L/main.beancount")
LINEAGE = "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6"
STAMP = json.dumps(
    {"document_files": [], "documents": [], "files": [], "globs": [], "modules": [], "root": ROOT, "v": 2},
    sort_keys=True,
    separators=(",", ":"),
)
V1 = "1/sha256:" + "1" * 64
V4 = "4/sha256:" + "4" * 64
V5 = "5/sha256:" + "5" * 64
GEN1 = "gen-1-" + "a" * 16 + ".db"
URL = f"/api/w/{K}/version"
DEADLINE = 20.0
NOT_PUBLISHED: dict[str, object] = {
    "publish": None,
    "number": None,
    "ledger_version": None,
    "removed": 0,
    "remove_failed": 0,
    "refusal": None,
    "refused": None,
    "line": None,
}


def outcome(kind: str, **kw: object) -> dict[str, object]:
    return {"outcome": kind, "fingerprint": STAMP, "entries": 0, "errors": 0, **NOT_PUBLISHED, **kw}


FRESH = outcome("fresh", publish="fresh", number=4, ledger_version=V4)
PUBLISHED = outcome("loaded", entries=7, publish="published", number=5, ledger_version=V5)
MOVED = outcome("moved")


@dataclass
class Rig:
    folder: Path
    floors: GenerationFloors
    gate: Gate
    container: FakeContainer
    engine: FakeEngine
    jobs: EngineJobs
    app_local_data: Path

    def app_client(self) -> Any:
        container = self.container
        return client(create_app(lambda: container), raise_app_exceptions=False)

    def script(self, *answers: object) -> None:
        self.engine.scripted["rebuild"] = list(answers)

    def rebuilds(self) -> list[dict[str, object]]:
        return [p for _, op, p in self.engine.params if op == "rebuild"]

    def stamp(self, fingerprint: str) -> None:
        """The published generation's stamp replaced (a generation of another ledger, or one that cannot be read)."""
        (self.folder / GEN1).unlink()
        meta = [(k, fingerprint if k == "fingerprint" else V1 if k == "ledger_version" else v) for k, v in META]
        make_mirror(self.folder / GEN1, meta=meta)


def new_container(rig: Rig, *, ledger: OpenedLedger | None = None, checks: Checks | None = None) -> Any:
    return WorkspaceContainer(
        K,
        str(rig.folder),
        rig.floors,
        OpenedLedger(ROOT, LINEAGE) if ledger is None else ledger,
        Checks(rig.jobs, CLOCK, rig.app_local_data) if checks is None else checks,
    )


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    """A published mirror of K (`current.db` on generation 1, stamped with this ledger), K open and served, and the
    engine's scheduler with K open."""
    folder = Path(mirror_dir(tmp_path / "cache", K))
    folder.mkdir(parents=True)
    meta = [(k, STAMP if k == "fingerprint" else V1 if k == "ledger_version" else v) for k, v in META]
    make_mirror(folder / GEN1, meta=meta)
    (folder / "current.db").symlink_to(GEN1)
    engine = FakeEngine()
    jobs = EngineJobs(engine, wait_engine_lock=lambda: None)
    engine.spawned = jobs.engine_spawned
    engine.ended = jobs.engine_ended
    boot = jobs.start()
    assert isinstance(boot, JobTicket)
    assert boot.wait(DEADLINE) is not None
    jobs.workspace_opened(K)
    gate = Gate(Open(K))
    container = FakeContainer(gate)  # pyright: ignore[reportArgumentType] (the gate's port, as FixedAccess)
    r = Rig(folder, GenerationFloors(Everyone()), gate, container, engine, jobs, tmp_path / "local")
    container.containers[K] = new_container(r)
    yield r
    jobs.close()


def called(rig: Rig, op: str) -> None:
    cond = rig.engine._cond  # pyright: ignore[reportPrivateUsage]
    with cond:
        assert cond.wait_for(lambda: any(o == op for _, o in rig.engine.calls), DEADLINE), f"{op} was never called"


def during_check(rig: Rig, side: Any) -> Any:
    """Runs the request on a thread with the engine's rebuild held, calls `side` while it waits, then releases it."""
    rig.script(BLOCK, FRESH)
    out: list[Any] = []
    t = threading.Thread(target=lambda: out.append(rig.app_client().get(URL)))
    t.start()
    called(rig, "rebuild")
    side()
    rig.engine.release("rebuild")
    t.join(DEADLINE)
    assert out, "the request never ended"
    return out[0]


# -- the answer: a version only after the engine's freshness check -----------------------------------------------------


def test_a_fresh_generation_answers_the_version_the_engine_found_and_loads_nothing(rig: Rig) -> None:
    rig.script(FRESH)
    r = rig.app_client().get(URL)
    assert r.status_code == 200, r.text
    answer = body(r)
    assert answer["data"] == {"ledger_version": V4}  # the engine's answer, not the pinned generation's (V1)
    assert answer["meta"]["ledger_version"] == V4
    assert answer["meta"]["workspace_id"] == K
    (sent,) = rig.rebuilds()
    assert sent["root"] == ROOT
    assert sent["fingerprint"] == STAMP  # the pinned generation's own stamp: the engine checks it against the disk
    assert sent["lineage"] == LINEAGE
    assert sent["workspace_key"] == K
    assert sent["app_local_data"] == str(rig.app_local_data)
    assert rig.floors.floor(K) == 4


def test_an_outside_edit_publishes_a_new_generation_and_answers_it(rig: Rig) -> None:
    rig.script(PUBLISHED)
    answer = body(rig.app_client().get(URL))
    assert answer["data"] == {"ledger_version": V5}
    assert answer["meta"]["ledger_version"] == V5
    assert rig.floors.floor(K) == 5


def test_the_check_sends_the_sessions_floor(rig: Rig) -> None:
    """publish.md §3 (S0204 D3): the rebuild's number never goes below one this session has seen for the key."""
    rig.floors.seen(K, 9)
    rig.script(FRESH)
    rig.app_client().get(URL)
    assert rig.rebuilds()[0]["floor"] == 9


def test_two_checks_queue_two_waited_for_rebuilds_and_both_answer(rig: Rig) -> None:
    rig.script(FRESH, FRESH)
    c = rig.app_client()
    assert body(c.get(URL))["data"] == body(c.get(URL))["data"] == {"ledger_version": V4}
    assert len(rig.rebuilds()) == 2


# -- the ends that carry no version ------------------------------------------------------------------------------------


@pytest.mark.error_code("LEDGER_CHANGING")
def test_a_ledger_that_keeps_moving_is_ledger_changing_after_three_tries(rig: Rig) -> None:
    rig.script(MOVED, MOVED, MOVED)
    r = rig.app_client().get(URL)
    assert r.status_code == 503
    answer = body(r)
    assert answer["error"]["code"] == "LEDGER_CHANGING"
    assert answer["error"]["retryable"] is True
    assert answer["meta"]["ledger_version"] is None
    assert len(rig.rebuilds()) == 3


@pytest.mark.error_code("WRITES_PAUSED")
def test_an_unfinished_save_is_writes_paused(rig: Rig) -> None:
    rig.script(outcome("paused"))
    answer = body(rig.app_client().get(URL))
    assert answer["error"]["code"] == "WRITES_PAUSED"
    assert answer["error"]["details"] == {"reason": "unfinished_save", "file": None}
    assert answer["meta"]["ledger_version"] is None


@pytest.mark.error_code("MIRROR_NOT_UPDATED")
@pytest.mark.parametrize(
    ("why", "path", "line", "named"),
    [
        ("number_failed", ROOT, 12, "line 12 of main.beancount"),
        ("beancount_failed", ROOT, None, "main.beancount"),
        ("cache_on_share", host("/net/share"), None, host("/net/share")),
        ("cloud_unavailable", ROOT, None, "main.beancount"),
    ],
)
def test_a_ledger_the_rebuild_refused_is_mirror_not_updated_naming_its_cause(
    rig: Rig, why: str, path: str, line: int | None, named: str
) -> None:
    """S0098 (BL-0215's row): the cause, file and line, never `LEDGER_CHANGING`; the words claim nothing about the
    screens, the ledger or a save."""
    rig.script(outcome("refused", refusal=why, refused=path, line=line))
    r = rig.app_client().get(URL)
    assert r.status_code == 409
    error = body(r)["error"]
    assert error["code"] == "MIRROR_NOT_UPDATED"
    assert error["details"] == {"reason": why, "path": path, "line": line}
    assert named in error["message"]
    assert error["retryable"] is False
    assert body(r)["meta"]["ledger_version"] is None
    assert len(rig.rebuilds()) == 1  # the same ledger fails the same way: no try again


@pytest.mark.parametrize("why", ["inexact", "replaced", "incomplete"])
def test_a_build_not_published_is_mirror_not_updated_with_generic_words(rig: Rig, why: str) -> None:
    rig.script(outcome("loaded", entries=7, publish=why))
    error = body(rig.app_client().get(URL))["error"]
    assert error["code"] == "MIRROR_NOT_UPDATED"
    assert error["details"] == {"reason": "not_prepared", "path": None, "line": None}
    assert error["message"].startswith("Finzytrack could not show the latest version of your ledger.")


@pytest.mark.parametrize(
    "answer",
    [
        EngineRefusal("engine.internal", "an encrypted file"),
        outcome("loaded", publish="published", number=2, ledger_version=V5),  # N disagrees with the version
        outcome("fresh", publish="fresh"),  # a fresh answer that names no generation
    ],
    ids=["refusal", "number_disagrees", "fresh_without_generation"],
)
@pytest.mark.error_code("INTERNAL")
def test_an_engine_refusal_or_an_answer_that_does_not_hold_together_is_internal(rig: Rig, answer: object) -> None:
    rig.script(answer)
    r = rig.app_client().get(URL)
    assert r.status_code == 500
    assert body(r)["error"]["code"] == "INTERNAL"
    assert body(r)["meta"]["ledger_version"] is None
    assert rig.floors.floor(K) == 0


@pytest.mark.error_code("ENGINE_STOPPED")
def test_a_death_of_the_checks_engine_is_engine_stopped(rig: Rig) -> None:
    rig.script(CRASH)
    assert body(rig.app_client().get(URL))["error"]["code"] == "ENGINE_STOPPED"


# -- no usable stamp: nothing is queued (engine-jobs §2 "Limit (no usable mirror)") ------------------------------


@pytest.mark.error_code("MIRROR_UNAVAILABLE")
def test_no_published_mirror_queues_nothing_and_is_gone(rig: Rig) -> None:
    (rig.folder / "current.db").unlink()
    answer = body(rig.app_client().get(URL))
    assert answer["error"]["code"] == "MIRROR_UNAVAILABLE"
    assert answer["error"]["details"] == {"reason": "gone"}
    assert rig.engine.calls == []


@pytest.mark.parametrize(
    "stamp",
    [
        STAMP.replace(json.dumps(ROOT)[1:-1], json.dumps(host("/Other/main.beancount"))[1:-1]),  # another ledger's
        "{}",  # no root
        "not json",
        '{"root": 7}',
        '[{"root": "x"}]',
    ],
    ids=["other_ledger", "no_root", "not_json", "root_not_text", "not_an_object"],
)
def test_a_stamp_that_is_not_this_ledgers_queues_nothing_and_is_gone(rig: Rig, stamp: str) -> None:
    """S0118 round 1 (RT-F1): a rebuild started from anything but a stamp of this ledger would publish a stamp that
    names none of its include patterns; the open's root is compared with the stamp's before anything is queued."""
    rig.stamp(stamp)
    answer = body(rig.app_client().get(URL))
    assert answer["error"]["details"] == {"reason": "gone"}
    assert rig.engine.calls == []
    assert [f for e, f in rig.container.log.lines if e is MIRROR_READ_UNAVAILABLE] == [{"reason": "no_usable_stamp"}]


# -- the gate, before anything ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("now", [Unknown(), NotOpen(None, switching=True), NotOpen(WorkspaceKey("b" * 16), False)])
def test_a_workspace_the_gate_does_not_serve_queues_nothing(rig: Rig, now: Any) -> None:
    rig.gate.outcome = now
    r = rig.app_client().get(URL)
    assert r.status_code in (404, 409)
    assert rig.engine.calls == []


@pytest.mark.parametrize("shape", ["no_lineage", "no_ledger_or_checks"])
def test_a_container_without_the_opens_ledger_is_internal_and_queues_nothing(rig: Rig, shape: str) -> None:
    if shape == "no_lineage":
        rig.container.containers[K] = new_container(rig, ledger=OpenedLedger(ROOT, None))
    else:
        rig.container.containers[K] = WorkspaceContainer(K, str(rig.folder), rig.floors)
    r = rig.app_client().get(URL)
    assert r.status_code == 500
    assert rig.engine.calls == []
    assert [e for e, _ in rig.container.log.lines if e is API_INTERNAL_ERROR]


# -- racing: a switch, A->B->A, reads ----------------------------------------------------------------------------------


@pytest.mark.parametrize("now", [NotOpen(None, switching=True), Unknown()])
def test_a_check_that_ends_after_a_switch_left_the_workspace_answers_the_gates_refusal(rig: Rig, now: Any) -> None:
    def switch() -> None:
        rig.gate.outcome = now

    r = during_check(rig, switch)
    assert r.status_code in (404, 409)
    assert "data" not in body(r) or body(r).get("data") is None
    assert body(r)["meta"]["ledger_version"] is None


@pytest.mark.error_code("MIRROR_UNAVAILABLE")
def test_a_check_of_an_earlier_open_of_the_same_workspace_is_not_answered_as_the_new_one(rig: Rig) -> None:
    """A->B->A while the check waited: each open builds a new container (S0204 D4); the answer is "try again"."""

    def reopen() -> None:
        rig.container.containers[K] = new_container(rig)

    r = during_check(rig, reopen)
    assert body(r)["error"]["code"] == "MIRROR_UNAVAILABLE"
    assert body(r)["error"]["details"] == {"reason": "busy"}
    assert body(r)["meta"]["ledger_version"] is None


def test_a_read_during_the_checks_rebuild_is_served_from_the_published_generation(rig: Rig) -> None:
    """ADR-0015: reads go on while a rebuild runs; the workspace is never sent to WARMING by a check (option F2)."""
    seen: list[Any] = []

    def read() -> None:
        seen.append(rig.app_client().get(f"/api/w/{K}/ledger/errors"))

    r = during_check(rig, read)
    assert r.status_code == 200
    assert seen[0].status_code == 200
    assert body(seen[0])["meta"]["ledger_version"] == V1


def test_the_check_waits_off_the_event_loop(rig: Rig) -> None:
    """EP-25: `/health` answers while a check's rebuild is held."""
    health: list[int] = []
    r = during_check(rig, lambda: health.append(rig.app_client().get("/health").status_code))
    assert health == [200]
    assert r.status_code == 200


# -- the contract ------------------------------------------------------------------------------------------------------


def test_the_route_is_declared_a_ledger_read_and_its_version_carries_its_type(rig: Rig) -> None:
    spec = create_app(lambda: rig.container).openapi()
    op = spec["paths"]["/api/w/{ws}/version"]["get"]
    assert (op["x-ft-scope"], op["x-ft-writes"]) == ("ledger", "none")
    props = spec["components"]["schemas"][VersionData.__name__]["properties"]
    assert props["ledger_version"]["x-ft-type"] == "LedgerVersion"
