"""The `Llm` port's adapter (S1507; L-assistant §B.2, §B.7, T13-T15, T35; A-email-import EM11; ADR-0034).

Spec: `read` gives one answer of the caller's schema, from text and image parts; `converse` runs one chat turn with
tools one at a time and writes the AI SDK v7 stream through `emit`, its history opaque bytes; the key is read on a
worker thread and sent only to the model's own origin, only in the kind's auth header; every failure is one
`LlmFailed(why)` in fixed words that never carry the key or the provider's text. A scripted provider stands in for
the network (`tests/platform/llm_fakes.py`).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any, get_args, override

import anyio
import httpx2
import pytest
from pydantic import BaseModel

from app.domain.text import Secret
from app.platform.adapters.llm import MAX_ANSWER_BYTES, PydanticAiLlm
from app.platform.llm import FailWhy, Image, Kind, Limits, LlmFailed, Text, Tool, TurnResult, words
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


def key() -> Secret | None:
    return Secret(KEY_TEXT)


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

    def counting_key() -> Secret | None:
        read_key.append(True)
        return Secret(KEY_TEXT)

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
    run(read, p, None, None, lambda: None)
    names = {k for k, _ in p.seen[0].raw_headers}
    assert not names & {"authorization", "x-api-key", "api-key", "proxy-authorization", "cookie"}


def test_the_key_is_read_on_a_worker_thread() -> None:
    threads: list[threading.Thread] = []

    def reading_key() -> Secret | None:
        threads.append(threading.current_thread())
        return Secret(KEY_TEXT)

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


# --- the guard ---


def test_plain_http_to_another_computer_is_refused_before_the_key_is_read() -> None:
    p = provider("openai", answer_reply("openai"))
    read_key: list[bool] = []

    def counting_key() -> Secret | None:
        read_key.append(True)
        return Secret(KEY_TEXT)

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
    from app.platform.adapters.llm import Guard

    p = provider("openai", answer_reply("openai"))
    guard = Guard(p.transport(), model("openai"), Secret(KEY_TEXT), LIMITS)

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


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_cancelling_a_read_on_a_provider_that_never_answers_returns_at_once(kind: Kind) -> None:
    p = provider(kind, Reply(hang="before"))

    async def main() -> None:
        with anyio.move_on_after(0.3) as scope:
            await read(p, None, None, key, Limits(wait=60))
        assert scope.cancelled_caught

    anyio.run(main)


def test_cancelling_a_turn_returns_at_once() -> None:
    p = provider("openai", Reply(hang="before"))
    _got, emit = collector()

    async def main() -> None:
        with anyio.move_on_after(0.3) as scope:
            await llm(p).converse(model("openai"), key, "x", b"", [Text("hi")], [], Limits(wait=60), emit)
        assert scope.cancelled_caught

    anyio.run(main)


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
    assert (
        t[-3:] == ["finish-step", "finish", "[DONE]"]
        or t[-4:] == ["finish-step", "message-metadata", "finish", "[DONE]"]
        or (t[-1] == "[DONE]" and "finish" in t)
    )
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
    p1 = provider("openai", answer_reply("openai"))
    p2 = provider("anthropic", answer_reply("anthropic"))
    results: list[Rows] = []

    async def main() -> None:
        async with anyio.create_task_group() as tg:

            async def one(p: Provider) -> None:
                results.append(await read(p))

            tg.start_soon(one, p1)
            tg.start_soon(one, p2)

    anyio.run(main)
    assert len(results) == 2
    assert len(p1.seen) == 1
    assert len(p2.seen) == 1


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

    def watched(name: str) -> Any:
        threads.append(threading.current_thread())
        return real(name)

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
    assert failed.value.why == "unreachable"  # the real adapter ran, against a closed port on this computer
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
