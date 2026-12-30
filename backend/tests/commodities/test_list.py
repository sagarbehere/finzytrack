"""`commodities.list` (S1055, A-transactions TS15; `design/specs/verticals/A-transactions.md` B.2.2).

Spec: B.2.2's row: `{cursor?}` in, "the declared commodities (`commodity` directives) and those used in postings, by
name", `CURSOR_STALE`. The rows are the mirror's `commodities` table (`design/specs/mirror/surface.toml`: one row per
code, declared or used as a posting's units, cost or price currency, in a `price` directive or a `balance` check), so
B.2.2's two sources are a subset of what is answered. A code is answered exactly as the ledger writes it: no case
folding, no merging, no split into currencies and securities (S1055's brief, inference 1). The synthetic suite writes
`m_commodities` rows as the build does; the real-engine test checks the build's rule on one small invented ledger.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app import main
from app.ops.paging import MAX_CURSOR_CHARS
from app.platform.errors import ErrorCode
from app.workspaces.access import Unknown
from tests.api.support import FakeContainer, FixedAccess, create_app
from tests.mcp.support import Agent
from tests.ops.operations_real_engine_support import LINEAGE
from tests.transactions.support import GEN2, Rig, refusal
from tests.transactions.totals_oracle_support import call, running

pytestmark = [pytest.mark.op("commodities.list"), pytest.mark.cap("CAP-UI-PICKERS")]

# written in no order, two codes that differ only in case, and the longest code Beancount's grammar allows (24)
CODES: list[tuple[str, int | None]] = [
    ("VTI", 0),
    ("EUR", 2),
    ("eur", None),
    ("INR", 2),
    ("A" + "B" * 23, None),
    ("USD", 2),
]


def codes(data: dict[str, Any]) -> list[str]:
    return [c["code"] for c in data["items"]]


def test_every_commodity_by_code_exactly_as_written(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [], commodities=CODES)
    data = rig.get("commodities.list")["data"]
    # by code (the bytes' order, as SQLite's BINARY collation sorts: upper case before lower case)
    assert codes(data) == sorted(c for c, _ in CODES)
    assert data["items"][0] == {"code": "AB" + "B" * 22}
    assert (data["next_cursor"], data["prev_cursor"], data["total"]) == (None, None, None)


def test_an_empty_ledger_has_no_commodities(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [])
    data = rig.get("commodities.list")["data"]
    assert (data["items"], data["next_cursor"]) == ([], None)


@pytest.mark.parametrize("limit", [1, 2, 4, 5])
def test_pages_walk_every_code_once_in_order(tmp_path: Path, limit: int) -> None:
    rig = Rig(tmp_path, [], commodities=CODES)
    seen: list[str] = []
    params: dict[str, Any] = {"limit": limit}
    for _ in range(len(CODES) + 1):
        page = rig.get("commodities.list", **params)["data"]
        assert len(page["items"]) <= limit
        seen += codes(page)
        if page["next_cursor"] is None:
            break
        assert len(page["next_cursor"]) <= MAX_CURSOR_CHARS
        params = {"limit": limit, "cursor": page["next_cursor"]}
    assert seen == sorted(c for c, _ in CODES)


def test_the_limit_is_bounded(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [], commodities=CODES)
    assert len(rig.get("commodities.list", limit=1000)["data"]["items"]) == len(CODES)
    assert refusal(rig.request("commodities.list", limit=1001))[1] == ErrorCode.VALIDATION_FAILED
    assert refusal(rig.request("commodities.list", limit=0))[1] == ErrorCode.VALIDATION_FAILED


@pytest.mark.error_code("CURSOR_STALE")
def test_a_cursor_of_an_older_ledger_is_stale_and_its_restart_reads_on(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [], commodities=CODES)
    first = rig.get("commodities.list", limit=2)["data"]
    rig.swap(GEN2)
    status, code, details = refusal(rig.request("commodities.list", limit=2, cursor=first["next_cursor"]))
    assert (status, code) == (409, ErrorCode.CURSOR_STALE)
    again = rig.get("commodities.list", limit=2, cursor=details["restart_cursor"])["data"]
    assert codes(again) == sorted(c for c, _ in CODES)[2:4]


@pytest.mark.error_code("CURSOR_MISMATCH")
def test_a_cursor_of_another_list_is_a_mismatch(tmp_path: Path) -> None:
    rig = Rig(
        tmp_path, [], accounts=[("Assets:A", "Assets", "2020-01-01", None), ("Assets:B", "Assets", "2020-01-01", None)]
    )
    other = rig.get("accounts.list", limit=1)["data"]["next_cursor"]
    assert refusal(rig.request("commodities.list", cursor=other))[1] == ErrorCode.CURSOR_MISMATCH


def test_an_ai_app_sees_it_as_a_read_only_tool() -> None:
    container = FakeContainer(FixedAccess(Unknown()), agents=True)
    listed = {t["name"]: t for t in Agent(create_app(lambda: container, routers=())).result("tools/list")["tools"]}
    tool = listed["commodities_list"]
    assert tool["annotations"]["readOnlyHint"] is True
    assert tool["annotations"]["destructiveHint"] is False


LEDGER = """option "operating_currency" "EUR"

2020-01-01 commodity GBP
2020-01-01 open Assets:Bank EUR
2020-01-01 open Assets:Broker
2020-01-01 open Assets:Cash CHF
2020-01-01 open Equity:Opening
2020-01-01 open Assets:Vault

2020-02-01 * "Opening"
  Assets:Bank  100.00 EUR
  Equity:Opening

2020-03-01 * "Buy"
  Assets:Broker  2 VTI {50.00 USD}
  Assets:Bank   -90.00 EUR @@ 100.00 USD

2020-04-01 price JPY 0.0061 NZD
2020-05-01 balance Assets:Bank 10.00 EUR
2020-05-02 balance Assets:Vault 0 XAU
"""


@pytest.fixture(scope="module")
def user(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    root = tmp_path_factory.mktemp("commodities")
    books = root / "Books"
    books.mkdir()
    (books / "main.beancount").write_text(LEDGER, encoding="utf-8")
    (books / ".finzytrack").mkdir()
    (books / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    with running(books, root) as container:
        yield container


@pytest.mark.needs_process_control
def test_the_built_mirror_lists_declared_and_used_codes_only(user: main.UserContainer) -> None:
    data = call(user, "commodities.list", {}).data
    # declared (GBP), posting units (EUR, VTI), cost and price currency (USD), both sides of a price (JPY, NZD);
    # XAU only in a balance check (S1055 round 1); CHF is named only in an `open`'s currency list: not a commodity
    # the ledger uses (the mirror's rule, stated limit)
    assert [c.code for c in data.items] == ["EUR", "GBP", "JPY", "NZD", "USD", "VTI", "XAU"]
