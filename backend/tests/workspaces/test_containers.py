"""The open workspace's container and the generation floors (S0204; L1-07, BL-0126; `app.workspaces.containers`).

Spec: ARCHITECTURE.md §2.5 ("Workspace containers: `UserContainer`, at most one open; a closed workspace's container is
released at once, never kept for a quick return"), ADR-0063 (one open workspace), INV-31 (after A→B no container of
A remains), INV-11 (services hang off a container), mirror `publish.md` §3 (the floor: "the highest `N` it has seen in
this session, published … or served", so `ledger_version` never goes back within a session, even after a purge),
§2/§7 (the mirror folder `<app cache>/workspaces/<key>/mirror/`). The record is the product's shell
(`OpenWorkspace`) over its pure table; each rule sits beside the case that must not pass (EP-29).
"""

from __future__ import annotations

import gc
import weakref
from pathlib import Path

import pytest

from app.mirror.files import mirror_dir
from app.platform.engine_jobs.recovery import Report
from app.platform.engine_jobs.scheduler import Done
from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.containers import (
    MAX_FLOOR,
    GenerationFloors,
    SecondWorkspaceContainer,
    WorkspaceContainer,
    WorkspaceSlot,
    same_open,
    stamp_root,
)
from app.workspaces.open_record import (
    CurrentClosed,
    OpenedLedger,
    Stay,
    SwitchStarted,
    SwitchStopped,
    WorkspaceLoaded,
)
from app.workspaces.open_workspace import OpenWorkspace

pytestmark = [pytest.mark.inv("INV-31"), pytest.mark.cap("CAP-DATA-MIRROR")]

A = WorkspaceKey("000000000000000a")
B = WorkspaceKey("000000000000000b")
CLEAN = Done(Report(listed=True))
CACHE = Path("/cache") if Path("/").anchor == "/" else Path("C:/cache")
LEDGER = OpenedLedger("/L/main.beancount", "lin-a")


class Keys:
    def __init__(self, *keys: str) -> None:
        self.keys = set(keys)

    def registered(self, key: str) -> bool:
        return key in self.keys


def record_with_slot() -> tuple[OpenWorkspace, WorkspaceSlot, GenerationFloors]:
    floors = GenerationFloors(Keys(A, B))
    slot = WorkspaceSlot(CACHE, floors)
    return OpenWorkspace(Keys(A, B), (slot,)), slot, floors


def opened(record: OpenWorkspace, key: WorkspaceKey) -> None:
    run = record.begin_recovery()
    assert isinstance(run, int)
    record.finish_recovery(run, CLEAN)
    record.handle(WorkspaceLoaded(key, LEDGER.lineage, LEDGER.root))


def switch_away(record: OpenWorkspace) -> None:
    record.handle(SwitchStarted())
    record.handle(CurrentClosed())


# -- the workspace container's life ------------------------------------------------------------------------------------


@pytest.mark.inv("INV-11")
def test_a_container_exists_exactly_while_its_workspace_is_open() -> None:
    record, slot, _ = record_with_slot()
    assert slot.workspace(A) is None
    opened(record, A)
    held = slot.workspace(A)
    assert isinstance(held, WorkspaceContainer)
    assert held.key == A
    assert held.mirror_dir == mirror_dir(CACHE, A)
    assert held.ledger == LEDGER  # S0205: the open's root and lineage, for the focus check's rebuild
    assert slot.workspace(B) is None  # a container answers for its own key only
    assert record.access(A) == Open(A)
    switch_away(record)
    assert slot.workspace(A) is None


def test_the_container_is_there_when_the_gate_starts_serving() -> None:
    """The slot is told before the record publishes the open, so the gate never serves a workspace without its
    container (the dispatcher, `app.ops.dispatcher`, answers `INTERNAL` for that, never reads)."""
    floors = GenerationFloors(Keys(A))
    slot = WorkspaceSlot(CACHE, floors)
    served: list[object] = []

    class Peek:
        def workspace_opened(self, key: str, ledger: OpenedLedger, /) -> None:
            served.append(slot.workspace(key))

        def workspace_closing(self) -> None: ...

        def workspace_stayed(self) -> None: ...

        def workspace_closed(self) -> None: ...

    record = OpenWorkspace(Keys(A), (slot, Peek()))
    opened(record, A)
    assert isinstance(served[0], WorkspaceContainer)


def test_stay_keeps_the_same_container_and_a_switch_keeps_it_until_the_close() -> None:
    record, slot, _ = record_with_slot()
    opened(record, A)
    held = slot.workspace(A)
    record.handle(SwitchStarted())
    assert slot.workspace(A) is held  # closing: the gate refuses, the container stays until the close
    record.handle(Stay())
    assert slot.workspace(A) is held
    assert held is not None
    assert same_open(slot.workspace, held)


def test_a_b_a_builds_a_new_container_and_the_old_one_is_not_the_same_open() -> None:
    record, slot, _ = record_with_slot()
    opened(record, A)
    first = slot.workspace(A)
    assert first is not None
    switch_away(record)
    record.handle(SwitchStopped())
    opened(record, B)
    assert slot.workspace(A) is None
    assert not same_open(slot.workspace, first)
    switch_away(record)
    record.handle(SwitchStopped())
    opened(record, A)
    second = slot.workspace(A)
    assert second is not None
    assert second is not first
    assert not same_open(slot.workspace, first)
    assert same_open(slot.workspace, second)


def test_after_a_to_b_nothing_holds_a_s_container() -> None:
    """INV-31: "closing releases every per-workspace cache and handle"; ARCHITECTURE §2.5: "released at once, never
    kept for a quick return"."""
    record, slot, _ = record_with_slot()
    opened(record, A)
    held = slot.workspace(A)
    assert held is not None
    gone = weakref.ref(held)
    del held
    switch_away(record)
    record.handle(SwitchStopped())
    opened(record, B)
    gc.collect()
    assert gone() is None


def test_a_second_container_while_one_is_held_is_refused() -> None:
    _, slot, _ = record_with_slot()
    slot.workspace_opened(A, LEDGER)
    held = slot.workspace(A)
    with pytest.raises(SecondWorkspaceContainer):
        slot.workspace_opened(B, LEDGER)
    assert slot.workspace(A) is held
    assert slot.workspace(B) is None


# -- the mirror folder ------------------------------------------------------------------------------------------------


def test_the_mirror_folder_is_under_the_app_cache_by_key() -> None:
    assert mirror_dir(CACHE, A) == str(CACHE / "workspaces" / A / "mirror")


@pytest.mark.parametrize("key", ["", ".", "..", "a/b", "a\\b", "a:b", "a\x00", "x" * 129, "a b", "../../etc"])
def test_a_key_that_is_not_one_plain_folder_name_is_refused(key: str) -> None:
    with pytest.raises(ValueError, match="workspace key"):
        mirror_dir(CACHE, key)


def test_a_relative_cache_folder_is_refused() -> None:
    with pytest.raises(ValueError, match="absolute"):
        mirror_dir("cache", A)


# -- the floors (publish.md §3) ---------------------------------------------------------------------------------------


def test_the_floor_is_the_highest_number_seen_and_never_goes_back() -> None:
    floors = GenerationFloors(Keys(A, B))
    assert floors.floor(A) == 0
    floors.seen(A, 5)
    floors.seen(A, 3)
    floors.seen(B, 2)
    assert (floors.floor(A), floors.floor(B)) == (5, 2)


@pytest.mark.parametrize("number", [0, -1, MAX_FLOOR + 1])
def test_a_number_that_is_not_a_generation_number_is_ignored(number: int) -> None:
    floors = GenerationFloors(Keys(A))
    floors.seen(A, number)
    assert floors.floor(A) == 0


def test_the_floor_survives_a_switch_away_and_back() -> None:
    """A→B→A in one session with A's cache purged between: A's next open still starts above what was served."""
    record, slot, floors = record_with_slot()
    opened(record, A)
    floors.seen(A, 7)
    switch_away(record)
    record.handle(SwitchStopped())
    opened(record, B)
    floors.seen(B, 1)
    assert floors.floor(A) == 7
    assert slot.workspace(A) is None


def test_a_key_no_longer_registered_is_dropped_so_the_floors_stay_bounded() -> None:
    keys = Keys(A, B)
    floors = GenerationFloors(keys)
    floors.seen(A, 4)
    keys.keys.discard(A)  # forgotten
    floors.seen(B, 1)
    assert floors.floor(A) == 0
    assert len(floors._seen) == 1  # pyright: ignore[reportPrivateUsage]


def test_an_open_of_a_key_not_registered_yet_is_kept_until_another_key_changes() -> None:
    """The boot's open of a new folder publishes before its row is written: its number counts."""
    keys = Keys(B)
    floors = GenerationFloors(keys)
    floors.seen(A, 3)
    assert floors.floor(A) == 3
    keys.keys.add(A)
    floors.seen(B, 1)
    assert floors.floor(A) == 3


# -- the focus check's stamp (S0205) ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stamp", "root"),
    [
        ('{"root": "/L/main.beancount", "v": 2}', "/L/main.beancount"),
        ('{"root": 7}', None),
        ('{"root": null}', None),
        ('{"root": ["/L/main.beancount"]}', None),
        ("{}", None),
        ('["/L/main.beancount"]', None),
        ("not json", None),
        ('{"root": 1.5}', None),
    ],
)
def test_a_stamp_names_its_root_only_as_text(stamp: str, root: str | None) -> None:
    """The check compares the stamp's root with the open's before queueing anything (S0205 D10): only a text root
    names one; anything else names none, so nothing is queued from it."""
    assert stamp_root(stamp) == root
