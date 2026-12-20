"""The AI provider of this computer: its settings, its key and request headers, and every AI call's way in (L-assistant
§A.3.1 "AI Assistant", §B.4 rows `ai.provider.*`, §B.5's table, §B.6, §B.7, T14, T17, T35; A-email-import EM11;
ADR-0021 and its amendment of 2026-12-19; S1508).

**Two files in the app folder**, never in a workspace folder (INV-27, INV-30):
- `ai_provider.json` (`FILE`), the settings, read as `agents.json` is (`app.platform.agent_access`): `{"format": 1,
  "preset", "address", "model", "caps", "temperature", "answer_tokens", "steps", "wait", "extra"}`. No file is "not
  set up". A file that is not exactly that (`damaged`) is not set up, and the next save replaces it; a `newer` format
  (INV-17), a file the system refuses to read (`unreadable`) or one another account may change (`shared`: it says
  where your data is sent) is not set up either, and is never rewritten. An extra field of format 1 is ignored.
- `secrets/app.env`, the key and the request headers (`app.platform.secrets`, "`app.env`"), each saved with the
  **origin** of the address it was given for (`app.platform.origin`), changed through the secret store's lock.

**The key and headers belong to their address** (T14; the ADR's amendment): `set_key` and `set_header` save them for the
origin of the address saved now. A save of an address of another origin, while a key or header is saved for any origin
but the new one, is refused (`AI_ADDRESS_QUESTION`, nothing written) unless it carries the answer: `remove` drops them,
`keep` moves them to the new origin. Keep is offered only when they are saved for one other origin (round 1, RT3: Keep
never moves a key of a host the question did not name; with two or more only Remove is offered, `can_keep`), and never
past 16 headers for the address (F-4: `AI_HEADERS_FULL`, nothing written). The settings are written first, then the keys
file; if that second write fails, the address is saved and the key and headers stay with the old origin
(`AI_KEY_NOT_MOVED`). **While any key or header is saved for an origin other than the address's** (that failure, or a
hand edit), **no AI call is made**: `ready()` refuses `AI_ADDRESS_QUESTION`, and the `KeySource` it hands the adapter
refuses too, read again at the call. The `KeySource` gives the adapter only the credentials saved for the very origin
the adapter's guard sends to, and refuses any other origin.

**Every AI call** goes through `ready()`: the `Model` (its kind, address, name, caps and the user's Advanced
settings), the `KeySource` and the `Limits`, or a refusal: `AI_NOT_SET_UP` (no usable settings file, or no model when
one is needed), `AI_KEYS_UNAVAILABLE` (the keys file cannot be used: nothing is sent), `AI_ADDRESS_QUESTION`.

**Test connection and the models list** (`test`, `models`): from an operation's worker thread, the `Llm` call runs on
the event loop (`anyio.from_thread`) within the wait (`wait` seconds in all, the setting), so the thread is held at
most that long. A test records the caps it found for the saved model, only if the saved preset, address and model are
still the ones tested (checked under the lock after the call).

**A section's save never overwrites another's** (round 1, F-5; L-assistant §B.5 T28): `state()` answers the settings'
`fingerprint` (a digest of the user's own settings; the caps a test records leave it as it is), and `save` takes the
fingerprint the window's section was opened with: another save since is `SETTINGS_CHANGED`, nothing written, unless it
saved these very settings (a repeat).

**One lock** over both files' read, change and write (one `AiProvider` per app folder per process, built by the
composition root), so two windows never interleave a question's answer with a key's save. **Nothing here logs**, and
no answer holds a key or header value: `state()` gives whether a key is saved and the header names only.
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Final, Literal, cast

import anyio
import anyio.from_thread

from app.domain.errors import DomainError
from app.domain.text import Secret
from app.platform.adapters.app_files import (
    NotAFileError,
    ReplaceFailedError,
    SharedFileError,
    read_app_file,
    replace_app_file,
)
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.secrets_file import AppSecrets
from app.platform.errors import ErrorCode, error
from app.platform.errors.registry import AiAddressQuestionDetails, AiFailedDetails, AiFileUnavailableDetails
from app.platform.llm import (
    MAX_HEADERS,
    Credentials,
    FailWhy,
    KeySource,
    Kind,
    Limits,
    Llm,
    LlmFailed,
    Model,
    ModelCaps,
    Probe,
    Tuning,
    header_name_problem,
    model_name_ok,
    words,
)
from app.platform.origin import Origin, origin_of
from app.platform.secrets import AppEntries, NotSaved, Unavailable

__all__ = [
    "DEFAULT_STEPS",
    "DEFAULT_TEMPERATURE",
    "DEFAULT_WAIT",
    "FILE",
    "MAX_EXTRA_BYTES",
    "PRESETS",
    "REFUSED_EXTRA",
    "AiProvider",
    "Answer",
    "Preset",
    "PresetId",
    "Ready",
    "Settings",
    "State",
    "extra_problem",
    "parse_settings",
]

FILE: Final = "ai_provider.json"
FORMAT: Final = 1
MAX_BYTES: Final = 16 * 1024

type PresetId = Literal["anthropic", "openai", "lm_studio", "ollama", "other"]
type Answer = Literal["remove", "keep"]
type Problem = Literal["damaged", "newer", "unreadable", "shared"]


@dataclass(frozen=True, slots=True)
class Preset:
    """A provider the user picks (D16): its words, the API it speaks, its address (None: the user gives one) and its
    longest answer's default (None: the server's own)."""

    id: PresetId
    label: str
    kind: Kind
    address: str | None
    answer_tokens: int | None


PRESETS: Final = (
    Preset("anthropic", "Anthropic", "anthropic", "https://api.anthropic.com", 8192),
    Preset("openai", "OpenAI", "openai", "https://api.openai.com/v1", None),
    Preset("lm_studio", "LM Studio", "openai", "http://127.0.0.1:1234/v1", None),
    Preset("ollama", "Ollama", "openai", "http://127.0.0.1:11434/v1", None),
    Preset("other", "Other OpenAI-compatible", "openai", None, None),
)
"""In the order Settings lists them (D16)."""

DEFAULT_TEMPERATURE: Final = 0.1
DEFAULT_STEPS: Final = 12
DEFAULT_WAIT: Final = 120
TEMPERATURE: Final = (0.0, 2.0)
ANSWER_TOKENS: Final = (256, 200_000)
STEPS: Final = (1, 50)
WAIT: Final = (10, 600)
MAX_EXTRA_BYTES: Final = 4096
MAX_EXTRA_DEPTH: Final = 8

REFUSED_EXTRA: Final = frozenset(
    {
        "temperature",
        "max_tokens",
        "max_completion_tokens",
        "max_output_tokens",
        "tools",
        "tool_choice",
        "functions",
        "function_call",
        "stream",
        "stream_options",
        "parallel_tool_calls",
        "model",
        "messages",
        "system",
        "input",
        "headers",
        "extra_headers",
    }
)
"""Keys of the extra request settings that are refused (§B.5): each has its own setting, or is the request's own;
also every key named like a header (with a `-`, or starting with `x_`)."""


def preset(preset_id: str) -> Preset | None:
    return next((p for p in PRESETS if p.id == preset_id), None)


def extra_problem(extra: Mapping[str, object]) -> str | None:
    """Why `extra` cannot be the extra request settings (a rule's words), or None: a JSON object of at most
    `MAX_EXTRA_BYTES` bytes and `MAX_EXTRA_DEPTH` levels, no refused key (`REFUSED_EXTRA`)."""
    for key in extra:
        lower = key.lower()
        if lower in REFUSED_EXTRA or "-" in key or lower.startswith("x_"):
            return f"{key!r} has its own setting or is a header: it cannot be an extra request setting"
    todo: list[tuple[object, int]] = [(extra, 1)]
    while todo:
        value, depth = todo.pop()
        if depth > MAX_EXTRA_DEPTH:
            return f"extra request settings nest at most {MAX_EXTRA_DEPTH} levels"
        if isinstance(value, dict):
            todo.extend((v, depth + 1) for v in cast("dict[str, object]", value).values())
        elif isinstance(value, list):
            todo.extend((v, depth + 1) for v in cast("list[object]", value))
        elif isinstance(value, float) and not math.isfinite(value):
            return "extra request settings hold JSON values only"
    if len(json.dumps(extra, separators=(",", ":"))) > MAX_EXTRA_BYTES:
        return f"extra request settings are at most {MAX_EXTRA_BYTES} bytes"
    return None


@dataclass(frozen=True, slots=True)
class Settings:
    """The provider's settings (the module's docstring); `caps` None until Test connection found them."""

    preset: PresetId
    address: str
    model: str | None
    caps: ModelCaps | None
    temperature: float | None
    answer_tokens: int | None
    steps: int
    wait: int
    extra: Mapping[str, object]

    @property
    def kind(self) -> Kind:
        found = preset(self.preset)
        return "openai" if found is None else found.kind

    def same_model(self, other: Settings) -> bool:
        """The same preset, address and model: a test's caps belong to both."""
        return (self.preset, self.address, self.model) == (other.preset, other.address, other.model)


def _in(value: object, bounds: tuple[float, float], *, whole: bool) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return False
    if whole and not isinstance(value, int):
        return False
    return bounds[0] <= value <= bounds[1]


def parse_settings(data: bytes) -> Settings | Literal["damaged", "newer"]:
    """The settings of the file's bytes (the module's docstring)."""
    try:
        raw: object = json.loads(data.decode("utf-8"), parse_float=Decimal)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return "damaged"
    if not isinstance(raw, dict):
        return "damaged"
    got = cast("dict[str, object]", raw)
    fmt = got.get("format")
    if isinstance(fmt, int) and not isinstance(fmt, bool) and fmt > FORMAT:
        return "newer"
    if fmt != FORMAT or isinstance(fmt, bool):
        return "damaged"
    try:
        found = _settings(got)
    except (RecursionError, TypeError, ValueError):  # round 1 (F-1): a value no check here expected is damage
        found = None
    return "damaged" if found is None else found


def _settings(got: dict[str, object]) -> Settings | None:
    chosen, address, model, caps = got.get("preset"), got.get("address"), got.get("model"), got.get("caps")
    if not isinstance(chosen, str) or preset(chosen) is None:
        return None
    if not isinstance(address, str) or origin_of(address) is None:
        return None
    if model is not None and (not isinstance(model, str) or not model_name_ok(model)):
        return None
    found_caps: ModelCaps | None = None
    if caps is not None:
        if not isinstance(caps, dict):
            return None
        tools, images = cast("dict[str, object]", caps).get("tools"), cast("dict[str, object]", caps).get("images")
        if not isinstance(tools, bool) or not isinstance(images, bool):
            return None
        found_caps = ModelCaps(tools=tools, images=images)
    temperature, tokens = got.get("temperature"), got.get("answer_tokens")
    steps, wait, extra = got.get("steps"), got.get("wait"), got.get("extra")
    if temperature is not None and not _in(temperature, TEMPERATURE, whole=False):
        return None
    if tokens is not None and not _in(tokens, ANSWER_TOKENS, whole=True):
        return None
    if not _in(steps, STEPS, whole=True) or not _in(wait, WAIT, whole=True):
        return None
    if not isinstance(extra, dict):
        return None
    # round 1 (F-1): the numbers were read exact (`Decimal`); the check and the request take them as JSON numbers
    plain = cast("dict[str, object]", _plain(cast("dict[str, object]", extra)))
    if extra_problem(plain) is not None:
        return None
    return Settings(
        preset=cast("PresetId", chosen),
        address=address,
        model=model,
        caps=found_caps,
        temperature=None if temperature is None else float(cast("Decimal", temperature)),  # not money: a temperature
        answer_tokens=cast("int | None", tokens),
        steps=cast("int", steps),
        wait=cast("int", wait),
        extra=plain,
    )


def _plain(value: object) -> object:
    """JSON read with exact numbers, as the request's body takes them (its encoder knows no `Decimal`)."""
    if isinstance(value, Decimal):
        return float(value)  # not money: an extra request setting the provider reads as a JSON number
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in cast("dict[str, object]", value).items()}
    if isinstance(value, list):
        return [_plain(v) for v in cast("list[object]", value)]
    return value


def encode_settings(settings: Settings) -> bytes:
    caps = None if settings.caps is None else {"tools": settings.caps.tools, "images": settings.caps.images}
    body = {
        "format": FORMAT,
        "preset": settings.preset,
        "address": settings.address,
        "model": settings.model,
        "caps": caps,
        "temperature": settings.temperature,
        "answer_tokens": settings.answer_tokens,
        "steps": settings.steps,
        "wait": settings.wait,
        "extra": dict(settings.extra),
    }
    return (json.dumps(body, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode("ascii")


@dataclass(frozen=True, slots=True)
class State:
    """What the window is told (never a key or header value): the settings (None when none are usable), whether a key
    is saved for the address's origin and the names of its headers, the host a key or header is saved for when that is
    not the address's (`elsewhere`, the question still open), and each file's problem, if any."""

    settings: Settings | None
    problem: Problem | None
    has_key: bool
    header_names: tuple[str, ...]
    elsewhere: str | None
    keys_problem: Problem | None
    fingerprint: str
    """The settings as this answer read them (round 1, F-5; T28): `ai.provider.set` takes it back."""


def fingerprint(settings: Settings) -> str:
    """The digest of the user's own settings: everything but the caps a test records."""
    return hashlib.sha256(encode_settings(replace(settings, caps=None))).hexdigest()


@dataclass(frozen=True, slots=True)
class Ready:
    """What an AI call needs (the module's docstring)."""

    model: Model
    key: KeySource
    limits: Limits


class _Refused(Exception):
    """The `KeySource`'s refusal: the adapter makes it `key_unreadable` and sends nothing."""


type Replace = Callable[..., None]


class AiProvider:
    """The AI provider of this app folder (the module's docstring)."""

    def __init__(self, app: AppFolder, secrets: AppSecrets, llm: Llm, replace: Replace = replace_app_file) -> None:
        self._app = app
        self._secrets = secrets
        self._llm = llm
        self._replace = replace
        self._lock = threading.Lock()

    # --- reads ---

    def _read(self) -> Settings | Problem | None:
        return self._read_printed()[0]

    def _read_printed(self) -> tuple[Settings | Problem | None, str]:
        """The settings and the file's fingerprint (round 1, F-5; T28): a digest of the user's settings (the caps a
        test records leave it unchanged, so a test never makes an open section stale), of the bytes of a file that is
        not ours, `none` when there is no file, `unreadable` when it cannot be read."""
        try:
            data = read_app_file(self._app, FILE, MAX_BYTES + 1, private=True)
        except NotAFileError:
            return "damaged", "unreadable"
        except SharedFileError:
            return "shared", "unreadable"
        except OSError:
            return "unreadable", "unreadable"
        if data is None:
            return None, "none"
        found = "damaged" if len(data) > MAX_BYTES else parse_settings(data)
        if isinstance(found, Settings):
            return found, fingerprint(found)
        return found, hashlib.sha256(data).hexdigest()

    def _entries(self) -> AppEntries:
        entries = self._secrets.entries()
        if isinstance(entries, Unavailable):
            raise error(ErrorCode.AI_KEYS_UNAVAILABLE, AiFileUnavailableDetails(entries.why))
        return entries

    def state(self) -> State:
        """What `ai.provider.get` answers (the module's docstring)."""
        with self._lock:
            return self._state()

    def _state(self) -> State:
        read, printed = self._read_printed()
        settings = read if isinstance(read, Settings) else None
        problem: Problem | None = read if isinstance(read, str) else None
        entries = self._secrets.entries()
        if isinstance(entries, Unavailable):
            return State(settings, problem, False, (), None, entries.why, printed)
        here = None if settings is None else origin_of(settings.address)
        others = sorted(entries.origins() - {here} if here is not None else entries.origins())
        credentials = Credentials() if here is None else entries.credentials(here)
        return State(
            settings,
            problem,
            has_key=credentials.key is not None,
            header_names=tuple(name for name, _ in credentials.headers),
            elsewhere=others[0].label() if others else None,
            keys_problem=None,
            fingerprint=printed,
        )

    def _saved(self) -> Settings:
        """The usable settings, else `AI_NOT_SET_UP`."""
        read = self._read()
        if not isinstance(read, Settings):
            raise error(ErrorCode.AI_NOT_SET_UP)
        return read

    @staticmethod
    def _question(entries: AppEntries, here: Origin) -> None:
        others = sorted(entries.origins() - {here})
        if others:
            raise error(ErrorCode.AI_ADDRESS_QUESTION, _asked(here, others))

    # --- the settings ---

    def save(self, new: Settings, answer: Answer | None, expected: str | None = None) -> State:
        """`ai.provider.set` (the module's docstring): the settings written whole, then the question's answer.
        `expected`: the fingerprint the window's section was opened with (T28); another save since is
        `SETTINGS_CHANGED`, unless it saved these very settings (a repeat). None: no check (a test's own call)."""
        here = origin_of(new.address)
        if here is None:
            raise error(ErrorCode.PROVIDER_URL_INSECURE)
        with self._lock:
            old, printed = self._read_printed()
            if expected is not None and printed not in (expected, fingerprint(new)):
                raise error(ErrorCode.SETTINGS_CHANGED)
            if old in ("newer", "unreadable", "shared"):
                raise error(ErrorCode.AI_SETTINGS_UNAVAILABLE, AiFileUnavailableDetails(cast("Problem", old)))
            entries = self._entries()
            others = sorted(entries.origins() - {here})
            if others and (answer is None or (answer == "keep" and len(others) > 1)):
                raise error(ErrorCode.AI_ADDRESS_QUESTION, _asked(here, others))
            if others and answer == "keep" and len(entries.moved_to(here).header_names(here)) > MAX_HEADERS:
                raise error(ErrorCode.AI_HEADERS_FULL)  # round 1 (F-4): Keep would pass 16 headers for the address
            if isinstance(old, Settings) and old.same_model(new):
                new = replace(new, caps=old.caps)  # the same model at the same address keeps what its test found
            else:
                new = replace(new, caps=None)
            self._write(new)
            if others:
                done = self._secrets.change(lambda now: _settled(now, here, answer))
                if isinstance(done, NotSaved):
                    raise error(ErrorCode.AI_KEY_NOT_MOVED, _asked(here, others))
            return self._state()

    def _write(self, settings: Settings) -> None:
        """The settings written whole; never a file this module would not read back as these settings (round 1,
        F-1: such a write is refused before anything is written)."""
        data = encode_settings(settings)
        if parse_settings(data) != settings:  # pragma: no cover (a fault of ours: nothing is written)
            raise error(ErrorCode.INTERNAL)
        try:
            self._replace(self._app, FILE, data)
        except ReplaceFailedError as e:
            if not e.replaced:
                raise error(ErrorCode.AI_SETTINGS_NOT_SAVED) from None

    # --- the key and request headers ---

    def _change_keys(self, change: Callable[[AppEntries, Origin], AppEntries | None], *, ask: bool) -> State:
        with self._lock:
            here = origin_of(self._saved().address)
            if here is None:  # pragma: no cover (a saved address is always one `origin_of` reads)
                raise error(ErrorCode.AI_NOT_SET_UP)
            entries = self._entries()
            if ask:
                self._question(entries, here)
            done = self._secrets.change(lambda now: change(now, here))
            if isinstance(done, NotSaved):
                if done.why in ("damaged", "newer", "unreadable", "shared"):
                    raise error(ErrorCode.AI_KEYS_UNAVAILABLE, AiFileUnavailableDetails(done.why))
                raise error(ErrorCode.AI_KEY_NOT_SAVED)
            return self._state()

    def set_key(self, key: Secret) -> State:
        """Save `key` for the origin of the address saved now (refused while the question is open)."""
        return self._change_keys(lambda now, here: now.with_key(here, key), ask=True)

    def clear_key(self) -> State:
        """Remove the key saved for the address's origin (nothing else)."""
        return self._change_keys(lambda now, here: now.without_key(here) if here in now.keys else None, ask=False)

    def set_header(self, name: str, value: Secret) -> State:
        """Save a request header for the address's origin (refused while the question is open)."""
        if header_name_problem(name) is not None:
            raise error(ErrorCode.HEADER_NAME_INVALID)
        lower = name.lower()

        def change(now: AppEntries, here: Origin) -> AppEntries:
            names = now.header_names(here)
            if lower not in names and len(names) >= MAX_HEADERS:
                raise error(ErrorCode.AI_HEADERS_FULL)
            return now.with_header(here, lower, value)

        return self._change_keys(change, ask=True)

    def clear_header(self, name: str) -> State:
        """Remove the request header `name` saved for the address's origin (nothing else)."""
        lower = name.lower()
        return self._change_keys(
            lambda now, here: now.without_header(here, lower) if lower in now.header_names(here) else None, ask=False
        )

    # --- the calls ---

    def ready(self, *, model: bool = True) -> Ready:
        """What an AI call needs, or its refusal (the module's docstring); `model=False` for the models list, which
        needs no model."""
        return self._ready(model=model)[0]

    def _ready(self, *, model: bool = True) -> tuple[Ready, Settings]:
        with self._lock:
            settings = self._saved()
            here = origin_of(settings.address)
            if here is None or (model and settings.model is None):
                raise error(ErrorCode.AI_NOT_SET_UP)
            self._question(self._entries(), here)
        tuning = Tuning(settings.temperature, dict(settings.extra) if settings.extra else None)
        caps = settings.caps or ModelCaps(tools=False, images=False)
        chosen = Model(settings.kind, settings.address, settings.model or "", caps, tuning)
        wait = float(settings.wait)  # not money: seconds
        limits = Limits(wait=wait, answer_tokens=settings.answer_tokens, steps=settings.steps)
        return Ready(chosen, self._key_source(here), limits), settings

    def _key_source(self, expected: Origin) -> KeySource:
        def source(asked: Origin) -> Credentials:
            if asked != expected:
                raise _Refused
            entries = self._secrets.entries()
            if isinstance(entries, Unavailable) or entries.origins() - {expected}:
                raise _Refused
            return entries.credentials(expected)

        return source

    def test(self) -> tuple[Probe, bool]:
        """Test connection on the saved provider; answers what it found and whether the caps were recorded (the
        module's docstring). From an operation's worker thread."""
        ready, tested = self._ready()
        found = _call(lambda: self._llm.probe(ready.model, ready.key, ready.limits), ready.limits.wait)
        with self._lock:
            now = self._read()
            if not isinstance(now, Settings) or not now.same_model(tested):  # round 1 (F-6): the preset too
                return found, False  # changed since the test began: its caps are not this model's
            try:
                self._write(replace(now, caps=ModelCaps(tools=found.tools, images=found.images)))
            except DomainError:  # AI_SETTINGS_NOT_SAVED: the test's answer stands, its caps are not recorded
                return found, False
            return found, True

    def models(self) -> tuple[str, ...]:
        """The service's model names (from an operation's worker thread)."""
        ready = self.ready(model=False)
        return _call(
            lambda: self._llm.models(ready.model.kind, ready.model.address, ready.key, ready.limits), ready.limits.wait
        )


def _asked(here: Origin, others: list[Origin]) -> AiAddressQuestionDetails:
    """The question's details: the new host, the first host they are saved for, and whether Keep is offered (only for
    one host: round 1, RT3)."""
    return AiAddressQuestionDetails(here.label(), others[0].label(), can_keep=len(others) == 1)


def _settled(now: AppEntries, here: Origin, answer: Answer | None) -> AppEntries | None:
    """The question's answer applied to the keys file as it is now (None: nothing saved for another origin)."""
    others = now.origins() - {here}
    if not others or (answer == "keep" and len(others) > 1):  # a hand edit meanwhile: Keep names one host only
        return None
    return now.moved_to(here) if answer == "keep" else now.only(here)


def _call[T](call: Callable[[], Awaitable[T]], wait: float) -> T:
    """`call` on the event loop from this worker thread, within `wait` seconds in all; an `LlmFailed` (a timeout is
    `timed_out`) is `AI_FAILED` in fixed words."""

    async def bounded() -> T:
        with anyio.fail_after(wait):
            return await call()

    why: FailWhy
    try:
        return anyio.from_thread.run(bounded)
    except LlmFailed as failed:
        why = failed.why
    except TimeoutError:
        why = "timed_out"
    raise error(ErrorCode.AI_FAILED, AiFailedDetails(why, words(why)))
