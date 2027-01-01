"""A limit named in the dashboards' own words is the limit the code has (S2535, the broad review's BR-45).

Must not pass: a message with a limit's number that the code no longer has. The words of `platform/errors` cannot read
the slice's constants, so each number there is held here; every number a message names must be in the table."""

from __future__ import annotations

import re

import pytest

from app.platform.errors import ErrorCode
from app.platform.errors.registry import spec_for
from app.recipes import operations, run_operation
from app.recipes.agent_answer import AgentLimits
from app.recipes.core.issues import specs
from app.recipes.format.theme import MIN_CONTRAST
from app.recipes.usecases import themes
from app.recipes.usecases.check import DEPTH_RULE, MAX_DEPTH, MAX_RECIPE_BYTES
from app.recipes.usecases.store import MAX_FILES, MAX_ID, not_shown_words, why_unreadable

pytestmark = pytest.mark.cap("CAP-DASH-VALIDATION")

NUMBER = re.compile(r"\d[\d,.]*\d|\d|\b(?:two|three|four|five|ten|twenty|sixty)\b")
OWN = {op_code for op in (*operations.OPERATIONS, *run_operation.OPERATIONS) for op_code in op.errors}
ADVICE = {ErrorCode.RECIPE_TOO_LARGE: ["two"]}
"""Not a limit: "splitting it into two dashboards"."""
LIMITS = {ErrorCode.TOO_MANY_DASHBOARDS: [str(MAX_FILES)], ErrorCode.TOO_MANY_THEMES: [str(MAX_FILES)]}


def test_each_number_of_the_dashboards_errors_is_a_limit_the_code_has() -> None:
    said: dict[str, list[str]] = {}
    for code in OWN:
        spec = spec_for(code)
        assert spec is not None
        if numbers := NUMBER.findall(f"{spec.message} {spec.next_step}"):
            said[code] = numbers
    assert said == {**ADVICE, **LIMITS}


def test_each_number_of_an_issues_words_is_known() -> None:
    said = {one.code.value: found for one in specs() if (found := NUMBER.findall(f"{one.template} {one.next_step}"))}
    versions = {"FORMAT_TOO_OLD": ["0.1", "0.2", "0.3"], "FORMAT_NOT_YET_READ": ["0.2", "0.3"], "DEPRECATED": ["0.4"]}
    advice = {"TOO_MANY": ["two", "two", "two"], "LOW_CONTRAST": ["1", f"{MIN_CONTRAST:.0f}", "1"]}
    assert said == {**versions, **advice}


def test_the_words_of_a_file_not_shown_and_of_the_depth_name_their_limits() -> None:
    assert f" {MAX_RECIPE_BYTES / 1024:g} KiB" in why_unreadable("too_large")
    assert f" {themes.MAX_THEME_BYTES / 1024:g} KiB" in themes.TOO_LARGE
    assert f" {MAX_ID} characters" in not_shown_words("ID_TOO_LONG")[0]
    assert f" {MAX_DEPTH} levels" in DEPTH_RULE


def test_the_runs_tool_words_name_the_rows_an_ai_app_gets() -> None:
    assert f"at most {AgentLimits().rows} rows" in run_operation.RUN.summary
