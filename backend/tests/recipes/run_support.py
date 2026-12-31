"""An open workspace with a published synthetic mirror, for the run's tests (S2514): `Rig.run` calls `dashboards.run` as
the window does, over HTTP; `board` and its steps make small dashboards."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from app.platform.clock import FrozenClock
from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.containers import Checks, GenerationFloors, WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from tests.api.support import FakeContainer, FixedAccess, body, client, create_app
from tests.mirror.support import DDL, META, publish
from tests.ops.dispatcher_support import Everyone

K = WorkspaceKey("000000000000000d")
NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
V1 = "1/sha256:" + "1" * 64
V2 = "2/sha256:" + "2" * 64
GEN1 = "gen-1-" + "a" * 16 + ".db"
GEN2 = "gen-2-" + "b" * 16 + ".db"

type Row = tuple[int, str, str, str, str]
"""(year, account, kind, amount, currency)"""
ROWS: tuple[Row, ...] = (
    (2025, "Income:Salary", "Income", "-900.00", "INR"),
    (2026, "Income:Salary", "Income", "-1000.00", "INR"),
    (2026, "Expenses:Food", "Expenses", "10.50", "INR"),
    (2026, "Expenses:Food", "Expenses", "4.25", "USD"),
)


def make(path: Path, version: str = V1, rows: Sequence[Row] = ROWS, operating: Sequence[str] = ("INR",)) -> None:
    con = sqlite3.connect(path)
    con.executescript(DDL.read_text(encoding="utf-8"))
    con.executemany(
        "INSERT INTO m_postings (posting_id, transaction_ordinal, year, account, account_kind, amount, currency,"
        " transaction_date) VALUES (?, ?, ?, ?, ?, ?, ?, ? || '-03-01')",
        [(i, i, *row, row[0]) for i, row in enumerate(rows, start=1)],
    )
    accounts = sorted({(row[1], row[2]) for row in rows})
    con.executemany("INSERT INTO m_accounts (name, account_kind, open_date) VALUES (?, ?, '2020-01-01')", accounts)
    parents = sorted({(name.partition(":")[0], kind) for name, kind in accounts})
    con.executemany("INSERT INTO m_account_parents (name, account_kind) VALUES (?, ?)", parents)
    con.execute("INSERT INTO m_ledger_options VALUES ('operating_currency', ?)", (json.dumps(list(operating)),))
    meta = [(k, version if k == "ledger_version" else v) for k, v in META]
    con.executemany("INSERT INTO m_meta (key, value) VALUES (?, ?)", meta)
    con.commit()
    con.close()


class Rig:
    def __init__(
        self,
        tmp: Path,
        now: datetime = NOW,
        rows: Sequence[Row] = ROWS,
        build: Callable[[Path], None] | None = None,
        **more: Any,
    ) -> None:
        self.mirror = tmp / "mirror"
        self.mirror.mkdir()
        if build is None:
            make(self.mirror / GEN1, rows=rows, **more)
        else:
            build(self.mirror / GEN1)
        publish(self.mirror, GEN1)
        self.workspace = tmp / "ws"
        self.folder = self.workspace / ".finzytrack" / "dashboards"
        self.folder.mkdir(parents=True)
        self.container = FakeContainer(FixedAccess(Open(K)))
        self.container.agents = True
        self.ws = WorkspaceContainer(
            K,
            str(self.mirror),
            GenerationFloors(Everyone()),
            OpenedLedger(str(self.workspace / "main.beancount"), None, str(self.workspace)),
            Checks(jobs=cast("Any", None), clock=FrozenClock(now), app_local_data=tmp),
        )
        self.container.containers[K] = self.ws

    def write(self, doc: dict[str, Any]) -> None:
        (self.folder / f"{doc['id']}.json").write_text(json.dumps(doc), encoding="utf-8")

    def post(self, op: str, payload: dict[str, Any]) -> Any:
        app = client(create_app(lambda: self.container), raise_app_exceptions=False)
        # escaped, so half a character (a lone surrogate) reaches the server as a client can send it
        text, kind = json.dumps(payload), {"content-type": "application/json"}
        return app.request("POST", f"/api/w/{K}/ops/{op}", content=text.encode("ascii"), headers=kind)

    def run(self, doc: dict[str, Any] | str, **more: Any) -> dict[str, Any]:
        """The answer's data for a document, or for an id."""
        r = self.post("dashboards.run", {("id" if isinstance(doc, str) else "document"): doc, **more})
        assert r.status_code == 200, r.text
        return body(r)["data"]

    def refused(self, doc: dict[str, Any] | str, **more: Any) -> tuple[int, dict[str, Any]]:
        r = self.post("dashboards.run", {("id" if isinstance(doc, str) else "document"): doc, **more})
        return r.status_code, body(r)["error"]

    def card(self, *steps: dict[str, Any], **more: Any) -> dict[str, Any]:
        """The one card of a dashboard of these steps, run."""
        (got,) = self.run(board(card("card", *steps)), **more)["widgets"]
        return got


def sql(sid: str, text: str, **more: Any) -> dict[str, Any]:
    return {"id": sid, "kind": "sql", "sql": text, **more}


def fn(sid: str, name: str, *inputs: str, **args: Any) -> dict[str, Any]:
    return {"id": sid, "kind": "fn", "fn": name, "inputs": list(inputs), **({"args": args} if args else {})}


def many_cells(rows: int, r: str = "x % 100", c: str = "x / 100") -> tuple[dict[str, Any], dict[str, Any]]:
    """Steps that make a pivot of `rows` cells of 1; `r` and `c` say which row and column the row `x` is of."""
    text = (
        f"WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < {rows})"  # noqa: S608 (ours)
        f" SELECT 'r' || ({r}) AS r, 'c' || ({c}) AS c, 1 AS v FROM n"
    )
    args = {"rowField": "r", "columnField": "c", "valueField": "v"}
    return sql("q", text, columns={"v": "number"}), fn("f", "pivot", "q", **args)


CHART: dict[str, Any] = {"type": "chart", "chartType": "bar"}
"""A visualization that names no column, so a test's frame is judged by its steps alone."""


def card(wid: str, *steps: dict[str, Any], **more: Any) -> dict[str, Any]:
    made = {"id": wid, "title": wid, "visualization": CHART, **more}
    return {**made, "steps": list(steps)} if steps else made


def board(*cards: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {
        "schemaVersion": 3,
        "id": "board",
        "title": "Board",
        "layout": {"columns": 12},
        "widgets": list(cards),
        **more,
    }


def codes(card: dict[str, Any]) -> list[str]:
    return [one["code"] for one in card["issues"]]


def said(issue: dict[str, Any]) -> str:
    return issue["template"].format(**issue["args"])
