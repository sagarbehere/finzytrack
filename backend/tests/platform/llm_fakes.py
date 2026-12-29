"""A scripted AI provider for the `Llm` adapter's tests (S1507): OpenAI-compatible chat completions and Anthropic
messages, plain and streamed, served by an `httpx2.MockTransport` the adapter's request guard wraps. No network.

A test scripts the provider's replies (`Reply`: text, tool calls, or a raw HTTP answer) and reads back every request
it saw (`Seen`: method, URL, headers, JSON body), so the tests check what went on the wire.
"""

from __future__ import annotations

import gzip
import json
import zlib
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal, override

import anyio
import httpx2

from app.platform.llm import Kind, Limits, Model, ModelCaps

OPENAI_ADDRESS = "https://ai.example.test/v1"
ANTHROPIC_ADDRESS = "https://claude.example.test"
KEY_TEXT = "sk-test-0123456789abcdef"  # privacy-scan: allow secret (an invented key; INV-23: no real key here)
LIMITS = Limits(wait=5.0)


def model(kind: Kind = "openai", *, tools: bool = True, images: bool = True, address: str | None = None) -> Model:
    default = OPENAI_ADDRESS if kind == "openai" else ANTHROPIC_ADDRESS
    return Model(kind, address or default, "test-model", ModelCaps(tools=tools, images=images))


@dataclass(frozen=True, slots=True)
class Call:
    name: str
    args: Mapping[str, object]
    id: str


@dataclass(frozen=True, slots=True)
class Reply:
    """One answer of the provider: `text` and/or `calls`; or `status` with `body` as a raw HTTP answer."""

    text: str | None = None
    calls: tuple[Call, ...] = ()
    status: int = 200
    body: bytes | None = None
    headers: Mapping[str, str] = field(default_factory=dict[str, str])
    hang: Literal["before", "after_first_chunk"] | None = None
    """`before`: never answers; `after_first_chunk`: streams one chunk, then nothing more."""
    pad: int = 0
    """A plain answer with `pad` spaces after its JSON (a well-formed answer of that size)."""
    encoding: Literal["gzip", "deflate"] | None = None
    """The answer compressed, with its `content-encoding` header, whatever the request asked for."""
    drip: float = 0.0
    """Seconds between the answer's chunks (a long answer that keeps arriving)."""


@dataclass(frozen=True, slots=True)
class Seen:
    method: str
    url: str
    headers: Mapping[str, str]
    raw_headers: tuple[tuple[str, str], ...]
    body: Mapping[str, object]


@dataclass
class Provider:
    """The scripted provider (the module's docstring)."""

    kind: Kind
    replies: list[Reply]
    seen: list[Seen] = field(default_factory=list[Seen])

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self.handle)

    async def handle(self, request: httpx2.Request) -> httpx2.Response:
        raw = await request.aread()
        body: Mapping[str, object] = json.loads(raw, parse_float=Decimal) if raw else {}
        self.seen.append(
            Seen(
                request.method,
                str(request.url),
                {k.lower(): v for k, v in request.headers.items()},
                tuple((k.decode("latin-1").lower(), v.decode("latin-1")) for k, v in request.headers.raw),
                body,
            )
        )
        if not self.replies:
            return httpx2.Response(500, json={"error": {"message": "the script has no reply left"}})
        reply = self.replies.pop(0)
        if reply.hang == "before":
            await anyio.sleep_forever()
        if reply.body is not None or reply.status != 200:
            return httpx2.Response(reply.status, content=reply.body or b"{}", headers=dict(reply.headers))
        stream = bool(body.get("stream"))
        name = str(body.get("model", "test-model"))
        if stream:
            events = _openai_chunks(reply, name) if self.kind == "openai" else _anthropic_events(reply, name)
            return _answer([e.encode("utf-8") for e in events], "text/event-stream", reply)
        message = _openai_message(reply, name) if self.kind == "openai" else _anthropic_message(reply, name)
        text = (json.dumps(message) + " " * reply.pad).encode("utf-8")
        return _answer([text[i : i + 65536] for i in range(0, len(text), 65536)], "application/json", reply)


def provider(kind: Kind, *replies: Reply) -> Provider:
    return Provider(kind, list(replies))


def _openai_message(reply: Reply, name: str) -> dict[str, object]:
    message: dict[str, object] = {"role": "assistant", "content": reply.text}
    if reply.calls:
        message["tool_calls"] = [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": json.dumps(c.args)}}
            for c in reply.calls
        ]
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": name,
        "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if reply.calls else "stop"}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    }


def _openai_chunks(reply: Reply, name: str) -> list[str]:
    def chunk(delta: dict[str, object], finish: str | None = None) -> str:
        return json.dumps(
            {
                "id": "chatcmpl-1",
                "object": "chat.completion.chunk",
                "created": 0,
                "model": name,
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            }
        )

    out = [chunk({"role": "assistant", "content": ""})]
    if reply.text:
        half = len(reply.text) // 2
        out += [chunk({"content": reply.text[:half]}), chunk({"content": reply.text[half:]})]
    for i, c in enumerate(reply.calls):
        out.append(
            chunk(
                {
                    "tool_calls": [
                        {
                            "index": i,
                            "id": c.id,
                            "type": "function",
                            "function": {"name": c.name, "arguments": json.dumps(c.args)},
                        }
                    ]
                }
            )
        )
    out.append(chunk({}, "tool_calls" if reply.calls else "stop"))
    out.append(
        json.dumps(
            {
                "id": "chatcmpl-1",
                "object": "chat.completion.chunk",
                "created": 0,
                "model": name,
                "choices": [],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
            }
        )
    )
    out.append("[DONE]")
    return [f"data: {c}\n\n" for c in out]


def _anthropic_message(reply: Reply, name: str) -> dict[str, object]:
    content: list[dict[str, object]] = []
    if reply.text:
        content.append({"type": "text", "text": reply.text})
    content.extend({"type": "tool_use", "id": c.id, "name": c.name, "input": dict(c.args)} for c in reply.calls)
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": name,
        "content": content,
        "stop_reason": "tool_use" if reply.calls else "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 11, "output_tokens": 7},
    }


def _anthropic_events(reply: Reply, name: str) -> list[str]:
    events: list[tuple[str, dict[str, object]]] = [
        (
            "message_start",
            {
                "type": "message_start",
                "message": {
                    "id": "msg_1",
                    "type": "message",
                    "role": "assistant",
                    "model": name,
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {"input_tokens": 11, "output_tokens": 1},
                },
            },
        )
    ]
    index = 0
    if reply.text:
        events.append(
            (
                "content_block_start",
                {"type": "content_block_start", "index": index, "content_block": {"type": "text", "text": ""}},
            )
        )
        half = len(reply.text) // 2
        for piece in (reply.text[:half], reply.text[half:]):
            events.append(
                (
                    "content_block_delta",
                    {"type": "content_block_delta", "index": index, "delta": {"type": "text_delta", "text": piece}},
                )
            )
        events.append(("content_block_stop", {"type": "content_block_stop", "index": index}))
        index += 1
    for c in reply.calls:
        events.append(
            (
                "content_block_start",
                {
                    "type": "content_block_start",
                    "index": index,
                    "content_block": {"type": "tool_use", "id": c.id, "name": c.name, "input": {}},
                },
            )
        )
        events.append(
            (
                "content_block_delta",
                {
                    "type": "content_block_delta",
                    "index": index,
                    "delta": {"type": "input_json_delta", "partial_json": json.dumps(c.args)},
                },
            )
        )
        events.append(("content_block_stop", {"type": "content_block_stop", "index": index}))
        index += 1
    events.append(
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": "tool_use" if reply.calls else "end_turn", "stop_sequence": None},
                "usage": {"output_tokens": 7},
            },
        )
    )
    events.append(("message_stop", {"type": "message_stop"}))
    return [f"event: {name_}\ndata: {json.dumps(data)}\n\n" for name_, data in events]


class _Chunks(httpx2.AsyncByteStream):
    def __init__(self, chunks: Sequence[bytes], hang: bool, drip: float) -> None:
        self._chunks = chunks
        self._hang = hang
        self._drip = drip

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        for i, c in enumerate(self._chunks):
            if self._drip and i:
                await anyio.sleep(self._drip)
            yield c
            if self._hang and i == 0:
                await anyio.sleep_forever()


def _answer(chunks: list[bytes], content_type: str, reply: Reply) -> httpx2.Response:
    """The answer as the network streams it (never a body already read, which would not pass the guard's stream)."""
    headers = {"content-type": content_type}
    if reply.encoding is not None:
        whole = b"".join(chunks)
        packed = gzip.compress(whole) if reply.encoding == "gzip" else zlib.compress(whole)
        chunks = [packed[i : i + 65536] for i in range(0, len(packed), 65536)]
        headers["content-encoding"] = reply.encoding
    return httpx2.Response(200, headers=headers, stream=_Chunks(chunks, reply.hang == "after_first_chunk", reply.drip))


def frames(collected: Sequence[str]) -> list[dict[str, object] | str]:
    """The v7 stream's parts from the frames `emit` got: each `data: <json>\\n\\n` decoded, `[DONE]` as text."""
    out: list[dict[str, object] | str] = []
    for frame in collected:
        assert frame.startswith("data: "), frame
        assert frame.endswith("\n\n"), frame
        payload = frame[len("data: ") : -2]
        out.append(payload if payload == "[DONE]" else json.loads(payload, parse_float=Decimal))
    return out


def collector() -> tuple[list[str], Callable[[str], Awaitable[None]]]:
    got: list[str] = []

    async def emit(frame: str) -> None:
        got.append(frame)

    return got, emit
