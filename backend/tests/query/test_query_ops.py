"""`query.sql` and `query.schema` (S0228; BL-0365; ADR-0016; `design/specs/shared-layer.md` §5 item 2).

Spec: §5 ("`query.sql {sql, params}` (POST) over the one `QueryRunner`, returning `{columns, rows, truncated}`, and
`query.schema`, generated from `surface.toml`"), §2.1 and §2.3 (a query with free text is `transport="post"`, served as
POST with `x-ft-writes: none`), BL-0365 (the open workspace's container, one pin per request, the answer encoded on the
worker thread, the served generation raising the floor), ADR-0016 (the one hardened runner: its refusals), INV-06 (no
float parameter), INV-23 (no SQL text or parameter in the log), mirror `README.md` "Three layers" (the public views
are `r_<name>` with the `user_sql` columns). The mirror is a synthetic one built from the build's DDL
(`tests/mirror/support.py`); the workspace container is the product's. Each refusal sits beside the query that must
pass (EP-29).
"""

from __future__ import annotations

import sqlite3
import threading
import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.main import REGISTRY
from app.query.operations import BLOB, NOTES
from app.query.surface_gen import TABLES
from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from tests.api.support import FakeContainer, FixedAccess, body, client, create_app
from tests.mirror.support import DDL, META, POSTINGS, make_mirror, publish, starve, unpublish
from tests.ops.test_dispatcher import Everyone

K = WorkspaceKey("000000000000000a")
V1 = "1/sha256:" + "1" * 64
V2 = "2/sha256:" + "2" * 64
GEN1 = "gen-1-" + "a" * 16 + ".db"
GEN2 = "gen-2-" + "b" * 16 + ".db"
URL = f"/api/w/{K}/ops/query.sql"
SCHEMA_URL = "/api/ops/query.schema"
REPO = Path(__file__).resolve().parents[3]


class Rig:
    def __init__(self, tmp: Path) -> None:
        from app.mirror.files import mirror_dir

        self.folder = Path(mirror_dir(tmp / "cache", K))
        self.folder.mkdir(parents=True)
        for name, version in ((GEN1, V1), (GEN2, V2)):
            make_mirror(self.folder / name, meta=[(k, version if k == "ledger_version" else v) for k, v in META])
        publish(self.folder, GEN1)
        self.floors = GenerationFloors(Everyone())
        self.container = FakeContainer(FixedAccess(Open(K)))
        self.container.containers[K] = WorkspaceContainer(K, str(self.folder), self.floors)

    def post(self, sql: str, params: dict[str, Any] | None = None, **kw: Any) -> Any:
        payload: dict[str, Any] = {"sql": sql, **({"params": params} if params is not None else {}), **kw}
        return client(create_app(lambda: self.container), raise_app_exceptions=False).request("POST", URL, json=payload)

    def swap(self, name: str) -> None:
        publish(self.folder, name)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def refusal(response: Any) -> tuple[int, str, Any]:
    error = body(response)["error"]
    return response.status_code, error["code"], error["details"]


# -- query.sql: the answer ---------------------------------------------------------------------------------------------


@pytest.mark.op("query.sql")
@pytest.mark.cap("CAP-DATA-MIRROR")
def test_a_select_answers_its_columns_rows_and_the_pinned_generations_version(rig: Rig) -> None:
    r = rig.post(
        "SELECT account, amount, posting_id, CAST(amount AS REAL) AS approx, NULL AS absent FROM r_postings"
        " WHERE currency = :c ORDER BY posting_id",
        {"c": "INR"},
    )
    assert r.status_code == 200, r.text
    answer = body(r)
    data = answer["data"]
    assert data["columns"] == ["account", "amount", "posting_id", "approx", "absent"]
    assert data["rows"][0] == ["Assets:Bank", "-10.50", 1, -10.5, None]  # amounts stay the ledger's text (INV-06)
    assert len(data["rows"]) == len(POSTINGS)
    assert data["truncated"] is None
    assert (answer["meta"]["workspace_id"], answer["meta"]["ledger_version"]) == (K, V1)


def test_a_query_that_passes_the_row_cap_says_so(rig: Rig) -> None:
    data = body(rig.post("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT i FROM n"))["data"]
    assert data["truncated"] == "rows"
    assert len(data["rows"]) == 10_000


def test_the_next_query_reads_the_new_generation_and_raises_the_floor(rig: Rig) -> None:
    assert body(rig.post("SELECT 1"))["meta"]["ledger_version"] == V1
    rig.swap(GEN2)
    assert body(rig.post("SELECT 1"))["meta"]["ledger_version"] == V2
    assert rig.floors.floor(K) == 2


def test_a_v022_table_name_is_read_too(rig: Rig) -> None:
    assert body(rig.post("SELECT COUNT(*) FROM postings"))["data"]["rows"] == [[len(POSTINGS)]]


# -- query.sql: refusals -----------------------------------------------------------------------------------------------


@pytest.mark.error_code("QUERY_REFUSED")
@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        ("PRAGMA table_info(m_postings)", "not_allowed"),
        ("ATTACH DATABASE 'x.db' AS x", "not_allowed"),
        ("DELETE FROM m_postings", "not_allowed"),
        ("SELECT load_extension('x')", "not_allowed"),
        ("SELEC 1", "invalid"),
        ("SELECT * FROM no_such_table", "invalid"),
        ("SELECT 1; SELECT 2", "invalid"),
        ("SELECT :missing", "invalid"),
        ("SELECT randomblob(300000)", "too_large"),
    ],
)
def test_a_query_the_runner_refuses_is_query_refused_with_its_reason(rig: Rig, sql: str, reason: str) -> None:
    status, code, details = refusal(rig.post(sql))
    assert (status, code, details["reason"]) == (422, "QUERY_REFUSED", reason)
    assert details["message"]


def test_a_blob_cell_is_refused_with_a_hint(rig: Rig) -> None:
    status, code, details = refusal(rig.post("SELECT x'00ff' AS b"))
    assert (status, code, details) == (422, "QUERY_REFUSED", {"reason": "invalid", "message": BLOB})
    assert body(rig.post("SELECT hex(x'00ff')"))["data"]["rows"] == [["00FF"]]


@pytest.mark.parametrize(
    "payload",
    [
        {"sql": "SELECT :x", "params": {"x": 1.5}},  # money is text (INV-06)
        {"sql": "SELECT :x", "params": {"x": True}},
        {"sql": "SELECT :x", "params": {"x": [1]}},
        {"sql": ""},
        {"params": {}},
        {"sql": "SELECT 1", "extra": 1},
    ],
)
def test_an_input_outside_the_model_is_validation_failed(rig: Rig, payload: dict[str, Any]) -> None:
    r = client(create_app(lambda: rig.container), raise_app_exceptions=False).request("POST", URL, json=payload)
    assert (r.status_code, body(r)["error"]["code"]) == (422, "VALIDATION_FAILED")


def test_int_text_and_null_parameters_are_bound(rig: Rig) -> None:
    data = body(rig.post("SELECT :i, :t, :n", {"i": 2**62, "t": "Assets:Bank", "n": None}))["data"]
    assert data["rows"] == [[2**62, "Assets:Bank", None]]


@pytest.mark.error_code("MIRROR_UNAVAILABLE")
def test_no_published_mirror_is_gone_and_sqlite_out_of_its_heap_is_busy(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    unpublish(rig.folder)
    assert refusal(rig.post("SELECT 1")) == (503, "MIRROR_UNAVAILABLE", {"reason": "gone"})
    publish(rig.folder, GEN1)
    starve(monkeypatch, at="connect")
    assert refusal(rig.post("SELECT 1")) == (503, "MIRROR_UNAVAILABLE", {"reason": "busy"})


def test_no_sql_text_or_parameter_reaches_the_log(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    marker = "Expenses:Private-Clinic"
    rig.post(f"SELECT '{marker}' AS a, :p", {"p": marker})
    rig.post(f"SELEC '{marker}'")
    starve(monkeypatch, at="connect")
    rig.post(f"SELECT '{marker}'", {"p": marker})
    assert rig.container.log.lines  # the unavailable read is logged
    assert marker not in repr(rig.container.log.lines)


def test_the_query_and_the_answers_json_run_off_the_event_loop(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.mirror import query as query_module

    loop_thread = threading.current_thread().name
    seen: list[str] = []
    real = query_module.QueryRunner.run_user_sql

    def run(self: Any, *args: Any, **kw: Any) -> Any:
        seen.append(threading.current_thread().name)
        return real(self, *args, **kw)

    monkeypatch.setattr(query_module.QueryRunner, "run_user_sql", run)
    assert rig.post("SELECT 1").status_code == 200
    assert seen
    assert seen[0] != loop_thread


def test_query_sql_is_a_post_that_writes_nothing(rig: Rig) -> None:
    op = create_app(lambda: rig.container).openapi()["paths"]["/api/w/{ws}/ops/query.sql"]
    assert set(op) == {"post"}
    assert (op["post"]["x-ft-scope"], op["post"]["x-ft-writes"]) == ("ledger", "none")


# -- query.schema ------------------------------------------------------------------------------------------------------


@pytest.mark.op("query.schema")
def test_the_schema_lists_every_public_view_with_its_documented_columns(rig: Rig) -> None:
    r = client(create_app(lambda: rig.container)).get(SCHEMA_URL)
    assert r.status_code == 200, r.text
    answer = body(r)
    data = answer["data"]
    assert answer["meta"]["workspace_id"] is None
    assert answer["meta"]["ledger_version"] is None
    assert data["notes"] == list(NOTES)
    tables = {t["name"]: t for t in data["tables"]}
    postings = {c["name"]: c for c in tables["r_postings"]["columns"]}
    assert postings["amount"]["type"] == "TEXT"
    assert postings["amount"]["format"] == "decimal"
    assert postings["amount"]["sign"]
    assert postings["posting_id"]["sign"] is None


def test_the_schema_is_the_specs_user_sql_surface() -> None:
    """Generated from surface.toml: every table with a `user_sql` column, as `r_<name>`, those columns in order."""
    spec = tomllib.loads((REPO / "design/specs/mirror/surface.toml").read_text(encoding="utf-8"))
    expected = {
        "r_" + t["name"]: [c["name"] for c in t.get("column", []) if c["user_sql"]]
        for t in spec["table"]
        if any(c["user_sql"] for c in t.get("column", []))
    }
    assert {t.name: [c.name for c in t.columns] for t in TABLES} == expected


def test_every_view_and_column_the_schema_names_is_readable_in_a_built_mirror(tmp_path: Path) -> None:
    """The build's own DDL (`contracts/mirror-ddl.sql`) has each view with each column, in that order."""
    con = sqlite3.connect(tmp_path / "m.db")
    try:
        con.executescript(DDL.read_text(encoding="utf-8"))
        for table in TABLES:
            cursor = con.execute(f'SELECT * FROM "{table.name}" LIMIT 0')  # noqa: S608 (names from the generated surface)
            assert [d[0] for d in cursor.description] == [c.name for c in table.columns], table.name
    finally:
        con.close()


# -- S1016 (broad review A-7, R-3): the notes never advise a float sum as the way to total amounts -----------------

FLOAT_EXAMPLE = ("10.10", "20.20", "0.10", "0.20")


def test_S1016_the_notes_say_a_real_sum_is_approximate_at_every_size_and_name_the_exact_totals() -> None:
    """Must not pass: the base's note ("SUM(CAST(...)) is approximate beyond about 15 significant digits"), which reads
    as exact for everyday amounts. The note's worked example is SQLite's own answer, and every exact place it names
    exists: a view's column in the query surface, an operation in the registry."""
    notes = " ".join(NOTES)
    assert "beyond about 15 significant digits" not in notes
    assert "approximate at every size" in notes
    con = sqlite3.connect(":memory:")
    try:
        union = " UNION ALL ".join("SELECT ? AS a" for _ in FLOAT_EXAMPLE)
        [(total,)] = con.execute(f"SELECT SUM(CAST(a AS REAL)) FROM ({union})", FLOAT_EXAMPLE).fetchall()  # noqa: S608
    finally:
        con.close()
    exact = sum((Decimal(a) for a in FLOAT_EXAMPLE), Decimal(0))
    assert str(exact) == "30.60"
    assert repr(total) != "30.6"  # the float sum misses the exact one
    assert repr(total).endswith("998")
    example = f"over {', '.join(FLOAT_EXAMPLE[:-1])} and {FLOAT_EXAMPLE[-1]}"
    assert f"{example} does not give 30.6 but a number ending in ...998" in notes
    columns = {(t.name, c.name) for t in TABLES for c in t.columns}
    for view, column in (
        ("r_account_balances", "balance"),
        ("r_running_balances", "units"),
        ("r_commodities", "display_precision"),
    ):
        assert f"{view}.{column}" in notes
        assert (view, column) in columns
    names = {op.name for op in REGISTRY.ops}
    for name in ("accounts.balances", "transactions.totals"):
        assert name in notes
        assert name in names


def test_s1048_the_assistants_query_is_capped_as_an_ai_apps_is(rig: Rig) -> None:
    """S1048 (BL-1138; verifier F3, mutant M7): the built-in assistant is an AI caller (`is_ai_caller`), so its answer
    is capped at `AGENT_MAX_ROWS`, as an AI app's; the window's is not."""
    import asyncio

    from anyio import to_thread

    from app.ops.dispatcher import Dispatcher
    from app.platform.callers import WINDOW, Caller
    from app.query.operations import AGENT_MAX_ROWS

    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)
    payload = {"sql": "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n LIMIT 1005) SELECT i FROM n"}

    def rows(caller: Caller) -> int:
        envelope = asyncio.run(dispatcher.call("query.sql", K, payload, caller)).envelope
        data: Any = envelope.data
        return len(data.rows)

    assert rows(Caller("assistant", None, "chat-1")) == AGENT_MAX_ROWS
    assert rows(WINDOW) == 1005
