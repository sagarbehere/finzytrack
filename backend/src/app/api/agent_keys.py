"""The AI app keys' routes, the window's only (S0323, BL-0518 K1a; `design/specs/verticals/S-K-ai-app-keys.md` §3, §8;
ADR-0040 note of 2026-12-13). Routes, not registry operations (the design's §8: a key is an app file with no plan).

- `GET /api/app/agents/keys`: the list (`state` "ok", or why there is none: "damaged", "newer", "unreadable",
  "shared"), each key with its name, level, limit and dates, **never its fingerprint**.
- `POST /api/app/agents/keys` with `{name, may, per_hour}`: a new key. The answer carries the key **once**
  (`Cache-Control: no-store`) and Claude Desktop's config for this install with the key in `env` (`FINZYTRACK_KEY`,
  §4.1); nothing keeps it.
- `POST /api/app/agents/keys/{id}` with any of `{name, may, per_hour}`: rename, change the level or the limit (a body
  that changes nothing, `{}` included, writes nothing and answers the key as it is).
- `POST /api/app/agents/keys/{id}/revoke`; `POST /api/app/agents/keys/{id}/remove` (a revoked key only).

The store (`app.platform.agent_keys.AgentKeys`) does the work on a worker thread (its writes block); its refusals and
failed writes are the registry's codes: `AGENT_KEYS_UNAVAILABLE {why}`, `AGENT_KEYS_FULL`, `AGENT_KEY_NAME_TAKEN`,
`AGENT_KEY_UNKNOWN`, `AGENT_KEY_REVOKED`, `AGENT_KEY_NOT_REVOKED`, `AGENT_KEYS_NOT_SAVED` (a create or remove that
changed nothing), `AGENT_KEY_BLOCKED` (a change whose write failed: the key is refused until the app restarts),
`AGENT_KEY_REVOKE_NOT_SAVED` (the same for a revoke, in a revoke's words: the key works again after a restart unless
the revoke is tried again; S0323 round 1, RT-4). A name or a limit out of bounds is `VALIDATION_FAILED` before the
store is asked.

Only the window reaches them: the caller gate admits the agent token on `POST /mcp` only (`app.api.callers`), so an AI
app can never make or change a key. Nothing here is logged, and the key is never in a URL (INV-23).
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Path, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import AfterValidator, BaseModel, Field, StrictInt, StrictStr

from app.api.container import ApiContainer
from app.api.envelope import Envelope, context_of, ok
from app.api.scope import declare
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

URL = "/api/app/agents/keys"
ID = r"^[A-Za-z0-9_-]{11}$"

type May = Literal["read", "change"]
type ListState = Literal["ok", "damaged", "newer", "unreadable", "shared"]


def _name(name: str) -> str:
    if not valid_name(name):
        msg = f"1 to {NAME_MOST} printable characters, with no space at either end"
        raise ValueError(msg)
    return name


type KeyName = Annotated[StrictStr, AfterValidator(_name)]
type PerHour = Annotated[StrictInt, Field(ge=1, le=PER_HOUR_MOST)]
type KeyId = Annotated[str, Path(pattern=ID)]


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

    name: KeyName
    may: May
    per_hour: PerHour = PER_HOUR_DEFAULT


class AgentKeyChange(BaseModel, frozen=True, extra="forbid"):
    """Any of the key's name, level and changes per hour."""

    name: KeyName | None = None
    may: May | None = None
    per_hour: PerHour | None = None


class CreatedAgentKey(BaseModel, frozen=True):
    """The new key, told once: `key` and the config holding it are kept nowhere."""

    entry: AgentKeyView
    key: str
    desktop_config: str


class ChangedAgentKey(BaseModel, frozen=True):
    """The key as the list holds it now; None after a remove."""

    entry: AgentKeyView | None


def _view(container: ApiContainer, e: KeyEntry) -> AgentKeyView:
    return AgentKeyView(
        id=e.id,
        name=e.name,
        may=e.may,
        per_hour=e.per_hour,
        created_at=e.created_at,
        last_used_on=e.last_used_on,
        last_seen_as=e.last_seen_as,
        revoked_at=e.revoked_at,
        blocked=container.agent_keys.blocked(e.id),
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


def _data(container: ApiContainer) -> AgentKeysData:
    state = container.agent_keys.state()
    keys = [_view(container, e) for e in state] if isinstance(state, tuple) else []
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
        case _:  # name_invalid, per_hour: the route's own validation refuses them first
            return error(ErrorCode.VALIDATION_FAILED)


def _changed(
    container: ApiContainer, outcome: Outcome, blocked: ErrorCode = ErrorCode.AGENT_KEY_BLOCKED
) -> ChangedAgentKey:
    match outcome:
        case Made(entry=entry):
            return ChangedAgentKey(entry=None if entry is None else _view(container, entry))
        case Refused(why=why):
            raise _refusal(why)
        case NotSaved():
            raise error(ErrorCode.AGENT_KEYS_NOT_SAVED)
        case Blocked():
            raise error(blocked)
        case Created():  # a change never creates
            raise error(ErrorCode.INTERNAL)


def _create(container: ApiContainer, new: NewAgentKey) -> CreatedAgentKey:
    outcome = container.agent_keys.create(new.name, new.may, new.per_hour)
    if isinstance(outcome, Created):
        return CreatedAgentKey(
            entry=_view(container, outcome.entry),
            key=outcome.key,
            desktop_config=container.bridge.desktop_config(key=outcome.key),
        )
    _changed(container, outcome)  # raises
    raise error(ErrorCode.INTERNAL)  # pragma: no cover (a create answers Created or a refusal)


def _change(container: ApiContainer, key_id: str, change: AgentKeyChange) -> ChangedAgentKey:
    return _changed(
        container, container.agent_keys.change(key_id, name=change.name, may=change.may, per_hour=change.per_hour)
    )


def _revoke(container: ApiContainer, key_id: str) -> ChangedAgentKey:
    return _changed(container, container.agent_keys.revoke(key_id), ErrorCode.AGENT_KEY_REVOKE_NOT_SAVED)


def _remove(container: ApiContainer, key_id: str) -> ChangedAgentKey:
    return _changed(container, container.agent_keys.remove(key_id))


def agent_keys_router() -> APIRouter:
    router = APIRouter()

    @router.get(URL, openapi_extra=declare("app"))
    async def agent_keys(request: Request) -> Envelope[AgentKeysData]:
        return ok(request, await run_in_threadpool(_data, context_of(request).container))

    @router.post(URL, openapi_extra=declare("app", "config"))
    async def create_agent_key(request: Request, response: Response, body: NewAgentKey) -> Envelope[CreatedAgentKey]:
        response.headers["Cache-Control"] = "no-store"
        return ok(request, await run_in_threadpool(_create, context_of(request).container, body))

    @router.post(URL + "/{key_id}", openapi_extra=declare("app", "config"))
    async def change_agent_key(request: Request, key_id: KeyId, body: AgentKeyChange) -> Envelope[ChangedAgentKey]:
        return ok(request, await run_in_threadpool(_change, context_of(request).container, key_id, body))

    @router.post(URL + "/{key_id}/revoke", openapi_extra=declare("app", "config"))
    async def revoke_agent_key(request: Request, key_id: KeyId) -> Envelope[ChangedAgentKey]:
        return ok(request, await run_in_threadpool(_revoke, context_of(request).container, key_id))

    @router.post(URL + "/{key_id}/remove", openapi_extra=declare("app", "config"))
    async def remove_agent_key(request: Request, key_id: KeyId) -> Envelope[ChangedAgentKey]:
        return ok(request, await run_in_threadpool(_remove, context_of(request).container, key_id))

    return router
