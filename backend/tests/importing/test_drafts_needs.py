"""`import.drafts.list {needs}` and the chips' counts of `import.drafts.totals` (`app.importing.operations`,
`app.importing.core.session`; A-import B.2; BL-1503; S1521, I6 part P4), over the HTTP edge and through MCP, with a
real session store and a synthetic mirror (INV-23).

Spec (S1515, "Shapes decided here"): `review` = flagged and undecided; `category` = a posting without an account;
`duplicate` = has candidates, decided or not; `left_out`; a line left out needs nothing. A cursor names a place in the
import, not in the filtered list. Each count is the length of its list.

Must not pass: a line skipped or listed twice when another is decided between two pages; a line counted and not
listed; a cursor of one filter read under another; another caller's import; an empty list for a discarded import.
"""

from __future__ import annotations

import base64
import json
import random
from collections.abc import Callable
from functools import cached_property
from pathlib import Path
from typing import Any, override

import pytest

from app.platform.sessions import SessionStore, StoppedRead, Unreadable
from tests.api.support import Client, client, create_app
from tests.importing.drafts_support import FOOD, Import, add, decide
from tests.importing.ofx_files import trn
from tests.importing.parse_file_support import ACCOUNTS, LEDGER, LINES, META, ofx, write
from tests.importing.session_support import SessionRig, uid
from tests.mcp.support import data_of, error_of
from tests.transactions.support import GEN2, K, P, T, refusal

pytestmark = [
    pytest.mark.op("import.drafts.list"),
    pytest.mark.op("import.drafts.totals"),
    pytest.mark.cap("CAP-IMP-REVIEW"),
]

LIST = "import.drafts.list"
FILTERS = ("review", "category", "duplicate", "left_out")


def _review(line: Any) -> bool:
    s = line["status"]
    return s["decision"] is None and (s["match"] is not None or s["reopened"] is not None)


def _category(line: Any) -> bool:
    return line["status"]["decision"] != "leave_out" and any(p["account"] is None for p in line["other"])


ORACLE: dict[str, Callable[[Any], bool]] = {
    "review": _review,
    "category": _category,
    "duplicate": lambda line: line["status"]["match"] is not None,
    "left_out": lambda line: line["status"]["decision"] == "leave_out",
}
"""The spec's words over a line's stated facts, never over its `needs`, which the code under test writes."""


class OneApp(SessionRig):
    """A rig that keeps its app: these tests make many small calls, and building the app is most of each."""

    @cached_property
    def http(self) -> Client:
        return client(create_app(lambda: self.container), raise_app_exceptions=False)

    @override
    def request(self, op: str, **params: Any) -> Any:
        return self.http.get(f"/api/w/{K}/ops/{op}", params=params)

    @override
    def post(self, op: str, payload: Any) -> Any:
        return self.http.request("POST", f"/api/w/{K}/ops/{op}", json=payload)


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return OneApp(tmp_path, LEDGER, ACCOUNTS, META)


def page(imp: Import, **ask: Any) -> Any:
    return imp.rig.get(LIST, session_id=imp.id, **ask)["data"]


def paged(imp: Import, limit: int, **ask: Any) -> list[str]:
    """Every page's lines, in order; each page's `total` is the whole filter's."""
    out: list[str] = []
    totals: set[int] = set()
    cursor: dict[str, str] = {}
    while True:
        got = page(imp, limit=limit, **ask, **cursor)
        assert got["session_revision"] == imp.revision
        out += [x["draft_id"] for x in got["items"]]
        assert len(out) == len(set(out))
        totals.add(got["total"])
        if got["next_cursor"] is None:
            assert totals == {len(out)}
            return out
        assert len(got["items"]) == limit  # a page that is not the last is full
        cursor = {"cursor": got["next_cursor"]}


def bank(n: int) -> list[str]:
    return [trn(f"-{i + 1}.00", f"SHOP {i}", "20260304", f"F-{i}") for i in range(n)]


def mixed(rig: SessionRig, tmp: Path) -> Import:
    """Two files that share lines 4 to 9 of the first, and a third of one line; no line decided."""
    lines = bank(12)
    imp = Import(rig, tmp, *lines)
    add(imp, "b.ofx", ofx(*(x.replace("F-", "Z-") for x in lines[4:10])))
    add(imp, "c.ofx", ofx(trn("-77.00", "ALONE", "20260304", "Y-1")))
    imp.ids = [x["draft_id"] for x in imp.lines()]
    return imp


def test_each_filter_lists_and_counts_what_a_brute_force_list_does(rig: SessionRig, tmp_path: Path) -> None:
    imp = mixed(rig, tmp_path)
    imp.ok(edits=[{"draft_id": imp.ids[i], "set": {"account": FOOD}} for i in (0, 4, 5, 13)])
    for line, decision in ((4, "keep"), (6, "leave_out"), (0, "leave_out"), (1, "leave_out"), (13, "keep")):
        decide(imp, line, decision)
    every = imp.lines()
    sources = list(dict.fromkeys(x["source_id"] for x in every))
    counts = imp.rig.get("import.drafts.totals", session_id=imp.id)["data"]
    for needs in FILTERS:
        want = [x for x in every if ORACLE[needs](x)]
        assert 0 < len(want) < len(every)
        assert page(imp, needs=needs)["items"] == want  # whole lines, as the unfiltered list has them
        for limit in (1, 3, len(want)):
            assert paged(imp, limit, needs=needs) == [x["draft_id"] for x in want]
        for source in sources:
            mine = [x["draft_id"] for x in want if x["source_id"] == source]
            assert paged(imp, 2, needs=needs, source_id=source) == mine
        assert counts["needs"][needs] == len(want)
    assert set(counts["needs"]) == set(FILTERS)
    assert counts["counts"]["to_decide"] == counts["needs"]["review"]  # the footer and the chip, one rule
    assert counts["counts"]["left_out"] == counts["needs"]["left_out"]


def test_a_line_opened_again_with_no_candidate_left_needs_review_and_is_no_duplicate(tmp_path: Path) -> None:
    """F2: the ledger entry it was decided about is gone when the next file comes."""
    twin = T("2026-03-04", "SHOP 0", "", (P("Assets:Bank:Checking", "-1.00"), P(FOOD, "1.00")))
    folders = tmp_path / "rig", tmp_path / "other"
    for folder in folders:
        folder.mkdir()
    rig = OneApp(folders[0], [*LEDGER, twin], ACCOUNTS, META)
    (rig.folder / GEN2).write_bytes((SessionRig(folders[1], LEDGER, ACCOUNTS, META).folder / GEN2).read_bytes())
    imp = Import(rig, tmp_path, *bank(1))
    assert paged(imp, 5, needs="duplicate") == imp.ids
    decide(imp, 0, "keep")
    assert (paged(imp, 5, needs="review"), paged(imp, 5, needs="duplicate")) == ([], imp.ids)
    rig.swap(GEN2)
    add(imp, "b.ofx", ofx(trn("-77.00", "ALONE", "20260304", "Y-1")))
    assert (paged(imp, 5, needs="review"), paged(imp, 5, needs="duplicate")) == (imp.ids, [])


@pytest.mark.parametrize("needs", FILTERS)
def test_no_line_is_skipped_or_listed_twice_while_others_change_between_pages(
    rig: SessionRig, tmp_path: Path, needs: str
) -> None:
    """Each line under the filter at every page is listed once, no line twice, and each listed one was under it then."""
    rand = random.Random(f"1521 {needs}")  # noqa: S311 (test data)
    imp = mixed(rig, tmp_path)
    for i in rand.sample(range(len(imp.ids)), 6):
        decide(imp, i, "leave_out")
    always, listed = set(imp.ids), list[str]()
    cursor: dict[str, str] = {}
    pages = 0
    while True:
        under = [x["draft_id"] for x in imp.lines() if ORACLE[needs](x)]
        always &= set(under)
        got = page(imp, needs=needs, limit=2, **cursor)
        ids = [x["draft_id"] for x in got["items"]]
        assert set(ids) <= set(under)
        assert got["total"] == len(under)
        listed += ids
        assert len(listed) == len(set(listed))
        pages += 1
        if got["next_cursor"] is None:
            break
        cursor = {"cursor": got["next_cursor"]}
        # the line just listed leaves the filter, one far on and one anywhere change too
        last = imp.ids.index(ids[-1])
        for i in (last, rand.randrange(len(imp.ids)), rand.randrange(len(imp.ids))):
            decide(imp, i, rand.choice(["keep", "leave_out", "undecided"]))
            imp.ok(
                edits=[{"draft_id": imp.ids[i], **rand.choice([{"set": {"account": FOOD}}, {"clear": ["account"]}])}]
            )
    assert pages > 1
    assert always <= set(listed)
    assert listed == sorted(listed, key=imp.ids.index)


def test_each_line_decided_as_it_is_listed_leaves_none_unlisted(rig: SessionRig, tmp_path: Path) -> None:
    """The plain case: page by page, every listed line is decided, so the filtered list shrinks under the cursor. A
    file added on the way is listed too."""
    imp = mixed(rig, tmp_path)
    want, listed = paged(imp, 100, needs="review"), list[str]()
    cursor: dict[str, str] = {}
    while True:
        got = page(imp, needs="review", limit=3, **cursor)
        for x in got["items"]:
            listed.append(x["draft_id"])
            imp.ok(decide={"draft_id": x["draft_id"], "decision": "keep"})
        if got["next_cursor"] is None:
            break
        if not cursor:
            add(imp, "d.ofx", ofx(trn("-77.00", "ALONE", "20260304", "X-1")))
            want += [x["draft_id"] for x in imp.lines()[18:]]
        cursor = {"cursor": got["next_cursor"]}
    assert listed == want
    assert len(want) == 14
    assert page(imp, needs="review")["items"] == []


def test_a_filter_no_line_is_under_is_an_empty_list(rig: SessionRig, tmp_path: Path) -> None:
    got = page(Import(rig, tmp_path, *LINES), needs="left_out")
    assert (got["items"], got["next_cursor"], got["total"]) == ([], None, 0)


@pytest.mark.error_code("CURSOR_MISMATCH")
def test_a_cursor_is_read_only_under_its_own_filter(rig: SessionRig, tmp_path: Path) -> None:
    imp = mixed(rig, tmp_path)
    decide(imp, 0, "leave_out")
    decide(imp, 1, "leave_out")
    source = imp.lines()[0]["source_id"]
    asks: list[dict[str, str]] = [{}, *({"needs": n} for n in FILTERS)]
    asks += [{**a, "source_id": source} for a in asks]
    for made in asks:
        cursor = page(imp, limit=1, **made)["next_cursor"]
        assert cursor is not None
        for ask in asks:
            if ask == made:
                assert len(page(imp, limit=1, cursor=cursor, **ask)["items"]) == 1
            else:
                assert refusal(rig.request(LIST, session_id=imp.id, cursor=cursor, **ask))[1] == "CURSOR_MISMATCH"


def test_a_cursor_kept_from_before_the_filter_still_reads_on(rig: SessionRig, tmp_path: Path) -> None:
    """`import.parse_file`'s stored answer holds one: its shape is the one S1500 wrote."""
    imp = Import(rig, tmp_path, *LINES)
    source = imp.lines()[0]["source_id"]
    raw = json.dumps([1, LIST, imp.id, source, source, 1], separators=(",", ":")).encode()
    cursor = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    assert page(imp, limit=1, source_id=source)["next_cursor"] == cursor
    assert [x["draft_id"] for x in page(imp, source_id=source, cursor=cursor)["items"]] == imp.ids[1:]


@pytest.mark.error_code("VALIDATION_FAILED")
def test_a_filter_is_one_of_the_four_words(rig: SessionRig, tmp_path: Path) -> None:
    imp = Import(rig, tmp_path, *LINES)
    for word in ("keep", "identical", "", "Review"):
        assert refusal(rig.request(LIST, session_id=imp.id, needs=word))[1] == "VALIDATION_FAILED"


@pytest.mark.error_code("SESSION_UNKNOWN")
@pytest.mark.error_code("SOURCE_UNKNOWN")
def test_an_ai_app_filters_its_own_import_and_no_other(rig: SessionRig, tmp_path: Path) -> None:
    imp, agent = Import(rig, tmp_path, *LINES), rig.agent()

    def ask(session_id: str, **more: str) -> Any:
        return agent.call("import_drafts_list", {"workspace": K, "session_id": session_id, "needs": "category", **more})

    assert error_of(ask(imp.id))["code"] == "SESSION_UNKNOWN"
    path = write(tmp_path, ofx(*LINES), "theirs.ofx")
    theirs = data_of(agent.call("import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": path}}))
    got = data_of(ask(theirs["session_id"]))
    assert (got["total"], len(got["items"])) == (3, 3)
    assert error_of(ask(theirs["session_id"], source_id=uid()))["code"] == "SOURCE_UNKNOWN"
    assert refusal(rig.request(LIST, session_id=theirs["session_id"], needs="category"))[1] == "SESSION_UNKNOWN"


@pytest.mark.parametrize(("fault", "code"), [(StoppedRead, "MIRROR_UNAVAILABLE"), (Unreadable, "SESSION_UNREADABLE")])
def test_a_read_that_stops_or_meets_damage_lists_nothing(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: type[Exception], code: str
) -> None:
    imp = Import(rig, tmp_path, *LINES)

    def failed(*_a: Any, **_k: Any) -> None:
        raise fault

    monkeypatch.setattr(SessionStore, "drafts", failed)
    assert refusal(rig.request(LIST, session_id=imp.id, needs="review"))[1] == code


def test_an_import_discarded_while_it_is_read_is_gone_never_empty(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must not pass: "no line needs review" for an import that is no longer there."""
    imp, real = Import(rig, tmp_path, *LINES), SessionStore.drafts

    def after_a_discard(*a: Any, **k: Any) -> Any:
        rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": imp.id})
        return real(*a, **k)

    monkeypatch.setattr(SessionStore, "drafts", after_a_discard)
    assert refusal(rig.request(LIST, session_id=imp.id, needs="review"))[1] == "SESSION_UNKNOWN"
