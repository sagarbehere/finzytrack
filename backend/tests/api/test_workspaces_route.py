"""`GET /api/workspaces`: the switcher's list (`app.api.workspaces`; S0196, BL-0342).

Spec: ARCHITECTURE §4.2 (`/api/workspaces/…`, app scope: "list"); the S0196 brief: each registered workspace with its
key, name, folder, pinned flag and status (Open now, Available, Unavailable, Blocked; the owner's words on the switch
mock-up, 2026-11-30), the last opened first; a registry this app may not write (S0183's app problem) lists nothing and
answers in the boot's own words; after an internal error the route claims nothing (`INTERNAL`, no data); the list
writes nothing (INV-29: the registry's bytes unchanged). Real objects: the registry holder over the test's own temp
app folder (INV-24), the open-workspace record, the lister (`app.boot.listing.WorkspaceLister`).
"""

from __future__ import annotations

import errno
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.api.boot import boot_router
from app.api.routes import product_routers
from app.api.workspaces import workspaces_router
from app.boot.core import AppConfigInvalid, AppConfigUnreadable, Ended, NewerAppState, assess_app
from app.boot.listing import Listing, WorkspaceLister
from app.platform.adapters.app_folder import AppFolder
from app.platform.clock import FrozenClock
from app.platform.engine_jobs.recovery import Report
from app.platform.engine_jobs.scheduler import Done
from app.workspaces.access import Unknown
from app.workspaces.format.registry import REGISTRY_FILE, WorkspaceKey
from app.workspaces.open_record import WorkspaceLoaded
from app.workspaces.open_workspace import OpenWorkspace
from app.workspaces.registry import RegistryUnreadable, WorkspaceRegistry
from tests.api.support import FakeContainer, FixedAccess, FixedBoot, body, client, create_app
from tests.workspaces.listing_support import LIN_A, LIN_B, blocked_by, journal

pytestmark = pytest.mark.cap("CAP-WS-REGISTRY")

KA = WorkspaceKey("aaaaaaaaaaaaaaaa")
KB = WorkspaceKey("bbbbbbbbbbbbbbbb")
KC = WorkspaceKey("cccccccccccccccc")
AT = "2026-11-29T10:00:00+00:00"


def wire_row(key: str, folder: Path, lineage: str, when: str, **kw: object) -> dict[str, object]:
    return {
        "key": key,
        "folder": str(folder),
        "folder_key": str(folder),
        "lineage_id": lineage,
        "ledger": None,
        "last_opened": when,
        "pinned": False,
        "name": None,
    } | kw


@dataclass
class Rig:
    app: AppFolder
    root: Path
    registry: WorkspaceRegistry = field(init=False)
    record: OpenWorkspace = field(init=False)

    def write(self, wire: object) -> None:
        (self.app.path / REGISTRY_FILE).write_text(json.dumps(wire), encoding="utf-8")

    def load(self) -> None:
        self.registry = WorkspaceRegistry.load(self.app, clock=FrozenClock(datetime(2026, 11, 30, tzinfo=UTC)))
        self.record = OpenWorkspace(self.registry, ())

    def recovered(self, outcome: object = None) -> None:
        run = self.record.begin_recovery()
        assert isinstance(run, int)
        self.record.finish_recovery(run, outcome if outcome is not None else Done(Report(listed=True)))  # type: ignore[arg-type]

    def lister(self) -> WorkspaceLister:
        problem = assess_app(self.registry.state(), str(self.app.path / REGISTRY_FILE))
        return WorkspaceLister(self.registry, self.record, problem)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    return Rig(AppFolder.of(folder), tmp_path)


def answer(listing: Any, **kw: Any) -> Any:
    container = FakeContainer(FixedAccess(Unknown()), listing=listing)
    app = create_app(lambda: container, routers=(workspaces_router(),))
    return client(app, **kw).get("/api/workspaces")


def three(rig: Rig) -> None:
    """A open (its folder there), B there, C's folder missing; B opened last, then C, then A."""
    (rig.root / "Personal").mkdir()
    (rig.root / "Business").mkdir()
    rig.write(
        {
            "format": 1,
            "min_reader": 1,
            "workspaces": [
                wire_row(KA, rig.root / "Personal", LIN_A, "2026-11-27T10:00:00+00:00"),
                wire_row(KB, rig.root / "Business", LIN_B, "2026-11-29T10:00:00+00:00", name="Shop", pinned=True),
                wire_row(KC, rig.root / "Archive", "0192f3a4-5b6c-7d8e-9f00-cccccccccccc", "2026-11-28T10:00:00+00:00"),
            ],
        }
    )
    rig.load()


def test_the_list_has_every_row_last_opened_first_with_its_status_in_the_owners_words(rig: Rig) -> None:
    three(rig)
    rig.recovered()
    rig.record.handle(WorkspaceLoaded(KA, LIN_A, "/L/main.beancount"))
    response = answer(rig.lister())
    assert response.status_code == 200, response.text
    data = body(response)
    assert data["meta"]["workspace_id"] is None  # app-scoped
    assert data["data"] == {
        "workspaces": [
            {
                "key": KB,
                "name": "Shop",
                "path": str(rig.root / "Business"),
                "pinned": True,
                "status": "AVAILABLE",
                "status_text": "Available",
            },
            {
                "key": KC,
                "name": "Archive",
                "path": str(rig.root / "Archive"),
                "pinned": False,
                "status": "UNAVAILABLE",
                "status_text": "Unavailable",
            },
            {
                "key": KA,
                "name": "Personal",
                "path": str(rig.root / "Personal"),
                "pinned": False,
                "status": "OPEN_NOW",
                "status_text": "Open now",
            },
        ],
        "problem": None,
    }


def test_a_row_the_latest_recover_all_blocks_is_blocked(rig: Rig) -> None:
    three(rig)
    rig.recovered(blocked_by(journal(key=KB)))
    rig.record.handle(WorkspaceLoaded(KA, LIN_A, "/L/main.beancount"))
    rows = {r["key"]: r for r in body(answer(rig.lister()))["data"]["workspaces"]}
    assert (rows[KB]["status"], rows[KB]["status_text"]) == ("BLOCKED", "Blocked")
    assert rows[KA]["status"] == "OPEN_NOW"


def test_with_nothing_open_no_row_is_open_now(rig: Rig) -> None:
    three(rig)
    rig.recovered()
    statuses = [r["status"] for r in body(answer(rig.lister()))["data"]["workspaces"]]
    assert statuses == ["AVAILABLE", "UNAVAILABLE", "AVAILABLE"]


def test_an_empty_registry_lists_nothing_and_no_problem(rig: Rig) -> None:
    rig.load()
    assert body(answer(rig.lister()))["data"] == {"workspaces": [], "problem": None}


def boot_words(problem: object) -> Any:
    container = FakeContainer(FixedAccess(Unknown()), boot=FixedBoot(Ended(None, None, None, problem)))  # type: ignore[arg-type]
    app = create_app(lambda: container, routers=(boot_router(),))
    return body(client(app).get("/api/boot"))["data"]["app"]["problem"]


@pytest.mark.parametrize(
    ("kind", "code"),
    [("newer", "NEWER_APP_STATE"), ("damaged", "APP_CONFIG_INVALID"), ("unknown-fields", "APP_CONFIG_INVALID")],
)
def test_a_registry_this_app_may_not_write_lists_nothing_in_the_boots_words(rig: Rig, kind: str, code: str) -> None:
    """S0183: the boot stops in the app's phase; the list answers the same problem, the same words, and no row (even a
    format-1 file with an unknown field, whose keys resolve)."""
    (rig.root / "Personal").mkdir()
    if kind == "newer":
        rig.write({"format": 2, "min_reader": 2, "workspaces": []})
    elif kind == "damaged":
        (rig.app.path / REGISTRY_FILE).write_text("not json {", encoding="utf-8")
    else:
        rig.write(
            {"format": 1, "min_reader": 1, "workspaces": [wire_row(KA, rig.root / "Personal", LIN_A, AT)], "x": 1}
        )
    before = (rig.app.path / REGISTRY_FILE).read_bytes()
    rig.load()
    rig.recovered()
    data = body(answer(rig.lister()))["data"]
    assert data["workspaces"] == []
    assert data["problem"]["code"] == code
    problem = assess_app(rig.registry.state(), str(rig.app.path / REGISTRY_FILE))
    assert data["problem"] == boot_words(problem)
    assert (rig.app.path / REGISTRY_FILE).read_bytes() == before  # INV-17, INV-29


def test_an_unreadable_registry_lists_nothing_in_the_boots_words(rig: Rig) -> None:
    rig.load()
    path = str(rig.app.path / REGISTRY_FILE)
    lister = WorkspaceLister(rig.registry, rig.record, assess_app(RegistryUnreadable(errno.EACCES), path))
    data = body(answer(lister))["data"]
    assert data["workspaces"] == []
    assert data["problem"] == boot_words(AppConfigUnreadable(path, errno.EACCES))


@pytest.mark.parametrize(
    "problem",
    [AppConfigInvalid("/app/workspaces.json", "not-json", None), NewerAppState("/app/workspaces.json", 2, 2)],
)
def test_an_app_problem_is_answered_even_over_readable_rows(rig: Rig, problem: object) -> None:
    """Must not pass: rows listed beside an app problem (no workspace may open then, S0183's verifier)."""
    three(rig)
    rig.recovered()
    data = body(answer(WorkspaceLister(rig.registry, rig.record, problem)))["data"]  # type: ignore[arg-type]
    assert data["workspaces"] == []
    assert data["problem"] == boot_words(problem)


def test_reading_the_list_writes_nothing(rig: Rig) -> None:
    three(rig)
    rig.recovered()
    before = (rig.app.path / REGISTRY_FILE).read_bytes()
    tree = sorted(str(p) for p in rig.root.rglob("*"))
    for _ in range(2):
        assert answer(rig.lister()).status_code == 200
    assert (rig.app.path / REGISTRY_FILE).read_bytes() == before
    assert sorted(str(p) for p in rig.root.rglob("*")) == tree  # no folder made for the missing Archive


class Boom(RuntimeError):
    pass


class Failing:
    def listing(self) -> Listing:
        msg = "/books/Secret went wrong"
        raise Boom(msg)


def test_an_internal_error_claims_nothing() -> None:
    """After an unexpected exception the answer is `INTERNAL` with no data: no partial list, no status it did not
    judge, and not the exception's text (it may name a folder)."""
    response = answer(Failing(), raise_app_exceptions=False)
    assert response.status_code == 500
    data = body(response)
    assert data["error"]["code"] == "INTERNAL"
    assert "data" not in data or data.get("data") is None
    assert "Secret" not in response.text


def test_the_product_serves_the_list_route() -> None:
    paths = {(m, r.path) for router in product_routers() for r in router.routes for m in getattr(r, "methods", ())}  # type: ignore[attr-defined]
    assert ("GET", "/api/workspaces") in paths
