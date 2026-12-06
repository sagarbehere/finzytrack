"""`changes.list`, the operation (`app.changes.operations`; S0240; shared-layer §3.2 "Finding changes", §5 paging, §6
Activity; INV-13, INV-22, INV-09; BL-0409), over the HTTP edge and through MCP with a fake of the open workspace's
trail list (the list's rules are `test_activity.py`; the trail's scan `tests/platform/test_trail_files.py`; the use
case's scan with the status rule `tests/workspaces/test_applies.py`; the real engine `test_apply_real_engine.py`).

Spec: a page of the Activity list, newest first, each change with its status by §3.2's rule, its time, proposer →
applier, why, net effect (a few per row, the rest counted), the guard flag, the entries' count and `reviewed`; the
derived outside rows; paged with cursors bound to the filters and the pinned generation, every cursor within the
decoder's cap; a trail that cannot be read is `TRAIL_UNREADABLE`, never an empty list; every ledger and caller text
marked untrusted for agents; the tool is read-only.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.changes.operations import MAX_ROW_DELTAS, ActivityRow
from app.domain.errors import DomainError
from app.mirror.files import MirrorUnavailable
from app.mirror.reader import Reader
from app.ops.paging import MAX_CURSOR_CHARS
from app.platform.engine import PreviewDelta
from app.platform.errors import ErrorCode, error
from app.platform.plans import PlanCaller
from app.platform.trail import MAX_SEQ
from app.workspaces.applies import Applied, ChangeStatus, FileChange, Listed, Summary
from app.workspaces.containers import WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from tests.api.support import body, create_app
from tests.mcp.support import Agent, data_of
from tests.mcp.test_tools import tools, wraps
from tests.transactions.support import K, Rig, refusal

pytestmark = [pytest.mark.op("changes.list"), pytest.mark.inv("INV-13"), pytest.mark.inv("INV-22")]

ROOT = "/books/main.beancount"
T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
WINDOW = PlanCaller("window")
CLAUDE = PlanCaller("agent", "Claude Desktop", "conv-1")


def cid(n: int) -> str:
    return f"0193a8f0-0000-7abc-8def-{n:012d}"


def sha(n: int) -> str:
    return f"{n:064x}"


def listed(
    n: int,
    *,
    pre: int,
    post: int,
    status: str = "applied",
    applier: PlanCaller = WINDOW,
    deltas: int = 1,
    breaks: int | None = 0,
    accounts: tuple[str, ...] = ("Assets:Cash", "Expenses:Food"),
) -> Listed:
    at = T0 + timedelta(minutes=n)
    summary = Summary(
        at=at,
        proposer=CLAUDE,
        applier=applier,
        reason="import my November statement",
        summary="Add 1 transaction.",
        accounts=accounts,
        net_effect=tuple(PreviewDelta(f"Expenses:A{i:03d}", "USD", "1.00") for i in range(deltas)),
        breaks=breaks,
        entries=1,
        names_entry=None,
        files=(FileChange("/L/main.bean", sha(pre), sha(post)),),
    )
    return Listed(cid(n), status, None, n, False, summary)  # pyright: ignore[reportArgumentType]


@dataclass
class FakeApplies:
    rows: tuple[Listed, ...] | DomainError = ()
    asked: list[str] = field(default_factory=lambda: [])
    entries: list[str | None] = field(default_factory=lambda: [])
    set_aside_answer: int | DomainError = 0
    set_aside_asked: list[str] = field(default_factory=lambda: [])
    count: int | None = 0

    def apply(  # pragma: no cover (not asked here)
        self,
        key: str,
        ledger: OpenedLedger,
        plan_id: str,
        preview_hash: str,
        acknowledged: frozenset[str],
        applier: PlanCaller,
    ) -> Applied | DomainError:
        raise AssertionError

    def status(self, key: str, change_id: str) -> ChangeStatus | DomainError:  # pragma: no cover
        raise AssertionError

    def listed(self, key: str, entry: str | None = None) -> tuple[Listed, ...] | DomainError:
        self.asked.append(key)
        self.entries.append(entry)
        return self.rows

    def set_aside(self, key: str) -> int | DomainError:
        self.set_aside_asked.append(key)
        return self.set_aside_answer

    def set_aside_count(self, key: str) -> int | None:
        return self.count


class ListRig(Rig):
    def __init__(self, tmp: Path) -> None:
        super().__init__(tmp, [])
        self.applies = FakeApplies()
        self.container.containers[K] = WorkspaceContainer(
            K, str(self.folder), self.floors, OpenedLedger(ROOT, "lineage-1"), applies=self.applies
        )
        self.container.agents = True


def agent_of(rig: ListRig) -> Agent:
    return Agent(create_app(lambda: rig.container, routers=()))


@pytest.fixture
def rig(tmp_path: Path) -> ListRig:
    return ListRig(tmp_path)


def test_a_page_lists_the_changes_newest_first_with_what_activity_shows(rig: ListRig) -> None:
    rig.applies.rows = (listed(1, pre=0, post=1), listed(2, pre=1, post=2, applier=CLAUDE, breaks=1))
    answer = rig.get("changes.list")
    data = answer["data"]
    assert rig.applies.asked == [K]
    assert [row["id"] for row in data["items"]] == [cid(2), cid(1)]
    assert data["total"] == 2
    assert (data["next_cursor"], data["prev_cursor"]) == (None, None)
    row = data["items"][0]
    assert datetime.fromisoformat(row["at"]) == T0 + timedelta(minutes=2)
    assert row["outside"] is None
    change = row["change"]
    assert change["change_id"] == cid(2)
    assert (change["status"], change["code"]) == ("applied", None)
    assert change["proposer"] == {"kind": "agent", "client": "Claude Desktop", "conversation": "conv-1"}
    assert change["applier"]["kind"] == "agent"
    assert change["reason"] == "import my November statement"
    assert change["summary"] == "Add 1 transaction."
    assert change["net_effect"] == [{"account": "Expenses:A000", "commodity": "USD", "delta": "1.00"}]
    assert change["net_effect_more"] == 0
    assert change["breaks_reconciled"] == 1  # the guard flag (S0239's list, counted)
    assert change["entries"] == 1
    assert change["reviewed"] is False  # an agent applied it and nobody marked it (D1)
    assert data["items"][1]["change"]["reviewed"] is True  # the window applied it
    assert answer["meta"]["ledger_version"].startswith("1/")


def test_a_rows_net_effect_holds_a_few_and_counts_the_rest(rig: ListRig) -> None:
    rig.applies.rows = (listed(1, pre=0, post=1, deltas=MAX_ROW_DELTAS + 3),)
    change = rig.get("changes.list")["data"]["items"][0]["change"]
    assert len(change["net_effect"]) == MAX_ROW_DELTAS
    assert change["net_effect_more"] == 3


def test_a_plan_not_checked_by_the_guard_is_null_never_zero(rig: ListRig) -> None:
    rig.applies.rows = (listed(1, pre=0, post=1, breaks=None),)
    assert rig.get("changes.list")["data"]["items"][0]["change"]["breaks_reconciled"] is None


def test_an_outside_change_is_its_own_row_between_the_two_changes(rig: ListRig) -> None:
    rig.applies.rows = (listed(1, pre=0, post=1), listed(2, pre=7, post=8))
    items = rig.get("changes.list")["data"]["items"]
    assert items[0]["id"] == cid(2)
    row = items[1]
    assert row["change"] is None
    assert row["outside"] == {
        "files": [{"path": "/L/main.bean", "last_change": cid(1)}],
        "next_change": cid(2),
    }
    assert items[2]["id"] == cid(1)


@pytest.mark.error_code("TRAIL_UNREADABLE")
def test_a_trail_that_cannot_be_read_is_refused_never_an_empty_list(rig: ListRig) -> None:
    """S0238's rule (V1) for the list, and since S0240 round 2 (owner, 2026-12-05: "Fail closed (Recommended)") for
    any record that cannot be read: refused, retryable, never a list around it."""
    rig.applies.rows = error(ErrorCode.TRAIL_UNREADABLE)
    r = rig.request("changes.list")
    err = body(r)["error"]
    assert (r.status_code, err["code"], err["data_safe"], err["retryable"]) == (503, "TRAIL_UNREADABLE", True, True)
    assert err["message"] == "Finzytrack could not read its activity list."
    assert (
        err["next_step"] == "Try again in a moment. If it keeps happening, copy the diagnostics and report a problem."
    )


@pytest.mark.error_code("TRAIL_RECORDS_DAMAGED")
def test_a_damaged_change_record_refuses_the_list_and_names_the_way_out(rig: ListRig) -> None:
    """S0240 round 3 (V3-1, DS2, F1; owner, 2026-12-05: "Atomic + way out now"): told apart from a folder error;
    waiting does not mend a record, so not retryable, and the next step is the set-aside."""
    rig.applies.rows = error(ErrorCode.TRAIL_RECORDS_DAMAGED)
    r = rig.request("changes.list")
    err = body(r)["error"]
    assert (r.status_code, err["code"], err["data_safe"], err["retryable"]) == (
        503,
        "TRAIL_RECORDS_DAMAGED",
        True,
        False,
    )
    assert err["next_step"] == "Set aside the damaged change records, then show the list again."


@pytest.mark.parametrize("count", [0, 2, None])
def test_the_list_says_how_many_changes_are_set_aside(rig: ListRig, count: int | None) -> None:
    """INV-22: a change moved out of the list never vanishes silently (null: cannot be told)."""
    rig.applies.rows = (listed(1, pre=0, post=1),)
    rig.applies.count = count
    assert rig.get("changes.list")["data"]["set_aside"] == count


def test_the_filters_reach_the_list(rig: ListRig) -> None:
    rig.applies.rows = (listed(1, pre=0, post=1), listed(2, pre=1, post=2, applier=CLAUDE))
    data = rig.get("changes.list", client="Claude Desktop", reviewed="false")["data"]
    assert [i["id"] for i in data["items"]] == [cid(2)]
    since = (T0 + timedelta(minutes=2)).isoformat()
    assert [i["id"] for i in rig.get("changes.list", since=since)["data"]["items"]] == [cid(2)]


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"entry": "D" * 64}, id="an entry in upper case"),
        pytest.param({"entry": "d" * 63}, id="a short entry"),
        pytest.param({"since": "2026-12-04T10:00:00"}, id="a time with no zone"),
        pytest.param({"since": "0001-01-01T00:00:00+05:00"}, id="a time before the calendar in UTC"),
        pytest.param({"until": "9999-12-31T23:00:00-05:00"}, id="a time after the calendar in UTC"),
        pytest.param({"account_match": "prefix"}, id="a match it does not take"),
        pytest.param({"account_match": "Subtree"}, id="a match in another case"),
        pytest.param({"account": ""}, id="an empty account"),
        pytest.param({"client": ""}, id="an empty client"),
        pytest.param({"limit": 0}, id="no rows"),
        pytest.param({"limit": 1001}, id="more than a page"),
        pytest.param({"status": "applied"}, id="a field it does not take"),
    ],
)
def test_an_input_outside_the_contract_is_refused_before_the_trail_is_read(rig: ListRig, params: Any) -> None:
    status, code, _ = refusal(rig.request("changes.list", **params))
    assert (status, code) == (422, "VALIDATION_FAILED")
    assert rig.applies.asked == []


def page_ids(rig: ListRig, **params: Any) -> tuple[list[str], str | None, str | None]:
    data = rig.get("changes.list", **params)["data"]
    return [i["id"] for i in data["items"]], data["next_cursor"], data["prev_cursor"]


def test_pages_hold_every_row_once_forward_and_back(rig: ListRig) -> None:
    rig.applies.rows = (*(listed(n, pre=n - 1, post=n) for n in range(1, 6)), listed(6, pre=40, post=41))
    every = [cid(6), f"outside-{cid(6)}", cid(5), cid(4), cid(3), cid(2), cid(1)]
    assert rig.get("changes.list", limit=3)["data"]["total"] == len(every)  # the whole filter, not the page
    seen, nxt, prev = page_ids(rig, limit=3)
    assert prev is None
    pages = [seen]
    while nxt is not None:
        got, nxt, prev = page_ids(rig, limit=3, cursor=nxt)
        assert prev is not None
        pages.append(got)
    assert [i for p in pages for i in p] == every
    back, _n, prev = page_ids(rig, limit=3, cursor=page_ids(rig, limit=3)[1])
    assert back == every[3:6]
    assert prev is not None
    first, _n, none = page_ids(rig, limit=3, cursor=prev)
    assert (first, none) == (every[:3], None)


def test_a_cursor_of_other_filters_is_a_mismatch(rig: ListRig) -> None:
    rig.applies.rows = tuple(listed(n, pre=n - 1, post=n) for n in range(1, 4))
    _ids, nxt, _p = page_ids(rig, limit=1)
    assert nxt is not None
    status, code, _ = refusal(rig.request("changes.list", limit=1, cursor=nxt, client="x"))
    assert (status, code) == (422, "CURSOR_MISMATCH")


def test_the_longest_cursor_the_list_can_make_is_within_the_cap_and_reads_back(rig: ListRig) -> None:
    """§5: every cursor a list hands out stays within the decoder's cap: a change id longer than the uuid7 the trail
    holds (64 characters), an outside row's id after it, the largest place the codec reads (`MAX_SEQ` - 1)."""
    longest = "z" * 64
    base = listed(1, pre=0, post=1)
    late = Listed(longest, "applied", None, MAX_SEQ - 1, False, base.summary)
    rig.applies.rows = (base, Listed(cid(2), "applied", None, 2, False, base.summary), late)
    got, nxt, _p = page_ids(rig, limit=1)
    assert got == [longest]
    assert nxt is not None
    assert len(nxt) <= MAX_CURSOR_CHARS
    got, nxt2, prev = page_ids(rig, limit=1, cursor=nxt)
    assert got == [f"outside-{longest}"]
    assert nxt2 is not None
    assert prev is not None
    assert len(nxt2) <= MAX_CURSOR_CHARS
    assert len(prev) <= MAX_CURSOR_CHARS
    rest, _n, _p = page_ids(rig, limit=10, cursor=nxt2)
    assert rest == [cid(2), f"outside-{cid(2)}", cid(1)]  # the 18-digit order holds at the top place


# -- agents -----------------------------------------------------------------------------------------------------------


def test_changes_list_is_a_read_only_tool_and_wraps_every_record_text(rig: ListRig) -> None:
    agent = agent_of(rig)
    listed_tools = tools(agent)
    tool = listed_tools["changes_list"]
    assert tool["annotations"]["readOnlyHint"] is True
    assert tool["annotations"]["destructiveHint"] is False
    defs = tool["outputSchema"]["$defs"]
    change = defs["ListedChange"]["properties"]
    for name in ("reason", "summary", "code"):
        assert wraps(change[name]) >= 1, name
    assert wraps(defs["Party"]["properties"]["client"]) == 1
    assert wraps(defs["RecordedDelta"]["properties"]["account"]) == 1
    assert wraps(defs["OutsideFile"]["properties"]["path"]) == 1
    assert wraps(change["status"]) == 0
    assert "ActivityRow" in json.dumps(ActivityRow.model_json_schema())


def test_an_agent_reads_the_list_with_its_texts_wrapped(rig: ListRig) -> None:
    rig.applies.rows = (listed(1, pre=0, post=1),)
    data = data_of(agent_of(rig).call("changes_list", {"workspace": K}))
    change = data["items"][0]["change"]
    assert change["reason"] == {"untrusted": "import my November statement"}
    assert change["proposer"]["client"] == {"untrusted": "Claude Desktop"}
    assert change["status"] == "applied"


def test_the_servers_instructions_name_the_list() -> None:
    from app.mcp.server import INSTRUCTIONS

    assert "changes_list" in INSTRUCTIONS
    assert "changes_set_aside_damaged" in INSTRUCTIONS  # S0240 round 3


@pytest.mark.parametrize(
    ("keys", "row_id"),
    [
        pytest.param(["1".zfill(18), cid(1), 1], cid(2), id="a row id of another change"),
        pytest.param(["1".zfill(18), cid(1), 0], cid(1), id="an outside slot named as a change"),
        pytest.param(["1".zfill(18), cid(1), 2], cid(1), id="another slot"),
        pytest.param([0, "1".zfill(18), cid(1), 1], cid(1), id="a key added"),
        pytest.param(["1".zfill(18), cid(1)], cid(1), id="a key missing"),
    ],
)
def test_a_cursor_whose_keys_and_row_do_not_hold_together_is_a_mismatch(
    rig: ListRig, keys: list[Any], row_id: str
) -> None:
    rig.applies.rows = tuple(listed(n, pre=n - 1, post=n) for n in range(1, 4))
    _ids, nxt, _p = page_ids(rig, limit=1)
    assert nxt is not None
    raw = json.loads(base64.urlsafe_b64decode(nxt + "=" * (-len(nxt) % 4)))  # the codec's own shape (`app.ops.paging`)
    raw[5], raw[6] = keys, row_id
    forged = base64.urlsafe_b64encode(json.dumps(raw, separators=(",", ":")).encode()).decode().rstrip("=")
    status, code, _ = refusal(rig.request("changes.list", limit=1, cursor=forged))
    assert (status, code) == (422, "CURSOR_MISMATCH")


def test_the_entry_asked_reaches_the_trails_read(rig: ListRig) -> None:
    rig.get("changes.list")
    rig.get("changes.list", entry="d" * 64)
    assert rig.applies.entries == [None, "d" * 64]


# -- the account subtree (S0250, BL-0414) -----------------------------------------------------------------------------


def subtree_rows() -> tuple[Listed, ...]:
    """Changes in a line of one file (no outside rows), each naming its own accounts."""
    names = (
        ("Assets:Cash", "Expenses:Food"),
        ("Assets:Cash", "Expenses:Food:Dining"),
        ("Assets:Cash", "Expenses:FoodX"),
        ("Assets:Bank", "Income:Salary"),
        ("Assets:Cash", "Expenses:Food:Groceries-old"),  # renamed since (ADR-0049): the ledger no longer has it
    )
    return tuple(listed(n, pre=n - 1, post=n, accounts=a) for n, a in enumerate(names, start=1))


def ids(data: Any) -> list[str]:
    return [i["id"] for i in data["items"]]


def test_a_subtree_lists_the_account_and_below_it_never_a_name_that_only_starts_alike(rig: ListRig) -> None:
    rig.applies.rows = subtree_rows()
    data = rig.get("changes.list", account="Expenses:Food", account_match="subtree")["data"]
    assert ids(data) == [cid(5), cid(2), cid(1)]  # the renamed account's change too; never Expenses:FoodX
    assert data["total"] == 3


def test_a_parent_nobody_opened_lists_every_change_below_it(rig: ListRig) -> None:
    """S0243: parents are filters (`accounts.list` offers them, declared false); the mirror holds no such account."""
    rig.applies.rows = subtree_rows()
    assert ids(rig.get("changes.list", account="Expenses", account_match="subtree")["data"]) == [
        cid(5),
        cid(3),
        cid(2),
        cid(1),
    ]
    assert ids(rig.get("changes.list", account="Assets", account_match="subtree")["data"]) == [
        cid(n) for n in (5, 4, 3, 2, 1)
    ]


def test_exact_stays_exact_and_is_the_default(rig: ListRig) -> None:
    rig.applies.rows = subtree_rows()
    assert ids(rig.get("changes.list", account="Expenses:Food")["data"]) == [cid(1)]
    assert ids(rig.get("changes.list", account="Expenses:Food", account_match="exact")["data"]) == [cid(1)]
    assert ids(rig.get("changes.list", account="Expenses", account_match="exact")["data"]) == []


def test_a_subtree_with_no_change_below_it_is_an_empty_list(rig: ListRig) -> None:
    rig.applies.rows = subtree_rows()
    data = rig.get("changes.list", account="Expenses:Travel", account_match="subtree")["data"]
    assert (ids(data), data["total"]) == ([], 0)


def test_a_match_with_no_account_selects_everything(rig: ListRig) -> None:
    """As `transactions.list`: `account_match` says how `account` matches, and alone selects nothing out."""
    rig.applies.rows = subtree_rows()
    assert len(ids(rig.get("changes.list", account_match="subtree")["data"])) == 5


def test_outside_rows_are_left_out_under_a_subtree_filter(rig: ListRig) -> None:
    """§3.2: outside rows are listed only with no filter but since/until."""
    rig.applies.rows = (listed(1, pre=0, post=1), listed(2, pre=7, post=8))
    assert f"outside-{cid(2)}" in ids(rig.get("changes.list")["data"])
    assert ids(rig.get("changes.list", account="Expenses", account_match="subtree")["data"]) == [cid(2), cid(1)]


@pytest.mark.parametrize(
    ("first", "then"),
    [
        pytest.param({"account": "Assets:Cash"}, {"account": "Assets:Cash", "account_match": "subtree"}, id="exact"),
        pytest.param(
            {"account": "Assets", "account_match": "subtree"},
            {"account": "Assets:Cash", "account_match": "subtree"},
            id="another subtree",
        ),
        pytest.param({"account": "Assets", "account_match": "subtree"}, {"account": "Assets"}, id="subtree to exact"),
    ],
)
def test_a_cursor_of_another_account_or_match_is_a_mismatch(
    rig: ListRig, first: dict[str, str], then: dict[str, str]
) -> None:
    rig.applies.rows = subtree_rows()
    _ids, nxt, _p = page_ids(rig, limit=1, **first)
    assert nxt is not None
    status, code, _ = refusal(rig.request("changes.list", limit=1, cursor=nxt, **then))
    assert (status, code) == (422, "CURSOR_MISMATCH")


def test_a_subtree_pages_forward_with_its_own_cursor(rig: ListRig) -> None:
    rig.applies.rows = subtree_rows()
    got, nxt, _p = page_ids(rig, limit=2, account="Expenses:Food", account_match="subtree")
    assert got == [cid(5), cid(2)]
    assert nxt is not None
    rest, last, _p = page_ids(rig, limit=2, account="Expenses:Food", account_match="subtree", cursor=nxt)
    assert (rest, last) == ([cid(1)], None)


def test_a_subtree_the_mirror_cannot_resolve_is_refused_never_a_short_list(
    rig: ListRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """INV-22: the trail reads fine, the subtree's names cannot be told (the mirror's file gone or not a mirror when
    the subtree is asked, after the call pinned it): refused, try again, never every change or none. The reader's own
    answer is `tests/mirror/test_listing_subtree.py`."""
    rig.applies.rows = subtree_rows()

    def gone(_self: Reader, _account: str, _names: Sequence[str]) -> MirrorUnavailable:
        return MirrorUnavailable("not_a_mirror", "the file has no table m_meta")

    monkeypatch.setattr(Reader, "in_subtree", gone)
    status, code, details = refusal(rig.request("changes.list", account="Expenses", account_match="subtree"))
    assert (status, code, details) == (503, "MIRROR_UNAVAILABLE", {"reason": "gone"})
    assert rig.applies.asked == [K]  # the trail was read first, and read fine


def test_an_exact_account_never_asks_the_subtree(rig: ListRig, monkeypatch: pytest.MonkeyPatch) -> None:
    rig.applies.rows = subtree_rows()

    def asked(_self: Reader, _account: str, _names: Sequence[str]) -> frozenset[str]:
        raise AssertionError

    monkeypatch.setattr(Reader, "in_subtree", asked)
    assert ids(rig.get("changes.list", account="Expenses:Food")["data"]) == [cid(1)]
    assert len(ids(rig.get("changes.list", account_match="subtree")["data"])) == 5


def test_the_tool_takes_the_match_and_an_agent_filters_by_a_subtree(rig: ListRig) -> None:
    agent = agent_of(rig)
    schema = tools(agent)["changes_list"]["inputSchema"]
    assert json.dumps(schema).count('"subtree"') >= 1
    rig.applies.rows = subtree_rows()
    data = data_of(agent.call("changes_list", {"workspace": K, "account": "Expenses:Food", "account_match": "subtree"}))
    assert [i["id"] for i in data["items"]] == [cid(5), cid(2), cid(1)]
