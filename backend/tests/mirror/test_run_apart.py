"""A run's statements in their own process (`app.mirror.run_apart`; S2514 fix round 2, the owner's choice of
2026-12-30): the runner's answers and its confinement, unchanged; the process's bounds; and what comes back, held to
exactly what our own side sends: anything else is no answer, never an empty one or a part."""

# ruff: noqa: S608 (fixed texts, joined here)

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from app.mirror import apart_child, run_apart
from app.mirror.apart import SqlChildren
from app.mirror.apart_child import BATCH_CHARS, BATCH_ROWS
from app.mirror.files import MirrorUnavailable
from app.mirror.query import SLOT, QueryLimits, QueryRefused, QueryRows, QueryRunner, SqlValue, UserSql
from app.mirror.run_apart import NoAnswer, RunSql
from tests.api.support import RecordingLog
from tests.mirror.apart_support import (
    MANY_VALUES,
    ONE_STEP,
    SOON,
    TODAY,
    TOO_MANY_VALUES,
    answering,
    ask,
    boot,
    failures,
    make_long,
    record_children,
    run_one,
    wait_until,
)
from tests.mirror.query_support import REFUSED
from tests.mirror.support import make_mirror

pytestmark = [pytest.mark.inv("INV-09"), pytest.mark.cap("CAP-DASH-RUN")]


@pytest.fixture
def mirror(tmp_path: Path) -> Path:
    return make_mirror(tmp_path / "m.db")


def numbers(n: int, cells: str = "x") -> str:
    return f"WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < {n}) SELECT {cells} FROM n"


# -- the same runner ---------------------------------------------------------------------------------------------------

ANSWERS: list[tuple[str, dict[str, Any]]] = [
    ("SELECT account, amount, currency FROM r_postings ORDER BY posting_id", {}),
    ("SELECT :a AS a, typeof(:b) AS b, :c AS c", {"a": 'नमस्ते\u0001\n"\\', "b": 5, "c": None}),
    ("SELECT 9223372036854775807 AS big, -9223372036854775807 - 1 AS small, 0.1 AS r, -0.0 AS z, 5e-324 AS tiny", {}),
    ("SELECT 1.7976931348623157e308 AS most, 1e308 * 10 AS inf, -1e308 * 10 AS less, 1e15 AS whole, NULL AS n", {}),
    ("SELECT '' AS e, char(0x1F600) AS smile, char(55296) AS half, 'a' || char(0) || 'b' AS zero", {}),
    ("SELECT 1 AS x, 2 AS x WHERE 0", {}),
    (numbers(3 * BATCH_ROWS + 1, "x, x * 0.5 AS half, 'v' || x AS v"), {}),
    (numbers(50, f"printf('%{BATCH_CHARS // 3}d', x) AS wide"), {}),
    (numbers(10_001), {}),
    ("SELECT nope FROM r_postings", {}),
    ("SELECT json('{')", {}),
    ("SELECT 1; SELECT 2", {}),
    ("SELECT :missing", {}),
    ("SELECT zeroblob(250001)", {}),
]


@pytest.mark.parametrize(("sql", "params"), ANSWERS)
def test_the_answer_is_the_runners_own(mirror: Path, sql: str, params: dict[str, Any]) -> None:
    here = QueryRunner(str(mirror)).run_user_sql(UserSql(sql), params)
    there = run_one(mirror, sql, params=params)
    assert there == here
    if isinstance(here, QueryRows) and isinstance(there, QueryRows):
        assert [[(type(c), repr(c)) for c in row] for row in there.rows] == [
            [(type(c), repr(c)) for c in row] for row in here.rows
        ]


def test_binary_data_is_said_to_be_there(mirror: Path) -> None:
    got = run_one(mirror, "SELECT x'00ff' AS b, 1 AS n")
    assert isinstance(got, QueryRows)
    assert got.rows == ((b"", 1),)


@pytest.mark.parametrize("template", REFUSED)
def test_a_statement_outside_the_allowlist_is_refused_here_too(mirror: Path, template: str) -> None:
    """Even one the gate would have passed by mistake: the child's connection is confined as the runner's is."""

    def files() -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in mirror.parent.iterdir()}

    before = files()
    got = run_one(mirror, template.format(dir=mirror.parent))
    assert isinstance(got, QueryRefused)
    assert got.reason == "not_allowed"
    assert files() == before


def test_one_process_runs_every_statement_of_a_run(mirror: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    started = record_children(monkeypatch)
    with RunSql(str(mirror), TODAY, SqlChildren(), time.monotonic) as run:
        assert started == []  # nor any before the first
        for n in range(5):
            assert ask(run, f"SELECT {n} AS n") == QueryRows(("n",), ((n,),), None)
            assert ask(run, "SELECT nope") == QueryRefused("invalid", "no such column: nope")
    assert [p.returncode is not None for p in started] == [True]


def test_a_mirror_that_cannot_be_read_says_why(tmp_path: Path) -> None:
    got = run_one(tmp_path / "none.db", "SELECT 1")
    assert isinstance(got, MirrorUnavailable)
    assert got.reason == "cannot_open"


# -- honest texts, and SQLite's silent limit ---------------------------------------------------------------------------


@pytest.mark.parametrize("size", [8_193, 100_000, 240_000])
def test_a_long_text_in_the_ledger_breaks_no_figure(mirror: Path, size: int) -> None:
    """V2-F1, V2-F2, RT2-H2: a text over 8 KiB, a pattern over 100 bytes, and both inside `printf`."""
    make_long(mirror, "n" * size)
    account = "Expenses:घर-और-किराना-सब्ज़ी-बाज़ार-मासिक-ख़र्च"
    got = run_one(
        mirror,
        "SELECT count(*) AS n, max(length(transaction_narration)) AS longest,"
        " sum(printf('%s %s', account, transaction_narration) NOT LIKE '%Rent%') AS kept,"
        " sum(account LIKE :a || '%') AS named, sum(:a LIKE :a || '%') AS itself FROM m_postings",
        params={"a": account},
    )
    assert got == QueryRows(("n", "longest", "kept", "named", "itself"), ((4, size, 4, 0, 4),), None)


@pytest.mark.parametrize("function", ["printf", "format", "PRINTF"])
def test_a_text_too_long_for_printf_is_an_error_never_a_missing_row(mirror: Path, function: str) -> None:
    """RT2-H2: SQLite's own answers NULL, and the row that met it left the figure with nothing said."""
    make_long(mirror, "n" * 200_000)
    text = (
        f"SELECT count(*) AS n FROM m_postings WHERE {function}('%s%s', transaction_narration, transaction_narration)"
    )
    sql = f"{text} NOT LIKE '%Rent%'"
    silent = QueryRunner(str(mirror)).run_user_sql(UserSql(sql))
    assert silent == QueryRows(("n",), ((3,),), None)  # what it guards against is real
    got = run_one(mirror, sql)
    assert isinstance(got, QueryRefused)
    assert got.reason == "too_large"


NOT_UTF8 = "CAST(x'24ff' AS TEXT)"


PRINTF = [
    "printf()", "printf(NULL)", "printf('')", "printf(x'00')", "printf(char(0, 98))", "printf('%s', NULL)", "printf(1)",
    "printf('%d|%i|%,d', 5, -5, 1234567)", "printf('%.2f|%!.20g|%e', 1.005, 0.1, 12.5)", "printf('%z')", "printf('%')",
    "printf('%q|%Q|%w|%c', 'it''s', NULL, 'a\"b', 'xy')",
    "printf('%5s|%-5s|%05d', 'a', 'b', 7)", "printf('%s', x'4142')",
    "printf('%d', 9223372036854775807)", "printf('%s', 1e999)", "printf('%s %s', 'one')",
    "length(printf('%200000s', 1))",
]  # fmt: skip


def test_printf_is_sqlites_own_in_everything_else(mirror: Path) -> None:
    columns = ", ".join(f"{call} AS c{i}, typeof({call}) AS t{i}" for i, call in enumerate(PRINTF))
    here = QueryRunner(str(mirror)).run_user_sql(UserSql(f"SELECT {columns}"))
    assert isinstance(here, QueryRows)
    assert run_one(mirror, f"SELECT {columns}") == here


@pytest.mark.parametrize("sql", MANY_VALUES, ids=range(len(MANY_VALUES)))
def test_a_run_refuses_more_values_than_printf_may_take_in_the_checks_words(mirror: Path, sql: str) -> None:
    """RT3-M1: SQLite refuses the call as it prepares it, so no value ever becomes a text of Python's: 999 values of
    one text of 250,000 bytes took 1.46 GB."""
    assert run_one(mirror, sql) == QueryRefused("invalid", TOO_MANY_VALUES)


@pytest.mark.parametrize("count", [0, 1, 2, 50, 100])
@pytest.mark.parametrize("function", ["printf", "format"])
def test_no_number_of_values_reaches_the_silent_one(mirror: Path, function: str, count: int) -> None:
    given = "".join([", 1"] * count)
    fits = run_one(mirror, f"SELECT length({function}('%200000d'{given})) AS n")
    assert fits == QueryRows(("n",), ((200_000,),), None)
    got = run_one(mirror, f"SELECT {function}('%300000d'{given}) IS NULL AS x")
    assert got == QueryRefused("too_large", "The query made or read a text or blob that is too long.")


NO_TEXT = "printf or format gave no text: SQLite does not know a % conversion of its format, or cannot make it so wide"


def test_a_format_that_gives_nothing_is_not_called_too_long(mirror: Path) -> None:
    """RT3-L3, V3-F1: SQLite's own `printf` stops at a conversion it does not know, and gives NULL when nothing stood
    before it. Asked of every letter: the NULLs are those, whatever the length limit."""
    here = QueryRunner(str(mirror))
    unknown = 0
    for letter in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_&":
        sql = f"SELECT printf('%{letter}', 'a') AS x"
        own, got = here.run_user_sql(UserSql(sql)), run_one(mirror, sql)
        if isinstance(own, QueryRows) and own.rows == ((None,),):
            unknown += 1
            assert got == QueryRefused("invalid", NO_TEXT)
        else:
            assert got == own
    assert unknown > 20


def test_a_conversion_wider_than_sqlite_makes_gives_the_words_that_name_it(mirror: Path) -> None:
    """V4-F3: a known conversion, and still no text without the length limit."""
    assert run_one(mirror, "SELECT printf('%2000000000d', 1) AS x") == QueryRefused("invalid", NO_TEXT)


HINDI = "'नमस्ते दुकान'"
CUT = (
    "printf or format made a text that is not valid UTF-8: it was given binary data, or a precision cut a character (a"
    " precision counts bytes; with !, as in %!.10s, characters)"
)


@pytest.mark.parametrize(
    ("call", "says"),
    [
        (f"printf('%.4s', {HINDI})", CUT),
        (f"length(format('%.4s|', {HINDI}))", CUT),
        (f"printf('%.*s', 5, {HINDI})", CUT),
        ("printf('%s', x'ff')", CUT),
        ("printf(x'2573ff', 'a')", CUT),
        (f"printf('%s', {NOT_UTF8})", "printf, format or price_asof was given a text that is not valid UTF-8"),
        (f"printf({NOT_UTF8})", "printf, format or price_asof was given a text that is not valid UTF-8"),
    ],
)
def test_a_text_cut_inside_a_character_says_so(mirror: Path, call: str, says: str) -> None:
    """V3-F2: it was "user-defined function raised exception"."""
    assert run_one(mirror, f"SELECT {call} AS x") == QueryRefused("invalid", says)


def test_the_way_the_message_names_counts_characters(mirror: Path) -> None:
    got = run_one(mirror, f"SELECT printf('%!.4s', {HINDI}) AS x, printf('%.6s', {HINDI}) AS y")
    assert got == QueryRows(("x", "y"), (("नमस्", "नम"),), None)


# -- the process's bounds ----------------------------------------------------------------------------------------------


def test_a_statement_past_its_time_costs_the_next_one_nothing(mirror: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    started = record_children(monkeypatch)
    log = RecordingLog()
    with RunSql(str(mirror), TODAY, SqlChildren(log=log), time.monotonic) as run:
        assert ask(run, "SELECT 1 AS n") == QueryRows(("n",), ((1,),), None)
        assert ask(run, ONE_STEP, timeout_s=0.5) == NoAnswer("timeout")
        assert ask(run, "SELECT 2 AS n") == QueryRows(("n",), ((2,),), None)
        assert ask(run, ONE_STEP, until=time.monotonic() + 0.5) == NoAnswer("timeout")  # the run's own end
    assert len(started) == 2  # the last had no statement after it
    assert all(p.returncode is not None for p in started)
    assert failures(log) == []


def test_a_child_that_waited_is_still_watched(mirror: Path) -> None:
    """V3-F3: between two statements it has no time of its own, and the next one's is kept all the same."""
    with RunSql(str(mirror), TODAY, SqlChildren(), time.monotonic) as run:
        assert ask(run, "SELECT 1 AS n") == QueryRows(("n",), ((1,),), None)
        child = run._child  # pyright: ignore[reportPrivateUsage]
        threading.Event().wait(0.2)  # several looks of the keeper's (`TICK_S`)
        started = time.monotonic()
        assert ask(run, ONE_STEP, timeout_s=0.5) == NoAnswer("timeout")
        assert time.monotonic() - started < SOON
        assert child is not None
        assert child.why == "timeout"  # the child that waited, not another


@pytest.mark.parametrize(
    ("sql", "says"),
    [
        (f"SELECT json_extract('{{}}', {NOT_UTF8})", "bad JSON path: '$\ufffd'"),
        (f"SELECT value FROM json_each('[1]', {NOT_UTF8})", "bad JSON path: '$\ufffd'"),
        (f"SELECT {NOT_UTF8} AS a", "Could not decode to UTF-8 column 'a'"),
        (f"SELECT group_concat({NOT_UTF8})", "Could not decode to UTF-8 column"),
        (f"SELECT json({NOT_UTF8})", "malformed JSON"),
    ],
)
def test_a_text_that_is_not_utf8_is_the_statements_own_mistake(mirror: Path, sql: str, says: str) -> None:
    """RT3-L2: SQLite quotes it in its message, which then is no text either; the child ended, and the card said "try
    again"."""
    log = RecordingLog()
    with RunSql(str(mirror), TODAY, SqlChildren(log=log), time.monotonic) as run:
        got = ask(run, sql)
        assert isinstance(got, QueryRefused)
        assert (got.reason, says in got.message) == ("invalid", True)
        child = run._child  # pyright: ignore[reportPrivateUsage]
        assert ask(run, 'SELECT 1 AS "\u0001न"') == QueryRows(("\u0001न",), ((1,),), None)
        assert run._child is child  # pyright: ignore[reportPrivateUsage]
    assert failures(log) == []


def test_a_child_ended_between_two_statements_is_replaced(mirror: Path) -> None:
    with RunSql(str(mirror), TODAY, SqlChildren(), time.monotonic) as run:
        assert ask(run, "SELECT 1 AS n") == QueryRows(("n",), ((1,),), None)
        child = run._child  # pyright: ignore[reportPrivateUsage]
        assert child is not None
        child.limit(0.0)  # its time passes after its answer was read
        assert wait_until(lambda: child.why == "timeout")
        assert ask(run, "SELECT 2 AS n") == QueryRows(("n",), ((2,),), None)


def test_a_statement_that_needs_more_memory_than_a_run_may_use_is_an_error(mirror: Path) -> None:
    """The process's heap is the statement's own: the next one has all of it again."""
    hungry = numbers(3_000, "max(length(b)) FROM (SELECT x, randomblob(200000) AS b FROM n ORDER BY b)").removesuffix(
        " FROM n"
    )
    log = RecordingLog()
    with RunSql(str(mirror), TODAY, SqlChildren(log=log), time.monotonic) as run:
        got = ask(run, hungry)
        assert got == QueryRefused("too_large", "The query needs more memory than one query of a dashboard may use.")
        assert ask(run, "SELECT 2 AS n") == QueryRows(("n",), ((2,),), None)
    assert failures(log) == []


def test_rows_and_their_memory_are_capped_as_the_runner_caps_them(mirror: Path) -> None:
    runner = QueryRunner(str(mirror))
    sql = UserSql(numbers(1000, "'v' || x AS v"))
    for rows, room in ((7, 1 << 20), (1000, 1 << 20), (999, 1 << 20), (1000, 20_000), (1000, 1)):
        here = runner.run_user_sql(sql, max_rows=rows, max_result_bytes=room)
        assert run_one(mirror, sql, rows=rows, room=room) == here


# -- a child that is not believed --------------------------------------------------------------------------------------


def lines(*wires: object) -> list[bytes]:
    return [json.dumps(wire).encode() + b"\n" for wire in wires]


HEAD = [1, "columns", ["a", "b"]]
ROWS = [1, "rows", [[1, "x"], [2, "y"]]]
END = [1, "end", None, 2]


def test_an_answer_of_ours_is_read(mirror: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The neighbour of every refusal below."""
    answering(monkeypatch, *lines(HEAD, ROWS, END))
    assert run_one(mirror, "SELECT 1") == QueryRows(("a", "b"), ((1, "x"), (2, "y")), None)


NOT_OURS: dict[str, list[bytes]] = {
    "nothing": [],
    "no end": lines(HEAD, ROWS),
    "no columns": lines(ROWS, END),
    "columns twice": lines(HEAD, HEAD, ROWS, END),
    "a row short": lines(HEAD, [1, "rows", [[1, "x"]]], END),
    "a row more": lines(HEAD, ROWS, ROWS, END),
    "half a line": [*lines(HEAD, ROWS), b'[1, "end", null'],
    "another place": lines(HEAD, [2, *ROWS[1:]], END),
    "a place that is true": lines([True, *HEAD[1:]], ROWS, END),
    "a place in text": lines(["1", *HEAD[1:]], ROWS, END),
    "too few cells": lines(HEAD, [1, "rows", [[1, "x"], [2]]], END),
    "too many cells": lines(HEAD, [1, "rows", [[1, "x"], [2, "y", 3]]], END),
    "a row that is no list": lines(HEAD, [1, "rows", ["xy", "zw"]], END),
    "a yes": lines(HEAD, [1, "rows", [[1, "x"], [True, "y"]]], END),
    "a list": lines(HEAD, [1, "rows", [[1, "x"], [[1], "y"]]], END),
    "a map": [*lines(HEAD), b'[1, "rows", [[1, "x"], [{}, "y"]]]\n', *lines(END)],
    "a number of 65 bits": lines(HEAD, [1, "rows", [[1, "x"], [2**63, "y"]]], END),
    "a number of 5,000 digits": [*lines(HEAD), b'[1, "rows", [[1, "x"], [' + b"9" * 5000 + b', "y"]]]\n', *lines(END)],
    "a huge exponent": [*lines(HEAD), b'[1, "rows", [[1, "x"], [1e99999999999999999999999, "y"]]]\n', *lines(END)],
    "no number": [*lines(HEAD), b'[1, "rows", [[1, "x"], [NaN, "y"]]]\n', *lines(END)],
    "half a character": lines(HEAD, [1, "rows", [[1, "x"], [2, "\ud800"]]], END),
    "bytes that are no text": [*lines(HEAD), b'[1, "rows", [[1, "x"], [2, "\xff"]]]\n', *lines(END)],
    "a column that is no text": lines([1, "columns", ["a", 2]], ROWS, END),
    "columns that are no list": lines([1, "columns", "ab"], ROWS, END),
    "no rows in a batch": [*lines(HEAD), b'[1, "rows", []]\n', *lines(ROWS, END)],
    "an unknown cap": lines(HEAD, ROWS, [1, "end", "some", 2]),
    "a count that is no number": lines(HEAD, ROWS, [1, "end", None, "2"]),
    "a count that is true": lines(HEAD, [1, "rows", [[1, "x"]]], [1, "end", None, True]),
    "an unknown kind": lines([1, "answer", 5]),
    "an unknown refusal": lines([1, "refused", "tired", "no"]),
    "an unknown reason": lines([1, "unavailable", "tired", "no"]),
    "a refusal after rows": lines(HEAD, ROWS, [1, "refused", "invalid", "no"]),
    "a refusal in half a character": lines([1, "refused", "invalid", "\ud800"]),
    "not a list": lines({"rows": []}),
    "an empty list": lines([]),
    "no JSON": [b"hello\n"],
    "a deep list": [b"[" * 100_000 + b"\n"],
}


@pytest.mark.parametrize("name", sorted(NOT_OURS))
def test_an_answer_that_is_not_ours_is_none(mirror: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    answering(monkeypatch, *NOT_OURS[name])
    log = RecordingLog()
    assert run_one(mirror, "SELECT 1", SqlChildren(log=log)) == NoAnswer("failed")
    ((work, how),) = failures(log)
    assert work == "run"
    assert how == ("ended" if name in ("nothing", "no end", "half a line") else "out_of_step")


def test_more_rows_or_bytes_than_were_asked_for_are_not_taken(mirror: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    whole = QueryRows(("a", "b"), ((1, "x"), (2, "y")), None)
    size = sys.getsizeof(whole.columns) + sum(map(sys.getsizeof, whole.columns))
    size += sum(SLOT + sys.getsizeof(row) + sum(map(sys.getsizeof, row)) for row in whole.rows)
    answering(monkeypatch, *lines(HEAD, ROWS, END))
    assert run_one(mirror, "SELECT 1", rows=2, room=size) == whole
    assert run_one(mirror, "SELECT 1", rows=1, room=size) == NoAnswer("failed")
    assert run_one(mirror, "SELECT 1", rows=2, room=size - 1) == NoAnswer("failed")


def test_a_child_that_never_stops_talking_is_stopped(mirror: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A line without an end is read up to the longest ours can be; rows without an end, up to the rows asked for. (Both
    stop by themselves far past that, so a reader that is wrong fails here and takes no machine down.)"""
    monkeypatch.setattr(run_apart, "longest_line", lambda: 1 << 20)
    started = time.monotonic()
    answering(monkeypatch, b"[1", more="for _ in range(4096): out.write(b' ' * 65536)")
    assert run_one(mirror, "SELECT 1") == NoAnswer("failed")
    answering(monkeypatch, *lines(HEAD), more=f"for _ in range(200_000): out.write({lines(ROWS)[0]!r})")
    assert run_one(mirror, "SELECT 1") == NoAnswer("failed")
    assert time.monotonic() - started < SOON


def test_a_statement_that_ends_its_process_is_its_own_error_alone(
    mirror: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    crash = (
        "import os\nfrom app.mirror import apart_child, query\nreal = query.QueryRunner.run_user_sql\n"
        "query.QueryRunner.run_user_sql = lambda self, sql, *a, **k: "
        "os._exit(9) if 'crash' in sql else real(self, sql, *a, **k)\napart_child.run()"
    )
    boot(monkeypatch, crash)
    log = RecordingLog()
    with RunSql(str(mirror), TODAY, SqlChildren(log=log), time.monotonic) as run:
        assert ask(run, "SELECT 'crash'") == NoAnswer("failed")
        assert ask(run, "SELECT 1 AS n") == QueryRows(("n",), ((1,),), None)
    assert failures(log) == [("run", "ended")]


def test_a_child_that_cannot_start_or_is_not_ready_gives_no_answer(
    mirror: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = RecordingLog()
    boot(monkeypatch, "sys.exit(3)")
    assert run_one(mirror, "SELECT 1", SqlChildren(log=log)) == NoAnswer("failed")
    boot(monkeypatch, "print('hello', flush=True)")
    assert run_one(mirror, "SELECT 1", SqlChildren(log=log)) == NoAnswer("failed")
    monkeypatch.setattr("app.mirror.apart.sys.executable", str(mirror.parent / "nowhere"))
    assert run_one(mirror, "SELECT 1", SqlChildren(log=log)) == NoAnswer("failed")
    assert failures(log) == [("run", "not_ready"), ("run", "not_ready"), ("run", "start_failed")]


# -- our side's own lines ----------------------------------------------------------------------------------------------


def test_our_longest_line_is_never_longer_than_may_be_read() -> None:
    """The widest row the runner lets through, of the characters JSON writes longest, after a batch almost full."""
    limits = QueryLimits()
    wide: tuple[SqlValue, ...] = ("\u0001" * limits.max_value_bytes,) * limits.max_columns
    almost: tuple[SqlValue, ...] = ("\u0001" * (BATCH_CHARS - 1),)
    (batch,) = apart_child._batches((almost, wide))  # pyright: ignore[reportPrivateUsage]
    assert len(json.dumps([1, "rows", batch], ensure_ascii=False).encode()) < run_apart.longest_line()
    many = tuple((-1.7976931348623157e308,) * limits.max_columns for _ in range(BATCH_ROWS + 1))
    batches = list(apart_child._batches(many))  # pyright: ignore[reportPrivateUsage]
    assert [len(batch) for batch in batches] == [BATCH_ROWS, 1]
    assert len(json.dumps([1, "rows", batches[0]]).encode()) < run_apart.longest_line()


def test_the_mirror_and_the_ledger_are_only_read(mirror: Path) -> None:
    before = (mirror.read_bytes(), sorted(os.listdir(mirror.parent)))
    assert isinstance(run_one(mirror, "SELECT * FROM r_postings ORDER BY account"), QueryRows)
    assert (mirror.read_bytes(), sorted(os.listdir(mirror.parent))) == before
