"""`changes.apply` end to end: the composition root's container, the real engine, a demo copy marked as a test copy
(S0238; shared-layer §2.4 item 4, §3.1, §3.2; ADR-0014 as amended; INV-13, INV-01).

The container is `app.main.build_user_container`'s, with one change: its apply service is given the test copy's mark
(`recorded_mark`, as the copy job will record it, BL-0267), since no product workspace carries one before M3. Then:
propose the dinner, apply it, and read the ledger file, the trail's two records and `changes.get`. Since S0281 (W2e)
`txn.add` and `data.undo` are promoted, so on a workspace with no mark (a real ledger) the same apply saves, and its
undo gives the bytes back.
"""

from __future__ import annotations

import functools
import hashlib
import sqlite3
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app import main
from app.domain.errors import DomainError
from app.platform.errors import ErrorCode
from app.workspaces.applies import WorkspaceApplies
from tests.ops.test_operations_real_engine import call, ledger_bytes, newline_of, started, stopped
from tests.platform.trail_faults import unreadable
from tests.workspaces.test_writes_end_to_end import recorded_mark

pytestmark = [pytest.mark.needs_process_control, pytest.mark.inv("INV-13"), pytest.mark.inv("INV-01")]


def marked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> main.UserContainer:
    books = tmp_path / "Demo"
    marks: dict[str, Any] = {}

    def mark(_key: str) -> Any:
        if "mark" not in marks:
            marks["mark"] = recorded_mark(books)
        return marks["mark"]

    monkeypatch.setattr(main, "WorkspaceApplies", functools.partial(WorkspaceApplies, mark=mark))
    return started(tmp_path)


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[main.UserContainer]:
    container = marked(tmp_path, monkeypatch)
    try:
        yield container
    finally:
        stopped(container)


def dinner(user: main.UserContainer, key: str, **over: Any) -> dict[str, Any]:
    names = [a.name for a in call(user, "accounts.list", key, {"limit": 1000}).envelope.data.items if a.declared]
    spend = next(n for n in names if n.startswith("Expenses:"))
    pay = next(n for n in names if n.startswith(("Assets:", "Liabilities:")))
    return {
        "date": "2026-11-20",
        "payee": "Corner Bistro",
        "narration": "Dinner",
        "postings": [{"account": spend, "amount": "45.00", "commodity": "USD"}, {"account": pay}],
        "reason": "the user asked to add last night's dinner",
        **over,
    }


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.mark.op("changes.apply")
@pytest.mark.op("changes.get")
@pytest.mark.cap("CAP-AI-PROPOSALS")
def test_an_applied_dinner_is_in_the_file_and_recorded_before_and_after(
    copy: main.UserContainer, tmp_path: Path
) -> None:
    key = copy.current_workspace().key
    assert key is not None
    folder = tmp_path / "Demo"
    before = ledger_bytes(folder)
    plan = call(copy, "transactions.add", key, dinner(copy, key)).envelope.data
    answer = call(copy, "changes.apply", key, {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash})
    assert answer.envelope.meta.ledger_version is not None
    applied = answer.envelope.data
    assert applied.status == "applied"
    after = ledger_bytes(folder)
    [changed] = [p for p in after if after[p] != before.get(p)]
    assert set(after) == set(before)
    text = after[changed].decode()
    assert text.startswith(before[changed].decode())  # the dinner is added at the end, nothing else changed
    nl = newline_of(before[changed])  # the file's own line ending is kept (CRLF in a Windows checkout; S0247)
    assert f'2026-11-20 * "Corner Bistro" "Dinner"{nl}' in text[len(before[changed].decode()) :]

    activity = tmp_path / "local" / "local" / key / "activity"
    names = sorted(p.name for p in activity.iterdir())
    assert names == [f"{applied.change_id}.outcome.json", f"{applied.change_id}.pending.json"]
    got = call(copy, "changes.get", key, {"change_id": applied.change_id}).envelope.data
    assert (got.status, got.code) == ("applied", None)
    record = got.change
    assert record is not None
    assert [(f.path, f.pre_sha, f.post_sha) for f in record.files] == [
        (changed, sha(before[changed]), sha(after[changed]))
    ]
    assert record.reason == "the user asked to add last night's dinner"
    assert (record.proposer.kind, record.applier.kind, record.op, record.mutator) == (
        "window",
        "window",
        "transactions.add@1",
        "txn.add",
    )
    assert record.entries is not None
    assert plan.entries is not None
    assert record.entries[0].content_hash == plan.entries[0].content_hash
    spend, pay = (p["account"] for p in dinner(copy, key)["postings"])
    assert set(record.accounts) == {spend, pay}

    again = call(copy, "changes.apply", key, {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash})
    assert again.envelope.data == applied  # the same change, never a second save (T1)
    assert ledger_bytes(folder) == after


@pytest.mark.op("changes.apply")
def test_a_file_changed_after_the_preview_is_not_applied_and_recorded_so(
    copy: main.UserContainer, tmp_path: Path
) -> None:
    key = copy.current_workspace().key
    assert key is not None
    folder = tmp_path / "Demo"
    plan = call(copy, "transactions.add", key, dinner(copy, key)).envelope.data
    root = folder / "main.beancount"
    root.write_bytes(root.read_bytes() + b"; an edit in another editor\n")
    edited = ledger_bytes(folder)
    with pytest.raises(DomainError) as e:
        call(copy, "changes.apply", key, {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash})
    assert e.value.code in {ErrorCode.LEDGER_EXTERNALLY_CHANGED, ErrorCode.WORKSPACE_NOT_READY}
    assert ledger_bytes(folder) == edited  # nothing written
    change_id, _ = copy.plans.change_of(key, plan.plan_id) or ("", "")
    got = call(copy, "changes.get", key, {"change_id": change_id}).envelope.data
    assert (got.status, got.code) == ("not_applied", e.value.code)


@pytest.mark.op("changes.apply")
@pytest.mark.op("changes.propose_undo")
@pytest.mark.cap("CAP-DATA-UNDO")
def test_s0281_on_a_real_ledger_the_dinner_is_saved_recorded_and_undone_back_to_its_bytes(tmp_path: Path) -> None:
    """S0281 (W2e, BL-0454; ADR-0014 as amended; owner, 2026-12-09: "Promote (Recommended)"): `txn.add` and
    `data.undo` are promoted, so on a workspace with no test-copy mark (the product's every workspace before M3: a real
    ledger) the dinner is saved and recorded, and its undo is saved and recorded, giving back the ledger's bytes before
    the dinner exactly (INV-13: every applied change can be undone). Before S0281 the apply was
    `UNPROMOTED_MUTATOR_ON_REAL_LEDGER`, nothing written or recorded."""
    user = started(tmp_path)
    try:
        key = user.current_workspace().key
        assert key is not None
        folder = tmp_path / "Demo"
        before = ledger_bytes(folder)
        plan = call(user, "transactions.add", key, dinner(user, key)).envelope.data
        applied = call(user, "changes.apply", key, {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash})
        assert applied.envelope.data.status == "applied"
        change = applied.envelope.data.change_id
        assert ledger_bytes(folder) != before
        call(user, "workspace.version", key, {})  # waits for the save's rebuild
        undo = call(user, "changes.propose_undo", key, {"change_id": change}).envelope.data
        args = {"plan_id": undo.plan_id, "preview_hash": undo.preview_hash}
        undone = call(user, "changes.apply", key, args).envelope.data
        assert undone.status == "applied"
        assert ledger_bytes(folder) == before
        got = call(user, "changes.get", key, {"change_id": change}).envelope.data
        assert (got.status, got.undone, got.undone_by) == ("applied", True, undone.change_id)
        records = sorted(p.name for p in (tmp_path / "local" / "local" / key / "activity").iterdir())
        assert len([r for r in records if r.endswith(".pending.json")]) == 2
    finally:
        stopped(user)


@pytest.mark.op("changes.get")
def test_rt1_a_saved_dinner_whose_folder_cannot_be_read_is_unknown(copy: main.UserContainer, tmp_path: Path) -> None:
    """S0238 round 1 (V1, F1, SF1; the data-safety red team's repro): the session's memory gone (a restart, or past
    `MAX_ENDED`) and the activity folder unreadable: `unknown`, never "not applied" for the saved dinner."""
    key = copy.current_workspace().key
    assert key is not None
    before = ledger_bytes(tmp_path / "Demo")
    plan = call(copy, "transactions.add", key, dinner(copy, key)).envelope.data
    args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}
    applied = call(copy, "changes.apply", key, args).envelope.data
    assert applied.status == "applied"
    assert ledger_bytes(tmp_path / "Demo") != before
    copy.changes._flights.clear()  # pyright: ignore[reportPrivateUsage] (the memory gone, as after a restart)
    with unreadable(tmp_path / "local" / "local" / key / "activity"):
        got = call(copy, "changes.get", key, {"change_id": applied.change_id}).envelope.data
    assert got.status == "unknown"


@pytest.mark.op("changes.get")
def test_rt5_a_change_in_a_long_commodity_reads_back_with_its_record(copy: main.UserContainer, tmp_path: Path) -> None:
    """S0238 round 2 (R2-1, F5; the data-safety red team's repro): a change saved in a commodity Beancount takes
    (36 characters) is recorded and read back with its record, the commodity wrapped as text."""
    key = copy.current_workspace().key
    assert key is not None
    long = "VANGUARD_TOTAL_STOCK_MARKET_IDX_FUND"
    d = dinner(copy, key)
    d["postings"] = [
        {**d["postings"][0], "commodity": long},
        {**d["postings"][1], "amount": "-45.00", "commodity": long},
    ]
    plan = call(copy, "transactions.add", key, d).envelope.data
    acks = [e.key for e in plan.new_errors]
    args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash, "acknowledged_error_keys": acks}
    applied = call(copy, "changes.apply", key, args).envelope.data
    assert applied.status == "applied"
    copy.changes._flights.clear()  # pyright: ignore[reportPrivateUsage] (the memory gone, as after a restart)
    got = call(copy, "changes.get", key, {"change_id": applied.change_id}).envelope.data
    assert got.status == "applied"
    assert got.change is not None
    assert {d.commodity for d in got.change.net_effect} == {long}


@pytest.mark.op("changes.list")
@pytest.mark.cap("CAP-AI-PROPOSALS")
def test_the_list_shows_both_changes_and_the_outside_edit_between_them(
    copy: main.UserContainer, tmp_path: Path
) -> None:
    """S0240 (BL-0409; shared-layer §3.2): two dinners applied with an editor's edit of the same file between them:
    the list answers the second, an "Outside change, no Undo" row naming the file, then the first; find by entry
    answers the change that wrote that entry."""
    key = copy.current_workspace().key
    assert key is not None
    folder = tmp_path / "Demo"

    def apply(narration: str) -> tuple[str, str]:
        plan = call(copy, "transactions.add", key, dinner(copy, key, narration=narration)).envelope.data
        args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}
        applied = call(copy, "changes.apply", key, args).envelope.data
        assert applied.status == "applied"
        assert plan.entries is not None
        hashed = plan.entries[0].content_hash
        assert hashed is not None
        return applied.change_id, hashed

    before = ledger_bytes(folder)
    first, first_entry = apply("Dinner")
    after = ledger_bytes(folder)
    [changed] = [p for p in after if after[p] != before.get(p)]  # the file the dinners go to
    path = Path(changed)
    path.write_bytes(path.read_bytes() + b"; an edit in another editor\n")
    call(copy, "workspace.version", key, {})  # the focus check sees it and rebuilds
    second, _ = apply("Second dinner")

    page = call(copy, "changes.list", key, {}).envelope.data
    rows = page.items
    assert [r.id for r in rows] == [second, f"outside-{second}", first]
    out = rows[1].outside
    assert out is not None
    assert out.next_change == second
    assert [(f.path, f.last_change) for f in out.files] == [(changed, first)]
    assert page.total == 3
    found = call(copy, "changes.list", key, {"entry": first_entry}).envelope.data
    assert [r.id for r in found.items] == [first]


@pytest.mark.op("changes.list")
def test_rt5_an_editors_edit_before_a_change_that_cannot_be_told_is_still_shown(
    copy: main.UserContainer, tmp_path: Path
) -> None:
    """S0240 round 1 (DS V-2 High, the red team's rt5): apply, an editor's edit, apply then a crash before its outcome
    (the record alone, the memory gone: `unknown`), apply. Whether the middle change saved or not, the file was changed
    outside Finzytrack: the list shows an outside row, after the first change."""
    key = copy.current_workspace().key
    assert key is not None
    folder = tmp_path / "Demo"

    def apply(narration: str) -> str:
        plan = call(copy, "transactions.add", key, dinner(copy, key, narration=narration)).envelope.data
        applied = call(copy, "changes.apply", key, {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash})
        assert applied.envelope.data.status == "applied"
        return applied.envelope.data.change_id

    before = ledger_bytes(folder)
    first = apply("Dinner")
    after = ledger_bytes(folder)
    [changed] = [p for p in after if after[p] != before.get(p)]
    path = Path(changed)
    path.write_bytes(path.read_bytes() + b"; an edit in another editor\n")
    call(copy, "workspace.version", key, {})
    second = apply("Second dinner")
    (tmp_path / "local" / "local" / key / "activity" / f"{second}.outcome.json").unlink()  # a crash before it
    copy.changes._flights.clear()  # pyright: ignore[reportPrivateUsage] (a new session's memory)
    call(copy, "workspace.version", key, {})  # waits for the save's rebuild
    third = apply("Third dinner")

    rows = call(copy, "changes.list", key, {}).envelope.data.items
    assert [r.id for r in rows] == [third, f"outside-{third}", second, first]
    middle = rows[2].change
    assert middle is not None
    assert middle.status == "unknown"
    out = rows[1].outside
    assert out is not None
    assert [(f.path, f.last_change) for f in out.files] == [(changed, first)]


@pytest.mark.op("changes.list")
@pytest.mark.op("changes.apply")
@pytest.mark.op("changes.set_aside_damaged")
def test_a_record_that_cannot_be_read_refuses_the_list_and_the_next_save_until_it_is_set_aside(
    copy: main.UserContainer, tmp_path: Path
) -> None:
    """S0240 round 2 (owner, 2026-12-05: "Fail closed (Recommended)"): one change saved, its record made unreadable,
    a new session: the list is `TRAIL_RECORDS_DAMAGED` (round 3) and the next apply `TRAIL_RECORD_UNREADABLE`, the
    ledger unchanged. Round 3 (the owner's "Atomic + way out now"): the set-aside moves it, then the list says one
    change is set aside and the next apply saves."""
    key = copy.current_workspace().key
    assert key is not None
    folder = tmp_path / "Demo"
    plan = call(copy, "transactions.add", key, dinner(copy, key)).envelope.data
    first = call(copy, "changes.apply", key, {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}).envelope.data
    record = tmp_path / "local" / "local" / key / "activity" / f"{first.change_id}.pending.json"
    record.write_bytes(record.read_bytes()[:-5])  # torn
    copy.changes._flights.clear()  # pyright: ignore[reportPrivateUsage] (a new session's memory)
    copy.changes._seqs.clear()  # pyright: ignore[reportPrivateUsage] (its places too)
    with pytest.raises(DomainError) as listed:
        call(copy, "changes.list", key, {})
    assert listed.value.code == ErrorCode.TRAIL_RECORDS_DAMAGED
    call(copy, "workspace.version", key, {})
    before = ledger_bytes(folder)
    plan = call(copy, "transactions.add", key, dinner(copy, key, narration="Again")).envelope.data
    with pytest.raises(DomainError) as applied:
        call(copy, "changes.apply", key, {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash})
    assert applied.value.code == ErrorCode.TRAIL_RECORD_UNREADABLE
    assert ledger_bytes(folder) == before
    assert call(copy, "changes.set_aside_damaged", key, {"request_id": str(uuid.uuid4())}).envelope.data.moved == 1
    page = call(copy, "changes.list", key, {}).envelope.data
    assert (page.items, page.set_aside) == ([], 1)
    plan = call(copy, "transactions.add", key, dinner(copy, key, narration="Once more")).envelope.data
    saved = call(copy, "changes.apply", key, {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash})
    assert saved.envelope.data.status == "applied"
    assert ledger_bytes(folder) != before


@pytest.mark.op("changes.apply")
@pytest.mark.cap("CAP-DATA-MIRROR")
def test_s1022_per_posting_errors_keep_the_cache_small(copy: main.UserContainer, tmp_path: Path) -> None:
    """The S1021 data-safety red team's RT-1, end to end (S1022): one `transactions.add` of 1,500 postings in a
    commodity their account's `open` does not allow is 1,500 Beancount errors, each carrying the whole entry. Saved
    through `changes.apply`, the rebuilt mirror generation stores the entry once: it is under 5 MB larger than the
    one before (on the base f50f4a64 the new generation was 531 MB: 1,500 copies of the 1,500-posting entry). The
    v0.2.2 view still gives each error its entry."""
    key = copy.current_workspace().key
    assert key is not None
    k = 1500
    base = dinner(copy, key, narration="wrong-commodity")
    spend, pay = base["postings"][0]["account"], base["postings"][1]["account"]
    request = {**base, "postings": [{"account": spend, "amount": "1", "commodity": "ZZZ"}] * k + [{"account": pay}]}

    def generations() -> list[Path]:
        return [p for p in (tmp_path / "cache").rglob("gen-*.db") if p.is_file()]

    largest_before = max(p.stat().st_size for p in generations())
    seen = set(generations())
    plan = call(copy, "transactions.add", key, request).envelope.data
    assert len(plan.new_errors) >= k
    keys = sorted({e.key for e in plan.new_errors})
    applied = call(
        copy,
        "changes.apply",
        key,
        {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash, "acknowledged_error_keys": keys},
    ).envelope.data
    assert applied.status == "applied", applied
    call(copy, "workspace.version", key, {})
    fresh = [p for p in generations() if p not in seen]
    assert fresh, "the save published no generation"
    new = max(fresh, key=lambda p: p.stat().st_mtime_ns)
    assert new.stat().st_size < largest_before + 5_000_000, (largest_before, new.stat().st_size)
    con = sqlite3.connect(f"file:{new}?mode=ro", uri=True)
    try:
        held = con.execute("SELECT COUNT(*) FROM m_ledger_error_entries").fetchone()[0]
        joined = con.execute("SELECT COUNT(*) FROM ledger_errors WHERE entry_json LIKE '%wrong-commodity%'").fetchone()[
            0
        ]
    finally:
        con.close()
    assert joined >= k
    assert held < joined
