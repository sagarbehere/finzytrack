"""The rule that takes window-only fields out for an AI caller (S1531; `app.ops.window_only`; shared-layer §2.1).

Every registered operation is held by `tests/architecture/test_window_only_fields.py`; here the rule's own shapes, where
a mark may stand, and one operation end to end over HTTP and MCP.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
from collections import deque
from functools import cached_property
from types import MappingProxyType
from typing import Annotated, Any, cast, override

import jsonschema
import pytest
from anyio import to_thread
from pydantic import BaseModel, ConfigDict, PrivateAttr, computed_field, create_model

from app.domain.errors import Issue
from app.mcp.encoding import Wrapping, _plain, tool_result  # pyright: ignore[reportPrivateUsage]
from app.ops.context import OpContext
from app.ops.dispatcher import Dispatcher, http_json
from app.ops.encoding import chunked_json, plain
from app.ops.op import NoInput, query
from app.ops.registry import Registry, RegistryError
from app.ops.window_only import CannotClean, is_out, offered, problems, taken_out
from app.platform.callers import Caller
from app.platform.window_only import WINDOW_ONLY_KEY, WindowOnly
from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from tests.api.support import AGENT_KEY_ID, FakeContainer, FixedAccess, body, client, create_app
from tests.mcp.support import Agent
from tests.ops import window_only_shapes as shapes
from tests.ops.dispatcher_support import Everyone

pytestmark = pytest.mark.filterwarnings("error")

K = WorkspaceKey("000000000000000a")
QUOTED = "STATEMENT 0042 J DOE"


class Row(BaseModel, frozen=True):
    row: int
    raw_line: Annotated[str | None, WindowOnly]


class Plain(BaseModel, frozen=True):
    row: int


class Rows(BaseModel, frozen=True):
    rows: list[Row | Plain]


ROW = Row(row=1, raw_line=QUOTED)


# -- the value ---------------------------------------------------------------------------------------------------------


def test_the_value_given_is_never_changed() -> None:
    whole = Rows(rows=[ROW, Plain(row=2)])
    shown = taken_out(whole)
    assert plain(shown) == {"rows": [{"row": 1}, {"row": 2}]}
    assert json.loads(chunked_json(shown)) == plain(shown)
    assert whole.rows[0] is ROW
    assert ROW.raw_line == QUOTED


def test_a_value_with_nothing_marked_comes_back_itself() -> None:
    for value in (Rows(rows=[Plain(row=1)]), [[1, "a", None]], {"a": (1, 2)}, "text", None):
        assert taken_out(value) is value


def test_an_empty_marked_field_is_taken_out_too() -> None:
    """A null would say that the window has no text for this row, which is the window's own matter."""
    assert plain(taken_out(Row(row=1, raw_line=None))) == {"row": 1}


def test_an_instance_of_the_mark_written_by_mistake_counts() -> None:
    class Line(BaseModel):
        raw: Annotated[str, WindowOnly()]

    assert plain(taken_out(Line(raw=QUOTED))) == {}


def test_a_field_taken_out_cannot_be_read() -> None:
    with pytest.raises(AttributeError):
        _ = taken_out(ROW).raw_line


class More(Plain, frozen=True):
    raw_line: Annotated[str, WindowOnly]


class Unmarks(Row, frozen=True):
    raw_line: str | None


def test_a_subclass_answered_in_its_parents_place_is_judged_by_every_mark_of_its_line() -> None:
    """One that adds a marked field, and one that declares its parent's again without the mark; also over `CHUNK`."""
    for one in (More(row=1, raw_line=QUOTED), Unmarks(row=1, raw_line=QUOTED)):
        for n in (1, 501):
            shown = taken_out(Rows.model_construct(rows=[one] * n))
            assert plain(shown) == {"rows": [{"row": 1}] * n}


class Computes(Row, frozen=True):
    @computed_field
    @property
    def again(self) -> Any:
        return ROW


class Mixed(BaseModel):
    """Marked rows beside plain values, by key and in a union."""

    cells: list[Row | str | None]
    named: dict[str, Row]
    one: Row | str


def _mixed(**given: Any) -> Mixed:
    fields: dict[str, Any] = {"cells": [], "named": {}, "one": "x", **given}
    return Mixed.model_construct(None, **fields)


def test_a_marked_row_beside_plain_values_is_cleaned() -> None:
    shown = taken_out(Mixed(cells=["a", ROW, None], named={"a": ROW}, one=ROW))
    assert plain(shown) == {"cells": ["a", {"row": 1}, None], "named": {"a": {"row": 1}}, "one": {"row": 1}}


def _rows(*rows: Any) -> Rows:
    return Rows.model_construct(rows=list(rows))


CANNOT_BE_CLEANED: dict[str, Any] = {
    "a dictionary in a model's place": _rows({"row": 1, "raw_line": QUOTED}),
    "a text in a model's place": _rows(QUOTED),
    "a list in a model's place": _rows([ROW]),
    "a dictionary in a model's place, by key": _mixed(named={"a": {"raw_line": QUOTED}}),
    "a dictionary where a model or a text is declared": _mixed(one={"raw_line": QUOTED}),
    "a tuple for a list": Rows.model_construct(rows=(ROW,)),
    "a subclass that makes values while written": _rows(Computes(row=1, raw_line=QUOTED)),
    "a model with a field missing": _rows(Row.model_construct(raw_line=QUOTED)),
    "a set": {ROW},
    "a frozenset": frozenset({ROW}),
    "a deque": deque([ROW]),
    "a generator": (r for r in [ROW]),
    "a view": {"a": ROW}.values(),
    "a mapping of another kind": MappingProxyType({"a": ROW}),
    "a key": {ROW: 1},
    "bytes": QUOTED.encode(),
}


@pytest.mark.parametrize("value", CANNOT_BE_CLEANED.values(), ids=CANNOT_BE_CLEANED.keys())
def test_what_the_walk_does_not_know_is_refused_and_not_quoted(value: Any) -> None:
    with pytest.raises(CannotClean) as e:
        taken_out(value)
    assert QUOTED not in str(e.value)


def test_a_model_with_extra_fields_is_refused() -> None:
    class Loose(BaseModel):
        model_config = ConfigDict(extra="allow")

    with pytest.raises(CannotClean):
        taken_out(Loose.model_validate({"more": ROW}))


def test_a_cleaned_model_keeps_nothing_beside_its_fields() -> None:
    class Kept(BaseModel):
        raw_line: Annotated[str, WindowOnly]
        _private: str = PrivateAttr(default="")

        @override
        def model_post_init(self, _context: Any) -> None:
            self._private = self.raw_line

        @cached_property
        def upper(self) -> str:
            return self.raw_line.upper()

    given = Kept(raw_line=QUOTED)
    assert given.upper == QUOTED
    shown = taken_out(given)
    assert QUOTED not in repr(shown) + repr(vars(shown)) + repr(shown.__pydantic_private__)
    with pytest.raises(AttributeError):
        _ = shown._private  # pyright: ignore[reportPrivateUsage]
    assert given._private == QUOTED  # pyright: ignore[reportPrivateUsage]


# -- a malformed answer is as loud as it was ---------------------------------------------------------------------------


class Part(BaseModel):
    a: int


class Whole(BaseModel):
    part: Part
    raw: Annotated[str, WindowOnly]


@pytest.mark.parametrize("write", [chunked_json, plain])
def test_a_missing_field_is_an_error_for_the_window_marked_or_not(write: Any) -> None:
    half: tuple[dict[str, Any], ...] = ({"part": Part(a=1)}, {"raw": "x"})
    for given in half:
        with pytest.raises(AttributeError):
            write(Whole.model_construct(**given))


@pytest.mark.parametrize("write", [chunked_json, plain])
def test_the_window_keeps_pydantics_warning_of_a_malformed_value(write: Any) -> None:
    with pytest.warns(UserWarning, match="serializer warnings"):
        write(Whole.model_construct(part=Part.model_construct(a="x"), raw="x"))
    with pytest.warns(UserWarning, match="serializer warnings"):
        write(Plain.model_construct(row="x"))


def test_a_cleaned_union_warns_of_nothing_and_an_ais_untouched_answer_still_does() -> None:
    plain(taken_out(_rows(ROW)))  # warnings are errors in this file
    with pytest.warns(UserWarning, match="serializer warnings"):
        plain(taken_out(Plain.model_construct(row="x")))


@dataclasses.dataclass(frozen=True, slots=True)
class Problem:
    at: int
    quoted: Annotated[str, WindowOnly]


@dataclasses.dataclass(frozen=True, slots=True)
class Details:
    first: Annotated[str | None, WindowOnly]
    why: str
    problems: tuple[Problem, ...]
    named: dict[str, Problem]


def test_an_errors_details_lose_theirs_at_every_depth() -> None:
    problem = Problem(3, QUOTED)
    whole = Details(QUOTED, "why", (problem,), {"a": problem})
    shown = taken_out(whole)
    assert type(shown) is Details
    assert _plain(shown) == {"why": "why", "problems": [{"at": 3}], "named": {"a": {"at": 3}}}
    assert whole == Details(QUOTED, "why", (problem,), {"a": problem})
    assert taken_out(shown) is shown  # nothing left to take out
    assert QUOTED not in repr(shown)
    assert is_out(shown.first)


def test_a_detail_declared_again_without_its_parents_mark_is_taken_out() -> None:
    @dataclasses.dataclass(frozen=True)
    class Again(Problem):
        quoted: str

    assert _plain(taken_out(Again(3, QUOTED))) == {"at": 3}


@pytest.mark.parametrize("lost", [WindowOnly, (Problem(3, cast("Any", WindowOnly)),)], ids=["itself", "one inside it"])
def test_a_refusal_that_lost_a_detail_gives_the_registrys_words_not_composed_ones(lost: Any) -> None:
    """Words composed from the details could quote the field: here one they do quote is gone, or something inside it."""
    from app.mcp.encoding import error_fields
    from app.platform.errors import ErrorCode, MirrorNotUpdatedDetails, error, spec_for

    hollow = MirrorNotUpdatedDetails("beancount_failed", lost, 3)
    said = error_fields(error(ErrorCode.MIRROR_NOT_UPDATED, hollow))
    spec = spec_for(ErrorCode.MIRROR_NOT_UPDATED)
    assert spec is not None
    assert (said["message"], said["next_step"]) == (spec.message, spec.next_step)
    left = {} if lost is WindowOnly else {"path": [{"at": 3}]}
    assert said["details"] == {"reason": "beancount_failed", "line": 3, **left}


def test_a_refusal_that_lost_a_detail_keeps_its_issues_its_code_and_its_class() -> None:
    from app.ops.dispatcher import _refusal  # pyright: ignore[reportPrivateUsage]
    from app.platform.errors import ErrorCode, RuleNoneFitsDetails, error

    issues = (Issue("/edits/2", "the refusal is about this part of the call"),)
    whole = error(ErrorCode.RULE_NONE_FITS, RuleNoneFitsDetails(QUOTED), issues)
    shown = _refusal(whole)
    assert shown is not whole
    assert (type(shown), shown.code, shown.issues) == (type(whole), whole.code, issues)


# -- the schema --------------------------------------------------------------------------------------------------------


def test_the_offered_schema_drops_the_field_and_what_only_it_used() -> None:
    class Hidden(BaseModel):
        cells: list[str]

    class Out(BaseModel):
        row: Row
        hidden: Annotated[Hidden, WindowOnly]

    whole = Out.model_json_schema(mode="serialization")
    assert whole["properties"]["hidden"][WINDOW_ONLY_KEY] is True
    shown = offered(whole)
    assert set(shown["properties"]) == {"row"}
    assert shown["required"] == ["row"]
    assert set(shown["$defs"]) == {"Row"}
    assert set(shown["$defs"]["Row"]["properties"]) == {"row"}
    assert offered(shown) == shown


def test_a_schema_with_no_definitions_loses_the_field_too() -> None:
    """The security red team's RT-2: a flat output, which nine operations an AI is offered have today."""
    whole = Row.model_json_schema(mode="serialization")
    assert "$defs" not in whole
    assert set(offered(whole)["properties"]) == {"row"}
    assert offered(whole)["required"] == ["row"]


def test_a_schema_with_nothing_marked_is_as_it_was() -> None:
    schema = Plain.model_json_schema()
    assert offered(schema) == schema


# -- where a mark may stand (the registry) -----------------------------------------------------------------------------


def registry(output: type[BaseModel], input_: type[BaseModel] = NoInput) -> Registry:
    def run(_ctx: OpContext, _inp: Any) -> Any:
        raise NotImplementedError

    op = query(
        name="test.rows", version=1, scope="ledger", summary="s", input=input_, output=output, errors=(), run=run,
        transport="post",
    )  # fmt: skip
    return Registry((op,))


def held(output: type[BaseModel], value: BaseModel) -> None:
    """An accepted model: its text is taken out of what is sent, and its field out of the schema."""
    shown = taken_out(value)
    for said in (json.dumps(plain(shown)), chunked_json(shown).decode(), repr(shown)):
        assert QUOTED not in said
    schema = Wrapping.of(output).schema
    said = json.dumps(schema)
    assert QUOTED not in said
    assert WINDOW_ONLY_KEY not in said
    assert '"raw' not in said
    jsonschema.validate(Wrapping.of(output).wrap(plain(shown)), schema)


@pytest.mark.parametrize("name", shapes.FIELDS)
def test_every_way_to_write_a_mark_in_an_output_is_refused_or_acted_on(name: str) -> None:
    """The security red team's and the verifier's shapes (fix round 1): refused when the app is built, all but the
    forms the rule's docstring lists, and those are held."""
    hint, value = shapes.FIELDS[name]
    output = create_model("Out", x=(hint, ...))
    if name not in shapes.ALLOWED_IN_MODELS:
        with pytest.raises(RegistryError, match="window-only"):
            registry(output)
        return
    assert registry(output).ops
    held(output, output.model_construct(x=value))


@pytest.mark.parametrize("name", shapes.FIELDS)
def test_every_way_to_write_a_mark_in_details_is_refused_or_acted_on(name: str) -> None:
    hint, value = shapes.FIELDS[name]
    details: Any = dataclasses.make_dataclass("Out", [("x", hint)], frozen=True)
    if name not in shapes.ALLOWED_IN_DETAILS:
        assert problems(details)
        return
    assert problems(details) == []
    shown = taken_out(details(value))
    assert QUOTED not in repr(shown)
    assert QUOTED not in json.dumps(_plain(shown))


@pytest.mark.parametrize("output", shapes.MODELS, ids=lambda m: m.__name__)
def test_a_model_that_writes_or_describes_itself_is_refused(output: type[BaseModel]) -> None:
    if output not in shapes.ALLOWED_MODELS:
        with pytest.raises(RegistryError, match="window-only"):
            registry(output)
        return
    assert registry(output).ops
    held(output, shapes.MODELS[output])


@pytest.mark.parametrize("output", [Row, Rows, Plain])
def test_the_registry_takes_a_mark_on_a_models_own_field(output: type[BaseModel]) -> None:
    assert registry(output).ops


def test_the_registry_refuses_a_mark_in_an_input() -> None:
    """It would mean nothing there: what a caller sends, it has."""
    with pytest.raises(RegistryError, match="window-only mark"):
        registry(Plain, Rows)


def test_the_registry_asks_it_of_the_details_of_every_code(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ops import registry as module

    asked: list[type[Any]] = []

    def record(cls: type[Any], **_kw: Any) -> list[str]:
        asked.append(cls)
        return ["planted"] if cls.__name__ == "MirrorUnavailableDetails" else []

    monkeypatch.setattr(module, "mark_problems", record)
    with pytest.raises(RegistryError, match="MIRROR_UNAVAILABLE: planted"):
        registry(Plain)
    assert NoInput in asked


# -- end to end --------------------------------------------------------------------------------------------------------


def test_over_http_the_window_gets_the_line_and_over_mcp_an_ai_app_does_not() -> None:
    def run(ctx: OpContext, _inp: NoInput) -> Rows:
        ctx.answered("1/sha256:" + "1" * 64)
        return Rows(rows=[ROW])

    read = query(
        name="test.rows", version=1, scope="ledger", summary="s", input=NoInput, output=Rows, errors=(), run=run
    )
    ops = Registry((read,))
    container = FakeContainer(FixedAccess(Open(K)))
    container.agents = True
    container.containers[K] = WorkspaceContainer(K, "/nowhere", GenerationFloors(Everyone()))
    app = create_app(lambda: container, routers=(), ops=ops)
    window = client(app).get(f"/api/w/{K}/ops/test.rows")
    assert body(window)["data"] == {"rows": [{"row": 1, "raw_line": QUOTED}]}
    agent = Agent(app)
    result = agent.call("test_rows", {"workspace": K})
    assert result["structuredContent"] == {"rows": [{"row": 1}]}
    assert QUOTED not in json.dumps(result)
    assert "raw_line" not in json.dumps(agent.result("tools/list"))
    assert QUOTED not in repr(container.log.__dict__)


def test_one_answer_is_cleaned_and_encoded_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both under the MCP server's one lock (V-F4; BL-0384): four walks at once kept the event loop waiting."""
    import app.mcp.server as server_module
    import app.ops.dispatcher as dispatcher_module

    def run(ctx: OpContext, _inp: NoInput) -> Rows:
        ctx.answered("1/sha256:" + "1" * 64)
        return Rows(rows=[ROW])

    ops = Registry(
        (
            query(
                name="test.rows", version=1, scope="ledger", summary="s", input=NoInput, output=Rows, errors=(), run=run
            ),
        )
    )
    container = FakeContainer(FixedAccess(Open(K)))
    container.agents = True
    container.containers[K] = WorkspaceContainer(K, "/nowhere", GenerationFloors(Everyone()))
    server = server_module.McpServer(ops, strict=True, fresh=False)
    held: list[tuple[str, bool]] = []

    def seen(name: str, work: Any) -> Any:
        def told(*args: Any) -> Any:
            held.append((name, server.encoding.locked()))
            return work(*args)

        return told

    monkeypatch.setattr(dispatcher_module, "taken_out", seen("cleaned", taken_out))
    monkeypatch.setattr(server_module, "tool_result", seen("encoded", tool_result))
    call = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "test_rows", "arguments": {"workspace": K}},
    }
    dispatcher = Dispatcher(ops, container, to_thread.run_sync, strict=True)
    ai = Caller("agent", "Tests", key=AGENT_KEY_ID)
    answer = asyncio.run(server.handle(json.dumps(call).encode(), ai, dispatcher, "1", key=None))
    assert answer is not None
    assert json.loads(answer)["result"]["structuredContent"] == {"rows": [{"row": 1}]}
    assert held == [("cleaned", True), ("encoded", True)]
    assert not server.encoding.locked()


def test_http_json_writes_what_is_there() -> None:
    from app.ops.envelope import Envelope, Meta

    meta = Meta(request_id="r", workspace_id=None, ledger_version=None, config_version=None)
    shown = taken_out(Envelope[Rows](data=Rows(rows=[ROW] * 501), meta=meta))
    written = json.loads(http_json(shown))
    assert written["data"]["rows"] == [{"row": 1}] * 501
    assert written["meta"]["request_id"] == "r"
