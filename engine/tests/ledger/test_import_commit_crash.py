"""An import of several files is saved whole or not at all, whatever stops the save, and is never committed twice
(S1538; INV-01, INV-14, INV-32; BL-0014).

The engine's own jobs (open, preview, save, recover-all) over the in-memory disk (`tests/fakes/memfs.py`, with the
ports of `memledger.py`), as `test_write_sequence_model.py` runs them for one-file changes; here with the real producer
and two routed files. The save dies at each of its steps in turn, or meets an I/O error there; then each state a power
loss may leave, too. Nothing is drawn and no clock decides.
"""

from __future__ import annotations

import datetime
import errno
import itertools
from collections.abc import Callable
from typing import Any, Final

import pytest

from ledger_engine.ledger import contract, overlay, publishing
from ledger_engine.ledger import opening as op
from ledger_engine.ledger import preview as pv
from ledger_engine.ledger import recover_all as ra
from ledger_engine.ledger import restore as rs
from ledger_engine.ledger import save as sv
from ledger_engine.ledger.core import import_commit as ic
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.ledger.writer import Change
from tests.fakes.memfs import Crash, MemFS
from tests.ledger import memledger
from tests.ledger.import_commit_support import BANK, CARD, FOOD, H1, H2, draft, request
from tests.mirror.fake_store import FakeStore

pytestmark = [pytest.mark.inv("INV-01"), pytest.mark.inv("INV-14"), pytest.mark.inv("INV-32")]

ROOT: Final = "/L/main.bean"
CARDS: Final = "/L/card.bean"
BEFORE: Final = {
    ROOT: (
        'option "operating_currency" "USD"\ninclude "card.bean"\n'
        f"2024-01-01 open {BANK}\n2024-01-01 open {CARD}\n2024-01-01 open {FOOD}\n"
    ).encode(),
    CARDS: b'2000-01-01 custom "fava-option" "insert-entry" "Liabilities:Card"\n',
}
WHERE: Final = pv.Where("/cache", "k1", "/w", "lin1", "b")
IMPORT: Final = request(draft(H1), draft(H2, account=CARD))


class Job:
    def __init__(self, at_gate: Callable[[], None] = lambda: None) -> None:
        self.gate = at_gate  # called once the save has compared the disk with the plan, before its first write

    def progress(self, phase: str) -> None:
        del phase

    def committed(self) -> None:
        pass


def disk(fs: MemFS) -> dict[str, bytes | None]:
    return {p: fs.file(p) for p in BEFORE}


def opened(fs: MemFS, tag: int = 1) -> MemFS:
    def load(root: str) -> overlay.LoadResult:
        return memledger.load(fs, root, {}, DESKTOP)

    ports = op.Ports(
        load=load,
        observe=lambda s: memledger.observe(fs, s),
        fs=fs,
        store=FakeStore(),
        tag=lambda: f"{tag:016x}",
    )
    day = datetime.date(2026, 11, 15)
    target = publishing.Target("/cache", "k1", "/w", "lin1", 0, day, "2026-11-15T12:00:00Z", 10**18, "b")
    ans = op.run(ports, ROOT, Job(), target)
    assert ans.outcome in ("loaded", "fresh"), ans
    return fs


def world() -> MemFS:
    fs = MemFS()
    for d in ("/L", "/w", "/cache"):
        fs.outside_mkdirs(d)
    for p, data in BEFORE.items():
        fs.outside_write(p, data)
    return opened(fs)


def previewed(fs: MemFS, r: pv.Request = IMPORT, mutator: str = ic.MUTATOR) -> pv.Answer:
    gen = pv.pb.read_published(fs, "/cache", "k1", FakeStore())
    assert gen is not None
    ports = memledger.preview_ports(fs, FakeStore(), lambda _: None)
    return pv.run(ports, ROOT, gen.gen.number, mutator, r, WHERE, Job())


def planned(fs: MemFS, r: ic.Request = IMPORT) -> contract.Prepared:
    ans = previewed(fs, r)
    assert ans.prepared is not None, ans
    return ans.prepared


def save(fs: MemFS, plan: contract.Prepared, name: str, job: Job | None = None) -> Any:
    changes = tuple(Change(f.path, f.pre, f.text.encode()) for f in plan.files)
    identity = fs.resolve("/w").identity
    assert identity is not None
    sp = sv.SavePlan("s1", name, "k1", "lin1", "b", ROOT, changes, plan.fingerprint, "/cache", "/w", identity)
    ports = sv.Ports(fs, lambda fp: memledger.observe(fs, fp.ledger_set), FakeStore())
    return sv.run(sp, ports, job or Job())


def stop_at(fs: MemFS, k: int, stop: Callable[[], BaseException]) -> list[int]:
    steps = itertools.count()
    hit: list[int] = []

    def effect(*_: object) -> None:
        if next(steps) == k:
            hit.append(k)
            raise stop()

    fs.on_effect = effect
    return hit


def recovered(fs: MemFS) -> None:
    fs.on_effect = None
    for j in ra.list_journals(fs, "/w").journals:
        out = rs.recover_journal(fs, j.journal_dir, j.name)
        assert isinstance(out, rs.Resolved), out


def whole_or_nothing(fs: MemFS, post: dict[str, bytes], tag: int) -> bool:
    """After recovery every file is as before the import, or every one as after it; the import can then be committed
    exactly when it is not there. Whether it is there."""
    recovered(fs)
    now = disk(fs)
    assert now in (BEFORE, post), "a part of the import is in the ledger"
    opened(fs, tag)
    again = previewed(fs)
    if now == post:
        assert again.refused is not None, again
        assert again.refused.reason == "import_key_in_ledger"
        return True
    assert again.prepared is not None, again
    assert {f.path: f.text.encode() for f in again.prepared.files} == post
    assert isinstance(save(fs, again.prepared, "again"), sv.Saved)
    assert disk(fs) == post
    return False


def test_an_import_stopped_at_any_step_is_whole_or_not_there_and_never_twice() -> None:
    post = {f.path: f.text.encode() for f in planned(world()).files}
    assert set(post) == set(BEFORE)
    seen = {True: 0, False: 0}
    for stop in (lambda: Crash("planted"), lambda: OSError(errno.ENOSPC, "planted")):
        for k in itertools.count():
            fs = world()
            plan = planned(fs)
            hit = stop_at(fs, k, stop)
            try:
                out = save(fs, plan, "first")
            except (Crash, OSError):
                out = None
            fs.on_effect = None
            losses = [*fs.power_loss_states()]
            saved = isinstance(out, sv.Saved)
            for i, state in enumerate([fs, *losses]):
                there = whole_or_nothing(state, post, 2 + i)
                assert there or not saved, "saved, and not there"
                seen[there] += 1
            if not hit:
                assert saved
                break
    assert seen[True] > 2, seen  # cuts after the last file landed, and the two that were not cut
    assert seen[False] > 50, seen


def test_an_edit_outside_that_adds_the_key_between_preview_and_apply_refuses_the_save() -> None:
    """BL-0014: the state the keys were read from is the state the save writes on."""
    fs = world()
    plan = planned(fs)
    edit = f'2024-02-03 * "by hand"\n  {BANK}  -4.50 USD\n    import-key: "{H1}"\n  {FOOD}\n'.encode()
    fs.outside_write(ROOT, BEFORE[ROOT] + edit)
    edited = disk(fs)
    out = save(fs, plan, "first")
    assert isinstance(out, sv.Refused), out
    assert (out.reason, out.unchanged) == ("ledger_changed", False)
    assert disk(fs) == edited
    opened(fs, 2)
    again = previewed(fs)
    assert again.refused is not None
    assert again.refused.reason == "import_key_in_ledger"


def test_stated_limit_a_key_added_after_the_gate_to_a_file_the_save_does_not_write_is_not_seen() -> None:
    """DS-F3: after its gate the save checks only the files it writes. The same edit to a file it does write is refused;
    every byte of the other program's edit stays in both."""
    for path, saved in ((CARDS, True), (ROOT, False)):
        fs = world()
        plan = planned(fs, request(draft(H1)))
        assert [f.path for f in plan.files] == [ROOT]
        edited = (
            BEFORE[path] + f'2024-02-03 * "by hand"\n  {BANK}  -4.50 USD\n    import-key: "{H1}"\n  {FOOD}\n'.encode()
        )

        def edit(fs: MemFS = fs, path: str = path, edited: bytes = edited) -> None:
            fs.outside_write(path, edited)

        assert isinstance(save(fs, plan, "first", Job(edit)), sv.Saved) == saved
        assert fs.file(path) == edited
        held = b"".join(data or b"" for data in disk(fs).values()).count(H1.encode())
        assert held == (2 if saved else 1)


def test_two_plans_of_one_import_are_saved_once() -> None:
    fs = world()
    first, second = planned(fs), planned(fs)
    assert isinstance(save(fs, first, "one"), sv.Saved)
    once = disk(fs)
    assert isinstance(save(fs, second, "two"), sv.Refused)
    assert disk(fs) == once


def test_a_request_of_another_mutators_shape_is_refused() -> None:
    fs = world()
    asked: list[tuple[pv.Request, str]] = [({"drafts": []}, ic.MUTATOR), (IMPORT, "txn.add"), (IMPORT, "txn.batch")]
    for r, mutator in asked:
        refused = previewed(fs, r, mutator).refused
        assert refused is not None
        assert (refused.step, refused.reason) == ("plan", "bad_request"), mutator
