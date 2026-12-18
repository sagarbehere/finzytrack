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
import dataclasses
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.changes.operations import MAX_ROW_DELTAS, ActivityRow
from app.domain.accounts import AccountKind
from app.domain.errors import DomainError
from app.mirror.files import MirrorUnavailable
from app.mirror.reader import Reader
from app.ops.paging import MAX_CURSOR_CHARS
from app.platform.engine import PreviewDelta
from app.platform.errors import ErrorCode, error
from app.platform.plans import PlanCaller
from app.platform.trail import MAX_SEQ, Newer, ReviewMarks
from app.workspaces.applies import Applied, ChangeStatus, FileChange, Listed, PlanHeld, Summary, UndoScan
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
CLAUDE = PlanCaller("agent", "Claude Desktop", "conv-1", "AbCdEfGh-_1")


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
    ui_origin: str | None = None
    marks_asked: list[tuple[str, ...]] = field(default_factory=lambda: [])
    reviewed_asked: list[tuple[str, ...]] = field(default_factory=lambda: [])
    refuse_marks: frozenset[str] = frozenset()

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

    def release_plan(self, key: str, plan_id: str) -> PlanHeld:  # pragma: no cover (S1013's files)
        raise AssertionError

    def status(self, key: str, change_id: str) -> ChangeStatus | DomainError:  # pragma: no cover
        raise AssertionError

    def listed(self, key: str, entry: str | None = None) -> tuple[Listed, ...] | DomainError:
        self.asked.append(key)
        self.entries.append(entry)
        return self.rows

    def undo_scan(self, key: str, change_id: str) -> UndoScan | DomainError:  # pragma: no cover (S0267's file)
        raise AssertionError

    def set_aside(self, key: str) -> int | DomainError:
        self.set_aside_asked.append(key)
        return self.set_aside_answer

    def set_aside_count(self, key: str) -> int | None:
        return self.count

    def mark_reviewed(self, key: str, change_ids: tuple[str, ...], reviewed: tuple[str, ...] = ()) -> ReviewMarks:
        """S0254: every change asked is marked, except those in `refuse_marks` (told not marked); the reviewed ones are
        counted."""
        self.marks_asked.append(change_ids)
        self.reviewed_asked.append(reviewed)
        refused = tuple(c for c in change_ids if c in self.refuse_marks)
        return ReviewMarks((*reviewed, *(c for c in change_ids if c not in refused)), refused)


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
    assert change["proposer"] == {
        "kind": "agent",
        "client": "Claude Desktop",
        "conversation": "conv-1",
        "key": "AbCdEfGh-_1",
    }
    assert change["applier"]["kind"] == "agent"
    assert change["reason"] == "import my November statement"
    assert change["summary"] == "Add 1 transaction."
    assert change["net_effect"] == [
        {"account": "Expenses:A000", "commodity": "USD", "delta": "1.00", "account_kind": None}
    ]  # S0251: each line carries its kind (null: a format-1 record holds none)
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
        pytest.param({"key": "AbCdEfGh-_"}, id="a key id too short"),
        pytest.param({"key": "AbCdEfGh+/1"}, id="a key id outside base64url"),
        pytest.param({"key": "ftk_AbCdEfGh-_1_" + "k" * 43}, id="a whole key"),
        pytest.param({"limit": 0}, id="no rows"),
        pytest.param({"limit": 1001}, id="more than a page"),
        pytest.param({"status": "applied"}, id="a field it does not take"),
    ],
)
def test_an_input_outside_the_contract_is_refused_before_the_trail_is_read(rig: ListRig, params: Any) -> None:
    status, code, _ = refusal(rig.request("changes.list", **params))
    assert (status, code) == (422, "VALIDATION_FAILED")
    assert rig.applies.asked == []


def test_s1006_the_key_filter_lists_one_apps_changes_under_every_name(rig: ListRig) -> None:
    """S1006 (K1c, design S-K §10): `key` selects every change whose proposer or applier has that key id, renamed or
    not; another key, or an app without a key, of the same name is never listed. The id is shown on each party (not a
    secret: design §3)."""
    renamed = PlanCaller("agent", "Ledger helper", "conv-1", "AbCdEfGh-_1")
    same_name = PlanCaller("agent", "Claude Desktop", "conv-1", "ZyXwVuTs012")
    rig.applies.rows = (
        made(1),
        made(2, proposer=same_name, applier=same_name),
        made(3, proposer=PlanCaller("agent", "Claude Desktop", "conv-1"), applier=WINDOW),
        made(4, proposer=renamed, applier=renamed),
    )
    assert [i["id"] for i in rig.get("changes.list", key="AbCdEfGh-_1")["data"]["items"]] == [cid(4), cid(1)]
    marks = rig.get("changes.list", key="ZyXwVuTs012")["data"]["items"]
    assert [(i["id"], i["change"]["proposer"]["key"]) for i in marks] == [(cid(2), "ZyXwVuTs012")]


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
    assert wraps(defs["ListedDelta"]["properties"]["account"]) == 1  # S0251: the list's line (with its kind)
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


# -- who, the flag, the names, the order (S0251, BL-0428; S-U2 B.2 item 1, T7, T10, D2, D9) ---------------------------

ASSISTANT = PlanCaller("assistant", "AI Assistant")


def made(
    n: int,
    *,
    proposer: PlanCaller = CLAUDE,
    applier: PlanCaller = WINDOW,
    breaks: int | None = 0,
    broken: tuple[str, ...] = (),
    net: tuple[PreviewDelta, ...] | None = None,
    kinds: tuple[tuple[str, AccountKind], ...] | None = None,
) -> Listed:
    """Change `n` in a line of one file (no outside rows), made by `proposer` and saved by `applier`; `kinds`, the
    accounts' kinds its record holds (None: a format-1 record)."""
    base = listed(n, pre=n - 1, post=n, applier=applier, breaks=breaks)
    assert isinstance(base.summary, Summary)
    summary = dataclasses.replace(
        base.summary,
        proposer=proposer,
        broken=broken,
        net_effect=base.summary.net_effect if net is None else net,
        kinds=kinds,
    )
    return dataclasses.replace(base, summary=summary)


def who_rows() -> tuple[Listed, ...]:
    return (
        made(1, proposer=WINDOW),
        made(2, breaks=1, broken=("Liabilities:Card",)),
        made(3, proposer=ASSISTANT, breaks=None),
        made(4, applier=CLAUDE, breaks=2, broken=("Assets:Bank",)),
    )


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        pytest.param({"kind": "window"}, [3, 2, 1], id="window as either party"),
        pytest.param({"kind": "agent"}, [4, 2], id="agent"),
        pytest.param({"kind": "assistant"}, [3], id="assistant"),
        pytest.param({"flagged": "true"}, [4, 2], id="flagged"),
        pytest.param({"flagged": "false"}, [3, 1], id="not flagged, the unchecked one included"),
        pytest.param({"kind": "agent", "flagged": "true", "reviewed": "false"}, [4], id="the band's filters"),
    ],
)
def test_kind_and_flagged_reach_the_list(rig: ListRig, params: dict[str, str], expected: list[int]) -> None:
    rig.applies.rows = who_rows()
    data = rig.get("changes.list", **params)["data"]
    assert ids(data) == [cid(n) for n in expected]
    assert data["total"] == len(expected)


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        pytest.param({"flagged": "true"}, [4, 3, 1], id="flagged: saved or cannot tell"),
        pytest.param({"flagged": "false"}, [2], id="not flagged: the change not saved"),
        pytest.param({"kind": "agent", "flagged": "true", "reviewed": "false"}, [4, 3, 1], id="the band's filters"),
    ],
)
def test_s0288_a_change_not_saved_never_reaches_the_flagged_list(
    rig: ListRig, params: dict[str, str], expected: list[int]
) -> None:
    """BL-0447: the plan's flag says what saving would have done; a change not saved broke nothing (S0252, S0263),
    while one that cannot be told may have (INV-22)."""
    statuses = ("applied", "not_applied", "unknown", "pending")
    rig.applies.rows = tuple(
        dataclasses.replace(made(n, applier=CLAUDE, breaks=1, broken=("Liabilities:Card",)), status=s)
        for n, s in enumerate(statuses, 1)
    )
    data = rig.get("changes.list", **params)["data"]
    assert ids(data) == [cid(n) for n in expected]
    assert data["total"] == len(expected)
    every = rig.get("changes.list")["data"]["items"]
    assert [i["change"]["breaks_reconciled"] for i in every] == [1, 1, 1, 1]  # the record's count stays (D3)


def test_an_agent_filters_by_kind_and_flag(rig: ListRig) -> None:
    rig.applies.rows = who_rows()
    data = data_of(agent_of(rig).call("changes_list", {"workspace": K, "kind": "agent", "flagged": True}))
    assert [i["id"] for i in data["items"]] == [cid(4), cid(2)]
    schema = json.dumps(tools(agent_of(rig))["changes_list"]["inputSchema"])
    assert '"assistant"' in schema
    assert '"flagged"' in schema


@pytest.mark.parametrize(
    ("good", "bad"),
    [
        pytest.param({"kind": "agent"}, {"kind": "human"}, id="a kind it does not take"),
        pytest.param({"kind": "agent"}, {"kind": "Agent"}, id="a kind in another case"),
        pytest.param({"kind": "window"}, {"kind": ""}, id="an empty kind"),
        pytest.param({"flagged": "false"}, {"flagged": "maybe"}, id="a flag that is not a boolean"),
    ],
)
def test_a_kind_or_flag_outside_the_contract_is_refused_before_the_trail_is_read(
    rig: ListRig, good: dict[str, str], bad: dict[str, str]
) -> None:
    status, code, _ = refusal(rig.request("changes.list", **bad))
    assert (status, code) == (422, "VALIDATION_FAILED")
    assert rig.applies.asked == []
    assert rig.request("changes.list", **good).status_code == 200  # the field itself is taken


@pytest.mark.parametrize(
    ("first", "then"),
    [
        pytest.param({"kind": "agent"}, {"kind": "window"}, id="another kind"),
        pytest.param({"kind": "agent"}, {}, id="kind dropped"),
        pytest.param({"flagged": "true"}, {"flagged": "false"}, id="another flag"),
        pytest.param({}, {"flagged": "false"}, id="flag added"),
    ],
)
def test_a_cursor_of_another_kind_or_flag_is_a_mismatch(
    rig: ListRig, first: dict[str, str], then: dict[str, str]
) -> None:
    rig.applies.rows = (*who_rows(), made(5), made(6, breaks=1, broken=("Assets:Bank",)), made(7, proposer=WINDOW))
    _ids, nxt, _p = page_ids(rig, limit=1, **first)
    assert nxt is not None
    status, code, _ = refusal(rig.request("changes.list", limit=1, cursor=nxt, **then))
    assert (status, code) == (422, "CURSOR_MISMATCH")


# -- the names in the trail (T10) --------------------------------------------------------------------------------------


def test_the_first_page_names_every_client_in_the_trail_newest_first_whatever_the_filters(rig: ListRig) -> None:
    codex = PlanCaller("agent", "Codex")
    rig.applies.rows = (made(1, proposer=codex), made(2), made(3, proposer=WINDOW), made(4, proposer=ASSISTANT))
    every = ["AI Assistant", "Claude Desktop", "Codex"]
    for params in ({}, {"kind": "window"}, {"client": "Codex"}, {"flagged": "true"}, {"account": "Nowhere"}):
        data = rig.get("changes.list", **params)["data"]
        assert (data["clients"], data["clients_more"]) == (every, 0), params


def test_a_page_read_by_cursor_answers_no_names(rig: ListRig) -> None:
    rig.applies.rows = tuple(made(n) for n in range(1, 4))
    first = rig.get("changes.list", limit=1)["data"]
    assert first["clients"] == ["Claude Desktop"]
    second = rig.get("changes.list", limit=1, cursor=first["next_cursor"])["data"]
    assert (second["clients"], second["clients_more"]) == (None, None)
    back = rig.get("changes.list", limit=1, cursor=second["prev_cursor"])["data"]
    assert [i["id"] for i in back["items"]] == [cid(3)]
    assert (back["clients"], back["clients_more"]) == (None, None)  # a cursor read, even back at the top


def test_more_names_than_the_list_holds_are_counted(rig: ListRig) -> None:
    rig.applies.rows = tuple(made(n, proposer=PlanCaller("agent", f"agent {n:03d}")) for n in range(1, 53))
    data = rig.get("changes.list", limit=1)["data"]
    assert data["clients"] == [f"agent {n:03d}" for n in range(52, 2, -1)]
    assert (len(data["clients"]), data["clients_more"]) == (50, 2)


def test_an_empty_trail_names_nobody(rig: ListRig) -> None:
    data = rig.get("changes.list")["data"]
    assert (data["clients"], data["clients_more"]) == ([], 0)


def test_the_tool_wraps_every_client_name(rig: ListRig) -> None:
    agent = agent_of(rig)
    page = tools(agent)["changes_list"]["outputSchema"]
    assert wraps(page["properties"]["clients"]) == 1
    rig.applies.rows = (made(1),)
    data = data_of(agent.call("changes_list", {"workspace": K}))
    assert data["clients"] == [{"untrusted": "Claude Desktop"}]


# -- the net effect in the server's order (T7, D9) ---------------------------------------------------------------------


def test_a_rows_net_effect_comes_in_the_servers_order_each_line_with_its_kind(rig: ListRig) -> None:
    net = (
        PreviewDelta("Expenses:Food:Groceries", "EUR", "96.15"),
        PreviewDelta("Assets:Bank", "EUR", "-10.00"),
        PreviewDelta("Expenses:Food:Coffee", "EUR", "4.20"),
        PreviewDelta("Liabilities:Card", "EUR", "-90.35"),
    )
    rig.applies.rows = (made(1, breaks=1, broken=("Liabilities:Card",), net=net),)
    change = rig.get("changes.list")["data"]["items"][0]["change"]
    assert change["net_effect"] == [
        {"account": "Liabilities:Card", "commodity": "EUR", "delta": "-90.35", "account_kind": None},
        {"account": "Assets:Bank", "commodity": "EUR", "delta": "-10.00", "account_kind": None},
        {"account": "Expenses:Food:Coffee", "commodity": "EUR", "delta": "4.20", "account_kind": None},
        {"account": "Expenses:Food:Groceries", "commodity": "EUR", "delta": "96.15", "account_kind": None},
    ]  # a format-1 record holds no kind (S0251, Decisions): broken first, then by name
    assert change["net_effect_more"] == 0


def test_the_order_comes_before_the_cut_so_a_broken_account_is_never_among_the_lines_not_answered(
    rig: ListRig,
) -> None:
    net = (*(PreviewDelta(f"Expenses:A{i:03d}", "USD", "1.00") for i in range(MAX_ROW_DELTAS + 2)),)
    net += (PreviewDelta("Liabilities:Card", "USD", "-22.00"),)
    rig.applies.rows = (made(1, breaks=1, broken=("Liabilities:Card",), net=net),)
    change = rig.get("changes.list")["data"]["items"][0]["change"]
    assert change["net_effect"][0]["account"] == "Liabilities:Card"
    assert [d["account"] for d in change["net_effect"][1:]] == [f"Expenses:A{i:03d}" for i in range(MAX_ROW_DELTAS - 1)]
    assert change["net_effect_more"] == 3  # the lines not answered


def test_an_agent_reads_the_lines_kind_as_a_plain_value(rig: ListRig) -> None:
    agent = agent_of(rig)
    defs = tools(agent)["changes_list"]["outputSchema"]["$defs"]
    line = next(d for name, d in defs.items() if "account_kind" in d.get("properties", {}) and name != "ListedChange")
    assert wraps(line["properties"]["account_kind"]) == 0
    assert wraps(line["properties"]["account"]) == 1
    kinds = json.dumps([line["properties"]["account_kind"], defs.get("AccountKind")])
    assert all(k in kinds for k in ("Assets", "Liabilities", "Equity", "Income", "Expenses"))


# -- S0256 (S-U2 U2-1): the kinds a format-2 record holds order the net effect; a newer record's row -----------------

NET4 = (
    PreviewDelta("Expenses:Food:Groceries", "EUR", "96.15"),
    PreviewDelta("Assets:Bank", "EUR", "-10.00"),
    PreviewDelta("Expenses:Food:Coffee", "EUR", "4.20"),
    PreviewDelta("Liabilities:Card", "EUR", "-90.35"),
)


def test_a_format_2_records_kinds_order_the_net_effect_by_kind_then_name(rig: ListRig) -> None:
    """D9's order takes effect (S0251 verifier F1): Assets, then Liabilities, then Expenses, each line with the kind
    its record holds. Must not pass: the name order (Liabilities:Card last) or a null kind from a format-2 record."""
    kinds: tuple[tuple[str, AccountKind], ...] = (
        ("Assets:Bank", "Assets"),
        ("Expenses:Food:Coffee", "Expenses"),
        ("Expenses:Food:Groceries", "Expenses"),
        ("Liabilities:Card", "Liabilities"),
    )
    rig.applies.rows = (made(1, net=NET4, kinds=kinds),)
    change = rig.get("changes.list")["data"]["items"][0]["change"]
    assert change["net_effect"] == [
        {"account": "Assets:Bank", "commodity": "EUR", "delta": "-10.00", "account_kind": "Assets"},
        {"account": "Liabilities:Card", "commodity": "EUR", "delta": "-90.35", "account_kind": "Liabilities"},
        {"account": "Expenses:Food:Coffee", "commodity": "EUR", "delta": "4.20", "account_kind": "Expenses"},
        {"account": "Expenses:Food:Groceries", "commodity": "EUR", "delta": "96.15", "account_kind": "Expenses"},
    ]


def test_a_broken_account_still_comes_first_and_an_account_of_no_kind_last(rig: ListRig) -> None:
    kinds: tuple[tuple[str, AccountKind], ...] = (("Assets:Bank", "Assets"), ("Liabilities:Card", "Liabilities"))
    rig.applies.rows = (made(1, breaks=1, broken=("Liabilities:Card",), net=NET4, kinds=kinds),)
    lines = rig.get("changes.list")["data"]["items"][0]["change"]["net_effect"]
    assert [(d["account"], d["account_kind"]) for d in lines] == [
        ("Liabilities:Card", "Liabilities"),
        ("Assets:Bank", "Assets"),
        ("Expenses:Food:Coffee", None),
        ("Expenses:Food:Groceries", None),
    ]


def test_a_newer_record_is_a_row_with_its_time_and_newer_and_nothing_else(rig: ListRig) -> None:
    """S-U2 T1: "Recorded by a newer Finzytrack" (the row's words are the window's). Must not pass: the list refused,
    or the row answered as a change or an outside row."""
    at = T0 + timedelta(minutes=2)
    newer = Listed(cid(2), "unknown", None, 2, False, Newer(4, at, 2), True)
    rig.applies.rows = (listed(1, pre=0, post=1), newer)
    items = rig.get("changes.list")["data"]["items"]
    assert [(i["id"], i["change"], i["outside"], i["newer"]) for i in items[:1]] == [(cid(2), None, None, True)]
    assert datetime.fromisoformat(items[0]["at"]) == at
    assert (items[1]["newer"], items[1]["change"]["change_id"]) == (False, cid(1))


# -- S0261 (S-W2 W2a, BL-0450): each change row says whether it is undone, by the one rule ---------------------------


def undoing(n: int, *targets: int, status: str = "applied") -> Listed:
    row = listed(n, pre=n - 1, post=n, status=status)
    assert isinstance(row.summary, Summary)
    return dataclasses.replace(row, summary=dataclasses.replace(row.summary, undoes=tuple(cid(t) for t in targets)))


def test_s0261_each_change_row_says_whether_it_is_undone_and_by_which_change(rig: ListRig) -> None:
    """S-U2 B.2 item 1: `undone` (null: cannot tell) and `undone_by` on each change row, by `app.changes.undone`.
    Must not pass: an undone change told not undone, or one whose undo's outcome is not known told either way."""
    rig.applies.rows = (
        listed(1, pre=0, post=1),
        undoing(2, 1),
        listed(3, pre=2, post=3),
        undoing(4, 3, status="unknown"),
        listed(5, pre=4, post=5),
    )
    items = {i["id"]: i["change"] for i in rig.get("changes.list")["data"]["items"]}
    got = {n: (items[cid(n)]["undone"], items[cid(n)]["undone_by"], items[cid(n)]["undo_refused"]) for n in range(1, 6)}
    assert got == {
        1: (True, cid(2), "undone"),
        2: (False, None, "an_undo"),  # the owner's scope: an undo cannot be undone
        3: (None, cid(4), "cannot_tell"),
        4: (False, None, "not_settled"),
        5: (False, None, None),
    }


def test_s0261_a_filtered_page_still_judges_undone_over_the_whole_trail(rig: ListRig) -> None:
    """The undo is not on the page (the filter leaves it out), yet the change it undid is told undone."""
    rig.applies.rows = (listed(1, pre=0, post=1, accounts=("Assets:Bank",)), undoing(2, 1))
    items = rig.get("changes.list", account="Assets:Bank")["data"]["items"]
    assert [i["id"] for i in items] == [cid(1)]
    assert (items[0]["change"]["undone"], items[0]["change"]["undone_by"]) == (True, cid(2))


def test_s0261_the_tool_says_undone_for_agents_too(rig: ListRig) -> None:
    rig.applies.rows = (listed(1, pre=0, post=1), undoing(2, 1))
    data = data_of(agent_of(rig).call("changes_list", {"workspace": K}))
    change = next(i["change"] for i in data["items"] if i["id"] == cid(1))
    assert (change["undone"], change["undone_by"]) == (True, cid(2))


def test_s0261_scope_a_change_not_applied_is_not_offered_undo(rig: ListRig) -> None:
    rig.applies.rows = (listed(1, pre=0, post=1, status="not_applied"),)
    change = rig.get("changes.list")["data"]["items"][0]["change"]
    assert (change["undone"], change["undo_refused"]) == (False, "not_applied")


def test_s0300_bl0465_a_row_followed_by_a_newer_record_says_newer_after(rig: ListRig) -> None:
    """The list answers the one rule's reason as `changes.get` does (S0300, BL-0465)."""
    at = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    rig.applies.rows = (listed(1, pre=0, post=1), Listed(cid(2), "applied", None, 2, False, Newer(4, at, 2), True))
    items = {i["id"]: i["change"] for i in rig.get("changes.list")["data"]["items"]}
    assert (items[cid(1)]["undone"], items[cid(1)]["undo_refused"]) == (None, "newer_after")


# -- S0301 (BL-0505): an undone change no longer breaks a reconciled balance -----------------------------------------


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        pytest.param({"flagged": "true"}, [3], id="flagged: only the one whose undo cannot be told"),
        pytest.param({"flagged": "false"}, [4, 2, 1], id="not flagged: the undone change and both undos"),
        pytest.param({"kind": "agent", "flagged": "true", "reviewed": "false"}, [3], id="the band's filters"),
    ],
)
def test_s0301_an_undone_change_never_reaches_the_flagged_list(
    rig: ListRig, params: dict[str, str], expected: list[int]
) -> None:
    """BL-0505: the window's Status drops "Breaks balance" and the band leaves on undo (S0280); the filter agrees. A
    change whose undo's outcome is not known stays flagged (cannot tell, the safe side)."""
    rig.applies.rows = (
        made(1, applier=CLAUDE, breaks=1, broken=("Liabilities:Card",)),
        undoing(2, 1),
        made(3, applier=CLAUDE, breaks=1, broken=("Liabilities:Card",)),
        undoing(4, 3, status="unknown"),
    )
    data = rig.get("changes.list", **params)["data"]
    assert ids(data) == [cid(n) for n in expected]
    assert data["total"] == len(expected)
    every = {i["id"]: i["change"] for i in rig.get("changes.list")["data"]["items"]}
    assert (every[cid(1)]["breaks_reconciled"], every[cid(1)]["undone"]) == (1, True)  # the record's count stays


# -- S0310 (BL-0525): only a person's undo clears the flag; (BL-0445) a count of changes beside `total` ---------------


def test_s0310_a_change_an_agent_undid_itself_stays_on_the_flagged_list(rig: ListRig) -> None:
    """The owner's answer (2026-12-12: "Only a person's undo (Recommended)"): Claude Desktop's undo of its own change
    leaves the change under "Breaks a reconciled balance" and the band's filters, while its row still says it is
    undone. Must-not-pass: change 1 under `flagged=false`."""
    own = undoing(2, 1)
    assert isinstance(own.summary, Summary)
    own = dataclasses.replace(own, summary=dataclasses.replace(own.summary, applier=CLAUDE))
    rig.applies.rows = (made(1, applier=CLAUDE, breaks=1, broken=("Liabilities:Card",)), own)
    assert ids(rig.get("changes.list", flagged="true")["data"]) == [cid(1)]
    assert ids(rig.get("changes.list", kind="agent", flagged="true", reviewed="false")["data"]) == [cid(1)]
    assert ids(rig.get("changes.list", flagged="false")["data"]) == [cid(2)]
    every = {i["id"]: i["change"] for i in rig.get("changes.list")["data"]["items"]}
    assert (every[cid(1)]["undone"], every[cid(1)]["undone_by"]) == (True, cid(2))


def test_s0310_total_changes_counts_the_changes_never_the_outside_rows(rig: ListRig) -> None:
    """S-U2 Part A: "Showing 100 of 2,413 changes" (the count is of changes; outside-change rows are not counted).
    `total` still counts rows (the paging contract). A change recorded by a newer Finzytrack is a change. Must-not-pass:
    `total_changes` counting the outside row, leaving out the newer record, or counting the page instead of the
    filter."""
    newer = Listed(cid(7), "unknown", None, 7, False, Newer(4, T0 + timedelta(minutes=7), 7), True)
    rig.applies.rows = (*(listed(n, pre=n - 1, post=n) for n in range(1, 6)), listed(6, pre=40, post=41), newer)
    first = rig.get("changes.list", limit=2)["data"]
    assert (first["total"], first["total_changes"]) == (8, 7)
    later = rig.get("changes.list", limit=2, cursor=first["next_cursor"])["data"]
    assert (later["total"], later["total_changes"]) == (8, 7)
    narrowed = rig.get("changes.list", reviewed="true")["data"]  # a record filter: no outside rows, no newer one
    assert (narrowed["total"], narrowed["total_changes"]) == (6, 6)
