"""`GET /api/w/{ws}/ops/ledger.errors`, the first workspace read (S0204, BL-0126; an operation since S0228:
`app.status.operations`, `app.ops.dispatcher`).

Spec: BL-0126 (the open workspace's reads over its pinned generation, `meta.ledger_version` of that generation, the
read and the answer's encoding off the event loop, `MirrorUnavailable` answered "try again" and never a rebuild, the
floor holder), mirror `publish.md` §3 (the floor), §7 (one pin per request), §8 (`ledger_version`), ADR-0018 (the gate
before anything of the route runs), ADR-0063 decision 1 step 3 (reads end at a switch: a read that finishes after
its open ended is never answered with its data), ADR-0038 (one envelope; `x-ft-type`), INV-09 (ledger text stays
data), INV-23 (no ledger text in the log), INV-28. The mirror is a synthetic one built from the build's DDL
(`tests/mirror/support.py`); the workspace container is the product's (`app.workspaces.containers`). Each refusal sits
beside the case that must not pass (EP-29).
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from fastapi import routing

from app.mirror import reader as reader_module
from app.mirror.files import mirror_dir
from app.mirror.reader import Reader
from app.platform.observability.events import API_INTERNAL_ERROR, MIRROR_READ_UNAVAILABLE
from app.status.operations import MAX_LIMIT, LedgerErrorItem
from app.workspaces import containers as containers_module
from app.workspaces.access import Access, NotOpen, Open, Unknown, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from tests.api.support import FakeContainer, body, client, create_app
from tests.mirror.support import ERRORS, META, make_mirror, starve

pytestmark = [
    pytest.mark.cap("CAP-DATA-MIRROR"),
    pytest.mark.cap("CAP-NOTIFY-SERVER"),
    pytest.mark.inv("INV-28"),
    pytest.mark.op("ledger.errors"),
]

K = WorkspaceKey("000000000000000a")
KB = WorkspaceKey("000000000000000b")
V1 = "1/sha256:" + "1" * 64
V2 = "2/sha256:" + "2" * 64
GEN1 = "gen-1-" + "a" * 16 + ".db"
GEN2 = "gen-2-" + "b" * 16 + ".db"
GEN2_ERRORS = (("/other/main.beancount", 9, "Only in generation two", None, "ValidationError"),)
URL = f"/api/w/{K}/ops/ledger.errors"


class Everyone:
    def registered(self, key: str) -> bool:
        return True


@dataclass
class Gate:
    """The gate's answer, changeable while a request runs (a switch under way)."""

    outcome: Access
    asked: list[str] = field(default_factory=lambda: [])

    def access(self, key: str) -> Access:
        self.asked.append(key)
        return self.outcome


@dataclass
class Rig:
    folder: Path
    floors: GenerationFloors
    gate: Gate
    container: FakeContainer
    pins: list[str]

    def app_client(self) -> Any:
        container = self.container
        return client(create_app(lambda: container), raise_app_exceptions=False)

    def swap(self, name: str) -> None:
        """The engine's swap: a temporary link renamed over `current.db`."""
        (self.folder / "current.db.t.tmp").symlink_to(name)
        (self.folder / "current.db.t.tmp").rename(self.folder / "current.db")


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Rig:
    """A published mirror of K (two generations, `current.db` on the first), K open and served."""
    folder = Path(mirror_dir(tmp_path / "cache", K))
    folder.mkdir(parents=True)
    for name, version, errors in ((GEN1, V1, ERRORS), (GEN2, V2, GEN2_ERRORS)):
        make_mirror(folder / name, meta=[(k, version if k == "ledger_version" else v) for k, v in META], errors=errors)
    (folder / "current.db").symlink_to(GEN1)
    floors = GenerationFloors(Everyone())
    gate = Gate(Open(K))
    container = FakeContainer(gate)  # pyright: ignore[reportArgumentType] (the gate's port, as FixedAccess)
    container.containers[K] = WorkspaceContainer(K, str(folder), floors)
    pins: list[str] = []
    real_pin = containers_module.pin

    def pin(mirror: str) -> Any:
        pins.append(mirror)
        return real_pin(mirror)

    monkeypatch.setattr(containers_module, "pin", pin)
    return Rig(folder, floors, gate, container, pins)


def during_read(monkeypatch: pytest.MonkeyPatch, side: Callable[[], None]) -> None:
    """Runs `side` inside the read, after the pin and its `meta` and before the rows are read (a switch or a publish
    meanwhile). S0230 (T8): the rows are read by `Reader.ledger_errors` from the call's one pinned read."""
    real = Reader.ledger_errors

    def read(self: Reader, limit: int) -> Any:
        side()
        return real(self, limit)

    monkeypatch.setattr(reader_module.Reader, "ledger_errors", read)


# -- the answer -------------------------------------------------------------------------------------------------------


def test_the_first_errors_in_load_order_with_the_total_and_the_generations_version(rig: Rig) -> None:
    r = rig.app_client().get(URL, params={"limit": 2})
    assert r.status_code == 200, r.text
    answer = body(r)
    data = answer["data"]
    assert data["total"] == 3
    assert [e["id"] for e in data["errors"]] == [1, 2]
    first = data["errors"][0]
    assert set(first) == {"id", "source_file", "line_number", "message", "error_type"}  # no entry_json
    assert first == {
        "id": 1,
        "source_file": ERRORS[0][0],
        "line_number": ERRORS[0][1],
        "message": ERRORS[0][2],
        "error_type": ERRORS[0][4],
    }
    assert data["errors"][1]["message"] == "Unbalanced <b>transaction</b>"  # data, never markup (INV-09)
    assert data["errors"][1]["line_number"] is None
    assert answer["meta"]["workspace_id"] == K
    assert answer["meta"]["ledger_version"] == V1
    assert answer["meta"]["config_version"] is None
    assert rig.pins == [str(rig.folder)]  # one pin per request


def test_the_default_limit_answers_every_error_up_to_it(rig: Rig) -> None:
    data = body(rig.app_client().get(URL))["data"]
    assert data["total"] == 3
    assert len(data["errors"]) == 3
    assert data["errors"][2]["source_file"] is None


def test_the_next_request_pins_again_and_reads_the_new_generation(rig: Rig) -> None:
    c = rig.app_client()
    assert body(c.get(URL))["meta"]["ledger_version"] == V1
    rig.swap(GEN2)
    answer = body(c.get(URL))
    assert answer["meta"]["ledger_version"] == V2
    assert [e["message"] for e in answer["data"]["errors"]] == ["Only in generation two"]


def test_a_publish_during_the_read_changes_neither_the_rows_nor_the_version(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """publish.md §7: one pin per request, so its data and its `ledger_version` come from one generation."""
    during_read(monkeypatch, lambda: rig.swap(GEN2))
    answer = body(rig.app_client().get(URL))
    assert answer["meta"]["ledger_version"] == V1
    assert answer["data"]["total"] == 3


def test_a_served_generation_raises_the_floor_and_never_lowers_it(rig: Rig) -> None:
    c = rig.app_client()
    rig.swap(GEN2)
    c.get(URL)
    assert rig.floors.floor(K) == 2
    rig.swap(GEN1)
    c.get(URL)
    assert rig.floors.floor(K) == 2


# -- the limit --------------------------------------------------------------------------------------------------------


@pytest.mark.error_code("VALIDATION_FAILED")
@pytest.mark.parametrize("limit", ["0", "-1", str(MAX_LIMIT + 1), "x", "1.5", "", "1e3", "2**64"])
def test_a_limit_outside_one_to_the_cap_is_refused_before_anything_is_read(rig: Rig, limit: str) -> None:
    r = rig.app_client().get(URL, params={"limit": limit})
    assert r.status_code == 422
    assert body(r)["error"]["code"] == "VALIDATION_FAILED"
    assert rig.pins == []


def test_an_unknown_parameter_is_refused_before_anything_is_read(rig: Rig) -> None:
    """S0228 (verifier V3): the operation's input forbids extra fields; the hand-written route ignored one."""
    r = rig.app_client().get(URL, params={"limt": 5})
    assert (r.status_code, body(r)["error"]["code"]) == (422, "VALIDATION_FAILED")
    assert rig.pins == []


def test_the_cap_itself_is_accepted(rig: Rig) -> None:
    assert rig.app_client().get(URL, params={"limit": MAX_LIMIT}).status_code == 200


# -- the gate, before anything is read --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("outcome", "status", "code"),
    [
        (Unknown(), 404, "WORKSPACE_UNKNOWN"),
        (NotOpen(KB, switching=False), 409, "WORKSPACE_NOT_OPEN"),
        (NotOpen(None, switching=True), 409, "WORKSPACE_NOT_OPEN"),
        (Open(KB), 500, "INTERNAL"),  # the gate answered for another key: fail closed
    ],
)
def test_a_workspace_the_gate_does_not_serve_is_refused_before_any_pin(
    rig: Rig, outcome: Access, status: int, code: str
) -> None:
    rig.gate.outcome = outcome
    r = rig.app_client().get(URL)
    assert r.status_code == status
    answer = body(r)
    assert answer["error"]["code"] == code
    assert answer["meta"]["ledger_version"] is None
    assert "data" not in answer
    assert rig.pins == []


def test_a_request_naming_another_workspace_reads_nothing_of_the_open_one(rig: Rig) -> None:
    """ADR-0018: `{ws}` resolves only through the gate; a key the gate refuses never reaches K's container."""
    rig.gate.outcome = NotOpen(K, switching=False)
    r = rig.app_client().get(f"/api/w/{KB}/ops/ledger.errors")
    assert r.status_code == 409
    assert rig.gate.asked == [KB]
    assert rig.pins == []


@pytest.mark.parametrize("ws", ["..", "%2e%2e", "a%2Fb", "000000000000000a%00", "Assets:Bank"])
def test_a_key_that_is_not_a_registered_key_reads_nothing(rig: Rig, ws: str) -> None:
    rig.gate.outcome = Unknown()
    r = rig.app_client().get(f"/api/w/{ws}/ops/ledger.errors")
    assert r.status_code == 404
    assert rig.pins == []


@pytest.mark.error_code("INTERNAL")
def test_an_admitted_workspace_with_no_container_is_internal_and_reads_nothing(rig: Rig) -> None:
    rig.container.containers.clear()
    r = rig.app_client().get(URL)
    assert r.status_code == 500
    assert body(r)["error"]["code"] == "INTERNAL"
    assert rig.pins == []
    [(event, fields)] = rig.container.log.lines
    assert (event, fields["exception_type"]) == (API_INTERNAL_ERROR, "NoWorkspaceContainer")  # refused, not crashed


def test_V1_a_close_between_the_gate_and_the_route_is_the_gates_refusal_not_internal(rig: Rig) -> None:
    """S0204 verifier V1 (Low, a): a switch's close lands after the gate admitted the request and before the route
    takes the container (the record stops serving K, then the slot lets K's container go). The answer is the gate's
    refusal, never INTERNAL ("report a problem", data not safe), and nothing is read."""
    asked: list[str] = []

    @dataclass
    class ClosingGate:
        def access(self, key: str) -> Access:
            asked.append(key)
            if len(asked) == 1:
                rig.container.containers.clear()  # the close, between the admission and the route's body
                return Open(K)
            return NotOpen(None, switching=True)

    rig.container.workspaces = ClosingGate()  # pyright: ignore[reportAttributeAccessIssue]
    r = rig.app_client().get(URL)
    answer = body(r)
    assert (r.status_code, answer["error"]["code"]) == (409, "WORKSPACE_NOT_OPEN"), r.text
    assert answer["error"]["details"] == {"open_workspace": None, "switching": True}
    assert rig.pins == []
    assert rig.container.log.lines == []  # no internal error logged


# -- a read that ends after its open ended (ADR-0063 decision 1 step 3) ------------------------------------------------


@pytest.mark.parametrize("now", [NotOpen(None, switching=True), NotOpen(KB, switching=False), Unknown()])
def test_a_read_that_ends_after_a_switch_left_the_workspace_answers_the_gates_refusal(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, now: Access
) -> None:
    def switch() -> None:
        rig.gate.outcome = now

    during_read(monkeypatch, switch)
    r = rig.app_client().get(URL)
    answer = body(r)
    assert r.status_code in (404, 409), r.text
    assert "data" not in answer
    assert answer["meta"]["ledger_version"] is None
    assert ERRORS[0][2] not in r.text


@pytest.mark.error_code("MIRROR_UNAVAILABLE")
def test_a_read_of_an_earlier_open_of_the_same_workspace_is_not_answered_with_its_data(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A→B→A while the read ran: A is served again, by a new open (a new container); the read of the first open is
    `MIRROR_UNAVAILABLE {busy}`, try again, never answered as the second open's."""

    def reopen() -> None:
        rig.container.containers[K] = WorkspaceContainer(K, str(rig.folder), rig.floors)

    during_read(monkeypatch, reopen)
    r = rig.app_client().get(URL)
    assert r.status_code == 503
    answer = body(r)
    assert answer["error"]["code"] == "MIRROR_UNAVAILABLE"
    assert answer["error"]["details"] == {"reason": "busy"}
    assert answer["error"]["retryable"] is True
    assert answer["meta"]["ledger_version"] is None
    assert "data" not in answer


def test_a_read_of_the_same_open_after_stay_is_answered(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """Stay keeps the same open (the same container): a read across a switch begun and stayed is answered."""
    during_read(monkeypatch, lambda: None)
    assert rig.app_client().get(URL).status_code == 200


# -- MIRROR_UNAVAILABLE: try again, never a rebuild -------------------------------------------------------------------


def unavailable(rig: Rig) -> tuple[int, dict[str, Any]]:
    r = rig.app_client().get(URL)
    return r.status_code, body(r)


def logged_reasons(rig: Rig) -> list[object]:
    return [f["reason"] for e, f in rig.container.log.lines if e is MIRROR_READ_UNAVAILABLE]


@pytest.mark.error_code("MIRROR_UNAVAILABLE")
def test_no_published_mirror_is_gone(rig: Rig) -> None:
    (rig.folder / "current.db").unlink()
    status, answer = unavailable(rig)
    assert status == 503
    error = answer["error"]
    assert (error["code"], error["details"], error["retryable"], error["data_safe"]) == (
        "MIRROR_UNAVAILABLE",
        {"reason": "gone"},
        True,
        True,
    )
    assert answer["meta"]["ledger_version"] is None
    assert answer["meta"]["workspace_id"] == K
    assert logged_reasons(rig) == ["not_published"]


def test_a_file_that_is_not_a_mirror_is_gone(rig: Rig) -> None:
    bad = "gen-3-" + "c" * 16 + ".db"
    (rig.folder / bad).write_bytes(b"SQLite format 3\x00" + b"\x01" * 84 + b"Balance failed for 'Assets:Bank'")
    rig.swap(bad)
    status, answer = unavailable(rig)
    assert (status, answer["error"]["details"]) == (503, {"reason": "gone"})
    assert logged_reasons(rig) == ["not_a_mirror"]


def test_a_pinned_generation_removed_before_the_read_is_busy(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """publish.md §7: the cleanup removed the pinned file: "try again" and the next request pins again."""
    during_read(monkeypatch, lambda: (rig.folder / GEN1).unlink())
    status, answer = unavailable(rig)
    assert (status, answer["error"]["details"]) == (503, {"reason": "busy"})
    assert logged_reasons(rig) == ["cannot_open"]


def test_sqlite_out_of_its_heap_is_busy(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    starve(monkeypatch, at="connect")
    status, answer = unavailable(rig)
    assert (status, answer["error"]["details"]) == (503, {"reason": "busy"})
    assert logged_reasons(rig) == ["out_of_memory"]


def test_no_ledger_text_reaches_the_log(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """INV-23: the line names the reason only, never SQLite's text or the path (which can carry ledger text)."""
    bad = "gen-3-" + "c" * 16 + ".db"
    (rig.folder / bad).write_bytes(b"SQLite format 3\x00" + b"\x01" * 84)
    rig.swap(bad)
    unavailable(rig)
    rig.swap(GEN1)
    rig.app_client().get(URL)
    assert rig.container.log.lines
    for _, fields in rig.container.log.lines:
        assert set(fields) == {"reason"}, fields
        assert fields["reason"] in {"cannot_open", "not_a_mirror", "out_of_memory", "not_published"}, fields


# -- off the event loop (EP-25; BL-0126: FastAPI encodes a returned model on the loop) --------------------------------


def test_the_read_and_the_answers_json_run_off_the_event_loop(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    threads: list[str] = []
    loop_thread = threading.current_thread().name  # the in-process client runs the app's loop on this thread
    during_read(monkeypatch, lambda: threads.append(threading.current_thread().name))

    def serialize(*args: Any, **kwargs: Any) -> Any:
        threads.append("serialize_response on " + threading.current_thread().name)
        return None

    monkeypatch.setattr(routing, "serialize_response", serialize)
    r = rig.app_client().get(URL)
    assert r.status_code == 200
    assert threads
    assert all(t != loop_thread and not t.startswith("serialize_response") for t in threads), threads


# -- the contract (ADR-0038; BL-0107's backend half) ------------------------------------------------------------------


def test_the_route_is_declared_a_ledger_read_and_its_ledger_text_carries_its_type(rig: Rig) -> None:
    app = create_app(lambda: rig.container)
    spec = app.openapi()
    op = spec["paths"]["/api/w/{ws}/ops/ledger.errors"]["get"]
    assert (op["x-ft-scope"], op["x-ft-writes"]) == ("ledger", "none")
    schemas = spec["components"]["schemas"]
    item = schemas[LedgerErrorItem.__name__]["properties"]
    assert item["message"]["x-ft-type"] == "UntrustedText"
    assert item["source_file"]["x-ft-type"] == "UntrustedText"
    assert "x-ft-type" not in item["error_type"]
    meta = schemas["Meta"]["properties"]
    assert meta["ledger_version"]["x-ft-type"] == "LedgerVersion"
    assert meta["workspace_id"]["x-ft-type"] == "WorkspaceKey"
    assert sorted(schemas[LedgerErrorItem.__name__]["required"]) == sorted(item)  # every field required


def test_an_app_route_answers_no_ledger_version(rig: Rig) -> None:
    assert body(rig.app_client().get("/health"))["meta"]["ledger_version"] is None
