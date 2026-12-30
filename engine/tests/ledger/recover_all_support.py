"""Helpers other test modules use, moved out of `tests.ledger.test_recover_all` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from ledger_engine.ledger.core import journal
from ledger_engine.ledger.core.journal import Record, State
from tests.fakes.memfs import MemFS
from tests.ledger.worlds import JD, NAME


def record_of(fs: MemFS, jd: str = JD) -> Record:
    data = fs.file(f"{jd}/{journal.file_name(NAME, State.OPEN)}")
    assert data is not None
    r = journal.decode(data)
    assert isinstance(r, Record)
    return r
