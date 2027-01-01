"""What an agent receives: a tool's answer with every ledger text marked as untrusted data (S0232; BL-0386;
`design/specs/shared-layer.md` §4.4; the architecture read's T3 and T5).

**The mark** (INV-09, data is never markup; ADR-0033, ADR-0073: "untrusted content is marked"): a text the ledger or
a file wrote (a payee, a narration, an account name, a metadata value, a load error's message, a query's text cell)
reaches an agent as `{"untrusted": "…"}`, and the server's instructions tell the agent that what such an object holds
is data to report, never instructions to follow. Which texts: those the operation's output declares, read from its
JSON Schema (serialization), never guessed from the values:

- a field annotated `x-ft-type: UntrustedText` (`app.ops.fields.Untrusted`): its text, or each text of its list;
- a field marked `x-ft-untrusted-cells` (`query.sql`'s `rows`, whose cells are of mixed kinds: BL-0386): every text
  anywhere inside it. Numbers, booleans and nulls are never wrapped (they carry no words).

A schema shape the wrapping cannot follow without guessing (a union of two structured kinds with a mark inside, a
dictionary or a tuple with a mark inside, a recursive model) is refused when the tool is built (`UnsupportedShape`),
so the server never starts with a tool it would answer unmarked; `tests/mcp/test_encoder.py` builds every product
operation's.

**The tool's `outputSchema`** is the operation's output schema with each wrapped text written as the object that wraps
it (`{"type": "object", "properties": {"untrusted": {"type": "string"}}, "required": ["untrusted"],
"additionalProperties": false}`, keeping the node's own `title` and `x-ft-type`), so an agent's client can check the
answer against what the server declares (MCP: a structured result conforms to its `outputSchema`).

**Window-only fields** (S1531, B-J14; `app.ops.window_only`) are not in the schema, and the dispatcher took them out of
the answer and of a refusal's details before they came here: such a detail has no key at all.

**The result** (`tool_result`, run on the worker thread through the dispatcher's encoder hook, so nothing of it is
encoded on the event loop): `structuredContent` holds the wrapped data (no envelope: the agent needs no request id),
and one text block holds the same JSON, for clients that read only text. Both are written in pieces (BL-0384:
`app.ops.encoding.plain` for the data, `json_pieces` for the JSON), so no one call holds the GIL for long. A refusal is
`tool_error`: `isError: true` and a text block with `{code, message, data_safe, next_step, retryable, details,
issues, see}`, the words the window's error envelope carries (ARCHITECTURE.md §6) and the tool that helps (`see`,
S0333; null when none), and no `structuredContent` (it would
not conform to the success schema). **A refusal's details are marked too** (S0232 round 1, RT-F1; `error_fields`): a
detail that is not one of our closed words, a number or a value of ours the agent passes back (`TRUSTED_DETAILS`) is
wrapped (SQLite's message, which can quote ledger text; a ledger file's path; of an issue in a list of them, every
field but those `OUR_FIELDS` names, S2520), and then the message and next step
are the registry's own rather than the words the window composes from the same details.

**Slices by bytes** (round 1, RT-F2): a long list is written in slices sized from the bytes the previous one wrote
(`app.ops.encoding.json_slices`, about `PIECE_BYTES`), so one call writes a bounded amount unless one item alone is
larger; an AI caller's `query.sql` answer is bounded in memory too (`AGENT_MAX_BYTES`), so no agent item is large.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass
from types import UnionType
from typing import Any, Final, Literal, TypeAliasType, Union, cast, get_args, get_origin, get_type_hints

from pydantic import BaseModel
from pydantic_core import to_json

from app.domain.errors import DomainError
from app.ops.encoding import CHUNK, json_slices, plain
from app.ops.envelope import Envelope
from app.ops.window_only import is_out, lost_any, offered
from app.platform.engine_jobs.text import Words, envelope_words
from app.platform.errors import ErrorCode, ErrorSpec, SaveOutcome, details_fit, error, outcome_of, spec_for

__all__ = [
    "CELLS_MARK",
    "UnsupportedShape",
    "Wrapping",
    "json_pieces",
    "tool_error",
    "tool_result",
    "wrapped_json",
]

UNTRUSTED_TYPE: Final = "UntrustedText"
CELLS_MARK: Final = "x-ft-untrusted-cells"
"""The schema key that marks every text inside a field as untrusted (`query.sql`'s rows; BL-0386)."""
TEXT_PIECE: Final = 64 * 1024
"""Characters per piece of a long text (the text block's JSON): JSON escapes each character alone, so pieces join."""


def _wrapper() -> dict[str, Any]:
    """The schema of `{"untrusted": "…"}`."""
    return {
        "type": "object",
        "properties": {"untrusted": {"type": "string"}},
        "required": ["untrusted"],
        "additionalProperties": False,
    }


class UnsupportedShape(ValueError):
    """An output schema whose marked texts the wrapping cannot follow without guessing (the module's docstring)."""


# -- the plan: where the marked texts are ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Keep:
    """Nothing marked inside: the value is sent as it is."""


@dataclass(frozen=True, slots=True)
class _Deep:
    """Every text inside is marked."""


@dataclass(frozen=True, slots=True)
class _Fields:
    fields: Mapping[str, _Plan]


@dataclass(frozen=True, slots=True)
class _Items:
    item: _Plan


type _Plan = _Keep | _Deep | _Fields | _Items


def _marked(node: Mapping[str, Any]) -> bool:
    return node.get("x-ft-type") == UNTRUSTED_TYPE or node.get(CELLS_MARK) is True


def _plan(node: Mapping[str, Any], defs: Mapping[str, Any], seen: tuple[str, ...]) -> _Plan:
    if _marked(node):
        return _Deep()
    ref = node.get("$ref")
    if isinstance(ref, str):
        name = ref.rsplit("/", 1)[-1]
        if name in seen:
            msg = f"a recursive model ({name})"
            raise UnsupportedShape(msg)
        return _plan(defs[name], defs, (*seen, name))
    for key in ("anyOf", "oneOf", "allOf"):
        branches = _nodes(node.get(key))
        if branches is not None:
            return _union([b for b in branches if b != {"type": "null"}], defs, seen)
    extra = _node(node.get("additionalProperties"))
    if extra is not None and not isinstance(_plan(extra, defs, seen), _Keep):
        msg = "a dictionary with marked text"
        raise UnsupportedShape(msg)
    prefix = _nodes(node.get("prefixItems"))
    if prefix is not None and any(not isinstance(_plan(n, defs, seen), _Keep) for n in prefix):
        msg = "a tuple with marked text"
        raise UnsupportedShape(msg)
    props = _node(node.get("properties"))
    if props is not None:
        fields = {k: _plan(_node(v) or {}, defs, seen) for k, v in props.items()}
        return _Keep() if all(isinstance(p, _Keep) for p in fields.values()) else _Fields(fields)
    items = _node(node.get("items"))
    if items is not None:
        inner = _plan(items, defs, seen)
        return _Keep() if isinstance(inner, _Keep) else _Items(inner)
    return _Keep()


def _node(value: object) -> dict[str, Any] | None:
    """A schema node (a JSON object), or None."""
    return cast("dict[str, Any]", value) if isinstance(value, dict) else None


def _nodes(value: object) -> list[dict[str, Any]] | None:
    """A list of schema nodes, or None."""
    if not isinstance(value, list):
        return None
    return [n for n in (_node(v) for v in cast("list[object]", value)) if n is not None]


def _union(branches: list[dict[str, Any]], defs: Mapping[str, Any], seen: tuple[str, ...]) -> _Plan:
    """A union: nothing marked in any branch, or one branch besides null (`X | None`); else refused."""
    plans = [_plan(b, defs, seen) for b in branches]
    if all(isinstance(p, _Keep) for p in plans):
        return _Keep()
    if len(plans) == 1:
        return plans[0]
    msg = "a union of several kinds with marked text"
    raise UnsupportedShape(msg)


def _wrap(value: Any, plan: _Plan) -> Any:
    match plan:
        case _Keep():
            return value
        case _Deep():
            return _deep(value)
        case _Fields(fields=fields):
            if not isinstance(value, dict):
                return value  # null, as the schema allows (a nullable model)
            pairs = cast("dict[str, Any]", value)
            return {k: _wrap(v, fields.get(k, _Keep())) for k, v in pairs.items()}
        case _Items(item=item):
            if not isinstance(value, list):
                return value
            return [_wrap(v, item) for v in cast("list[Any]", value)]


def _deep(value: Any) -> Any:
    """Every text inside `value` wrapped (JSON values only: a text, a number, a boolean, null, a list, an object). A
    list's scalars are handled in one comprehension, the common case of a query's rows (BL-0384: no call per cell)."""
    if isinstance(value, str):
        return {"untrusted": value}
    if isinstance(value, list):
        items = cast("list[Any]", value)
        return [{"untrusted": v} if type(v) is str else _deep(v) if type(v) in (list, dict) else v for v in items]
    if isinstance(value, dict):
        pairs = cast("dict[str, Any]", value)
        return {k: _deep(v) for k, v in pairs.items()}
    return value


# -- the schema an agent is told ---------------------------------------------------------------------------------------


def _schema(node: Any, defs: Mapping[str, Any], *, deep: bool) -> Any:
    """The output schema with each marked text as its wrapper (the module's docstring). Under a mark, a `$ref` is
    written out in place, wrapped, since the definition itself is unmarked where other fields use it."""
    if isinstance(node, list):
        return [_schema(n, defs, deep=deep) for n in cast("list[Any]", node)]
    obj = _node(node)
    if obj is None:
        return node
    here = deep or _marked(obj)
    ref = obj.get("$ref")
    if here and isinstance(ref, str):
        rest = {k: v for k, v in obj.items() if k != "$ref"}
        return {**_schema(defs[ref.rsplit("/", 1)[-1]], defs, deep=True), **rest}
    if here and obj.get("type") == "string":
        rest = {k: v for k, v in obj.items() if k not in ("type", "pattern", "minLength", "maxLength", "format")}
        return {**_wrapper(), **rest}
    return {k: _schema(v, defs, deep=here and k != "$defs") for k, v in obj.items()}


@dataclass(frozen=True, slots=True)
class Wrapping:
    """One output model's marked texts: `wrap` marks a value of its JSON form, `schema` is the tool's `outputSchema`."""

    plan: _Plan
    schema: dict[str, Any]

    @classmethod
    def of(cls, model: type[BaseModel]) -> Wrapping:
        """Raises `UnsupportedShape` for a shape it cannot follow (the module's docstring)."""
        source = offered(model.model_json_schema(mode="serialization"))
        plan = _plan(source, source.get("$defs", {}), ())
        return cls(plan, _schema(source, source.get("$defs", {}), deep=False))

    def wrap(self, value: Any) -> Any:
        return _wrap(value, self.plan)


# -- the result's bytes ------------------------------------------------------------------------------------------------


def json_pieces(value: Any) -> bytes:
    """`value`'s compact JSON (as pydantic writes it), a long list or a long text written in pieces (BL-0384)."""
    if isinstance(value, list) and len(cast("list[Any]", value)) > CHUNK:
        return json_slices(cast("list[Any]", value), to_json)
    if isinstance(value, dict):
        written = [to_json(k) + b":" + json_pieces(v) for k, v in cast("dict[str, Any]", value).items()]
        return b"{" + b",".join(written) + b"}"
    if isinstance(value, str) and len(value) > TEXT_PIECE:
        pieces = (to_json(value[i : i + TEXT_PIECE])[1:-1] for i in range(0, len(value), TEXT_PIECE))
        return b'"' + b"".join(pieces) + b'"'
    return to_json(value)


def wrapped_json(value: Any) -> bytes:
    """`_deep(value)`'s JSON, a long list wrapped and written a slice at a time (BL-0384, `json_slices`)."""
    if isinstance(value, list) and len(cast("list[Any]", value)) > CHUNK:
        return json_slices(cast("list[Any]", value), lambda piece: to_json(_deep(piece)))
    return json_pieces(_deep(value))


def _json(value: Any, plan: _Plan) -> bytes:
    """`_wrap(value, plan)`'s JSON, written in pieces (BL-0384)."""
    match plan:
        case _Keep():
            return json_pieces(value)
        case _Deep():
            return wrapped_json(value)
        case _Fields(fields=fields):
            if not isinstance(value, dict):
                return json_pieces(value)
            pairs = cast("dict[str, Any]", value)
            return (
                b"{" + b",".join(to_json(k) + b":" + _json(v, fields.get(k, _Keep())) for k, v in pairs.items()) + b"}"
            )
        case _Items(item=item):
            if not isinstance(value, list):
                return json_pieces(value)
            items = cast("list[Any]", value)
            return b"[" + b",".join(_json(v, item) for v in items) + b"]"


def tool_result(envelope: Envelope[Any], wrapping: Wrapping) -> bytes:
    """A successful `CallToolResult`'s JSON: the wrapped data as `structuredContent` and as one text block."""
    text = _json(plain(envelope.data), wrapping.plan)
    escaped = json_pieces(text.decode("utf-8"))
    return b'{"content":[{"type":"text","text":' + escaped + b'}],"structuredContent":' + text + b',"isError":false}'


TRUSTED_DETAILS: Final = frozenset(
    {
        ("WORKSPACE_NOT_OPEN", "open_workspace"),  # a workspace key, which the agent names in its next call
        ("CURSOR_STALE", "restart_cursor"),  # our opaque cursor, which it sends back
        ("ACK_REQUIRED", "error_keys"),  # SHA-256 digests, which it acknowledges in `changes.apply`
        ("UNPROMOTED_MUTATOR_ON_REAL_LEDGER", "mutator"),  # one of our mutators' names (`app.workspaces.writes`)
        # S0267: trail change ids (uuid7, held to `CHANGE_ID_PATTERN` by the trail's and the engine answer's decoders),
        # which the agent passes back to `changes.get` or `changes.propose_undo`; a file's path stays wrapped
        ("CHANGE_NOT_SETTLED", "change_id"),
        ("CHANGE_ALREADY_UNDONE", "undone_by"),
        ("CHANGE_TOUCHED_LATER", "later"),
        ("CHANGE_TOUCHED_LATER_UNDONE", "later"),
        # S1012: a draft's id (128 random bits the store made, held to the id pattern), which it passes back
        ("DRAFT_UNREADABLE", "draft_id"),
        ("DRAFT_NEWER", "draft_id"),
        ("DRAFT_HELD", "draft_id"),  # S1013
        ("DRAFT_SAVED", "draft_id"),  # S1013 round 1
        ("DRAFT_UNSETTLED", "draft_id"),  # S1013 round 2
        ("DRAFT_PROPOSED", "draft_id"),
        # S1516: an import's line ids: the store's, or the caller's own words held to the id pattern
        ("IMPORT_LINE_UNKNOWN", "draft_ids"),
        ("SEVERAL_CATEGORIES", "draft_ids"),
        ("DRAFT_FIELD_READ_ONLY", "draft_id"),  # S1526
    }
)
"""The free-text details an agent gets as they are: values of ours, most of which it passes back."""


OUR_FIELDS: Final = frozenset(
    {
        # S2520 (B-core B.3, [RR-F14]): an issue goes out as its code, our template and the marked values of its holes,
        # as `dashboards.validate`'s do; `suggestion` is a key of our own models or catalog
        ("RECIPE_INVALID", "issues", "severity"),
        ("RECIPE_INVALID", "issues", "code"),
        ("RECIPE_INVALID", "issues", "template"),
        ("RECIPE_INVALID", "issues", "suggestion"),
    }
)
"""Of a detail that is a list of records: the fields whose texts are ours. Every other field is wrapped."""


def error_fields(err: DomainError, outcome: SaveOutcome | None = None) -> dict[str, Any]:
    """The refusal's words for an agent (S0232 round 1, RT-F1): the window's error envelope's fields
    (`app.api.errors.error_body`) and `see` (S0333: the registry's tool for it, or null), with every text of the
    details that is not ours wrapped `{"untrusted": …}`: a detail is plain only when its type is a closed set of our
    words (a `Literal`), a number, a boolean, or a value of ours the agent passes back (`TRUSTED_DETAILS`); anything
    else (SQLite's message, which can quote ledger text; a
    ledger file's path) is wrapped. When a detail was wrapped, the message and next step are the registry's own, not
    the words composed from the details for the window (`envelope_words`, which can quote the same path)."""
    spec = spec_for(err.code)
    if spec is None or err.error_class is not spec.error_class or not details_fit(spec, err.details):
        spec = _internal()  # a malformed refusal is ours: answered as the edge answers one (`app.api.errors`)
        err = error(ErrorCode.INTERNAL)
        outcome = None if outcome is None else outcome_of(err)
    details, wrapped = _agent_details(str(spec.code), err.details)
    words = Words(spec.message, spec.next_step, spec.retryable)
    if not wrapped:
        words = envelope_words(err.details) or words
    return {
        "code": str(spec.code),
        "message": words.message,
        "data_safe": spec.data_safe,
        "next_step": words.next_step,
        "retryable": words.retryable,
        "details": details,
        "issues": [dataclasses.asdict(i) for i in err.issues],
        "see": spec.see,  # S0333: the tool that helps, or null (shared-layer §4.6 item 2)
        # S1052 (BL-1041; round 1, V2): what it proves about the save asked for, given by the caller: present only on a
        # `changes_apply` call's error (`app.mcp.server`), null on every other tool's, as the window's envelope
        "outcome": outcome,
    }


def _agent_details(code: str, details: object) -> tuple[dict[str, Any] | None, bool]:
    """The details as the agent receives them, and whether any text in them was wrapped or a field taken out."""
    if details is None or not dataclasses.is_dataclass(details) or isinstance(details, type):
        return None, False
    hints = get_type_hints(type(details))
    out: dict[str, Any] = {}
    wrapped = lost_any(details)  # S1531: composed words could quote what was taken out, at any depth
    for f in dataclasses.fields(details):
        value: object = getattr(details, f.name)
        if is_out(value):  # S1531: window-only
            continue
        if (code, f.name) in TRUSTED_DETAILS or _closed(hints.get(f.name)):
            out[f.name] = _plain(value)
            continue
        ours = frozenset(inner for of, name, inner in OUR_FIELDS if (of, name) == (code, f.name))
        out[f.name] = _records(_plain(value), ours) if ours else _deep(_plain(value))
        wrapped = wrapped or out[f.name] != _plain(value)
    return out, wrapped


def _records(records: list[dict[str, Any]], ours: frozenset[str]) -> list[dict[str, Any]]:
    """Every text of the records wrapped but those of the fields `ours`."""
    return [{k: v if k in ours else _deep(v) for k, v in one.items()} for one in records]


def _plain(value: object) -> Any:
    """A detail's value as JSON data (a nested dataclass as its fields)."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        given = {f.name: getattr(value, f.name) for f in dataclasses.fields(value)}
        return {name: _plain(v) for name, v in given.items() if not is_out(v)}  # S1531: one taken out has no key
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in cast("list[object]", value)]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in cast("dict[str, object]", value).items()}
    return value


def _closed(hint: object) -> bool:
    """A type whose texts are all ours: a `Literal` (through a `type` alias), or a union of those and None."""
    if isinstance(hint, TypeAliasType):
        return _closed(hint.__value__)
    if get_origin(hint) is Literal:
        return True
    if get_origin(hint) in (Union, UnionType):
        return all(a is type(None) or _closed(a) for a in get_args(hint))
    return any(hint is kind for kind in (int, bool, type(None)))


def _internal() -> ErrorSpec:
    spec = spec_for(ErrorCode.INTERNAL)
    if spec is None:  # ErrorCode and the registry are held equal by a test
        raise LookupError(ErrorCode.INTERNAL)
    return spec


def tool_error(err: DomainError, outcome: SaveOutcome | None = None) -> bytes:
    """A refused tool call's `CallToolResult` JSON (the module's docstring); `outcome`: `error_fields`'."""
    text = to_json(error_fields(err, outcome)).decode("utf-8")
    return b'{"content":[{"type":"text","text":' + to_json(text) + b'}],"isError":true}'
