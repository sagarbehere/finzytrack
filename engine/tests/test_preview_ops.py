"""The preview's op on the protocol (`ledger_engine.protocol.preview`; `design/specs/engine-jobs.md` §2's `preview`,
§5.1, §7; S0116), on the real file system (macOS, fresh `tmp_path` folders): `open` publishes a generation, then
`preview` checks a change against it with the write-safety contract and writes nothing; the plan it returns passes
the save's gate. Answered only by an engine that holds the engine lock. The edit producer is the test-only one
(`tests/ledger/producer.py`), registered for each test under `producer.TEST_MUTATOR`."""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any, override

import pytest

from ledger_engine.kernel.ledger_set import decode
from ledger_engine.ledger import overlay, preview
from ledger_engine.ledger.core import effect
from ledger_engine.mirror import publish as pb
from ledger_engine.mirror.core import schema
from ledger_engine.mirror.store import SqliteStore
from ledger_engine.protocol.save import engine_build
from tests.fresh_engine import fresh_engine
from tests.ledger import producer
from tests.ledger.cloud_unavailable_support import offline
from tests.ledger.lookup import mirror_of
from tests.mirror.publish_support import current_in
from tests.save_ops_support import Channel, engine, request

pytestmark = [
    pytest.mark.inv("INV-01"),
    pytest.mark.inv("INV-22"),
]

# A failing balance assertion (line 9) and a booking error (the sale, line 6): the baseline holds both.
MAIN = (
    b'option "operating_currency" "USD"\n'
    b"2024-01-01 open Assets:Broker\n"
    b"2024-01-01 open Assets:Pay USD\n"
    b'2024-01-02 * "buy"\n'
    b"  Assets:Broker  1 HOO {10 USD}\n"
    b"  Assets:Pay\n"
    b'2024-01-03 * "sell"\n'
    b"  Assets:Broker  -1 HOO {11 USD}\n"
    b"  Assets:Pay\n"
    b"2024-01-10 balance Assets:Pay  5 USD\n"
)
BUY = '2024-01-02 * "buy"\n  memo: "s0116"\n  Assets:Broker  1 HOO {10 USD}\n  Assets:Pay\n'


@pytest.fixture
def ws(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, dict[str, Any]]:
    monkeypatch.setitem(preview.PRODUCERS, producer.TEST_MUTATOR, producer.produce_json)
    led = tmp_path / "L"
    led.mkdir()
    main = led / "main.bean"
    main.write_bytes(MAIN)
    ald = tmp_path / "app"
    (ald / "locks").mkdir(parents=True)
    (tmp_path / "cache").mkdir()
    return main, ald, {"root": str(main), "app_local_data": str(ald), "workspace_key": "k1", "lineage": "lin1"}


def opened(ald: Path, params: dict[str, Any]) -> int:
    o = {**params, "floor": 0, "today": "2026-11-14", "built_at": "2026-11-14T10:00:00+05:30"}
    reply = json.loads(engine(ald).handle(request("open", o, 2), Channel(2, proceed=False)))
    assert reply["ok"], reply
    assert reply["result"]["outcome"] == "loaded", reply
    return int(reply["result"]["number"])


def edits(main: Path, *items: dict[str, Any]) -> dict[str, Any]:
    return {"edits": [{"path": str(main), **i} for i in items]}


def call(
    ald: Path | None, params: dict[str, Any], generation: int, req: dict[str, Any], mutator: str = producer.TEST_MUTATOR
) -> dict[str, Any]:
    events = Channel(3, proceed=False)
    p = {**params, "generation": generation, "mutator": mutator, "request": req}
    reply = json.loads(engine(ald).handle(request("preview", p, 3), events))
    reply["events"] = [m.get("phase") for m in events.sent]
    return reply


def tree(folder: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file() or p.is_symlink()}


def replace_buy(main: Path) -> dict[str, Any]:
    return edits(main, {"kind": "replace", "line": 4, "date": "2024-01-02", "keyword": "txn", "text": BUY})


def test_a_preview_prepares_a_plan_that_the_save_then_lands(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """The replace adds a line above both old errors: neither is new (the baseline read from the published mirror is
    keyed as the candidate's errors are). The preview writes nothing; its plan passes the save's gate."""
    main, ald, params = ws
    number = opened(ald, params)
    before = tree(main.parent.parent)
    reply = call(ald, params, number, replace_buy(main))
    assert reply["ok"], reply
    result = reply["result"]
    assert (result["outcome"], result["new_errors"], result["errors"], result["step"]) == ("prepared", [], 2, None)
    [f] = result["files"]
    assert f["path"] == str(main)
    assert f["text"] == MAIN.decode().replace('2024-01-02 * "buy"\n', '2024-01-02 * "buy"\n  memo: "s0116"\n')
    assert reply["events"] == ["checking_change"]
    assert (reply["decision"]["table"], reply["decision"]["version"], reply["decision"]["output"]) == (
        "engine.preview",
        7,
        "prepared",
    )
    assert reply["decision"]["inputs"] == {
        "files": 1,
        "new_errors": 0,
        "errors": 2,
        "step": None,
        "reason": None,
        "stale": None,
        "net_effect": 0,
        "entries": None,
        "later": 0,
        "pads": 0,
    }
    # a replace: no balance moves, no entry list, no pad
    assert (result["net_effect"], result["entries"], result["pads"]) == ([], None, [])
    assert [(x["start"], x["old"][:18]) for x in f["splices"]] == [(MAIN.index(b"2024-01-02"), '2024-01-02 * "buy"')]
    assert tree(main.parent.parent) == before  # nothing written: not the ledger, the mirror or the journals
    assert decode(result["fingerprint"].encode()).root == str(main)

    save = {
        "session": "s1",
        "job": "j1",
        "workspace_key": "k1",
        "lineage": "lin1",
        "root": str(main),
        "changes": [{"path": f["path"], "pre": f["pre"], "post": f["text"]}],
        "fingerprint": result["fingerprint"],
        "app_local_data": str(ald),
        "confine": None,
    }
    saved = json.loads(engine(ald).handle(request("save", save, 4), Channel(4, proceed=True)))
    assert saved["ok"], saved
    assert saved["result"]["outcome"] == "saved", saved
    assert main.read_text() == f["text"]


def test_a_new_error_is_listed_with_its_key(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    main, ald, params = ws
    number = opened(ald, params)
    req = edits(main, {"kind": "insert", "text": "2024-01-20 balance Assets:Pay  0 USD\n", "default_file": str(main)})
    del req["edits"][0]["path"]
    result = call(ald, params, number, req)["result"]
    assert result["outcome"] == "prepared"
    [e] = result["new_errors"]
    assert (e["type"], e["path"], e["line"], len(e["key"])) == ("BalanceError", str(main), 12, 64)


TXN_ADD = {
    "date": "2024-01-05",
    "flag": "*",
    "payee": None,
    "narration": "top-up",
    "tags": [],
    "links": [],
    "postings": [
        {"account": "Assets:Pay", "amount": "-3", "commodity": "USD"},
        {"account": "Assets:Broker", "amount": None, "commodity": None},
    ],
}


def test_a_txn_add_preview_answers_what_the_plan_does(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """Protocol v3 (S0235) through the op, with the shipped producer and the published mirror's balances: the
    splice, the net effect (the mirror's sums subtracted), the added entry, and the new balance error with its account
    and date (the old failing assertion's message changes, so its key is new). The decision holds counts only."""
    main, ald, params = ws
    number = opened(ald, params)
    before = tree(main.parent.parent)
    reply = call(ald, params, number, TXN_ADD, mutator="txn.add")
    assert reply["ok"], reply
    result = reply["result"]
    assert result["outcome"] == "prepared", result
    [f] = result["files"]
    added = '\n2024-01-05 * "top-up"\n  Assets:Pay  -3 USD\n  Assets:Broker\n'
    assert f["text"] == MAIN.decode() + added
    assert f["splices"] == [{"start": len(MAIN), "end": len(MAIN), "old": "", "new": added, "at": len(MAIN)}]
    assert result["net_effect"] == [
        {"account": "Assets:Broker", "commodity": "USD", "delta": "3"},
        {"account": "Assets:Pay", "commodity": "USD", "delta": "-3"},
    ]
    [e] = result["entries"]
    assert (e["change"], e["date"], e["flag"], e["payee"], e["narration"], e["old"]) == (
        "added",
        "2024-01-05",
        "*",
        None,
        "top-up",
        None,
    )
    assert e["postings"] == [
        {"account": "Assets:Pay", "amount": "-3", "commodity": "USD"},
        {"account": "Assets:Broker", "amount": "3", "commodity": "USD"},
    ]
    assert len(e["key_digest"]) == len(e["content_hash"]) == 64
    [err] = result["new_errors"]
    assert (err["type"], err["account"], err["date"]) == ("BalanceError", "Assets:Pay", "2024-01-10")
    # protocol v4 (S0239): the numbers: the buy's -10 USD and the top-up's -3 (the refused sale books nothing)
    assert err["balance"] == {"expected": "5", "actual": "-13", "commodity": "USD"}
    inputs = reply["decision"]["inputs"]
    assert (inputs["net_effect"], inputs["entries"]) == (2, 1)
    assert "Assets" not in json.dumps(reply["decision"])
    assert "top-up" not in json.dumps(reply["decision"])
    assert tree(main.parent.parent) == before


def test_a_txn_add_request_that_is_not_a_transaction_is_refused_at_the_plan(
    ws: tuple[Path, Path, dict[str, Any]],
) -> None:
    _main, ald, params = ws
    number = opened(ald, params)
    bad = {**TXN_ADD, "narration": "two\nlines"}
    result = call(ald, params, number, bad, mutator="txn.add")["result"]
    assert (result["outcome"], result["step"], result["reason"], result["files"]) == (
        "refused",
        "plan",
        "bad_request",
        [],
    )
    assert (result["net_effect"], result["entries"]) == ([], None)


def test_an_unknown_mutator_is_refused_at_the_plan(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    main, ald, params = ws
    number = opened(ald, params)
    result = call(ald, params, number, replace_buy(main), mutator="account.create")["result"]
    assert (result["outcome"], result["step"], result["reason"], result["files"]) == (
        "refused",
        "plan",
        "unknown_mutator",
        [],
    )


def test_a_target_the_producer_cannot_locate_is_refused_at_the_plan(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    main, ald, params = ws
    number = opened(ald, params)
    req = edits(main, {"kind": "replace", "line": 5, "date": "2024-01-02", "keyword": "txn", "text": BUY})
    result = call(ald, params, number, req)["result"]
    assert (result["outcome"], result["step"], result["reason"]) == ("refused", "plan", "no_entry_at_position")


def published_stamp(ald: Path) -> str:
    mirror = ald.parent / "cache" / "workspaces" / "k1" / "mirror"
    con = sqlite3.connect(f"{(mirror / str(current_in(mirror))).as_uri()}?mode=ro", uri=True)
    try:
        return str(dict(con.execute("SELECT key, value FROM m_meta").fetchall())["fingerprint"])
    finally:
        con.close()


def with_glob(main: Path) -> Path:
    """An `include` pattern, so a stamp must name it (S0118 round 1, red team RT-F1)."""
    sub = main.parent / "sub"
    sub.mkdir()
    (sub / "a.bean").write_text("2024-01-01 open Assets:A\n")
    main.write_bytes(MAIN + b'include "sub/*.bean"\n')
    return sub


def test_no_published_generation_is_stale_with_no_hint(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """S0118 round 1 (red team RT-F1; owner, 2026-11-14: "Narrow the scope (Recommended)"): with no stamp of this
    ledger there is no set to rebuild from that names its include patterns (the root alone would drop them), so the
    answer carries no hint and nothing is queued; a reopen builds the mirror (engine-jobs §15)."""
    main, ald, params = ws
    with_glob(main)
    result = call(ald, params, 1, replace_buy(main))["result"]
    assert (result["outcome"], result["stale"], result["fingerprint"]) == ("stale", "unpublished", None)


def test_another_generation_than_the_plan_s_is_stale_with_no_hint(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """@regression-guard (no stale answer carried a fingerprint on the base): the mirror may be fresh, so the caller
    plans again on the current generation; nothing to rebuild."""
    main, ald, params = ws
    number = opened(ald, params)
    result = call(ald, params, number + 1, replace_buy(main))["result"]
    assert (result["outcome"], result["stale"], result["fingerprint"]) == ("stale", "other_generation", None)


def test_a_disk_changed_since_the_publish_is_stale_with_the_published_stamp_as_its_hint(
    ws: tuple[Path, Path, dict[str, Any]],
) -> None:
    main, ald, params = ws
    number = opened(ald, params)
    main.write_bytes(MAIN + b"2024-02-01 open Assets:Other\n")
    result = call(ald, params, number, replace_buy(main))["result"]
    assert (result["outcome"], result["stale"], result["files"]) == ("stale", "not_fresh", [])
    assert result["fingerprint"] == published_stamp(ald)  # the generation's own stamp, as published


def rebuilt(ald: Path, params: dict[str, Any], fingerprint: str) -> dict[str, Any]:
    """The sidecar's rebuild job: tries again with the answer's fingerprint after `moved`, at most 3 tries (§7)."""
    result: dict[str, Any] = {}
    for _ in range(3):
        p = {
            **params,
            "fingerprint": fingerprint,
            "floor": 0,
            "today": "2026-11-14",
            "built_at": "2026-11-14T10:00:00Z",
        }
        reply = json.loads(engine(ald).handle(request("rebuild", p, 5), Channel(5, proceed=False)))
        assert reply["ok"], reply
        result = reply["result"]
        if result["outcome"] != "moved":
            return result
        fingerprint = result["fingerprint"]
    raise AssertionError(result)


def test_a_rebuild_from_the_hint_keeps_the_stamps_include_patterns(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """@regression-guard (the stamp's hint was right on the base; the root-only hint was not, RT-F1): a file a sync
    tool adds under a glob include makes the generation not fresh; the rebuild from the answer's hint publishes a
    stamp that still names the pattern, so the next file added under it is seen as a change too (ADR-0015)."""
    main, ald, params = ws
    sub = with_glob(main)
    number = opened(ald, params)
    (sub / "b.bean").write_text("2024-01-01 open Assets:B\n")
    first = call(ald, params, number, replace_buy(main))["result"]
    assert (first["outcome"], first["stale"]) == ("stale", "not_fresh")
    assert decode(first["fingerprint"].encode()).globs  # the stamp names the pattern
    done = rebuilt(ald, params, first["fingerprint"])
    assert (done["outcome"], done["publish"]) == ("loaded", "published")
    # the pattern as Beancount joins it (`os.path.join(folder, "sub/*.bean")`: `...\\sub/*.bean` on Windows)
    assert [g for g, _ in decode(published_stamp(ald).encode()).globs] == [os.path.join(str(main.parent), "sub/*.bean")]
    assert call(ald, params, done["number"], replace_buy(main))["result"]["outcome"] == "prepared"
    (sub / "c.bean").write_text("2024-01-01 open Assets:C\n")
    again = call(ald, params, done["number"], replace_buy(main))["result"]
    assert (again["outcome"], again["stale"]) == ("stale", "not_fresh")


def test_S1016_a_file_under_a_pattern_the_stamp_lacks_is_never_counted_as_the_plan_s_effect(
    ws: tuple[Path, Path, dict[str, Any]],
) -> None:
    """S1016 (broad review A-20, R-37): publish.md §11 "the stamp's globs": an `include` glob an outside edit added
    between a save and its rebuild is missing from that rebuild's stamp (the hint did not name it), so a file that
    appears under it later leaves the generation fresh by its stamp. The candidate's load reads that file, the
    generation never did: the preview must not list the file's postings in `net_effect` as what the plan does (a
    false outcome). Must not pass: an answer `prepared` whose `net_effect` holds `Assets:Pay` and `Assets:Broker`
    moved by the outside file's 7 USD, for a plan that only adds a metadata line."""
    main, ald, params = ws
    opened(ald, params)
    hint = published_stamp(ald)  # the save's plan: no glob
    (main.parent / "extra").mkdir()
    main.write_bytes(MAIN + b'include "extra/*.bean"\n')  # an outside edit before the queued rebuild
    done = rebuilt(ald, params, hint)
    assert (done["outcome"], done["publish"]) == ("loaded", "published")
    assert not decode(published_stamp(ald).encode()).globs  # the window: the stamp lacks the pattern
    (main.parent / "extra" / "a.bean").write_text(
        '2024-02-01 * "outside"\n  Assets:Pay  7 USD\n  Assets:Broker  -7 USD\n'
    )  # a sync tool adds a file under the pattern
    result = call(ald, params, done["number"], replace_buy(main))["result"]
    assert (result["outcome"], result["stale"], result["files"], result["net_effect"]) == (
        "stale",
        "not_fresh",
        [],
        [],
    ), result
    hint = result["fingerprint"]
    assert [g for g, _ in decode(hint.encode()).globs] == [os.path.join(str(main.parent), "extra/*.bean")]
    again = rebuilt(ald, params, hint)  # the sidecar's rebuild from the answer's hint loads and stamps the pattern
    assert (again["outcome"], again["publish"]) == ("loaded", "published")
    planned = call(ald, params, again["number"], replace_buy(main))["result"]
    assert (planned["outcome"], planned["net_effect"]) == ("prepared", [])  # the file is now the baseline's


def test_S1016_a_document_file_only_the_plan_reads_still_prepares(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """@regression-guard (S1016's check reads files and include patterns only): a `document` entry the plan adds names
    a file no generation read; the plan's own load reads it, and that is the plan's, never a stale baseline."""
    main, ald, params = ws
    number = opened(ald, params)
    (main.parent / "receipt.pdf").write_bytes(b"%PDF")
    text = '2024-01-20 document Assets:Pay "receipt.pdf"\n'
    req = {"edits": [{"kind": "insert", "text": text, "default_file": str(main)}]}
    result = call(ald, params, number, req)["result"]
    assert result["outcome"] == "prepared", result


def test_another_ledger_s_generation_is_stale_with_no_hint(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """Never a hint of another root: the engine's `rebuild` refuses one (`params.root: not the fingerprint's root`)."""
    main, ald, params = ws
    number = opened(ald, params)
    other = main.parent / "other.bean"
    other.write_bytes(MAIN)
    result = call(ald, {**params, "root": str(other)}, number, replace_buy(other))["result"]
    assert (result["outcome"], result["stale"], result["fingerprint"]) == ("stale", "not_fresh", None)


class BadStamp(SqliteStore):
    """The published generation's stamp cannot be decoded."""

    @override
    def meta(self, d: Any, name: str) -> pb.Meta | None:
        m = super().meta(d, name)
        return None if m is None else dataclasses.replace(m, fingerprint="not a fingerprint")


def test_a_stamp_that_cannot_be_decoded_is_not_fresh_with_no_hint(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    main, ald, params = ws
    number = opened(ald, params)
    a = preview.run(
        preview.Ports(store=BadStamp()),
        str(main),
        number,
        producer.TEST_MUTATOR,
        replace_buy(main),
        where(ald, engine_build()),
        NoJob(),
    )
    assert (a.outcome, a.stale, a.hint) == ("stale", "not_fresh", None)


def drop_errors(ald: Path) -> None:
    """The published generation's `ledger_errors` made unreadable (its table gone), the rest of it intact."""
    mirror = ald.parent / "cache" / "workspaces" / "k1" / "mirror"
    table = next(t for t in schema.TABLES if t.name == "ledger_errors")
    con = sqlite3.connect(mirror / str(current_in(mirror)))
    try:
        con.execute(f"DROP TABLE {table.base}")
        con.commit()
    finally:
        con.close()


@pytest.mark.parametrize("job", ["open", "rebuild"])
def test_a_generation_whose_errors_cannot_be_read_is_not_fresh_and_is_built_again(
    ws: tuple[Path, Path, dict[str, Any]], job: str
) -> None:
    """S0118 round 1 (verifier V1; owner, 2026-11-14: "Align freshness (Recommended)"): the preview cannot use a
    generation whose error table it cannot read as its baseline, so the open and the rebuild do not take it as fresh
    (`publishing.fresh_current`): they build a new one, and the preview prepares a plan on it."""
    main, ald, params = ws
    number = opened(ald, params)
    stamp = published_stamp(ald)
    drop_errors(ald)
    assert call(ald, params, number, replace_buy(main))["result"]["stale"] == "unpublished"
    if job == "open":
        again = opened(ald, params)  # `loaded`, never `fresh` (asserted by `opened`)
    else:
        done = rebuilt(ald, params, stamp)
        assert (done["outcome"], done["publish"]) == ("loaded", "published")
        again = int(done["number"])
    assert again != number
    assert call(ald, params, again, replace_buy(main))["result"]["outcome"] == "prepared"


def test_an_open_journal_is_paused_and_nothing_is_loaded_over_it(
    ws: tuple[Path, Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """§7: no result over an unfinished save, and its half-written files are not loaded (no plugin runs on them)."""
    main, ald, params = ws
    number = opened(ald, params)
    journal = ald / "local" / "k1" / "journal"
    journal.mkdir(parents=True)
    (journal / "s1-j1.open").write_bytes(b"{}")
    loads: list[str] = []
    real = overlay.load

    def spy(root: str, candidates: Any, policy: Any) -> Any:
        loads.append(root)
        return real(root, candidates, policy)

    monkeypatch.setattr(overlay, "load", spy)
    result = call(ald, params, number, replace_buy(main))["result"]
    assert result["outcome"] == "paused"
    assert loads == []


def test_a_journal_that_appears_during_the_job_is_paused(
    ws: tuple[Path, Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    main, ald, params = ws
    number = opened(ald, params)

    def produce_then_journal(snapshot: Any, req: Any, _root: str) -> Any:
        journal = ald / "local" / "k1" / "journal"
        journal.mkdir(parents=True)
        (journal / "s1-j1.open").write_bytes(b"{}")
        return producer.produce_json(snapshot, req)

    monkeypatch.setitem(preview.PRODUCERS, producer.TEST_MUTATOR, produce_then_journal)
    result = call(ald, params, number, replace_buy(main))["result"]
    assert (result["outcome"], result["files"]) == ("paused", [])


def test_a_file_the_plan_does_not_edit_changed_during_the_job_is_moved(
    ws: tuple[Path, Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An included file changes after the snapshot was read and stays changed: the load read it, so the plan's own
    fingerprint observes equal, but the baseline is no longer the disk's (its errors and the routing's options were
    the old file's)."""
    main, ald, params = ws
    other = main.parent / "other.bean"
    other.write_bytes(b"2024-01-01 open Assets:Other\n")
    main.write_bytes(MAIN + b'include "other.bean"\n')
    number = opened(ald, params)

    def produce_then_edit(snapshot: Any, req: Any, _root: str) -> Any:
        out = producer.produce_json(snapshot, req)
        other.write_bytes(b"2024-01-01 open Assets:Other\n2024-01-01 open Assets:More\n")
        return out

    monkeypatch.setitem(preview.PRODUCERS, producer.TEST_MUTATOR, produce_then_edit)
    result = call(ald, params, number, replace_buy(main))["result"]
    assert (result["outcome"], result["files"]) == ("moved", [])


def test_a_file_changed_during_the_job_is_moved(
    ws: tuple[Path, Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The generation is fresh when the job starts; the ledger changes while the producer plans (as an editor's save
    would): the re-check sees it and nothing is returned."""
    main, ald, params = ws
    number = opened(ald, params)

    def produce_then_edit(snapshot: Any, req: Any, _root: str) -> Any:
        out = producer.produce_json(snapshot, req)
        main.write_bytes(MAIN + b"; edited meanwhile\n")
        return out

    monkeypatch.setitem(preview.PRODUCERS, producer.TEST_MUTATOR, produce_then_edit)
    result = call(ald, params, number, replace_buy(main))["result"]
    assert (result["outcome"], result["files"]) == ("moved", [])


def test_no_preview_runs_in_an_engine_without_the_engine_lock(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    main, _, params = ws
    assert call(None, params, 1, replace_buy(main))["error"]["key"] == "engine.no_engine_lock"


@pytest.mark.parametrize(
    "bad",
    [
        {"root": "relative"},
        {"app_local_data": "/elsewhere"},  # not the folder of this engine's lock
        {"workspace_key": ".."},
        {"generation": 0},
        {"mutator": "Not An Id"},
        {"request": []},
    ],
)
def test_malformed_params_are_refused(ws: tuple[Path, Path, dict[str, Any]], bad: dict[str, Any]) -> None:
    main, ald, params = ws
    p = {**params, "generation": 1, "mutator": producer.TEST_MUTATOR, "request": replace_buy(main), **bad}
    reply = json.loads(engine(ald).handle(request("preview", p, 3), Channel(3, proceed=False)))
    assert not reply["ok"], reply
    assert reply["error"]["key"] == "protocol.invalid_params"


def test_the_preview_s_fingerprint_names_the_plugin_code_the_open_s_stamp_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BL-0106 (S0099 round 1): the plan's fingerprint and the generation's stamp record the same module lookups on the
    real job paths, else no rebuild after the save would find its generation fresh. The plugin is dropped between the
    two jobs, with Beancount's lazily imported steps, as the fresh engine each job runs in would start without them."""
    monkeypatch.setitem(preview.PRODUCERS, producer.TEST_MUTATOR, producer.produce_json)
    case = Path(__file__).resolve().parents[2] / "corpora" / "ledgers" / "write" / "pythonpath-plugin"
    led = tmp_path / "L"
    import shutil

    shutil.copytree(case, led, ignore=shutil.ignore_patterns("__pycache__"))
    main = led / "main.beancount"
    ald = tmp_path / "app"
    (ald / "locks").mkdir(parents=True)
    (tmp_path / "cache").mkdir()
    params = {"root": str(main), "app_local_data": str(ald), "workspace_key": "k1", "lineage": "lin1"}
    with fresh_engine():  # each job in its own fresh engine: the plugin and Beancount's lazy steps (S0142, BL-0299)
        number = opened(ald, params)
    req = {"edits": [{"kind": "insert", "text": '2099-01-01 note Assets:Cash "s0116"\n', "default_file": str(main)}]}
    with fresh_engine():
        result = call(ald, params, number, req)["result"]
    assert result["outcome"] == "prepared", result
    mirror = ald.parent / "cache" / "workspaces" / "k1" / "mirror"
    con = sqlite3.connect(f"{(mirror / str(current_in(mirror))).as_uri()}?mode=ro", uri=True)
    try:
        stamp = dict(con.execute("SELECT key, value FROM m_meta").fetchall())["fingerprint"]
    finally:
        con.close()
    modules = decode(result["fingerprint"].encode()).modules
    assert modules
    assert modules == decode(stamp.encode()).modules


def test_a_producer_that_fails_refuses_at_the_plan(
    ws: tuple[Path, Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    main, ald, params = ws
    number = opened(ald, params)

    def broken(snapshot: Any, req: Any, _root: str) -> Any:
        msg = "a producer's bug"
        raise RuntimeError(msg)

    monkeypatch.setitem(preview.PRODUCERS, producer.TEST_MUTATOR, broken)
    result = call(ald, params, number, replace_buy(main))["result"]
    assert (result["outcome"], result["step"], result["reason"], result["detail"]) == (
        "refused",
        "plan",
        "fault",
        "RuntimeError",
    )


def test_a_file_only_the_plan_reads_changed_after_the_load_is_moved(
    ws: tuple[Path, Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The insert names a statement that does not exist yet; the generation never read that path, the plan's load
    did. The file appears right after the load: only the plan's own fingerprint, observed again, sees it."""
    main, ald, params = ws
    number = opened(ald, params)
    receipt = main.parent / "receipt.pdf"
    real = overlay.load

    def then_create(root: str, candidates: Any, policy: Any) -> Any:
        out = real(root, candidates, policy)
        receipt.write_bytes(b"%PDF")
        return out

    monkeypatch.setattr(overlay, "load", then_create)
    text = '2024-01-20 document Assets:Pay "receipt.pdf"\n'
    req = {"edits": [{"kind": "insert", "text": text, "default_file": str(main)}]}
    result = call(ald, params, number, req)["result"]
    assert (result["outcome"], result["files"]) == ("moved", [])


def where(ald: Path, engine_build: str) -> preview.Where:
    return preview.Where(str(ald.parent / "cache"), "k1", str(ald), "lin1", engine_build)


class NoJob:
    def progress(self, phase: str) -> None:
        pass


def test_another_engine_build_s_generation_is_stale(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """Another build may list other errors (its warnings on numbers, say): its generation is no baseline."""
    main, ald, params = ws
    number = opened(ald, params)
    a = preview.run(
        preview.Ports(), str(main), number, producer.TEST_MUTATOR, replace_buy(main), where(ald, "other"), NoJob()
    )
    assert (a.outcome, a.stale) == ("stale", "not_fresh")
    assert a.hint == decode(published_stamp(ald).encode())  # readable and this root's: the stamp itself
    b = preview.run(
        preview.Ports(),
        str(main),
        number,
        producer.TEST_MUTATOR,
        replace_buy(main),
        where(ald, engine_build()),
        NoJob(),
    )
    assert b.outcome == "prepared", b


def test_a_file_read_otherwise_than_the_generation_read_it_is_moved(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """The bytes read for the plan must be the generation's, also of a file the plan does not edit (the producer reads
    it, for one, for the routing options), else the plan is not made on the generation."""
    main, ald, params = ws
    other = main.parent / "other.bean"
    other.write_bytes(b"2024-01-01 open Assets:Other\n")
    main.write_bytes(MAIN + b'include "other.bean"\n')
    number = opened(ald, params)

    def read(path: str) -> bytes:
        data = Path(path).read_bytes()
        return data + b"; read later\n" if path == str(other) else data

    ports = preview.Ports(read=read)
    a = preview.run(
        ports, str(main), number, producer.TEST_MUTATOR, replace_buy(main), where(ald, engine_build()), NoJob()
    )
    assert (a.outcome, a.prepared) == ("moved", None)


def test_a_new_error_at_line_0_is_listed_without_a_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """S0116 round 1 F1: `check_commodity` puts its errors at line 0 of `<check_commodity>`: listed (ADR-0067), the
    line and the file left out, never an `engine.internal`."""
    monkeypatch.setitem(preview.PRODUCERS, producer.TEST_MUTATOR, producer.produce_json)
    led = tmp_path / "L"
    led.mkdir()
    main = led / "main.bean"
    main.write_bytes(
        b'plugin "beancount.plugins.check_commodity"\n2024-01-01 commodity USD\n'
        b"2024-01-01 open Assets:Cash\n2024-01-01 open Assets:Bank\n"
    )
    ald = tmp_path / "app"
    (ald / "locks").mkdir(parents=True)
    (tmp_path / "cache").mkdir()
    params = {"root": str(main), "app_local_data": str(ald), "workspace_key": "k1", "lineage": "lin1"}
    number = opened(ald, params)
    text = '2024-02-01 * "x"\n  Assets:Cash  1 EUR\n  Assets:Bank  -1 EUR\n'
    reply = call(ald, params, number, {"edits": [{"kind": "insert", "text": text, "default_file": str(main)}]})
    assert reply["ok"], reply
    result = reply["result"]
    assert result["outcome"] == "prepared", result
    assert [(e["type"], e["path"], e["line"]) for e in result["new_errors"]] == [("CheckCommodityError", None, None)]


MINUS = """\
import collections

__plugins__ = ["minus"]
MinusError = collections.namedtuple("MinusError", "source message entry")


def minus(entries, options_map):
    errors = [
        MinusError({"filename": e.meta["filename"], "lineno": -1}, "an error with no line", None)
        for e in entries
        if getattr(e, "narration", None) == "minus"
    ]
    return entries, errors
"""


def test_a_new_error_at_line_minus_1_is_listed_without_a_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """S0116 round 1 F1: a plugin's error at line -1 (as Beancount's `summarize` gives) is listed without a line."""
    monkeypatch.setitem(preview.PRODUCERS, producer.TEST_MUTATOR, producer.produce_json)
    led = tmp_path / "L"
    led.mkdir()
    (led / "s0116_minus.py").write_text(MINUS)
    main = led / "main.bean"
    main.write_bytes(
        b'option "insert_pythonpath" "TRUE"\nplugin "s0116_minus"\n'
        b"2024-01-01 open Assets:Cash\n2024-01-01 open Assets:Bank\n"
    )
    ald = tmp_path / "app"
    (ald / "locks").mkdir(parents=True)
    (tmp_path / "cache").mkdir()
    params = {"root": str(main), "app_local_data": str(ald), "workspace_key": "k1", "lineage": "lin1"}
    number = opened(ald, params)
    for name, module in list(sys.modules.items()):  # a fresh engine for the preview, as the sidecar runs it
        file = getattr(module, "__file__", None)
        if isinstance(file, str) and os.path.realpath(file).startswith(os.path.realpath(led)):
            del sys.modules[name]
    text = '2024-02-01 * "minus"\n  Assets:Cash  1 USD\n  Assets:Bank\n'
    reply = call(ald, params, number, {"edits": [{"kind": "insert", "text": text, "default_file": str(main)}]})
    assert reply["ok"], reply
    result = reply["result"]
    assert result["outcome"] == "prepared", result
    assert [(e["type"], e["path"], e["line"]) for e in result["new_errors"]] == [("MinusError", str(main), None)]


def test_a_load_refusal_names_its_plugin_and_line_in_the_answer() -> None:
    """S0116 round 1 F5: a refusal's subject that is no path (a plugin's name) leads the detail; its line is kept."""
    from ledger_engine.ledger import contract
    from ledger_engine.protocol.preview import result_of

    refused = contract.Refused("load", "beancount-failed", "my_plugin", "the load of the candidate cannot run", 7)
    out = result_of(preview.Answer("refused", refused=refused))
    assert (out.path, out.line) == (None, 7)
    assert out.reason == "beancount_failed"  # S0192 round 1, F1: the protocol's name, never the kernel's
    assert out.detail is not None
    assert out.detail.startswith("my_plugin: ")
    main = "C:\\l\\main.bean" if sys.platform == "win32" else "/l/main.bean"  # an absolute path of this OS
    on_disk = contract.Refused("load", "number-failed", main, "the load of the candidate cannot run", 0)
    out = result_of(preview.Answer("refused", refused=on_disk))
    assert (out.path, out.line, out.detail) == (main, None, "the load of the candidate cannot run")


# -- S0120: no size limit on a ledger file; the answer's guard ---------------------------------------------------------


def test_a_prepared_file_carries_its_size_now(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """S0120 (the tip, ADR-0008 amendment of 2026-11-15): each planned file carries the size of its bytes now
    (`pre_size`), so the sidecar can tell a large file by its bytes now as well as by its new text's."""
    main, ald, params = ws
    reply = call(ald, params, opened(ald, params), replace_buy(main))
    [f] = reply["result"]["files"]
    assert f["pre_size"] == len(MAIN)
    assert len(f["text"].encode()) != len(MAIN)  # not the candidate's size


def test_an_answer_over_the_guard_is_refused_with_its_own_key_and_nothing_is_written(
    ws: tuple[Path, Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0120 (ADR-0008 amendment of 2026-11-15; engine-jobs §5.5). Must not pass: a preview answer longer than the
    protocol's line guard is sent (the sidecar would cut it and stop the engine as a protocol violation), or refused
    with a key the sidecar reads as another failure. The engine refuses it `engine.result_too_large`, writes nothing,
    and answers the next request. The guard is lowered here; the real one is 256 MiB. An answer exactly at the guard
    is sent."""
    from ledger_engine.protocol import server

    main, ald, params = ws
    number = opened(ald, params)
    before = tree(main.parent.parent)
    events = Channel(3, proceed=False)
    p = {**params, "generation": number, "mutator": producer.TEST_MUTATOR, "request": replace_buy(main)}
    whole = engine(ald).handle(request("preview", p, 3), events)
    size = len(whole) - 1  # the line without its newline
    assert json.loads(whole)["ok"] is True

    monkeypatch.setattr(server, "MAX_LINE_BYTES", size)
    at = engine(ald).handle(request("preview", p, 3), Channel(3, proceed=False))
    assert json.loads(at)["ok"] is True, "an answer exactly at the guard is sent"

    monkeypatch.setattr(server, "MAX_LINE_BYTES", size - 1)
    e = engine(ald)
    out = e.handle(request("preview", p, 3), Channel(3, proceed=False))
    assert len(out) - 1 <= size - 1
    reply = json.loads(out)
    assert (reply["ok"], reply["id"], reply["op"]) == (False, 3, "preview")
    assert reply["error"]["key"] == "engine.result_too_large"
    assert str(size - 1) in reply["error"]["message"]
    assert tree(main.parent.parent) == before  # nothing written
    assert json.loads(e.handle(request("ping", {}, 4)))["ok"] is True  # the engine keeps serving


@pytest.mark.parametrize("spelling", ["as the sidecar sends it", "lower-case drive", "long-path prefix"])
def test_S0146_on_windows_only_the_normal_spelling_of_a_root_reaches_a_save(
    ws: tuple[Path, Path, dict[str, Any]], spelling: str
) -> None:
    """@regression-guard (S0146, BL-0087; S0133 verifier F2): the contract checks every plan path's normal form
    (`contract._normal`), so a root spelled `c:\\...` or `\\\\?\\C:\\...` is refused (`path_not_normal`), and the
    sidecar sends each absolute path in the normal form (`windows_paths.normal` in `engine_protocol.encode_request`,
    the backend's tests; owner, 2026-11-22). The normal spelling's plan lands with every path in it unchanged."""
    if sys.platform != "win32":
        pytest.skip("Windows' spellings of one path (drive letter case, the long-path prefix)")
    main, ald, params = ws
    text = str(main)
    assert text[0].isupper(), "the runner's temp folder is on an upper-case drive"
    root = {
        "as the sidecar sends it": text,
        "lower-case drive": text[0].lower() + text[1:],
        "long-path prefix": "\\\\?\\" + text,
    }[spelling]
    p = {**params, "root": root}
    number = opened(ald, p)
    reply = call(
        ald,
        p,
        number,
        {"edits": [{"path": root, "kind": "replace", "line": 4, "date": "2024-01-02", "keyword": "txn", "text": BUY}]},
    )
    result = reply["result"]
    if spelling != "as the sidecar sends it":
        assert (result["outcome"], result["step"], result["reason"]) == ("refused", "apply", "path_not_normal"), reply
        return
    assert result["outcome"] == "prepared", reply
    assert [f["path"] for f in result["files"]] == [text]
    save = {
        "session": "s1",
        "job": "j1",
        "workspace_key": "k1",
        "lineage": "lin1",
        "root": text,
        "changes": [{"path": f["path"], "pre": f["pre"], "post": f["text"]} for f in result["files"]],
        "fingerprint": result["fingerprint"],
        "app_local_data": str(ald),
        "confine": None,
    }
    saved = json.loads(engine(ald).handle(request("save", save, 4), Channel(4, proceed=True)))
    assert saved["result"]["outcome"] == "saved", saved


def test_S0149_offline_a_cloud_only_file_at_the_freshness_look_is_stale_not_fresh(
    ws: tuple[Path, Path, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0149 (owner, 2026-11-23: "Remove the three early cloud checks"): the generation's set observed with a ledger
    file only in the cloud is "not fresh", as any file the look cannot read; the preview names no file from a
    generation's set, which may be another ledger's or name a file the ledger no longer includes (round 2, V2-1). Naming
    it waits for the first mutator (BL-0310)."""
    main, ald, params = ws
    number = opened(ald, params)
    offline(monkeypatch, str(main))
    result = call(ald, params, number, replace_buy(main))["result"]
    assert (result["outcome"], result["stale"], result["reason"]) == ("stale", "not_fresh", None), result


# -- protocol v5 (S0262), v6 (S0268): an undo through the op ------------------------------------------------------

ADDED = '\n2024-01-05 * "top-up"\n  Assets:Pay  -3 USD\n  Assets:Broker\n'
C1 = "01938a5c-7e1b-7d2f-9a4e-6b3c8f1d2e01"
C2 = "01938a5c-7e1b-7d2f-9a4e-6b3c8f1d2e02"


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _added_record(main: Path) -> dict[str, Any]:
    n = len(MAIN)
    after = MAIN + ADDED.encode()
    return {
        "change_id": C1,
        "files": [
            {
                "path": str(main),
                "pre_sha": _sha(MAIN),
                "post_sha": _sha(after),
                "splices": [{"start": n, "end": n, "old": "", "new": ADDED, "at": n}],
            }
        ],
    }


def test_an_undo_preview_puts_the_bytes_back(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    main, ald, params = ws
    main.write_bytes(MAIN + ADDED.encode())
    number = opened(ald, params)
    before = tree(main.parent.parent)
    reply = call(ald, params, number, {"change": _added_record(main), "later": []}, mutator="data.undo")
    assert reply["ok"], reply
    result = reply["result"]
    assert (result["outcome"], result["later"]) == ("prepared", [])
    [f] = result["files"]
    assert f["text"] == MAIN.decode()
    [e] = result["entries"]  # protocol v6 (S0268): the transaction the undo removes, as the generation booked it
    assert (e["change"], e["date"], e["narration"], e["old"]) == ("removed", "2024-01-05", "top-up", None)
    assert e["postings"] == [
        {"account": "Assets:Pay", "amount": "-3", "commodity": "USD"},
        {"account": "Assets:Broker", "amount": "3", "commodity": "USD"},
    ]
    assert len(e["key_digest"]) == len(e["content_hash"]) == 64
    assert (reply["decision"]["inputs"]["later"], reply["decision"]["inputs"]["entries"]) == (0, 1)
    assert "top-up" not in json.dumps(reply["decision"])
    assert "Assets" not in json.dumps(reply["decision"])
    assert tree(main.parent.parent) == before


def test_a_changed_entry_is_answered_with_its_values_before(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """Protocol v6 (S0268) through the op: a replace that renames the buy answers one changed entry, its booked
    postings after, and `old` naming only the narration, with its value before."""
    main, ald, params = ws
    number = opened(ald, params)
    text = '2024-01-02 * "buy more"\n  Assets:Broker  1 HOO {10 USD}\n  Assets:Pay\n'
    req = edits(main, {"kind": "replace", "line": 4, "date": "2024-01-02", "keyword": "txn", "text": text})
    result = call(ald, params, number, req)["result"]
    assert result["outcome"] == "prepared", result
    [e] = result["entries"]
    assert (e["change"], e["narration"]) == ("changed", "buy more")
    assert e["postings"] == [
        {"account": "Assets:Broker", "amount": "1", "commodity": "HOO"},
        {"account": "Assets:Pay", "amount": "-10", "commodity": "USD"},
    ]
    assert e["old"] == {
        "changed": ["narration"],
        "date": None,
        "flag": None,
        "payee": None,
        "narration": "buy",
        "tags": None,
        "links": None,
        "postings": None,
    }


class GoneBeforeTheRead(SqliteStore):
    """The generation is removed after the baseline was read and before the entries' read (another engine's
    cleanup, say)."""

    @override
    def booked(self, d: Any, name: str, digests: Any) -> Any:
        d.remove(name)
        return super().booked(d, name, digests)


def test_a_baseline_whose_rows_cannot_be_read_gives_no_entry_list_and_still_prepares(
    ws: tuple[Path, Path, dict[str, Any]],
) -> None:
    """Fail closed to no list, never a refusal of the save, never a list without the values before (S0268)."""
    main, ald, params = ws
    main.write_bytes(MAIN + ADDED.encode())
    number = opened(ald, params)
    ports = preview.Ports(store=GoneBeforeTheRead())
    req: dict[str, Any] = {"change": _added_record(main), "later": []}
    a = preview.run(ports, str(main), number, "data.undo", req, where(ald, engine_build()), NoJob())
    assert a.outcome == "prepared", a
    assert a.prepared is not None
    assert a.prepared.entries is None
    assert a.prepared.files[0].text == MAIN.decode()


def test_an_undo_a_later_change_touched_is_refused_naming_it(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    main, ald, params = ws
    n = len(MAIN)
    first = MAIN + ADDED.encode()
    at = n + ADDED.index("Assets:Broker")
    second = first[:at] + b"Assets:Bank" + first[at + len("Assets:Broker") :]
    main.write_bytes(second)
    number = opened(ald, params)
    later = {
        "change_id": C2,
        "files": [
            {
                "path": str(main),
                "pre_sha": _sha(first),
                "post_sha": _sha(second),
                "splices": [{"start": at, "end": at + 13, "old": "Assets:Broker", "new": "Assets:Bank", "at": at}],
            }
        ],
    }
    req = {"change": _added_record(main), "later": [later]}
    reply = call(ald, params, number, req, mutator="data.undo")
    result = reply["result"]
    assert (result["outcome"], result["step"], result["reason"], result["later"]) == (
        "refused",
        "plan",
        "touched_later",
        [C2],
    )
    assert result["files"] == []
    assert reply["decision"]["inputs"]["later"] == 1


def test_another_mutators_answer_names_no_later_change(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    _main, ald, params = ws
    number = opened(ald, params)
    result = call(ald, params, number, TXN_ADD, mutator="txn.add")["result"]
    assert (result["outcome"], result["later"]) == ("prepared", [])
    assert "exact" not in result


def _listed(n: int, narration: str) -> list[Any]:

    legs = tuple(effect.Leg(f"Expenses:Food:{i:02d}", f"{i}.37", "USD") for i in range(8))
    return [
        effect.Entry("removed", f"{k:064x}", None, datetime.date(2024, 1, 5), "*", "Shop", narration, (), (), legs)
        for k in range(n)
    ]


def test_a_list_larger_than_its_byte_bound_is_not_sent_never_a_cut_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """Round 1, F5 (owner, 2026-12-08, policy 3: "the save never fails because of the list"): the list is measured as
    it is sent (its JSON in UTF-8: many postings, non-ASCII text); at the bound it is sent whole, one byte over it is
    null. The sidecar keeps it only while the change's record fits (`app.workspaces.records`)."""
    from ledger_engine.ledger import contract
    from ledger_engine.protocol import preview as op

    entries = _listed(3, "Épicerie 文具 lunch")
    prepared = contract.Prepared((), None, (), 0, (), tuple(entries))  # pyright: ignore[reportArgumentType]
    _, sent = op._effect(prepared)  # pyright: ignore[reportPrivateUsage]
    assert sent is not None
    plain = [e.model_dump(mode="json") for e in sent]
    size = len(json.dumps(plain, separators=(",", ":"), ensure_ascii=False).encode())
    monkeypatch.setattr(op, "MAX_LIST_BYTES", size)
    assert op._effect(prepared)[1] == sent  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(op, "MAX_LIST_BYTES", size - 1)
    assert op._effect(prepared)[1] is None  # pyright: ignore[reportPrivateUsage]


def test_the_list_bound_is_the_change_records() -> None:
    """A list larger than the change's record bound (the sidecar's `trail.MAX_RECORD_BYTES`, 32 MiB) could never be
    kept, so none is sent; the line's guard (256 MiB) is far above it."""
    from ledger_engine.protocol import messages
    from ledger_engine.protocol import preview as op

    assert op.MAX_LIST_BYTES == 32 * 1024 * 1024 < messages.MAX_LINE_BYTES


# ---- S0330: the resolver reads the generation the preview pins (`txn.batch`, BL-0059) --------------------------------


def _ref(main: Path, narration: str) -> dict[str, str]:
    """The window's reference to the transaction, as the mirror's rows name it (`tests/ledger/lookup.py`)."""
    return mirror_of(str(main), {}).target(narration)


def test_s0330_a_txn_batch_edit_resolves_its_target_through_the_published_generation(
    ws: tuple[Path, Path, dict[str, Any]],
) -> None:
    """The SQL read (`SqliteStore.referenced`) finds the buy by its id and content hash in the pinned generation; the
    plan replaces only its narration."""
    main, ald, params = ws
    number = opened(ald, params)
    before = tree(main.parent.parent)
    req = {"edits": [{"target": _ref(main, "buy"), "narration": "bought"}]}
    reply = call(ald, params, number, req, mutator="txn.batch")
    assert reply["ok"], reply
    result = reply["result"]
    assert result["outcome"] == "prepared", result
    [f] = result["files"]
    assert f["text"] == MAIN.decode().replace('2024-01-02 * "buy"', '2024-01-02 * "bought"')
    assert tree(main.parent.parent) == before


def test_s0330_a_stale_base_is_refused_at_the_plan(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    main, ald, params = ws
    number = opened(ald, params)
    req = {"edits": [{"target": {**_ref(main, "buy"), "base": "0" * 64}, "narration": "bought"}]}
    result = call(ald, params, number, req, mutator="txn.batch")["result"]
    assert (result["outcome"], result["step"], result["reason"]) == ("refused", "plan", "target_changed")


class RowsGone(SqliteStore):
    """The generation is removed after the baseline was read and before the targets' read."""

    @override
    def referenced(self, d: Any, name: str, refs: Any) -> Any:
        d.remove(name)
        return super().referenced(d, name, refs)


def test_s0330_a_generation_whose_rows_cannot_be_read_refuses_the_plan(ws: tuple[Path, Path, dict[str, Any]]) -> None:
    """INV-22: never a plan from a guess."""
    main, ald, params = ws
    number = opened(ald, params)
    req = {"edits": [{"target": _ref(main, "buy"), "narration": "bought"}]}
    a = preview.run(
        preview.Ports(store=RowsGone()), str(main), number, "txn.batch", req, where(ald, engine_build()), NoJob()
    )
    assert a.outcome == "refused", a
    assert a.refused is not None
    assert (a.refused.step, a.refused.reason) == ("plan", "targets_unread")
