"""The checker's stage 1: parse and version, and where issues are placed in the text (B-core B.3 stage 1, A 1 and A 2;
S2500).

Spec: B.3 stage 1 ("JSON syntax (line, column); `schemaVersion` 1 refused, 2 upgraded (notes), 3 read, newer
read-only"); Part A 1's example (`The file is not valid JSON: line 41, column 7: …`); Part A 2 (a file for
Finzytrack 0.1, a newer file); B-core BC4's interim words for a version 2 file until the upgrader (BC3a, BL-2500);
B.3 "the issue's place for a person is the widget, step and line"; the issue list "ordered errors first, then
warnings, then notes, and within a level by their place in the file".
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import tracemalloc
from collections.abc import Callable, Iterator
from typing import Any, override

import pytest

from app.recipes.core.issues import Code, issue
from app.recipes.core.references import references
from app.recipes.format.apart import Apart
from app.recipes.format.options import ChartOptions
from app.recipes.operations import ValidateOutput, issue_out
from app.recipes.usecases import check, shape
from app.recipes.usecases.check import (
    DEPTH_RULE,
    MAX_DEPTH,
    MAX_RECIPE_BYTES,
    Checked,
    FormatNewer,
    RecipeTooLarge,
    check_text,
    check_value,
)
from tests.recipes.support import BACKEND, changed, month, run_child, text_of

pytestmark = pytest.mark.cap("CAP-DASH-VALIDATION")

MAX_ISSUES = 1000
MAX_ISSUE_BYTES = 256 * 1024
MAX_ECHO = 120
"""B.3's "Bounded answers", written out: the spec's numbers, never read from the code (S2500 V3-F6)."""


def sent_bytes(checked: Checked) -> int:
    """The bytes of the answer's `issues` as the HTTP answer writes them (the operation's own model)."""
    out = ValidateOutput(issues=[issue_out(o) for o in checked.issues], issues_total=checked.total, document=None)
    whole = out.model_dump_json().encode()
    return len(whole) - len(ValidateOutput(issues=[], issues_total=checked.total, document=None).model_dump_json()) + 2


def test_json_that_does_not_parse_says_where() -> None:
    text = '{\n  "schemaVersion": 3,\n  "id": "x"\n  "title": "y"\n}'
    checked = check_text(text)
    (one,) = checked.issues
    assert (one.code.value, one.severity, one.line, one.column) == ("JSON_SYNTAX", "error", 4, 3)
    assert one.args["line"] == 4
    assert one.args["column"] == 3
    assert checked.document is None


@pytest.mark.parametrize(
    "text", ["", "{", '{"a": NaN}', '{"a": Infinity}', pytest.param("[" * 100_000, id="100000-open-brackets")]
)
def test_text_that_is_not_json_is_json_syntax_never_a_crash(text: str) -> None:
    (one,) = check_text(text).issues
    assert one.code.value == "JSON_SYNTAX"


@pytest.mark.parametrize(
    ("value", "code", "path"),
    [
        ([], "BAD_VALUE", ""),
        ("x", "BAD_VALUE", ""),
        ({"id": "x"}, "MISSING_KEY", "/schemaVersion"),
        ({"schemaVersion": "3"}, "BAD_VALUE", "/schemaVersion"),
        ({"schemaVersion": True}, "BAD_VALUE", "/schemaVersion"),
        ({"schemaVersion": 3.0}, "BAD_VALUE", "/schemaVersion"),
        ({"schemaVersion": 0}, "BAD_VALUE", "/schemaVersion"),
        ({"schemaVersion": 1}, "FORMAT_TOO_OLD", "/schemaVersion"),
        ({"schemaVersion": 2, "id": "x", "unknown": 1}, "FORMAT_NOT_YET_READ", "/schemaVersion"),
    ],
)
def test_the_version_decides_before_anything_else_is_read(value: object, code: str, path: str) -> None:
    for checked in (check_text(json.dumps(value)), check_value(value)):
        (one,) = checked.issues
        assert (one.code.value, one.severity, one.path) == (code, "error", path)
        assert checked.document is None


def test_a_newer_format_is_refused_as_a_whole() -> None:
    with pytest.raises(FormatNewer):
        check_text('{"schemaVersion": 4, "anything": true}')
    with pytest.raises(FormatNewer):
        check_value({"schemaVersion": 99})


def test_a_recipe_over_the_cap_is_refused_as_a_whole_and_one_at_the_cap_is_read() -> None:
    doc = month()
    doc["description"] = ""
    base = len(text_of(doc).encode())
    doc["description"] = "é" * ((MAX_RECIPE_BYTES - base) // 2)  # two bytes each in UTF-8
    assert len(text_of(doc).encode()) <= MAX_RECIPE_BYTES
    assert check_text(text_of(doc)).issues == ()
    doc["description"] += "xx"
    with pytest.raises(RecipeTooLarge):
        check_text(text_of(doc))
    doc["description"] = "x" * MAX_RECIPE_BYTES
    with pytest.raises(RecipeTooLarge):
        check_value(doc)


def test_a_part_or_a_document_nested_past_the_limit_stops_at_stage_1() -> None:
    doc = month()
    deep: dict[str, object] = {}
    node = deep
    for _ in range(MAX_DEPTH):
        child: dict[str, object] = {}
        node["x"] = child
        node = child
    doc["widgets"][0]["steps"][0] = {"id": "main", "kind": "fn", "fn": "x", "args": deep}
    (one,) = check_value(doc).issues
    assert (one.code.value, one.path) == ("BAD_VALUE", "/widgets/0")  # S2524: that card alone
    doc["title"] = deep
    (one,) = check_value(doc).issues
    assert (one.code.value, one.path) == ("BAD_VALUE", "")


def test_issues_carry_line_and_column_for_text_and_none_for_a_value() -> None:
    doc = month()
    doc["widgets"][0]["steps"][0]["inputs"] = ["gone"]
    text = text_of(doc)
    (one,) = check_text(text).issues
    assert one.line is not None
    assert one.column is not None
    assert text.splitlines()[one.line - 1][one.column - 1 :].startswith('"gone"')
    (same,) = check_value(doc).issues
    assert (same.path, same.line, same.column) == (one.path, None, None)


def test_an_issue_names_its_widget_by_title_and_its_step_by_id() -> None:
    doc = month()
    doc["widgets"][0]["steps"][0]["engine"] = "sqlite"
    (one,) = check_text(text_of(doc)).issues
    assert (one.widget, one.step) == ("Total Income", "main")


def test_issues_come_errors_first_then_warnings_then_notes_each_in_file_order() -> None:
    doc = month()
    table: dict[str, Any] = {"type": "table", "columns": []}
    doc["widgets"].append({"id": "b", "title": "B", "visualization": table, "output": "x"})  # no area
    doc["widgets"].append({"id": "c", "title": "C", "area": "1 / 1 / 2 / 3", "visualization": table, "output": "y"})
    doc["zz"] = 1
    issues = check_text(text_of(doc)).issues
    assert [(i.severity, i.path) for i in issues] == [
        ("error", "/widgets/1/output"),
        ("error", "/widgets/2/output"),
        ("error", "/zz"),
        ("warning", "/widgets/0/area"),
        ("warning", "/widgets/2/area"),
        ("note", "/widgets/1"),
    ]


def test_the_document_comes_back_when_its_shape_is_right_even_with_reference_errors() -> None:
    doc = month()
    doc["widgets"][0]["output"] = "gone"
    checked = check_text(text_of(doc))
    assert [i.code.value for i in checked.issues] == ["UNKNOWN_REF"]
    assert checked.document == doc
    doc["oops"] = 1
    assert check_text(text_of(doc)).document is None


def test_V1_F6_a_number_too_large_for_a_float_is_an_issue_never_infinity() -> None:
    text = text_of(month()).replace('"columns": 12', '"columns": 12, "x": 1e400')
    (one,) = check_text(text).issues
    assert (one.code.value, dict(one.args)["reason"]) == ("JSON_SYNTAX", "it holds a number too large to read")


def test_V1_F5_a_lone_surrogate_in_the_text_is_an_issue_at_its_place() -> None:
    text = '{\n  "schemaVersion": 3,\n  "title": "a\ud800"\n}'
    (one,) = check_text(text).issues
    assert (one.code.value, one.line, one.column) == ("BAD_VALUE", 3, 14)
    escaped = '{"schemaVersion": 3, "title": "a\\ud800"}'  # the JSON escape decodes to the same character
    (two,) = check_text(escaped).issues
    assert (two.code.value, two.path) == ("BAD_VALUE", "/title")


CHILD = """
import sys, time
from app.recipes.usecases.check import check_text
text = sys.stdin.buffer.read().decode("utf-8")  # as `run_child` sends it
start = time.perf_counter()
check_text(text)
print(time.perf_counter() - start)
"""


def _seconds(text: str, limit: float) -> tuple[float, float]:
    """How long `check_text(text)` takes in a child process (timed inside it, so the interpreter's start is not
    counted), and the child's whole time; a child stopped at `limit` seconds counts as forever."""
    start = time.perf_counter()
    try:
        out = run_child(CHILD, text, timeout=limit)
    except subprocess.TimeoutExpired:
        return float("inf"), float("inf")
    return float(out.strip()), time.perf_counter() - start


LOCALE_PARENT = """
import json, locale, sys
from tests.recipes import test_parse
from tests.recipes.support import month, text_of
text = text_of(month())
spent, peak, total = test_parse._measured(text, "time")
alone, _ = test_parse._seconds(text, 600)
print(json.dumps([locale.getencoding(), "\\u2191" in text, total, alone]))
"""


def test_S2506_a_timing_child_gets_every_character_under_a_code_page_locale() -> None:
    """The timing children get the recipe's text whatever the locale's encoding (S2506): on Windows (cp1252) the text
    layer could not encode Month Summary's icon, U+2191, its writer thread died, and the child waited on its stdin
    until its limit, so five shapes read as "forever". The parent here runs under an ASCII locale (POSIX; Windows'
    own code page there), so a harness that sends text through the locale fails on every system."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LC_", "PYTHONIOENCODING"))}
    env |= {"LANG": "C", "LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0"}
    done = subprocess.run(  # noqa: S603 - this interpreter and a fixed script
        [sys.executable, "-c", LOCALE_PARENT],
        capture_output=True,
        timeout=1200,  # a hang's guard only: the outcome is what the child read
        check=False,
        cwd=BACKEND,
        env=env,
    )
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")[-4000:]
    encoding, holds_the_arrow, total, alone = json.loads(done.stdout)
    assert encoding.lower().replace("-", "") != "utf8"  # the parent's text layer could not carry the arrow
    assert holds_the_arrow
    assert total == check_text(text_of(month())).total
    assert alone != float("inf")


def _braces(n: int) -> str:
    return '{"schemaVersion": 3, "title": "' + "{" * n + '"}'


def _open_tokens(n: int) -> str:
    head = '{"schemaVersion": 3, "id": "x", "title": "t", "layout": {"columns": 1}, "widgets": [{"id": "w", "title": "'
    return head + "{{" * (n // 2) + '", "visualization": {"type": "kpi"}, "output": "o"}]}'


def _long_key(n: int) -> str:
    return '{"schemaVersion": 3, "' + "k" * n + '": 1}'


def _filled(put: Callable[[dict[str, Any], str], None], head: str, unit: str, n: int) -> str:
    """`month()` with one text, put by `put`, of `head` and as many `unit`s as keep the recipe within `n` bytes."""
    doc = month()
    put(doc, head)
    room = n - len(text_of(doc).encode()) - 64
    doc = month()
    put(doc, head + unit * (room // (len(json.dumps(unit, ensure_ascii=False).encode()) - 2)))
    return text_of(doc)


def _icon(doc: dict[str, Any], text: str) -> None:
    doc["widgets"][0]["visualization"]["iconColor"] = text


def _option_colour(doc: dict[str, Any], text: str) -> None:
    doc["widgets"][0]["visualization"] = {"type": "chart", "chartType": "bar", "options": {"color": [text]}}


def _title(doc: dict[str, Any], text: str) -> None:
    doc["widgets"][0]["title"] = text


def _near_theme_token(n: int) -> str:
    """S2503 V1: a lazy theme name before optional spaces took about 328 s here."""
    return _filled(_icon, "{{theme.a", " ", n)


def _near_theme_token_in_options(n: int) -> str:
    return _filled(_option_colour, "{{theme.a", " \t", n)


def _long_colour_number(n: int) -> str:
    return _filled(_icon, "rgb(1,", "1", n)


def _spaced_colour(n: int) -> str:
    return _filled(_option_colour, "rgb(1,", " ", n)


def _references(n: int) -> str:
    return _filled(_title, "", "&a", n)


def _numeric_references(n: int) -> str:
    return _filled(_title, "", "&#1", n)


def _tags(n: int) -> str:
    return _filled(_title, "", "a<", n)


@pytest.mark.parametrize(
    "hostile",
    [
        _braces,
        _open_tokens,
        _long_key,
        _near_theme_token,
        _near_theme_token_in_options,
        _long_colour_number,
        _spaced_colour,
        _references,
        _numeric_references,
        _tags,
    ],
    ids=[
        "braces in a title",
        "open tokens in a widget title",
        "a long unknown key",
        "a near theme token in a colour setting",
        "a near theme token in an option's colour",
        "a colour function's long number",
        "a colour function's spaces",
        "many ampersands in a title",
        "many numeric references unfinished",
        "many < in a title",
    ],
)
def test_V1_F1_a_hostile_text_at_the_cap_takes_about_as_long_as_a_plain_one(hostile: Callable[[int], str]) -> None:
    """Linear scans (V1-F1): a text at the size cap built to make a scan quadratic takes at most 20 times as long as a
    plain text of the same size (a lazy token scan took about 12 minutes there). Relative, never a fixed budget: both
    are timed inside their child, so an interpreter slow to start under load decides nothing."""
    n = MAX_RECIPE_BYTES - 200
    plain = '{"schemaVersion": 3, "description": "' + "a" * n + '"}'
    base, wall = _seconds(plain, 600)
    base = max(base, 0.01)
    text = hostile(n)
    assert len(text.encode()) <= MAX_RECIPE_BYTES
    # the child is stopped well past the bound: its start under load (the plain child's whole time, three times over)
    # never decides the outcome; the check's own time does (S2500 fix round 2: no flake under load)
    limit = 3 * wall + 21 * base
    spent, _ = _seconds(text, limit)
    # the report says which it was: a child stopped at its limit (a hang, or a harness that never sent the text, as in
    # S2506), or a check that ran but slowly
    said = f"stopped at its limit of {limit:.2f} s" if spent == float("inf") else f"took {spent:.3f} s"
    assert spent <= 20 * base, f"the hostile child {said}; the plain one took {base:.3f} s (whole child {wall:.3f} s)"


MEASURED = """
import json, sys, time, tracemalloc
from app.recipes.usecases.check import check_text
text = sys.stdin.buffer.read().decode("utf-8")  # as `run_child` sends it
if sys.argv[1] == "memory":
    tracemalloc.start()
start = time.perf_counter()
checked = check_text(text)
spent = time.perf_counter() - start
print(json.dumps([spent, tracemalloc.get_traced_memory()[1], checked.total]))
"""


def _measured(text: str, what: str) -> tuple[float, int, int]:
    """`check_text(text)` in a child: its seconds (`what` "time") or its peak of traced memory in bytes ("memory",
    tracemalloc on, so its time is not compared), and the issues' total."""
    spent, peak, total = json.loads(run_child(MEASURED, text, what, timeout=600))
    return float(spent), int(peak), int(total)


def _cells(key: str, widgets: int, *, encode: bool = False) -> str:
    """Charts whose 200 series each hold 200 empty objects under `key` (and, with `encode`, three more lists of 200
    under `encode`), as compact JSON: about 490 KB, near the size cap."""
    doc = month()
    first = doc["widgets"][0]
    charts: list[dict[str, Any]] = []
    for i in range(widgets):
        series: dict[str, Any] = {key: [{} for _ in range(200)]}
        if encode:
            series["encode"] = {name: [{} for _ in range(200)] for name in ("x", "y", "value")}
        widget = json.loads(json.dumps(first))
        widget["id"] = f"w{i}"
        widget["visualization"] = {"type": "chart", "chartType": "bar", "options": {"series": [series] * 200}}
        charts.append(widget)
    doc["widgets"] = charts
    return json.dumps(doc, separators=(",", ":"))


PLAIN_CHARTS = _cells("levels", 4)
"""The plain recipe the error-dense ones are measured against: the same bytes and the same objects, each an empty
`levels` entry, which is a level with no settings, so it has no issue."""
DENSE = {
    "four charts of 200 series, each 200 empty sizes": _cells("radius", 4),
    "one chart of 200 series, each 200 empty sizes and 600 empty texts": _cells("radius", 1, encode=True),
}
"""Error-dense options (S2503 red team run 2, R2-1): each `{}` of a `radius` is three of pydantic's errors (a size is
a number or a text, a list of them), each of `encode` one; 160,804 and 160,800 issues."""


@pytest.mark.parametrize("dense", list(DENSE.values()), ids=list(DENSE))
def test_R2_1_error_dense_options_at_the_cap_take_about_as_long_as_a_plain_recipe(dense: str) -> None:
    """Every one of pydantic's errors is placed once, by a walk that finds each type's step once and resumes where
    the last error's walk left the same parts, and a repeat of an issue is never built (S2503 R2-1: 12 to 15 s at
    9107fe87, 30 times the plain recipe). `issues_total` stays exact (BL-2503 is the owner's)."""
    assert len(dense.encode()) <= MAX_RECIPE_BYTES
    base, _, plain_total = _measured(PLAIN_CHARTS, "time")
    spent, _, total = _measured(dense, "time")
    assert plain_total == 4  # the four charts overlap: AREA_OVERLAP warnings, nothing else
    assert total > 160_000
    assert spent <= 10 * max(base, 0.01)


@pytest.mark.parametrize("dense", list(DENSE.values()), ids=list(DENSE))
def test_R2_1_error_dense_options_at_the_cap_hold_about_as_much_memory_as_a_plain_recipe(dense: str) -> None:
    """A chart's options, each series, level, `dataZoom` and `graphic` are read apart (`app.recipes.format.apart`), so
    pydantic's errors are held for one of them at a time, never for a whole widget (S2503 R2-1: 376 MiB at 9107fe87;
    traced, the errors' own objects, 9 times the plain recipe). Traced memory counts Python's objects only; pydantic's
    own copy of each error grows with the same count."""
    _, base, _ = _measured(PLAIN_CHARTS, "memory")
    _, peak, total = _measured(dense, "memory")
    assert total > 160_000
    assert peak <= 2 * base


def test_R2_1_the_parts_read_apart_are_found_by_a_walk_holding_one_place() -> None:
    """The walk that finds a chart's options in its widget carries one live place, never a copy per value (as V3-F2's
    walks): a widget whose step holds 100,000 values 56 levels down beside its chart."""
    doc = month()
    widget = doc["widgets"][0]
    widget["steps"].append({"id": "f", "kind": "fn", "fn": "f", "inputs": ["main"], "args": {"a": _deep_flat(100_000)}})
    widget["visualization"] = {"type": "chart", "chartType": "bar", "options": {"series": [{"type": "bar"}]}}
    held: list[Apart] = [Apart(widget["visualization"]["options"], ChartOptions, entries=False)]
    tracemalloc.start()
    try:
        found = shape._places(widget, held)  # pyright: ignore[reportPrivateUsage] - the walk under test
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert [place for place, _ in found] == [("visualization", "options")]
    assert peak < 2_000_000


def test_V1_F5_a_lone_surrogate_in_a_key_is_an_issue_at_the_object_holding_it() -> None:
    doc = changed("/widgets/0/visualization", "k\udfff", 1)  # its value carries no text: only the key is at fault
    (one,) = check_value(doc).issues
    assert (one.code.value, one.path, one.widget) == ("BAD_VALUE", "/widgets/0/visualization", None)
    (two,) = check_text('{"schemaVersion": 3, "x": {"k\\udfff": 1}}').issues
    assert (two.code.value, two.path) == ("BAD_VALUE", "/x")


def test_RT_L3_a_whole_number_past_pythons_digit_limit_is_too_large_not_too_deep() -> None:
    text = text_of(month()).replace('"columns": 12', '"columns": ' + "1" * 5000)
    (one,) = check_text(text).issues
    assert (one.code.value, dict(one.args)["reason"]) == ("JSON_SYNTAX", "it holds a number too large to read")


def test_V2_F1_a_key_of_over_4300_ascii_digits_is_an_unknown_key_never_internal() -> None:
    for at in ("", "/layout", "/widgets/0", "/widgets/0/steps/0"):
        doc = changed(at, "9" * 5000, 1)
        for checked in (check_text(text_of(doc)), check_value(doc)):
            (one,) = checked.issues
            assert (one.code.value, one.path) == ("UNKNOWN_KEY", at + "/" + "9" * 63 + "…")


def test_V2_errors_come_first_when_the_list_is_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    """With at most 200 widgets (B.1's count limits) no dashboard has over 1,000 warnings and notes, so the cap is
    lowered here to show its order: an error last in the file is listed before 199 notes."""
    monkeypatch.setattr(check, "MAX_ISSUES", 50)
    doc = month()
    doc["steps"] = [{"id": "shared", "kind": "sql", "sql": "SELECT 1"}]
    hidden = [
        {"id": f"h{i}", "title": f"H{i}", "visualization": {"type": "kpi"}, "output": "shared"} for i in range(198)
    ]
    bad = {"id": "bad", "title": "Bad", "area": "0 / 1 / 2 / 2", "visualization": {"type": "kpi"}, "output": "shared"}
    doc["widgets"] = [doc["widgets"][0], *hidden, bad]
    checked = check_text(text_of(doc))
    assert checked.total == 199
    assert len(checked.issues) == 50
    first = checked.issues[0]
    assert (first.severity, first.code.value, first.path) == ("error", "BAD_VALUE", "/widgets/199/area")
    assert first.line is not None  # placed in the text, as every listed issue is


def test_RT_H2_echoed_texts_are_cut_and_repeated_issues_collapse() -> None:
    doc = month()
    doc["widgets"][0]["title"] = "T" * 500 + "{{x}}" * 50
    doc["widgets"][0]["steps"][0]["inputs"] = ["n" * 500]
    issues = check_text(text_of(doc)).issues
    assert [i.code.value for i in issues] == ["BAD_VALUE", "UNKNOWN_REF"]  # 50 identical token issues: one
    for one in issues:
        assert one.widget is not None
        assert len(one.widget) == MAX_ECHO
        assert one.widget.endswith("…")
    assert dict(issues[1].args)["name"] == "n" * (MAX_ECHO - 1) + "…"


def test_V2_L2_a_steps_key_named_as_a_union_branch_is_placed_on_the_step() -> None:
    doc = changed("/widgets/0/steps/0", "sql step", 1)
    (one,) = check_value(doc).issues
    assert (one.code.value, one.path) == ("UNKNOWN_KEY", "/widgets/0/steps/0/sql step")


def test_the_depth_rules_words_name_the_depth() -> None:
    assert f" {MAX_DEPTH} " in DEPTH_RULE


def test_RT_H1_a_document_nested_past_the_limit_is_told_by_the_depth_rule() -> None:
    deep: dict[str, object] = {}
    node = deep
    for _ in range(3_000):
        child: dict[str, object] = {}
        node["a"] = child
        node = child
    (one,) = check_value({"schemaVersion": 3, "x": deep}).issues
    assert (one.code.value, dict(one.args)) == ("BAD_VALUE", {"rule": DEPTH_RULE})


def test_RT_H2_the_listed_issues_stop_at_their_byte_budget() -> None:
    doc = month()
    node: dict[str, object] = {}
    args: dict[str, object] = {"a": node}
    for i in range(55):  # each issue's place: 57 parts of 64 characters, about 3.7 KB
        child: dict[str, object] = {}
        node[f"{i}" + "k" * 100] = child
        node = child
    for k in range(10):  # lists of 200, a list's limit (S2502)
        node[f"v{k}"] = [f"{{{{params.p{k}x{i}}}}}" for i in range(200)]
    doc["widgets"][0]["steps"] = [{"id": "s", "kind": "fn", "fn": "f", "args": args}]
    checked = check_value(doc)
    assert checked.total == 2_001  # and "f" is no function (S2502)
    assert 50 < len(checked.issues) < MAX_ISSUES
    assert MAX_ISSUE_BYTES - 8_000 < sent_bytes(checked) <= MAX_ISSUE_BYTES  # the budget is spent, never passed


@pytest.mark.parametrize("char", ["\x01", '"', "\U0001f600"], ids=["control", "quote", "emoji"])
def test_V3_F4_the_listed_issues_are_at_most_256_KiB_as_sent(char: str) -> None:
    """Counted in the bytes the answer writes (JSON escapes, UTF-8), never in characters: a control character is
    written as six bytes, an emoji as four."""
    doc = month()
    node: dict[str, object] = {}
    args: dict[str, object] = {"a": node}
    for i in range(54):
        child: dict[str, object] = {}
        node[char * 62 + f"{i:02d}"] = child
        node = child
    for k in range(15):  # lists of 200, a list's limit (S2502)
        node[f"v{k}"] = [f"{{{{params.p{k}x{i}}}}}" for i in range(200)]
    doc["widgets"][0]["title"] = char * 200
    doc["widgets"][0]["steps"] = [{"id": "s", "kind": "fn", "fn": "f", "args": args}]
    for checked in (check_text(json.dumps(doc, separators=(",", ":"))), check_value(doc)):
        assert checked.total == 3_001  # and "f" is no function (S2502)
        assert 0 < len(checked.issues) < MAX_ISSUES
        assert MAX_ISSUE_BYTES - 40_000 < sent_bytes(checked) <= MAX_ISSUE_BYTES


def _options_doc(keys: list[str]) -> dict[str, Any]:
    """`month()` with parameters of 200 options each, the option `j` of parameter `p` holding the unknown key
    `keys[p * 200 + j]`: one `UNKNOWN_KEY` issue a key, sized by the key's length."""
    doc = month()
    params: list[dict[str, Any]] = []
    for p in range(len(keys) // 200):
        options = [{"value": 1, "label": "l", keys[p * 200 + j]: 0} for j in range(200)]
        params.append({"name": f"q{p}", "type": "select", "options": options})
    doc["params"] = [*doc["params"], *params]
    return doc


def _issue_sizes(keys: list[str]) -> list[int]:
    """Each issue's own bytes as sent, measured 200 at a time (the other parameters' keys kept short)."""
    out: list[int] = []
    for p in range(len(keys) // 200):
        trial = [k if p * 200 <= n < (p + 1) * 200 else f"{n:x}" for n, k in enumerate(keys)]
        issues = check_value(_options_doc(trial)).issues
        assert len(issues) == len(keys)
        out += [sent_bytes(Checked((one,), None, 1)) - 2 for one in issues[p * 200 : (p + 1) * 200]]
    return out


def _grown(key: str, more: int) -> str:
    """`key` grown by `more` bytes of its issue: an "x" adds two (the path and the key), a "/" three ("~1" and "/")."""
    if more <= 0:
        return key
    if more % 2:
        assert more >= 3, more
        return key + "x" * ((more - 3) // 2) + "/"
    return key + "x" * (more // 2)


def test_V4_F3_the_byte_budget_counts_the_commas_between_issues() -> None:
    """1,000 issues of 261 or 262 bytes each: 261,500 bytes without the 999 commas between them, 262,499 with them.
    B.3's 256 KiB (262,144 bytes) holds only when the commas are counted, so fewer than 1,000 are listed (S2500
    verifier round 4, V4-F3: a budget that left the commas out passed every other test)."""
    keys = [f"{i:x}" for i in range(1000)]
    for _ in range(3):
        sizes = _issue_sizes(keys)
        target = [262 if i % 2 else 261 for i in range(1000)]
        keys = [_grown(k, t - s) for k, s, t in zip(keys, sizes, target, strict=True)]
    assert sorted(set(_issue_sizes(keys))) == [261, 262]
    checked = check_value(_options_doc(keys))  # sized without a line and column, as `check_value` lists them
    assert checked.total == MAX_ISSUES
    assert sent_bytes(checked) <= MAX_ISSUE_BYTES
    assert len(checked.issues) < MAX_ISSUES


def test_V3_F3_distinct_issues_are_counted_apart_even_when_their_echoes_are_cut_alike() -> None:
    """B.3: "repeated identical issues (code, place and values) are one": identical in the recipe, not in the cut
    echo. Two different keys or names sharing their first 64 or 120 characters are two mistakes."""
    doc = month()
    doc["a" * 70 + "1"] = 0
    doc["a" * 70 + "2"] = 0
    for checked in (check_text(text_of(doc)), check_value(doc)):
        assert checked.total == 2
        assert [i.code.value for i in checked.issues] == ["UNKNOWN_KEY", "UNKNOWN_KEY"]
    doc = month()
    doc["widgets"][0]["title"] = (
        "{{params." + "p" * 130 + "A}} {{params." + "p" * 130 + "B}} {{params." + "p" * 130 + "A}}"
    )
    for checked in (check_text(text_of(doc)), check_value(doc)):
        assert checked.total == 2  # the repeated A is one; A and B are two


def test_V3_F5_a_long_key_keeps_its_place_in_the_order_and_in_the_text() -> None:
    doc = {"schemaVersion": 3, "b" * 70: 0, "a": 0}
    doc.update({k: v for k, v in month().items() if k != "schemaVersion"})
    text = text_of(doc)
    checked = check_text(text)
    assert [i.path for i in checked.issues] == ["/" + "b" * 63 + "…", "/a"]  # the file's order
    long = checked.issues[0]
    assert (long.line, long.column) == (3, 3)  # at its own key, never at its parent's start
    assert [i.path for i in check_value(doc).issues] == ["/" + "b" * 63 + "…", "/a"]


def test_RT2_L3_a_number_too_large_is_placed_at_the_number() -> None:
    for number in ("1e400", "-1e400", "9" * 5000):
        text = '{\n  "schemaVersion": 3,\n  "s": "1e400 in a text",\n  "x": [1, ' + number + "]\n}"
        (one,) = check_text(text).issues
        assert (one.code.value, one.line, one.column) == ("JSON_SYNTAX", 4, 12)
        assert dict(one.args) == {"line": 4, "column": 12, "reason": "it holds a number too large to read"}


def test_RT2_H2_issues_beyond_the_listed_ones_are_counted_never_kept() -> None:
    """Every stage hands its issues to the listing as found; it keeps at most twice the listed number at any time."""
    listing = check._Listing({})  # pyright: ignore[reportPrivateUsage] - the bound under test
    held = 0
    for n in range(10_000):
        listing.add(issue(Code.BAD_VALUE, ("x", n), rule="r"))
        held = max(held, len(listing.kept))
    assert listing.total == 10_000
    assert held < 2 * MAX_ISSUES
    assert [one.at for one in listing.first()] == [("x", n) for n in range(MAX_ISSUES)]


class _CountedKeys(dict[str, object]):
    """An object that counts how often its keys are walked."""

    walks = 0

    @override
    def __iter__(self) -> Iterator[str]:
        self.walks += 1
        return super().__iter__()


def test_V4_F1_an_objects_key_order_is_found_once_for_all_its_issues() -> None:
    """The issues' order reads each object's key order once, never once per issue placed in it: 32,000 issues in one
    `fn` step's `args` took 34 s with an order found per issue against 0.16 s (S2500 verifier round 4, V4-F1; the cost
    bound of `test_bounds.py` alone did not tell them apart)."""
    wide = _CountedKeys({f"k{i:x}": 0 for i in range(1_000)})
    order = check._Order({"a": wide})  # pyright: ignore[reportPrivateUsage] - the order under test
    assert [order.of(("a", f"k{i:x}")) for i in range(1_000)] == [(0, i) for i in range(1_000)]
    assert wide.walks == 1


def _deep_flat(n: int) -> object:
    value: object = ["a"] * n
    for _ in range(54):
        value = [value]
    return value


def test_V3_F2_the_walks_hold_one_place_not_one_per_value() -> None:
    """The surrogate walk and stage 3's walk of a step's `args` hold one place at a time, never a copy per value
    (at d7e0ea30 each pushed every sibling with its own copy of a 56-part place: 72 MB here, now under 0.1 MB)."""
    doc = month()
    doc["widgets"][0]["steps"].append({"id": "f", "kind": "fn", "fn": "f", "inputs": ["main"], "args": {}})
    doc["widgets"][0]["steps"][1]["args"]["a"] = _deep_flat(100_000)
    found: list[object] = []
    tracemalloc.start()
    try:
        assert check._surrogate_at(doc) is None  # pyright: ignore[reportPrivateUsage] - the walk under test
        walked = tracemalloc.get_traced_memory()[1]
        tracemalloc.reset_peak()
        references(doc, found.append, theme_tokens=frozenset({"series.income"}), colour_places=frozenset())
        staged = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert found == []
    assert walked < 2_000_000
    assert staged < 2_000_000
