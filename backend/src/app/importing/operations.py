"""Import's operations (A-import B.2; shared-layer §2.1; S0307): `import.sessions.list`, `import.sessions.get`,
`import.sessions.discard` and `import.sessions.take_over`, over the one session store (`app.platform.sessions`) with
Import's family (`app.importing.core.session`).

- **`import.sessions.list`** and **`import.sessions.get`** (queries): the caller's own sessions, oldest first, each
  with its state, revision, the time of its last stage call (its age, D9), its source and draft counts. The window also
  gets the AI callers' sessions, read-only, with the client that holds each (J-D1), and the damaged ones (`damaged`,
  INV-22's way out: only the window may discard one); an AI caller never sees the window's or another caller's.
  `get` of a session the caller may not see is `SESSION_UNKNOWN`; of a damaged one, `SESSION_UNREADABLE`.
- **`import.sessions.discard`** (stage): the caller's session removed with its files. A repeat, or an id the caller
  holds no session under, answers the same empty result and changes nothing (B.2 lists no `SESSION_UNKNOWN` for it).
  A session whose save has no known outcome is `SESSION_HELD`.
- **`import.sessions.take_over`** (stage, the window only, `agents=False`; J-D1, ADR-0076: the user's choice to
  finish what an agent left): the AI caller's session becomes the window's, its sources keeping who read them; the
  agent's next call on it is `SESSION_UNKNOWN`. Refused (`SESSION_TAKE_OVER_REFUSED {why}`) when the window has an
  import of its own (`window_has_one`) or the session is held (`held`). It runs in the session's queue and the
  window's creation turn, so a call of the agent already queued runs first.

Every stage call carries `request_id` (§2.8): a repeat answers the first result. Each answer names the ledger version
of the generation the call pinned (the session's matches are of the ledger, I5).
"""

from __future__ import annotations

from typing import Any, Final

from pydantic import BaseModel, ConfigDict

from app.importing.core.session import FAMILY
from app.ops.context import OpContext
from app.ops.fields import RequestId, SessionId, Untrusted
from app.ops.op import Caller, NoInput, Op, query, stage
from app.platform.errors import ErrorCode, SessionTakeOverRefusedDetails, error
from app.platform.sessions import (
    Answered,
    Damaged,
    Full,
    NotNow,
    Refused,
    SessionStore,
    Stale,
    Step,
    StoppedWrite,
    Unknown,
    Unreadable,
    View,
)
from app.workspaces.queues import creation_key, session_key

__all__ = ["OPERATIONS"]


class SessionInfo(BaseModel):
    """One import session as a list shows it (no drafts)."""

    model_config = ConfigDict(frozen=True)

    session_id: str
    state: str
    revision: int
    created: str
    last_change: str
    sources: int
    drafts: int
    client: Untrusted | None
    read_only: bool
    damaged: bool


class SessionList(BaseModel):
    model_config = ConfigDict(frozen=True)

    sessions: list[SessionInfo]


class SessionRef(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    session_id: SessionId


class SessionCall(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: RequestId
    session_id: SessionId


class Discarded(BaseModel):
    model_config = ConfigDict(frozen=True)


def _info(v: View | Damaged, viewer: Caller) -> SessionInfo:
    if isinstance(v, Damaged):
        return SessionInfo(
            session_id=v.session_id,
            state="damaged",
            revision=0,
            created="",
            last_change="",
            sources=0,
            drafts=0,
            client=None,
            read_only=False,
            damaged=True,
        )
    mine = v.owner == viewer.as_plan()
    return SessionInfo(
        session_id=v.session_id,
        state=v.state,
        revision=v.revision,
        created=v.created,
        last_change=v.touched,
        sources=len(v.sources),
        drafts=sum(s.drafts for s in v.sources),
        client=None if v.owner.kind == "window" else v.owner.client,
        read_only=not mine,
        damaged=False,
    )


def _store(ctx: OpContext) -> SessionStore:
    store = ctx.ws.session_store(FAMILY)
    if store is None:  # pragma: no cover (a container made without the app's folder: a wiring bug)
        raise error(ErrorCode.INTERNAL)
    return store


def _list(ctx: OpContext, _inp: NoInput) -> SessionList:
    ctx.read()  # the answer's ledger_version
    return SessionList(sessions=[_info(v, ctx.caller) for v in _store(ctx).views(ctx.caller.as_plan())])


def _get(ctx: OpContext, inp: SessionRef) -> SessionInfo:
    ctx.read()
    try:
        v = _store(ctx).view(ctx.caller.as_plan(), inp.session_id)
    except Unreadable:
        raise error(ErrorCode.SESSION_UNREADABLE) from None
    if isinstance(v, Unknown):
        raise error(ErrorCode.SESSION_UNKNOWN)
    return _info(v, ctx.caller)


def _discarded(_v: View) -> dict[str, Any]:
    return {}


def _discard(ctx: OpContext, inp: SessionCall) -> Discarded:
    ctx.read()
    store = _store(ctx)
    owner = ctx.caller.as_plan()
    try:
        out = store.stage(owner, inp.session_id, inp.request_id, Step(event="discarded", answer=_discarded))
    except Unreadable:
        store.remove_damaged(owner, inp.session_id)  # the window's way out (an AI caller gets Unknown, never this)
        return Discarded()
    match out:
        case Answered() | Unknown():
            return Discarded()
        case NotNow(held=True):
            raise error(ErrorCode.SESSION_HELD)
        case NotNow() | Stale() | Full() | Refused() | StoppedWrite():  # pragma: no cover (not a discard's outcome)
            raise error(ErrorCode.INTERNAL)


def _take_over(ctx: OpContext, inp: SessionCall) -> SessionInfo:
    ctx.read()
    window = ctx.caller.as_plan()
    try:
        out = _store(ctx).take_over(window, inp.session_id, inp.request_id, lambda v: _info(v, ctx.caller).model_dump())
    except Unreadable:
        raise error(ErrorCode.SESSION_UNREADABLE) from None
    match out:
        case Answered(answer=answer):
            return SessionInfo.model_validate(answer)
        case Unknown():
            raise error(ErrorCode.SESSION_UNKNOWN)
        case Refused(why="held" | "window_has_one" as why):
            raise error(ErrorCode.SESSION_TAKE_OVER_REFUSED, SessionTakeOverRefusedDetails(why))
        case Refused() | NotNow() | Stale() | Full() | StoppedWrite():  # pragma: no cover (no other refusal here)
            raise error(ErrorCode.INTERNAL)


def _session_queue(_caller: Caller, inp: SessionCall) -> tuple[str, ...]:
    return (session_key(FAMILY.name, inp.session_id),)


def _take_over_queues(_caller: Caller, inp: SessionCall) -> tuple[str, ...]:
    return (session_key(FAMILY.name, inp.session_id), creation_key(FAMILY.name, "window", None))


LIST: Final[Op[Any, Any]] = query(
    name="import.sessions.list",
    version=1,
    scope="ledger",
    summary=(
        "List your open imports in Finzytrack, oldest first, with their state, revision, last change and counts. "
        "An import stays until it is saved or discarded."
    ),
    input=NoInput,
    output=SessionList,
    errors=(ErrorCode.SESSION_UNREADABLE,),
    run=_list,
)

GET: Final[Op[Any, Any]] = query(
    name="import.sessions.get",
    version=1,
    scope="ledger",
    summary="Read one of your open imports: its state, revision, last change and counts.",
    input=SessionRef,
    output=SessionInfo,
    errors=(ErrorCode.SESSION_UNKNOWN, ErrorCode.SESSION_UNREADABLE),
    run=_get,
)

DISCARD: Final[Op[Any, Any]] = stage(
    name="import.sessions.discard",
    version=1,
    scope="ledger",
    summary=(
        "Discard one of your open imports and the work in it. Your ledger is not changed. Refused while its save has "
        "no known outcome."
    ),
    input=SessionCall,
    output=Discarded,
    errors=(ErrorCode.SESSION_HELD,),
    run=_discard,
    queues=_session_queue,
)

TAKE_OVER: Final[Op[Any, Any]] = stage(
    name="import.sessions.take_over",
    version=1,
    scope="ledger",
    summary="Open an AI agent's import in the window, which then holds it; the agent can no longer change it.",
    input=SessionCall,
    output=SessionInfo,
    errors=(ErrorCode.SESSION_UNKNOWN, ErrorCode.SESSION_TAKE_OVER_REFUSED, ErrorCode.SESSION_UNREADABLE),
    run=_take_over,
    agents=False,
    queues=_take_over_queues,
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (LIST, GET, DISCARD, TAKE_OVER)
