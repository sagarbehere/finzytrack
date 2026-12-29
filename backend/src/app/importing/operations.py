"""Import's operations (A-import B.2; shared-layer §2.1; S0307): `import.sessions.list`, `import.sessions.get` and
`import.sessions.discard`, over the one session store (`app.platform.sessions`) with Import's family
(`app.importing.core.session`). There is no take-over (owner, 2026-12-12: "One rule, no take-over (Recommended)").

- **`import.sessions.list`** and **`import.sessions.get`** (queries): the caller's own sessions, oldest first, each
  with its state, revision, when it was made, the time of its last stage call (its age, D9), its source and draft
  counts and its files' names (`files`, never a path). The window also gets the AI callers' sessions, read-only, with
  the client that holds each: enough for one plain line and its Discard; and the damaged ones (`damaged`, INV-22's way
  out: only the window may discard one); an AI caller never sees the window's or another caller's.
  `get` of a session the caller may not see is `SESSION_UNKNOWN`; of a damaged one, `SESSION_UNREADABLE`.
- **`import.sessions.discard`** (stage): the caller's session removed with its files; **the window may discard any
  session of the workspace, an AI's included, even while the AI works** (owner, 2026-12-12: "a user can trash that
  session from the Finzytrack app and the AI's next action will fail"): the AI's next call on it, a call already
  queued behind the discard included, is `SESSION_UNKNOWN`. A repeat answers the same empty result and changes
  nothing, after the folder is gone too (the store keeps the ending call's answer). An AI caller's id of a session it
  does not hold (another caller's, one the window discarded, one never made) is `SESSION_UNKNOWN`, so it is never
  told "discarded" of a session that lives on (F5: "Unknown (Recommended)"). A session whose save has no known outcome
  is `SESSION_HELD`, to the window too. A damaged session is removed by the window's discard
  (INV-22's way out); one the store refuses but cannot remove (a repeat whose own answer file is damaged) is
  `SESSION_UNREADABLE`, never "discarded" (RT-9).

Every stage call carries `request_id` (§2.8): a repeat answers the first result, kept by the session store
(`own_answers`). Each answer names the ledger version of the generation the call pinned (the session's matches are of
the ledger, I5).
"""

from __future__ import annotations

from typing import Any, Final

from pydantic import BaseModel

from app.importing.core.session import SOURCE_NAME
from app.importing.session_family import FAMILY
from app.ops.context import OpContext
from app.ops.fields import RequestId, SessionId, Untrusted, request_digest
from app.ops.op import NoInput, Op
from app.platform.callers import Caller, is_ai_caller
from app.platform.errors import ErrorCode, error
from app.platform.sessions import (
    Answered,
    Damaged,
    Full,
    NotNow,
    Reused,
    SessionStore,
    Stale,
    Step,
    StoppedWrite,
    TooLarge,
    Unknown,
    Unreadable,
    View,
)
from app.workspaces.queues import session_key

__all__ = ["OPERATIONS"]


class SessionInfo(BaseModel, frozen=True):
    """One import session as a list shows it (no drafts)."""

    session_id: str
    state: str
    revision: int
    created: str
    last_change: str
    sources: int
    drafts: int
    files: list[Untrusted]
    client: Untrusted | None
    read_only: bool
    damaged: bool


class SessionList(BaseModel, frozen=True):
    sessions: list[SessionInfo]


class SessionRef(BaseModel, frozen=True, extra="forbid"):
    session_id: SessionId


class SessionCall(BaseModel, frozen=True, extra="forbid"):
    request_id: RequestId
    session_id: SessionId


class Discarded(BaseModel, frozen=True):
    """Nothing: the session is gone (or was never the caller's)."""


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
            files=[],
            client=None,
            read_only=False,
            damaged=True,
        )
    mine = v.owner.same(viewer)  # S1006: the key, never the name (design S-K §10)
    return SessionInfo(
        session_id=v.session_id,
        state=v.state,
        revision=v.revision,
        created=v.created,
        last_change=v.touched,
        sources=len(v.sources),
        drafts=sum(s.drafts for s in v.sources),
        files=[name for s in v.sources if isinstance(name := s.meta.get(SOURCE_NAME), str)],
        client=v.owner.client if is_ai_caller(v.owner) else None,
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
    return SessionList(sessions=[_info(v, ctx.caller) for v in _store(ctx).views(ctx.caller)])


def _get(ctx: OpContext, inp: SessionRef) -> SessionInfo:
    ctx.read()
    try:
        v = _store(ctx).view(ctx.caller, inp.session_id)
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
    owner = ctx.caller
    try:
        step = Step(event="discarded", answer=_discarded, body=request_digest(inp))
        out = store.discard(owner, inp.session_id, inp.request_id, step)
    except Unreadable:
        # the window's way out (an AI caller gets Unknown, never this); refused, never "discarded", when it stays
        if store.remove_damaged(owner, inp.session_id):
            return Discarded()
        raise error(ErrorCode.SESSION_UNREADABLE) from None
    match out:
        case Answered():
            return Discarded()
        case Reused():
            raise error(ErrorCode.REQUEST_ID_REUSED)
        case Unknown():
            raise error(ErrorCode.SESSION_UNKNOWN)
        case NotNow(held=True):
            raise error(ErrorCode.SESSION_HELD)
        case NotNow() | Stale() | Full() | StoppedWrite() | TooLarge():  # pragma: no cover (not a discard's outcome)
            raise error(ErrorCode.INTERNAL)


def _session_queue(_caller: Caller, inp: SessionCall) -> tuple[str, ...]:
    return (session_key(FAMILY.name, inp.session_id),)


LIST: Final[Op[Any, Any]] = Op(
    kind="query",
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
    use_for=("import.list",),
)

GET: Final[Op[Any, Any]] = Op(
    kind="query",
    name="import.sessions.get",
    version=1,
    scope="ledger",
    summary="Read one of your open imports: its state, revision, last change and counts.",
    input=SessionRef,
    output=SessionInfo,
    errors=(ErrorCode.SESSION_UNKNOWN, ErrorCode.SESSION_UNREADABLE),
    run=_get,
    use_for=("import.inspect",),
)

DISCARD: Final[Op[Any, Any]] = Op(
    kind="stage",
    name="import.sessions.discard",
    version=1,
    scope="ledger",
    summary=(
        "Discard one of your open imports and the work in it. Your ledger is not changed. Refused while its save has "
        "no known outcome."
    ),
    input=SessionCall,
    output=Discarded,
    errors=(
        ErrorCode.SESSION_UNKNOWN,
        ErrorCode.SESSION_HELD,
        ErrorCode.SESSION_UNREADABLE,
        ErrorCode.REQUEST_ID_REUSED,
    ),
    run=_discard,
    queues=_session_queue,
    own_answers=True,
    use_for=("import.discard",),
    not_for=("change.undo",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (LIST, GET, DISCARD)
