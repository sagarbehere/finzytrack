"""The lots oracles' shared parts (S3000, S3001): the corpus, its vectors, and the mirror the real engine publishes for
one of its ledgers. Used by `test_lots_oracle.py` and `test_units_oracle.py`; a test module never imports another
(S1063)."""

from __future__ import annotations

import json
import shutil
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from app.mirror.files import MirrorUnavailable, pin
from tests.ops.operations_real_engine_support import LINEAGE
from tests.transactions.totals_oracle_support import running

CORPORA = Path(__file__).resolve().parents[3] / "corpora"
VECTORS_DIR = CORPORA / "vectors"
LOTS = VECTORS_DIR / "lots"
VECTORS: dict[str, Any] = json.loads((LOTS / "lots.json").read_text(encoding="utf-8"))["ledgers"]


def workspace(root: Path, ledger: Path, root_file: str) -> Path:
    folder = root / "Books"
    if ledger.is_dir():
        shutil.copytree(ledger, folder)
    else:
        folder.mkdir()
        shutil.copyfile(ledger, folder / root_file)
        for plugin in ledger.parent.glob("*.py"):  # a ledger's local plugin, beside it as in the corpus
            shutil.copyfile(plugin, folder / plugin.name)
    (folder / ".finzytrack").mkdir()
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "{root_file}"}}}}'
    )
    return folder


@contextmanager
def publishing(ledger: Path, root_file: str, tmp_path: Path) -> Generator[str]:
    """The path of the mirror generation the ledger's workspace published, with the real engine."""
    with running(workspace(tmp_path, ledger, root_file), tmp_path) as user:
        key = user.current_workspace().key
        assert key is not None
        ws = user.workspace(key)
        assert ws is not None
        path = pin(ws.mirror_dir)
        assert not isinstance(path, MirrorUnavailable), path
        yield path


def ledger_id(case: tuple[Path, str]) -> str:
    return case[0].relative_to(CORPORA).as_posix()
