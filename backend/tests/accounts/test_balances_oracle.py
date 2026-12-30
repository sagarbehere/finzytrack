"""`accounts.balances` against Beancount's own sums (S0324; Full weight: money; INV-02; A-accounts B.5: "the
`bean-query` oracle (custom roots, multi-file, a pad, pending lines, sub-accounts, closed accounts)").

The corpus is `corpora/vectors/balances/`: synthetic ledgers, each a folder with `main.beancount` and what it includes
(a multi-file household with a pad and its check, a pending transaction and a posting's own `!` in a cleared one,
own postings on a parent, a closed account holding money, a lot at cost, a scheduled line after today, documents,
`option "display_precision"`; a ledger with custom root names; the finance red team's `tree`: unopened parents, plugin
opens and closes, a lot sold with `{}`, accounts closed after an earlier `as_of`), and `cases.toml`, each case an input.
`scripts/oracle/gen_balances_vectors.py` ran bean-query for **every account** `accounts.list` answers
(`balances.json`, checked by `scripts/check_generated.py`). Here the product's own engine opens each ledger as a
workspace and publishes its mirror, and every case is asked through the dispatcher; each figure is compared as a
number (the mirror keeps the largest scale of what it summed, bean-query the period's own: S0319).
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app import main
from tests.ops.operations_real_engine_support import LINEAGE
from tests.transactions.totals_oracle_support import call, running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.op("accounts.balances"),
    pytest.mark.cap("CAP-ACCT-TREE"),
    pytest.mark.cap("CAP-ACCT-PERIOD-BAL"),
    pytest.mark.cap("CAP-ACCT-CUSTOM-ROOTS"),
    pytest.mark.inv("INV-02"),
]

CORPUS = Path(__file__).resolve().parents[3] / "corpora" / "vectors" / "balances"
VECTORS: dict[str, Any] = json.loads((CORPUS / "balances.json").read_text(encoding="utf-8"))["cases"]
LEDGERS = sorted({v["ledger"] for v in VECTORS.values()})


def workspace(root: Path, ledger: str) -> Path:
    folder = root / "Books"
    shutil.copytree(CORPUS / ledger, folder)
    (folder / ".finzytrack").mkdir()
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    return folder


@pytest.fixture(params=LEDGERS)
def opened(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[str, main.UserContainer]]:
    ledger: str = request.param
    with running(workspace(tmp_path, ledger), tmp_path) as container:
        yield ledger, container


def number(text: str | None) -> Decimal | None:
    return None if text is None else Decimal(text)


def answered(item: Any) -> dict[str, Any]:
    return {
        "kind": item.account_kind,
        "commodities": [
            [c.commodity, Decimal(c.units), Decimal(c.cleared_units), number(c.own_units)] for c in item.commodities
        ],
        "in_closed": None
        if item.in_closed is None
        else {
            "accounts": item.in_closed.accounts,
            "units": [[u.commodity, Decimal(u.units)] for u in item.in_closed.units],
        },
        "document_count": item.document_count,
    }


def expected(vector: dict[str, Any]) -> dict[str, Any]:
    closed = vector["in_closed"]
    return {
        "kind": vector["kind"],
        "commodities": [[c, Decimal(u), Decimal(k), number(o)] for c, u, k, o in vector["commodities"]],
        "in_closed": None
        if closed is None
        else {"accounts": closed["accounts"], "units": [[c, Decimal(u)] for c, u in closed["units"]]},
        "document_count": vector["document_count"],
    }


def test_every_account_of_every_case_equals_beancounts_own_sums(opened: tuple[str, main.UserContainer]) -> None:
    ledger, user = opened
    cases = {name: v for name, v in VECTORS.items() if v["ledger"] == ledger}
    assert cases
    checked = 0
    for name, vector in cases.items():
        data = call(user, "accounts.balances", {**vector["input"], "limit": 1000}).data
        assert data.next_cursor is None, name
        got = {item.name: answered(item) for item in data.items}
        assert sorted(got) == sorted(vector["accounts"]), name  # the population: every account, no other
        for account, want in vector["accounts"].items():
            assert got[account] == expected(want), (name, account)
            checked += 1
        roots = [
            [r.name, r.account_kind, [[c.commodity, Decimal(c.units), Decimal(c.cleared_units)] for c in r.commodities]]
            for r in data.roots
        ]
        assert roots == [
            [n, k, [[c, Decimal(u), Decimal(x)] for c, u, x in rows]]
            for n, k, rows in sorted(vector["roots"], key=root_rank)
        ], name
        assert {p.commodity: p.digits for p in data.precision} == vector["precision"], name
    assert checked == sum(len(v["accounts"]) for v in cases.values())


ROOT_ORDER = ["Assets", "Liabilities", "Equity", "Income", "Expenses"]


def root_rank(root: list[Any]) -> tuple[int, str]:
    """The kinds' order, then any root of no known kind by name (the operation's order)."""
    kind, name = root[1], root[0]
    return (ROOT_ORDER.index(kind), "") if kind in ROOT_ORDER else (len(ROOT_ORDER), name)


def test_the_vectors_cover_each_meaning() -> None:
    """The corpus exercises what the spec names (B.5): a pending part, an own posting, closed money, a period total
    with no posting, several commodities, a custom root, a precision fixed by the option."""
    every = [(c, a) for c in VECTORS.values() for a in c["accounts"].values()]
    rows = [r for _, a in every for r in a["commodities"]]
    assert any(Decimal(u) != Decimal(k) for _, u, k, _ in rows)  # a pending part
    assert any(o is not None and Decimal(o) != 0 for *_, o in rows)  # a parent's own posting
    assert any(a["in_closed"] is not None for _, a in every)
    assert any(a["kind"] in ("Income", "Expenses") and not a["commodities"] for _, a in every)
    assert any(len(a["commodities"]) > 1 for _, a in every)
    assert any(c["ledger"] == "custom-roots" for c in VECTORS.values())
    assert any(a["document_count"] > 0 for _, a in every)


def test_each_closed_account_listed_is_a_term_of_the_checked_sum(opened: tuple[str, main.UserContainer]) -> None:
    """BL-0561 (S0329): `in_closed.items` are the terms of `in_closed`'s sum, which the test above checks against
    bean-query. Each item's figure is the account's own figure in the same answer (its `own_units` when it has
    sub-accounts, else its figure), each commodity it holds money in; its close date is `accounts.list`'s; and the
    items add up to `in_closed`'s units, counted as `in_closed.accounts`. The ledger's `option "operating_currency"`
    comes back as Beancount loaded it."""
    ledger, user = opened
    listed = call(user, "accounts.list", {"limit": 1000}).data.items
    close_dates = {a.name: a.close_date for a in listed}
    seen = 0
    for name, vector in VECTORS.items():
        if vector["ledger"] != ledger:
            continue
        data = call(user, "accounts.balances", {**vector["input"], "limit": 1000}).data
        own = {
            item.name: {
                c.commodity: Decimal(c.units if c.own_units is None else c.own_units)
                for c in item.commodities
                if Decimal(c.units if c.own_units is None else c.own_units) != 0
            }
            for item in data.items
        }
        for item in data.items:
            if item.in_closed is None:
                continue
            terms = item.in_closed.items
            assert len(terms) == item.in_closed.accounts, (name, item.name)
            totals: dict[str, Decimal] = {}
            for t in terms:
                figure = {u.commodity: Decimal(u.units) for u in t.units}
                assert figure == own[t.account], (name, item.name, t.account)
                assert t.close_date == close_dates[t.account] is not None, (name, t.account)
                for c, u in figure.items():
                    totals[c] = totals.get(c, Decimal(0)) + u
                seen += 1
            assert totals == {u.commodity: Decimal(u.units) for u in item.in_closed.units}, (name, item.name)
        options = {"household": ["EUR"], "tree": ["EUR"], "custom-roots": []}
        assert data.operating_currencies == options[ledger], name
    assert seen > 0 or ledger == "custom-roots"
