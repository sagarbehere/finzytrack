"""The one way an operation runs, for every client (`design/specs/shared-layer.md` §2.3; S0228; BL-0126).

`Dispatcher.call(name, ws, input, caller)` is what the HTTP route of each operation calls (`app.api.ops_routes`), what
the MCP adapter calls in process (`app.mcp`, S0232), and what the operations' tests call directly (§2.6). In order:

1. **the caller's policy** (`check_caller`, then `_offered`; S0230 and S0232, the architecture read's T7): an outside
   agent while the user has not allowed agents is `AGENT_ACCESS_OFF`, before its operation is even looked up, so a
   refused agent learns nothing (shared-layer §4.2; the switch is `app.platform.agent_access`, asked through the
   host); then an agent whose key the list does not admit now (none, revoked, blocked by a failed write, removed) is
   `AGENT_NO_KEY` (S1006, BL-0552: the MCP route checked the key, and every dispatch asks the list again, in memory,
   so a revoke stops each call not yet dispatched as the switch does; `app.platform.agent_keys.AgentKeys.admits`,
   asked through the host); then **the operation** by name (`OPERATION_UNKNOWN`); an operation declared
   `agents=False` is unknown to every caller but the window; then **the key's level** (S1008, BL-0518 K2;
   `design/specs/verticals/S-K-ai-app-keys.md` §5): the level the list holds for the key now, read in the same
   lookup that tells whether the list admits it; `level_allows`: a `query` needs "Read only" or more, every other
   kind "Read and change", else `AGENT_READ_ONLY` (the key's name and level as details), nothing run, so a level
   lowered after the route's check stops every call not yet dispatched. An AI caller's `apply` is served like any
   operation offered to it (S0317, S-U2 U2-11; ADR-0076: AI changes apply directly, reviewed afterwards); the
   operation's own rules decide (`changes.apply`: an AI caller applies only a plan it proposed, S0286; INV-13). Then
   **the address**
   (an app operation takes no workspace, a workspace operation needs one: else `VALIDATION_FAILED` at `/workspace`)
   and the **input** validated against its model (`VALIDATION_FAILED` with located issues). Nothing of the
   operation has run, and no gate was asked;
2. for a workspace operation, **the gate** (`app.ops.gate.served`: `WORKSPACE_UNKNOWN`, `WORKSPACE_NOT_OPEN`) and **the
   open workspace's container** (`OpsHost.workspace`); a container missing for a key the gate serves is asked of the
   gate again (a switch's close since: the gate's refusal) and is otherwise a wiring bug (`INTERNAL`);
3. **the run, on a worker thread** (EP-25: the event loop only awaits), through the edge's `offload`; a joined
   operation's concurrent calls share one run until it marks itself started (`CheckJoin`, S0205 V1); a stage that
   names queue keys first awaits its turn in the app's session queues (one map for every open, keyed by workspace),
   holding no thread, and is refused as its gate refuses a call of an ended open (`MIRROR_UNAVAILABLE` "busy", or the
   gate's own refusal) when its turn comes after its open ended, applying nothing; its run's stop check
   (`OpContext.stopped`) is true once its open has ended (S0307; fix round 1, RT-2); a stage whose state keeps no
   answers of its own (`Op.own_answers` false) is run once per `request_id` and caller, a repeat answered from the
   kernel's answer book (S0307 fix round 1, F9; `app.workspaces.answers`), but a stage declared outside it
   (`Op.answer_book` false, S1506, T23: the window's two operations on mailbox passwords), which runs again on a
   repeat and leaves no entry and no request digest;
4. on a worker thread again (the same one, for an operation that is not joined), **for a `query` or a `propose`
   only** (`GATED_AFTER_RUN`; a `stage` or an `apply` keeps the outcome its run had): **the gate asked again** (S0204:
   a read that ended after its workspace's open ended is the gate's refusal, never its data), then **the same open**
   (`same_open`: after A→B→A the answer is `MIRROR_UNAVAILABLE {busy}`, try again). An operation's
   `WORKSPACE_NOT_OPEN` while the gate serves this very open again (a quiesce that ended its job, then Stay; S0205 V4)
   is `{busy}` too. A read that got nothing (`ReadUnavailable`) is logged by reason and answered
   `MIRROR_UNAVAILABLE {busy | gone}` (ADR-0015: nothing is rebuilt for it);
5. **the declared codes**: a raised code outside the operation's `all_errors()` is `INTERNAL` and logged
   (`op.undeclared_error`, naming the operation and the code, never its words); a strict dispatcher (tests) raises
   `UndeclaredErrorCode` instead (§2.1: "tests and dev builds assert");
6. **the envelope** with the run's `ledger_version` (the pinned generation, or the engine's answer) and the request's
   workspace, **encoded to bytes on that worker thread** by the caller's encoder (BL-0126: one capped user query encoded
   on the event loop held `/health` for about 94 ms). The HTTP edge's is `http_json`, the envelope's JSON; the MCP
   adapter passes its own (S0230, T3). A `ledger` operation whose run named no `ledger_version` is a bug of ours (the
   client's version tracker would read nothing): a strict dispatcher raises `MissingLedgerVersion`, production answers
   `INTERNAL` and logs `op.no_ledger_version {op}` (S0230, T10);
7. **window-only fields** (S1531, B-J14; `app.ops.window_only`): an AI caller's answer loses them just before it is
   encoded (`_answer`), a refusal's details as it leaves `call` (`_refusal`), where its issues are judged by the same
   rule (S1535). The caller who gets it is the one judged, never the one it was made for, so a shared run's and a kept
   answer lose them too.

**Stated limits.** An engine code an operation raises but does not declare (a rare one of the queue's) is answered
`INTERNAL`, which is never retryable, though the code may have been. A joined operation holds at most two worker
threads that **wait** (its run, and the one queued behind it that later calls join); each caller's finish (step 4 on,
no wait in it) then takes a thread briefly (S0230, the read's question 2).

An exception the run raises that is neither a `DomainError` nor a `ReadUnavailable` leaves `call` at once (a bug of
ours: the edge answers it `INTERNAL` and logs it); so does one of the dispatcher's own wiring bugs. The dispatcher
holds nothing but its registry, host and offload, and is made per request.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Final, Protocol, cast

from pydantic import BaseModel, ValidationError

from app.domain.errors import DomainError, Issue, pointer
from app.ops.context import OpContext, ReadUnavailable
from app.ops.encoding import chunked_json
from app.ops.envelope import Envelope, Meta
from app.ops.fields import request_digest
from app.ops.gate import served
from app.ops.op import Kind, Op
from app.ops.ports import AppPorts
from app.ops.registry import Registry
from app.ops.window_only import CannotClean, taken_out
from app.platform.agent_keys import May
from app.platform.ai_provider import AiProvider
from app.platform.callers import Caller, is_ai_app, is_ai_caller
from app.platform.errors import AgentReadOnlyDetails, ErrorCode, MirrorUnavailableDetails, error, spec_for
from app.platform.ids import Ids
from app.platform.observability import bound_context
from app.platform.observability.events import (
    MIRROR_READ_UNAVAILABLE,
    OP_NO_LEDGER_VERSION,
    OP_NOT_AS_DECLARED,
    OP_UNDECLARED_ERROR,
)
from app.workspaces.access import Current, WorkspaceAccess
from app.workspaces.answers import ReusedKey
from app.workspaces.containers import WorkspaceContainer, same_open

__all__ = [
    "Answered",
    "Dispatcher",
    "Encoder",
    "MissingLedgerVersion",
    "NoWorkspaceContainer",
    "Offload",
    "OpsHost",
    "UndeclaredErrorCode",
    "http_json",
    "level_allows",
]

type Offload = Callable[[Callable[[], Any]], Awaitable[Any]]
"""Runs blocking work on a worker thread and awaits it (the edge passes Starlette's `run_in_threadpool`: anyio's
pool, which a stop never waits for, S0205 R2-1)."""


type Encoder = Callable[[Envelope[Any]], bytes]
"""Turns an answer's envelope into the bytes the caller sends, on the worker thread (step 6)."""


def http_json(envelope: Envelope[Any]) -> bytes:
    """The HTTP edge's encoder: the envelope's JSON, as its model declares it, written in pieces so a large answer
    never holds the GIL in one call (BL-0384, `app.ops.encoding`)."""
    return chunked_json(envelope)


class OpsHost(AppPorts, Protocol):
    """What the dispatcher needs from the user container (`app.main.UserContainer`; the API's `ApiContainer`): the app's
    ports too, handed to every run as `OpContext.app` (S1038)."""

    @property
    def workspaces(self) -> WorkspaceAccess: ...

    @property
    def ids(self) -> Ids: ...

    def workspace(self, key: str, /) -> WorkspaceContainer | None: ...

    def current_workspace(self) -> Current: ...

    def agents_allowed(self) -> bool:
        """Whether the user allows outside agents (S0232); in memory, no wait (it is asked on the event loop)."""
        ...

    def agent_key_may(self, key_id: str, /) -> May | None:
        """The level of the key `key_id` when the AI app keys admit it now (listed, not revoked, not blocked), else
        None (S1006, BL-0552; S1008, K2: the level in force); in memory, no wait (it is asked on the event loop)."""
        ...

    def ai_provider(self) -> AiProvider | None:
        """The app's AI provider (S1508; `OpContext.ai_provider`), None when the host has none."""
        ...


GATED_AFTER_RUN: Final = frozenset({"query", "propose"})
"""The kinds whose answer is replaced by the gate's refusal when their open ended during the run (step 4): a query's
rows and a propose's plan are of an open that has ended (the plan expires unused, nothing is written). A `stage` or an
`apply` has an outcome that happened (a staged session, a saved change): it stands as the run answered it, never
replaced by `WORKSPACE_NOT_OPEN` or "try again" (S0228's architecture read, T1)."""


class NoWorkspaceContainer(RuntimeError):
    """The gate admitted a workspace that has no container: a wiring bug, answered `INTERNAL` (fail closed)."""


class MissingLedgerVersion(AssertionError):
    """A strict dispatcher's `ledger` operation answered without naming its `ledger_version` (S0230, T10)."""

    def __init__(self, op: str) -> None:
        super().__init__(f"{op} answered ledger data without its ledger_version")
        self.op = op


class UndeclaredErrorCode(AssertionError):
    """A strict dispatcher's operation raised a code it does not declare (tests: shared-layer §2.1)."""

    def __init__(self, op: str, code: str) -> None:
        super().__init__(f"{op} raised {code}, which it does not declare")
        self.op = op
        self.code = code


@dataclass(frozen=True, slots=True)
class Answered:
    """An operation's answer: the envelope and its JSON bytes, encoded on the worker thread."""

    envelope: Envelope[Any]
    body: bytes


@dataclass(frozen=True, slots=True)
class _Ran:
    output: BaseModel
    ledger_version: str | None


@dataclass(frozen=True, slots=True)
class _Raised:
    exception: Exception


type _Outcome = _Ran | _Raised


@dataclass(frozen=True, slots=True)
class Dispatcher:
    """Runs a registered operation (the module's docstring). `strict` (tests): an undeclared code raises."""

    registry: Registry
    host: OpsHost
    offload: Offload
    strict: bool = False
    encoding: AbstractContextManager[Any] = field(default_factory=nullcontext[None])
    """Held while an answer is cleaned and encoded: the MCP server's lock, so its callers' Python work on a worker
    thread is one answer's at a time (BL-0384; S1531 fix round 1)."""

    async def call(
        self,
        name: str,
        ws: str | None,
        payload: BaseModel | Mapping[str, object],
        caller: Caller,
        *,
        request_id: str | None = None,
        encode: Encoder = http_json,
        left: Callable[[], bool] = lambda: False,
    ) -> Answered:
        """`left`: whether the caller's client has gone, as its edge knows (S2517). It reaches only a query that
        declares `stops_when_left`; the call itself is never ended for it. An answer leaves through `_answer` and a
        refusal (a `DomainError`) through `_refusal`: the one place an AI caller's window-only fields are taken out
        (S1531). One that is not exactly as its operation declares it cannot be cleaned: `INTERNAL`, and the log is
        told the operation, the place and the two types (`op.not_as_declared`), never the value. Any other exception
        is a bug of ours and leaves as it was raised, its text not cleaned: an in-process caller answers it `INTERNAL`,
        as the MCP server does, and never shows its words to an AI."""
        rid = request_id if request_id is not None else self.host.ids.new_id()
        try:
            try:
                return await self._call(name, ws, payload, caller, rid, encode, left)
            except DomainError as e:
                if not is_ai_caller(caller):
                    raise
                raise await self.offload(partial(_refusal, e)) from None
        except CannotClean as e:
            raise await self.offload(partial(self._not_as_declared, name, ws, rid, e)) from None

    def _not_as_declared(self, name: str, ws: str | None, rid: str, e: CannotClean) -> Exception:
        """What an AI's call ends with when its answer or refusal cannot be cleaned, told to the log; a strict
        dispatcher (tests) ends with the exception itself."""
        place, found, declared = (_word(part) for part in (e.place, e.found, e.declared))
        open_now = None if ws is None else self.host.workspace(ws)  # never the address as the caller wrote it
        with bound_context(correlation_id=rid, ws=None if open_now is None else open_now.key):
            self.host.log(OP_NOT_AS_DECLARED, op=name, place=place, found=found, declared=declared)
        return e if self.strict else error(ErrorCode.INTERNAL)

    async def _call(
        self,
        name: str,
        ws: str | None,
        payload: BaseModel | Mapping[str, object],
        caller: Caller,
        rid: str,
        encode: Encoder,
        left: Callable[[], bool],
    ) -> Answered:
        may = self.check_caller(caller)
        op = self.registry.get(name)
        _offered(op, caller)
        _allowed(op, caller, may)
        _addressed(op, ws)
        inp = _validated(op, payload)
        admitted = self._admitted(op, ws)
        ctx = OpContext(
            caller,
            admitted,
            self.host.current_workspace,
            self.host,
            stopped=partial(self._stopped, admitted),
            client_left=left if op.stops_when_left and op.kind == "query" else None,
            called_again=_called_again(op, admitted, caller),
            ai_provider=self.host.ai_provider,
        )
        if op.joined and admitted is not None:
            outcome: _Outcome = await admitted.joined.check(partial(_run_joined, op, ctx, inp), self.offload)
            return await self.offload(partial(self._answered, caller, op, admitted, outcome, rid, encode))
        run = partial(self._run_and_finish, op, admitted, ctx, inp, rid, encode)
        if op.queues is not None and admitted is not None:
            # S0307: a stage on staged state waits for its session's turn on the event loop (no thread held), and
            # runs to its end even when its caller leaves (`app.workspaces.queues`)
            return await admitted.in_turn(op.queues(caller, inp), partial(self._in_turn, admitted, ctx, run))
        if op.kind == "stage" and not op.own_answers and op.answer_book and admitted is not None:
            # S0307 fix round 1 (F9): a repeated request_id answers the first result from the kernel's answer book
            return await self._once(op, admitted, ctx, inp, rid, encode)
        return await self.offload(run)

    async def _once(
        self, op: Op[Any, Any], admitted: WorkspaceContainer, ctx: OpContext, inp: BaseModel, rid: str, encode: Encoder
    ) -> Answered:
        """A stage whose state keeps no answers, run once per caller and `request_id` (`app.workspaces.answers`)."""
        request = inp.model_dump(include={"request_id"}).get("request_id")  # every registered stage has one
        if not isinstance(request, str):  # pragma: no cover (a test's unchecked registry): run as any call
            return await self.offload(partial(self._run_and_finish, op, admitted, ctx, inp, rid, encode))
        # S1006: the caller's identity (kind, key, conversation), never its name (design S-K §10; one `identity`, S1035)
        key = (*ctx.caller.identity(), op.name, request)
        work = partial(self.offload, partial(self._envelope, op, admitted, ctx, inp, rid))
        try:
            body = await self.offload(partial(request_digest, inp))  # a sha256 of the input: a worker thread's
            first = await admitted.once(key, body, work)
        except ReusedKey:
            raise error(ErrorCode.REQUEST_ID_REUSED) from None
        return await self.offload(partial(self._answer, ctx.caller, first, encode))

    async def _in_turn(self, admitted: WorkspaceContainer, ctx: OpContext, run: Callable[[], Answered]) -> Answered:
        """A queued stage's turn (S0307 fix round 1, RT-2): a call whose open ended while it waited is refused as the
        gate refuses a call of an ended open, before it reads or writes anything, so no call of an old open runs beside
        the next open's."""
        if ctx.stopped():
            served(self.host.workspaces.access(admitted.key), admitted.key)
            raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy"))
        return await self.offload(run)

    def _envelope(
        self, op: Op[Any, Any], admitted: WorkspaceContainer, ctx: OpContext, inp: BaseModel, rid: str
    ) -> Envelope[Any]:
        """A run's whole envelope, which the answer book keeps; each caller of it is answered by `_answer`."""
        return self._finish(op, admitted, _run(op, ctx, inp), rid)

    def _stopped(self, admitted: WorkspaceContainer | None) -> bool:
        """The run's stop check (S0307, T7): its workspace's open has ended (a switch or a close) since it was
        admitted."""
        return admitted is not None and not same_open(self.host.workspace, admitted)

    def check_caller(self, caller: Caller) -> May | None:
        """Step 1's first rule: an outside agent is served only while the user allows agents (`AGENT_ACCESS_OFF`),
        and only with a key the list admits now (`AGENT_NO_KEY`, S1006); answers that key's level now (S1008), None
        for the window and the assistant. The MCP adapter asks it too for a tool name no operation has, so a refused
        agent learns nothing of the names."""
        if not is_ai_app(caller):
            return None
        if not self.host.agents_allowed():
            raise error(ErrorCode.AGENT_ACCESS_OFF)
        may = None if caller.key is None else self.host.agent_key_may(caller.key)
        if may is None:
            raise error(ErrorCode.AGENT_NO_KEY)
        return may

    def _admitted(self, op: Op[Any, Any], ws: str | None) -> WorkspaceContainer | None:
        """Step 2, on the caller's thread (the event loop for the edge): in memory, no wait."""
        if ws is None:
            return None  # an app operation (`_addressed` held the address to the scope)
        key = served(self.host.workspaces.access(ws), ws)
        admitted = self.host.workspace(key)
        if admitted is None:
            # S0204 V1: a switch's close can land between the gate and here: the gate's own refusal then, and
            # INTERNAL only while the gate still serves this key without a container (a wiring bug)
            served(self.host.workspaces.access(ws), ws)
            raise NoWorkspaceContainer(key)
        return admitted

    def _run_and_finish(
        self,
        op: Op[Any, Any],
        admitted: WorkspaceContainer | None,
        ctx: OpContext,
        inp: BaseModel,
        rid: str,
        encode: Encoder,
    ) -> Answered:
        return self._answered(ctx.caller, op, admitted, _run(op, ctx, inp), rid, encode)

    def _answered(
        self,
        caller: Caller,
        op: Op[Any, Any],
        admitted: WorkspaceContainer | None,
        outcome: _Outcome,
        rid: str,
        encode: Encoder,
    ) -> Answered:
        return self._answer(caller, self._finish(op, admitted, outcome, rid), encode)

    def _answer(self, caller: Caller, envelope: Envelope[Any], encode: Encoder) -> Answered:
        """Step 6, on a worker thread: the answer as `caller` may have it (S1531: an AI's with no window-only field)."""
        with self.encoding:
            shown = taken_out(envelope, type(envelope)) if is_ai_caller(caller) else envelope
            return Answered(shown, encode(shown))

    def _finish(
        self, op: Op[Any, Any], admitted: WorkspaceContainer | None, outcome: _Outcome, rid: str
    ) -> Envelope[Any]:
        """Steps 4-5 and the whole envelope, on a worker thread; raises the refusal."""
        with bound_context(correlation_id=rid, ws=admitted.key if admitted is not None else None):
            try:
                if admitted is not None and op.kind in GATED_AFTER_RUN:
                    self._still_served(admitted, outcome)
                match outcome:
                    case _Raised(exception=ReadUnavailable() as unavailable):
                        self.host.log(MIRROR_READ_UNAVAILABLE, reason=unavailable.reason)  # never its detail (INV-23)
                        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails(unavailable.answer))
                    case _Raised(exception=exception):
                        raise exception
                    case _Ran(output=output, ledger_version=version):
                        pass
            except DomainError as e:
                declared = self._declared(op, e)
                if declared is e:
                    raise
                raise declared from e
            if not isinstance(output, op.output):
                msg = f"{op.name} answered a {type(output).__name__}, not its output {op.output.__name__}"
                raise TypeError(msg)
            if op.scope in ("ledger", "trail") and version is None:  # a log read pins a ledger read (S1057)
                if self.strict:
                    raise MissingLedgerVersion(op.name)
                self.host.log(OP_NO_LEDGER_VERSION, op=op.name)
                raise error(ErrorCode.INTERNAL)
        workspace = admitted.key if admitted is not None else None
        meta = Meta(request_id=rid, workspace_id=workspace, ledger_version=version, config_version=None)
        return Envelope[op.output](data=output, meta=meta)

    def _still_served(self, admitted: WorkspaceContainer, outcome: _Outcome) -> None:
        """Step 4: the gate's refusal wins over the run's answer; another open of the same key is "try again"."""
        served(self.host.workspaces.access(admitted.key), admitted.key)
        if not same_open(self.host.workspace, admitted):
            raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy"))
        if isinstance(outcome, _Raised) and _not_open(outcome.exception):
            # S0205 V4: the gate serves this very open again (a Stay after a quiesce ended the job): its word for
            # the job is no longer true, and nothing was answered, so "try again"
            raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy"))

    def _declared(self, op: Op[Any, Any], e: DomainError) -> DomainError:
        if e.code in op.all_errors():
            return e
        if self.strict:
            raise UndeclaredErrorCode(op.name, e.code) from e
        self.host.log(OP_UNDECLARED_ERROR, op=op.name, code=e.code)
        return error(ErrorCode.INTERNAL)


def _called_again(op: Op[Any, Any], admitted: WorkspaceContainer | None, caller: Caller) -> Callable[[], bool] | None:
    """What `OpContext.replaced` asks (S1537). Called on the event loop, so the window's calls are noted in the order
    they were taken in; an AI's call is never replaced (`app.workspaces.newest_calls`)."""
    if not op.newest_only or admitted is None:
        return None
    return (lambda: False) if is_ai_caller(caller) else admitted.newest.note(op.name)


ISSUES: Final = tuple[Issue, ...]
"""What a refusal's issues are declared as (`DomainError`): each a place and a message, and nothing else."""


def _refusal(e: DomainError) -> DomainError:
    """The refusal as an AI caller may have it, on a worker thread: another of its kind, its details a copy without
    window-only fields (S1531) and its issues a copy of what is exactly `Issue` (S1535). The texts in an issue are not
    judged (`app.ops.window_only`'s stated limits). Never `e` changed: a shared run's callers all get the same one."""
    try:
        return type(e)(e.code, _details(e), _issues(e.issues))
    except CannotClean as wrong:
        raise wrong.within(str(e.code))  # noqa: B904 (the same exception, told where)


def _details(e: DomainError) -> object | None:
    if e.details is None:
        return None
    spec = spec_for(e.code)
    if spec is None or spec.details is None:
        raise CannotClean(e.details, "no details")
    return taken_out(e.details, spec.details)


def _issues(issues: tuple[Issue, ...]) -> tuple[Issue, ...]:
    try:
        return taken_out(issues, ISSUES)
    except CannotClean as wrong:
        raise wrong.within("issues")  # noqa: B904 (the same exception, told where)


def _word(text: str) -> str:
    """A place or a type's name as the log's ids are written (`Kind.ID`)."""
    return re.sub(r"[^A-Za-z0-9._]+", "-", text).strip("-._")[:128] or "answer"


def _offered(op: Op[Any, Any], caller: Caller) -> None:
    """Step 1's rule on the operation (the module's docstring): not offered to this caller, so not there for it (T7).
    An AI caller's apply is offered since S0317 (ADR-0076)."""
    if is_ai_caller(caller) and not op.agents:
        raise error(ErrorCode.OPERATION_UNKNOWN)


def level_allows(may: May, kind: Kind) -> bool:
    """The level rule (S1008, BL-0518 K2; design S-K §5): a `query` needs `read`, every other kind `change`. A level
    that is neither allows nothing (INV-22)."""
    return may == "change" or (may == "read" and kind == "query")


def _allowed(op: Op[Any, Any], caller: Caller, may: May | None) -> None:
    """Step 1's rule on the key's level (S1008): an AI app whose key may not run this kind is `AGENT_READ_ONLY`, the
    key's name and level as details, before the address, the input and the gate. The window and the assistant have
    no key (`may` None) and no level."""
    if is_ai_app(caller) and (may is None or not level_allows(may, op.kind)):
        raise error(ErrorCode.AGENT_READ_ONLY, AgentReadOnlyDetails(name=caller.client or "", may="read"))


def _addressed(op: Op[Any, Any], ws: str | None) -> None:
    """Step 1: an app operation names no workspace, a workspace operation names one; else the caller's own mistake, at
    the MCP tool's `workspace` argument (over HTTP a route's path always fits its operation)."""
    if (op.scope == "app") != (ws is None):
        message = "an app operation takes no workspace" if ws is not None else "a workspace is required"
        raise error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="/workspace", message=message),))


def _validated(op: Op[Any, Any], payload: BaseModel | Mapping[str, object]) -> BaseModel:
    if isinstance(payload, op.input):
        return cast("BaseModel", payload)
    raw = payload.model_dump() if isinstance(payload, BaseModel) else dict(payload)
    if not isinstance(payload, BaseModel):
        for wrong in op.wrong_tool:  # S0333 (shared-layer §4.6 item 2): another tool's job, told before validation
            if not wrong.keys.isdisjoint(raw):
                raise error(wrong.code)
    try:
        return op.input.model_validate(raw)
    except ValidationError as e:
        issues = tuple(_issue(d["loc"], d["msg"]) for d in e.errors(include_url=False, include_input=False))
        raise error(ErrorCode.VALIDATION_FAILED, issues=issues) from None


def _issue(loc: tuple[int | str, ...], message: str) -> Issue:
    """A located issue: the JSON pointer of the value and pydantic's message: it names the rule, and never
    the value but a wrong `kind`, the caller's own text (BL-1584)."""
    return Issue(path=pointer(loc), message=message)


def _run(op: Op[Any, Any], ctx: OpContext, inp: BaseModel) -> _Outcome:
    """Step 3 on the worker thread: the run's answer, or what it raised, kept until the gate is asked again."""
    try:
        output = op.run(ctx, inp)
    except (DomainError, ReadUnavailable) as e:
        return _Raised(e)
    return _Ran(output, ctx.ledger_version)


def _run_joined(op: Op[Any, Any], ctx: OpContext, inp: BaseModel, mark_started: Callable[[], None]) -> _Outcome:
    ctx.on_started = mark_started
    return _run(op, ctx, inp)


def _not_open(exception: Exception) -> bool:
    return isinstance(exception, DomainError) and exception.code == ErrorCode.WORKSPACE_NOT_OPEN
