"""The `Llm` port's adapter: Pydantic AI over the providers' own SDKs (ARCHITECTURE.md §2.3; L-assistant §B.2, §B.7,
T13-T15, T35; A-email-import EM11, T11; ADR-0034; S1507). The only module that imports `pydantic_ai`, `openai`,
`anthropic` and `httpx2` (`.importlinter`'s `llm-in-one-adapter`); imported only when the first AI call is made
(`app.platform.adapters.llm_lazy`), so the app starts without the AI libraries (about 70 MB and half a second).

**Each call builds its own client** on a worker thread (the caller's limiter: AS0's `AI_THREADS`; until AS0 anyio's
default pool): the key's read (T35), the request guard, the `httpx2` client, the SDK client and Pydantic AI's model and
agent (building them reads the price table and the trust store). The call itself is async on the loop, and its
client is closed when it ends, however it ends. Two calls share nothing.

**The request guard** (`Guard`, the one transport every request goes through; S1507 D3, D4) holds what the brief calls
"the key is never disclosed":
- one origin: the model's own scheme, host and port, `https`, or plain `http` to a loopback address only (owner, draft
  3 Q1: "A"; `localhost` only when every address it resolves to is loopback, round 1 Q1); anything else is refused
  before a byte is sent (`address_refused`; the address is checked before the key is read). The client follows no
  redirect;
- the headers: the SDKs' own protocol headers from `SENT_HEADERS` only, and the key in the kind's auth header
  (`Authorization: Bearer` for `openai`, `x-api-key` for `anthropic`), set here from the `Secret`, the one place the
  value is revealed; with no key, no auth header. So no key, auth header or other name from the environment reaches
  the wire: the SDKs' key variables (`OPENAI_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, ...), `OPENAI_ORG_ID`, `.netrc` and
  every other header are dropped, and the SDKs get a placeholder key, never ours. Stated limit (round 2, R2-1): the
  SDKs' `OPENAI_CUSTOM_HEADERS` and `ANTHROPIC_CUSTOM_HEADERS` can set the value of a header the guard sends by name,
  so a value from the environment can go out under `accept`, `anthropic-beta`, `anthropic-version`, `content-type`,
  `content-length` or `transfer-encoding` (the last three can break the request, which then fails); none carries a
  secret of ours. Building the SDK clients with their environment headers emptied would close it (a product change
  for a later round, S1507's journal). No proxy
  from the environment either (a stated limit, BL-1519): the client is given its own transport (this guard), and
  `httpx2` mounts the environment's proxies only for a client built without one; `trust_env=False` is a second line;
- the answer: `accept-encoding: identity` is asked for and an answer that carries a content encoding is refused
  (`bad_answer`; round 1, F1/RT-1), so the bound `MAX_ANSWER_BYTES` holds on the answer as decoded (counting decoded
  bytes would mean decoding here, beside the client's own decoders; refusing cannot be bypassed by any encoding). Of
  the answer's headers only `KEPT_ANSWER_HEADERS` reach the SDKs, whose debug logs print them (RT-4);
- the wait (`Limits.wait`) is the longest silence in both directions, never a total (round 1, F2): the request's body
  is handed to the transport in pieces, each piece taken is progress, and so is each byte of the answer; `wait`
  seconds with neither is `timed_out`. A long answer that keeps arriving, or a slow but steady upload, is not cut.
  Stated limits: progress is seen when the system takes the bytes, so the last bytes in the system's send buffer
  drain unseen (a `wait` shorter than that drain cuts a slow upload); `read` asks for one answer, not a stream, so
  the provider is silent while it writes the whole answer and `read`'s `wait` must exceed the model's time to answer;
  and there is no overall deadline: a provider that trickles bytes forever is stopped only by the caller's cancel
  (Read with AI and the chat always offer Cancel; round 1, RT-3).

**Failures** (`LlmFailed`, `_why`): anything raised while reading the key or building the client is `key_unreadable`
or `setup_failed` (round 1, F4/RT-2); for the call itself, the exception's chain is read for its kind (the guard's own
refusals first, then timeouts, HTTP statuses, connection failures, an answer that does not validate, the step limit, a
tool's exception); anything else is `provider_error`. The `LlmFailed` is raised outside the `except` block, so it
carries no `__context__`: the provider's text (which may echo the key) never travels with it. In `converse` the
stream's `error` part is `words(why)`, never the exception's text (Pydantic AI's own writer sends `str(error)`). No
SDK retry (`max_retries=0`, S1507 D5).

**`read`** (D6): a model with `tools` gives its answer by a tool call, one without by prompted JSON; one retry when
the answer does not validate. **`converse`**: tools run one at a time, in the model's order (each a `sequential`
tool, and `parallel_tool_calls` off where the model takes it); the stream is Pydantic AI's Vercel AI writer at
`sdk_version=7` (ADR-0034), with our error words; the history is Pydantic AI's message list as JSON
(`ModelMessagesTypeAdapter`), opaque to every caller; bytes that do not parse are `bad_history`.

Stated limits: a bug inside the libraries reads as `provider_error` (its text is dropped with the context); the
history bytes are as large as the chat (images included), bounded by the caller (AS1b); Stop's partial history (T1,
`RunCancelled.all_messages`) is AS1b's: a cancelled call leaves the caller's history as it was.

Importing this module turns off Pydantic AI's first-run banner (`pydantic_ai.BANNER_ENABLED`): the sidecar owns its
output.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import time
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from typing import Final, cast, override

import anthropic
import anyio
import anyio.to_thread
import httpx2
import openai
import pydantic_ai
from pydantic import BaseModel, ValidationError
from pydantic_ai import Agent, BinaryContent, PromptedOutput, UsageLimits
from pydantic_ai import Tool as AgentTool
from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior, UsageLimitExceeded
from pydantic_ai.messages import ModelMessage, ModelMessagesTypeAdapter, ModelRequest, ToolReturnPart, UserContent
from pydantic_ai.models import Model as AgentModel
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.output import OutputSpec
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.run import AgentRunResult, AgentRunResultEvent
from pydantic_ai.settings import ModelSettings
from pydantic_ai.ui.vercel_ai import VercelAIEventStream
from pydantic_ai.ui.vercel_ai.response_types import BaseChunk, ErrorChunk

from app.platform.llm import MAX_MODELS as MAX_MODEL_NAMES
from app.platform.llm import (
    RESERVED_HEADERS,
    Credentials,
    Emit,
    FailWhy,
    Image,
    KeySource,
    Kind,
    Limits,
    LlmFailed,
    Model,
    ModelCaps,
    Part,
    Probe,
    Text,
    Tool,
    TurnResult,
    Usage,
    has_image,
    model_name_ok,
    words,
)
from app.platform.origin import Origin, origin, origin_of

__all__ = ["MAX_ANSWER_BYTES", "SENT_HEADERS", "Guard", "PydanticAiLlm", "check_address"]

MAX_ANSWER_BYTES: Final = 8 * 1024 * 1024
"""The most bytes one answer of the provider may have (a chat turn's step, or a read's answer)."""

SENT_HEADERS: Final = frozenset(
    {
        "accept",
        "accept-encoding",
        "content-length",
        "content-type",
        "transfer-encoding",
        "user-agent",
        "anthropic-version",
        "anthropic-beta",
    }
)
"""The only headers of an SDK's request that are sent (with `host`, set from the URL, and the guard's auth header)."""

KEPT_ANSWER_HEADERS: Final = frozenset(
    {
        "content-type",
        "content-length",
        "content-encoding",
        "transfer-encoding",
        "date",
        "retry-after",
        "retry-after-ms",
        "x-request-id",
        "request-id",
    }
)
"""The only headers of the provider's answer the SDKs see (round 1, RT-4): their debug logs print the answer's headers
(`OPENAI_LOG`, `ANTHROPIC_LOG`), so a header that echoes the key never reaches them. Rate-limit counts are dropped with
the rest; nothing here reads them."""

_PLACEHOLDER: Final = "not-the-key"
"""What the SDKs hold as their key: the guard drops their auth header and sets the real one."""

_STREAM_VERSION: Final = 7

_PIECE: Final = 64 * 1024
"""The request's body is sent in pieces of this size, so the wait measures the upload's silence (F2)."""

# The library's first-run banner (stderr, to a terminal or a coding agent): the sidecar owns its output (D8).
pydantic_ai.BANNER_ENABLED = False


def _origin(scheme: str, host: str, port: int | None) -> Origin | None:
    scheme = scheme.lower()
    return origin(scheme, host.strip("[]"), port if port is not None else (443 if scheme == "https" else 80))


def check_address(address: str) -> Origin | None:
    """The address's origin when the address may be used (https, or http to this computer; no user or password in
    it), else None. Parsed as the client parses the request's URL (`httpx2.URL`), so the guard compares like with
    like, and refused unless `app.platform.origin.origin_of` reads the same origin (S1508): the origin the key and
    headers were saved under is then the one the guard sends to."""
    try:
        url = httpx2.URL(address)
    except httpx2.InvalidURL:
        return None
    if url.userinfo:
        return None
    found = _origin(url.scheme, url.raw_host.decode("ascii", "replace"), url.port)
    return found if found is not None and found == origin_of(address) else None


def _resolves_to_loopback(origin: Origin) -> bool:
    """Plain http to `localhost` only when every address the name resolves to is this computer's (round 1, red team
    Q1: a hosts file may point the name elsewhere); an IP literal is judged by `_origin`, https needs no check. Run on
    a worker thread (a name lookup). Stated limit: the connection resolves the name again; a hosts file changed
    between the two lookups is not seen."""
    if origin.scheme != "http" or origin.host != "localhost":
        return True
    try:
        found = socket.getaddrinfo(origin.host, origin.port, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    return bool(found) and all(ipaddress.ip_address(str(info[4][0]).split("%")[0]).is_loopback for info in found)


class _Refused(httpx2.TransportError):
    """The guard refused a request: another origin."""


class _TooLarge(httpx2.TransportError):
    """The answer passed `MAX_ANSWER_BYTES`."""


class _Encoded(httpx2.TransportError):
    """The answer carries a content encoding though `identity` was asked for: refused (decoded, it is unbounded)."""


class _ToolFailed(Exception):
    """A tool's `run` raised: the turn ends (`tool_failed`)."""


class _Watched(httpx2.AsyncByteStream):
    """The answer's bytes: each within `wait` seconds of the last, at most `MAX_ANSWER_BYTES` in all."""

    def __init__(self, inner: httpx2.AsyncByteStream, wait: float, request: httpx2.Request) -> None:
        self._inner = inner
        self._wait = wait
        self._request = request

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        chunks = self._inner.__aiter__()
        total = 0
        while True:
            try:
                with anyio.fail_after(self._wait):
                    chunk = await anext(chunks)
            except StopAsyncIteration:
                return
            except TimeoutError:
                msg = "no byte within the wait"
                raise httpx2.ReadTimeout(msg, request=self._request) from None
            total += len(chunk)
            if total > MAX_ANSWER_BYTES:
                msg = "the answer is too large"
                raise _TooLarge(msg, request=self._request)
            yield chunk

    @override
    async def aclose(self) -> None:
        await self._inner.aclose()


class _Sending(httpx2.AsyncByteStream):
    """The request's body in pieces of `_PIECE` bytes: the transport takes the next piece only once the last is written,
    so each piece taken is progress of the upload (S1507 round 1, F2)."""

    def __init__(self, inner: httpx2.AsyncByteStream, progress: Callable[[], None]) -> None:
        self._inner = inner
        self._progress = progress

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self._inner:
            for start in range(0, len(chunk), _PIECE):
                self._progress()
                yield chunk[start : start + _PIECE]
        self._progress()

    @override
    async def aclose(self) -> None:
        await self._inner.aclose()


class Guard(httpx2.AsyncBaseTransport):
    """The request guard (the module's docstring)."""

    def __init__(
        self, inner: httpx2.AsyncBaseTransport, origin: Origin, kind: Kind, credentials: Credentials, limits: Limits
    ) -> None:
        self._inner = inner
        self._origin = origin
        self._kind = kind
        self._credentials = credentials
        self._wait = limits.wait

    def _headers(self, request: httpx2.Request) -> httpx2.Headers:
        kept = [(name, value) for name, value in request.headers.multi_items() if name.lower() in SENT_HEADERS]
        headers = httpx2.Headers(kept)
        headers["host"] = request.url.netloc.decode("ascii")
        headers["accept-encoding"] = "identity"  # the answer's bound counts what is read (F1): no compressed answer
        for name, value in self._credentials.headers:  # S1508: the user's request headers, saved for this origin
            lower = name.lower()
            if lower in RESERVED_HEADERS or lower.startswith("proxy-") or lower in headers:
                msg = "a request header Finzytrack sets itself"  # never sent: checked when saved, held here too
                raise _Refused(msg, request=request)
            headers[lower] = value.reveal()
        key = self._credentials.key
        if key is not None:
            if self._kind == "anthropic":
                headers["x-api-key"] = key.reveal()
            else:
                headers["authorization"] = "Bearer " + key.reveal()
        return headers

    @override
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        url = request.url
        if _origin(url.scheme, url.raw_host.decode("ascii", "replace"), url.port) != self._origin:
            msg = "not the model's address"
            raise _Refused(msg, request=request)
        body = request.stream
        if not isinstance(body, httpx2.AsyncByteStream):  # an async client sends async bytes; fail closed
            msg = "not an async request"
            raise _Refused(msg, request=request)
        request.headers = self._headers(request)
        silence = anyio.CancelScope(deadline=anyio.current_time() + self._wait)

        def progress() -> None:
            silence.deadline = anyio.current_time() + self._wait

        request.stream = _Sending(body, progress)
        response: httpx2.Response | None = None
        with silence:
            response = await self._inner.handle_async_request(request)
        if response is None:  # `wait` seconds passed with no byte sent and no answer
            msg = "no progress within the wait"
            raise httpx2.ReadTimeout(msg, request=request)
        encoding = response.headers.get("content-encoding", "identity").strip().lower()
        answer = response.stream
        if encoding != "identity" or not isinstance(answer, httpx2.AsyncByteStream):
            await response.aclose()
            msg = "a compressed or unreadable answer"
            raise _Encoded(msg, request=request)
        response.headers = httpx2.Headers(
            [(name, value) for name, value in response.headers.multi_items() if name.lower() in KEPT_ANSWER_HEADERS]
        )
        response.stream = _Watched(answer, self._wait, request)
        return response

    @override
    async def aclose(self) -> None:
        await self._inner.aclose()


def _chain(exc: BaseException) -> Iterator[BaseException]:
    seen: set[int] = set()
    todo: list[BaseException] = [exc]
    while todo:
        e = todo.pop(0)
        if id(e) in seen:
            continue
        seen.add(id(e))
        yield e
        if isinstance(e, BaseExceptionGroup):
            todo.extend(e.exceptions)  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
        todo.extend(x for x in (e.__cause__, e.__context__) if x is not None)


def _status(e: BaseException) -> int | None:
    if isinstance(e, ModelHTTPError):
        return e.status_code
    if isinstance(e, (openai.APIStatusError, anthropic.APIStatusError)):
        return e.status_code
    return None


def _why(exc: BaseException) -> FailWhy:
    """The failure's kind from the exception's chain (the module's docstring)."""
    chain = list(_chain(exc))
    for e in chain:
        if isinstance(e, _Refused):
            return "address_refused"
        if isinstance(e, (_TooLarge, _Encoded)):
            return "bad_answer"
        if isinstance(e, _ToolFailed):
            return "tool_failed"
    for e in chain:
        if isinstance(e, UsageLimitExceeded):
            return "too_many_steps"
        if isinstance(e, (httpx2.TimeoutException, openai.APITimeoutError, anthropic.APITimeoutError)):
            return "timed_out"
        status = _status(e)
        if status is not None:
            return "key_refused" if status in (401, 403) else "rate_limited" if status == 429 else "provider_error"
        if isinstance(e, (httpx2.TransportError, openai.APIConnectionError, anthropic.APIConnectionError)):
            return "unreachable"
        if isinstance(e, (UnexpectedModelBehavior, ValidationError)):
            return "bad_answer"
    return "provider_error"


def _content(parts: Sequence[Part]) -> list[UserContent]:
    return [
        part.text if isinstance(part, Text) else BinaryContent(part.data, media_type=part.media_type) for part in parts
    ]


def _agent_tool(tool: Tool) -> AgentTool[object]:
    async def call(**args: object) -> str:
        try:
            return await tool.run(args)
        except Exception:  # noqa: BLE001, S110 (any tool exception ends the turn; raised below, without its text)
            pass
        raise _ToolFailed

    return AgentTool.from_schema(call, tool.name, tool.description, dict(tool.schema), sequential=True)


def _history(data: bytes) -> list[ModelMessage] | None:
    if not data:
        return []
    try:
        return ModelMessagesTypeAdapter.validate_json(data)
    except ValidationError:
        return None


def _finished(messages: Sequence[ModelMessage]) -> tuple[str, ...]:
    return tuple(
        part.tool_call_id
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    )


class _Stream(VercelAIEventStream[object, str]):
    """Pydantic AI's v7 writer with our error words; it keeps the failure's kind and the run's result."""

    failure: FailWhy | None = None
    finished: AgentRunResult[str] | None = None

    @override
    async def on_error(self, error: Exception) -> AsyncIterator[BaseChunk]:
        self.failure = _why(error)
        async for chunk in super().on_error(error):
            yield ErrorChunk(error_text=words(self.failure)) if isinstance(chunk, ErrorChunk) else chunk

    @override
    async def handle_run_result(self, event: AgentRunResultEvent) -> AsyncIterator[BaseChunk]:
        self.finished = event.result
        async for chunk in super().handle_run_result(event):
            yield chunk


@dataclass(frozen=True, slots=True)
class _Built:
    client: httpx2.AsyncClient
    agent: Agent[object, object]
    settings: ModelSettings
    history: list[ModelMessage]


def _turn_result(result: AgentRunResult[str]) -> TurnResult:
    """On a worker thread: the history's bytes (as large as the chat, images included) and the turn's counts."""
    usage = result.usage
    return TurnResult(
        history=ModelMessagesTypeAdapter.dump_json(result.all_messages()),
        usage=Usage(usage.requests, usage.input_tokens, usage.output_tokens),
        finished_calls=_finished(result.new_messages()),
    )


class PydanticAiLlm:
    """The `Llm` port's adapter (the module's docstring). `transport` makes the transport under the guard (tests: a
    scripted provider); `limiter` holds the worker threads (AS0: `AI_THREADS`)."""

    def __init__(
        self,
        *,
        transport: Callable[[], httpx2.AsyncBaseTransport] | None = None,
        limiter: anyio.CapacityLimiter | None = None,
    ) -> None:
        self._transport = transport or (lambda: httpx2.AsyncHTTPTransport(trust_env=False, retries=0))
        self._limiter = limiter

    def _open(self, address: str, key: KeySource) -> tuple[Origin, Credentials]:
        """On a worker thread: the address (before the key: refused first), then the credentials saved for its origin,
        the one the guard sends to (S1508). Anything raised while reading them is `key_unreadable` without its text
        (round 1, F4/RT-2): a `KeySource` may put the key in its message."""
        origin = check_address(address)
        if origin is None or not _resolves_to_loopback(origin):
            raise LlmFailed("address_refused")
        credentials: Credentials | None = None
        why: FailWhy | None = None
        try:
            credentials = key(origin)
        except Exception:  # noqa: BLE001 (raised below as `key_unreadable`, without its text)
            why = "key_unreadable"
        if why is not None or not isinstance(credentials, Credentials):
            raise LlmFailed("key_unreadable")
        return origin, credentials

    def _build(
        self,
        model: Model,
        key: KeySource,
        limits: Limits,
        instructions: str,
        output: object,
        tools: Sequence[Tool],
        history: bytes = b"",
    ) -> _Built:
        """On a worker thread: the history and the address (both before the key: refused first), the key, then the
        guard, the clients, the model and the agent. Anything raised while building is one `LlmFailed` without its
        text (round 1, F4/RT-2): a library may put the key in its message."""
        messages = _history(history)
        if messages is None:
            raise LlmFailed("bad_history")
        origin, credentials = self._open(model.address, key)
        built: _Built | None = None
        why: FailWhy | None = None
        try:
            built = self._assemble(model, origin, credentials, limits, instructions, output, tools, messages)
        except Exception:  # noqa: BLE001 (raised below as `setup_failed`, without its text)
            why = "setup_failed"
        if why is not None or built is None:
            raise LlmFailed("setup_failed")
        return built

    def _client(
        self, kind: Kind, address: str, origin: Origin, credentials: Credentials, limits: Limits
    ) -> tuple[httpx2.AsyncClient, anthropic.AsyncAnthropic | openai.AsyncOpenAI]:
        guard = Guard(self._transport(), origin, kind, credentials, limits)
        timeout = httpx2.Timeout(limits.wait)
        client = httpx2.AsyncClient(transport=guard, follow_redirects=False, trust_env=False, timeout=timeout)
        if kind == "anthropic":
            return client, anthropic.AsyncAnthropic(
                api_key=_PLACEHOLDER, base_url=address, http_client=client, max_retries=0, timeout=timeout
            )
        return client, openai.AsyncOpenAI(
            api_key=_PLACEHOLDER, base_url=address, http_client=client, max_retries=0, timeout=timeout
        )

    def _assemble(
        self,
        model: Model,
        origin: Origin,
        credentials: Credentials,
        limits: Limits,
        instructions: str,
        output: object,
        tools: Sequence[Tool],
        messages: list[ModelMessage],
    ) -> _Built:
        client, sdk = self._client(model.kind, model.address, origin, credentials, limits)
        agent_model: AgentModel
        if isinstance(sdk, anthropic.AsyncAnthropic):
            agent_model = AnthropicModel(model.name, provider=AnthropicProvider(anthropic_client=sdk))
        else:
            agent_model = OpenAIChatModel(model.name, provider=OpenAIProvider(openai_client=sdk))
        settings = ModelSettings()
        if limits.answer_tokens is not None:
            settings["max_tokens"] = limits.answer_tokens
        if tools or output is not str:
            settings["parallel_tool_calls"] = False
        if model.tuning.temperature is not None:  # S1508: the user's Advanced settings
            settings["temperature"] = model.tuning.temperature
        if model.tuning.extra:
            settings["extra_body"] = dict(model.tuning.extra)
        agent = Agent(
            agent_model,
            output_type=cast("OutputSpec[object]", output),
            instructions=instructions,
            tools=[_agent_tool(t) for t in tools],
            retries=1,
        )
        return _Built(client, agent, settings, messages)

    async def read[T: BaseModel](
        self,
        model: Model,
        key: KeySource,
        instructions: str,
        content: Sequence[Part],
        schema: type[T],
        limits: Limits,
    ) -> T:
        if has_image(content) and not model.caps.images:
            raise LlmFailed("cannot_read_images")
        if check_address(model.address) is None:
            raise LlmFailed("address_refused")
        output: object = schema if model.caps.tools else PromptedOutput(schema)
        built = await anyio.to_thread.run_sync(
            self._build, model, key, limits, instructions, output, (), limiter=self._limiter
        )
        why: FailWhy
        try:
            async with built.client:
                result = await built.agent.run(_content(content), model_settings=built.settings)
        except Exception as exc:  # noqa: BLE001 (every failure is one LlmFailed; its text is dropped below)
            why = _why(exc)
        else:
            if isinstance(result.output, schema):
                return result.output
            why = "bad_answer"
        raise LlmFailed(why)

    async def converse(
        self,
        model: Model,
        key: KeySource,
        instructions: str,
        history: bytes,
        prompt: Sequence[Part],
        tools: Sequence[Tool],
        limits: Limits,
        emit: Emit,
    ) -> TurnResult:
        if tools and not model.caps.tools:
            raise LlmFailed("cannot_use_tools")
        if has_image(prompt) and not model.caps.images:
            raise LlmFailed("cannot_read_images")
        if check_address(model.address) is None:
            raise LlmFailed("address_refused")
        built = await anyio.to_thread.run_sync(
            self._build, model, key, limits, instructions, str, tools, history, limiter=self._limiter
        )
        stream = _Stream(sdk_version=_STREAM_VERSION)
        failure: FailWhy | None = None
        try:
            async with (
                built.client,
                built.agent.run_stream_events(
                    _content(prompt),
                    message_history=built.history,
                    model_settings=built.settings,
                    usage_limits=UsageLimits(request_limit=limits.steps),
                ) as events,
            ):
                async for chunk in stream.transform_stream(events):
                    await emit(stream.encode_event(chunk))
        except Exception as exc:  # noqa: BLE001 (a failure outside the run's stream; its text is dropped below)
            failure = _why(exc)
        failure = failure or stream.failure
        if failure is not None or stream.finished is None:
            raise LlmFailed(failure or "provider_error")
        return await anyio.to_thread.run_sync(_turn_result, stream.finished, limiter=self._limiter)

    async def probe(self, model: Model, key: KeySource, limits: Limits) -> Probe:
        """Test connection (S1508; the module's docstring "Test connection"): a structured answer by a tool call, or,
        when the service refuses that or answers otherwise, one plain answer (it cannot use tools); then a small red
        picture to name (it can read pictures when the answer says red). A failure of the first answer is the
        probe's failure; the picture's failure only means it cannot read pictures."""
        if check_address(model.address) is None:
            raise LlmFailed("address_refused")
        started = time.monotonic()
        try:
            await self.read(
                replace(model, caps=ModelCaps(tools=True, images=False)),
                key,
                _PROBE_INSTRUCTIONS,
                [Text(_PROBE_TOOLS)],
                _Pong,
                limits,
            )
            tools = True
        except LlmFailed as failed:
            if failed.why not in ("provider_error", "bad_answer"):
                raise
            started = time.monotonic()
            await self._say(model, key, limits, [Text(_PROBE_PLAIN)])
            tools = False
        seconds = time.monotonic() - started
        try:
            seen = await self._say(model, key, limits, [Text(_PROBE_IMAGE), Image(_RED_SQUARE, "image/png")])
        except LlmFailed:
            seen = ""
        return Probe(seconds=seconds, tools=tools, images=_says_red(seen))

    async def _say(self, model: Model, key: KeySource, limits: Limits, content: Sequence[Part]) -> str:
        """One plain text answer (the probe's), bounded to `_PROBE_ANSWER` characters."""
        built = await anyio.to_thread.run_sync(
            self._build, model, key, limits, _PROBE_INSTRUCTIONS, str, (), limiter=self._limiter
        )
        why: FailWhy
        try:
            async with built.client:
                result = await built.agent.run(_content(content), model_settings=built.settings)
        except Exception as exc:  # noqa: BLE001 (every failure is one LlmFailed; its text is dropped below)
            why = _why(exc)
        else:
            if isinstance(result.output, str):
                return result.output[:_PROBE_ANSWER]
            why = "bad_answer"
        raise LlmFailed(why)

    async def models(self, kind: Kind, address: str, key: KeySource, limits: Limits) -> tuple[str, ...]:
        """The service's model names (S1508; `GET <address>/models`, OpenAI's and Anthropic's own list), the first
        page only: those that are a model's name (`model_name_ok`), each once, sorted, at most `MAX_MODELS`."""
        if check_address(address) is None:
            raise LlmFailed("address_refused")

        def build() -> tuple[httpx2.AsyncClient, anthropic.AsyncAnthropic | openai.AsyncOpenAI] | None:
            origin, credentials = self._open(address, key)
            try:
                return self._client(kind, address, origin, credentials, limits)
            except Exception:  # noqa: BLE001 (raised below as `setup_failed`, without its text)
                return None

        built = await anyio.to_thread.run_sync(build, limiter=self._limiter)
        if built is None:
            raise LlmFailed("setup_failed")
        client, sdk = built
        found: list[object] = []
        why: FailWhy | None = None
        try:
            async with client:
                if isinstance(sdk, anthropic.AsyncAnthropic):
                    page_a = await sdk.models.list(limit=MAX_MODEL_NAMES)
                    found = [getattr(item, "id", None) for item in page_a.data]
                else:
                    page_o = await sdk.models.list()
                    found = [getattr(item, "id", None) for item in page_o.data]
        except Exception as exc:  # noqa: BLE001 (every failure is one LlmFailed; its text is dropped below)
            why = _why(exc)
        if why is not None:
            raise LlmFailed(why)
        names = sorted({name for name in found if isinstance(name, str) and model_name_ok(name)})
        return tuple(names[:MAX_MODEL_NAMES])


def _says_red(answer: str) -> bool:
    """The picture was read (round 1, F-2/RT2): the answer names red as a word and says no "not", "no", "cannot" or
    "can't" ("Red.", "It is red."; never "shared", "required", "not red", "I cannot see a picture")."""
    words = _WORDS.findall(answer.lower())
    return "red" in words and not (_NEGATIONS & set(words))


_WORDS: Final = re.compile(r"[a-z]+")
_NEGATIONS: Final = frozenset({"not", "no", "cannot", "t", "unable", "none"})
"""`t` is the end of "can't", "don't", "isn't"."""


class _Pong(BaseModel):
    ok: bool


_PROBE_INSTRUCTIONS: Final = "This is a connection test by Finzytrack. Answer briefly."
_PROBE_TOOLS: Final = "Answer with ok set to true."
_PROBE_PLAIN: Final = "Answer with the word OK."
_PROBE_IMAGE: Final = "What colour is this picture? Answer with one word."
_PROBE_ANSWER: Final = 200


_RED_SQUARE: Final = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x08\x00\x00\x00\x08\x08\x02\x00\x00\x00Km)\xdc\x00\x00\x00\x12IDATx"
    b"\x9cc\xf8\xcf\xc0\x80\x15a\x17\x1d\xb4\x12\x00(\xff?\xc1n\xec\xdfa\x00\x00\x00\x00IEND\xaeB`\x82"
)
"""An 8 by 8 red PNG (nothing of the user's): Test connection's picture. `tests/platform/test_llm.py` decodes it."""
