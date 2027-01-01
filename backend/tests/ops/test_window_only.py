"""The rule that takes window-only fields out for an AI caller (S1531; `app.ops.window_only`; shared-layer §2.1).

Every registered operation is held by `tests/architecture/test_window_only_fields.py`; here the rule's own shapes, where
a mark may stand, and one operation end to end over HTTP and MCP.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
from collections import deque
from enum import Enum, StrEnum
from functools import cached_property
from typing import Annotated, Any, Literal, cast, override

import jsonschema
import pytest
import structlog
from anyio import to_thread
from pydantic import BaseModel, Field, JsonValue, PrivateAttr, create_model

from app.domain.errors import Issue
from app.mcp.encoding import Wrapping, _plain, tool_result  # pyright: ignore[reportPrivateUsage]
from app.mcp.server import McpServer
from app.ops.context import OpContext
from app.ops.dispatcher import Dispatcher, http_json
from app.ops.encoding import chunked_json, plain
from app.ops.op import NoInput, query
from app.ops.registry import Registry, RegistryError
from app.ops.window_only import CannotClean, is_out, offered, problems, taken_out
from app.platform.callers import Caller
from app.platform.observability.events import OP_NOT_AS_DECLARED
from app.platform.observability.redaction import ID_TEXT
from app.platform.window_only import WINDOW_ONLY_KEY, WindowOnly
from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from tests.api.support import AGENT_KEY_ID, FakeContainer, FixedAccess, RecordingLog, body, client, create_app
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


class Wanted(BaseModel, frozen=True):
    wrong: bool


class Rows(BaseModel, frozen=True):
    rows: list[Row | Plain]


ROW = Row(row=1, raw_line=QUOTED)


def cleaned[T](value: T) -> T:
    """`value` as an AI gets it, where its own class is the one declared."""
    return taken_out(value, type(value))


# -- the value ---------------------------------------------------------------------------------------------------------


def test_the_value_given_is_never_changed() -> None:
    whole = Rows(rows=[ROW, Plain(row=2)])
    shown = cleaned(whole)
    assert plain(shown) == {"rows": [{"row": 1}, {"row": 2}]}
    assert json.loads(chunked_json(shown)) == plain(shown)
    assert whole.rows[0] is ROW
    assert ROW.raw_line == QUOTED
    assert shown.rows[0].model_fields_set == {"row"}


class Many(BaseModel):
    grid: list[list[int | str | None]]
    named: dict[str, tuple[int, str]]
    free: JsonValue


def parts(value: Any) -> list[Any]:
    """The value and every record and container in it that could change after it was read (a tuple cannot)."""
    if isinstance(value, BaseModel):
        return [value, vars(value), *(p for v in vars(value).values() for p in parts(v))]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return [value, *(p for f in dataclasses.fields(value) for p in parts(getattr(value, f.name)))]
    if isinstance(value, dict):
        return [value, *(p for v in cast("dict[Any, Any]", value).values() for p in parts(v))]
    if isinstance(value, (list, tuple)):
        inside = [p for v in cast("list[Any]", value) for p in parts(v)]
        return inside if isinstance(value, tuple) else [value, *inside]
    return []


def test_a_copy_shares_nothing_that_can_change_with_the_value() -> None:
    """RT3-2: what was judged is what is written, by construction: marks inside or not, empty or not."""
    many = Many(grid=[[1, "a", None], []], named={"a": (1, "b")}, free={"a": [1, {"b": None}], "c": []})
    record = Problem(3, QUOTED)
    for value in (
        Rows(rows=[]), Rows(rows=[Plain(row=1), ROW]), many, _mixed(one=ROW), _deeper(several=(ROW,)),
        Details(None, "why", (record,), {"a": record}), Details(None, "why", (), {}),
    ):  # fmt: skip
        shown = cleaned(value)
        theirs = {id(p) for p in parts(value)}
        assert parts(shown)
        assert not [p for p in parts(shown) if id(p) in theirs]
    assert cleaned(many) == many  # a copy of what no mark can stand in is equal to it


def fill_list(m: Mixed) -> None:
    m.cells.append(ROW)


def replace_row(m: Mixed) -> None:
    m.cells[0] = ROW


def fill_dictionary(m: Mixed) -> None:
    m.named["b"] = ROW


def set_field(m: Mixed) -> None:
    m.one = ROW


def replace_list(m: Mixed) -> None:
    m.cells = [ROW]


@pytest.mark.parametrize("change", [fill_list, replace_row, fill_dictionary, set_field, replace_list])
@pytest.mark.parametrize("before", [None, ROW], ids=["nothing marked before", "a marked row before"])
def test_a_change_after_the_walk_is_not_written(change: Any, before: Any) -> None:
    """In an answer, in one kept for the next caller, and in the JSON of every encoder."""
    value = _mixed(cells=["x"], named={} if before is None else {"a": before})
    shown = cleaned(value)
    as_judged = plain(shown)
    change(value)
    assert plain(shown) == as_judged
    assert json.loads(chunked_json(shown)) == as_judged
    assert QUOTED not in json.dumps(plain(cleaned(value)))  # the next caller's copy is judged anew


GROWS_TO = 50
"""How long a list may grow while a test walks it, whatever the code under test does."""


@pytest.mark.parametrize("added", [ROW, {"raw_line": QUOTED}], ids=["a row", "what is not declared"])
def test_a_change_during_the_walk_is_judged_or_not_there(monkeypatch: pytest.MonkeyPatch, added: Any) -> None:
    """Another thread writes while the walk is between two values: here, at every plain value it looks at."""
    import app.ops.window_only as module

    value = _mixed(cells=["x", "y"], named={"a": ROW})
    leaf = module._leaf  # pyright: ignore[reportPrivateUsage]

    def busy(*args: Any) -> Any:
        if len(value.cells) < GROWS_TO:  # a walk that reads the live list would else never end
            value.cells.append(added)
            value.named[f"k{len(value.named)}"] = added
            value.one = added
        return leaf(*args)

    monkeypatch.setattr(module, "_leaf", busy)
    if added is not ROW:  # written into `named` before the walk read it: judged, and refused
        with pytest.raises(CannotClean, match=r"named\.each: dict for Row"):
            cleaned(value)
        return
    shown = plain(cleaned(value))
    assert len(value.cells) > 2
    assert (shown["cells"], shown["one"]) == (["x", "y"], "x")  # read before: as they were
    assert len(shown["named"]) > 1
    assert all(row == {"row": 1} for row in shown["named"].values())


def grow(live: Any) -> None:
    if type(live) is list:
        cast("list[Any]", live).append({"a": 1})
    else:
        live[f"k{len(live)}"] = 1


@pytest.mark.parametrize("live", [[{"a": 1}], {"a": {"a": 1}}], ids=["a list", "a dictionary"])
def test_json_is_read_whole_before_it_is_judged(monkeypatch: pytest.MonkeyPatch, live: Any) -> None:
    import app.ops.window_only as module

    was = json.loads(json.dumps(live))
    key = module._key  # pyright: ignore[reportPrivateUsage]

    def busy(k: Any) -> Any:
        if len(live) < GROWS_TO:
            grow(live)
        return key(k)

    monkeypatch.setattr(module, "_key", busy)
    assert cleaned(_free(live)).x == was
    assert len(live) > 1


def test_an_answer_filled_between_the_walk_and_the_encoder_goes_out_as_judged() -> None:
    """The red team's case through the dispatcher, its moment set by the test and not by a race of threads."""
    live = _mixed()

    def run(ctx: OpContext, _inp: NoInput) -> Mixed:
        ctx.answered("1/sha256:" + "1" * 64)
        return live

    def encode(envelope: Any) -> bytes:
        fill_list(live)
        fill_dictionary(live)
        set_field(live)
        return http_json(envelope)

    assert json.loads(ask(Mixed, run, encode=encode).body)["data"] == {"cells": [], "named": {}, "one": "x"}


def test_a_value_that_holds_itself_ends_in_an_error() -> None:
    """The walk reads finite copies, so only a value without an end in depth could hold it: Python's limit stops it."""
    endless: list[Any] = []
    endless.append(endless)
    with pytest.raises(RecursionError):
        cleaned(_free(endless))


def test_an_empty_marked_field_is_taken_out_too() -> None:
    """A null would say that the window has no text for this row, which is the window's own matter."""
    assert plain(cleaned(Row(row=1, raw_line=None))) == {"row": 1}


def test_an_instance_of_the_mark_written_by_mistake_counts() -> None:
    class Line(BaseModel):
        raw: Annotated[str, WindowOnly()]

    assert plain(cleaned(Line(raw=QUOTED))) == {}


def test_a_field_taken_out_cannot_be_read() -> None:
    with pytest.raises(AttributeError):
        _ = cleaned(ROW).raw_line


class Mixed(BaseModel):
    """Marked rows beside plain values, by key and in a union."""

    cells: list[Row | str | None]
    named: dict[str, Row]
    one: Row | str


def _mixed(**given: Any) -> Mixed:
    fields: dict[str, Any] = {"cells": [], "named": {}, "one": "x", **given}
    return Mixed.model_construct(None, **fields)


def test_a_marked_row_beside_plain_values_is_cleaned() -> None:
    shown = cleaned(Mixed(cells=["a", ROW, None], named={"a": ROW}, one=ROW))
    assert plain(shown) == {"cells": ["a", {"row": 1}, None], "named": {"a": {"row": 1}}, "one": {"row": 1}}


type Either = Row | Plain


class Deeper(BaseModel):
    """A marked row reached by an alias, a tuple of any length and of two, and a model in between."""

    alias: Either | None
    several: tuple[Row, ...]
    pair: tuple[Row, int]
    page: Rows


def _deeper(**given: Any) -> Deeper:
    fields: dict[str, Any] = {"alias": None, "several": (), "pair": (ROW, 1), "page": Rows(rows=[]), **given}
    return Deeper.model_construct(None, **fields)


def test_a_marked_row_is_cleaned_however_deep_it_stands() -> None:
    shown = cleaned(_deeper(alias=ROW, several=(ROW, ROW), page=Rows(rows=[ROW])))
    one = {"row": 1}
    assert plain(shown) == {"alias": one, "several": [one, one], "pair": [one, 1], "page": {"rows": [one]}}


class Adds(Plain, frozen=True):
    """A subclass with a mark of its own, in the one right form and in one no walk of the value would see."""

    raw_line: Annotated[str, WindowOnly]
    lines: list[Annotated[str, WindowOnly]]


class Unmarks(Row, frozen=True):
    raw_line: str | None


class Same(Plain, frozen=True):
    """A subclass that adds nothing: still not the class declared."""


class Free(BaseModel):
    x: JsonValue


class Text(StrEnum):
    A = "a"


class Typed(BaseModel):
    text: str
    number: int


class Sub(str):
    __slots__ = ()


class SubList(list[Any]):
    pass


class SubDict(dict[str, Any]):
    pass


class SubTuple(tuple[int, ...]):
    __slots__ = ()


class Open_(Enum):
    """An enum that makes a member of any value it is asked for."""

    A = "a"

    @classmethod
    @override
    def _missing_(cls, value: object) -> Any:
        made = object.__new__(cls)
        made._name_, made._value_ = "LATE", value
        return made


class Part(BaseModel):
    a: int


class Strictly(BaseModel):
    """One field of each kind whose near misses must not pass."""

    word: Literal["a", 1]
    words: list[Literal["a", "b"]]
    maybe: Literal["a"] | None
    member: Open_
    perhaps: Open_ | Literal[1] | None
    textual: Text
    some: Literal[Open_.A]
    text: str
    number: int
    ratio: float  # not money: a field of that kind
    flag: bool
    by: dict[str, int]
    pair: tuple[int, int]
    two: list[Part] | list[Plain]


def _strict(**given: Any) -> Strictly:
    sound: dict[str, Any] = {
        "word": "a", "words": ["a", "b"], "maybe": None, "member": Open_.A, "perhaps": Open_.A, "some": Open_.A,
        "text": "t", "number": 1, "ratio": 1.5, "flag": True, "by": {"a": 1}, "pair": (1, 2), "two": [Plain(row=1)],
        "textual": Text.A,
    }  # fmt: skip
    return Strictly.model_construct(None, **{**sound, **given})


def test_a_value_exactly_as_declared_passes() -> None:
    for value in (_strict(), _strict(word=1, maybe="a", perhaps=1, two=[Part(a=1)]), _strict(two=[])):
        assert plain(cleaned(value)) == value.model_dump(mode="json")


def _rows(*rows: Any) -> Rows:
    return Rows.model_construct(rows=list(rows))


def _free(x: Any) -> Free:
    return Free.model_construct(x=x)


ADDS = Adds(row=1, raw_line=QUOTED, lines=[QUOTED])
NOT_AS_DECLARED: dict[str, tuple[Any, str]] = {
    "a dictionary for a model": (_rows({"row": 1, "raw_line": QUOTED}), "rows.each: dict for Row | Plain"),
    "a text for a model": (_rows(QUOTED), "rows.each: str for Row | Plain"),
    "a list for a model": (_rows([ROW]), "rows.each: list for Row | Plain"),
    "a subclass that adds a mark": (_rows(ADDS), "rows.each: Adds for Row | Plain"),
    "501 of them": (_rows(*[ADDS] * 501), "rows.each: Adds for Row | Plain"),
    "a subclass that drops the mark": (_rows(Unmarks(row=1, raw_line=QUOTED)), "rows.each: Unmarks for Row | Plain"),
    "a subclass that adds nothing": (_rows(Same(row=1)), "rows.each: Same for Row | Plain"),
    "a field missing": (
        _rows(Row.model_construct(raw_line=QUOTED)),
        "rows.each.row: NoneType for a missing field",
    ),
    "a dictionary among plain cells": (
        Many.model_construct(grid=[[1, {"raw_line": QUOTED}, "a"]], named={}, free=None),
        "grid.each.each: dict for int | str | NoneType",
    ),
    "a tuple for a list": (Rows.model_construct(rows=(ROW,)), "rows: tuple for list"),
    "a dictionary by key": (_mixed(named={"a": {"raw_line": QUOTED}}), "named.each: dict for Row"),
    "a list for a dictionary": (_mixed(named=[ROW]), "named: list for dict"),
    "a key that is no text": (_mixed(named={1: ROW}), "named: int for a key of text"),
    "a dictionary for a model or a text": (_mixed(one={"raw_line": QUOTED}), "one: dict for Row | str"),
    "by an alias": (_deeper(alias={"raw_line": QUOTED}), "alias: dict for Either | NoneType"),
    "in a tuple": (_deeper(several=(ROW, {"raw_line": QUOTED})), "several.each: dict for Row"),
    "in a tuple of two": (_deeper(pair=({"raw_line": QUOTED}, 1)), "pair.each: dict for Row"),
    "a tuple too long": (_deeper(pair=(ROW, 1, QUOTED)), "pair: tuple for a tuple of 2"),
    "a list for a tuple": (_deeper(several=[ROW]), "several: list for tuple"),
    "one model down": (_deeper(page=_rows({"raw_line": QUOTED})), "page.rows.each: dict for Row | Plain"),
    "a model as JSON": (_free(ROW), "x: Row for JsonValue"),
    "a model inside JSON": (_free({"a": [ADDS]}), "x: Adds for JsonValue"),
    "a record inside JSON": (_free([shapes.RECORD]), "x: Record for JsonValue"),
    "a set as JSON": (_free({QUOTED}), "x: set for JsonValue"),
    "a deque as JSON": (_free(deque([QUOTED])), "x: deque for JsonValue"),
    "a tuple as JSON": (_free((QUOTED,)), "x: tuple for JsonValue"),
    "bytes as JSON": (_free(QUOTED.encode()), "x: bytes for JsonValue"),
    "a JSON key that is no text": (_free({"a": {(QUOTED,): 1}}), "x: tuple for a key of text"),
    "a word a Literal does not have": (_strict(word=QUOTED), "word: str for a Literal"),
    "a Literal's number as true": (_strict(word=True), "word: bool for a Literal"),
    "a Literal's text as an enum's": (_strict(word=Text.A), "word: Text for a Literal"),
    "a word in a list": (_strict(words=["a", QUOTED]), "words.each: str for a Literal"),
    "a word or null": (_strict(maybe=QUOTED), "maybe: str for a Literal | NoneType"),
    "a member made at run time": (_strict(member=Open_("late")), "member: Open_ for Open_"),
    "a member or null, made at run time": (
        _strict(perhaps=Open_("late")),
        "perhaps: Open_ for Open_ | a Literal | NoneType",
    ),
    "a member of a Literal made at run time": (_strict(some=Open_("late")), "some: Open_ for a Literal"),
    "an enum's text for a text": (_strict(text=Text.A), "text: Text for str"),
    "a subclass of text for a text": (_strict(text=Sub("a")), "text: Sub for str"),
    "a boolean for a whole number": (_strict(number=True), "number: bool for int"),
    "a whole number for another number": (_strict(ratio=1), "ratio: int for float"),
    "a number for a boolean": (_strict(flag=1), "flag: int for bool"),
    "a text for an enum": (_strict(member="a"), "member: str for Open_"),
    "a plain text for an enum's text": (_strict(textual="a"), "textual: str for Text"),
    "a tuple too short": (_strict(pair=(1,)), "pair: tuple for a tuple of 2"),
    "a subclass of a list": (_strict(words=SubList(["a"])), "words: SubList for list"),
    "a subclass of a dictionary": (_strict(by=SubDict(a=1)), "by: SubDict for dict"),
    "a subclass of a tuple": (_strict(pair=SubTuple((1, 2))), "pair: SubTuple for tuple"),
    "a subclass of text in JSON": (_free([Sub("a")]), "x: Sub for JsonValue"),
    "an enum's text in JSON": (_free({"a": Text.A}), "x: Text for JsonValue"),
    "a subclass of a list in JSON": (_free({"a": SubList()}), "x: SubList for JsonValue"),
    "a subclass of a dictionary in JSON": (_free([SubDict()]), "x: SubDict for JsonValue"),
    "the first of two lists is told": (_strict(two=[{"a": 1}]), "two.each: dict for Part"),
    "a text for a number": (Typed.model_construct(text="a", number=QUOTED), "number: str for int"),
    "a model for a text": (Typed.model_construct(text=ROW, number=1), "text: Row for str"),
}


@pytest.mark.parametrize(("value", "said"), NOT_AS_DECLARED.values(), ids=NOT_AS_DECLARED.keys())
def test_what_is_not_exactly_as_declared_is_refused_with_its_place(value: Any, said: str) -> None:
    """The owner, 2027-01-01: "an AI app gets an answer only if every record in it is exactly the type Finzytrack
    declared for that answer". The message names the place and the types, and quotes nothing."""
    with pytest.raises(CannotClean) as e:
        cleaned(value)
    assert str(e.value) == said


def test_an_answer_that_is_itself_another_class_is_refused() -> None:
    with pytest.raises(CannotClean, match="Unmarks for Row"):
        taken_out(Unmarks(row=1, raw_line=QUOTED), Row)


def test_a_key_may_be_an_enums_text() -> None:
    value = _mixed(named={Text.A: ROW})
    assert plain(cleaned(value))["named"] == {"a": {"row": 1}}
    assert cleaned(_free({Text.A: 1})).x == {"a": 1}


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
    shown = cleaned(given)
    assert QUOTED not in repr(shown) + repr(vars(shown)) + repr(shown.__pydantic_private__)
    with pytest.raises(AttributeError):
        _ = shown._private  # pyright: ignore[reportPrivateUsage]
    assert given._private == QUOTED  # pyright: ignore[reportPrivateUsage]


# -- a malformed answer is as loud as it was ---------------------------------------------------------------------------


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


def test_a_cleaned_union_warns_of_nothing() -> None:
    plain(cleaned(_rows(ROW)))  # warnings are errors in this file
    json.loads(chunked_json(cleaned(_rows(ROW))))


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
    shown = cleaned(whole)
    assert type(shown) is Details
    assert _plain(shown) == {"why": "why", "problems": [{"at": 3}], "named": {"a": {"at": 3}}}
    assert whole == Details(QUOTED, "why", (problem,), {"a": problem})
    assert cleaned(shown) == shown  # nothing left to take out
    assert QUOTED not in repr(shown)
    assert is_out(shown.first)


def test_details_that_are_not_exactly_as_declared_are_refused() -> None:
    @dataclasses.dataclass(frozen=True)
    class Again(Problem):
        quoted: str

    whole = Details(None, "why", (), {})
    for problem in (Again(3, QUOTED), {"quoted": QUOTED}, ROW):
        wrong: Any = (problem,)
        with pytest.raises(CannotClean, match=r"problems\.each: .* for Problem") as e:
            cleaned(dataclasses.replace(whole, problems=wrong))
        assert QUOTED not in str(e.value)


@pytest.mark.parametrize("details", [{"first_line": QUOTED}, Problem(3, QUOTED), ROW])
def test_a_refusal_with_another_codes_details_is_refused_whole(details: Any) -> None:
    from app.domain.errors import DomainError
    from app.ops.dispatcher import _refusal  # pyright: ignore[reportPrivateUsage]

    for code, declared in (
        ("RULE_NONE_FITS", "RuleNoneFitsDetails"),
        ("BUSY", "no details"),
        ("NO_SUCH", "no details"),
    ):
        with pytest.raises(CannotClean) as e:
            _refusal(DomainError(code, details))
        assert str(e.value) == f"{code}: {type(details).__name__} for {declared}"


GONE = Problem(3, cast("Any", WindowOnly))


@pytest.mark.parametrize("lost", [WindowOnly, (GONE,), {"a": GONE}], ids=["itself", "inside a tuple", "by key"])
def test_a_refusal_that_lost_a_detail_gives_the_registrys_words_not_composed_ones(lost: Any) -> None:
    """Words composed from the details could quote the field: here one they do quote is gone, or something inside it."""
    from app.mcp.encoding import error_fields
    from app.platform.errors import ErrorCode, MirrorNotUpdatedDetails, error, spec_for

    hollow = MirrorNotUpdatedDetails("beancount_failed", lost, 3)
    said = error_fields(error(ErrorCode.MIRROR_NOT_UPDATED, hollow))
    spec = spec_for(ErrorCode.MIRROR_NOT_UPDATED)
    assert spec is not None
    assert (said["message"], said["next_step"]) == (spec.message, spec.next_step)
    left = {} if lost is WindowOnly else {"path": [{"at": 3}] if isinstance(lost, tuple) else {"a": {"at": 3}}}
    assert said["details"] == {"reason": "beancount_failed", "line": 3, **left}


def test_a_refusal_with_nothing_marked_says_the_same_in_a_copy() -> None:
    from app.domain.errors import DomainError
    from app.platform.errors import CurrencyNeededDetails, ErrorCode, error

    raised = error(ErrorCode.CURRENCY_NEEDED, CurrencyNeededDetails("Assets:Bank"))

    def run(_ctx: OpContext, _inp: NoInput) -> Any:
        raise raised

    with pytest.raises(DomainError) as got:
        ask(Plain, run, errors=(ErrorCode.CURRENCY_NEEDED,))
    assert got.value is not raised
    assert got.value.details is not raised.details
    assert (got.value.code, got.value.details) == (raised.code, raised.details)


def test_a_detail_that_was_never_set_is_told_as_missing() -> None:
    """RT3-4: a dataclass with slots made without its constructor."""
    half = object.__new__(Problem)
    object.__setattr__(half, "quoted", QUOTED)
    with pytest.raises(CannotClean) as e:
        cleaned(Details(None, "why", (half,), {}))
    assert str(e.value) == "problems.each.at: NoneType for a missing field"


def test_a_refusal_that_lost_a_detail_keeps_its_issues_its_code_and_its_class() -> None:
    from app.ops.dispatcher import _refusal  # pyright: ignore[reportPrivateUsage]
    from app.platform.errors import ErrorCode, RuleNoneFitsDetails, error

    issues = (Issue("/edits/2", "the refusal is about this part of the call"),)
    whole = error(ErrorCode.RULE_NONE_FITS, RuleNoneFitsDetails(QUOTED), issues)
    shown = _refusal(whole)
    assert shown is not whole
    assert (type(shown), shown.code, shown.issues) == (type(whole), whole.code, issues)


@dataclasses.dataclass(frozen=True, slots=True)
class RowIssue(Issue):
    raw_line: Annotated[str | None, WindowOnly]


WRONG_ISSUES: list[tuple[str, Any, tuple[str, str, str]]] = [
    ("a subclass with a marked field", (RowIssue("/a", "m", QUOTED),), ("issues.each", "RowIssue", "Issue")),
    ("one after a good one", (Issue("/a", "m"), RowIssue("/a", "m", None)), ("issues.each", "RowIssue", "Issue")),
    ("a model", (ROW,), ("issues.each", "Row", "Issue")),
    ("a dictionary", ({"path": "/a", "message": QUOTED},), ("issues.each", "dict", "Issue")),
    ("a text", (QUOTED,), ("issues.each", "str", "Issue")),
    ("a list, which could grow", [Issue("/a", "m")], ("issues", "list", "tuple")),
    ("an empty list", [], ("issues", "list", "tuple")),
    ("nothing at all", None, ("issues", "NoneType", "tuple")),
    ("a path that is no text", (Issue(cast("Any", ROW), "m"),), ("issues.each.path", "Row", "str")),
    ("a message that is no text", (Issue("/a", cast("Any", [QUOTED])),), ("issues.each.message", "list", "str")),
]


@pytest.mark.parametrize("with_details", [True, False], ids=["details", "no details"])
@pytest.mark.parametrize(("issues", "said"), [w[1:] for w in WRONG_ISSUES], ids=[w[0] for w in WRONG_ISSUES])
def test_a_refusal_whose_issues_are_not_exactly_issues_is_internal(issues: Any, said: Any, with_details: bool) -> None:
    """S1535 (BL-1583): judged as the details are, and also where there are none."""
    from app.domain.errors import DomainError
    from app.platform.errors import ErrorCode, RuleNoneFitsDetails, error

    code, details = (
        (ErrorCode.RULE_NONE_FITS, RuleNoneFitsDetails(QUOTED)) if with_details else (ErrorCode.VALIDATION_FAILED, None)
    )

    def run(_ctx: OpContext, _inp: NoInput) -> Any:
        raise error(code, details, issues)

    log = RecordingLog()
    with pytest.raises(DomainError) as e:
        ask(Plain, run, errors=(code,), strict=False, log=log)
    assert (e.value.code, e.value.details, e.value.issues) == (ErrorCode.INTERNAL, None, ())
    place, found, declared = said
    ((event, fields),) = log.lines
    assert event is OP_NOT_AS_DECLARED
    assert fields == {"op": "test.rows", "place": f"{code}.{place}", "found": found, "declared": declared}


def test_a_refusals_issues_reach_an_ai_as_a_copy_that_says_the_same() -> None:
    """S1535: what was judged is what is written; the one raised, which the window may get too, stays as it was."""
    from app.domain.errors import DomainError
    from app.platform.errors import ErrorCode, error

    issues = (Issue("/edits/2", "one"), Issue("", "two"))
    raised = error(ErrorCode.VALIDATION_FAILED, issues=issues)

    def run(_ctx: OpContext, _inp: NoInput) -> Any:
        raise raised

    with pytest.raises(DomainError) as got:
        ask(Plain, run, errors=(ErrorCode.VALIDATION_FAILED,))
    shown = got.value
    assert shown is not raised
    assert (type(shown), shown.code, shown.details, shown.issues) == (type(raised), raised.code, None, issues)
    assert not {id(i) for i in shown.issues} & {id(i) for i in issues}
    assert raised.issues is issues


def test_over_mcp_a_marked_issue_is_internal_and_over_http_the_window_gets_it_as_raised() -> None:
    """The security red team's RT4-1, end to end."""
    from app.platform.errors import ErrorCode, error

    def run(_ctx: OpContext, inp: Wanted) -> Any:
        issue = RowIssue("/a", "m", QUOTED) if inp.wrong else Issue("/a", "m")
        raise error(ErrorCode.VALIDATION_FAILED, issues=(issue,))

    read = query(
        name="test.rows", version=1, scope="ledger", summary="s", input=Wanted, output=Rows,
        errors=(ErrorCode.VALIDATION_FAILED,), run=run,
    )  # fmt: skip
    container = FakeContainer(FixedAccess(Open(K)))
    container.agents = True
    container.containers[K] = WorkspaceContainer(K, "/nowhere", GenerationFloors(Everyone()))
    ops = Registry((read,))
    app = create_app(lambda: container, routers=(), ops=ops)
    whole = body(client(app).get(f"/api/w/{K}/ops/test.rows?wrong=true"))["error"]
    assert (whole["code"], whole["issues"]) == (
        "VALIDATION_FAILED", [{"path": "/a", "message": "m", "raw_line": QUOTED}],
    )  # fmt: skip

    def said(wrong: bool) -> Any:
        call = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "test_rows", "arguments": {"workspace": K, "wrong": wrong}},
        }
        ai = Caller("agent", "Tests", key=AGENT_KEY_ID)
        server = McpServer(ops, fresh=False)
        answer = asyncio.run(
            server.handle(json.dumps(call).encode(), ai, Dispatcher(ops, container, to_thread.run_sync), "1", key=None)
        )
        assert answer is not None
        return json.loads(json.loads(answer)["result"]["content"][0]["text"])

    assert (said(False)["code"], said(False)["issues"]) == ("VALIDATION_FAILED", [{"path": "/a", "message": "m"}])
    refused = said(True)
    assert (refused["code"], refused["issues"]) == ("INTERNAL", [])
    assert QUOTED not in json.dumps(refused)
    assert QUOTED not in repr(container.log.__dict__)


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
    shown = cleaned(value)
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
    if name == "a tree of rows":
        return  # `test_a_type_may_name_itself`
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
    shown = cleaned(details(value))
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


MARKS_IN_AN_INPUT = ["the one form", "a generic alias", "a plain alias", "a NewType of a mark", "the key by hand",
                     "on a list's item", "a row", "a union of rows"]  # fmt: skip


@pytest.mark.parametrize("name", MARKS_IN_AN_INPUT)
def test_the_registry_refuses_a_mark_in_an_input(name: str) -> None:
    """It would mean nothing there: what a caller sends, it has."""
    asked = create_model("In", x=(shapes.FIELDS[name][0], ...))
    with pytest.raises(RegistryError, match="a window-only mark in an input"):
        registry(Plain, asked)


class Before(BaseModel):
    """Names a model defined after it, and is registered before anything else resolves the name."""

    later: list[After]
    raw: Annotated[str, WindowOnly]


class After(BaseModel):
    n: int


def test_a_model_may_name_one_defined_after_it() -> None:
    assert problems(Before) == []


def test_a_type_may_name_itself() -> None:
    """Over HTTP and for the assistant; the MCP server refuses a recursive output of its own (`UnsupportedShape`)."""
    tree, rows = shapes.FIELDS["a tree of rows"]
    output: Any = create_model("Out", x=(tree, ...))
    assert registry(output).ops
    assert plain(cleaned(output.model_construct(x=rows))) == {"x": [[{"row": 1}], None]}


def test_a_field_may_be_limited_and_a_model_forbid_or_ignore_extra_fields() -> None:
    """What the rule's docstring allows, written as a slice would."""

    class Limited(BaseModel, frozen=True, extra="forbid"):
        row: int = Field(ge=1, description="The row's number.")
        text: Annotated[str, Field(max_length=9, pattern="a")]
        raw_line: Annotated[str, WindowOnly] = Field(max_length=99)

    class Ignoring(BaseModel, extra="ignore"):
        rows: list[Limited]

    held(Ignoring, Ignoring(rows=[Limited(row=1, text="a", raw_line=QUOTED)]))
    assert registry(Ignoring).ops


class Plainly:
    """No model and no dataclass: with a mark of its own, or none."""

    raw: Annotated[str, WindowOnly]


@dataclasses.dataclass(frozen=True)
class FromPlainly(Plainly):
    raw: str


@dataclasses.dataclass(frozen=True)
class FromTheMark(WindowOnly):
    raw: str


@dataclasses.dataclass(frozen=True)
class ByMetadata:
    raw: str = dataclasses.field(metadata={WINDOW_ONLY_KEY: True})


@dataclasses.dataclass(frozen=True)
class ByDefault:
    raw: str = cast("Any", WindowOnly)


@dataclasses.dataclass(frozen=True)
class ByFactory:
    raw: str = dataclasses.field(default_factory=cast("Any", WindowOnly))


@pytest.mark.parametrize("details", [FromPlainly, FromTheMark, ByMetadata, ByDefault, ByFactory])
def test_details_have_no_other_way_to_say_the_mark(details: type[Any]) -> None:
    assert problems(details)
    assert problems(dataclasses.make_dataclass("Holds", [("rows", tuple[details, ...])]))


def test_the_registry_asks_it_of_the_details_of_every_code(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ops import registry as module

    asked: list[type[Any]] = []

    def record(cls: type[Any], **_kw: Any) -> list[str]:
        asked.append(cls)
        return ["planted"] if cls.__name__ == "MirrorUnavailableDetails" else []

    monkeypatch.setattr(module, "mark_problems", record)
    with pytest.raises(RegistryError, match="MIRROR_UNAVAILABLE: planted"):
        registry(Plain)
    assert Plain in asked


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


def ask(
    output: type[BaseModel],
    run: Any,
    *,
    errors: Any = (),
    strict: bool = True,
    log: Any = None,
    encode: Any = http_json,
) -> Any:
    """One AI call of a probe operation through the dispatcher."""
    read = query(
        name="test.rows", version=1, scope="ledger", summary="s", input=NoInput, output=output, errors=errors, run=run
    )
    container = FakeContainer(FixedAccess(Open(K)))
    container.agents = True
    container.containers[K] = WorkspaceContainer(K, "/nowhere", GenerationFloors(Everyone()))
    if log is not None:
        container.log = log
    dispatcher = Dispatcher(Registry((read,)), container, to_thread.run_sync, strict=strict)
    return asyncio.run(dispatcher.call("test.rows", K, {}, Caller("agent", "Tests", key=AGENT_KEY_ID), encode=encode))


class BoundLog(RecordingLog):
    """Also the ids each line is written with (`bound_context`)."""

    def __init__(self) -> None:
        super().__init__()
        self.bound: list[dict[str, Any]] = []

    @override
    def __call__(self, event: Any, /, **fields: object) -> None:
        self.bound.append(structlog.contextvars.get_contextvars())
        super().__call__(event, **fields)


def test_a_logs_word_is_an_id_whatever_the_place() -> None:
    from app.ops.dispatcher import _word  # pyright: ignore[reportPrivateUsage]

    assert _word("") == "answer"  # the answer itself
    assert _word("Page[Row] | None") == "Page-Row-None"
    assert ID_TEXT.fullmatch(_word("a.each." * 100))


def test_the_log_is_told_where_and_which_types_and_the_ai_only_internal() -> None:
    from app.domain.errors import DomainError
    from app.platform.errors import ErrorCode, RuleNoneFitsDetails, error

    def answers(ctx: OpContext, _inp: NoInput) -> Rows:
        ctx.answered("1/sha256:" + "1" * 64)
        return _rows(ADDS)

    def refuses(_ctx: OpContext, _inp: NoInput) -> Any:
        raise error(ErrorCode.RULE_NONE_FITS, RuleNoneFitsDetails(QUOTED)) from ValueError(QUOTED)

    def misfits(_ctx: OpContext, _inp: NoInput) -> Any:
        wrong = error(ErrorCode.RULE_NONE_FITS, RuleNoneFitsDetails(QUOTED))
        wrong.details = {"first_line": QUOTED}
        raise wrong

    told = [
        (answers, ("data.rows.each", "Adds", "Row-Plain")),
        (misfits, ("RULE_NONE_FITS", "dict", "RuleNoneFitsDetails")),
    ]
    for run, (place, found, declared) in told:
        log = BoundLog()
        with pytest.raises(DomainError) as e:
            ask(Rows, run, errors=(ErrorCode.RULE_NONE_FITS,), strict=False, log=log)
        assert (e.value.code, e.value.details) == (ErrorCode.INTERNAL, None)
        ((event, fields),) = log.lines
        assert event is OP_NOT_AS_DECLARED
        assert log.bound == [{"correlation_id": "req-1", "ws": K}]
        assert fields == {"op": "test.rows", "place": place, "found": found, "declared": declared}
        assert all(ID_TEXT.fullmatch(v) for v in cast("dict[str, str]", fields).values())
        with pytest.raises(CannotClean):  # the tests' dispatcher is strict: the bug itself
            ask(Rows, run, errors=(ErrorCode.RULE_NONE_FITS,))
    log = RecordingLog()
    with pytest.raises(DomainError) as e:
        ask(Rows, refuses, errors=(ErrorCode.RULE_NONE_FITS,), strict=False, log=log)
    assert (e.value.code, log.lines) == (ErrorCode.RULE_NONE_FITS, [])


def test_the_log_never_takes_the_address_as_the_caller_wrote_it() -> None:
    log = BoundLog()
    container = FakeContainer(FixedAccess(Open(K)))
    container.log = log
    dispatcher = Dispatcher(Registry(()), container, to_thread.run_sync)
    dispatcher._not_as_declared("test.rows", QUOTED, "r-1", CannotClean(1, "str"))  # pyright: ignore[reportPrivateUsage]
    assert log.bound == [{"correlation_id": "r-1"}]


def test_http_json_writes_what_is_there() -> None:
    from app.ops.envelope import Envelope, Meta

    meta = Meta(request_id="r", workspace_id=None, ledger_version=None, config_version=None)
    shown = cleaned(Envelope[Rows](data=Rows(rows=[ROW] * 501), meta=meta))
    written = json.loads(http_json(shown))
    assert written["data"]["rows"] == [{"row": 1}] * 501
    assert written["meta"]["request_id"] == "r"
