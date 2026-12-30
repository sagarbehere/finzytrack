"""Helpers other test modules use, moved out of `tests.ledger.test_save_outcome` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from dataclasses import replace

from ledger_engine.kernel.ledger_set import Content, Fingerprint
from ledger_engine.ledger import save as sv
from ledger_engine.ledger.writer import Change, sha256
from tests.fakes.memfs import MemFS
from tests.mirror.fake_store import FakeStore, outside_publish

ALD = "/app"


JD = "/app/local/k1/journal"


A, B = b"a pre\n", b"b pre\n"


FP = Fingerprint("/L/a.bean", (("/L/a.bean", Content(sha256(A))), ("/L/b.bean", Content(sha256(B)))), (), (), ())


CHAIN = (f"{ALD}/local", f"{ALD}/local/k1", JD, f"{ALD}/local/k1/backups")
"""The save's own folders. The app's folder itself is not among them since S0100 (BL-0163 (a); owner, 2026-11-10:
"Sidecar makes it once (Recommended)"): the sidecar makes it and syncs its parent at start (`app.main`)."""


class Job:
    def progress(self, phase: str) -> None: ...
    def gate(self) -> None: ...
    def committed(self) -> None: ...


def save_world(not_durable: str) -> MemFS:
    """The ledger `a.bean`, `b.bean`, and the app folder whose `not_durable` folder exists but was never synced."""
    fs = MemFS()
    fs.outside_mkdirs("/L")
    fs.outside_write("/L/a.bean", A)
    fs.outside_write("/L/b.bean", B)
    outside_publish(fs, FP, "k1")  # the gate's fresh mirror (S0087)
    parent, _, name = not_durable.rpartition("/")
    fs.outside_mkdirs(parent or "/")
    with fs.open_dir(parent or "/") as h:
        h.mkdir(name)  # the earlier engine's mkdir; it died before the folder's sync
    return fs


def app_id(fs: MemFS) -> tuple[int, int]:
    """The app folder's identity in the fake, as the sidecar's start records it (S0102); (0, 0) when it is missing."""
    r = fs.resolve(ALD)
    return r.identity if not r.rest and r.identity is not None else (0, 0)


def two_file_plan(fs: MemFS, **kw: object) -> sv.SavePlan:
    plan = sv.SavePlan(
        session="s1",
        job="j7",
        workspace_key="k1",
        lineage="lin1",
        engine_build="b",
        root="/L/a.bean",
        changes=(Change("/L/a.bean", sha256(A), b"a post\n"), Change("/L/b.bean", sha256(B), b"b post\n")),
        fingerprint=FP,
        app_cache="/cache",
        app_local_data=ALD,
        app_folder=app_id(fs),
    )
    return replace(plan, **kw)


def save_ports(fs: MemFS) -> sv.Ports:
    return sv.Ports(fs, observe=lambda fp: fp, store=FakeStore())


def born_of(fs: MemFS, path: str) -> int:
    with fs.open_dir(path) as h:
        born = h.born()
    assert born is not None
    return born
