"""The open workspace's status, as operations (S0228; `design/specs/shared-layer.md` §2.3, §4.2, §5).

- **`workspaces.current`** (app): the open workspace's key, none, or an open or a switch under way (the boot's own
  open included: `app.boot.sequence.current_workspace`, BL-0385, S0230). An agent asks it first, then
  names that key in every workspace operation (§4.2; ADR-0018: it names a workspace to address, the server never
  serves another one instead).
- **`ledger.errors`** (ledger; S0204, BL-0126; CAP-NOTIFY-SERVER's server half): the first `limit` load errors in the
  load's order and how many there are, read from the generation `current.db` names, pinned once for the call
  (`OpContext.read()`, S0230). `entry_json` is left out (the notice does not show it, and it can be large).
  `message` and `source_file` are ledger text (`x-ft-type: UntrustedText`, INV-09). Stated limit: a message is sent
  whole, as Beancount wrote it; an answer is bounded by `limit` rows, not by bytes.
- **`workspace.version`** (ledger; joined; S0205, BL-0215; ADR-0037; the owner's "F2: on focus and ⌘R (Recommended)",
  2026-12-01): has the ledger changed on disk since the published generation was built? The open workspace's container
  queues a waited-for rebuild from the published generation's stamp (`WorkspaceContainer.check_version`); the answer's
  `ledger_version` is the engine's, never the pin's. Its errors: `LEDGER_CHANGING` after 3 tries, `WRITES_PAUSED
  {unfinished_save}`, `MIRROR_NOT_UPDATED {reason, path, line}`, the queue's own, and `MIRROR_UNAVAILABLE {gone}` when
  there is no usable stamp (nothing queued; logged `no_usable_stamp`, BL-0272). Joined (S0205 V1): a burst of checks
  holds at most two worker threads.

These were the hand-written routes `GET /api/w/{ws}/ledger/errors` and `GET /api/w/{ws}/version` (S0204, S0205), now
`GET /api/w/{ws}/ops/ledger.errors` and `GET /api/w/{ws}/ops/workspace.version`; the dispatcher does their edge
(`app.ops.dispatcher`: the gate asked again, the same open, the envelope encoded off the loop).
"""

from __future__ import annotations

from typing import Annotated, Any, Final

from pydantic import BaseModel, Field

from app.domain.errors import DomainError
from app.mirror.files import MirrorUnavailable
from app.mirror.reader import LedgerErrors
from app.ops.context import OpContext, ReadUnavailable, unavailable
from app.ops.envelope import ft_type
from app.ops.op import NoInput, Op
from app.platform.errors import ErrorCode
from app.workspaces.containers import Checked, NoUsableStamp

__all__ = [
    "CURRENT",
    "DEFAULT_LIMIT",
    "ERRORS",
    "MAX_LIMIT",
    "OPERATIONS",
    "VERSION",
    "CurrentData",
    "LedgerErrorItem",
    "LedgerErrorsData",
    "LedgerErrorsInput",
    "VersionData",
]

MAX_LIMIT: Final = 1000
"""The most errors one answer carries: the notice shows a few, and `total` says how many there are (a page size, not
a cache; INV-10)."""
DEFAULT_LIMIT: Final = 100


# -- workspaces.current ------------------------------------------------------------------------------------------------


class CurrentData(BaseModel, frozen=True):
    """The open workspace: its key (`null`: none is open), and whether a switch is under way."""

    workspace: Annotated[str | None, ft_type("WorkspaceKey")]
    switching: bool


def current(ctx: OpContext, inp: NoInput) -> CurrentData:
    now = ctx.open_workspace()
    return CurrentData(workspace=now.key, switching=now.switching)


CURRENT = Op(
    name="workspaces.current",
    version=1,
    kind="query",
    scope="app",
    summary="The open workspace's key: call this first, then name that key in every workspace operation.",
    input=NoInput,
    output=CurrentData,
    errors=(),
    run=current,
    use_for=("workspace.which",),
)


# -- ledger.errors -----------------------------------------------------------------------------------------------------


class LedgerErrorsInput(BaseModel, frozen=True, extra="forbid"):
    limit: int = Field(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT)


class LedgerErrorItem(BaseModel, frozen=True):
    """One error of the load: a parser, booking, validation or plugin error. `source_file` and `line_number` are null
    when Beancount gives none."""

    id: int
    source_file: Annotated[str | None, ft_type("UntrustedText")]
    line_number: int | None
    message: Annotated[str, ft_type("UntrustedText")]
    error_type: str


class LedgerErrorsData(BaseModel, frozen=True):
    """The first errors in the load's order, and how many there are in all."""

    total: int
    errors: list[LedgerErrorItem]


def errors_data(errors: LedgerErrors) -> LedgerErrorsData:
    """The answer's data for a read (pure)."""
    return LedgerErrorsData(
        total=errors.total,
        errors=[
            LedgerErrorItem(
                id=e.id,
                source_file=None if e.source_file is None else e.source_file.text,
                line_number=e.line_number,
                message=e.message.text,
                error_type=e.error_type,
            )
            for e in errors.errors
        ],
    )


def ledger_errors(ctx: OpContext, inp: LedgerErrorsInput) -> LedgerErrorsData:
    errors = ctx.read().reader.ledger_errors(inp.limit)
    if isinstance(errors, MirrorUnavailable):
        raise unavailable(errors)
    return errors_data(errors)


ERRORS = Op(
    name="ledger.errors",
    version=1,
    kind="query",
    scope="ledger",
    summary="The ledger's load errors (parser, booking, validation, plugin), first ones first, and how many in all.",
    input=LedgerErrorsInput,
    output=LedgerErrorsData,
    errors=(ErrorCode.MIRROR_UNAVAILABLE,),
    run=ledger_errors,
    use_for=("ledger.errors",),
)


# -- workspace.version -------------------------------------------------------------------------------------------------


class VersionData(BaseModel, frozen=True):
    """The ledger's version now: the generation the engine found fresh against the disk, or just published."""

    ledger_version: Annotated[str, ft_type("LedgerVersion")]


def version(ctx: OpContext, inp: NoInput) -> VersionData:
    checked = ctx.ws.check_version(ctx.started)
    match checked:
        case Checked(ledger_version=answer):
            ctx.answered(answer)
            return VersionData(ledger_version=answer)
        case NoUsableStamp():
            raise ReadUnavailable("no_usable_stamp", "gone")
        case MirrorUnavailable():
            raise unavailable(checked)
        case DomainError():
            raise checked


VERSION = Op(
    name="workspace.version",
    version=1,
    kind="query",
    scope="ledger",
    summary="Check whether the ledger changed on disk (an outside edit) and answer its version now.",
    input=NoInput,
    output=VersionData,
    errors=(
        ErrorCode.LEDGER_CHANGING,
        ErrorCode.WRITES_PAUSED,
        ErrorCode.MIRROR_NOT_UPDATED,
        ErrorCode.ENGINE_QUEUE_FULL,
        ErrorCode.ENGINE_STOPPED,
        ErrorCode.ENGINE_UNAVAILABLE,
        ErrorCode.JOB_CANCELLED,
        ErrorCode.WORKSPACE_NOT_OPEN,
    ),
    run=version,
    joined=True,
    use_for=("ledger.outside_edits",),
    not_for=("workspace.which",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (CURRENT, ERRORS, VERSION)
