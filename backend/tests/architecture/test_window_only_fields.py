"""No window-only field reaches an AI, over every registered operation (S1531; BL-0498 part 3; shared-layer §2.1,
B-J14; A-import T15).

Spec: "an output field may be annotated `x-ft-window-only` … The kernel leaves it out of every answer to an AI caller
and out of the MCP `outputSchema`; a test lists every such field and holds its absence from agent answers"; S1515's P7:
"*Must not pass:* a marked field in an AI caller's answer, in its error details, in a stored answer repeated to it, or
in the MCP `outputSchema`."

**The population** is the product's registry. No output of it carries a mark yet, so each operation runs as it is
declared (its kind, scope, queue and answer book) but answers marked fields in every shape (its own, a nested model's,
in a list, a union, a dictionary, a tuple). So the test asks what the kernel does for that operation, whatever its slice
marks later. Errors are the product's own: every
code with details, by every operation that may answer it.
"""

from __future__ import annotations

import ast
import asyncio
import dataclasses
import datetime as dt
import json
import uuid
from collections.abc import Iterator
from enum import Enum
from pathlib import Path
from types import UnionType
from typing import Annotated, Any, Literal, TypeAliasType, Union, cast, get_args, get_origin, get_type_hints, override

import jsonschema
import pytest
from anyio import to_thread
from pydantic import BaseModel, JsonValue, create_model

from app.domain.errors import DomainError, Issue
from app.main import REGISTRY
from app.mcp.encoding import Wrapping, tool_error, tool_result
from app.mcp.server import McpServer
from app.ops.context import OpContext
from app.ops.dispatcher import Dispatcher, http_json
from app.ops.encoding import plain
from app.ops.envelope import Envelope
from app.ops.fields import Untrusted
from app.ops.op import Op
from app.ops.registry import Registry
from app.ops.window_only import is_out, marked, problems, taken_out
from app.platform.callers import Caller
from app.platform.errors import ErrorCode, error, spec_for, specs
from app.platform.window_only import WINDOW_ONLY_KEY, WindowOnly
from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.answers import StageAnswers
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from tests.api.support import AGENT_KEY_ID, FakeContainer
from tests.mcp.encoder_support import sample_value
from tests.ops.dispatcher_support import Everyone

pytestmark = pytest.mark.filterwarnings("error")  # a serializer's warning quotes the value it is about

SRC = Path(__file__).resolve().parents[2] / "src"
K = WorkspaceKey("000000000000000a")
V1 = "1/sha256:" + "1" * 64
WINDOW = Caller("window")
AI_APP = Caller("agent", "Tests", key=AGENT_KEY_ID)
ASSISTANT = Caller("assistant", None, "chat-1")
ADDED_LATER = Caller(cast("Any", "added-later"))
QUOTED = "STATEMENT 0042 J DOE"
SHOWN = "column 1 is not a date"
OFFERED = tuple(op for op in REGISTRY.ops if op.agents)

MARKED_DETAILS = {("RULE_NONE_FITS", "first_line"), ("COLUMNS_NOT_CONFIRMED", "titles")}
"""Every window-only field of an error's details today. A new one is added here by the slice that marks it."""
MARKED_OUTPUTS = {("import.rules.try", "raw_line")}
"""Every window-only field of an operation's output today, `(operation, field)`: S1537's; S1515's P8 adds its own."""


class Row(BaseModel, frozen=True):
    row: int
    why: str
    raw_line: Annotated[Untrusted | None, WindowOnly]


class Other(BaseModel, frozen=True):
    total: int


class Deep(BaseModel, frozen=True):
    rows: list[Row]


ROW = Row(row=12, why=SHOWN, raw_line=QUOTED)


class Planted(BaseModel, frozen=True):
    planted_raw: Annotated[Untrusted, WindowOnly]
    planted_model: Annotated[Deep, WindowOnly]
    planted_row: Row
    planted_deep: Deep
    planted_either: Row | Other | None
    planted_named: dict[str, Row]
    planted_pair: tuple[Row, int]


def planted(op: Op[Any, Any], ran: list[str] | None = None) -> Op[Any, Any]:
    """The operation as it is declared, but answering marked fields in every shape (the module's docstring)."""

    def run(ctx: OpContext, _inp: Any) -> Planted:
        if ran is not None:
            ran.append(op.name)
        ctx.answered(V1)
        return Planted(
            planted_raw=QUOTED,
            planted_model=Deep(rows=[ROW]),
            planted_row=ROW,
            planted_deep=Deep(rows=[ROW] * 501),  # over `CHUNK`: written in slices
            planted_either=ROW,
            planted_named={"a": ROW},
            planted_pair=(ROW, 1),
        )

    def one_session(_c: Caller, _i: Any) -> tuple[str, ...]:
        return ("a-session",)

    queues = None if op.queues is None else one_session
    return dataclasses.replace(op, output=Planted, run=run, queues=queues)


def added(op: Op[Any, Any]) -> type[BaseModel]:
    """The operation's own output with one marked field more: its schema's own definitions, or none, around it."""
    return create_model("Added", __base__=op.output, planted_raw=(Annotated[Untrusted, WindowOnly], ...))


def sample(hint: object) -> Any:
    """A value of an output's declared type, each list and dictionary with one member."""
    if hint is JsonValue:
        return {"a": ["text", 1]}
    if isinstance(hint, TypeAliasType):
        return sample(hint.__value__)
    origin, args = get_origin(hint), get_args(hint)
    if origin is Annotated:
        return sample(args[0])
    if origin is Literal:
        return args[0]
    if origin in (Union, UnionType):
        return sample(next(a for a in args if a is not type(None)))
    if origin is list:
        return [sample(args[0])]
    if origin is dict:
        return {"a": sample(args[1])}
    assert isinstance(hint, type), hint
    if issubclass(hint, BaseModel):
        return hint.model_construct(**{name: sample(f.annotation) for name, f in hint.model_fields.items()})
    if issubclass(hint, Enum):
        return next(iter(hint))
    if hint is dt.datetime:
        return dt.datetime(2026, 3, 4, tzinfo=dt.UTC)
    return {str: "text", int: 3, float: 1.5, bool: True}[hint]  # not money: a sample of each kind


class SharedBook(StageAnswers):
    """An answer book that does not tell callers apart, as the product's does: so an answer made for one is given to
    another, and only the way out is left to hold it."""

    @override
    async def once(self, key: Any, body: str, work: Any) -> Any:
        return await super().once((key[0], *key[-2:]), body, work)


def host(answers: StageAnswers | None = None) -> FakeContainer:
    class Gate:
        def access(self, _key: str) -> Open:
            return Open(K)

    container = FakeContainer(cast("Any", Gate()))
    container.agents = True
    book = StageAnswers() if answers is None else answers
    container.containers[K] = WorkspaceContainer(K, "/nowhere", GenerationFloors(Everyone()), answers=book)
    return container


def payload(op: Op[Any, Any], request_id: str | None = None) -> BaseModel:
    given = {"request_id": request_id or str(uuid.uuid4())} if "request_id" in op.input.model_fields else {}
    return op.input.model_construct(**given)


async def call(op: Op[Any, Any], on: FakeContainer, caller: Caller, inp: BaseModel, **more: Any) -> Any:
    d = Dispatcher(Registry((op,)), on, to_thread.run_sync, strict=True)
    return await d.call(op.name, None if op.scope == "app" else K, inp, caller, **more)


def keys(value: object) -> Iterator[str]:
    if isinstance(value, dict):
        for k, v in cast("dict[str, object]", value).items():
            yield k
            yield from keys(v)
    elif isinstance(value, list):
        for v in cast("list[object]", value):
            yield from keys(v)


MARKS = {"planted_raw", "planted_model", "raw_line"}


def holds_nothing(name: str, answered: Any) -> None:
    """The AI's bytes, and the envelope beside them that an assistant reads, hold no marked field, and the rest."""
    said = answered.body.decode()  # asserted as a fact, not compared: a long text's diff takes seconds
    assert (QUOTED in said) is False, name
    assert MARKS.isdisjoint(keys(json.loads(said))), name
    assert SHOWN in said, name
    data = answered.envelope.data
    assert QUOTED not in repr(data)
    assert not hasattr(data, "planted_raw")
    assert not hasattr(data.planted_row, "raw_line")


# -- answers -----------------------------------------------------------------------------------------------------------


def test_the_population_is_the_whole_registry() -> None:
    names = {op.name for op in REGISTRY.ops}
    assert "changes.save_guard" in names  # window-only, from `next` (S1073)
    assert {op.kind for op in REGISTRY.ops} == {"query", "propose", "stage", "apply"}
    assert any(op.joined for op in REGISTRY.ops)
    assert any(op.queues is not None for op in REGISTRY.ops)
    assert any(op.kind == "stage" and not op.own_answers and op.agents for op in REGISTRY.ops)


async def _twice(op: Op[Any, Any], caller: Caller) -> None:
    probe, on, inp = planted(op), host(), payload(op)
    wrapping = Wrapping.of(probe.output)

    def as_tool(envelope: Envelope[Any]) -> bytes:
        return tool_result(envelope, wrapping)

    for encode in (http_json, as_tool):
        for _ in range(2):
            holds_nothing(op.name, await call(probe, on, caller, inp, encode=encode))


@pytest.mark.parametrize("caller", [AI_APP, ASSISTANT, ADDED_LATER], ids=lambda c: c.kind)
def test_no_ai_caller_gets_a_marked_field_of_any_operation(caller: Caller) -> None:
    """An answer, and the same request sent again. An operation the AI is not offered stays unknown to it."""
    for op in REGISTRY.ops:
        if op.agents:
            asyncio.run(_twice(op, caller))
            continue
        with pytest.raises(DomainError) as refused:
            asyncio.run(_twice(op, caller))
        assert refused.value.code == ErrorCode.OPERATION_UNKNOWN, op.name


def test_the_window_gets_every_field() -> None:
    for op in REGISTRY.ops:
        answered = asyncio.run(call(planted(op), host(), WINDOW, payload(op)))
        data = json.loads(answered.body)["data"]
        assert set(keys(data)) >= MARKS, op.name
        assert data["planted_raw"] == QUOTED, op.name
        assert data["planted_either"] == {"row": 12, "why": SHOWN, "raw_line": QUOTED}, op.name


async def _in_turn(op: Op[Any, Any], probe: Op[Any, Any]) -> list[Any]:
    on, inp = host(SharedBook()), payload(op)
    calls = [call(probe, on, who, inp) for who in (WINDOW, AI_APP, WINDOW)]
    return list(await asyncio.gather(*calls)) if op.joined else [await c for c in calls]


def test_an_answer_made_for_the_window_and_given_to_an_ai_loses_them() -> None:
    """A kept answer and a shared run: whoever it was made for, the caller who gets it is the one judged. The window's
    own later repeat is whole: nothing was taken out of what is kept."""
    shared = 0
    for op in OFFERED:
        ran: list[str] = []
        window, given, again = asyncio.run(_in_turn(op, planted(op, ran)))
        one_run = op.joined or (op.kind == "stage" and not op.own_answers)
        shared += one_run
        assert len(ran) == (1 if one_run else 3), op.name
        holds_nothing(op.name, given)
        assert QUOTED in window.body.decode(), op.name
        assert QUOTED in again.body.decode(), op.name
    assert shared >= 2  # the joined check, and a stage answered from the kernel's book


# -- the tools' schemas ------------------------------------------------------------------------------------------------


def test_no_output_schema_an_ai_is_offered_names_a_marked_field() -> None:
    flat = 0
    for output in (Planted, *(added(op) for op in OFFERED)):
        schema = Wrapping.of(output).schema
        flat += "$defs" not in schema
        said = json.dumps(schema)
        for name in (*MARKS, WINDOW_ONLY_KEY):
            assert f'"{name}"' not in said
        assert set(schema["properties"]) == set(output.model_fields) - {"planted_raw", "planted_model"}
        assert set(schema["required"]) <= set(schema["properties"])
        assert WINDOW_ONLY_KEY in json.dumps(output.model_json_schema(mode="serialization"))
    assert flat >= 5  # an output with no model inside has a schema with no `$defs`


def test_what_an_ai_is_sent_conforms_to_the_schema_it_was_offered() -> None:
    """Of every operation offered to an AI: its own output, and the same with a marked field more."""
    for op in OFFERED:
        for output in (op.output, added(op)):
            whole = sample(output)
            wrapping = Wrapping.of(output)
            sent = wrapping.wrap(plain(taken_out(whole, output)))
            jsonschema.validate(sent, wrapping.schema)
            assert set(sent) == set(wrapping.schema["properties"]), op.name


def test_the_products_tools_name_no_marked_field() -> None:
    server = McpServer(REGISTRY)
    for listed in (server.listed, server.read_listed):
        assert WINDOW_ONLY_KEY not in listed.decode()


def _properties(node: object) -> Iterator[tuple[str, Any]]:
    if isinstance(node, dict):
        for k, v in cast("dict[str, object]", node).items():
            yield from _properties(v)
            if k == "properties" and isinstance(v, dict):
                yield from cast("dict[str, Any]", v).items()
    elif isinstance(node, list):
        for v in cast("list[object]", node):
            yield from _properties(v)


def test_the_marked_outputs_are_these() -> None:
    found = {
        (op.name, name)
        for op in REGISTRY.ops
        for name, field in _properties(op.output.model_json_schema(mode="serialization"))
        if isinstance(field, dict) and WINDOW_ONLY_KEY in field
    }
    assert found == MARKED_OUTPUTS
    planted_one = Planted.model_json_schema(mode="serialization")
    assert {name for name, field in _properties(planted_one) if WINDOW_ONLY_KEY in field} >= MARKS  # it sees them


# -- refusals ----------------------------------------------------------------------------------------------------------


def _marked_details() -> set[tuple[str, str]]:
    return {(str(s.code), name) for s in specs() if s.details is not None for name in marked(s.details)}


def test_the_marked_details_are_these() -> None:
    assert _marked_details() == MARKED_DETAILS


@pytest.mark.parametrize("caller", [AI_APP, ASSISTANT, ADDED_LATER], ids=lambda c: c.kind)
def test_no_refusal_an_ai_gets_holds_a_marked_detail(caller: Caller) -> None:
    """Every code with details, of every operation an AI is offered that may answer it, raised by its run: the marked
    ones have no key, and the rest is as the window has it."""
    asked: set[str] = set()
    for op, code in ((o, c) for o in OFFERED for c in sorted(o.all_errors())):
        spec = spec_for(code)
        assert spec is not None
        if spec.details is None or code == ErrorCode.WORKSPACE_NOT_OPEN:  # the gate's own word, answered as "busy"
            continue
        hints = get_type_hints(spec.details)
        values = {f.name: sample_value(hints[f.name], f"MARK-{f.name}~") for f in dataclasses.fields(spec.details)}
        raised = error(ErrorCode(code), spec.details(**values))

        def run(_ctx: OpContext, _inp: Any, raised: DomainError = raised) -> Any:
            raise raised

        probe = dataclasses.replace(planted(op), run=run)
        with pytest.raises(DomainError) as window:
            asyncio.run(call(probe, host(), WINDOW, payload(op)))
        assert window.value is raised
        with pytest.raises(DomainError) as got:
            asyncio.run(call(probe, host(), caller, payload(op)))
        said = json.loads(json.loads(tool_error(got.value))["content"][0]["text"])
        asked.add(str(code))
        gone = {name for of, name in MARKED_DETAILS if of == code}
        assert set(said["details"]) == set(values) - gone, code
        for name in gone:
            assert is_out(getattr(got.value.details, name))
            assert f"MARK-{name}~" not in repr(got.value.details)
            assert f"MARK-{name}~" not in json.dumps(said)
            assert not is_out(getattr(raised.details, name))  # the one raised is whole: another caller may get it
    assert asked >= {code for code, _name in MARKED_DETAILS}


# -- one way to mark ---------------------------------------------------------------------------------------------------


def test_the_schema_key_is_written_by_the_mark_alone() -> None:
    """A field given the key by hand would say "window only" in the contract and still go to an AI."""
    found = [
        path.relative_to(SRC).as_posix()
        for path in sorted(SRC.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and node.value == WINDOW_ONLY_KEY
    ]
    assert found == ["app/platform/window_only.py"]


def test_every_output_and_every_detail_is_in_a_form_the_rule_can_answer_for() -> None:
    """Every code of the registry, and the envelope around every answer; each operation's output is held as it is
    registered (`app.ops.registry`)."""
    for op in REGISTRY.ops:
        assert problems(Envelope[op.output]) == [], op.name
    for spec in specs():
        assert spec.details is None or problems(spec.details) == [], spec.code


def test_an_envelope_is_all_an_answer_is() -> None:
    """The walk starts at the envelope, so `meta` is held too."""
    assert set(Envelope.model_fields) == {"data", "meta"}


def test_an_issue_is_a_place_and_a_message_and_nothing_else() -> None:
    """S1535: an AI gets a refusal's issues exactly as `Issue` declares them, in a form the walk can answer for."""
    assert get_type_hints(Issue, include_extras=True) == {"path": str, "message": str}
    assert problems(Issue) == []
