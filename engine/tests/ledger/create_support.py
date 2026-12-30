"""Helpers other test modules use, moved out of `tests.ledger.test_create` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import errno
from collections.abc import Callable
from dataclasses import dataclass, field

from ledger_engine.ledger.create import (
    MANIFEST_DIR,
    TARGET,
    CreatePlan,
    LoadResult,
    NewFile,
    Ports,
    run,
)
from tests.fakes.memfs import MemFS

U = "/u"


T = "/u/new"


MAIN = b'option "title" "Books"\n2026-01-01 open Assets:Cash EUR\ninclude "prices/p.beancount"\n'


PRICES = b"2026-01-02 price EUR 1.10 USD\n"


WS_JSON = b'{"format": 1, "min_reader": 1, "lineage_id": "0d4c1f1e-0b8a-4c2e-9a39-5b1f0f6f2a10"}\n'


SETTINGS = b"theme: plain\n"


PLAN = CreatePlan(
    job="j7",
    target=T,
    files=(NewFile("main.beancount", MAIN), NewFile("prices/p.beancount", PRICES)),
    root="main.beancount",
    manifest=(NewFile("workspace.json", WS_JSON), NewFile("rules/r.yaml", SETTINGS)),
)


OURS: dict[str, bytes] = {
    f"{T}/main.beancount": MAIN,
    f"{T}/prices/p.beancount": PRICES,
}


MANIFEST: dict[str, bytes] = {
    f"{T}/{MANIFEST_DIR}/workspace.json": WS_JSON,
    f"{T}/{MANIFEST_DIR}/rules/r.yaml": SETTINGS,
}


@dataclass
class Job:
    """The request's job context: `gate` records the commit point; `at_gate` lets an outside program act there."""

    phases: list[str] = field(default_factory=lambda: [])
    gated: int = 0
    effects_at_gate: int | None = None
    fs: MemFS | None = None
    at_gate: Callable[[], None] | None = None

    def progress(self, phase: str) -> None:
        self.phases.append(phase)

    def gate(self) -> None:
        self.gated += 1
        if self.fs is not None:
            self.effects_at_gate = len(self.fs.effects)
        if self.at_gate is not None:
            self.at_gate()


def good_load(fs: MemFS) -> Callable[[str], LoadResult]:
    """Beancount's load, as far as the check reads it: the files it parsed, which must be the job's, and its errors."""

    def load(root: str) -> LoadResult:
        assert root == f"{T}/main.beancount"
        assert fs.file(root) == MAIN, "the check loads the files in the target, as written"
        return LoadResult(errors=0, parsed=(root, f"{T}/prices/p.beancount"))

    return load


def go(fs: MemFS, job: Job | None = None, *, load: Callable[[str], LoadResult] | None = None, plan: CreatePlan = PLAN):
    job = job or Job()
    job.fs = fs
    return run(plan, Ports(fs, load or good_load(fs)), job), job


def names(fs: MemFS, path: str) -> list[str]:
    """The names in the folder at `path`, or none when there is no folder there."""
    return fs.names_in(path) if any(p == path and v == ("dir",) for p, v in fs.snapshot().items()) else []


def created_whole(fs: MemFS) -> bool:
    return all(fs.file(p) == b for p, b in {**OURS, **MANIFEST}.items())


def check_disk(fs: MemFS) -> None:
    """Every state, crash or not, before or after a power loss: the manifest never over files that are not whole,
    and the manifest itself whole whenever it stands (`NoManifestOverIncompleteFolder`)."""
    if path_exists(fs, T) and MANIFEST_DIR in fs.names_in(T):
        assert created_whole(fs), fs.snapshot()


def path_exists(fs: MemFS, path: str) -> bool:
    return any(p == path for p in fs.snapshot())


CLEANUP_ERRORS = (errno.ENOENT, errno.EACCES, errno.EBUSY, errno.EIO, errno.ENOTEMPTY, errno.EEXIST)
"""The errors the round-4 verifier swept a cleanup's effects with (S0136 round 4)."""


def check_left_holds_the_disk(fs: MemFS, target: str, ours: set[str], left: tuple[str, ...] | None) -> None:
    """`NotCreated.left` as the disk holds it (S0136 round 4, V4-1): every name in it stands on disk (relative to the
    target, `.` the target folder itself), and every name of ours that stands on disk is named, itself or by a name
    named inside it (`_named` shows a folder only when nothing named is inside it). None asks the user to check the
    folder: less, never false, so it holds whatever the disk is."""
    if left is None:
        return
    here = set(fs.snapshot())

    def stands(rel: str) -> bool:
        return (target if rel == TARGET else f"{target}/{rel}") in here

    for rel in left:
        assert stands(rel), (rel, "named left, but not on disk", left)
    for rel in ours:
        if stands(rel):
            named = rel in left or (rel == TARGET and bool(left)) or any(n.startswith(rel + "/") for n in left)
            assert named, (rel, "ours on disk, not named", left)


def cleanup_sweep(effects: tuple[str, ...], start: int) -> list[tuple[int | None, int, bool]]:
    """Every cleanup effect (from `start`), each error, `after` both ways; `ENOTEMPTY` only before the effect (no real
    volume answers it for a removal it carried out); and the cleanup without an error (`None`)."""
    cases: list[tuple[int | None, int, bool]] = [(None, 0, False)]
    for i in range(start, len(effects)):
        for err in CLEANUP_ERRORS:
            for after in (False, True):
                if not (after and err == errno.ENOTEMPTY):
                    cases.append((i, err, after))
    return cases
