"""Helpers other test modules use, moved out of `tests.ledger.test_writer` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from ledger_engine.ledger.core import journal
from ledger_engine.ledger.core.journal import Record, State
from ledger_engine.ledger.writer import (
    Landed,
    NotSaved,
    Outcome,
    Unfinished,
)
from tests.fakes.memfs import MemFS
from tests.ledger.worlds import (
    World,
    journals,
)


def check_told(fs: MemFS, w: World, out: Outcome, *, kept: str | None = None) -> None:
    """The outcome told matches the disk (§6.4, §6.6, §11; INV-22), in the disk now and in every power-loss state of it.
    `kept`: the file whose outside save the save itself put back (it holds those bytes, not pre)."""
    for state in (fs, *fs.power_loss_states()):
        js = journals(state)
        match out:
            case Landed():
                assert set(js) == {State.CLOSED}
            case NotSaved():
                assert State.CLOSED not in js, "not saved, but a closed record"
                for t in w.targets:
                    if t.path == kept:
                        continue
                    if w.share and state.lost_power:  # a share's power loss may drop the undo (worlds.py; S0136)
                        assert state.file(t.path) in (t.pre, t.post), f"{t.path} torn after a share's power loss"
                        continue
                    assert state.file(t.path) == t.pre, f"not saved, but {t.path} is not at pre"
                if not out.open_journal:
                    assert State.OPEN not in js, "an .open journal left behind and not told (writes must pause)"
                if out.unchanged:
                    assert kept is None
            case Unfinished():
                assert len(js) == 1, js
                ((st, data),) = js.items()
                assert st in (State.OPEN, State.CLOSED, State.RESOLVED), st
                assert isinstance(journal.decode(data), Record), "unfinished means a readable journal on disk"
