"""One good dashboard to break, and what stays the same of its other cards (S2524)."""

from __future__ import annotations

import json
from typing import Any, cast

from tests.api.support import body, client, create_app
from tests.mcp.support import Agent, data_of
from tests.recipes.run_support import K, Rig, board, card, fn, sql

SPENT = "SELECT account, amount, currency FROM r_postings WHERE account_kind = 'Expenses' ORDER BY posting_id"
FLOW = {"measure": "flow", "by": ["account", "payee", "tag", "meta.city"], "accounts": {"kind": ["Expenses"]}}
SERIES = {
    "measure": ["balance", "flow"],
    "by": ["period", "account", "currency"],
    "account_level": 1,
    "every": "week",
    "from": "2026-01-01",
    "to": "2026-12-31",
    "as_of": "2026-12-31",
    "accounts": {"kind": ["Assets"], "under": ["Assets"], "not_under": ["Assets:Cash"], "include_closed": False},
    "future": "include",
    "sign": "negated",
    "zeros": "keep",
}
"""Every key of a `ledger` step but one, over more periods than are read by the index."""
OWN = {"measure": "balance", "accounts": {"under": ["Assets:Bank:Checking"], "self_only": True}, "future": "exclude"}
MENU = {"type": "select", "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}], "default": "a"}


LINK = {"page": "transactions", "query": {"account": "{{row.account}}"}}
ACCOUNTS = {"name": "acc", "type": "select", "optionsFrom": "accounts", "allowAll": True, "default": "*"}
YEARS = {"name": "y", "type": "select", "options": {"$gen": "yearRange", "count": 3}, "default": 2026}


def good() -> dict[str, Any]:
    """Thirteen cards of every kind a run has: SQL, a function, sums made a pivot, a `ledger` step, a shared step,
    parameters, a period, help that asks for lines, a menu, links and options. Any of them may be the one that
    breaks."""
    table = {
        "type": "table",
        "columns": [
            {
                "key": "account",
                "label": "Account",
                "link": {"page": "transactions", "query": {"account": "{{row.account}}"}},
            },
            {"key": "amount", "label": "Amount", "format": "currency", "currencyField": "currency"},
        ],
        "emptyText": "Nothing in {{params.year}}",
    }
    chart = {"type": "chart", "chartType": "bar", "options": {"legend": {"show": True}, "series": [{"type": "bar"}]}}
    typed = {"amount": "money:currency"}
    cards = [
        card("plain", sql("s", "SELECT 1 AS n"), area="1 / 1 / 2 / 3"),
        card(
            "rich",
            sql("s", f"{SPENT.replace('ORDER', 'AND year = :year ORDER')}", columns=typed),
            fn("top", "limit", "s", count=2),
            area="1 / 3 / 2 / 5",
            title="Spent in {{params.year}}",
            helpText="{{params.pick}}: {{lines.negated}}",
            description="What was spent",
            params=[
                {"name": "pick", "label": "Pick", **MENU},
                {"name": "acc", "type": "select", "optionsFrom": "accounts", "allowAll": True, "default": "*"},
            ],
            period={"year": "year"},
            output="top",
            visualization=table,
        ),
        card("figures", {"id": "s", "kind": "ledger", "ledger": FLOW}, area="1 / 5 / 2 / 7", visualization=table),
        card("shared", output="all", area="1 / 7 / 2 / 9", visualization=chart),
        card("both", fn("few", "limit", "all", count=1), area="2 / 1 / 3 / 3", helpText="{{params.year}}"),
        card(
            "menu",
            sql("s", "SELECT :pick AS picked"),
            area="2 / 3 / 3 / 5",
            params=[
                {"name": "pick", **MENU},
                YEARS,
            ],
        ),
        card("series", {"id": "s", "kind": "ledger", "ledger": SERIES}, area="3 / 1 / 4 / 3"),
        card("own", {"id": "s", "kind": "ledger", "ledger": OWN}, area="3 / 3 / 4 / 5", helpText="{{lines.negated}}"),
        card("bounded", sql("s", "SELECT :top AS n"), area="3 / 5 / 4 / 7"),
        card("dated", sql("s", "SELECT :period_from AS n"), area="3 / 7 / 4 / 9", helpText="{{period.to}}"),
        card("wrong", sql("s", "SELECT nope FROM r_postings"), area="2 / 5 / 3 / 7"),
        card("asks", sql("s", "SELECT :unset AS n"), area="2 / 7 / 3 / 9"),
        card(
            "sums",
            sql("s", SPENT, columns=typed),
            fn("g", "groupBy", "s", key=["account", "currency"], sum=["amount"]),
            fn("p", "pivot", "g", columnField="currency", sortRowsBy="label_asc"),
            area="4 / 1 / 5 / 3",
            visualization={"type": "pivot", "showRowTotals": True},
        ),
    ]
    return board(
        *cards,
        params=[
            {"name": "year", "type": "number", "default": {"$gen": "currentYear"}},
            {"name": "unset", "label": "Unset", "type": "number"},
            {
                "name": "top",
                "type": "number",
                "default": 2,
                "minParam": "year",
                "showWhen": {"param": "year", "equals": 1},
            },
        ],
        period={"year": "year"},
        steps=[sql("all", SPENT, columns=typed)],
    )


ASKED: dict[str, Any] = {"params": {"year": 2026}, "widget_params": {"rich": {"pick": "b"}, "menu": {"pick": "b"}}}
"""What the page sends: the choices its address holds."""
READERS = {
    ("params", 0): {"rich", "both", "dated", "figures"},
    ("params", 1): {"asks"},
    ("params", 2): {"bounded"},
    ("steps", 0): {"shared", "both"},
}
"""The cards that read each part they share, written from `good` by hand."""


def without_places(found: dict[str, Any], lists: list[Any]) -> dict[str, Any]:
    """A card, or the answer's own parameters, with each option list in place of its number."""
    params = [{**one, "options": None if one["options"] is None else lists[one["options"]]} for one in found["params"]]
    return {**found, "params": params}


def cards_of(answer: dict[str, Any]) -> list[dict[str, Any]]:
    """The cards, without the line and the column of an issue: they are places in the file's text, whose other lines
    are the broken card's."""
    cards = [without_places(one, answer["option_lists"]) for one in answer["widgets"]]
    unplaced = {"line": None, "column": None}
    return [{**one, "issues": [{**said, **unplaced} for said in one["issues"]]} for one in cards]


def own_of(answer: dict[str, Any]) -> dict[str, Any]:
    """What the answer says of the dashboard itself."""
    left = {k: v for k, v in answer.items() if k not in ("widgets", "option_lists")}
    return without_places(left, answer["option_lists"])


def but(found: list[Any], *left_out: int) -> list[Any]:
    return [one for i, one in enumerate(found) if i not in left_out]


def read(rig: Rig, op: str, **params: str) -> dict[str, Any]:
    """`dashboards.get`, `dashboards.list` or `dashboard_themes.list` as the window asks for them."""
    app = client(create_app(lambda: rig.container), raise_app_exceptions=False)
    r = app.request("GET", f"/api/w/{K}/ops/{op}", params=params)
    assert r.status_code == 200, r.text
    return cast("dict[str, Any]", body(r)["data"])


def served(rig: Rig, fid: str = "board") -> dict[str, Any]:
    """`dashboards.get`, its document parsed."""
    got = read(rig, "dashboards.get", id=fid)
    return {**got, "document": None if got["document"] is None else json.loads(got["document"], parse_float=str)}


def bare(value: Any) -> Any:
    """An AI app's answer, each marked text bare."""
    if isinstance(value, dict):
        pairs = cast("dict[str, Any]", value)
        return pairs["untrusted"] if pairs.keys() == {"untrusted"} else {k: bare(v) for k, v in pairs.items()}
    return [bare(one) for one in cast("list[Any]", value)] if isinstance(value, list) else value


def ran_as_agent(rig: Rig, doc: dict[str, Any], **more: Any) -> dict[str, Any]:
    app = create_app(lambda: rig.container)
    return cast(
        "dict[str, Any]", bare(data_of(Agent(app).call("dashboards_run", {"workspace": K, "document": doc, **more})))
    )
