"""What an operation's `run` receives (`design/specs/shared-layer.md` §2.1; S0228).

`OpContext` carries the caller, the admitted open workspace's container (`ws`: its reads pin one generation each,
`app.workspaces.containers`) and the few things an operation tells the dispatcher back: the `ledger_version` its answer
came from (`answered`; the envelope carries it, ADR-0038, mirror `publish.md` §8) and, for a joined operation, that its
work has started (`started`, S0205 V1). It is never a FastAPI or MCP object, and one is made per call.

**A read that got nothing** is raised as `ReadUnavailable` (built from the mirror's `MirrorUnavailable` by
`unavailable`): the dispatcher logs its reason (never SQLite's text or a path, INV-23) and answers
`MIRROR_UNAVAILABLE {busy | gone}` after asking the gate again; nothing is rebuilt for it (ADR-0015).

Not here yet (shared-layer §2.1 lists them; each joins with its first operation): `jobs`, `plans`, `clock`, `ids` and
the trail port (the propose and apply path, S-W1, BL-0013).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from app.mirror.files import MirrorUnavailable
from app.ops.op import Caller
from app.workspaces.access import Current as CurrentWorkspace
from app.workspaces.containers import WorkspaceContainer

__all__ = ["CurrentWorkspace", "NoWorkspace", "OpContext", "ReadUnavailable", "unavailable"]

type UnavailableAnswer = Literal["busy", "gone"]


class ReadUnavailable(Exception):
    """A read got nothing to answer: `answer` says whether it may work at once (`busy`) or not before a rebuild
    (`gone`); `reason` is the log's word for why (`MIRROR_READ_UNAVAILABLE`'s enum)."""

    def __init__(self, reason: str, answer: UnavailableAnswer) -> None:
        super().__init__(reason)
        self.reason = reason
        self.answer: UnavailableAnswer = answer


def unavailable(read: MirrorUnavailable) -> ReadUnavailable:
    """The outcome of a mirror read that got nothing (S0204): SQLite out of its shared heap or a pinned file gone may
    work at once; no published mirror, or a file that is not one, will not until a rebuild."""
    match read.reason:
        case "out_of_memory" | "cannot_open":
            return ReadUnavailable(read.reason, "busy")
        case "not_published" | "not_a_mirror":
            return ReadUnavailable(read.reason, "gone")


class NoWorkspace(RuntimeError):
    """An app-scope operation asked for a workspace container: a declaration bug (`INTERNAL`)."""


@dataclass(slots=True, eq=False)
class OpContext:
    """One call's context (the module's docstring). `current` answers the open workspace from the gate's record."""

    caller: Caller
    ws_container: WorkspaceContainer | None
    current: Callable[[], CurrentWorkspace]
    on_started: Callable[[], None] = field(default=lambda: None)
    ledger_version: str | None = None

    @property
    def ws(self) -> WorkspaceContainer:
        """The admitted open workspace's container (a workspace-scope operation only)."""
        if self.ws_container is None:
            raise NoWorkspace
        return self.ws_container

    def answered(self, ledger_version: str) -> None:
        """The generation this answer's data came from: the envelope's `meta.ledger_version`."""
        self.ledger_version = ledger_version

    def started(self) -> None:
        """A joined operation's work has started: a later call no longer joins it (S0205 V1)."""
        self.on_started()

    def open_workspace(self) -> CurrentWorkspace:
        return self.current()
