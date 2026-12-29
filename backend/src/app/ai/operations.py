"""The AI provider's operations, the window's alone (L-assistant §A.3.1 "AI Assistant", §B.4 rows `ai.provider.*`,
§B.5, §B.7, T10, T14, T17; ADR-0021 and its amendment of 2026-12-19; S1508). The provider itself, its two files and
the rules they keep are `app.platform.ai_provider`'s.

- **`ai.provider.get`**: the provider's settings, whether a key is saved for the address, the request headers' names,
  the host a key or header is saved for when it is not the address's (`elsewhere`: the address-change question is
  still open), each file's problem, and the presets. Never a key or header value.
- **`ai.provider.set {request_id, preset, address?, model?, advanced?, secrets?, expected_fingerprint}`**: the settings,
  whole; `expected_fingerprint` is `get`'s when the section opened (T28): another window's save since is
  `SETTINGS_CHANGED`. `address`
  defaults to the preset's (required for Other OpenAI-compatible); https, or plain http to this computer only
  (`PROVIDER_URL_INSECURE`). **The address-change question** (T14): when a key or request header is saved for an
  origin other than the new address's, the save is refused (`AI_ADDRESS_QUESTION {host, saved_for}`, nothing
  written) unless `secrets` answers it: `remove` drops them, `keep` keeps them for the new address.
- **`ai.provider.key.set {request_id, key}`**, **`.key.clear`**, **`ai.provider.header.set {request_id, name,
  value}`**, **`.header.clear {request_id, name}`**: the key and the request headers of the address saved now, saved
  at once (outside the section's Save; Settings shows "Saved"); never shown back.
- **`ai.provider.test {request_id}`**: Test connection on the saved provider: `{seconds, tools, images, recorded}`;
  the caps are recorded for the saved model (`recorded`), or `AI_FAILED {why, words}`.
- **`ai.provider.models`** (POST, T10): the service's model names.

**The window's alone** (`agents=False`; owner's Q2: "A"): an AI app or the built-in assistant gets
`OPERATION_UNKNOWN`, and no MCP tool exists, so neither can read the provider, its address or its model, nor set a
key. **Outside the answer book** (`answer_book=False`): an app operation has no workspace's answer book, and every one
of these is idempotent by its effect (the same settings or the same value written again; a test run again), so a
repeat runs again; a key or header value is a `Secret` from the field on and is in no answer, digest or log. **Every
stage declares `writes="config"`** (`x-ft-writes`; S1038's rule for a window-only write with no plan, met at S1513):
the settings or the keys file, and for `test` the caps it records in the settings file.
"""

from __future__ import annotations

from typing import Annotated, Any, Final, Literal, Self, cast

from pydantic import BaseModel, Field, JsonValue, StrictFloat, StrictInt, model_validator

from app.ops.context import OpContext
from app.ops.fields import RerunRequestId, SecretText
from app.ops.op import NoInput, Op
from app.platform.ai_provider import (
    ANSWER_TOKENS,
    DEFAULT_STEPS,
    DEFAULT_TEMPERATURE,
    DEFAULT_WAIT,
    PRESETS,
    STEPS,
    TEMPERATURE,
    WAIT,
    AiProvider,
    PresetId,
    Settings,
    State,
    extra_problem,
    preset,
)
from app.platform.errors import ErrorCode, error
from app.platform.llm import MAX_HEADER_NAME, header_name_problem, model_name_ok
from app.platform.origin import MAX_ADDRESS
from app.platform.secrets import sendable_problem

__all__ = ["OPERATIONS"]


# --- the answers ---


class CapsData(BaseModel, frozen=True):
    """What Test connection found the model can do."""

    tools: bool
    images: bool


class AdvancedData(BaseModel, frozen=True):
    temperature: float | None
    answer_tokens: int | None
    steps: int
    wait: int
    extra: dict[str, JsonValue]


class PresetData(BaseModel, frozen=True):
    id: PresetId
    label: str
    address: str | None


class ProviderData(BaseModel, frozen=True):
    """The provider as the window shows it (the module's docstring); never a key or header value."""

    preset: PresetId | None
    address: str | None
    model: str | None
    caps: CapsData | None
    advanced: AdvancedData | None
    has_key: bool
    header_names: list[str]
    elsewhere: str | None
    """The host a key or header is saved for when it is not the address's: the address-change question is open, and no
    AI call is made until it is answered."""
    problem: Literal["damaged", "newer", "unreadable", "shared"] | None
    """The settings file's: not set up until it is fixed (`damaged`: the next save replaces it)."""
    keys_problem: Literal["damaged", "newer", "unreadable", "shared"] | None
    """The keys file's: nothing is sent and nothing saved until it is fixed."""
    fingerprint: str
    """The settings as read now: `ai.provider.set` takes it back as `expected_fingerprint` (T28)."""
    presets: list[PresetData]


class TestData(BaseModel, frozen=True):
    seconds: float
    """Until the first answer, to a tenth of a second."""
    tools: bool
    images: bool
    recorded: bool
    """Whether the caps were saved for the model (not when the provider changed meanwhile, or the write failed)."""


class ModelsData(BaseModel, frozen=True):
    models: list[str]


def _data(state: State) -> ProviderData:
    s = state.settings
    return ProviderData(
        preset=None if s is None else s.preset,
        address=None if s is None else s.address,
        model=None if s is None else s.model,
        caps=None if s is None or s.caps is None else CapsData(tools=s.caps.tools, images=s.caps.images),
        advanced=None
        if s is None
        else AdvancedData(
            temperature=s.temperature,
            answer_tokens=s.answer_tokens,
            steps=s.steps,
            wait=s.wait,
            extra=cast("dict[str, JsonValue]", dict(s.extra)),  # JSON read back from our own file
        ),
        has_key=state.has_key,
        header_names=list(state.header_names),
        elsewhere=state.elsewhere,
        problem=state.problem,
        keys_problem=state.keys_problem,
        fingerprint=state.fingerprint,
        presets=[PresetData(id=p.id, label=p.label, address=p.address) for p in PRESETS],
    )


# --- the inputs ---


class AdvancedInput(BaseModel, frozen=True, extra="forbid"):
    """The Advanced settings (§B.5's table); a field left out takes its default."""

    temperature: StrictFloat | None = Field(default=DEFAULT_TEMPERATURE, ge=TEMPERATURE[0], le=TEMPERATURE[1])
    """None: the provider's own (for a model that refuses a temperature)."""
    answer_tokens: StrictInt | None = Field(default=None, ge=ANSWER_TOKENS[0], le=ANSWER_TOKENS[1])
    """None: the preset's default (Anthropic 8192; the server's own for OpenAI-compatible)."""
    steps: StrictInt = Field(default=DEFAULT_STEPS, ge=STEPS[0], le=STEPS[1])
    wait: StrictInt = Field(default=DEFAULT_WAIT, ge=WAIT[0], le=WAIT[1])
    extra: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])
    """A JSON object merged into every request's body (no key that has its own setting or is named like a header)."""

    @model_validator(mode="after")
    def _extra(self) -> Self:
        problem = extra_problem(self.extra)
        if problem is not None:
            raise ValueError(problem)
        return self


class SetProvider(BaseModel, frozen=True, extra="forbid"):
    request_id: RerunRequestId
    preset: PresetId
    address: Annotated[str, Field(min_length=1, max_length=MAX_ADDRESS)] | None = None
    """The API's base URL; None: the preset's (required for `other`)."""
    model: str | None = Field(default=None, min_length=1, max_length=200)
    advanced: AdvancedInput = Field(default_factory=AdvancedInput)
    secrets: Literal["remove", "keep"] | None = None
    """The address-change question's answer (the module's docstring)."""
    expected_fingerprint: str = Field(min_length=1, max_length=64)
    """`ai.provider.get`'s `fingerprint` when the section was opened (T28): another save since is
    `SETTINGS_CHANGED`."""

    @model_validator(mode="after")
    def _in_form(self) -> Self:
        if self.preset == "other" and self.address is None:
            msg = "an Other OpenAI-compatible provider needs its server address"
            raise ValueError(msg)
        if self.model is not None and not model_name_ok(self.model):
            msg = "a model's name is visible characters with no space"
            raise ValueError(msg)
        return self


class SetKey(BaseModel, frozen=True, extra="forbid"):
    request_id: RerunRequestId
    key: SecretText

    @model_validator(mode="after")
    def _sendable(self) -> Self:
        problem = sendable_problem(self.key)
        if problem is not None:
            raise ValueError(problem)
        return self


class ClearKey(BaseModel, frozen=True, extra="forbid"):
    request_id: RerunRequestId


class SetHeader(BaseModel, frozen=True, extra="forbid"):
    request_id: RerunRequestId
    name: str = Field(min_length=1, max_length=MAX_HEADER_NAME)
    value: SecretText

    @model_validator(mode="after")
    def _sendable(self) -> Self:
        problem = sendable_problem(self.value)
        if problem is not None:
            raise ValueError(problem)
        return self


class ClearHeader(BaseModel, frozen=True, extra="forbid"):
    request_id: RerunRequestId
    name: str = Field(min_length=1, max_length=MAX_HEADER_NAME)


class TestInput(BaseModel, frozen=True, extra="forbid"):
    request_id: RerunRequestId


# --- the runs ---


def _provider(ctx: OpContext) -> AiProvider:
    found = ctx.ai_provider()
    if found is None:  # pragma: no cover (a host built without the provider: a wiring bug)
        raise error(ErrorCode.INTERNAL)
    return found


def _get(ctx: OpContext, inp: NoInput) -> ProviderData:
    return _data(_provider(ctx).state())


def _set(ctx: OpContext, inp: SetProvider) -> ProviderData:
    chosen = preset(inp.preset)
    if chosen is None:  # pragma: no cover (the input's Literal)
        raise error(ErrorCode.VALIDATION_FAILED)
    address = inp.address if inp.address is not None else chosen.address or ""  # `other` has one (the validator)
    advanced = inp.advanced
    settings = Settings(
        preset=inp.preset,
        address=address,
        model=inp.model,
        caps=None,
        temperature=advanced.temperature,
        answer_tokens=advanced.answer_tokens if "answer_tokens" in advanced.model_fields_set else chosen.answer_tokens,
        steps=advanced.steps,
        wait=advanced.wait,
        extra=dict(advanced.extra),
    )
    return _data(_provider(ctx).save(settings, inp.secrets, inp.expected_fingerprint))


def _set_key(ctx: OpContext, inp: SetKey) -> ProviderData:
    return _data(_provider(ctx).set_key(inp.key))


def _clear_key(ctx: OpContext, inp: ClearKey) -> ProviderData:
    return _data(_provider(ctx).clear_key())


def _set_header(ctx: OpContext, inp: SetHeader) -> ProviderData:
    if header_name_problem(inp.name) is not None:
        raise error(ErrorCode.HEADER_NAME_INVALID)
    return _data(_provider(ctx).set_header(inp.name, inp.value))


def _clear_header(ctx: OpContext, inp: ClearHeader) -> ProviderData:
    return _data(_provider(ctx).clear_header(inp.name))


def _test(ctx: OpContext, inp: TestInput) -> TestData:
    found, recorded = _provider(ctx).test()
    return TestData(seconds=round(found.seconds, 1), tools=found.tools, images=found.images, recorded=recorded)


def _models(ctx: OpContext, inp: NoInput) -> ModelsData:
    return ModelsData(models=list(_provider(ctx).models()))


_KEYS: Final = (ErrorCode.AI_NOT_SET_UP, ErrorCode.AI_KEYS_UNAVAILABLE, ErrorCode.AI_KEY_NOT_SAVED)
_CALLS: Final = (
    ErrorCode.AI_NOT_SET_UP,
    ErrorCode.AI_FAILED,
    ErrorCode.AI_KEYS_UNAVAILABLE,
    ErrorCode.AI_ADDRESS_QUESTION,
)


GET: Final[Op[Any, Any]] = Op(
    name="ai.provider.get",
    version=1,
    kind="query",
    scope="app",
    summary="The AI provider of this computer, whether a key is saved and the request headers' names (the window).",
    input=NoInput,
    output=ProviderData,
    errors=(),
    run=_get,
    agents=False,
)

SET: Final[Op[Any, Any]] = Op(
    name="ai.provider.set",
    version=1,
    kind="stage",
    scope="app",
    summary="Save the AI provider of this computer: its preset, address, model and Advanced settings (the window).",
    input=SetProvider,
    output=ProviderData,
    errors=(
        ErrorCode.PROVIDER_URL_INSECURE,
        ErrorCode.AI_ADDRESS_QUESTION,
        ErrorCode.AI_SETTINGS_UNAVAILABLE,
        ErrorCode.AI_SETTINGS_NOT_SAVED,
        ErrorCode.AI_KEYS_UNAVAILABLE,
        ErrorCode.AI_KEY_NOT_MOVED,
        ErrorCode.AI_HEADERS_FULL,
        ErrorCode.SETTINGS_CHANGED,
    ),
    run=_set,
    agents=False,
    answer_book=False,
    declared_writes="config",
)

KEY_SET: Final[Op[Any, Any]] = Op(
    name="ai.provider.key.set",
    version=1,
    kind="stage",
    scope="app",
    summary="Save the AI provider's key for its address on this computer (the window).",
    input=SetKey,
    output=ProviderData,
    errors=(
        ErrorCode.AI_NOT_SET_UP,
        ErrorCode.AI_KEYS_UNAVAILABLE,
        ErrorCode.AI_KEY_NOT_SAVED,
        ErrorCode.AI_ADDRESS_QUESTION,
    ),
    run=_set_key,
    agents=False,
    answer_book=False,
    declared_writes="config",
)

KEY_CLEAR: Final[Op[Any, Any]] = Op(
    name="ai.provider.key.clear",
    version=1,
    kind="stage",
    scope="app",
    summary="Remove the AI provider's key from this computer (the window).",
    input=ClearKey,
    output=ProviderData,
    errors=_KEYS,
    run=_clear_key,
    agents=False,
    answer_book=False,
    declared_writes="config",
)

HEADER_SET: Final[Op[Any, Any]] = Op(
    name="ai.provider.header.set",
    version=1,
    kind="stage",
    scope="app",
    summary="Save a request header for the AI provider's address on this computer (the window).",
    input=SetHeader,
    output=ProviderData,
    errors=(
        ErrorCode.AI_NOT_SET_UP,
        ErrorCode.AI_KEYS_UNAVAILABLE,
        ErrorCode.AI_KEY_NOT_SAVED,
        ErrorCode.AI_ADDRESS_QUESTION,
        ErrorCode.HEADER_NAME_INVALID,
        ErrorCode.AI_HEADERS_FULL,
    ),
    run=_set_header,
    agents=False,
    answer_book=False,
    declared_writes="config",
)

HEADER_CLEAR: Final[Op[Any, Any]] = Op(
    name="ai.provider.header.clear",
    version=1,
    kind="stage",
    scope="app",
    summary="Remove a request header of the AI provider from this computer (the window).",
    input=ClearHeader,
    output=ProviderData,
    errors=_KEYS,
    run=_clear_header,
    agents=False,
    answer_book=False,
    declared_writes="config",
)

TEST: Final[Op[Any, Any]] = Op(
    name="ai.provider.test",
    version=1,
    kind="stage",
    scope="app",
    summary="Test the connection to the AI provider and record what its model can do (the window).",
    input=TestInput,
    output=TestData,
    errors=_CALLS,
    run=_test,
    agents=False,
    answer_book=False,
    declared_writes="config",
)

MODELS: Final[Op[Any, Any]] = Op(
    name="ai.provider.models",
    version=1,
    kind="query",
    scope="app",
    summary="The model names the AI provider offers (the window).",
    input=NoInput,
    output=ModelsData,
    errors=_CALLS,
    run=_models,
    agents=False,
    transport="post",
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (GET, SET, KEY_SET, KEY_CLEAR, HEADER_SET, HEADER_CLEAR, TEST, MODELS)
