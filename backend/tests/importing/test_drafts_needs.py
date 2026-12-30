"""`import.drafts.list {needs}` and the chips' counts of `import.drafts.totals` (`app.importing.operations`,
`app.importing.core.session`; A-import B.2; BL-1503; S1521, I6 part P4), over the HTTP edge and through MCP, with a
real session store and a synthetic mirror (INV-23).

Spec (S1515, "Shapes decided here"): `review` = flagged and undecided; `category` = a posting without an account;
`left_out`; a line left out needs nothing. The owner, 2026-12-30: a line is under every kind of match it has
(`same_bank_id`, `transfer_half`, `possible_duplicate`), decided or not. A cursor names a place in the
import, not in the filtered list. Each count is the length of its list.

Must not pass: a line skipped or listed twice when another is decided between two pages; a line counted and not
listed; a cursor of one filter read under another; another caller's import; an empty list for a discarded import.
"""

from __future__ import annotations

import base64
import json
import random
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.importing import operations
from app.importing.core.session import filters_of, shown_status
from app.platform.sessions import SessionStore, StoppedRead, Unreadable
from tests.importing.drafts_support import FOOD, Import, add, bare, decide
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
KINDS = {
    "same_bank_id": {"identical"},
    "transfer_half": {"transfer"},
    "possible_duplicate": {"same_details", "same_id", "nearby"},
}
FILTERS = ("review", "category", *KINDS, "left_out")


def _review(line: Any) -> bool:
    """But a line flagged once whose candidates went away undecided, which no fact of the answer tells: a test of its
    own, `test_a_line_flagged_and_never_decided_stays_under_review_when_its_candidate_goes`."""
    s = line["status"]
    return s["decision"] is None and (s["match"] is not None or s["reopened"] is not None)


def _category(line: Any) -> bool:
    return line["status"]["decision"] != "leave_out" and any(p["account"] is None for p in line["other"])


def _kind(evidence: set[str]) -> Callable[[Any], bool]:
    """By the evidence listed: every candidate is listed here (at most five a line)."""

    def under(line: Any) -> bool:
        match = line["status"]["match"]
        assert match is None or match["total"] == len(match["candidates"])
        return match is not None and any(c["evidence"] in evidence for c in match["candidates"])

    return under


ORACLE: dict[str, Callable[[Any], bool]] = {
    "review": _review,
    "category": _category,
    **{name: _kind(evidence) for name, evidence in KINDS.items()},
    "left_out": lambda line: line["status"]["decision"] == "leave_out",
}
"""The spec's words over a line's stated facts, never over its `needs`, which the code under test writes."""


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return SessionRig(tmp_path, [*LEDGER, half("-5.00"), half("-12.00")], ACCOUNTS, META)


def half(amount: str, day: str = "2026-03-04") -> T:
    """The other half of a transfer another account's statement wrote."""
    legs = (P("Assets:Bank:Checking", amount), P(FOOD, amount[1:], meta={"import-key": f"v1:ofx:S{amount}"}))
    return T(day, "MOVE", "", legs)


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
    """Two files that share lines 4 to 9 of the first under other ids, and a third with lines 2 and 3 under their own
    ids and one line more; line 4 is in two kinds, line 11 in one of them alone; no line decided."""
    lines = bank(12)
    imp = Import(rig, tmp, *lines)
    add(imp, "b.ofx", ofx(*(x.replace("F-", "Z-") for x in lines[4:10])))
    add(imp, "c.ofx", ofx(*lines[2:4], trn("-77.00", "ALONE", "20260304", "Y-1")))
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
    assert set(counts["needs"]) == {*FILTERS, "details"}
    assert counts["needs"]["details"] == 0  # a file states them all; the lines by hand: `test_add_blank`
    assert counts["counts"]["to_decide"] == counts["needs"]["review"]  # the footer and the chip, one rule
    assert counts["counts"]["left_out"] == counts["needs"]["left_out"]
    assert counts["kinds_unknown"] == 0
    for x in every:
        match = x["status"]["match"]
        assert match is None or match["kinds"] == [k for k in KINDS if ORACLE[k](x)]
    assert every[4]["status"]["match"]["kinds"] == ["transfer_half", "possible_duplicate"]


def one_twin_that_goes(tmp_path: Path) -> tuple[SessionRig, Import]:
    """One line with one candidate, a ledger entry that `swap(GEN2)` takes away."""
    twin = T("2026-03-04", "SHOP 0", "", (P("Assets:Bank:Checking", "-1.00"), P(FOOD, "1.00")))
    folders = tmp_path / "rig", tmp_path / "other"
    for folder in folders:
        folder.mkdir()
    rig = SessionRig(folders[0], [*LEDGER, twin], ACCOUNTS, META)
    (rig.folder / GEN2).write_bytes((SessionRig(folders[1], LEDGER, ACCOUNTS, META).folder / GEN2).read_bytes())
    return rig, Import(rig, tmp_path, *bank(1))


def test_a_line_opened_again_with_no_candidate_left_needs_review_and_is_in_no_kind(tmp_path: Path) -> None:
    """F2: the ledger entry it was decided about is gone when the next file comes."""
    rig, imp = one_twin_that_goes(tmp_path)
    assert paged(imp, 5, needs="possible_duplicate") == imp.ids
    decide(imp, 0, "keep")
    assert (paged(imp, 5, needs="review"), paged(imp, 5, needs="possible_duplicate")) == ([], imp.ids)
    rig.swap(GEN2)
    add(imp, "b.ofx", ofx(trn("-77.00", "ALONE", "20260304", "Y-1")))
    assert (paged(imp, 5, needs="review"), paged(imp, 5, needs="possible_duplicate")) == (imp.ids, [])


def test_a_line_flagged_and_never_decided_stays_under_review_when_its_candidate_goes(tmp_path: Path) -> None:
    """V2: a file never clears a flag (S1510 RT2-3). Must not pass: the line gone from `review`, or from its count."""
    rig, imp = one_twin_that_goes(tmp_path)
    rig.swap(GEN2)
    add(imp, "b.ofx", ofx(trn("-77.00", "ALONE", "20260304", "Y-1")))
    status = imp.lines()[0]["status"]
    assert (status["match"], status["decision"], status["reopened"]) == (None, None, None)
    assert (paged(imp, 5, needs="review"), paged(imp, 5, needs="possible_duplicate")) == (imp.ids, [])
    counts = rig.get("import.drafts.totals", session_id=imp.id)["data"]
    assert (counts["needs"]["review"], counts["counts"]["to_decide"]) == (1, 1)


@pytest.mark.parametrize("decision", ["undecided", "keep", "leave_out"])
def test_a_kind_only_an_unlisted_candidate_has_is_the_lines_too(tmp_path: Path, decision: str) -> None:
    """Six transfers' other halves, then an entry two days on that is none: five are listed, all of the first kind.
    Must not pass: a line of one kind, as listed; one gone from its kinds when it is decided (the owner: "every
    matching chip, keep decided lines")."""
    near = T("2026-03-06", "NEAR", "", (P("Assets:Bank:Checking", "-1.00"), P(FOOD, "1.00")))
    rig = SessionRig(tmp_path, [*LEDGER, *(half("-1.00") for _ in range(6)), near], ACCOUNTS, META)
    imp = Import(rig, tmp_path, *bank(1))
    decide(imp, 0, decision)
    match = imp.lines()[0]["status"]["match"]
    assert (match["total"], {c["evidence"] for c in match["candidates"]}) == (7, {"transfer"})
    assert match["kinds"] == ["transfer_half", "possible_duplicate"]
    counts = rig.get("import.drafts.totals", session_id=imp.id)["data"]["needs"]
    for kind, n in (("same_bank_id", 0), ("transfer_half", 1), ("possible_duplicate", 1)):
        assert (len(paged(imp, 5, needs=kind)), counts[kind]) == (n, n)
    assert counts["review"] == (decision == "undecided")  # in two kinds, one line to decide


def test_kinds_an_earlier_build_did_not_keep_are_not_known_never_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """K2. Must not pass: "in no other kind" said of a line whose unlisted candidates nobody kept the kinds of."""
    real = operations.status_fields

    def without(*a: Any, **k: Any) -> Any:
        match = real(*a, **k)
        return None if match is None else {n: v for n, v in match.items() if n != "kinds"}

    rig = SessionRig(tmp_path, [*LEDGER, *(half("-1.00") for _ in range(7))], ACCOUNTS, META)
    with monkeypatch.context() as earlier:
        earlier.setattr(operations, "status_fields", without)
        imp = Import(rig, tmp_path, *bank(2))
    rig.restart_app()  # this build
    first, second = imp.lines()
    assert (first["status"]["match"]["kinds"], second["status"]["match"]) == (None, None)
    counts = rig.get("import.drafts.totals", session_id=imp.id)["data"]
    assert (counts["kinds_unknown"], counts["needs"]["review"]) == (1, 1)
    assert paged(imp, 5, needs="transfer_half") == imp.ids[:1]  # by those it lists
    decide(imp, 0, "keep")
    assert rig.get("import.drafts.totals", session_id=imp.id)["data"]["kinds_unknown"] == 1


@pytest.mark.parametrize(("kind", "evidence"), [(k, e) for k, some in KINDS.items() for e in sorted(some)])
def test_a_line_whose_kinds_were_not_kept_is_under_those_it_lists(kind: str, evidence: str) -> None:
    status = {"needs": ["review"], "match": {"candidates": [{"evidence": evidence}]}}
    assert filters_of(bare(FOOD, status)) == {"review", kind}


@pytest.mark.parametrize("account", [None, FOOD])
@pytest.mark.parametrize("match", [None, {"kinds": ["transfer_half"], "candidates": []}])
@pytest.mark.parametrize("stored", [[], ["category"], ["review"], ["category", "review"]])
def test_a_flag_a_writer_forgot_clears_nothing(account: str | None, match: Any, stored: list[str]) -> None:
    """RT-L3: with a candidate and no decision, `review`; with a posting without an account, `category`. Must not pass:
    a line the Save gate would let through because no `needs` was written."""
    draft = bare(account, {"needs": stored, "match": match})
    want = {n for n, on in (("category", account is None), ("review", match is not None)) if on} | set(stored)
    assert filters_of(draft) - {"transfer_half"} == want
    assert set(shown_status(draft)["needs"]) == want  # what the line says and what it is listed under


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
            want += [x["draft_id"] for x in imp.lines()[20:]]
        cursor = {"cursor": got["next_cursor"]}
    assert listed == want
    assert len(want) == 19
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
def test_a_filter_is_one_of_the_words(rig: SessionRig, tmp_path: Path) -> None:
    imp = Import(rig, tmp_path, *LINES)
    for word in ("keep", "identical", "duplicate", "", "Review"):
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


def test_a_pages_revision_is_never_later_than_its_lines(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V3: a decision that lands before the lines are read. Must not pass: the lines before it under the revision after
    it, with which a caller would decide on what it never saw; the other way round its call is `SESSION_STALE`."""
    imp, real = Import(rig, tmp_path, *LINES), SessionStore.drafts
    before, landed = imp.revision, list[bool]()

    def around_a_decision(*a: Any, **k: Any) -> Any:
        if landed:
            return real(*a, **k)
        landed.append(True)
        lines = real(*a, **k)
        decide(imp, 0, "leave_out")
        return lines

    monkeypatch.setattr(SessionStore, "drafts", around_a_decision)
    got = page(imp, needs="category")
    assert ([x["draft_id"] for x in got["items"]], got["session_revision"]) == (imp.ids, before)
    assert imp.revision == before + 1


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
