"""What an operation's `run` receives (`design/specs/shared-layer.md` §2.1; S0228).

`OpContext` carries the caller, the admitted open workspace's container (`ws`, `app.workspaces.containers`), the
call's one read of its mirror (`read()`: S0230, the architecture read's T8) and the few things an operation tells the
dispatcher back: the `ledger_version` its answer came from (`answered`; the envelope carries it, ADR-0038, mirror
`publish.md` §8) and, for a joined operation, that its work has started (`started`, S0205 V1). It is never a FastAPI or
MCP object, and one is made per call.

**One generation per answer** (S0230; the S-Q requirement SQ7): `read()` pins the generation `current.db` names the
first time it is asked (`WorkspaceContainer.pinned`: the pin, its `meta` and the floor, once) and answers that same
read for the rest of the call, so every read of one operation's run (a list and its count, say) is of one generation,
and the answer's `ledger_version` is that generation's. A publish meanwhile changes nothing the answer says.

**A read that got nothing** is raised as `ReadUnavailable` (built from the mirror's `MirrorUnavailable` by
`unavailable`): the dispatcher logs its reason (never SQLite's text or a path, INV-23) and answers
`MIRROR_UNAVAILABLE {busy | gone}` after asking the gate again; nothing is rebuilt for it (ADR-0015).

**The app's AI provider** (`ai()`, S1508): `app.platform.ai_provider.AiProvider`, the user container's one, for the
`ai.provider.*` operations (and later the AI calls of other slices); None when the host has none (a wiring bug: the
operation answers `INTERNAL`).

**Whether the client left** (`left()`, S2517): only a read that declares it (`Op.stops_when_left`) may ask; for every
other operation the question itself is a fault (`LeftNotDeclared`), so a write cannot stop because nobody waits for its
answer. What the edge says is that the connection has closed, never that the client is slow.

**Whether the window has called again** (`replaced()`, S1537): only a read that declares it (`Op.newest_only`) may ask,
and for an AI's call the answer is always no; for every other operation the question is a fault (`NewestNotDeclared`).

**The app's ports** (`app`, S1038, BL-1036): an app operation's files and services (the AI apps' switch and keys, Claude
Desktop's config; `app.ops.ports.AppPorts`), the dispatcher's host itself; a workspace operation has no use for them.

Not here yet (shared-layer §2.1 lists them; each joins with its first operation): `jobs`, `plans`, `clock`, `ids` and
the trail port (the propose and apply path, S-W1, BL-0013).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from app.mirror.files import MirrorUnavailable
from app.ops.ports import AppPorts
from app.platform.ai_provider import AiProvider
from app.platform.callers import Caller
from app.workspaces.access import Current as CurrentWorkspace
from app.workspaces.containers import PinnedRead, WorkspaceContainer

__all__ = [
    "CurrentWorkspace",
    "LeftNotDeclared",
    "NewestNotDeclared",
    "NoWorkspace",
    "OpContext",
    "PinnedRead",
    "ReadUnavailable",
    "unavailable",
]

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


class LeftNotDeclared(RuntimeError):
    """An operation that does not declare `stops_when_left` asked whether its client left: a bug (`INTERNAL`)."""


class NewestNotDeclared(RuntimeError):
    """An operation that does not declare `newest_only` asked whether the window called again: a bug (`INTERNAL`)."""


@dataclass(slots=True, eq=False)
class OpContext:
    """One call's context (the module's docstring). `current` answers the open workspace from the gate's record."""

    caller: Caller
    ws_container: WorkspaceContainer | None
    current: Callable[[], CurrentWorkspace]
    app: AppPorts
    """The app's ports (the module's docstring)."""
    on_started: Callable[[], None] = field(default=lambda: None)
    stopped: Callable[[], bool] = field(default=lambda: False)
    """The run's stop check (S0307, T7): true once the workspace's open it was admitted in has ended."""
    client_left: Callable[[], bool] | None = None
    """What `left()` asks; None for an operation that does not declare it (the module's docstring)."""
    called_again: Callable[[], bool] | None = None
    """What `replaced()` asks; None for an operation that does not declare it (the module's docstring)."""
    ledger_version: str | None = None
    pinned: PinnedRead | None = None
    ai_provider: Callable[[], AiProvider | None] = field(default=lambda: None)
    """The app's AI provider (the module's docstring)."""

    @property
    def ws(self) -> WorkspaceContainer:
        """The admitted open workspace's container (a workspace-scope operation only)."""
        if self.ws_container is None:
            raise NoWorkspace
        return self.ws_container

    def left(self) -> bool:
        """Whether the caller's client has gone (the module's docstring); `LeftNotDeclared` for an operation that does
        not declare that it stops then."""
        if self.client_left is None:
            raise LeftNotDeclared
        return self.client_left()

    def replaced(self) -> bool:
        """Whether this is a window's call and the server has taken in a newer one since (the module's docstring);
        `NewestNotDeclared` for an operation that does not declare that it ends then."""
        if self.called_again is None:
            raise NewestNotDeclared
        return self.called_again()

    def read(self) -> PinnedRead:
        """The call's one read of the open workspace's mirror (the module's docstring): the generation pinned the first
        time, and the answer's `ledger_version` is its. Raises `ReadUnavailable` when there is none to read."""
        if self.pinned is None:
            pinned = self.ws.pinned()
            if isinstance(pinned, MirrorUnavailable):
                raise unavailable(pinned)
            self.pinned = pinned
            self.answered(pinned.info.ledger_version)
        return self.pinned

    def answered(self, ledger_version: str) -> None:
        """The generation this answer's data came from: the envelope's `meta.ledger_version`."""
        self.ledger_version = ledger_version

    def started(self) -> None:
        """A joined operation's work has started: a later call no longer joins it (S0205 V1)."""
        self.on_started()

    def open_workspace(self) -> CurrentWorkspace:
        return self.current()
