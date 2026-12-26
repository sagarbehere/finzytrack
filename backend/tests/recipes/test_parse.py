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
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from app.recipes.core.issues import MAX_ECHO
from app.recipes.usecases.check import (
    DEPTH_RULE,
    MAX_DEPTH,
    MAX_ISSUE_BYTES,
    MAX_ISSUES,
    MAX_RECIPE_BYTES,
    FormatNewer,
    RecipeTooLarge,
    check_text,
    check_value,
)
from tests.recipes.support import changed, month, text_of

pytestmark = pytest.mark.cap("CAP-DASH-VALIDATION")


def test_json_that_does_not_parse_says_where() -> None:
    text = '{\n  "schemaVersion": 3,\n  "id": "x"\n  "title": "y"\n}'
    checked = check_text(text)
    (one,) = checked.issues
    assert (one.code.value, one.severity, one.line, one.column) == ("JSON_SYNTAX", "error", 4, 3)
    assert one.args["line"] == 4
    assert one.args["column"] == 3
    assert checked.document is None


@pytest.mark.parametrize("text", ["", "{", '{"a": NaN}', '{"a": Infinity}', "[" * 100_000])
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


def test_a_document_nested_past_the_limit_stops_at_stage_1() -> None:
    doc = month()
    deep: dict[str, object] = {}
    node = deep
    for _ in range(MAX_DEPTH):
        child: dict[str, object] = {}
        node["x"] = child
        node = child
    doc["widgets"][0]["steps"][0] = {"id": "main", "kind": "fn", "fn": "x", "args": deep}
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
    doc["widgets"].append({"id": "b", "title": "B", "visualization": {"type": "table"}, "output": "x"})  # no area
    doc["widgets"].append(
        {"id": "c", "title": "C", "area": "1 / 1 / 2 / 3", "visualization": {"type": "table"}, "output": "y"}
    )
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
text = sys.stdin.read()
start = time.perf_counter()
check_text(text)
print(time.perf_counter() - start)
"""


def _seconds(text: str, limit: float) -> tuple[float, float]:
    """How long `check_text(text)` takes in a child process (timed inside it, so the interpreter's start is not
    counted), and the child's whole time; a child stopped at `limit` seconds counts as forever."""
    start = time.perf_counter()
    try:
        done = subprocess.run(  # noqa: S603 - this interpreter and a fixed script
            [sys.executable, "-c", CHILD],
            input=text,
            capture_output=True,
            text=True,
            timeout=limit,
            check=True,
            cwd=Path(__file__).resolve().parents[2],
        )
    except subprocess.TimeoutExpired:
        return float("inf"), float("inf")
    return float(done.stdout.strip()), time.perf_counter() - start


def _braces(n: int) -> str:
    return '{"schemaVersion": 3, "title": "' + "{" * n + '"}'


def _open_tokens(n: int) -> str:
    head = '{"schemaVersion": 3, "id": "x", "title": "t", "layout": {"columns": 1}, "widgets": [{"id": "w", "title": "'
    return head + "{{" * (n // 2) + '", "visualization": {"type": "kpi"}, "output": "o"}]}'


def _long_key(n: int) -> str:
    return '{"schemaVersion": 3, "' + "k" * n + '": 1}'


@pytest.mark.parametrize(
    "hostile",
    [_braces, _open_tokens, _long_key],
    ids=["braces in a title", "open tokens in a widget title", "a long unknown key"],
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
    spent, _ = _seconds(text, 3 * wall + 21 * base)
    assert spent <= 20 * base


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


def test_V2_errors_come_first_when_the_list_is_capped() -> None:
    doc = month()
    doc["steps"] = [{"id": "shared", "kind": "sql", "sql": "SELECT 1"}]
    hidden = [
        {"id": f"h{i}", "title": f"H{i}", "visualization": {"type": "kpi"}, "output": "shared"} for i in range(1100)
    ]
    bad = {"id": "bad", "title": "Bad", "area": "0 / 1 / 2 / 2", "visualization": {"type": "kpi"}, "output": "shared"}
    doc["widgets"] = [doc["widgets"][0], *hidden, bad]
    checked = check_text(text_of(doc))
    assert checked.total == 1101
    assert len(checked.issues) == MAX_ISSUES
    first = checked.issues[0]
    assert (first.severity, first.code.value, first.path) == ("error", "BAD_VALUE", "/widgets/1101/area")
    assert first.line is not None  # placed in the text, as every listed issue is


def test_RT_H2_echoed_texts_are_cut_and_repeated_issues_collapse() -> None:
    doc = month()
    doc["widgets"][0]["title"] = "T" * 500 + "{{x}}" * 2000
    doc["widgets"][0]["steps"][0]["inputs"] = ["n" * 500]
    issues = check_text(text_of(doc)).issues
    assert [i.code.value for i in issues] == ["BAD_VALUE", "UNKNOWN_REF"]  # 2,000 identical token issues: one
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
    node["v"] = [f"{{{{params.p{i}}}}}" for i in range(2_000)]
    doc["widgets"][0]["steps"] = [{"id": "s", "kind": "fn", "fn": "f", "args": args}]
    checked = check_value(doc)
    assert checked.total == 2_000
    assert 50 < len(checked.issues) < MAX_ISSUES
    listed = sum(len(i.path) + len(i.template) + sum(len(str(v)) for v in i.args.values()) for i in checked.issues)
    assert listed <= MAX_ISSUE_BYTES
