"""Stage 6's SQL and BQL part in the checker (B-core B.3 stage 6, B.5; [RR-F1]; S2504, BC5b).

Spec: B.3 stage 6: "SQL prepared under the QueryRunner's authorizer, against the build's schema-only database (B.2,
[RR-F1]), without running (one statement, no PRAGMA or ATTACH, a `steps.<id>` read only if listed in `inputs`); BQL
statement allowlist"; codes `SQL_REFUSED`, `SQL_ERROR`, `BQL_REFUSED`. B.5: "BQL: SELECT, BALANCES, JOURNAL and PRINT
only". BL-2507 as settled (option (a)): SQL that reads another step is checked when it runs (`SQL_UNCHECKED`, a note).
B.15a F1: "with no workspace mirror open, … stage 6 prepares SQL against the schema-only database". Each refusal sits
beside what must pass (EP-29).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.mirror import files, query
from app.recipes.usecases.check import check_text, check_value
from tests.recipes.support import both, found, month, text_of

pytestmark = [pytest.mark.cap("CAP-DASH-VALIDATION"), pytest.mark.inv("INV-09")]

SQL_AT = "/widgets/0/steps/0/sql"
TOO_COSTLY = "checking it needs more time or memory than a check may use"


def with_sql(sql: str, **step: Any) -> dict[str, Any]:
    doc = month()
    doc["widgets"][0]["steps"][0]["sql"] = sql
    doc["widgets"][0]["steps"][0].update(step)
    return doc


def sql_issues(doc: dict[str, Any]) -> list[tuple[str, str, dict[str, object]]]:
    return [
        (one.code.value, one.path, dict(one.args))
        for one in check_text(text_of(doc)).issues
        if one.code.value.startswith(("SQL_", "BQL_"))
    ]


def test_b1s_example_has_no_sql_issue() -> None:
    assert sql_issues(month()) == []


@pytest.mark.parametrize(
    ("sql", "what"),
    [
        ("PRAGMA table_info(m_postings)", "PRAGMA"),
        ("ATTACH DATABASE ':memory:' AS x", "ATTACH"),
        ("SELECT 1; SELECT 2", "a second statement"),
        ("SELECT load_extension('x')", "the function load_extension"),
        ("DELETE FROM m_meta", "changing the database"),
        ("VACUUM", "it is not a SELECT"),
    ],
)
def test_a_refused_statement_is_sql_refused_at_its_text(sql: str, what: str) -> None:
    assert sql_issues(with_sql(sql)) == [("SQL_REFUSED", SQL_AT, {"what": what})]


def test_a_mistake_is_sql_error_with_sqlites_words() -> None:
    assert sql_issues(with_sql("SELECT nope FROM postings")) == [
        ("SQL_ERROR", SQL_AT, {"reason": "no such column: nope"})
    ]
    assert sql_issues(with_sql("SELECT * FROM postingz")) == [
        ("SQL_ERROR", SQL_AT, {"reason": "no such table: postingz"})
    ]


def test_an_issue_names_its_widget_and_step_and_is_an_error() -> None:
    (one,) = [i for i in check_text(text_of(with_sql("PRAGMA x"))).issues if i.code.value == "SQL_REFUSED"]
    assert (one.severity, one.widget, one.step) == ("error", "Total Income", "main")


def test_sql_over_a_listed_step_is_a_note_never_an_error() -> None:
    doc = month()
    steps = doc["widgets"][0]["steps"]
    steps.append({"id": "share", "kind": "sql", "inputs": ["main"], "sql": 'SELECT currency FROM steps."main"'})
    doc["widgets"][0]["output"] = "share"
    issues = [(i.severity, i.code.value, i.path, dict(i.args)) for i in check_text(text_of(doc)).issues]
    assert issues == [("note", "SQL_UNCHECKED", "/widgets/0/steps/1/sql", {"why": "it reads another step"})]


def test_a_step_read_not_in_inputs_is_refused() -> None:
    doc = month()
    steps = doc["widgets"][0]["steps"]
    steps.append({"id": "share", "kind": "sql", "inputs": ["main"], "sql": "SELECT * FROM steps.other"})
    doc["widgets"][0]["output"] = "share"
    assert sql_issues(doc) == [
        ("SQL_REFUSED", "/widgets/0/steps/1/sql", {"what": "reading steps.other, which is not in its inputs"})
    ]


def test_a_shared_steps_sql_is_checked_too() -> None:
    doc = month()
    doc["steps"] = [{"id": "base", "kind": "sql", "sql": "PRAGMA x"}]
    assert ("SQL_REFUSED", "/steps/0/sql", {"what": "PRAGMA"}) in sql_issues(doc)


def test_only_the_key_the_steps_kind_names_is_code() -> None:
    """A `ledger` step's stray `sql` key is stage 2's unknown key, never prepared (the scan's rule, S2503 R2-F3)."""
    doc = month()
    doc["widgets"][0]["steps"][0] = {"id": "main", "kind": "bql", "bql": "SELECT account", "sql": "PRAGMA x"}
    assert sql_issues(doc) == []


def test_text_and_value_give_the_same_issues() -> None:
    doc = with_sql("PRAGMA x")
    as_text, as_value = both(doc)
    assert [(i.code, i.at, dict(i.args)) for i in as_text.issues] == [
        (i.code, i.at, dict(i.args)) for i in as_value.issues
    ]


def test_a_long_refusal_keeps_its_end() -> None:
    """I3: the end of a refusal says why ("which is not in its inputs"); a long name is cut in the middle."""
    doc = month()
    steps = doc["widgets"][0]["steps"]
    sql = f'SELECT * FROM steps."{"q" * 5000}"'  # noqa: S608 (a test's text, never run)
    steps.append({"id": "share", "kind": "sql", "inputs": ["main"], "sql": sql})
    doc["widgets"][0]["output"] = "share"
    ((_, _, args),) = sql_issues(doc)
    what = str(args["what"])
    assert len(what) <= 120
    assert what.startswith("reading steps.qqq")
    assert what.endswith("qqq, which is not in its inputs")
    assert "…" in what


def test_sql_too_costly_to_check_is_a_note_and_the_next_step_is_checked() -> None:
    """F1, RT-M1: a statement SQLite needs more than a check's time or memory to prepare is not checked here, and says
    so; a step after it is still checked."""
    body = "(SELECT (SELECT x FROM a{p})+(SELECT x FROM a{p}) x)"
    chain = ["a0 AS NOT MATERIALIZED (SELECT 1 x)"] + [
        f"a{i} AS NOT MATERIALIZED " + body.format(p=i - 1) for i in range(1, 24)
    ]
    costly = "WITH " + ",".join(chain) + " SELECT * FROM a23"  # noqa: S608 (a test's text, never run)
    doc = month()
    doc["steps"] = [
        {"id": "costly", "kind": "sql", "sql": costly},
        {"id": "after", "kind": "sql", "sql": "PRAGMA x"},
    ]
    issues = [(i.severity, i.code.value, i.path, dict(i.args)) for i in check_text(text_of(doc)).issues]
    assert ("note", "SQL_UNCHECKED", "/steps/0/sql", {"why": TOO_COSTLY}) in issues
    assert ("error", "SQL_REFUSED", "/steps/1/sql", {"what": "PRAGMA"}) in issues


def test_a_lone_surrogate_in_sql_is_said_once_never_an_exception() -> None:
    """RT-L3, by value and by JSON text (an escaped `\\ud800`): stage 2's one issue at its place (the schema-only
    database's own answer, a mistake, is pinned in test_schema_only.py)."""
    doc = with_sql("SELECT '\ud800'")
    for checked in (check_value(doc), check_text(json.dumps(doc))):
        assert [(i.code.value, i.path) for i in checked.issues] == [("BAD_VALUE", SQL_AT)]


def test_a_long_reason_is_cut_like_any_echo() -> None:
    name = "x" * 500
    ((_, _, args),) = sql_issues(with_sql(f"SELECT * FROM {name}"))  # noqa: S608 (a test's text, never run)
    assert len(str(args["reason"])) == 120


# ---------------------------------------------------------------- BQL


@pytest.mark.parametrize("bql", ["SELECT account", "BALANCES", "JOURNAL 'Assets:Bank'", "PRINT", "select 1"])
def test_a_bql_query_of_an_allowed_kind_passes(bql: str) -> None:
    doc = month()
    doc["widgets"][0]["steps"][0] = {"id": "main", "kind": "bql", "bql": bql}
    assert sql_issues(doc) == []


@pytest.mark.parametrize("bql", ["CREATE TABLE t (a int) USING 'csv:/tmp/x'", "INSERT INTO t VALUES (1)", "x"])
def test_another_bql_statement_is_refused(bql: str) -> None:
    doc = month()
    doc["widgets"][0]["steps"][0] = {"id": "main", "kind": "bql", "bql": bql}
    assert sql_issues(doc) == [("BQL_REFUSED", "/widgets/0/steps/0/bql", {})]


# ---------------------------------------------------------------- F1: no mirror, no ledger


def test_f1_stage_6_prepares_sql_with_no_mirror_open(monkeypatch: pytest.MonkeyPatch) -> None:
    """B.15a F1: with no workspace mirror open, stage 6 prepares SQL against the schema-only database."""

    def no_mirror(*_: object) -> object:
        msg = "stage 6 opened a mirror (F1)"
        raise AssertionError(msg)

    monkeypatch.setattr(files, "open_mirror", no_mirror)
    monkeypatch.setattr(query, "open_mirror", no_mirror)
    assert ("SQL_ERROR", SQL_AT) in found(with_sql("SELECT nope FROM postings"))
    assert check_value(with_sql("SELECT account FROM r_postings")).issues == ()


def test_sql_holding_a_token_is_stage_3s_one_issue() -> None:
    doc = with_sql("SELECT 1 WHERE year = {{params.year}}")
    assert [c for c, _ in found(doc)] == ["BAD_VALUE"]
