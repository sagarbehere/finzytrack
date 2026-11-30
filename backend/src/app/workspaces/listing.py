"""The switcher's list: each registered workspace with its status, read-only (S0196, BL-0342; ADR-0018, ADR-0063;
engine-jobs §8.1 "Afterwards", §9.1 step 1; INV-28, INV-29).

`status_of` is the rule, first match wins, in the order the switch itself judges a target:
1. `open_now`: the open-workspace record serves this key (`Serving`; never a closing or shut record: ADR-0018, the
   record is the one place that says which workspace is open);
2. `unavailable`: the folder cannot be looked at now (`reachable` False: the read-only assessment of §9.1 step 1 comes
   first);
3. `blocked`: the latest recover-all the record holds blocks an open of this workspace (`recovery.blocking_for` by
   its key and its lineage as the registry last saw it, with the record's own source rule: a run that never listed or
   failed blocks every row, fail closed);
4. `available`: otherwise. No recover-all ended yet blocks nothing.

The status says what a switch will meet, never what the user may do: the switch decides on its own press.

`reachable` is the only I/O: one `stat` (links followed, as the open's probe follows them) and one `os.access` of the
folder, and of the external ledger's root file when the row names one (`Row.ledger`). It never loads, reads a file,
creates or writes anything (INV-29). A path the system refuses (`OSError`, or `ValueError` for a NUL in a path the
registry held) is not reachable; any other exception is a bug and propagates. **Limit:** a folder on a drive that
does not answer blocks the request's worker thread for as long as the system's `stat` waits (as the open's probe,
S0173). One shell reuses its read in flight when the list is reopened, so one ⌘O loop never stacks them; several
clients or tabs could each hold a stuck worker on such a drive (S0196 round 2, Q2). Nothing is logged here (the rows
hold the user's paths, INV-23).
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from app.platform.engine_jobs.recovery import blocking_for
from app.platform.engine_jobs.scheduler import Outcome
from app.workspaces.format.registry import Registry, Row, recent
from app.workspaces.open_record import OpenRecord, Serving, report_source
from app.workspaces.text import Status


@dataclass(frozen=True, slots=True)
class Listed:
    """A registered workspace and its status now."""

    row: Row
    status: Status


def status_of(row: Row, *, serving: str | None, recovered: Outcome | None, reachable: bool) -> Status:
    """The row's status (the module's docstring). Pure."""
    if serving is not None and row.key == serving:
        return "open_now"
    if not reachable:
        return "unavailable"
    if recovered is not None and blocking_for(
        report_source(recovered), workspace_key=row.key, lineage=row.lineage_id, ledger_keys=()
    ):
        return "blocked"
    return "available"


def listing(rows: Iterable[Row], record: OpenRecord, reachable: Callable[[Row], bool]) -> tuple[Listed, ...]:
    """Every row, the last opened first, with its status; the open workspace's folder is not looked at."""
    serving = record.phase.key if isinstance(record.phase, Serving) else None
    ordered = recent(Registry(1, 1, tuple(rows)))
    return tuple(
        Listed(
            r,
            status_of(
                r,
                serving=serving,
                recovered=record.recovered,
                reachable=r.key == serving or reachable(r),
            ),
        )
        for r in ordered
    )


def _there(path: str, *, folder: bool) -> bool:
    """Whether `path` is a folder this process may list (`folder`), or a file it may read (the external ledger's root
    file), as one `stat` and one `os.access` say."""
    try:
        st = os.stat(path)
        if not (stat.S_ISDIR(st.st_mode) if folder else stat.S_ISREG(st.st_mode)):
            return False
        return os.access(path, os.R_OK | os.X_OK if folder else os.R_OK)
    except (OSError, ValueError):
        return False


def reachable(row: Row) -> bool:
    """Whether the row's folder, and its external ledger's root file when it names one, can be looked at now
    (read-only)."""
    return _there(row.folder, folder=True) and (row.ledger is None or _there(row.ledger, folder=False))
