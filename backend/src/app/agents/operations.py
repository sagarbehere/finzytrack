"""The AI apps' switch and keys, the window's operations alone (S1038, BL-1036, Θ2 P1; the owner's OQ-1 B, 2026-12-18:
"every durable action is a registry operation, marked window-only or AI-allowed"). Before S1038 these were the hand
routes `/api/app/agents` (S0248, BL-0392; shared-layer §4.2) and `/api/app/agents/keys…` (S0323, BL-0518 K1a;
`design/specs/verticals/S-K-ai-app-keys.md` §3, §8); their behaviour, refusals and words are unchanged.

- **`agents.get`** (query): the switch in force and the one-time setup for Claude Desktop, its config with the
  bridge's command for this install (JSON text the window shows with a Copy button).
- **`agents.allow {request_id, allowed}`** (stage, writes config): turns it on or off (`allowed` a JSON boolean,
  nothing else). `agents.json` is written whole (`AgentSwitch.turn`) and the switch in memory follows, so the next
  agent call sees it at once. A write that failed answers `AGENT_SWITCH_NOT_SAVED`, and agents are off (INV-22).
- **`agents.keys.list`** (query): the keys (`state` "ok"), or why there is none ("damaged", "newer", "unreadable",
  "shared"); each key with its name, level, limit and dates, **never its fingerprint**.
- **`agents.keys.create {request_id, name, may, per_hour?}`**: a new key; the answer carries the key **once**, with
  Claude Desktop's config holding it in `env` (`FINZYTRACK_KEY`, S-K §4.1); nothing keeps it (an app stage has no
  answer book, so not even a repeat's: a repeat makes another key, as the route did).
- **`agents.keys.change {request_id, id, name?, may?, per_hour?}`**: rename, change the level or the limit (a change
  of nothing writes nothing and answers the key as it is).
- **`agents.keys.revoke {request_id, id}`**, **`agents.keys.remove {request_id, id}`** (a revoked key only).

The refusals and failed writes are the registry's codes: `AGENT_KEYS_UNAVAILABLE {why}`, `AGENT_KEYS_FULL`,
`AGENT_KEY_NAME_TAKEN`, `AGENT_KEY_UNKNOWN`, `AGENT_KEY_REVOKED`, `AGENT_KEY_NOT_REVOKED`, `AGENT_KEYS_NOT_SAVED` (a
create or remove that changed nothing), `AGENT_KEY_BLOCKED` (a change whose write failed: the key is refused until the
app restarts), `AGENT_KEY_REVOKE_NOT_SAVED` (the same for a revoke, in a revoke's words; S0323 round 1, RT-4). A name,
an id or a limit out of bounds is `VALIDATION_FAILED` before the store is asked.

**The window's alone** (`agents=False`): an AI app has no tool for any of them and its call is `OPERATION_UNKNOWN`, as
is the built-in assistant's, so no AI can turn its own access on or make, change, revoke or remove a key (INV-13); over
HTTP the caller gate admits the agent token on `POST /mcp` only. The writes declare `writes="config"` (`x-ft-writes`),
which the registry admits only on a window-only stage. Nothing here is logged; the key's id is in the body, never in a
URL, and the key never is (INV-23). Each run is on a worker thread (the dispatcher's), since the stores' writes block.
"""

from __future__ import annotations

from typing import Annotated, Any, Final, Literal

from pydantic import AfterValidator, BaseModel, Field, StrictBool, StrictInt, StrictStr

from app.ops.context import OpContext
from app.ops.fields import RerunRequestId
from app.ops.op import NoInput, Op
from app.ops.ports import AppPorts
from app.platform.agent_keys import (
    NAME_MOST,
    PER_HOUR_DEFAULT,
    PER_HOUR_MOST,
    Blocked,
    Created,
    KeyEntry,
    KeysDamaged,
    KeysNewer,
    KeysShared,
    KeysState,
    KeysUnreadable,
    Made,
    NotSaved,
    Outcome,
    Refused,
    valid_name,
)
from app.platform.errors import ErrorCode, error
from app.platform.errors.registry import AgentKeysUnavailableDetails

__all__ = ["OPERATIONS"]

ID: Final = r"^[A-Za-z0-9_-]{11}$"

type May = Literal["read", "change"]
type ListState = Literal["ok", "damaged", "newer", "unreadable", "shared"]


# -- agents.get, agents.allow -----------------------------------------------------------------------------------------


class AgentsData(BaseModel, frozen=True):
    """The switch in force, and Claude Desktop's config for this install (JSON text, to paste in its config file)."""

    allowed: bool
    desktop_config: str


class AgentsChoice(BaseModel, frozen=True, extra="forbid"):
    """The user's choice: allow outside AI agents, or not."""

    request_id: RerunRequestId
    allowed: StrictBool


def _agents(app: AppPorts) -> AgentsData:
    return AgentsData(allowed=app.agent_switch.allowed(), desktop_config=app.bridge.desktop_config())


def get_agents(ctx: OpContext, inp: NoInput) -> AgentsData:
    return _agents(ctx.app)


def allow_agents(ctx: OpContext, inp: AgentsChoice) -> AgentsData:
    if not ctx.app.agent_switch.turn(on=inp.allowed):
        raise error(ErrorCode.AGENT_SWITCH_NOT_SAVED)
    return _agents(ctx.app)


GET: Final[Op[Any, Any]] = Op(
    name="agents.get",
    version=1,
    kind="query",
    scope="app",
    summary="Whether AI apps may connect, and Claude Desktop's setup for this install. The window's alone.",
    input=NoInput,
    output=AgentsData,
    errors=(),
    run=get_agents,
    agents=False,
)
ALLOW: Final[Op[Any, Any]] = Op(
    name="agents.allow",
    version=1,
    kind="stage",
    scope="app",
    summary="Allow AI apps to connect, or stop allowing them. The window's alone.",
    input=AgentsChoice,
    output=AgentsData,
    errors=(ErrorCode.AGENT_SWITCH_NOT_SAVED,),
    run=allow_agents,
    agents=False,
    declared_writes="config",
)


# -- agents.keys.* ----------------------------------------------------------------------------------------------------


def _name(name: str) -> str:
    if not valid_name(name):
        msg = f"1 to {NAME_MOST} printable characters, with no space at either end"
        raise ValueError(msg)
    return name


type KeyName = Annotated[StrictStr, AfterValidator(_name)]
type PerHour = Annotated[StrictInt, Field(ge=1, le=PER_HOUR_MOST)]
type KeyId = Annotated[StrictStr, Field(pattern=ID)]


class AgentKeyView(BaseModel, frozen=True):
    """One AI app's key as the window shows it: never the key, never its fingerprint."""

    id: str
    name: str
    may: May
    per_hour: int
    created_at: str
    last_used_on: str | None
    last_seen_as: str | None
    revoked_at: str | None
    blocked: bool


class AgentKeysData(BaseModel, frozen=True):
    """The list (`state` "ok"), or why there is none (then `keys` is empty and every change is refused)."""

    state: ListState
    keys: list[AgentKeyView]


class NewAgentKey(BaseModel, frozen=True, extra="forbid"):
    """The new key's name, level and changes per hour."""

    request_id: RerunRequestId
    name: KeyName
    may: May
    per_hour: PerHour = PER_HOUR_DEFAULT


class AgentKeyChange(BaseModel, frozen=True, extra="forbid"):
    """The key, and any of its name, level and changes per hour."""

    request_id: RerunRequestId
    id: KeyId
    name: KeyName | None = None
    may: May | None = None
    per_hour: PerHour | None = None


class AgentKeyNamed(BaseModel, frozen=True, extra="forbid"):
    """The key to revoke or remove."""

    request_id: RerunRequestId
    id: KeyId


class CreatedAgentKey(BaseModel, frozen=True):
    """The new key, told once: `key` and the config holding it are kept nowhere."""

    entry: AgentKeyView
    key: str
    desktop_config: str


class ChangedAgentKey(BaseModel, frozen=True):
    """The key as the list holds it now; None after a remove."""

    entry: AgentKeyView | None


def _view(app: AppPorts, e: KeyEntry) -> AgentKeyView:
    return AgentKeyView(
        id=e.id,
        name=e.name,
        may=e.may,
        per_hour=e.per_hour,
        created_at=e.created_at,
        last_used_on=e.last_used_on,
        last_seen_as=e.last_seen_as,
        revoked_at=e.revoked_at,
        blocked=app.agent_keys.blocked(e.id),
    )


def _list_state(state: KeysState) -> ListState:
    match state:
        case tuple():
            return "ok"
        case KeysDamaged():
            return "damaged"
        case KeysNewer():
            return "newer"
        case KeysUnreadable():
            return "unreadable"
        case KeysShared():
            return "shared"


def list_keys(ctx: OpContext, inp: NoInput) -> AgentKeysData:
    state = ctx.app.agent_keys.state()
    keys = [_view(ctx.app, e) for e in state] if isinstance(state, tuple) else []
    return AgentKeysData(state=_list_state(state), keys=keys)


def _refusal(why: str) -> Exception:
    match why:
        case "damaged" | "newer" | "unreadable" | "shared":
            return error(ErrorCode.AGENT_KEYS_UNAVAILABLE, AgentKeysUnavailableDetails(why))
        case "full":
            return error(ErrorCode.AGENT_KEYS_FULL)
        case "name_taken":
            return error(ErrorCode.AGENT_KEY_NAME_TAKEN)
        case "unknown":
            return error(ErrorCode.AGENT_KEY_UNKNOWN)
        case "revoked":
            return error(ErrorCode.AGENT_KEY_REVOKED)
        case "not_revoked":
            return error(ErrorCode.AGENT_KEY_NOT_REVOKED)
        case _:  # name_invalid, per_hour: the input's own validation refuses them first
            return error(ErrorCode.VALIDATION_FAILED)


def _changed(app: AppPorts, outcome: Outcome, blocked: ErrorCode = ErrorCode.AGENT_KEY_BLOCKED) -> ChangedAgentKey:
    match outcome:
        case Made(entry=entry):
            return ChangedAgentKey(entry=None if entry is None else _view(app, entry))
        case Refused(why=why):
            raise _refusal(why)
        case NotSaved():
            raise error(ErrorCode.AGENT_KEYS_NOT_SAVED)
        case Blocked():
            raise error(blocked)
        case Created():  # a change never creates
            raise error(ErrorCode.INTERNAL)


def create_key(ctx: OpContext, inp: NewAgentKey) -> CreatedAgentKey:
    outcome = ctx.app.agent_keys.create(inp.name, inp.may, inp.per_hour)
    if isinstance(outcome, Created):
        return CreatedAgentKey(
            entry=_view(ctx.app, outcome.entry),
            key=outcome.key,
            desktop_config=ctx.app.bridge.desktop_config(key=outcome.key),
        )
    _changed(ctx.app, outcome)  # raises
    raise error(ErrorCode.INTERNAL)  # pragma: no cover (a create answers Created or a refusal)


def change_key(ctx: OpContext, inp: AgentKeyChange) -> ChangedAgentKey:
    outcome = ctx.app.agent_keys.change(inp.id, name=inp.name, may=inp.may, per_hour=inp.per_hour)
    return _changed(ctx.app, outcome)


def revoke_key(ctx: OpContext, inp: AgentKeyNamed) -> ChangedAgentKey:
    return _changed(ctx.app, ctx.app.agent_keys.revoke(inp.id), ErrorCode.AGENT_KEY_REVOKE_NOT_SAVED)


def remove_key(ctx: OpContext, inp: AgentKeyNamed) -> ChangedAgentKey:
    return _changed(ctx.app, ctx.app.agent_keys.remove(inp.id))


LIST_KEYS: Final[Op[Any, Any]] = Op(
    name="agents.keys.list",
    version=1,
    kind="query",
    scope="app",
    summary="The AI app keys, or why the list cannot be read. Never a key or its fingerprint. The window's alone.",
    input=NoInput,
    output=AgentKeysData,
    errors=(),
    run=list_keys,
    agents=False,
)
CREATE_KEY: Final[Op[Any, Any]] = Op(
    name="agents.keys.create",
    version=1,
    kind="stage",
    scope="app",
    summary="Make an AI app's key; the answer carries it once. The window's alone.",
    input=NewAgentKey,
    output=CreatedAgentKey,
    errors=(
        ErrorCode.AGENT_KEYS_UNAVAILABLE,
        ErrorCode.AGENT_KEYS_FULL,
        ErrorCode.AGENT_KEY_NAME_TAKEN,
        ErrorCode.AGENT_KEYS_NOT_SAVED,
    ),
    run=create_key,
    agents=False,
    declared_writes="config",
)
CHANGE_KEY: Final[Op[Any, Any]] = Op(
    name="agents.keys.change",
    version=1,
    kind="stage",
    scope="app",
    summary="Rename an AI app's key, or change its level or its changes per hour. The window's alone.",
    input=AgentKeyChange,
    output=ChangedAgentKey,
    errors=(
        ErrorCode.AGENT_KEYS_UNAVAILABLE,
        ErrorCode.AGENT_KEY_UNKNOWN,
        ErrorCode.AGENT_KEY_REVOKED,
        ErrorCode.AGENT_KEY_NAME_TAKEN,
        ErrorCode.AGENT_KEY_BLOCKED,
    ),
    run=change_key,
    agents=False,
    declared_writes="config",
)
REVOKE_KEY: Final[Op[Any, Any]] = Op(
    name="agents.keys.revoke",
    version=1,
    kind="stage",
    scope="app",
    summary="Revoke an AI app's key: it stops working at once. The window's alone.",
    input=AgentKeyNamed,
    output=ChangedAgentKey,
    errors=(
        ErrorCode.AGENT_KEYS_UNAVAILABLE,
        ErrorCode.AGENT_KEY_UNKNOWN,
        ErrorCode.AGENT_KEY_REVOKED,
        ErrorCode.AGENT_KEY_REVOKE_NOT_SAVED,
    ),
    run=revoke_key,
    agents=False,
    declared_writes="config",
)
REMOVE_KEY: Final[Op[Any, Any]] = Op(
    name="agents.keys.remove",
    version=1,
    kind="stage",
    scope="app",
    summary="Remove a revoked AI app's key from the list. The window's alone.",
    input=AgentKeyNamed,
    output=ChangedAgentKey,
    errors=(
        ErrorCode.AGENT_KEYS_UNAVAILABLE,
        ErrorCode.AGENT_KEY_UNKNOWN,
        ErrorCode.AGENT_KEY_NOT_REVOKED,
        ErrorCode.AGENT_KEYS_NOT_SAVED,
    ),
    run=remove_key,
    agents=False,
    declared_writes="config",
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (GET, ALLOW, LIST_KEYS, CREATE_KEY, CHANGE_KEY, REVOKE_KEY, REMOVE_KEY)
