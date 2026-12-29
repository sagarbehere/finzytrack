"""Who calls: the one `Caller`, its kind and its codec (S1035, BL-1037; shared-layer §2.1; S-K §10).

A **caller** is the window, an outside AI app over MCP (`agent`) or the built-in assistant; `conversation` its thread,
if any (the caller's text, untrusted). **An AI app is its key** (S1006, K1c): `key` is the id of the key the list
admitted at the MCP route (`app.api.mcp_route`; the dispatcher checks it again), never a secret, and `client` is only a
name shown: the key's name at the call (chosen by the user), or for a record or session written before keys the name
the app claimed. **Identity** is `identity()`, `(kind, key, conversation)`, and whether two callers are the same is
`same`, never the name. The dataclass's own `==` still compares every field, the name too, so a record's round trip
keeps its name (S1006 D1); `tests/architecture/test_caller_identity.py` refuses `==` between callers.

**The codec** is the one the activity trail (`app.platform.trail`, its format 3) and the session store
(`app.platform.sessions`, its format 2) write and read a caller with: `caller_json` writes an object of exactly
`kind`, `client`, `conversation` and `key`; `caller_of` reads that shape strictly and raises `BadCaller` for anything
else: another member set, a kind outside `KINDS`, a name or conversation that is not text UTF-8 can write (a lone
surrogate, which JSON's escape can carry; S0297), a key that is not `ID_PATTERN`'s shape or on a caller
that is not an `agent`. A store's older shapes (the trail's format 1-2 caller with no key, the session's format-1
owner list) are adapted to this object by their store and read through it.

**What a kind means** is read here only (S1048, BL-1138; `tests/architecture/test_caller_kind_reads.py`): every other
module asks `is_ai_caller` (an AI: an outside AI app or the built-in assistant, every kind but the window's) or
`is_ai_app` (an outside AI app over MCP: its key, the "Allow AI apps" switch, the key's changes per hour and level,
which the built-in assistant is outside of). L-assistant reviews each `is_ai_app` rule where it is named.

The kind literal is written here only (`tests/architecture/test_one_caller.py`). `CallerKind` is a plain alias, not a
`type` statement, so a Pydantic model that names it keeps the inline enum in the API's schema.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal, cast

__all__ = [
    "ID_PATTERN",
    "KEY_ID_PATTERN",
    "KINDS",
    "WINDOW",
    "BadCaller",
    "Caller",
    "CallerJson",
    "CallerKind",
    "caller_json",
    "caller_of",
    "is_ai_app",
    "is_ai_caller",
]

CallerKind = Literal["window", "agent", "assistant"]
KINDS: Final[frozenset[str]] = frozenset({"window", "agent", "assistant"})
"""`CallerKind`'s values (written out: the globals check takes no call it does not know; a test holds them equal)."""
MEMBERS: Final = frozenset({"kind", "client", "conversation", "key"})
KEY_ID_PATTERN: Final = r"^[A-Za-z0-9_-]{11}$"
"""An AI app's key id as an input's pattern (S1006: `changes.list`'s `key`); `ID_PATTERN` reads it with `fullmatch`.
Defined here, with the caller it identifies, so this module stays pure; `app.platform.agent_keys` uses it."""
ID_PATTERN: Final = re.compile(r"[A-Za-z0-9_-]{11}")
"""An AI app's key id (not secret: it finds the key's entry), read only with `fullmatch`."""

type CallerJson = dict[str, str | None]


@dataclass(frozen=True, slots=True)
class Caller:
    """Who calls (the module's docstring)."""

    kind: CallerKind
    client: str | None = None
    conversation: str | None = None
    key: str | None = None

    def identity(self) -> tuple[CallerKind, str | None, str | None]:
        """Who this caller is: its kind, its key and its conversation, whatever its name (S1006)."""
        return (self.kind, self.key, self.conversation)

    def same(self, other: Caller) -> bool:
        """Whether `other` is this very caller (`identity`)."""
        return self.identity() == other.identity()


WINDOW: Final = Caller("window")


def is_ai_caller(c: Caller) -> bool:
    """Whether an AI calls: an outside AI app or the built-in assistant, never the person at the window. A kind added
    later is an AI unless it is the window's (the restricted side; INV-22)."""
    return c.kind != "window"


def is_ai_app(c: Caller) -> bool:
    """Whether an outside AI app calls, over MCP (`agent`): the caller a key, the "Allow AI apps" switch and the key's
    limit and level apply to. The built-in assistant is an AI caller (`is_ai_caller`) but not an AI app. True for
    `agent` only, so a kind added later is not an AI app for the key, switch, level and rate rules: whoever adds a kind
    (L-assistant's AS1a for the assistant) decides those rules for it."""
    return c.kind == "agent"


class BadCaller(ValueError):
    """A value that is not a caller as `caller_json` writes it."""


def caller_json(c: Caller) -> CallerJson:
    """The caller as the trail and the session store write it."""
    return {"kind": c.kind, "client": c.client, "conversation": c.conversation, "key": c.key}


def caller_of(v: object) -> Caller:
    """A caller as `caller_json` wrote it, or `BadCaller` (the module's docstring)."""
    if not isinstance(v, Mapping):
        raise BadCaller
    o = cast("Mapping[object, object]", v)
    if frozenset(o) != MEMBERS:
        raise BadCaller
    kind = o["kind"]
    if not isinstance(kind, str) or kind not in KINDS:
        raise BadCaller
    key = _text(o["key"])
    if key is not None and (kind != "agent" or ID_PATTERN.fullmatch(key) is None):
        raise BadCaller
    return Caller(cast("CallerKind", kind), _text(o["client"]), _text(o["conversation"]), key)


def _text(v: object) -> str | None:
    """None, or a text UTF-8 can write."""
    if v is None:
        return None
    if not isinstance(v, str):
        raise BadCaller
    if not v.isascii():
        try:
            v.encode("utf-8")
        except UnicodeEncodeError:
            raise BadCaller from None
    return v
