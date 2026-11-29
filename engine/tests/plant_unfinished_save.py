"""Plant an unfinished save in a test folder (S0184): a test tool, never shipped, run on temp copies only (INV-24).

    engine/.venv/bin/python -m tests.plant_unfinished_save --app-local-data DIR --ledger FILE --key KEY --lineage ID

(from `engine/`). It makes the state a crash leaves right before a save's close (engine-jobs §6.6's `.open` row: every
file at its new bytes, the record still `.open`): the engine's own durable order (`writer.durable_commit`) writes one
line more into `FILE`, its journal and backup in `DIR/local/KEY/`, then the record is renamed back from `.closed` to
`.open`, as `tests/test_recover_ops.py::journalled` does. The next recover-all undoes it: `FILE` gets its old bytes
back. The backend's real-sidecar tests and the acceptance harness (`scripts/acceptance/launcher.py
--plant-unfinished-save`) use it; the sidecar never imports the engine, so they run it as this module. It prints the
record's name and nothing else (no path, no content).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path

from ledger_engine.fs.this_os import for_this_os, pin_placeholder_mode
from ledger_engine.ledger.writer import Change, Commit, Landed, durable_commit

ADDED = b"; a change Finzytrack did not finish saving\n"
SESSION, JOB = "s1", "j7"


def plant(app_local_data: Path, ledger: Path, key: str, lineage: str) -> str:
    pre = ledger.read_bytes()
    journal = app_local_data / "local" / key / "journal"
    backups = app_local_data / "local" / key / "backups"
    journal.mkdir(parents=True, exist_ok=True)
    backups.mkdir(parents=True, exist_ok=True)
    commit = Commit(
        session=SESSION,
        job=JOB,
        workspace_key=key,
        lineage=lineage,
        engine_build="test",
        changes=(Change(str(ledger), hashlib.sha256(pre).hexdigest(), pre + ADDED),),
        journal_dir=str(journal),
        backups_dir=str(backups),
    )
    landed = durable_commit(for_this_os(), commit)
    if not isinstance(landed, Landed):
        msg = f"the planted save did not land: {landed!r}"
        raise SystemExit(msg)
    name = f"{SESSION}-{JOB}"
    os.rename(journal / f"{name}.closed", journal / f"{name}.open")
    return name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="plant_unfinished_save")
    parser.add_argument("--app-local-data", required=True, type=Path)
    parser.add_argument("--ledger", required=True, type=Path)
    parser.add_argument("--key", required=True)
    parser.add_argument("--lineage", required=True)
    args = parser.parse_args(argv)
    pin_placeholder_mode()
    sys.stdout.write(plant(args.app_local_data, args.ledger, args.key, args.lineage) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
