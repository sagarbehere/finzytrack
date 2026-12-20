"""The `Llm` port: the one way the backend asks an AI model (ARCHITECTURE.md §2.3; L-assistant §B.2 "The `Llm` port",
§B.3 item 10, §B.7, T13-T15, T35; A-email-import EM11; ADR-0034; S1507).

Two calls, both on the adapter (`app.platform.adapters.llm`, the only module that imports Pydantic AI and the
providers' SDKs):
- `read(model, key, instructions, content, schema, limits) -> schema`: one structured answer, no tools (every Read
  with AI). `content` is a list of parts, `Text` or `Image` (PNG, JPEG or WEBP). An `Image` to a model whose
  `ModelCaps` lack `images` is refused before anything else (`cannot_read_images`): no key read, nothing sent.
- `converse(model, key, instructions, history, prompt, tools, limits, emit) -> TurnResult`: one chat turn. The turn
  runs the model and its tools (one at a time, in the order the model asked), writes the AI SDK v7 UI message stream
  through `emit` (one encoded frame per call), and returns the new history. **The history is opaque bytes** that only
  the adapter writes and reads (`b""` starts a chat): the library's message format never leaves the adapter, and the
  window never sends history (T14). `prompt` is the turn's new message (S1507 D2: §B.2's signature has no way to pass
  it, since the history is opaque).

**The key** (T35; ADR-0021 amendment of 2026-12-19): the caller passes a `KeySource`, a plain function that returns
the provider's key as a `Secret`, or None for a model that needs none (a local model). The adapter calls it on a worker
thread, never on the event loop, after the model's address and caps have passed their checks, and reveals the value in
one place only, the request guard that puts it on the wire (S1507 D3).

**Failures** are one type, `LlmFailed`, whose `why` is one word and whose text is fixed words for the user
(`words`): never the text of the exception that caused it, which may carry the provider's answer or echo the key. It
has no `__cause__` or `__context__` for the same reason.

**Limits** (`Limits`) are the caller's: `wait` is the longest silence, in seconds, in either direction (hang detection:
a long answer that keeps arriving, or a slow steady upload, is not cut; §B.3 item 10's "wait per provider call",
10-600 s, is the setting AI0a2 adds), `answer_tokens` the longest answer, `steps` the model requests of one turn.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol, override

from pydantic import BaseModel

from app.domain.text import Secret

__all__ = [
    "Emit",
    "FailWhy",
    "Image",
    "KeySource",
    "Kind",
    "Limits",
    "Llm",
    "LlmFailed",
    "MediaType",
    "Model",
    "ModelCaps",
    "Part",
    "Text",
    "Tool",
    "TurnResult",
    "Usage",
    "has_image",
    "words",
]

type MediaType = Literal["image/png", "image/jpeg", "image/webp"]
type Kind = Literal["anthropic", "openai"]
"""`anthropic`: Anthropic's messages API; `openai`: an OpenAI-compatible chat completions API (OpenAI, LM Studio,
Ollama, Groq, ...)."""


@dataclass(frozen=True, slots=True)
class Text:
    """Text the model reads as text: typed text, a CSV's lines, a spreadsheet's rows, a PDF's own text."""

    text: str


@dataclass(frozen=True, slots=True)
class Image:
    """A picture the model reads as an image (T15); only to a model whose caps have `images`."""

    data: bytes
    media_type: MediaType

    @override
    def __repr__(self) -> str:
        return f"Image({self.media_type}, {len(self.data)} bytes)"


type Part = Text | Image


def has_image(content: Sequence[Part]) -> bool:
    return any(isinstance(part, Image) for part in content)


@dataclass(frozen=True, slots=True)
class ModelCaps:
    """What a model can do (L6-08; T15): `tools`, call tools (the chat's operations, and a structured answer by a tool
    call); `images`, read pictures. Test connection (AI0a2) finds them; the user's choice of model carries them."""

    tools: bool
    images: bool


@dataclass(frozen=True, slots=True)
class Model:
    """One model at one address: `address` is the API's base URL (`https://api.openai.com/v1`,
    `http://127.0.0.1:1234/v1`), https, or plain http to this computer only (owner, draft 3 Q1: "A")."""

    kind: Kind
    address: str
    name: str
    caps: ModelCaps


type KeySource = Callable[[], Secret | None]
"""Returns the provider's key, or None for a model that needs none. It may block (it reads a file): the adapter runs
it on a worker thread."""


@dataclass(frozen=True, slots=True)
class Limits:
    wait: float
    """Seconds: the longest silence in either direction (no byte of the request taken, no byte of the answer come),
    never a total. `read` asks for its answer whole, so its `wait` must exceed the model's time to answer."""
    answer_tokens: int | None = None
    """The longest answer, in tokens (the provider enforces it); None leaves the provider's default."""
    steps: int = 12
    """Model requests in one `converse` turn (§B.3 item 10: 1-50, 12); `read` makes one, plus one retry."""


@dataclass(frozen=True, slots=True)
class Tool:
    """One tool the model may call in `converse`: its name, its description for the model, the JSON schema of its
    arguments, and `run`, which gets the model's arguments (untrusted: `run` validates them) and answers text (JSON
    text for an operation's answer). `run` answers a refusal as text; an exception from it ends the turn
    (`tool_failed`)."""

    name: str
    description: str
    schema: Mapping[str, object]
    run: Callable[[Mapping[str, object]], Awaitable[str]]


@dataclass(frozen=True, slots=True)
class Usage:
    requests: int
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True, slots=True)
class TurnResult:
    history: bytes
    """The chat after this turn: opaque, for the next `converse` only."""
    usage: Usage
    finished_calls: tuple[str, ...]
    """The tool call ids whose results are in `history`, in order."""


type Emit = Callable[[str], Awaitable[None]]
"""Takes one encoded frame of the AI SDK v7 UI message stream (`data: {...}\\n\\n`), in order."""

type FailWhy = Literal[
    "cannot_read_images",
    "cannot_use_tools",
    "address_refused",
    "key_refused",
    "rate_limited",
    "provider_error",
    "unreachable",
    "timed_out",
    "bad_answer",
    "too_many_steps",
    "bad_history",
    "tool_failed",
    "key_unreadable",
    "setup_failed",
]


def words(why: FailWhy) -> str:
    """The user's words for a failure: short, fixed, never a provider's text."""
    match why:
        case "cannot_read_images":
            return "This model can't read pictures."
        case "cannot_use_tools":
            return "This model can't use tools."
        case "address_refused":
            return "The AI service's address must use https, or plain http on this computer."
        case "key_refused":
            return "The AI service did not answer: it refused the key."
        case "rate_limited":
            return "The AI service did not answer: rate limit reached."
        case "provider_error":
            return "The AI service did not answer: it reported an error."
        case "unreachable":
            return "The AI service did not answer: it could not be reached."
        case "timed_out":
            return "The AI service did not answer in time."
        case "bad_answer":
            return "The AI service's answer could not be read."
        case "too_many_steps":
            return "The AI Assistant stopped: it reached its step limit."
        case "bad_history":
            return "This chat cannot be continued. Start a new chat."
        case "tool_failed":
            return "The AI Assistant stopped: a tool failed."
        case "key_unreadable":
            return "The AI key could not be read. Check Settings → AI Assistant."
        case "setup_failed":
            return "The AI service could not be set up. Nothing was sent."


class LlmFailed(Exception):
    """A call to the model failed; `why` says why in one word, the text is `words(why)` (the module's docstring)."""

    def __init__(self, why: FailWhy) -> None:
        super().__init__(words(why))
        self.why: FailWhy = why


class Llm(Protocol):
    async def read[T: BaseModel](
        self,
        model: Model,
        key: KeySource,
        instructions: str,
        content: Sequence[Part],
        schema: type[T],
        limits: Limits,
    ) -> T: ...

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
    ) -> TurnResult: ...
