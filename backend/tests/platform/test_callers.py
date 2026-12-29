"""The one caller (`app.platform.callers`; S1035, BL-1037; shared-layer §2.1; S-K §10).

Spec: who calls is one `Caller` (kind, client, conversation, key); its identity is `(kind, key, conversation)`, never
the name (`client`); the activity trail and the session store write a caller with one codec, `caller_json`, and read
it with one strict reader, `caller_of`, which refuses any other shape (INV-22: a caller that does not read is damage).
"""

from __future__ import annotations

import json
from typing import Any, get_args

import pytest

from app.platform.callers import (
    KINDS,
    WINDOW,
    BadCaller,
    Caller,
    CallerKind,
    caller_json,
    caller_of,
    is_ai_app,
    is_ai_caller,
)

pytestmark = [pytest.mark.inv("INV-22")]

KEY = "AbCdEfGh-_1"
AGENT = Caller("agent", "Claude Desktop", "conv-1", KEY)


def test_the_kinds_are_the_literals_values() -> None:
    assert frozenset(get_args(CallerKind)) == KINDS == {"window", "agent", "assistant"}
    assert Caller("window") == WINDOW


@pytest.mark.parametrize(
    ("caller", "ai", "app"),
    [
        (WINDOW, False, False),
        (Caller("window", "a name", "c", None), False, False),
        (AGENT, True, True),
        (Caller("agent"), True, True),
        (Caller("assistant", None, "chat-7"), True, False),
    ],
)
def test_an_ai_caller_is_anything_but_the_window_and_an_ai_app_is_an_agent(caller: Caller, ai: bool, app: bool) -> None:
    """S1048 (BL-1138): `is_ai_caller` takes the built-in assistant with the outside AI apps (the AI side of a rule);
    `is_ai_app` only an outside AI app over MCP (keys, the "Allow AI apps" switch, the key's limit and level)."""
    assert is_ai_caller(caller) is ai
    assert is_ai_app(caller) is app


def test_every_kind_has_its_reading() -> None:
    """A kind added to `CallerKind` is an AI caller unless it is the window (the restricted side, INV-22)."""
    assert {k for k in KINDS if not is_ai_caller(Caller(k))} == {"window"}  # pyright: ignore[reportArgumentType]
    assert {k for k in KINDS if is_ai_app(Caller(k))} == {"agent"}  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    "caller",
    [WINDOW, AGENT, Caller("agent"), Caller("assistant", None, "chat-7"), Caller("agent", "Ünïcødé ☃", None, KEY)],
    ids=["window", "keyed agent", "keyless agent", "assistant", "non-ASCII name"],
)
def test_a_caller_reads_back_as_written(caller: Caller) -> None:
    written = caller_json(caller)
    assert written == {
        "kind": caller.kind,
        "client": caller.client,
        "conversation": caller.conversation,
        "key": caller.key,
    }
    assert caller_of(json.loads(json.dumps(written))) == caller


def test_identity_is_kind_key_and_conversation_never_the_name() -> None:
    assert AGENT.identity() == ("agent", KEY, "conv-1")
    renamed = Caller("agent", "Ledger helper", "conv-1", KEY)
    assert AGENT.same(renamed)
    assert renamed != AGENT  # the dataclass's == still compares the name (a record's round trip keeps it)
    assert not AGENT.same(Caller("agent", "Claude Desktop", "conv-1", "ZyXwVuTs012"))
    assert not AGENT.same(Caller("agent", "Claude Desktop", "conv-2", KEY))
    assert not AGENT.same(Caller("assistant", "Claude Desktop", "conv-1", None))
    assert not Caller("agent", None, None).same(Caller("agent", None, ""))  # "" is a conversation, not none


def _with(**change: Any) -> dict[str, Any]:
    return {**caller_json(AGENT), **change}


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(None, id="null"),
        pytest.param(["agent", "A", None, KEY], id="a list"),
        pytest.param("agent", id="a text"),
        pytest.param({"kind": "agent", "client": "A", "conversation": None}, id="no key member"),
        pytest.param(_with(extra=1), id="an extra member"),
        pytest.param(_with(kind="robot"), id="an unknown kind"),
        pytest.param(_with(kind=None), id="no kind"),
        pytest.param(_with(client=7), id="a number for the name"),
        pytest.param(_with(conversation=["c"]), id="a list for the conversation"),
        pytest.param(_with(client="\ud800"), id="a lone surrogate in the name"),
        pytest.param(_with(conversation="\udfff"), id="a lone surrogate in the conversation"),
        pytest.param(_with(kind="window"), id="a window with a key"),
        pytest.param(_with(kind="assistant"), id="an assistant with a key"),
        pytest.param(_with(key="not a key id"), id="a key of another shape"),
        pytest.param(_with(key="AbCdEfGh-_12"), id="a key one too long"),
        pytest.param(_with(key=KEY + "\n"), id="a key with a line break after it"),
        pytest.param(_with(key=7), id="a number for the key"),
    ],
)
def test_a_caller_of_another_shape_is_refused(raw: object) -> None:
    """Must not pass: each shape read as a caller."""
    with pytest.raises(BadCaller):
        caller_of(raw)
