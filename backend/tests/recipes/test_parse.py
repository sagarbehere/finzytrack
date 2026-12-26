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

import pytest

from app.recipes.usecases.check import (
    MAX_DEPTH,
    MAX_RECIPE_BYTES,
    FormatNewer,
    RecipeTooLarge,
    check_text,
    check_value,
)
from tests.recipes.support import month, text_of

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
