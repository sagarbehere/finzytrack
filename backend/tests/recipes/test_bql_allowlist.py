"""The BQL statement allowlist (B-core B.5: "BQL: SELECT, BALANCES, JOURNAL and PRINT only"; ADR-0016; S2504, BC5b).

The oracle is beanquery 0.2.0's own parser (the engine's pinned version; the main sidecar never imports it, ADR-0054),
read in its grammar (`beanquery/parser/parser.py`: `_bql_` is one statement, an optional `;`, then the end of the text;
`_statement_` is SELECT, BALANCES, JOURNAL, PRINT, CREATE TABLE or INSERT, each starting with its keyword, matched in
any case and not followed by a letter or digit; whitespace is `\\s`, comments `/* … */`) and run on each text below
(S2504's journal, Hand-off): `kind` is what beanquery parsed the text as, or None where it refused the text. The rule
must refuse every CREATE TABLE and INSERT, and pass every SELECT, BALANCES, JOURNAL and PRINT; a text beanquery refuses
may go either way (the run reports it).
"""

from __future__ import annotations

import pytest

from app.recipes.core.bql import allowed

pytestmark = [pytest.mark.cap("CAP-DASH-VALIDATION"), pytest.mark.inv("INV-09")]

PARSED: tuple[tuple[str, str | None], ...] = (
    ("SELECT 1", "Select"),
    ("select account", "Select"),
    (" \n\tselect 1", "Select"),
    ("/* c */ SELECT 1", "Select"),
    ("SELECT 1;", "Select"),
    ("SELECT 1; SELECT 2", "Select"),  # beanquery reads `; SELECT 2` as a comment to the line's end
    ("BALANCES", "Balances"),
    ("balances from year = 2024", "Balances"),
    ("JOURNAL 'Assets'", "Journal"),
    ("PRINT", "Print"),
    ("/* a */ /* b */ PRINT", "Print"),
    ("/* a */ SELECT 1 /* b */", "Select"),  # a comment ends at its first `*/`
    ("/** x **/SELECT 1", "Select"),
    ("SELECT(1)", "Select"),
    ("Select 1", "Select"),
    ("\u00a0SELECT 1", "Select"),
    ("\u2003SELECT 1", "Select"),
    ("SELECT\u00a01", "Select"),
    ("CREATE TABLE x (a int) USING 'csv:/tmp/x'", "CreateTable"),
    ("INSERT INTO x VALUES (1)", "Insert"),
    ("/*/ SELECT */ CREATE TABLE t (a int) USING 'x'", "CreateTable"),
    ("; c\nSELECT 1", None),
    ("-- c\nSELECT 1", None),
    ("SELECTx", None),
    ("(SELECT 1)", None),
    ("select\u00e9", None),
    ("/* unterminated SELECT 1", None),
)
ALLOWED_KINDS = frozenset({"Select", "Balances", "Journal", "Print"})


@pytest.mark.parametrize(("bql", "kind"), PARSED)
def test_the_rule_agrees_with_beanquery_on_every_statement_it_parses(bql: str, kind: str | None) -> None:
    if kind is None:
        return  # beanquery refuses it; the run says so
    assert allowed(bql) is (kind in ALLOWED_KINDS), (bql, kind)


@pytest.mark.parametrize(
    "bql",
    ["; c\nSELECT 1", "-- c\nSELECT 1", "SELECTx", "(SELECT 1)", "select\u00e9", "/* unterminated SELECT 1", "", "  "],
)
def test_a_text_beanquery_refuses_is_refused_here_too(bql: str) -> None:
    """Not required (the run reports it), but what this rule does: no keyword it knows comes first."""
    assert not allowed(bql)


@pytest.mark.parametrize(
    "bql",
    [
        "/* SELECT */ INSERT INTO t VALUES (1)",
        "/*SELECT*/CREATE TABLE t (a int) USING 'x'",
        "/* a * / SELECT */ CREATE TABLE t (a int)",
        "/* a **/ /**/ CREATE TABLE t (a int)",
        "\u017fELECT 1",  # a long s: upper-cases to S, but no ASCII keyword
    ],
)
def test_a_keyword_inside_a_comment_never_lets_another_statement_through(bql: str) -> None:
    assert not allowed(bql)


def test_the_comment_rule_is_linear_on_an_unterminated_comment() -> None:
    """beanquery's own comment pattern backtracks on every newline of an unterminated comment; this one must not.
    Timed at the recipe's cap (512 KiB) by ratio: 64 times the text takes well under 640 times the time."""
    import time

    def took(n: int) -> float:
        text = "/*" + "\n" * n
        best = float("inf")
        for _ in range(3):
            started = time.perf_counter()
            assert not allowed(text)
            best = min(best, time.perf_counter() - started)
        return best

    small, large = took(8 * 1024), took(512 * 1024)
    assert large < 640 * max(small, 1e-6)
    assert large < 1.0
