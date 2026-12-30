"""The `Llm` port's adapter (S1507; L-assistant §B.2, §B.7, T13-T15, T35; A-email-import EM11; ADR-0034).

Spec: `read` gives one answer of the caller's schema, from text and image parts; `converse` runs one chat turn with
tools one at a time and writes the AI SDK v7 stream through `emit`, its history opaque bytes; the key is read on a
worker thread and sent only to the model's own origin, only in the kind's auth header; every failure is one
`LlmFailed(why)` in fixed words that never carry the key or the provider's text. A scripted provider stands in for
the network (`tests/platform/llm_fakes.py`).
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, get_args, override

import anyio
import anyio.abc
import httpx2
import pytest
from pydantic import BaseModel

from app.domain.text import Secret
from app.platform.adapters.llm import MAX_ANSWER_BYTES, SENT_HEADERS, PydanticAiLlm
from app.platform.llm import Credentials, FailWhy, Image, Kind, Limits, LlmFailed, Text, Tool, Tuning, TurnResult, words
from app.platform.origin import Origin
from tests.platform.llm_fakes import (
    ANTHROPIC_ADDRESS,
    KEY_TEXT,
    LIMITS,
    OPENAI_ADDRESS,
    Call,
    Provider,
    Reply,
    collector,
    frames,
    model,
    provider,
)

pytestmark = [pytest.mark.cap("CAP-AI-PROVIDERS"), pytest.mark.inv("INV-23")]

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


class Row(BaseModel):
    payee: str
    amount: str


class Rows(BaseModel):
    rows: list[Row]


ANSWER = {"rows": [{"payee": "Cafe", "amount": "4.50"}]}


def key(origin: Origin) -> Credentials:
    return Credentials(Secret(KEY_TEXT))


def no_key(origin: Origin) -> Credentials:
    return Credentials()


def llm(p: Provider) -> PydanticAiLlm:
    return PydanticAiLlm(transport=p.transport)


def run[T](fn: Callable[..., Awaitable[T]], *args: object) -> T:
    return anyio.run(fn, *args)


async def read(p: Provider, m: Any = None, content: Any = None, k: Any = key, limits: Limits = LIMITS) -> Rows:
    return await llm(p).read(m or model(p.kind), k, "Read the rows.", content or [Text("Cafe 4.50")], Rows, limits)


def answer_reply(kind: Kind, tools: bool = True) -> Reply:
    if tools:
        return Reply(calls=(Call("final_result", ANSWER, "call_1"),))
    return Reply(text=json.dumps(ANSWER))


# --- read ---


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_read_answers_the_schema_through_a_tool_call(kind: Kind) -> None:
    p = provider(kind, answer_reply(kind))
    got = run(read, p)
    assert got == Rows.model_validate(ANSWER)
    assert len(p.seen) == 1
    assert p.seen[0].body.get("tools")  # the structured answer is a tool call


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_a_model_without_tools_reads_through_prompted_json(kind: Kind) -> None:
    p = provider(kind, answer_reply(kind, tools=False))
    got = run(read, p, model(kind, tools=False))
    assert got == Rows.model_validate(ANSWER)
    assert not p.seen[0].body.get("tools")


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_text_and_image_parts_reach_the_model(kind: Kind) -> None:
    p = provider(kind, answer_reply(kind))
    run(read, p, None, [Text("Line one"), Image(PNG, "image/png")])
    sent = json.dumps(p.seen[0].body)
    assert "Line one" in sent
    assert "iVBORw0KGgo" in sent  # the PNG's bytes, base64


def test_an_image_to_a_model_that_cannot_read_pictures_is_refused_before_anything() -> None:
    p = provider("openai", answer_reply("openai"))
    read_key: list[bool] = []

    def counting_key(origin: Origin) -> Credentials:
        read_key.append(True)
        return Credentials(Secret(KEY_TEXT))

    with pytest.raises(LlmFailed) as failed:
        run(read, p, model("openai", images=False), [Image(PNG, "image/png")], counting_key)
    assert failed.value.why == "cannot_read_images"
    assert str(failed.value) == "This model can't read pictures."
    assert p.seen == []
    assert read_key == []


def test_text_only_to_a_model_that_cannot_read_pictures_is_read() -> None:
    p = provider("openai", answer_reply("openai"))
    assert run(read, p, model("openai", images=False)) == Rows.model_validate(ANSWER)


def test_an_answer_that_does_not_match_the_schema_after_one_retry_is_bad_answer() -> None:
    wrong = Reply(calls=(Call("final_result", {"rows": "not a list"}, "call_1"),))
    wrong2 = Reply(calls=(Call("final_result", {"rows": "still not"}, "call_2"),))
    p = provider("openai", wrong, wrong2, answer_reply("openai"))
    with pytest.raises(LlmFailed) as failed:
        run(read, p)
    assert failed.value.why == "bad_answer"
    assert len(p.seen) == 2  # the answer and one retry, never a third request


def test_a_wrong_answer_then_a_right_one_is_read() -> None:
    wrong = Reply(calls=(Call("final_result", {"rows": "not a list"}, "call_1"),))
    p = provider("openai", wrong, answer_reply("openai"))
    assert run(read, p) == Rows.model_validate(ANSWER)


# --- the key ---


@pytest.mark.parametrize(
    ("kind", "header", "value"),
    [
        ("openai", "authorization", f"Bearer {KEY_TEXT}"),
        ("anthropic", "x-api-key", KEY_TEXT),
    ],
)
def test_the_key_goes_only_in_the_kinds_auth_header(kind: Kind, header: str, value: str) -> None:
    p = provider(kind, answer_reply(kind))
    run(read, p)
    seen = p.seen[0]
    assert seen.headers[header] == value
    others = [(k, v) for k, v in seen.raw_headers if k != header]
    assert all(KEY_TEXT not in v for _, v in others)
    assert KEY_TEXT not in json.dumps(seen.body)
    assert KEY_TEXT not in seen.url


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_no_key_sends_no_auth_header(kind: Kind) -> None:
    p = provider(kind, answer_reply(kind))
    run(read, p, None, None, no_key)
    names = {k for k, _ in p.seen[0].raw_headers}
    assert not names & {"authorization", "x-api-key", "api-key", "proxy-authorization", "cookie"}


def test_the_key_is_read_on_a_worker_thread() -> None:
    threads: list[threading.Thread] = []

    def reading_key(origin: Origin) -> Credentials:
        threads.append(threading.current_thread())
        return Credentials(Secret(KEY_TEXT))

    loop_thread: list[threading.Thread] = []

    async def main() -> None:
        loop_thread.append(threading.current_thread())
        await read(provider("openai", answer_reply("openai")), None, None, reading_key)

    anyio.run(main)
    assert len(threads) == 1
    assert threads[0] is not loop_thread[0]


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_the_environment_adds_nothing_to_the_request(
    kind: Kind, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    for name, value in {
        "OPENAI_API_KEY": "sk-env-openai",  # privacy-scan: allow secret-entropy (an invented key)
        "OPENAI_ORG_ID": "org-env",
        "OPENAI_PROJECT_ID": "proj-env",
        "OPENAI_BASE_URL": "https://env.example.test/v1",
        "OPENAI_CUSTOM_HEADERS": "Authorization: Bearer env-custom\nX-Env: yes",
        "ANTHROPIC_API_KEY": "sk-env-anthropic",  # privacy-scan: allow secret-entropy (an invented key)
        "ANTHROPIC_AUTH_TOKEN": "env-token",
        "ANTHROPIC_BASE_URL": "https://env.example.test",
        "ANTHROPIC_CUSTOM_HEADERS": "X-Env: yes\nAuthorization: Bearer env-custom",
        "HTTPS_PROXY": "http://proxy.example.test:3128",
        "NETRC": str(tmp_path / "netrc"),
    }.items():
        monkeypatch.setenv(name, value)
    (tmp_path / "netrc").write_text(
        "machine ai.example.test login u password netrc-pass\n"
        "machine claude.example.test login u password netrc-pass\n",
        encoding="utf-8",
    )
    p = provider(kind, answer_reply(kind))
    run(read, p)
    seen = p.seen[0]
    assert seen.url.startswith(OPENAI_ADDRESS if kind == "openai" else ANTHROPIC_ADDRESS)
    text = repr(seen.raw_headers)
    for leaked in ("env", "netrc", "proxy"):
        assert leaked not in text.lower(), text


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_only_six_non_secret_header_names_can_carry_the_environments_values(
    kind: Kind, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 2, R2-1 (a stated limit): the SDKs' `*_CUSTOM_HEADERS` variables may set a header the guard sends by name,
    so their value can reach the wire under `accept`, `anthropic-beta`, `anthropic-version`, `content-type`,
    `content-length` or `transfer-encoding` only (the last three can break the request's framing: the call then
    fails, nothing is disclosed); never under any other name, and never as the key or an auth header (each name of
    `SENT_HEADERS` and the auth names tried)."""
    names = [*sorted(SENT_HEADERS), "host", "authorization", "x-api-key", "api-key", "cookie", "proxy-authorization"]
    custom = "\n".join(f"{name}: ENV-{name}" for name in names)
    monkeypatch.setenv("OPENAI_CUSTOM_HEADERS", custom)
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", custom)
    p = provider(kind, answer_reply(kind))
    run(read, p)
    from_env = {name for name, value in p.seen[0].raw_headers if "ENV-" in value}
    assert from_env <= {
        "accept",
        "anthropic-beta",
        "anthropic-version",
        "content-type",
        "content-length",
        "transfer-encoding",
    }, from_env
    assert "user-agent" not in from_env  # the SDKs set their own
    auth = "x-api-key" if kind == "anthropic" else "authorization"
    assert dict(p.seen[0].raw_headers)[auth] == (KEY_TEXT if kind == "anthropic" else f"Bearer {KEY_TEXT}")


# --- the guard ---


def test_plain_http_to_another_computer_is_refused_before_the_key_is_read() -> None:
    p = provider("openai", answer_reply("openai"))
    read_key: list[bool] = []

    def counting_key(origin: Origin) -> Credentials:
        read_key.append(True)
        return Credentials(Secret(KEY_TEXT))

    for address in (
        "http://ai.example.test/v1",
        "http://192.168.1.5:1234/v1",
        "ftp://ai.example.test/v1",
        "not a url",
        "https://someone@ai.example.test/v1",  # a user name in the address
        "http://127.0.0.1.example.test/v1",
        "http://localhost.example.test/v1",
    ):
        with pytest.raises(LlmFailed) as failed:
            run(read, p, model("openai", address=address), None, counting_key)
        assert failed.value.why == "address_refused"
    assert p.seen == []
    assert read_key == []


@pytest.mark.parametrize("address", ["http://127.0.0.1:1234/v1", "http://localhost:11434/v1", "http://[::1]:8080/v1"])
def test_plain_http_to_this_computer_is_allowed(address: str) -> None:
    p = provider("openai", answer_reply("openai"))
    assert run(read, p, model("openai", address=address)) == Rows.model_validate(ANSWER)
    assert p.seen[0].url.startswith(address)


def test_a_redirect_is_not_followed() -> None:
    redirect = Reply(status=307, body=b"", headers={"location": "https://elsewhere.example.test/v1/chat/completions"})
    p = provider("openai", redirect, answer_reply("openai"))
    with pytest.raises(LlmFailed) as failed:
        run(read, p)
    assert failed.value.why == "provider_error"
    assert len(p.seen) == 1


def test_a_request_to_another_origin_is_refused_by_the_guard() -> None:
    from app.platform.adapters.llm import Guard, check_address

    p = provider("openai", answer_reply("openai"))
    origin = check_address(OPENAI_ADDRESS)
    assert origin is not None
    guard = Guard(p.transport(), origin, "openai", Credentials(Secret(KEY_TEXT)), LIMITS)

    async def main() -> None:
        async with httpx2.AsyncClient(transport=guard) as client:
            for url in (
                "https://elsewhere.example.test/v1/x",
                "http://ai.example.test/v1/x",
                "https://ai.example.test:444/v1",
            ):
                with pytest.raises(httpx2.TransportError):
                    await client.get(url)

    anyio.run(main)
    assert p.seen == []


def test_an_answer_larger_than_the_bound_is_cut_and_bad_answer() -> None:
    """A well-formed answer, streamed as the network streams it: just under the bound it is read, just over it is
    cut (a pre-read body would never pass the guard's stream, so the fake streams it)."""
    call = (Call("final_result", ANSWER, "call_1"),)
    under = provider("openai", Reply(calls=call, pad=MAX_ANSWER_BYTES - 4096))
    assert run(read, under) == Rows.model_validate(ANSWER)
    over = provider("openai", Reply(calls=call, pad=MAX_ANSWER_BYTES + 10))
    with pytest.raises(LlmFailed) as failed:
        run(read, over)
    assert failed.value.why == "bad_answer"


# --- failures ---


@pytest.mark.parametrize(
    ("status", "why"),
    [
        (401, "key_refused"),
        (403, "key_refused"),
        (429, "rate_limited"),
        (500, "provider_error"),
        (503, "provider_error"),
        (400, "provider_error"),
    ],
)
@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_status_answers_map_to_fixed_words(kind: Kind, status: int, why: str) -> None:
    echo = json.dumps({"error": {"message": f"Incorrect API key provided: {KEY_TEXT}", "type": "x"}}).encode()
    p = provider(kind, Reply(status=status, body=echo), Reply(status=status, body=echo))
    with pytest.raises(LlmFailed) as failed:
        run(read, p)
    assert failed.value.why == why
    assert str(failed.value) == words(failed.value.why)
    assert failed.value.__cause__ is None
    assert failed.value.__context__ is None
    assert len(p.seen) == 1  # no SDK retry


def test_failure_words_never_carry_the_key() -> None:
    for text in map(words, get_args(FailWhy.__value__)):
        assert KEY_TEXT not in text


def test_a_provider_that_cannot_be_reached_is_unreachable() -> None:
    def refused(request: httpx2.Request) -> httpx2.Response:
        msg = "connection refused"
        raise httpx2.ConnectError(msg, request=request)

    async def main() -> None:
        m = PydanticAiLlm(transport=lambda: httpx2.MockTransport(refused))
        with pytest.raises(LlmFailed) as failed:
            await m.read(model("openai"), key, "x", [Text("x")], Rows, LIMITS)
        assert failed.value.why == "unreachable"

    anyio.run(main)


def test_a_closed_port_on_this_computer_is_unreachable() -> None:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]  # closed again when the block ends: nothing listens there

    async def main() -> None:
        with pytest.raises(LlmFailed) as failed:
            await PydanticAiLlm().read(
                model("openai", address=f"http://127.0.0.1:{port}/v1"), key, "x", [Text("x")], Rows, LIMITS
            )
        assert failed.value.why == "unreachable"

    anyio.run(main)


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_a_provider_that_never_answers_times_out_after_the_wait(kind: Kind) -> None:
    p = provider(kind, Reply(hang="before"))

    async def main() -> None:
        with anyio.fail_after(5):
            with pytest.raises(LlmFailed) as failed:
                await read(p, None, None, key, Limits(wait=0.3))
        assert failed.value.why == "timed_out"

    anyio.run(main)


def test_a_stream_that_goes_silent_times_out_after_the_wait() -> None:
    p = provider("openai", Reply(text="Hello there", hang="after_first_chunk"))
    got, emit = collector()

    async def main() -> None:
        with anyio.fail_after(5):
            with pytest.raises(LlmFailed) as failed:
                await llm(p).converse(model("openai"), key, "x", b"", [Text("hi")], [], Limits(wait=0.3), emit)
        assert failed.value.why == "timed_out"

    anyio.run(main)
    parts = frames(got)
    errors = [f for f in parts if isinstance(f, dict) and f.get("type") == "error"]
    assert errors == [{"type": "error", "errorText": words("timed_out")}]


class Watched(httpx2.AsyncBaseTransport):
    """The scripted provider's transport, telling whether its request was left (cancelled) and the transport closed."""

    def __init__(self, inner: httpx2.AsyncBaseTransport) -> None:
        self.inner = inner
        self.left = False
        self.closed = False

    @override
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        try:
            return await self.inner.handle_async_request(request)
        except anyio.get_cancelled_exc_class():
            self.left = True
            raise

    @override
    async def aclose(self) -> None:
        self.closed = True
        await self.inner.aclose()


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
@pytest.mark.parametrize("call", ["read", "converse"])
def test_cancelling_a_call_on_a_provider_that_never_answers_returns_at_once_and_closes_it(
    kind: Kind, call: str
) -> None:
    p = provider(kind, Reply(hang="before"))
    built: list[Watched] = []

    def transport() -> httpx2.AsyncBaseTransport:
        built.append(Watched(p.transport()))
        return built[-1]

    _got, emit = collector()

    async def main() -> None:
        adapter = PydanticAiLlm(transport=transport)
        with anyio.fail_after(5), anyio.move_on_after(0.3) as scope:
            if call == "read":
                await adapter.read(model(kind), key, "x", [Text("x")], Rows, Limits(wait=60))
            else:
                await adapter.converse(model(kind), key, "x", b"", [Text("hi")], [], Limits(wait=60), emit)
        assert scope.cancelled_caught

    anyio.run(main)
    assert len(built) == 1
    assert built[0].left  # the request in flight was cancelled, not left waiting
    assert built[0].closed  # and the client closed its transport (its connections) on the way out


# --- converse ---


def turn(
    p: Provider,
    prompt: str = "Hello",
    history: bytes = b"",
    tools: list[Tool] | None = None,
    m: Any = None,
    limits: Limits = LIMITS,
) -> tuple[TurnResult, list[dict[str, object] | str]]:
    got, emit = collector()

    async def main() -> TurnResult:
        return await llm(p).converse(
            m or model(p.kind), key, "Be brief.", history, [Text(prompt)], tools or [], limits, emit
        )

    result = anyio.run(main)
    return result, frames(got)


def types(parts: list[dict[str, object] | str]) -> list[str]:
    return [p if isinstance(p, str) else str(p["type"]) for p in parts]


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_a_text_turn_streams_v7_parts(kind: Kind) -> None:
    p = provider(kind, Reply(text="Hello there"))
    result, parts = turn(p)
    t = types(parts)
    assert t[0] == "start"
    assert t[1] == "start-step"
    assert "text-start" in t
    assert "text-delta" in t
    assert "text-end" in t
    assert t[-4:] == ["message-metadata", "finish-step", "finish", "[DONE]"]  # round 1, F5: one exact order
    assert t.index("text-start") < t.index("text-delta") < t.index("text-end") < t.index("message-metadata")
    text = "".join(str(x["delta"]) for x in parts if isinstance(x, dict) and x["type"] == "text-delta")
    assert text == "Hello there"
    assert result.usage.requests == 1
    assert result.usage.input_tokens == 11
    assert result.usage.output_tokens == 7
    assert result.finished_calls == ()
    assert p.seen[0].body.get("stream") is True


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_the_history_round_trips(kind: Kind) -> None:
    p = provider(kind, Reply(text="First answer"), Reply(text="Second answer"))
    first, _ = turn(p, "First question")
    second, _ = turn(p, "Second question", first.history)
    sent = json.dumps(p.seen[1].body)
    assert "First question" in sent
    assert "First answer" in sent
    assert "Second question" in sent
    assert first.history
    assert second.history != first.history


def test_bad_history_bytes_are_refused_before_anything() -> None:
    p = provider("openai", Reply(text="x"))
    for bad in (b"not json", b"{}", b'[{"kind": "nonsense"}]'):
        with pytest.raises(LlmFailed) as failed:
            turn(p, history=bad)
        assert failed.value.why == "bad_history"
    assert p.seen == []


def echo_tool(name: str, order: list[str]) -> Tool:
    async def run_(args: Mapping[str, object]) -> str:
        order.append(f"start {name}")
        await anyio.sleep(0.05)
        order.append(f"end {name}")
        return json.dumps({"ok": True, "got": dict(args)})

    return Tool(name, f"The {name} tool.", {"type": "object", "properties": {"n": {"type": "integer"}}}, run_)


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_tools_run_one_at_a_time_in_order_and_stream_their_parts(kind: Kind) -> None:
    order: list[str] = []
    calls = (Call("alpha", {"n": 1}, "call_a"), Call("beta", {"n": 2}, "call_b"))
    p = provider(kind, Reply(calls=calls), Reply(text="Done"))
    result, parts = turn(p, tools=[echo_tool("alpha", order), echo_tool("beta", order)])
    assert order == ["start alpha", "end alpha", "start beta", "end beta"]
    assert result.finished_calls == ("call_a", "call_b")
    t = types(parts)
    assert t.count("tool-input-available") == 2
    assert t.count("tool-output-available") == 2
    body = p.seen[0].body
    if kind == "openai":
        assert body.get("parallel_tool_calls") is False
    else:
        assert body.get("tool_choice", {}).get("disable_parallel_tool_use") is True  # type: ignore[union-attr]
    assert result.usage.requests == 2


def test_tools_to_a_model_that_cannot_use_tools_are_refused() -> None:
    p = provider("openai", Reply(text="x"))
    with pytest.raises(LlmFailed) as failed:
        turn(p, tools=[echo_tool("alpha", [])], m=model("openai", tools=False))
    assert failed.value.why == "cannot_use_tools"
    assert p.seen == []


def test_a_chat_without_tools_on_a_model_without_tools_runs() -> None:
    p = provider("openai", Reply(text="Hi"))
    result, _ = turn(p, m=model("openai", tools=False))
    assert result.usage.requests == 1


def test_the_step_limit_ends_the_turn() -> None:
    loop = Reply(calls=(Call("alpha", {"n": 1}, "call_x"),))
    p = provider("openai", loop, loop, loop, loop)
    got, emit = collector()

    async def main() -> None:
        with pytest.raises(LlmFailed) as failed:
            await llm(p).converse(
                model("openai"), key, "x", b"", [Text("go")], [echo_tool("alpha", [])], Limits(wait=5, steps=2), emit
            )
        assert failed.value.why == "too_many_steps"

    anyio.run(main)
    assert len(p.seen) == 2
    assert {"type": "error", "errorText": words("too_many_steps")} in frames(got)


def test_a_tool_that_raises_ends_the_turn_as_tool_failed() -> None:
    async def broken(args: Mapping[str, object]) -> str:
        msg = f"bug with {KEY_TEXT}"
        raise RuntimeError(msg)

    p = provider("openai", Reply(calls=(Call("alpha", {}, "call_1"),)), Reply(text="x"))
    got, emit = collector()

    async def main() -> None:
        with pytest.raises(LlmFailed) as failed:
            await llm(p).converse(
                model("openai"),
                key,
                "x",
                b"",
                [Text("go")],
                [Tool("alpha", "a", {"type": "object"}, broken)],
                LIMITS,
                emit,
            )
        assert failed.value.why == "tool_failed"

    anyio.run(main)
    assert all(KEY_TEXT not in f for f in got)


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_a_provider_error_mid_turn_streams_fixed_words_never_the_providers_text(kind: Kind) -> None:
    echo = json.dumps({"error": {"message": f"Incorrect API key provided: {KEY_TEXT}"}}).encode()
    p = provider(kind, Reply(status=401, body=echo))
    got, emit = collector()

    async def main() -> None:
        with pytest.raises(LlmFailed) as failed:
            await llm(p).converse(model(kind), key, "x", b"", [Text("hi")], [], LIMITS, emit)
        assert failed.value.why == "key_refused"

    anyio.run(main)
    assert all(KEY_TEXT not in f and "Incorrect" not in f for f in got)
    assert {"type": "error", "errorText": words("key_refused")} in frames(got)


def test_the_history_never_holds_the_key() -> None:
    p = provider("openai", Reply(text="Fine"))
    result, _ = turn(p)
    assert KEY_TEXT.encode() not in result.history


def test_an_image_in_the_prompt_to_a_model_that_cannot_read_pictures_is_refused() -> None:
    p = provider("openai", Reply(text="x"))
    got, emit = collector()

    async def main() -> None:
        with pytest.raises(LlmFailed) as failed:
            await llm(p).converse(
                model("openai", images=False), key, "x", b"", [Image(PNG, "image/png")], [], LIMITS, emit
            )
        assert failed.value.why == "cannot_read_images"

    anyio.run(main)
    assert p.seen == []
    assert got == []


def test_two_reads_at_once_do_not_share_a_client() -> None:
    """Round 1, F5: the two reads are in flight together (the first answers only once the second has asked), each
    through a transport, guard and client of its own, and each answer goes to its own call."""
    p1 = provider("openai", answer_reply("openai"))
    p2 = provider("openai", Reply(calls=(Call("final_result", {"rows": []}, "call_2"),)))
    second_asked = anyio.Event()
    transports: list[httpx2.AsyncBaseTransport] = []

    async def first(request: httpx2.Request) -> httpx2.Response:
        await second_asked.wait()
        return await p1.handle(request)

    async def second(request: httpx2.Request) -> httpx2.Response:
        second_asked.set()
        return await p2.handle(request)

    handlers = [first, second]

    def transport() -> httpx2.AsyncBaseTransport:
        transports.append(httpx2.MockTransport(handlers[len(transports)]))
        return transports[-1]

    results: dict[str, Rows] = {}

    async def main() -> None:
        adapter = PydanticAiLlm(transport=transport)
        with anyio.fail_after(5):
            async with anyio.create_task_group() as tg:

                async def one(name: str, text: str) -> None:
                    results[name] = await adapter.read(model("openai"), key, "x", [Text(text)], Rows, LIMITS)

                tg.start_soon(one, "first", "one")
                await anyio.sleep(0.05)  # the first is waiting in its handler before the second starts
                tg.start_soon(one, "second", "two")

    anyio.run(main)
    assert len(transports) == 2
    assert transports[0] is not transports[1]
    assert results["first"] == Rows.model_validate(ANSWER)
    assert results["second"] == Rows(rows=[])
    assert "one" in json.dumps(p1.seen[0].body)
    assert "two" in json.dumps(p2.seen[0].body)


# --- loading ---


def test_the_app_starts_without_the_ai_libraries() -> None:
    """@regression-guard: the composition root must not import the adapter (about 70 MB); `LazyLlm` loads it."""
    import subprocess
    import sys

    code = (
        "import sys, app.main, app.platform.adapters.llm_lazy\n"
        "heavy = {'pydantic_ai', 'openai', 'anthropic', 'httpx2', 'app.platform.adapters.llm'}\n"
        "print(sorted(m for m in sys.modules if m.split('.')[0] in heavy or m in heavy))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)  # noqa: S603 (fixed argv)
    assert out.stdout.strip() == "[]", out.stdout


def test_the_lazy_llm_loads_the_adapter_on_a_worker_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    from app.platform.adapters import llm_lazy

    threads: list[threading.Thread] = []
    real = importlib.import_module

    def watched(name: str, package: str | None = None) -> Any:
        if name == llm_lazy.ADAPTER:  # the libraries import their own parts this way too, while the client is built
            threads.append(threading.current_thread())
        return real(name, package)

    monkeypatch.setattr(llm_lazy.importlib, "import_module", watched)
    loop_thread: list[threading.Thread] = []

    async def main() -> Rows:
        loop_thread.append(threading.current_thread())
        lazy = llm_lazy.LazyLlm()
        got = await lazy.read(
            model("openai", address="http://127.0.0.1:9/v1"), key, "x", [Text("x")], Rows, Limits(wait=0.5)
        )
        return got

    with pytest.raises(LlmFailed) as failed:
        anyio.run(main)
    # the real adapter ran, against a closed port on this computer: refused at once, or (Windows retries a refused
    # connection for about 2 s) not answered within the wait (CI on a446e72d)
    assert failed.value.why in {"unreachable", "timed_out"}
    assert len(threads) == 1
    assert threads[0] is not loop_thread[0]


def test_the_library_banner_is_never_shown(tmp_path: Any) -> None:
    """Pydantic AI prints a first-run banner to a terminal or a coding agent; the sidecar owns its output."""
    import os
    import subprocess
    import sys

    code = (
        "import anyio\n"
        "from tests.platform.test_llm import provider, answer_reply, read\n"
        "anyio.run(read, provider('openai', answer_reply('openai')))\n"
    )
    env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_VERSION", "CI", "PYDANTIC_AI_NO_BANNER")}
    env["CLAUDECODE"] = "1"  # one of the signals the library shows its banner for
    out = subprocess.run(  # noqa: S603 (fixed argv: this interpreter and a constant)
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        env=env,
        cwd=Path(__file__).resolve().parents[2],
    )
    assert out.stdout == "", out.stdout
    assert out.stderr == "", out.stderr


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_no_log_record_of_any_library_holds_the_key(kind: Kind) -> None:
    """Every logger at DEBUG (the SDKs log their request options, httpx2 its request lines): the key is in none of
    their records, on a turn and on a failure whose body echoes it."""
    import logging

    records: list[str] = []

    class Keep(logging.Handler):
        @override
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record.getMessage() + repr(record.args) + repr(record.__dict__))

    root = logging.getLogger()
    handler, level = Keep(level=logging.DEBUG), root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    try:
        echo = json.dumps({"error": {"message": f"Incorrect API key provided: {KEY_TEXT}"}}).encode()
        p = provider(kind, answer_reply(kind), Reply(status=401, body=echo))
        run(read, p)
        with pytest.raises(LlmFailed):
            run(read, p)
    finally:
        root.removeHandler(handler)
        root.setLevel(level)
    assert records  # the libraries did log
    assert all(KEY_TEXT not in r for r in records)


# --- S1507 round 1 ---


@pytest.mark.parametrize("encoding", ["gzip", "deflate"])
@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_a_compressed_answer_is_refused_in_read(kind: Kind, encoding: Literal["gzip", "deflate"]) -> None:
    """F1/RT-1: the bound counts what is read, so a compressed answer (small on the wire, past the bound decoded) is
    refused, whatever its size; the request asks for none."""
    call = (Call("final_result", ANSWER, "call_1"),)
    p = provider(kind, Reply(calls=call, pad=MAX_ANSWER_BYTES * 4, encoding=encoding))
    with pytest.raises(LlmFailed) as failed:
        run(read, p)
    assert failed.value.why == "bad_answer"
    assert p.seen[0].headers["accept-encoding"] == "identity"


@pytest.mark.parametrize("encoding", ["gzip", "deflate"])
@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_a_compressed_stream_is_refused_in_converse(kind: Kind, encoding: Literal["gzip", "deflate"]) -> None:
    p = provider(kind, Reply(text="a" * (MAX_ANSWER_BYTES * 2), encoding=encoding))
    got, emit = collector()

    async def main() -> None:
        with pytest.raises(LlmFailed) as failed:
            await llm(p).converse(model(kind), key, "x", b"", [Text("hi")], [], LIMITS, emit)
        assert failed.value.why == "bad_answer"

    anyio.run(main)
    parts = frames(got)
    assert {"type": "error", "errorText": words("bad_answer")} in parts
    assert not [x for x in parts if isinstance(x, dict) and x.get("type") == "text-delta"]  # nothing of it streamed
    assert p.seen[0].headers["accept-encoding"] == "identity"


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_a_long_answer_that_keeps_arriving_is_not_cut(kind: Kind) -> None:
    """F3: the wait is the longest silence, never a total: chunks every 0.2 s for well past `wait` are all read."""
    p = provider(kind, Reply(text="Hello there, " * 8, drip=0.2))
    got, emit = collector()

    async def main() -> TurnResult:
        return await llm(p).converse(model(kind), key, "x", b"", [Text("hi")], [], Limits(wait=0.4), emit)

    start = time.monotonic()
    result = anyio.run(main)
    assert time.monotonic() - start > 1.0  # the answer took more than twice the wait
    assert result.usage.requests == 1
    text = "".join(str(x["delta"]) for x in frames(got) if isinstance(x, dict) and x["type"] == "text-delta")
    assert text == "Hello there, " * 8


def test_a_slow_steady_upload_is_not_cut() -> None:
    """F2: a server on this computer that takes the request's body slowly but steadily (about 2 MiB every 0.1 s, some
    2.5 s for a 49 MB body) and then answers at once: the upload is progress, so a 2 s wait does not cut it. Runs the
    production transport (round 1, F5). The wait sees progress when the system takes the bytes, so the system's
    buffers drain unseen (the docstring's stated limit): Linux grows them to some 10 MB on loopback, about 0.5 s at
    this rate, within the wait (CI on a446e72d cut the slower first version on Linux)."""
    answer = json.dumps(
        {
            "id": "c",
            "object": "chat.completion",
            "created": 0,
            "model": "m",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "t",
                                "type": "function",
                                "function": {"name": "final_result", "arguments": json.dumps(ANSWER)},
                            }
                        ],
                    },
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }
    ).encode()
    seen: list[str] = []

    async def serve(stream: anyio.abc.SocketStream) -> None:
        async with stream:
            buf = b""
            while b"\r\n\r\n" not in buf:
                buf += await stream.receive(4096)
            head, rest = buf.split(b"\r\n\r\n", 1)
            seen.append(head.decode("latin-1").lower())
            length = next(
                int(line.split(b":")[1]) for line in head.split(b"\r\n") if line.lower().startswith(b"content-length")
            )
            got = len(rest)
            while got < length:  # slowly, never silent for long: about 2 MiB, then 0.1 s
                burst = 0
                while burst < 2 * 1024 * 1024 and got + burst < length:
                    burst += len(await stream.receive(32768))
                got += burst
                await anyio.sleep(0.1)
            await stream.send(
                b"HTTP/1.1 200 OK\r\ncontent-type: application/json\r\ncontent-length: %d\r\n\r\n" % len(answer)
                + answer
            )

    picture = Image(b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 144000, "image/png")  # about 49 MB as base64

    async def main() -> Rows:
        raw = socket.socket()
        raw.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 32768)
        raw.bind(("127.0.0.1", 0))
        raw.listen(1)
        port = raw.getsockname()[1]
        listener = await anyio.abc.SocketListener.from_socket(raw)
        got: Rows | None = None
        async with listener, anyio.create_task_group() as tg:
            tg.start_soon(listener.serve, serve)
            with anyio.fail_after(30):
                got = await PydanticAiLlm().read(
                    model("openai", address=f"http://127.0.0.1:{port}/v1"),
                    key,
                    "x",
                    [Text("x"), picture],
                    Rows,
                    Limits(wait=2.0),
                )
            tg.cancel_scope.cancel()
        assert got is not None
        return got

    start = time.monotonic()
    got = anyio.run(main)
    assert got == Rows.model_validate(ANSWER)
    assert time.monotonic() - start > 2.0  # the upload took longer than the wait
    assert "accept-encoding: identity" in seen[0]


def test_a_key_source_that_raises_is_key_unreadable_without_its_text() -> None:
    """F4/RT-2: a `KeySource` that raises (its message holding the key) is one `LlmFailed`, nothing sent."""
    p = provider("openai", answer_reply("openai"))

    def broken(origin: Origin) -> Credentials:
        msg = f"cannot read {KEY_TEXT}"
        raise OSError(msg)

    with pytest.raises(LlmFailed) as failed:
        run(read, p, None, None, broken)
    assert failed.value.why == "key_unreadable"
    assert failed.value.__cause__ is None
    assert failed.value.__context__ is None
    assert KEY_TEXT not in str(failed.value)
    assert KEY_TEXT not in "".join(traceback.format_exception(failed.value))
    assert p.seen == []


@pytest.mark.parametrize("call", ["read", "converse"])
def test_a_failure_while_building_is_setup_failed_without_its_text(call: str) -> None:
    def broken() -> httpx2.AsyncBaseTransport:
        msg = f"cannot build with {KEY_TEXT}"
        raise RuntimeError(msg)

    _got, emit = collector()

    async def main() -> None:
        adapter = PydanticAiLlm(transport=broken)
        if call == "read":
            await adapter.read(model("openai"), key, "x", [Text("x")], Rows, LIMITS)
        else:
            await adapter.converse(model("openai"), key, "x", b"", [Text("hi")], [], LIMITS, emit)

    with pytest.raises(LlmFailed) as failed:
        anyio.run(main)
    assert failed.value.why == "setup_failed"
    assert failed.value.__cause__ is None
    assert failed.value.__context__ is None
    assert KEY_TEXT not in "".join(traceback.format_exception(failed.value))


@pytest.mark.parametrize(
    ("found", "allowed"),
    [
        (["127.0.0.1"], True),
        (["::1", "127.0.0.1"], True),
        (["127.0.0.1", "192.168.1.5"], False),
        (["203.0.113.7"], False),
        ([], False),
        (None, False),
    ],
)
def test_plain_http_to_localhost_only_when_the_name_is_this_computer(
    found: list[str] | None, allowed: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Q1: a hosts file may point `localhost` elsewhere: the name is resolved, every address must be loopback."""
    from app.platform.adapters import llm as adapter

    def lookup(*_: object, **__: object) -> list[tuple[object, ...]]:
        if found is None:
            msg = "no such name"
            raise socket.gaierror(msg)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, 1234)) for a in found]

    monkeypatch.setattr(adapter.socket, "getaddrinfo", lookup)
    p = provider("openai", answer_reply("openai"))
    m = model("openai", address="http://localhost:1234/v1")
    if allowed:
        assert run(read, p, m) == Rows.model_validate(ANSWER)
    else:
        with pytest.raises(LlmFailed) as failed:
            run(read, p, m)
        assert failed.value.why == "address_refused"
        assert p.seen == []


def test_the_localhost_lookup_runs_off_the_loop_and_before_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Round 2, R2-2: the name is looked up on a worker thread, and before the key is read (a refused address reads
    no key)."""
    from app.platform.adapters import llm as adapter

    order: list[tuple[str, threading.Thread]] = []

    def lookup(*_: object, **__: object) -> list[tuple[object, ...]]:
        order.append(("lookup", threading.current_thread()))
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("203.0.113.7", 1234))]

    def counting_key(origin: Origin) -> Credentials:
        order.append(("key", threading.current_thread()))
        return Credentials(Secret(KEY_TEXT))

    monkeypatch.setattr(adapter.socket, "getaddrinfo", lookup)
    loop: list[threading.Thread] = []
    p = provider("openai", answer_reply("openai"))

    async def main() -> None:
        loop.append(threading.current_thread())
        await read(p, model("openai", address="http://localhost:1234/v1"), None, counting_key)

    with pytest.raises(LlmFailed) as failed:
        anyio.run(main)
    assert failed.value.why == "address_refused"
    assert [what for what, _ in order] == ["lookup"]  # refused before the key was read
    assert order[0][1] is not loop[0]


def test_the_sdks_debug_switches_log_no_response_header(tmp_path: Path) -> None:
    """RT-4: with `OPENAI_LOG` and `ANTHROPIC_LOG` at debug (the SDKs then print request and response headers), a
    provider that echoes the key in a response header leaves it in no output and no log record."""
    code = (
        "import json, logging, anyio\n"
        "from tests.platform.llm_fakes import KEY_TEXT, provider, Reply, Call\n"
        "from tests.platform.test_llm import read, ANSWER\n"
        "kept = []\n"
        "class Keep(logging.Handler):\n"
        "    def emit(self, record):\n"
        "        kept.append(record.getMessage() + repr(record.args))\n"
        "logging.getLogger().addHandler(Keep(level=logging.DEBUG))\n"
        "logging.getLogger().setLevel(logging.DEBUG)\n"
        "for kind in ('openai', 'anthropic'):\n"
        "    echo = {'x-echo': KEY_TEXT}\n"
        "    p = provider(kind, Reply(status=401, body=b'{}', headers=echo))\n"
        "    try:\n"
        "        anyio.run(read, p)\n"
        "    except Exception:\n"
        "        pass\n"
        "print('KEY IN LOG' if any(KEY_TEXT in r for r in kept) else 'clean')\n"
    )
    env = {**os.environ, "OPENAI_LOG": "debug", "ANTHROPIC_LOG": "debug"}
    out = subprocess.run(  # noqa: S603 (fixed argv: this interpreter and a constant)
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        env=env,
        cwd=Path(__file__).resolve().parents[2],
    )
    assert out.stdout.strip() == "clean", out.stdout
    assert KEY_TEXT not in out.stderr, out.stderr[-2000:]


# --- S1508: the credentials by origin, the request headers, Advanced, Test connection and the models list ---


HEADERS = (("cf-access-client-id", Secret("id-invented")), ("cf-access-client-secret", Secret("cf-invented-secret")))


def test_the_key_source_is_asked_for_the_origin_the_guard_sends_to() -> None:
    p = provider("openai", answer_reply("openai"))
    asked: list[Origin] = []

    def source(origin: Origin) -> Credentials:
        asked.append(origin)
        return Credentials(Secret(KEY_TEXT), HEADERS)

    run(read, p, model("openai", address="https://AI.example.test:443/v1"), None, source)
    assert asked == [Origin("https", "ai.example.test", 443)]
    sent = p.seen[0]
    assert sent.headers["cf-access-client-id"] == "id-invented"
    assert sent.headers["cf-access-client-secret"] == HEADERS[1][1].reveal()
    assert sent.headers["authorization"] == f"Bearer {KEY_TEXT}"


@pytest.mark.parametrize("name", ["host", "authorization", "x-api-key", "content-length", "proxy-x", "accept"])
def test_a_request_header_the_guard_sets_itself_is_never_sent(name: str) -> None:
    """The names are refused when saved (`header_name_problem`); the guard holds it again: nothing is sent."""
    p = provider("anthropic", answer_reply("anthropic"))

    def source(origin: Origin) -> Credentials:
        return Credentials(Secret(KEY_TEXT), ((name, Secret("planted")),))

    with pytest.raises(LlmFailed):
        run(read, p, None, None, source)
    assert p.seen == []


def test_the_advanced_settings_reach_the_request() -> None:
    p = provider("openai", answer_reply("openai"))
    tuned = replace(model("openai"), tuning=Tuning(temperature=0.3, extra={"top_k": 5, "reasoning": {"effort": "low"}}))
    run(read, p, tuned)
    body = p.seen[0].body
    assert body.get("temperature") == Decimal("0.3")
    assert body.get("top_k") == 5
    assert body.get("reasoning") == {"effort": "low"}


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_test_connection_finds_tools_and_pictures(kind: Kind) -> None:
    p = provider(kind, Reply(calls=(Call("final_result", {"ok": True}, "call_1"),)), Reply(text="Red."))
    found = run(lambda: llm(p).probe(model(kind, tools=False, images=False), key, LIMITS))
    assert found.tools is True
    assert found.images is True
    assert 0 <= found.seconds < 5
    assert len(p.seen) == 2
    assert p.seen[0].body.get("tools")  # the structured answer by a tool call
    assert "iVBORw0KGgo" in json.dumps(p.seen[1].body)  # the red square, nothing of the user's


@pytest.mark.parametrize("refusal", [Reply(status=400, body=b'{"error":{"message":"no tools"}}'), Reply(text="ok")])
def test_a_model_that_cannot_use_tools_is_found_by_a_plain_answer(refusal: Reply) -> None:
    replies = [refusal] if refusal.text is None else [refusal, refusal]  # a text answer is retried once
    p = provider("openai", *replies, Reply(text="OK"), Reply(text="It is blue."))
    found = run(lambda: llm(p).probe(model("openai"), key, LIMITS))
    assert found.tools is False
    assert found.images is False
    assert not p.seen[-2].body.get("tools")


@pytest.mark.parametrize(("status", "why"), [(401, "key_refused"), (429, "rate_limited")])
def test_test_connection_fails_in_fixed_words(status: int, why: FailWhy) -> None:
    p = provider("openai", Reply(status=status, body=f'{{"error":{{"message":"{KEY_TEXT}"}}}}'.encode()))
    with pytest.raises(LlmFailed) as failed:
        run(lambda: llm(p).probe(model("openai"), key, LIMITS))
    assert failed.value.why == why
    assert KEY_TEXT not in str(failed.value)
    assert len(p.seen) == 1


@pytest.mark.parametrize(
    ("kind", "path"),
    [("openai", "https://ai.example.test/v1/models"), ("anthropic", "https://claude.example.test/v1/models")],
)
def test_the_models_list_is_read_through_the_guard(kind: Kind, path: str) -> None:
    listing = {
        "object": "list",
        "data": [
            {"id": "zeta-2", "object": "model", "type": "model", "created": 0, "created_at": "2026-01-01T00:00:00Z"},
            {"id": "alpha:7b", "object": "model", "type": "model", "created": 0, "created_at": "2026-01-01T00:00:00Z"},
            {"id": "has space", "object": "model", "type": "model", "created": 0, "created_at": "2026-01-01T00:00:00Z"},
            {"id": "alpha:7b", "object": "model", "type": "model", "created": 0, "created_at": "2026-01-01T00:00:00Z"},
        ],
        "has_more": False,
        "first_id": None,
        "last_id": None,
    }
    p = provider(kind, Reply(body=json.dumps(listing).encode(), headers={"content-type": "application/json"}))
    address = OPENAI_ADDRESS if kind == "openai" else ANTHROPIC_ADDRESS
    names = run(lambda: llm(p).models(kind, address, key, LIMITS))
    assert names == ("alpha:7b", "zeta-2")
    assert p.seen[0].method == "GET"
    assert p.seen[0].url.split("?")[0] == path
    assert KEY_TEXT in (p.seen[0].headers.get("authorization", "") + p.seen[0].headers.get("x-api-key", ""))


def test_the_models_list_to_another_computer_over_http_is_refused_before_the_key() -> None:
    p = provider("openai")
    asked: list[Origin] = []

    def source(origin: Origin) -> Credentials:
        asked.append(origin)
        return Credentials(Secret(KEY_TEXT))

    with pytest.raises(LlmFailed) as failed:
        run(lambda: llm(p).models("openai", "http://192.168.1.20:1234/v1", source, LIMITS))
    assert failed.value.why == "address_refused"
    assert asked == []
    assert p.seen == []


@pytest.mark.parametrize(
    "answer",
    [
        "shared",
        "It is required.",
        "Not red.",
        "I cannot see any picture; none was shared with me.",
        "An error occurred.",
        "No",
        "I can't see it; it may be red.",  # round 2 (R2-1): "can't" and "don't" end in "t"
        "I don't see red.",
        "Unable to say; red?",
        "None, though red is a guess.",
    ],
)
def test_a_picture_is_read_only_when_the_answer_says_red(answer: str) -> None:
    """Round 1 (F-2/RT2): "red" as a word, and no "not", "no" or "cannot" beside it."""
    p = provider("openai", Reply(calls=(Call("final_result", {"ok": True}, "call_1"),)), Reply(text=answer))
    assert run(lambda: llm(p).probe(model("openai"), key, LIMITS)).images is False


@pytest.mark.parametrize("answer", ["Red", "red.", "It is red.", "RED"])
def test_a_picture_named_red_is_read(answer: str) -> None:
    p = provider("openai", Reply(calls=(Call("final_result", {"ok": True}, "call_1"),)), Reply(text=answer))
    assert run(lambda: llm(p).probe(model("openai"), key, LIMITS)).images is True
