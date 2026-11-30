"""The switcher's list over the app's live state (S0196, BL-0342): the registry's rows, the open-workspace record and
the app's own problem, read once per request (`app.workspaces.listing` judges each row).

A registry this app may not write (S0183's app problem: damaged, newer, unknown fields, unreadable) lists nothing: the
answer is the problem itself, which `GET /api/workspaces` words as `GET /api/boot` does; no folder is looked at, and
no workspace may open then (`OpenWorkspace` refuses every open; S0183's verifier).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from app.boot.core import AppProblem
from app.workspaces.format.registry import Row
from app.workspaces.listing import Listed, listing, reachable
from app.workspaces.open_record import OpenRecord

type Listing = tuple[Listed, ...] | AppProblem


class Rows(Protocol):
    def rows(self) -> tuple[Row, ...]: ...


class Record(Protocol):
    def record(self) -> OpenRecord: ...


@dataclass(frozen=True, slots=True)
class WorkspaceLister:
    """`listing()`: the rows with their statuses, or the app's problem (the module's docstring). Frozen: it holds only
    the registry, the record, the app's problem and the look (INV-10)."""

    registry: Rows
    record: Record
    app_problem: AppProblem | None
    look: Callable[[Row], bool] = reachable

    def listing(self) -> Listing:
        if self.app_problem is not None:
            return self.app_problem
        return listing(self.registry.rows(), self.record.record(), self.look)
