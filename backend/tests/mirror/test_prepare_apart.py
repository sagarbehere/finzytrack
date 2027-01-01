"""Stage 6's statements prepared in a child process of their own, bounded in time and memory (B-core B.3 stage 6;
S2504 fix round 1: verifier F1, security red team RT-M1 and RT-M2).

Spec: the brief's "a statement this check cannot judge is left to the run and says so (a note), never passed as
checked", and fix round 1's "both a single statement's prepare time and its memory are bounded, and other SQLite users
in the process are never starved; a killed or over-budget statement becomes `SQL_UNCHECKED`, never a pass". The check
sets no progress handler on this prepare (S2512: one could stop a statement half prepared), and its heap limit is
process-wide (the journal's measurements), so a statement's own cost is bounded only in a process of its own. Each
bound sits beside what must still be judged (EP-29): a cheap statement after a costly one is checked as before.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import threading
import time
from typing import Any, override

import pytest

from app.mirror import apart, apart_child
from app.mirror import prepare_apart as prepare_module
from app.mirror.apart import SqlChildren
from app.mirror.prepare_apart import PrepareBudget, prepare_apart
from app.mirror.query import MAX_PRINTF_VALUES, UserSql
from app.mirror.schema_only import Mistake, Passed, Refused, SchemaOnly, Unchecked
from tests.api.support import RecordingLog
from tests.mirror.apart_support import MANY_VALUES, TOO_MANY_VALUES, boot, failures, record_children, values

pytestmark = [pytest.mark.inv("INV-09"), pytest.mark.cap("CAP-DASH-VALIDATION")]


def chain(n: int, *, scalar: bool = False) -> str:
    """A chain of CTEs each reading the one before it twice, which SQLite inlines exponentially while it prepares
    (the red team's p5 and p8 shapes): under 1,500 bytes."""
    body = "(SELECT (SELECT x FROM a{p})+(SELECT x FROM a{p}) x)" if scalar else "(SELECT q.x FROM a{p} q, a{p} r)"
    parts = ["a0 AS NOT MATERIALIZED (SELECT 1 x)"]
    parts += [f"a{i} AS NOT MATERIALIZED " + body.format(p=i - 1) for i in range(1, n)]
    return "WITH " + ",".join(parts) + f" SELECT * FROM a{n - 1}"  # noqa: S608 (a test's text, never run)


def views_chain(n: int) -> str:
    """The verifier's F1 shape: a UNION ALL chain over the widest view."""
    parts = [f"c{i} AS(SELECT*FROM {'r_postings' if i == 0 else f'c{i - 1}'} UNION ALL SELECT*FROM "
             f"{'r_postings' if i == 0 else f'c{i - 1}'})" for i in range(n)]  # fmt: skip
    return "WITH " + ",".join(parts) + f" SELECT*FROM c{n - 1}"


def apart_of(
    *sqls: str,
    inputs: tuple[str, ...] = (),
    budget: PrepareBudget | None = None,
    children: SqlChildren | None = None,
) -> list[object]:
    return list(prepare_apart([(UserSql(s), inputs) for s in sqls], children, budget))


def ok(sql: str, *params: str) -> Passed:
    return Passed(UserSql(sql), params)


# ---------------------------------------------------------------- the same judgement, in a process of its own

CORPUS: list[tuple[str, tuple[str, ...]]] = [
    ("SELECT account, amount FROM r_postings WHERE transaction_date >= :from", ()),
    ("WITH c AS (SELECT 1) SELECT count(*) FROM c", ()),
    ("SELECT currency, dsum(amount) FROM r_postings GROUP BY currency", ()),
    ("PRAGMA table_info(m_postings)", ()),
    ("SELECT 1; SELECT 2", ()),
    ("SELECT load_extension('x')", ()),
    ("VACUUM INTO (SELECT 'x')", ()),
    ("EXPLAIN SELECT 1", ()),
    ("SELECT nope FROM r_postings", ()),
    ("SELEC 1", ()),
    ("SELECT * FROM steps.main", ("main",)),
    ("SELECT * FROM steps.other", ("main",)),
    ("SELECT 1" + " " * 100_000, ()),
    ("SELECT '\ud800'", ()),
    ("SELECT ?", ()),
    ("SELECT ?5", ()),
    ("SELECT :1", ()),
    ("SELECT * FROM pragma_table_info('m_postings')", ()),
    ("   ", ()),
]


def test_each_statement_gets_the_answer_the_schema_only_database_gives() -> None:
    """One judgement: the child prepares on `SchemaOnly`, so its answers are the in-process ones, in order."""
    with SchemaOnly() as db:
        here = [db.prepare(UserSql(s), i) for s, i in CORPUS]
    assert list(prepare_apart([(UserSql(s), i) for s, i in CORPUS])) == here
    assert [x for x in here if isinstance(x, Passed)] == [
        ok(CORPUS[0][0], "from"),
        ok(CORPUS[1][0]),
        ok(CORPUS[2][0]),
    ]  # the corpus holds what passes, not only refusals
    assert {type(x) for x in here} == {Passed, Refused, Mistake, Unchecked}


def test_no_statement_needs_no_child(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_child(*_: object, **__: object) -> object:
        msg = "a child was started for no statement"
        raise AssertionError(msg)

    monkeypatch.setattr(apart.subprocess, "Popen", no_child)
    assert list(prepare_apart([])) == []


# ---------------------------------------------------------------- memory: the child's own heap


@pytest.mark.parametrize(
    "sql",
    [chain(16), chain(24), chain(18, scalar=True), chain(30, scalar=True), views_chain(13), views_chain(20)],
    ids=["cross 16", "cross 24", "scalar 18", "scalar 30", "views 13", "views 20"],
)
def test_a_statement_too_costly_to_prepare_is_unchecked_and_the_next_one_is_checked(sql: str) -> None:
    """Under SQLite's 256 MiB the first shape prepares to SQLite's own mistake in about 1.4 s and 70 MiB; under the
    child's heap every shape is too costly within milliseconds."""
    started = time.monotonic()
    got = apart_of(sql, "SELECT nope FROM r_postings", "SELECT 1")
    assert got == [Unchecked("needs_memory"), Mistake("no such column: nope"), ok("SELECT 1")]
    assert time.monotonic() - started < PrepareBudget().check_s


def test_the_main_process_runs_no_sqlite_of_its_own_while_preparing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The main sidecar's SQLite heap is the app's reads' and the runner's (`QueryLimits`): the check never uses it."""

    def no_connection(*_: object, **__: object) -> object:
        msg = "the check opened SQLite in the main process"
        raise AssertionError(msg)

    monkeypatch.setattr(sqlite3, "connect", no_connection)
    assert apart_of("SELECT 1", chain(18), "PRAGMA x") == [ok("SELECT 1"), Unchecked("needs_memory"), Refused("PRAGMA")]


OTHER_CONNECTION = """
import sqlite3, sys, threading
from app.mirror.prepare_apart import prepare_apart
from app.mirror.query import UserSql
from app.mirror.schema_only import Passed
con = sqlite3.connect(":memory:", check_same_thread=False)
con.execute(f"PRAGMA hard_heap_limit = {256 * 1024 * 1024}")  # the runner's process-wide limit (QueryLimits)
con.execute("CREATE TABLE t(v)")
stop, failures, rounds = threading.Event(), [], [0]
def other():  # the app's own reads and the runner, on their own connection, while a check prepares
    while not stop.is_set():
        try:
            with con:
                con.executemany("INSERT INTO t VALUES (?)", [("x" * 200,)] * 2000)
            con.execute("SELECT count(*) FROM (SELECT v FROM t ORDER BY v)").fetchone()
            con.execute("DELETE FROM t")
            rounds[0] += 1
        except Exception as e:
            failures.append(type(e).__name__)
t = threading.Thread(target=other)
t.start()
answers = list(prepare_apart([(UserSql(sys.argv[1]), ())] * 5))
stop.set()
t.join()
print(len(failures), rounds[0], sum(isinstance(a, Passed) for a in answers))
"""


def test_a_costly_statement_never_starves_another_sqlite_user_of_the_process() -> None:
    """RT-M2: at the base, the red team's shape used up the process-wide 256 MiB heap and the other connection failed
    with MemoryError while it prepared."""
    done = subprocess.run(  # noqa: S603 (this interpreter and a fixed script)
        [sys.executable, "-c", OTHER_CONNECTION, chain(20, scalar=True)],
        capture_output=True,
        text=True,
        timeout=300,
        check=True,
    )
    failures, rounds, passed = map(int, done.stdout.split())
    assert (failures, passed) == (0, 0), done.stdout
    assert rounds > 0


# ---------------------------------------------------------------- the same shapes behind a planned part (BL-2519)

PLANNED_FIRST = "SELECT 1 FROM postings WHERE year = 1 UNION ALL SELECT 1 FROM ("


@pytest.mark.parametrize(
    "sql",
    [chain(16), chain(24), chain(18, scalar=True), chain(30, scalar=True), views_chain(13), views_chain(20)],
    ids=["cross 16", "cross 24", "scalar 18", "scalar 30", "views 13", "views 20"],
)
def test_a_costly_statement_behind_a_where_is_never_a_pass(sql: str) -> None:
    started = time.monotonic()
    got = apart_of(PLANNED_FIRST + sql + ")", "SELECT 1")
    assert got == [Unchecked("needs_memory"), ok("SELECT 1")]
    assert time.monotonic() - started < PrepareBudget().check_s


def test_a_chain_past_sqlites_join_limit_behind_a_where_is_a_mistake() -> None:
    """The brief's second case: 13 levels fit the child's heap, and SQLite then says what is wrong (about 0.1 s; the
    time given is long, so a busy machine changes nothing)."""
    budget = PrepareBudget(statement_s=60, check_s=60)
    assert apart_of(PLANNED_FIRST + chain(13) + ")", budget=budget) == [Mistake("too many FROM clause terms, max: 200")]


# ---------------------------------------------------------------- time: each statement's and the check's


def test_a_statement_past_its_time_is_unchecked_and_the_rest_are_checked_by_a_new_child() -> None:
    """With a heap large enough for the inlining to run long, the statement's own time ends it."""
    budget = PrepareBudget(statement_s=0.5, check_s=60, heap_bytes=1024 * 1024 * 1024)
    started = time.monotonic()
    got = apart_of("SELECT 1", chain(19), "PRAGMA x", "SELECT nope FROM r_postings", budget=budget)
    took = time.monotonic() - started
    assert got == [ok("SELECT 1"), Unchecked("needs_time"), Refused("PRAGMA"), Mistake("no such column: nope")]
    assert took < 5, took  # under this heap the one statement takes about 10.5 s to prepare on its own


def test_the_checks_own_time_ends_every_statement_not_reached() -> None:
    """RT-M1: a recipe of many statements each just under its own time is held by the check's total."""
    budget = PrepareBudget(statement_s=1.5, check_s=2.0, heap_bytes=1024 * 1024 * 1024)
    started = time.monotonic()
    got = apart_of(*(chain(19) + " " * i for i in range(20)), budget=budget)
    took = time.monotonic() - started
    assert got[0] == Unchecked("needs_time")
    assert got[-1] == Unchecked("not_checked")
    assert set(got) <= {Unchecked("needs_time"), Unchecked("not_checked")}
    assert took < 6, took


def test_a_statement_the_checks_end_cuts_is_not_called_costly() -> None:
    """What ended it was the check's time, not its own: it may be cheap, so the note says the check stopped."""
    budget = PrepareBudget(statement_s=60, check_s=1.0, heap_bytes=1024 * 1024 * 1024)
    # chain(20), not chain(24): on a fast Mac the heap ends chain(24) in about 0.9 s, before the check's time (S1069)
    assert apart_of(chain(20), budget=budget) == [Unchecked("not_checked")]


def test_many_cheap_statements_are_all_checked() -> None:
    """The neighbour of the time bounds: the count limits filled with cheap statements are each judged."""
    sqls = [f"SELECT {i}" if i % 2 else f"SELECT nope{i} FROM r_postings" for i in range(2_000)]  # noqa: S608 (a test's text, never run)
    got = apart_of(*sqls)
    assert got[0] == Mistake("no such column: nope0")
    assert got[1] == ok("SELECT 1")
    assert Unchecked("not_checked") not in got
    assert Unchecked("needs_memory") not in got
    assert Unchecked("needs_time") not in got


# ---------------------------------------------------------------- a child that cannot help: never a pass


def test_a_child_that_cannot_start_leaves_every_statement_unchecked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(apart.sys, "executable", "/nonexistent/python")
    log = RecordingLog()
    got = apart_of("SELECT 1", "PRAGMA x", children=SqlChildren(log=log))
    assert got == [Unchecked("not_checked"), Unchecked("not_checked")]
    assert failures(log) == [("prepare", "start_failed")]


def test_a_child_that_ends_before_it_is_ready_leaves_every_statement_unchecked(monkeypatch: pytest.MonkeyPatch) -> None:
    boot(monkeypatch, "sys.exit(3)")
    log = RecordingLog()
    got = apart_of("SELECT 1", "PRAGMA x", children=SqlChildren(log=log))
    assert got == [Unchecked("not_checked"), Unchecked("not_checked")]
    assert failures(log) == [("prepare", "not_ready")]


def test_a_child_that_ends_while_preparing_leaves_that_statement_unchecked(monkeypatch: pytest.MonkeyPatch) -> None:
    """A crash is no answer: the statement it was on is unchecked, and a new child prepares the rest."""
    crash = (
        "from app.mirror import schema_only as s; real = s.SchemaOnly.prepare; "
        "s.SchemaOnly.prepare = lambda db, sql, i: "
        "__import__('os')._exit(9) if '--crash' in sql else real(db, sql, i); "
        "from app.mirror import apart_child; apart_child.prepare()"
    )
    boot(monkeypatch, crash)
    log = RecordingLog()
    got = apart_of("SELECT 1", "SELECT '--crash'", "PRAGMA x", children=SqlChildren(log=log))
    assert got == [ok("SELECT 1"), Unchecked("not_checked"), Refused("PRAGMA")]
    assert failures(log) == [("prepare", "ended")]


def test_an_answer_longer_than_a_line_may_be_is_out_of_step_never_shifted(monkeypatch: pytest.MonkeyPatch) -> None:
    """V2-F1, RT2-L1: a line cut at `MAX_LINE` would have been read as two answers, every later one a statement off.
    The cut line ends that child: its statement is unchecked, and a new child prepares the rest in step."""
    long = (
        "from app.mirror import schema_only as s; real = s.SchemaOnly.prepare; "
        "s.SchemaOnly.prepare = lambda db, sql, i: "
        "s.Refused('x' * (1024 * 1024 + 10)) if '--long' in sql else real(db, sql, i); "
        "from app.mirror import apart_child; apart_child.prepare()"
    )
    boot(monkeypatch, long)
    log = RecordingLog()
    got = apart_of("SELECT 1", "SELECT '--long'", "SELECT 2", "PRAGMA x", children=SqlChildren(log=log))
    assert got == [ok("SELECT 1"), Unchecked("not_checked"), ok("SELECT 2"), Refused("PRAGMA")]
    assert failures(log) == [("prepare", "out_of_step")]


def test_an_answer_for_another_statement_is_out_of_step(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each answer names the statement it answers; one that names another is never taken for this one."""
    skew = (
        "from app.mirror import apart_child as a; real = a._send; "
        "a._send = lambda at, *w: real(7 if at == 1 else at, *w); "
        "a.prepare()"
    )
    boot(monkeypatch, skew)
    log = RecordingLog()
    got = apart_of("SELECT 1", "PRAGMA x", "SELECT nope FROM r_postings", children=SqlChildren(log=log))
    assert got == [ok("SELECT 1"), Unchecked("not_checked"), Mistake("no such column: nope")]
    assert failures(log) == [("prepare", "out_of_step")]


# ---------------------------------------------------------------- children at once (RT2-L2)


def test_a_check_waits_for_a_place_only_within_its_own_time() -> None:
    children = SqlChildren(limit=1)
    assert children.take(0)  # another check holds the only place
    started = time.monotonic()
    got = apart_of("SELECT 1", "PRAGMA x", budget=PrepareBudget(check_s=0.5), children=children)
    assert got == [Unchecked("not_checked"), Unchecked("not_checked")]
    assert time.monotonic() - started < 3
    children.give()
    assert apart_of("SELECT 1", "PRAGMA x", children=children) == [ok("SELECT 1"), Refused("PRAGMA")]


def test_no_more_children_live_at_once_than_the_places(monkeypatch: pytest.MonkeyPatch) -> None:
    alive: set[int] = set()
    peak = [0]
    lock = threading.Lock()
    real = subprocess.Popen

    class Counted(real):  # type: ignore[misc,valid-type]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            with lock:
                alive.add(self.pid)
                peak[0] = max(peak[0], len(alive))

        @override
        def wait(self, timeout: float | None = None) -> int:
            code = super().wait(timeout)
            with lock:
                alive.discard(self.pid)
            return code

    monkeypatch.setattr(apart.subprocess, "Popen", Counted)
    children = SqlChildren(limit=2)
    answers: list[list[object]] = []

    def one() -> None:
        answers.append(apart_of("SELECT 1", chain(18, scalar=True), "PRAGMA x", children=children))

    threads = [threading.Thread(target=one) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak[0] == 2
    assert alive == set()
    assert answers == [[ok("SELECT 1"), Unchecked("needs_memory"), Refused("PRAGMA")]] * 6


def test_a_place_count_below_one_is_refused() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        SqlChildren(limit=0)


@pytest.mark.parametrize(
    "line",
    [
        b"not json\n",
        b'{"a": 1}\n',
        b'[0, "refused"]\n',
        b'[0, "unchecked", "fine"]\n',
        b'[0, "prepared", 1]\n',
        b'[0, "Prepared"]\n',
        b'[0, "prepared", "\\ud800"]\n',
        b'["0", "prepared"]\n',
        b'[false, "prepared"]\n',
        b'[1, "prepared"]\n',
        b'["prepared"]\n',
        b"[]\n",
        b"[0]\n",
        b"[1e99999999999999999999999]\n",
        pytest.param(b"[" * 100_000 + b"\n", id="a deep list"),
    ],
)
def test_an_answer_that_is_not_one_of_ours_is_none(line: bytes) -> None:
    assert prepare_module._decode(line, 0, UserSql("SELECT 1")) is None  # pyright: ignore[reportPrivateUsage]


def test_each_answer_of_ours_is_read_back() -> None:
    for prepared in (
        ok("SELECT 1"),
        ok("SELECT 1", "a", "prepared", "नाम"),
        Refused("PRAGMA"),
        Mistake("no such table: x"),
        Unchecked("reads_step"),
    ):
        wire = json.dumps([5, *apart_child._judged(prepared)]).encode() + b"\n"  # pyright: ignore[reportPrivateUsage]
        assert prepare_module._decode(wire, 5, UserSql("SELECT 1")) == prepared  # pyright: ignore[reportPrivateUsage]


# ---------------------------------------------------------------- printf's values (S2514 fix round 3, RT3-M1)


def test_printf_takes_a_hundred_values_and_every_other_function_what_sqlite_gives_it() -> None:
    """The owner, 2026-12-30: "keep our printf version and limit it to 100 values"."""
    assert MAX_PRINTF_VALUES == 100
    assert apart_of(*MANY_VALUES) == [Mistake(TOO_MANY_VALUES)] * len(MANY_VALUES)
    fine = [
        f"SELECT printf('%s', {values(100)}), FORMAT('%s', {values(100)}), printf(), format('a')",
        f"SELECT printf('%s', {values(99)}, printf('%s', {values(100)}))",
        *(f"SELECT {name}({values(200)})" for name in ("json_array", "json_object", "coalesce", "max", "min")),
        "SELECT 'printf(' || " + " || ".join(["','"] * 150),
    ]
    assert apart_of(*fine) == [ok(sql) for sql in fine]


# ---------------------------------------------------------------- nothing left behind


def test_every_child_has_ended_when_the_answers_are_given(monkeypatch: pytest.MonkeyPatch) -> None:
    started = record_children(monkeypatch)
    budget = PrepareBudget(statement_s=0.5, check_s=60, heap_bytes=1024 * 1024 * 1024)
    apart_of("SELECT 1", chain(19), "SELECT 2", budget=budget)
    assert len(started) == 2  # the first ended at the costly statement, the second prepared the rest
    assert all(p.returncode is not None for p in started)


@pytest.mark.parametrize(("heap", "said"), [(PrepareBudget().heap_bytes, "needs_memory"), (1 << 62, "not_checked")])
def test_a_lack_of_the_machines_own_memory_is_not_the_statements(
    monkeypatch: pytest.MonkeyPatch, heap: int, said: str
) -> None:
    """S2535. Must not pass: a statement called too large, and kept as that, because the computer had no memory left
    just then (here: no machine has the second heap); SQLite says the same of its own limit and of the system's."""

    class Starved:
        def __init__(self, _limits: object) -> None: ...
        def __enter__(self) -> Starved:
            return self

        def __exit__(self, *_: object) -> None: ...
        def prepare(self, _sql: object, _inputs: object) -> Unchecked:
            return Unchecked("needs_memory")

    sent: list[tuple[object, ...]] = []
    monkeypatch.setattr(apart_child, "SchemaOnly", Starved)
    monkeypatch.setattr(apart_child, "_send", lambda *wire: sent.append(wire))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    monkeypatch.setattr(sys, "argv", ["child", str(heap)])
    request: list[Any] = [0, "SELECT 1", []]
    apart_child._prepare(iter([request]))  # pyright: ignore[reportPrivateUsage]
    assert sent == [("ready",), (0, "unchecked", said)]
