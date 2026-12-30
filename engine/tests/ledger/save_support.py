"""Helpers other test modules use, moved out of `tests.ledger.test_save` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from ledger_engine.fs.this_os import for_this_os
from ledger_engine.kernel.ledger_set import LedgerSet, as_before
from ledger_engine.ledger import overlay
from ledger_engine.ledger import save as sv
from ledger_engine.ledger.policy import DesktopPolicy
from ledger_engine.ledger.writer import Change, sha256
from ledger_engine.mirror import publish as pb
from tests.fs.real_volume import app_identity
from tests.mirror.publish_support import publish_job

MAIN = b'option "operating_currency" "USD"\ninclude "inc.bean"\n2026-01-01 open Assets:Cash\n'


INC = b"2026-01-01 open Expenses:Food\n"


TXN = b'2026-01-02 * "Lunch"\n  Expenses:Food  5 USD\n  Assets:Cash\n'


KEY = "k1"


LINEAGE = "lin1"


class Cancelled(Exception):
    """Stands for the engine ended by a Cancel at its gate (the sidecar never sends `proceed`)."""


@dataclass
class FakeJob:
    events: list[str] = field(default_factory=list[str])
    cancel: bool = False
    on_gate: Callable[[], None] | None = None
    on_progress: Callable[[str], None] | None = None

    def progress(self, phase: sv.Phase) -> None:
        self.events.append(phase)
        if self.on_progress is not None:
            self.on_progress(phase)

    def gate(self) -> None:
        self.events.append("gate")
        if self.on_gate is not None:
            self.on_gate()
        if self.cancel:
            raise Cancelled

    def committed(self) -> None:
        self.events.append("committed")


@dataclass
class Ledger:
    tmp: Path
    root: Path
    main: Path
    inc: Path
    ald: Path
    cache: Path

    def tree(self) -> dict[str, bytes | None]:
        """Every entry under the scratch folder."""
        out: dict[str, bytes | None] = {}
        for folder, dirs, files in os.walk(self.tmp):
            for d in dirs:
                out[os.path.join(folder, d)] = None
            for f in files:
                p = os.path.join(folder, f)
                out[p] = Path(p).read_bytes() if Path(p).is_file() and not Path(p).is_symlink() else None
        return out

    def journal(self) -> Path:
        return self.ald / "local" / KEY / "journal"


@pytest.fixture
def led(tmp_path: Path, host_path_model: None) -> Ledger:  # Windows' path model in any module (conftest)
    del host_path_model
    root = tmp_path / "L"
    root.mkdir()
    (root / "main.bean").write_bytes(MAIN)
    (root / "inc.bean").write_bytes(INC)
    ald = tmp_path / "app"
    (ald / "locks").mkdir(parents=True)
    cache = tmp_path / "cache"
    cache.mkdir()
    led = Ledger(tmp_path, root, root / "main.bean", root / "inc.bean", ald, cache)
    publish_disk(led)
    return led


def publish_disk(led: Ledger) -> pb.Published:
    """The disk as it is now, published as the rebuild publishes it (§6.7; publish.md §4)."""
    out = publish_job(for_this_os(), led.cache, led.main, ledger=ledger_set_of(led.main))
    assert isinstance(out, pb.Published), out
    return out


def ledger_set_of(main: Path) -> LedgerSet:
    loaded = overlay.load(str(main), {}, POLICY)
    assert isinstance(loaded, overlay.Loaded)
    return loaded.fingerprint.ledger_set


POLICY = DesktopPolicy()


def plan_for(led: Ledger, changes: tuple[Change, ...] | None = None, /, **kw: Any) -> sv.SavePlan:
    """The plan a preview would make now (BL-0106; spec §6.1 step 4): its fingerprint is what the preview's load of the
    candidate read, as the disk must hold it before the save (`as_before`); the mirror published from it. A candidate
    the load refuses (the preview would refuse it) gets the disk's own load, so the save's refusals can be tested."""
    changes = changes or (Change(str(led.main), sha256(MAIN), MAIN + TXN),)
    loaded = overlay.load(str(led.main), {c.path: c.post for c in changes}, POLICY)
    if isinstance(loaded, overlay.Loaded):
        fp = as_before(loaded.fingerprint, {c.path: c.pre for c in changes})
    else:
        disk = overlay.load(str(led.main), {}, POLICY)
        assert isinstance(disk, overlay.Loaded)
        fp = disk.fingerprint
    plan = sv.SavePlan(
        session="s1",
        job="j7",
        workspace_key=KEY,
        lineage=LINEAGE,
        engine_build="test build",
        root=str(led.main),
        changes=changes,
        fingerprint=fp,
        app_cache=str(led.cache),
        app_local_data=str(led.ald),
        app_folder=app_identity(led.ald),  # the identity at the start (S0102; on Linux with its birth, BL-0262)
    )
    return replace(plan, **kw)


def ports_for(
    led: Ledger,
    *,
    observe: sv.Observe | None = None,
) -> sv.Ports:
    ports = sv.Ports(for_this_os())
    return ports if observe is None else replace(ports, observe=observe)
