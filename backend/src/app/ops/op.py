"""An operation, declared as data (ADR-0073 decision 1; `design/specs/shared-layer.md` §2.1; S0228).

Every durable action and read of the backend is an `Op`: named by what it does in the domain, versioned, of one kind,
in one scope, with Pydantic input and output models (their `x-ft-type` annotations survive into every client) and the
error codes it may raise. Its `run` is a plain function over an `OpContext` (`app.ops.context`), never a FastAPI or MCP
object, so the HTTP route, the MCP tool and the built-in assistant are generated from the same declaration
(`app.api.ops_routes`; the MCP adapter in S-M). A slice declares its operations in `<slice>/operations.py` and the
composition root lists them in one explicit tuple (`app.main.REGISTRY`, checked by `app.ops.registry.Registry`).

The fields are frozen (shared-layer §2.1): `name` (`area.verb[_object]`), `version`, `kind` (closed: `query`, `propose`,
`stage`, `apply`), `scope` (`ledger`, `config`, `app`, `trail`: the change log's reads, S1057), `input`, `output`,
`errors`, `agents`, `run`; `idempotent` follows from the kind. Ten fields this file adds, each a policy the registry
checks (the third, `queues`, S0307: the queue keys a stage on staged state runs in, `app.workspaces.queues`; the fourth,
`own_answers`, S0307 fix round 1: a stage whose state keeps the answers its repeats get, else the kernel's answer book
does, `app.workspaces.answers`; the fifth, `agents_at_once`, S0311: how many agent calls of it may run at once; the
sixth, `declared_writes`, S1038 below; the seventh, `answer_book`, S1506: false for a window-only stage whose repeat
keeps nothing of the call; the eighth, `stops_when_left`, S2517: a long read that ends once its client has gone;
`agent_heap_group`, S2520: the operations that share the slots of `agents_at_once`; and `newest_only`, S1537: a read
of which the window's newer call ends its older one):

- `transport`: a `query` is served as `GET` with its flat input in the query string, unless it carries free text that
  does not belong in a URL (`query.sql`), declared `"post"`: `POST` with `x-ft-writes: none` (§2.3);
- `joined`: concurrent calls of the same open share one run until it marks itself started (`OpContext.started`), so a
  burst of requests holds at most two worker threads (S0205 verifier V1: the focus check, `workspace.version`). Only
  an operation with no input fields may be joined (every caller asks the same question), and only one per registry,
  since the open workspace's container holds one join (`app.workspaces.containers.CheckJoin`);
- `declared_writes` (S1038, BL-1036, Θ2 P1; the owner's OQ-1 B, 2026-12-18: "every durable action is a registry
  operation, marked window-only or AI-allowed; AI-allowed ones propose and apply with their trail entry and Undo"):
  `config` for a stage that writes an app or workspace config file directly, with no plan (the AI apps' switch and
  keys, `app.agents`; since S1513 also the stages of `app.ai` and `app.secrets`; later L-assistant's
  `settings.app.set`, L-workspaces' `workspaces.rename`). The registry admits it only on a window-only stage
  (`agents=False`); a config write an AI may make goes through propose and `changes.apply` (BL-1134). `trail` (S1057,
  BL-1043; owner, 2026-12-29: "Declared scope + afterWrite (Rec.)") for a workspace stage that changes only the change
  log (Mark as reviewed, Set aside damaged records): the window's one refresh after a write reads the log again for it.
  `writes` (`x-ft-writes`) is `ledger` for the apply, else what is declared.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal

from pydantic import BaseModel

from app.platform.callers import Caller
from app.platform.errors import ErrorCode

if TYPE_CHECKING:
    from app.ops.context import OpContext

__all__ = [
    "APP_ERRORS",
    "WORKSPACE_ERRORS",
    "DeclaredWrites",
    "Kind",
    "NoInput",
    "Op",
    "Scope",
    "Transport",
    "WrongTool",
    "implied_errors",
    "propose",
    "query",
    "stage",
]

type Kind = Literal["query", "propose", "stage", "apply"]
type Scope = Literal["ledger", "config", "app", "trail"]
type Transport = Literal["get", "post"]
type DeclaredWrites = Literal["none", "config", "trail"]

APP_ERRORS: Final = frozenset({ErrorCode.VALIDATION_FAILED, ErrorCode.INTERNAL})
"""What every operation may answer: its input refused, or a fault of ours."""
WORKSPACE_ERRORS: Final = frozenset(
    {
        ErrorCode.VALIDATION_FAILED,
        ErrorCode.INTERNAL,
        ErrorCode.WORKSPACE_UNKNOWN,
        ErrorCode.WORKSPACE_NOT_OPEN,
        ErrorCode.MIRROR_UNAVAILABLE,
    }
)
"""What a workspace operation also may answer: the gate's refusals, and "try again" when its open ended during the
run (S0204)."""


def implied_errors(scope: Scope) -> frozenset[str]:
    """The codes the dispatcher itself may answer for an operation of `scope`, declared for it (shared-layer §2.1:
    `errors` are the operation's own)."""
    return APP_ERRORS if scope == "app" else WORKSPACE_ERRORS


class NoInput(BaseModel, frozen=True, extra="forbid"):
    """The input of an operation that takes none (besides the workspace in its address)."""


@dataclass(frozen=True, slots=True)
class WrongTool:
    """A call that wanted another tool's job (S0333, BL-0625; shared-layer §4.6 item 2): when the raw input of a call
    has a top-level key among `keys`, the dispatcher refuses it with `code` before validating it. `job` is the job the
    caller wanted (a key of `app.mcp.jobs.JOBS`); `code`'s registry entry names that job's tool in `see` and its
    `next_step` (held by `tests/mcp/test_tool_guidance.py`). Only a caller that sends a raw mapping reaches it (an
    agent; the window's routes validate their body first)."""

    keys: frozenset[str]
    code: ErrorCode
    job: str


@dataclass(frozen=True, slots=True)
class Op[I: BaseModel, O: BaseModel]:
    """One operation (the module's docstring)."""

    name: str
    version: int
    kind: Kind
    scope: Scope
    summary: str
    input: type[I]
    output: type[O]
    errors: tuple[ErrorCode, ...]
    run: Callable[[OpContext, I], O]
    agents: bool = True
    transport: Transport = "get"
    joined: bool = False
    queues: Callable[[Caller, I], tuple[str, ...]] | None = None
    """A stage on staged state names the queue keys it runs in (`app.workspaces.queues`, S0307): its session's, and
    its owner's creation key when it adds to the owner's count. None: the call takes no turn."""
    own_answers: bool = False
    """A stage whose state keeps the answer of each applied `request_id` (the session store's answer files, S0307):
    its repeats are its own. False: the dispatcher answers a stage's repeats from the kernel's answer book."""
    agents_at_once: int | None = None
    """S0311 (BL-0395): at most this many agent calls of it run at once, inside the MCP server's bound of all agent
    calls (`app.mcp.server`); another is `BUSY` (retryable), nothing started. None: only the server's bound. The
    window's calls are never counted."""
    agent_heap_group: str | None = None
    """S2520 (BL-0631; B-core B.7): the operations of one name share the `agents_at_once` slots each of them states:
    an agent call of one is `BUSY` while the slots are taken by another. None: the operation counts alone."""
    use_for: tuple[str, ...] = ()
    """S0333 (BL-0625; shared-layer §4.6 item 1): the jobs it does, keys of `app.mcp.jobs.JOBS`; each job has one
    owning tool. The MCP tool's description is rendered from them (`app.mcp.jobs.describe`)."""
    not_for: tuple[str, ...] = ()
    """S0333: the jobs a caller might mistake it for, each owned by another tool (or planned), only for a real
    confusion (conventions §7)."""
    wrong_tool: tuple[WrongTool, ...] = ()
    """S0333: the inputs that show the caller wanted another tool's job, refused before validation."""
    answer_book: bool = True
    """S1506 (A-email-import B.3 "Departures" (a), T23; shared-layer §2.8 "Named exemptions"): False for a stage whose
    repeat must keep no answer and no request digest (`secrets.set`, `secrets.clear`: a repeat writes the same value
    again, and a digest of a password is a guessable hash); it runs again on a repeat. Only a stage declares it."""
    declared_writes: DeclaredWrites = "none"
    """S1038 (the module's docstring): `config` for a window-only stage that writes a config file directly; `trail`
    (S1057) for a workspace stage that changes only the change log."""
    stops_when_left: bool = False
    """S2517 (B-core BC6b; shared-layer §2.1): a read that asks `OpContext.left()` and ends once its client has gone.
    Only a query declares it: a write that started runs to its end whether or not anybody waits for its answer."""
    newest_only: bool = False
    """S1537 (A-import T7; shared-layer §2.1): a long read that asks `OpContext.replaced()` and ends once the
    window has called it again; its answer then is a refusal of its own that says so. An AI's call is never ended for
    another one (`app.workspaces.newest_calls` says why). Only a workspace's query that
    also declares `stops_when_left` declares it."""

    @property
    def idempotent(self) -> bool:
        """From the kind (§2.1): a query reads; a stage is keyed by its session; a repeated apply answers the change's
        status; only a propose makes a new plan on each call."""
        return self.kind != "propose"

    @property
    def method(self) -> Literal["GET", "POST"]:
        return "GET" if self.kind == "query" and self.transport == "get" else "POST"

    @property
    def writes(self) -> Literal["ledger", "config", "trail", "none"]:
        """What a successful call changes (`x-ft-writes`): only `changes.apply` writes a ledger (§2.1); a window-only
        stage that declares it writes config (S1038); a workspace stage that declares it writes the change log
        (S1057)."""
        return "ledger" if self.kind == "apply" else self.declared_writes

    @property
    def mcp_name(self) -> str:
        """The MCP tool's name: the op's name with `.` as `_` (§2.3)."""
        return self.name.replace(".", "_")

    @property
    def agent_slots(self) -> str:
        """What its agent calls are counted by: its group, else its own name (a group's name has no dot, so never
        another operation's)."""
        return self.agent_heap_group or self.name

    def all_errors(self) -> frozenset[str]:
        """Every code this operation may answer: its own and its scope's implied ones."""
        return implied_errors(self.scope) | frozenset(self.errors)


def query[I: BaseModel, O: BaseModel](
    *,
    name: str,
    version: int,
    scope: Scope,
    summary: str,
    input: type[I],
    output: type[O],
    errors: tuple[ErrorCode, ...],
    run: Callable[[OpContext, I], O],
    agents: bool = True,
    transport: Transport = "get",
    joined: bool = False,
    agents_at_once: int | None = None,
    use_for: tuple[str, ...] = (),
    not_for: tuple[str, ...] = (),
    wrong_tool: tuple[WrongTool, ...] = (),
    stops_when_left: bool = False,
    agent_heap_group: str | None = None,
    newest_only: bool = False,
) -> Op[I, O]:
    """A `query` operation: reads the mirror or config, no effect (§2.1)."""
    return Op(
        name,
        version,
        "query",
        scope,
        summary,
        input,
        output,
        errors,
        run,
        agents,
        transport,
        joined,
        agents_at_once=agents_at_once,
        use_for=use_for,
        not_for=not_for,
        wrong_tool=wrong_tool,
        stops_when_left=stops_when_left,
        agent_heap_group=agent_heap_group,
        newest_only=newest_only,
    )


def propose[I: BaseModel, O: BaseModel](
    *,
    name: str,
    version: int,
    scope: Scope,
    summary: str,
    input: type[I],
    output: type[O],
    errors: tuple[ErrorCode, ...],
    run: Callable[[OpContext, I], O],
    agents: bool = True,
    use_for: tuple[str, ...] = (),
    not_for: tuple[str, ...] = (),
    wrong_tool: tuple[WrongTool, ...] = (),
) -> Op[I, O]:
    """A `propose` operation: makes a plan and writes nothing (§2.1; S0236). It is served as `POST` with
    `x-ft-writes: none`, each call makes a new plan (not idempotent), and only `changes.apply` naming the plan may
    write (INV-13; S-W1b)."""
    return Op(
        name,
        version,
        "propose",
        scope,
        summary,
        input,
        output,
        errors,
        run,
        agents,
        use_for=use_for,
        not_for=not_for,
        wrong_tool=wrong_tool,
    )


def stage[I: BaseModel, O: BaseModel](
    *,
    name: str,
    version: int,
    scope: Scope,
    summary: str,
    input: type[I],
    output: type[O],
    errors: tuple[ErrorCode, ...],
    run: Callable[[OpContext, I], O],
    agents: bool = True,
    queues: Callable[[Caller, I], tuple[str, ...]] | None = None,
    own_answers: bool = False,
    use_for: tuple[str, ...] = (),
    not_for: tuple[str, ...] = (),
    wrong_tool: tuple[WrongTool, ...] = (),
    answer_book: bool = True,
    writes: DeclaredWrites = "none",
) -> Op[I, O]:
    """A `stage` operation: machine-local working state (§2.1), or, declared `writes="config"` and window-only, a
    direct write of a config file with no plan (S1038), or, declared `writes="trail"`, a change of the workspace's
    change log alone (S1057). Its input has a required `request_id` (§2.8, B-J13; the
    registry refuses one without): in a workspace, a repeat answers the first result and changes nothing; an app
    stage has no answer book yet, and one declared `answer_book=False` (S1506) keeps nothing of the call, so a repeat
    of either runs again (`app.ops.fields.RerunRequestId`)."""
    return Op(
        name,
        version,
        "stage",
        scope,
        summary,
        input,
        output,
        errors,
        run,
        agents,
        queues=queues,
        own_answers=own_answers,
        use_for=use_for,
        not_for=not_for,
        wrong_tool=wrong_tool,
        answer_book=answer_book,
        declared_writes=writes,
    )
