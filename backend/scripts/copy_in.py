#!/usr/bin/env python3
"""Copy a ledger into a new workspace folder through the product's `copy` job (S0216, BL-0380; engine-jobs §8.2, S0081).

The dev launcher's copy-in (`scripts/dev_launch.py --from-ledger`; ADR-0072 as answered for S0215 F1: "Copy in, keep
ADR-0072 (Recommended)"). usage (cwd = backend/):

    .venv/bin/python -I scripts/copy_in.py --source MAIN.beancount --target NEW_FOLDER \
        --app-local-data DIR --app-cache DIR --engine-venv DIR

No write of its own: every byte of the new folder is written by the engine's `copy` job, which only reads the source
(it writes, locks and syncs nothing there, INV-26), loads the copy in a fresh process to check it loads the same, and
writes `.finzytrack/` last with a new lineage id (`app.workspaces.creation.copy_manifest_files`, ADR-0017). The wiring
is the product's: the app folder made as the sidecar makes it, the app's instance lock taken first (so a sidecar
running on the same app folder refuses this copy, ADR-0062 decision 3), the engine command `app.main.engine_command`
builds, and the scheduler (`EngineJobs`) with the engine lock, as `measure_write.py`'s `wire` does. The new folder is
not registered here: the sidecar the launcher starts next opens it with `--workspace`, and its open records it (S0184).

A v0.3 install (ADR-0062, INV-26): when the source lies under `<root>/data/` and `<root>/config/config.yaml` exists,
v0.3's layout, its write lock `<root>/data/.write.lock` is named in the request, so the engine tries it once, without
waiting and read-only, and refuses while the old app is saving ("Quit the old Finzytrack first"), and refuses a new
folder under that root. Detecting other legacy layouts is M3's (CAP-SETUP-EXISTING). Stated limit (S0216 round 1, F4):
a source reached through a link into a v0.3 install, or a v0.3 config whose `ledger_file` lies outside `data/`, names no
lock; the copy's own re-check of the source (`source_changed`) still applies.

The source's folder is only read (S0216 round 1, F3): a target at, inside or around the source ledger's folder is
refused before anything is started (before the app folder is touched), compared as the launcher compares: the ledger
file's own folder (through a link to the file), links resolved, case ignored, folder identity (a macOS firmlink
spelling). Stated limits: a hard-linked ledger file cannot be told from its other names, so its other folders are not
protected this way; on Linux a sibling whose name differs only in case is refused too (errs on the safe side; the
owner's machine is macOS) (S0216 round 2, F-R2-1, F-R2-4).

stdout: one line, "Copied into <folder>." or the copy job's own text (`copy_text`), or the error's message. Exit status:
0 copied, 2 not copied or refused.
"""

from __future__ import annotations

import argparse
import os
import sys
from importlib.metadata import version
from pathlib import Path

from app.main import DISTRIBUTION, engine_command, parse_args
from app.platform.adapters.app_folder import AppFolder, prepare
from app.platform.adapters.engine_client import EngineClient
from app.platform.adapters.engine_lock import wait_engine_lock
from app.platform.adapters.instance_lock import InstanceLock, take_instance_lock
from app.platform.engine import EngineEnd
from app.platform.engine_jobs import copy_text
from app.platform.engine_jobs.copy import Copied, CopyRequest, NotCopied, submit_copy
from app.platform.engine_jobs.save import NotDone
from app.platform.engine_jobs.scheduler import Done, EngineJobs, Failed, JobTicket
from app.platform.engine_supervision import RestartPolicy
from app.platform.errors import spec_for
from app.workspaces.creation import copy_manifest_files

LEGACY_DATA = "data"
LEGACY_LOCK = ".write.lock"
LEGACY_CONFIG = ("config", "config.yaml")


def legacy_locks(source: Path) -> tuple[str, ...]:
    """The write locks of v0.3 installs that hold `source` (the module's docstring): `<root>/data/.write.lock` for each
    folder `<root>/data` above it whose `<root>/config/config.yaml` is a file. Paths as spelled, never resolved: the
    engine compares them by identity itself."""
    locks: list[str] = []
    for folder in source.parents:
        if folder.name == LEGACY_DATA and folder.parent.joinpath(*LEGACY_CONFIG).is_file():
            locks.append(str(folder / LEGACY_LOCK))
    return tuple(locks)


def _key(path: Path) -> str:
    """Resolved (links, `..`), lower-cased text, as `scripts/oracle/copies.py`'s `_key`."""
    return Path(os.path.realpath(path)).as_posix().rstrip("/").lower()


def _identity(path: Path) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
    except (OSError, ValueError):
        return None
    return st.st_dev, st.st_ino


def _within(path: Path, root: Path) -> bool:
    """`path` is `root` or inside it: by resolved, case-free text, or by folder identity (another spelling of an
    existing folder, such as a macOS firmlink into the data volume). A port of `scripts/oracle/copies.py`'s `within`,
    the launcher's own comparison (the backend's tree does not import `scripts/`; S0216 round 2, F-R2-3)."""
    a, b = _key(path), _key(root)
    if a == b or a.startswith(b + "/"):
        return True
    target = _identity(root)
    resolved = Path(os.path.realpath(path))
    return target is not None and any(_identity(x) == target for x in (resolved, *resolved.parents))


def overlaps_source_folder(source: Path, target: Path) -> bool:
    """Whether `target` is the source ledger's folder, inside it, or contains it. The folder is the ledger FILE's own,
    through any link to the file (S0216 round 2, F-R2-1)."""
    books = Path(os.path.realpath(source)).parent
    return _within(target, books) or _within(books, target)


def error_text(code: str) -> str:
    spec = spec_for(code)
    return f"Not copied: {spec.message} {spec.next_step}".strip() if spec is not None else f"Not copied ({code})."


def outcome_text(value: object) -> tuple[int, str]:
    """(exit status, the line printed) for the copy job's value."""
    match value:
        case Copied(folder=folder):
            return 0, f"Copied into {folder}."
        case NotCopied():
            return 2, copy_text.text(value)
        case NotDone(error=e):
            return 2, error_text(e.code)
        case _:
            return 2, f"Not copied: unexpected answer {value!r}."


def copy_in(source: Path, target: Path, app_local_data: Path, app_cache: Path, engine_venv: Path) -> tuple[int, str]:
    if overlaps_source_folder(source, target):
        return (
            2,
            f"Not copied: {target} is inside (or contains) your ledger's folder, which is only read. "
            "Choose a folder outside it.",
        )
    folder = prepare(app_local_data)
    if not isinstance(folder, AppFolder):
        return 2, f"Not copied: {folder.text}"
    lock = take_instance_lock(folder)
    if not isinstance(lock, InstanceLock):
        return 2, f"Not copied: {lock.text}"
    try:
        args = parse_args(
            ["--app-local-data", str(folder.path), "--app-cache", str(app_cache), "--engine-venv", str(engine_venv)]
        )
        restart = RestartPolicy()
        jobs: EngineJobs | None = None

        def spawned(serial: int) -> None:
            assert jobs is not None  # noqa: S101 (bound before the first spawn)
            jobs.engine_spawned(serial)

        def ended(end: EngineEnd) -> None:
            assert jobs is not None  # noqa: S101 (bound before the first spawn)
            jobs.engine_ended(end)

        client = EngineClient(
            engine_command(args, folder, version(DISTRIBUTION)),  # the sidecar's own bytecode folder
            restart,
            on_engine_spawned=spawned,
            on_engine_ended=ended,
        )
        jobs = EngineJobs(client, wait_engine_lock=lambda: wait_engine_lock(folder), restart=restart)
        try:
            boot = jobs.start()
            if not isinstance(boot, JobTicket) or boot.wait() is None:
                return 2, "Not copied: the ledger engine did not start."
            request = CopyRequest(
                target=str(target),
                source=str(source),
                manifest=copy_manifest_files(str(source)),
                app_local_data=folder.path,
                legacy_locks=legacy_locks(source),
            )
            ticket = submit_copy(jobs, request)
            if isinstance(ticket, Failed):
                return 2, error_text(ticket.error.code)
            out = ticket.wait()  # no time limit: a large ledger takes as long as its load (engine-jobs §5.4)
            if isinstance(out, Done):
                return outcome_text(out.value)
            if isinstance(out, Failed):
                return 2, error_text(out.error.code)
            return 2, "Not copied: the copy gave no answer."
        finally:
            jobs.close()
            client.close()
    finally:
        lock.release()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--source", required=True, help="the ledger's main file")
    ap.add_argument("--target", required=True, help="the new workspace folder (missing, or empty)")
    ap.add_argument("--app-local-data", required=True)
    ap.add_argument("--app-cache", required=True)
    ap.add_argument("--engine-venv", required=True)
    ns = ap.parse_args(argv)
    paths = [Path(os.path.abspath(p)) for p in (ns.source, ns.target, ns.app_local_data, ns.app_cache, ns.engine_venv)]
    status, line = copy_in(*paths)
    sys.stdout.write(line + "\n")
    return status


if __name__ == "__main__":
    sys.exit(main())
