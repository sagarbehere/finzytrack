"""The rule that takes window-only fields out for an AI caller (S1531; `app.ops.window_only`; shared-layer §2.1).

Every registered operation is held by `tests/architecture/test_window_only_fields.py`; here the rule's own shapes, where
a mark may stand, and one operation end to end over HTTP and MCP.
"""

from __future__ import annotations

import dataclasses
import json
from functools import cached_property
from typing import Annotated, Any, NamedTuple, TypedDict, cast

import pytest
from pydantic import BaseModel, ConfigDict, RootModel, computed_field

from app.mcp.encoding import _plain  # pyright: ignore[reportPrivateUsage]
from app.ops.context import OpContext
from app.ops.dispatcher import http_json
from app.ops.encoding import chunked_json, plain
from app.ops.op import NoInput, query
from app.ops.registry import Registry, RegistryError
from app.ops.window_only import offered, problems, taken_out
from app.platform.window_only import WINDOW_ONLY_KEY, WindowOnly
from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from tests.api.support import FakeContainer, FixedAccess, body, client, create_app
from tests.mcp.support import Agent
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


def test_a_subclass_answered_in_its_parents_place_is_judged_by_its_own_marks() -> None:
    class More(Plain, frozen=True):
        raw_line: Annotated[str, WindowOnly]

    shown = taken_out(Rows.model_construct(rows=[More(row=1, raw_line=QUOTED)]))
    assert QUOTED not in json.dumps(plain(shown))


def test_extra_fields_and_kept_properties_are_walked_or_dropped() -> None:
    class Open_(BaseModel):
        model_config = ConfigDict(extra="allow")
        raw_line: Annotated[str, WindowOnly]

        @cached_property
        def upper(self) -> str:
            return self.raw_line.upper()

    given = Open_.model_validate({"raw_line": QUOTED, "more": ROW})
    assert given.upper == QUOTED
    shown = taken_out(given)
    assert "upper" not in shown.__dict__
    assert QUOTED not in repr(shown)
    assert QUOTED not in json.dumps(plain(shown))
    assert cast("Any", given).more is ROW


def test_a_computed_field_that_reads_a_marked_one_fails_and_says_nothing() -> None:
    class Told(BaseModel):
        raw_line: Annotated[str, WindowOnly]

        @computed_field
        @property
        def upper(self) -> str:
            return self.raw_line.upper()

    with pytest.raises(Exception) as e:  # noqa: PT011 (pydantic's own kind: what matters is that it holds no text)
        plain(taken_out(Told(raw_line=QUOTED)))
    assert QUOTED not in str(e.value)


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


def test_a_refusal_that_lost_a_detail_gives_the_registrys_words_not_composed_ones() -> None:
    """Words composed from the details could quote the field: here the fixture takes out one they do quote."""
    from app.mcp.encoding import error_fields
    from app.platform.errors import ErrorCode, MirrorNotUpdatedDetails, error, spec_for

    hollow = object.__new__(MirrorNotUpdatedDetails)
    object.__setattr__(hollow, "reason", "beancount_failed")
    object.__setattr__(hollow, "line", 3)
    said = error_fields(error(ErrorCode.MIRROR_NOT_UPDATED, hollow))
    spec = spec_for(ErrorCode.MIRROR_NOT_UPDATED)
    assert spec is not None
    assert (said["message"], said["next_step"]) == (spec.message, spec.next_step)
    assert said["details"] == {"reason": "beancount_failed", "line": 3}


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


def test_a_schema_with_nothing_marked_is_as_it_was() -> None:
    schema = Plain.model_json_schema()
    assert offered(schema) == schema


# -- where a mark may stand (the registry) -----------------------------------------------------------------------------


class Typed(TypedDict):
    raw: Annotated[str, WindowOnly]


class Named(NamedTuple):
    raw: Annotated[str, WindowOnly]


class Root(RootModel[Annotated[str, WindowOnly]]):
    pass


class OnItem(BaseModel):
    lines: list[Annotated[str, WindowOnly]]


class OnBranch(BaseModel):
    line: Annotated[str, WindowOnly] | None


type Alias = Annotated[str, WindowOnly]


class ByAlias(BaseModel):
    line: Alias


class InSet(BaseModel):
    rows: set[Row]


class InTypedDict(BaseModel):
    typed: Typed


class InNamedTuple(BaseModel):
    named: Named


class InRoot(BaseModel):
    root: Root


class InDataclass(BaseModel):
    problem: Problem


class Computed(BaseModel):
    row: int

    @computed_field
    @property
    def raw(self) -> Annotated[str, WindowOnly]:
        return QUOTED


MISPLACED = [OnItem, OnBranch, ByAlias, InSet, InTypedDict, InNamedTuple, InRoot, InDataclass, Computed]


def registry(output: type[BaseModel], input_: type[BaseModel] = NoInput) -> Registry:
    def run(_ctx: OpContext, _inp: Any) -> Any:
        raise NotImplementedError

    op = query(
        name="test.rows", version=1, scope="ledger", summary="s", input=input_, output=output, errors=(), run=run,
        transport="post",
    )  # fmt: skip
    return Registry((op,))


@pytest.mark.parametrize("output", MISPLACED)
def test_the_registry_refuses_a_mark_the_walk_would_miss(output: type[BaseModel]) -> None:
    with pytest.raises(RegistryError, match="window-only mark"):
        registry(output)


@pytest.mark.parametrize("output", [Row, Rows, Plain])
def test_the_registry_takes_a_mark_on_a_models_own_field(output: type[BaseModel]) -> None:
    assert registry(output).ops


def test_the_registry_refuses_a_mark_in_an_input() -> None:
    """It would mean nothing there: what a caller sends, it has."""
    with pytest.raises(RegistryError, match="window-only mark"):
        registry(Plain, Rows)


def test_details_are_held_alike() -> None:
    @dataclasses.dataclass(frozen=True)
    class OnDetailsItem:
        lines: tuple[Annotated[str, WindowOnly], ...]

    @dataclasses.dataclass(frozen=True)
    class WithModel:
        row: Row

    assert problems(Details) == []
    assert problems(OnDetailsItem)
    assert problems(WithModel)  # an error's details are written as dataclasses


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


def test_http_json_writes_what_is_there() -> None:
    from app.ops.envelope import Envelope, Meta

    meta = Meta(request_id="r", workspace_id=None, ledger_version=None, config_version=None)
    shown = taken_out(Envelope[Rows](data=Rows(rows=[ROW] * 501), meta=meta))
    written = json.loads(http_json(shown))
    assert written["data"]["rows"] == [{"row": 1}] * 501
    assert written["meta"]["request_id"] == "r"
