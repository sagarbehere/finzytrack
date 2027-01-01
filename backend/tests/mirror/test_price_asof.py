"""SQL's `price_asof(base, quote, date)` (`app.mirror.prices`, `app.mirror.query`; S2527, BC11; B-core B.5, T14;
ADR-0016): the domain's lookup (`tests/domain/test_prices.py`) as a REAL, on the prices of the generation the statement
reads, as of the caller's today; what is no question is an error in its own words, never a NULL; and its bounds."""

# ruff: noqa: S608 (fixed texts, joined here)

from __future__ import annotations

import sqlite3
import time
import tomllib
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.mirror import prices, query
from app.mirror.apart import SqlChildren
from app.mirror.files import MirrorUnavailable
from app.mirror.prices import PRICE_ASOF
from app.mirror.query import QueryLimits, QueryRefused, QueryRows, QueryRunner, UserSql
from app.mirror.run_apart import RunSql
from app.mirror.schema_only import HELPERS
from tests.mirror.apart_support import TODAY, ask, run_one
from tests.mirror.support import make_mirror

pytestmark = [pytest.mark.cap("CAP-DASH-SQL-HELPERS"), pytest.mark.inv("INV-07"), pytest.mark.inv("INV-22")]

ROWS = (
    ("2026-01-10", "VTI", "100.00", "USD"),
    ("2026-01-20", "VTI", "110", "USD"),
    ("2026-01-20", "VTI", "110.10", "USD"),
    ("2027-01-01", "VTI", "999", "USD"),  # after TODAY
    ("2019-03-01", "USD", "70", "INR"),
    ("2026-11-30", "INR", "0.0125", "USD"),
    ("2026-02-01", "OPT", "0", "USD"),
)


def with_prices(path: Path, rows: Sequence[tuple[Any, ...]] = ROWS) -> Path:
    make_mirror(path)
    con = sqlite3.connect(path)
    con.executemany(
        "INSERT INTO m_prices (id, date, base_currency, quote_number, quote_currency) VALUES (?, ?, ?, ?, ?)",
        [(n, *row) for n, row in enumerate(rows, start=1)],
    )
    con.commit()
    con.close()
    return path


@pytest.fixture
def mirror(tmp_path: Path) -> Path:
    return with_prices(tmp_path / "m.db")


def here(mirror: Path, sql: str, today: date | None = TODAY, **more: Any) -> Any:
    return QueryRunner(str(mirror), today=today, **more).run_user_sql(UserSql(sql))


def one(got: Any) -> Any:
    assert isinstance(got, QueryRows), got
    ((value,),) = got.rows
    return value


# -- the answer --------------------------------------------------------------------------------------------------------

ANSWERS = [
    ("'VTI', 'USD', '2026-01-09'", None),  # no price yet: SQL's NULL, never 0
    ("'VTI', 'USD', '2026-01-19'", 100.0),
    ("'VTI', 'USD', '2026-01-20'", 110.1),  # of two of one day, the last
    ("'VTI', 'USD', '2026-12-31'", 110.1),
    ("'VTI', 'USD', '2027-06-01'", 110.1),  # a price dated after today is never used
    ("'USD', 'INR', '2026-11-29'", 70.0),
    ("'USD', 'INR', '2026-12-31'", 80.0),  # the newer of the two directions, inverted
    ("'INR', 'USD', '2026-12-31'", 0.0125),
    ("'VTI', 'INR', '2026-12-31'", None),  # no chain
    ("'USD', 'USD', '1999-01-01'", 1.0),
    ("'OPT', 'USD', '2026-12-31'", 0.0),
    ("'USD', 'OPT', '2026-12-31'", None),
    ("'NOSUCH', 'USD', '2026-12-31'", None),
    ("'usd', 'INR', '2026-12-31'", None),
    ("NULL, 'USD', '2026-12-31'", None),
    ("'USD', NULL, '2026-12-31'", None),
    ("NULL, NULL, '2026-12-31'", None),
]


@pytest.mark.parametrize(("asked", "want"), ANSWERS)
def test_the_price_of_a_day_in_a_runs_process_and_in_a_query(mirror: Path, asked: str, want: float | None) -> None:
    sql = f"SELECT price_asof({asked}) AS p"
    for got in (run_one(mirror, sql), here(mirror, sql)):
        found = one(got)
        assert (type(found), found) == (type(want), want)


def test_it_is_a_real_that_compares_and_sorts_as_a_number(mirror: Path) -> None:
    got = run_one(
        mirror,
        "SELECT base_currency AS c, price_asof(base_currency, 'USD', '2026-12-31') AS p, typeof(price_asof("
        "base_currency, 'USD', '2026-12-31')) AS t FROM r_prices WHERE price_asof(base_currency, 'USD', '2026-12-31')"
        " > 0.01 GROUP BY 1 ORDER BY p DESC",
    )
    assert got == QueryRows(
        ("c", "p", "t"), (("VTI", 110.1, "real"), ("USD", 1.0, "real"), ("INR", 0.0125, "real")), None
    )


def test_the_day_is_the_callers_never_the_systems(mirror: Path) -> None:
    """INV-07: on 2027-01-01 the caller's new price counts, whatever day this machine has."""
    sql = "SELECT price_asof('VTI', 'USD', '2030-01-01') AS p"
    for day, want in ((date(2027, 1, 1), 999.0), (date(2026, 1, 15), 100.0), (date(2025, 1, 1), None)):
        with RunSql(str(mirror), day, SqlChildren(), time.monotonic) as run:
            assert one(ask(run, sql)) == want
        assert one(here(mirror, sql, day)) == want


def test_the_rows_order_in_the_file_is_not_their_order(tmp_path: Path) -> None:
    """The entry order is `id`'s, however the rows lie in the table."""
    path = with_prices(tmp_path / "m.db", ROWS[1:3])
    con = sqlite3.connect(path)
    con.execute("UPDATE m_prices SET id = 3 - id")
    con.commit()
    con.close()
    assert one(here(path, "SELECT price_asof('VTI', 'USD', '2026-12-31')")) == 110.0


# -- what is no question -----------------------------------------------------------------------------------------------

NO_DAY = "price_asof was given no date (NULL): it takes a date as YYYY-MM-DD"
NOT_A_DAY = "price_asof takes a date as YYYY-MM-DD, such as 2026-12-31, as its third value"
NOT_CODES = "price_asof takes a commodity and a currency, as text, as its first two values"
GIVEN = "printf, format or price_asof was given a text that is not valid UTF-8"

MISTAKES = [
    ("'VTI', 'USD', NULL", NO_DAY),
    ("NULL, NULL, NULL", NO_DAY),
    *[
        (f"'VTI', 'USD', {day}", NOT_A_DAY)
        for day in (
            "''", "'today'", "'2026-02-30'", "'2026-1-5'", "'20260105'", "'2026-W01-1'", "'2026-01-05 00:00:00'",
            "' 2026-01-05'", "'05-01-2026'", "'2026-01'", "20260105", "2026.5", "x'323032362d30312d3035'",
            "'२०२६-०१-०५'", "'0000-01-01'", "'-026-01-01'",
        )
    ],
    ("NULL, 'USD', 'soon'", NOT_A_DAY),
    ("'NOSUCH', 'USD', 'soon'", NOT_A_DAY),
    ("'2026-01-20', 'VTI', 'USD'", NOT_A_DAY),
    ("5, 'USD', '2026-01-05'", NOT_CODES),
    ("'VTI', 1.5, '2026-01-05'", NOT_CODES),
    ("NULL, x'555344', '2026-01-05'", NOT_CODES),
    ("CAST(x'24ff' AS TEXT), 'USD', '2026-01-05'", GIVEN),
]  # fmt: skip


@pytest.mark.parametrize(("asked", "says"), MISTAKES)
def test_what_is_no_question_is_an_error_in_its_own_words_never_a_null(mirror: Path, asked: str, says: str) -> None:
    sql = f"SELECT count(*) AS n FROM r_postings WHERE price_asof({asked}) IS NULL"
    assert run_one(mirror, sql) == QueryRefused("invalid", says)
    assert here(mirror, sql) == QueryRefused("invalid", says)


def test_a_mistake_of_printf_beside_it_keeps_its_own_words(mirror: Path) -> None:
    got = run_one(mirror, "SELECT price_asof('VTI', 'USD', '2026-12-31') AS p, printf('%b', 1) AS x")
    assert isinstance(got, QueryRefused)
    assert got.message.startswith("printf or format gave no text")


def test_a_mistake_costs_the_next_statement_nothing(mirror: Path) -> None:
    with RunSql(str(mirror), TODAY, SqlChildren(), time.monotonic) as run:
        assert ask(run, "SELECT price_asof('VTI', 'USD', 'x')") == QueryRefused("invalid", NOT_A_DAY)
        assert one(ask(run, "SELECT price_asof('VTI', 'USD', '2026-12-31')")) == 110.1


@pytest.mark.parametrize("given", ["", "'VTI'", "'VTI', 'USD'", "'VTI', 'USD', '2026-01-01', 1"])
def test_another_number_of_values_is_sqlites_own_error(mirror: Path, given: str) -> None:
    words = "wrong number of arguments to function price_asof()"
    assert run_one(mirror, f"SELECT price_asof({given})") == QueryRefused("invalid", words)


# -- one list with the checker's ---------------------------------------------------------------------------------------


def test_the_check_and_the_run_know_the_same_helper(mirror: Path) -> None:
    """BL-2509's half: `dsum` is BC7's, and until then a run says it has none."""
    assert PRICE_ASOF in HELPERS
    listed = "SELECT count(*) FROM (SELECT price_asof('A', 'B', '2026-01-01'))"
    assert one(run_one(mirror, listed)) == 1
    assert run_one(mirror, "SELECT dsum('1')") == QueryRefused("invalid", "no such function: dsum")


def test_the_spec_lists_the_helpers_the_code_has() -> None:
    spec = Path(__file__).resolve().parents[3] / "design" / "specs" / "mirror" / "surface.toml"
    listed = tomllib.loads(spec.read_text(encoding="utf-8"), parse_float=Decimal)["helper"]
    assert sorted((h["name"], len(h["args"])) for h in listed) == sorted(HELPERS)


def test_a_runner_with_no_today_has_no_price_asof(mirror: Path) -> None:
    got = here(mirror, "SELECT price_asof('VTI', 'USD', '2026-12-31')", None)
    assert got == QueryRefused("invalid", "no such function: price_asof")


# -- the index: once, only when asked, within the statement's bounds ---------------------------------------------------


def count_reads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    reads: list[str] = []
    real = prices.price_index

    def counted(path: str, *rest: Any) -> Any:
        reads.append(path)
        return real(path, *rest)

    monkeypatch.setattr(query, "price_index", counted)
    return reads


def test_the_prices_are_read_once_and_only_when_a_price_is_asked_for(
    mirror: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reads = count_reads(monkeypatch)
    runner = QueryRunner(str(mirror), today=TODAY)
    for sql in (
        "SELECT 1",
        "SELECT price_asof(account, 'USD', '2026-12-31') FROM r_postings WHERE 0",
        "SELECT price_asof(NULL, 'USD', '2026-12-31')",
    ):
        assert isinstance(runner.run_user_sql(UserSql(sql)), QueryRows)
        assert reads == []
    asked = UserSql("SELECT price_asof(base_currency, quote_currency, date) FROM r_prices")
    for _ in range(3):
        assert isinstance(runner.run_user_sql(asked), QueryRows)
        assert reads == [str(mirror)]


def test_reading_the_prices_counts_in_the_statements_time(tmp_path: Path) -> None:
    path = with_prices(tmp_path / "m.db", [("2026-01-01", f"C{n}", "1", "USD") for n in range(5_000)])
    now = [0.0]

    def clock() -> float:
        now[0] += 1.0
        return now[0]

    runner = QueryRunner(str(path), QueryLimits(timeout_s=5, progress_steps=100), clock, today=TODAY)
    got = runner.run_user_sql(UserSql("SELECT price_asof('C1', 'USD', '2026-12-31')"))
    assert got == QueryRefused("timed_out", "The query took too long and was stopped.")


def test_no_heap_left_for_the_prices_is_the_statements_own_outcome(
    mirror: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Never `MirrorUnavailable`, which would end the whole run for one statement (S2524)."""

    def starved(*_: Any) -> MirrorUnavailable:
        return MirrorUnavailable("out_of_memory", "x")

    monkeypatch.setattr(prices, "open_mirror", starved)
    got = here(mirror, "SELECT price_asof('VTI', 'USD', '2026-12-31')")
    assert isinstance(got, QueryRefused)
    assert got.reason == "too_large"


@pytest.mark.parametrize(
    "bad",
    [
        ("2026-1-1", "VTI", "1", "USD"),
        ("20260101", "VTI", "1", "USD"),
        (None, "VTI", "1", "USD"),
        ("2026-01-01", None, "1", "USD"),
        ("2026-01-01", "VTI", None, "USD"),
        ("2026-01-01", "VTI", "1E+2", "USD"),
        ("2026-01-01", "VTI", "NaN", "USD"),
        ("2026-01-01", "VTI", "x", "USD"),
        ("2026-01-01", "VTI", "1_000", "USD"),
        ("2026-01-01", "VTI", "+1", "USD"),
        ("2026-01-01", "VTI", "1", None),
        ("2026-01-01", "VTI", b"1", "USD"),
    ],
)
def test_a_row_that_is_no_price_is_not_the_builds(tmp_path: Path, bad: tuple[Any, ...]) -> None:
    path = with_prices(tmp_path / "m.db", [*ROWS, bad])
    got = run_one(path, "SELECT price_asof('VTI', 'USD', '2026-12-31')")
    assert isinstance(got, MirrorUnavailable)
    assert got.reason == "not_a_mirror"


def test_a_file_with_no_prices_table_is_no_mirror(tmp_path: Path) -> None:
    path = make_mirror(tmp_path / "m.db")
    con = sqlite3.connect(path)
    con.execute("DROP TABLE m_prices")
    con.commit()
    con.close()
    got = here(path, "SELECT price_asof('VTI', 'USD', '2026-12-31')")
    assert got == MirrorUnavailable("not_a_mirror", "the file has no table m_prices")


def test_a_fault_of_ours_is_raised_not_called_the_statements(mirror: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: Any) -> Any:
        raise ZeroDivisionError

    monkeypatch.setattr(query, "price_index", broken)
    with pytest.raises(ZeroDivisionError):
        here(mirror, "SELECT price_asof('VTI', 'USD', '2026-12-31')")
