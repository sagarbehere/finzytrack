"""`import.add_blank` and a line added by hand from empty to complete (`app.importing.operations`,
`app.importing.edits`; A-import B.2, Flow 4, A-J26; S1526, I6 part P6), over the HTTP edge and through MCP, with a real
session store and a synthetic mirror (INV-23).

Spec (S1515's brief, P6; S1526's): the call states a line's account, date and currency, or leaves them empty; the
currency alone may come from the account's `open` when that lists one. An amount is given with `import.drafts.update`.
What is not stated stays empty and is told as missing (`details`). A line by hand is matched like a statement's, in the
call that completes or changes it, against the ledger and the import's files; all of them are one file to the matcher.
It is listed after the files' lines, in the order added; a removed one is gone from every list, count and match, and its
id is never used again.

Must not pass: a date, currency or amount nobody stated; the other side changed with the amount; `remove` or a date on
a statement's line; a line equal to a saved one not flagged; amounts of two accounts or currencies added up; an import
of lines by hand alone told as empty; a line lost by a fold; an older build that opens such an import.
"""

from __future__ import annotations

import random
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.domain.errors import DomainError
from app.importing import operations
from app.importing.core.session import fold_draft
from app.platform import sessions, staged
from app.platform.errors import ErrorCode, MirrorUnavailableDetails, error
from app.platform.sessions import Answered, SessionStore, Unknown, View
from tests.api.support import body
from tests.importing.drafts_support import BLANK, CHECKING, FOOD, UPDATE, ByHand, Import, add, decide
from tests.importing.ofx_files import trn
from tests.importing.parse_file_support import ACCOUNTS, LEDGER, META, ofx
from tests.importing.session_support import WINDOW, SessionRig, echo, uid
from tests.importing.stage_rows_support import Rows, row
from tests.mcp.support import data_of, error_of
from tests.platform.steps import Step
from tests.transactions.support import K, P, T

pytestmark = [pytest.mark.op("import.add_blank"), pytest.mark.cap("CAP-IMP-BLANK")]

CARD = "Liabilities:Card"
BAKERY = T("2026-03-04", "Corner Bakery", "bread", (P(CHECKING, "-12.50"), P(FOOD, "12.50")))


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return SessionRig(
        tmp_path, [*LEDGER, BAKERY], ACCOUNTS, META, currencies={CARD: ["USD"], "Assets:Twin": ["A", "B"]}
    )


@pytest.fixture
def hand(rig: SessionRig, tmp_path: Path) -> ByHand:
    return ByHand(rig, tmp_path)


def issues(r: Any) -> list[str]:
    assert (r.status_code, body(r)["error"]["code"]) == (422, "VALIDATION_FAILED"), r.text
    return [i["path"] for i in body(r)["error"]["issues"]]


def evidence(line: dict[str, Any]) -> list[str]:
    match = line["status"]["match"]
    return [] if match is None else [c["evidence"] for c in match["candidates"]]


# --- nothing is filled in ---------------------------------------------------------------------------------------------


def test_an_empty_line_states_nothing_nobody_gave(hand: ByHand) -> None:
    line = hand.blank()
    nothing = {"account": None, "amount": None, "currency": None}
    assert {k: v for k, v in line.items() if k != "draft_id"} == {
        "source_id": None,
        "row": None,
        "read_by": None,
        "date": None,
        "payee": "",
        "narration": "",
        "memo": None,
        "reference": None,
        "anchor": nothing,
        "other": [nothing],
        "tags": [],
        "links": [],
        "flag": "*",
        "keys": [],
        "status": {"needs": ["details", "category"], "match": None, "decision": None, "reopened": None},
    }
    assert hand.lines() == [line]


@pytest.mark.error_code("CURRENCY_NEEDED")
def test_the_currency_is_the_one_stated_or_the_accounts_only_one(hand: ByHand) -> None:
    line = hand.blank(anchor_account=CARD, date="2026-03-04")
    assert (line["anchor"], line["date"]) == ({"account": CARD, "amount": None, "currency": "USD"}, "2026-03-04")
    assert line["other"] == [{"account": None, "amount": None, "currency": None}]
    for account in (CHECKING, "Assets:Twin"):  # its `open` lists none, or two
        err = body(hand.ask(anchor_account=account))["error"]
        assert (err["code"], err["details"]) == ("CURRENCY_NEEDED", {"account": account})
        assert hand.blank(anchor_account=account, currency="A" if account != CHECKING else "EUR")["anchor"]["account"]


NO_LINE: list[tuple[dict[str, Any], str]] = [
    ({"anchor_account": "Assets:Nope", "currency": "EUR"}, "ACCOUNT_UNKNOWN"),
    ({"anchor_account": FOOD, "currency": "EUR"}, "ANCHOR_WRONG_KIND"),
    ({"anchor_account": CARD, "currency": "EUR"}, "ANCHOR_WRONG_CURRENCY"),
    ({"anchor_account": CHECKING, "currency": "eur"}, "CURRENCY_UNKNOWN"),
    ({"currency": "eur"}, "CURRENCY_UNKNOWN"),
    ({"anchor_account": "Assets:Late", "currency": "EUR", "date": "2026-03-04"}, "ANCHOR_NOT_OPEN"),
    ({"date": "2026-02-30"}, "VALIDATION_FAILED"),
    ({"date": "04/03/2026"}, "VALIDATION_FAILED"),
    ({"amount": "1.00"}, "VALIDATION_FAILED"),  # no field: it is given with the line's other facts, in an edit
    ({"session_id": uid()}, "VALIDATION_FAILED"),  # with its revision, always
    ({"expected_revision": 1}, "VALIDATION_FAILED"),
    ({"session_id": uid(), "expected_revision": 1}, "SESSION_UNKNOWN"),
]
"""What `import.add_blank` refuses, and its code."""


def test_a_line_that_cannot_be_is_refused_and_nothing_is_made(hand: ByHand) -> None:
    for facts, code in NO_LINE:
        assert body(hand.ask(**facts))["error"]["code"] == code, facts
        assert hand.rig.files() == {}


@pytest.mark.error_code("SESSION_STALE")
def test_a_line_sent_again_under_a_new_id_adds_nothing(hand: ByHand) -> None:
    hand.blank()
    first = {"request_id": uid(), "session_id": hand.id, "expected_revision": hand.revision}
    answer = hand.rig.ok(BLANK, first)
    held = hand.rig.files()
    assert hand.rig.ok(BLANK, first) == answer  # a repeat answers the first line
    assert body(hand.rig.post(BLANK, {**first, "request_id": uid()}))["error"]["code"] == "SESSION_STALE"
    assert hand.rig.files() == held


def test_a_first_line_sent_again_makes_no_second_import(hand: ByHand) -> None:
    first = {"request_id": uid(), "date": "2026-03-04"}
    assert hand.rig.ok(BLANK, first) == hand.rig.ok(BLANK, first)
    assert body(hand.rig.post(BLANK, {"request_id": uid()}))["error"]["code"] == "IMPORT_SESSIONS_FULL"
    assert len(hand.rig.get("import.sessions.list")["data"]["sessions"]) == 1


# --- completing and changing it ---------------------------------------------------------------------------------------


def test_a_line_is_completed_and_the_other_side_never_follows(hand: ByHand) -> None:
    line = hand.blank(anchor_account=CHECKING, currency="EUR")["draft_id"]
    data = hand.edit(line, set={"date": "2026-04-01", "amount": "-7.25", "payee": "Kiosk", "account": FOOD})
    assert data["lines"] == [{"draft_id": line, "needs": ["details"]}]
    held = hand.line(line)
    assert held["anchor"] == {"account": CHECKING, "amount": "-7.25", "currency": "EUR"}
    assert held["other"] == [{"account": FOOD, "amount": None, "currency": None}]
    data = hand.edit(line, postings=[{"index": 1, "set": {"amount": "7.25", "currency": "EUR"}}])
    assert data["lines"] == [{"draft_id": line, "needs": []}]
    hand.edit(line, set={"amount": "-8.00"})
    held = hand.line(line)
    assert (held["anchor"]["amount"], held["other"][0]["amount"]) == ("-8.00", "7.25")  # Beancount's to say (I8)
    assert held["keys"][0].startswith("v1:h:")


def test_a_field_is_taken_away_by_name(hand: ByHand) -> None:
    """⌘Z of a first date, amount, account or currency."""
    line = hand.cash("2026-03-04", "-12.50")
    assert evidence(hand.line(line)) == ["nearby"]
    for name in ("date", "amount", "anchor_account", "currency"):
        value = {"date": "2026-03-04", "amount": "-12.50", "anchor_account": CHECKING, "currency": "EUR"}[name]
        assert hand.edit(line, clear=[name])["lines"][0]["needs"] == ["details", "category", "review"]
        held = hand.line(line)
        assert (held["status"]["match"], held["keys"]) == (None, [])
        hand.edit(line, set={name: value})
        assert evidence(hand.line(line)) == ["nearby"]
    held = hand.rig.files()
    assert issues(hand.send(edits=[{"draft_id": line, "set": {"date": "2026-03-04"}, "clear": ["date"]}]))
    assert issues(hand.send(edits=[{"draft_id": line, "clear": ["date", "date"]}]))
    assert hand.rig.files() == held


NO_CHANGE: list[tuple[dict[str, Any], str]] = [
    ({"set": {"anchor_account": "Assets:Nope"}}, "ACCOUNT_UNKNOWN"),
    ({"set": {"anchor_account": FOOD}}, "ANCHOR_WRONG_KIND"),
    ({"set": {"anchor_account": CARD}}, "ANCHOR_WRONG_CURRENCY"),  # judged with the line's own EUR
    ({"set": {"currency": "eur"}}, "CURRENCY_UNKNOWN"),
    ({"set": {"anchor_account": "Assets:Late"}}, "ANCHOR_NOT_OPEN"),  # and with its date
    ({"set": {"date": "2025-12-31"}}, "ANCHOR_NOT_OPEN"),
    ({"set": {"amount": "-7.255"}}, "VALIDATION_FAILED"),
    ({"set": {"currency": "JPY"}}, "VALIDATION_FAILED"),  # its amount has decimals the yen has not
    ({"set": {"amount": "1,234.50"}}, "VALIDATION_FAILED"),
    ({"set": {"amount": "1e3"}}, "VALIDATION_FAILED"),
    ({"set": {"amount": 7.25}}, "VALIDATION_FAILED"),
    ({"set": {"date": "2026-3-4"}}, "VALIDATION_FAILED"),
    ({"set": {"account": CHECKING}}, "VALIDATION_FAILED"),  # both sides on one account
    ({"remove": True, "set": {"payee": "x"}}, "VALIDATION_FAILED"),
    ({"remove": False}, "VALIDATION_FAILED"),
    ({"set": {"read_by": None, "payee": "x"}}, "VALIDATION_FAILED"),
]
"""What an edit of a line by hand refuses, and its code."""


def test_what_the_line_cannot_be_is_refused_whole(hand: ByHand) -> None:
    """One bad edit of two: the good one is not applied either."""
    line, good = hand.cash("2026-03-04", "-7.25"), hand.blank()["draft_id"]
    for change, code in NO_CHANGE:
        found, _ = hand.refused(edits=[{"draft_id": good, "set": {"payee": "x"}}, {"draft_id": line, **change}])
        assert found == code, change


def test_the_account_cannot_become_one_the_other_side_has(hand: ByHand) -> None:
    line = hand.cash("2026-03-04", "-7.25")
    hand.edit(line, set={"account": "Assets:Late"})
    held = hand.rig.files()
    edit = {"draft_id": line, "set": {"anchor_account": "Assets:Late", "date": "2026-03-06"}}
    assert issues(hand.send(edits=[edit])) == ["/edits/0/set/anchor_account"]
    assert hand.rig.files() == held


def test_an_amount_is_kept_as_written_and_a_zero_has_no_sign(hand: ByHand) -> None:
    line = hand.blank(anchor_account=CHECKING, currency="EUR", date="2026-03-04")["draft_id"]
    for text, kept in (("0.00", "0.00"), ("-" + "9" * 40 + ".10", None), ("007.10", "7.10"), ("5", "5")):
        hand.edit(line, set={"amount": text})
        assert hand.line(line)["anchor"]["amount"] == (kept or text)
    for text in ("-0.00", "9" * 65):
        assert hand.refused(edits=[{"draft_id": line, "set": {"amount": text}}])[0] == "VALIDATION_FAILED"


# --- a statement's line -----------------------------------------------------------------------------------------------


READ_ONLY: list[tuple[dict[str, Any], str]] = [
    ({"set": {"date": "2026-03-05"}}, "date"),
    ({"set": {"amount": "-12.50"}}, "amount"),  # its own value too (H5)
    ({"set": {"anchor_account": CARD}}, "anchor_account"),
    ({"set": {"currency": "EUR"}}, "currency"),
    ({"clear": ["amount"]}, "amount"),
    ({"remove": True}, "remove"),
]
"""What a statement's line never takes, and the field told."""


@pytest.mark.error_code("DRAFT_FIELD_READ_ONLY")
def test_a_statements_own_fields_are_never_edited(rig: SessionRig, tmp_path: Path) -> None:
    imp = Import(rig, tmp_path)
    for change, field in READ_ONLY:
        edits = [{"draft_id": imp.ids[1], "set": {"payee": "x"}}, {"draft_id": imp.ids[0], **change}]
        told = {"draft_id": imp.ids[0], "field": field}
        assert imp.refused(edits=edits) == ("DRAFT_FIELD_READ_ONLY", told)


def test_a_scope_has_no_place_for_a_lines_own_fields(hand: ByHand) -> None:
    line = hand.cash("2026-03-04", "-7.25")
    for change in ({"set": {"date": "2026-03-05"}}, {"set": {"amount": "1.00"}}, {"clear": ["date"]}, {"remove": True}):
        assert hand.refused(scope={"draft_ids": [line], **change})[0] == "VALIDATION_FAILED"


@pytest.mark.parametrize("said", [1, 1.0, "true", "1", False, 0])
def test_a_line_is_removed_by_true_alone(hand: ByHand, said: object) -> None:
    """W-1: 1 equals `True` in Python, and a call that means the posting 1 would lose the whole line for good."""
    line = hand.cash("2026-03-04", "-7.25")
    before = hand.lines()
    assert hand.refused(edits=[{"draft_id": line, "remove": said}])[0] == "VALIDATION_FAILED"
    assert hand.lines() == before
    hand.ok(edits=[{"draft_id": line, "remove": True}])
    assert line not in [x["draft_id"] for x in hand.lines()]


def test_a_refusal_that_is_not_about_the_call_gets_no_place_in_it() -> None:
    with pytest.raises(DomainError) as told, operations._told_at("/edits/0/set"):  # pyright: ignore[reportPrivateUsage]
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy"))
    assert (told.value.code, told.value.issues) == ("MIRROR_UNAVAILABLE", ())


def test_the_fold_never_changes_a_statements_own_fields() -> None:
    """Whatever is written in the store: the second guard behind the operation's."""
    line = {"draft_id": "d", "source_id": "s", "date": "2026-03-04", "anchor": {"account": "A", "amount": "1"}}
    assert fold_draft(line, {"own": {"date": "2026-03-05", "amount": "2"}}) == line
    assert fold_draft(line, {"remove": True}) == line
    assert fold_draft(line, {"add": {"date": "2026-03-05", "source_id": None}}) == line


# --- matched like any line (A-J26) ------------------------------------------------------------------------------------


@pytest.mark.cap("CAP-IMP-DEDUPE")
@pytest.mark.parametrize("last", ["date", "amount", "anchor_account", "currency"])
def test_a_line_equal_to_a_saved_one_is_flagged_by_the_edit_that_completes_it(hand: ByHand, last: str) -> None:
    facts = {"date": "2026-03-04", "amount": "-12.50", "anchor_account": CHECKING, "currency": "EUR"}
    line = hand.blank()["draft_id"]
    hand.edit(line, set={"payee": "Corner Bakery", **{k: v for k, v in facts.items() if k != last}})
    held = hand.line(line)
    assert (held["status"]["match"], held["keys"]) == (None, [])  # nothing is looked for until all four are there
    data = hand.edit(line, set={last: facts[last]})
    assert data["lines"] == [{"draft_id": line, "needs": ["details", "category", "review"]}]
    held = hand.line(line)
    assert evidence(held) == ["same_details"]
    assert held["status"]["match"]["candidates"][0]["target"]["id"]
    assert held["status"]["match"]["kinds"] == ["possible_duplicate"]


@pytest.mark.cap("CAP-IMP-DEDUPE")
def test_an_edit_matches_the_line_anew_and_opens_its_decision(hand: ByHand) -> None:
    line = hand.cash("2026-03-04", "-12.50", "Corner Bakery")
    hand.ok(decide={"draft_id": line, "decision": "keep"})
    hand.edit(line, set={"account": FOOD, "tags": ["t"]})  # nothing the matcher reads
    assert hand.line(line)["status"]["decision"] == "keep"
    data = hand.edit(line, set={"payee": "Baker"})  # no longer the same payee as written
    assert data["lines"][0]["needs"] == ["review"]
    status = hand.line(line)["status"]
    assert (evidence(hand.line(line)), status["decision"], status["reopened"]) == (["nearby"], None, "keep")
    hand.ok(decide={"draft_id": line, "decision": "leave_out"})
    hand.edit(line, set={"amount": "-99.00"})
    status = hand.line(line)["status"]  # H3: a flag goes by a decision only
    assert (status["match"], status["needs"], status["reopened"]) == (None, ["review"], "leave_out")
    hand.ok(decide={"draft_id": line, "decision": "keep"})
    assert hand.line(line)["status"]["needs"] == []


@pytest.mark.cap("CAP-IMP-DEDUPE")
def test_a_files_line_and_a_line_by_hand_list_each_other_whichever_came_first(rig: SessionRig, tmp_path: Path) -> None:
    def told(hand: ByHand) -> list[Any]:
        lines = hand.lines()
        return [(evidence(x), x["status"]["needs"]) for x in lines]

    file = Import(rig, tmp_path, trn("-3.00", "COFFEE", "20260306", "F-3"))
    hand = ByHand(rig, tmp_path, file)
    line = hand.cash("2026-03-06", "-3.00", "COFFEE")
    each = [(["same_details"], ["category", "review"])] * 2
    assert told(hand) == each
    assert [x["draft_id"] for x in hand.lines()] == [file.ids[0], line]
    rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": hand.id})
    hand = ByHand(rig, tmp_path)
    line = hand.cash("2026-03-06", "-3.00", "COFFEE")
    assert told(hand) == [([], ["category"])]
    add(hand, "b.ofx", ofx(trn("-3.00", "COFFEE", "20260306", "F-3")))
    assert told(hand) == each
    assert hand.lines()[1]["draft_id"] == line


@pytest.mark.cap("CAP-IMP-DEDUPE")
def test_rows_an_ai_app_sends_meet_a_line_by_hand(hand: ByHand) -> None:
    line = hand.cash("2026-03-06", "-3.00", "COFFEE")
    rows = Rows(hand.rig, CHECKING, "as_ledger")
    rows.at = {"session_id": hand.id, "expected_revision": hand.revision}
    rows.ok([row("2026-03-06", "-3.00", "COFFEE")])
    hand.revision += 1
    assert evidence(hand.line(line)) == ["same_details"]
    rows.ok([row("2026-03-06", "-3.00", "COFFEE")])  # a second batch: the source's own lines are never each other's
    hand.revision += 1
    assert [len(evidence(x)) for x in hand.lines()] == [1, 1, 2]


@pytest.mark.cap("CAP-IMP-DEDUPE")
def test_lines_by_hand_are_never_each_others_candidate_and_have_keys_of_their_own(hand: ByHand) -> None:
    a, b = hand.cash("2026-05-06", "-3.00", "COFFEE"), hand.cash("2026-05-06", "-3.00", "COFFEE")
    assert [evidence(hand.line(x)) for x in (a, b)] == [[], []]
    assert hand.line(a)["keys"] != hand.line(b)["keys"]


@pytest.mark.cap("CAP-IMP-DEDUPE")
def test_a_line_that_moves_leaves_its_old_accounts_lines_with_nothing_to_point_at(
    rig: SessionRig, tmp_path: Path
) -> None:
    """The statement's line stays flagged until it is decided (H3); its candidate is no longer there."""
    file = Import(rig, tmp_path, trn("-3.00", "COFFEE", "20260306", "F-3"))
    hand = ByHand(rig, tmp_path, file)
    line = hand.cash("2026-03-06", "-3.00", "COFFEE")
    hand.ok(decide={"draft_id": file.ids[0], "decision": "leave_out"})
    hand.edit(line, set={"anchor_account": "Assets:Late"})
    of_file, by_hand = hand.lines()
    assert (evidence(of_file), of_file["status"]["reopened"]) == ([], "leave_out")
    assert of_file["status"]["needs"] == ["category", "review"]
    assert evidence(by_hand) == []


@pytest.mark.cap("CAP-IMP-DEDUPE")
def test_one_call_that_gives_a_category_and_moves_a_match_keeps_both(rig: SessionRig, tmp_path: Path) -> None:
    """The file's line takes its category in the call that makes it a candidate: neither is lost."""
    file = Import(rig, tmp_path, trn("-3.00", "COFFEE", "20260306", "F-3"))
    hand = ByHand(rig, tmp_path, file)
    line = hand.cash("2026-03-06", "-4.00", "COFFEE")
    edits = [{"draft_id": file.ids[0], "set": {"account": FOOD}}, {"draft_id": line, "set": {"amount": "-3.00"}}]
    data = hand.ok(edits=edits)
    assert data["lines"] == [
        {"draft_id": file.ids[0], "needs": ["review"]},
        {"draft_id": line, "needs": ["category", "review"]},
    ]
    assert [x["status"]["needs"] for x in hand.lines()] == [["review"], ["category", "review"]]
    assert hand.lines()[0]["other"][0]["account"] == FOOD


def test_a_scope_over_all_reaches_lines_by_hand_too(rig: SessionRig, tmp_path: Path) -> None:
    file = Import(rig, tmp_path, trn("-3.00", "COFFEE", "20260306", "F-3"))
    hand = ByHand(rig, tmp_path, file)
    line = hand.cash("2026-03-06", "-3.00", "COFFEE")
    assert evidence(hand.line(line)) == ["same_details"]
    assert hand.ok(scope={"all": True, "set": {"account": FOOD, "payee": "Café"}})["changed"] == 2
    assert [(x["payee"], x["other"][0]["account"]) for x in hand.lines()] == [("Café", FOOD)] * 2
    # the file's line is matched by its payee as read, the line by hand by the only payee it has
    assert [evidence(x) for x in hand.lines()] == [["nearby"], ["nearby"]]
    assert hand.ok(scope={"all": True, "excluded": [line], "set": {"flag": "!"}})["changed"] == 1


# --- removing it ------------------------------------------------------------------------------------------------------


def test_a_removed_line_is_gone_from_every_list_count_and_match(rig: SessionRig, tmp_path: Path) -> None:
    file = Import(rig, tmp_path, trn("-3.00", "COFFEE", "20260306", "F-3"))
    hand = ByHand(rig, tmp_path, file)
    line, stays = hand.cash("2026-03-06", "-3.00", "COFFEE"), hand.blank()["draft_id"]
    data = hand.ok(edits=[{"draft_id": line, "remove": True}])
    assert (data["changed"], data["lines"]) == (1, [])
    assert [x["draft_id"] for x in hand.lines()] == [file.ids[0], stays]
    assert evidence(hand.lines()[0]) == []
    assert hand.totals()["counts"] == {"to_decide": 1, "left_out": 0, "to_save": 1}
    assert rig.get("import.sessions.get", session_id=hand.id)["data"]["drafts"] == 2
    for change in ({"set": {"payee": "x"}}, {"remove": True}):  # its id is never used again
        code, details = hand.refused(edits=[{"draft_id": line, **change}])
        assert (code, details["draft_ids"]) == ("IMPORT_LINE_UNKNOWN", [line])
    assert hand.refused(decide={"draft_id": line, "decision": "keep"})[0] == "IMPORT_LINE_UNKNOWN"
    add(hand, "b.ofx", ofx(trn("-3.00", "COFFEE", "20260306", "Z-3")))
    assert len(evidence(hand.lines()[0])) == 1  # the other file's line alone


def flat(pages_: list[list[str]]) -> list[str]:
    return [x for page in pages_ for x in page]


def pages(rig: SessionRig, session_id: str, limit: int, **more: Any) -> list[list[str]]:
    out: list[list[str]] = []
    cursor: str | None = None
    while True:
        at = {} if cursor is None else {"cursor": cursor}
        page = rig.get("import.drafts.list", session_id=session_id, limit=limit, **more, **at)["data"]
        out.append([x["draft_id"] for x in page["items"]])
        cursor = page["next_cursor"]
        if cursor is None:
            return out


@pytest.mark.op("import.drafts.list")
@pytest.mark.parametrize("needs", [{}, {"needs": "category"}])
def test_pages_hold_the_files_lines_then_those_by_hand_each_once(
    rig: SessionRig, tmp_path: Path, needs: dict[str, str]
) -> None:
    file = Import(rig, tmp_path)
    hand = ByHand(rig, tmp_path, file)
    of_file = list(file.ids)
    for limit in (1, 2, 3, 10):  # no empty page after the files' lines when there are none by hand
        assert flat(pages(rig, hand.id, limit, **needs)) == of_file
        assert all(pages(rig, hand.id, limit, **needs))
    made = [hand.blank()["draft_id"] for _ in range(4)]
    hand.ok(edits=[{"draft_id": made[1], "remove": True}, {"draft_id": made[3], "remove": True}])
    want = [*of_file, made[0], made[2]]
    for limit in (1, 2, 3, 4, 5, 10):
        got = pages(rig, hand.id, limit, **needs)
        assert flat(got) == want
        assert all(got)
    page = rig.get("import.drafts.list", session_id=hand.id, limit=4, **needs)["data"]
    assert (page["total"], len(page["items"])) == (5, 4)
    hand.ok(edits=[{"draft_id": made[0], "remove": True}])  # a page already read: no other line moves
    more = rig.get("import.drafts.list", session_id=hand.id, limit=4, cursor=page["next_cursor"], **needs)["data"]
    assert [x["draft_id"] for x in more["items"]] == [made[2]]
    source = hand.lines()[0]["source_id"]
    assert flat(pages(rig, hand.id, 10, source_id=source, **needs)) == of_file  # one file's lines are its own


# --- totals and counts ------------------------------------------------------------------------------------------------


@pytest.mark.op("import.drafts.totals")
def test_lines_by_hand_are_a_group_of_their_own_by_account_and_currency(rig: SessionRig, tmp_path: Path) -> None:
    file = Import(rig, tmp_path, trn("-3.00", "COFFEE", "20260306", "F-3"))
    hand = ByHand(rig, tmp_path, file)
    hand.cash("2026-05-01", "-0.10")
    left = hand.cash("2026-05-02", "0.30")
    hand.cash("2026-05-02", "0.20")
    dollars = hand.blank(anchor_account=CARD, date="2026-05-03")["draft_id"]
    hand.edit(dollars, set={"amount": "-5.00"})
    hand.blank(anchor_account=CHECKING, currency="EUR")  # no amount: in no sum, and told
    hand.ok(decide={"draft_id": left, "decision": "leave_out"})
    data = hand.totals()

    def money(money_in: str, money_out: str, net: str) -> dict[str, str]:
        return {"money_in": money_in, "money_out": money_out, "net": net}

    assert data["by_hand"] == [
        {
            "account": CHECKING,
            "currency": "EUR",
            "all_lines": money("0.50", "0.10", "0.40"),
            "to_save": money("0.20", "0.10", "0.10"),
        },
        {
            "account": CARD,
            "currency": "USD",
            "all_lines": money("0", "5.00", "-5.00"),
            "to_save": money("0", "5.00", "-5.00"),
        },
    ]
    assert data["by_hand_not_summed"] == 1
    assert data["counts"] == {"to_decide": 0, "left_out": 1, "to_save": 5}
    assert (data["needs"]["details"], data["needs"]["category"]) == (2, 5)
    assert data["sources"][0]["all_lines"] == money("0", "3.00", "-3.00")  # the file's figures are the file's


@pytest.mark.op("import.sessions.list")
def test_an_import_of_lines_by_hand_alone_is_not_told_as_empty(hand: ByHand) -> None:
    hand.blank()
    hand.cash("2026-05-01", "-1.00")
    (info,) = hand.rig.get("import.sessions.list")["data"]["sessions"]
    assert (info["drafts"], info["sources"], info["state"]) == (2, 0, "reviewing")
    assert hand.rig.get("import.sessions.get", session_id=hand.id)["data"]["drafts"] == 2
    assert sum(hand.totals()["counts"].values()) == 2


@pytest.mark.op("import.drafts.list")
def test_the_filter_for_missing_details_lists_what_it_counts(rig: SessionRig, tmp_path: Path) -> None:
    file = Import(rig, tmp_path)
    hand = ByHand(rig, tmp_path, file)
    whole, part = hand.cash("2026-05-01", "-1.00"), hand.blank()["draft_id"]
    assert pages(rig, hand.id, 10, needs="details") == [[part]]
    assert hand.totals()["needs"]["details"] == 1
    hand.edit(whole, postings=[{"index": 1, "clear": ["amount"]}])  # a side whose amount nobody states
    assert pages(rig, hand.id, 10, needs="details") == [[whole, part]]
    hand.ok(decide={"draft_id": part, "decision": "leave_out"})  # left out, it needs nothing
    assert pages(rig, hand.id, 10, needs="details") == [[whole]]


# --- whose line, and the import's state -------------------------------------------------------------------------------


@pytest.mark.inv("INV-14")
def test_an_ai_apps_line_says_who_typed_it_and_no_input_does(hand: ByHand) -> None:
    agent = hand.rig.agent()
    data = data_of(agent.call("import_add_blank", {"workspace": K, "request_id": uid(), "date": "2026-03-04"}))
    line = data["draft"]
    assert line["read_by"] == {"kind": "ai_app", "name": {"untrusted": "Tests"}}
    edit = {"draft_id": line["draft_id"], "set": {"payee": "x"}}
    args = {"workspace": K, "session_id": data["session_id"], "expected_revision": 1, "edits": [edit]}
    data_of(agent.call("import_drafts_update", {**args, "request_id": uid()}))
    page = data_of(agent.call("import_drafts_list", {"workspace": K, "session_id": data["session_id"]}))
    assert page["items"][0]["read_by"] == line["read_by"]
    more = {"request_id": uid(), "session_id": data["session_id"], "expected_revision": 2}
    assert body(hand.rig.post(BLANK, more))["error"]["code"] == "SESSION_UNKNOWN"  # the window, on an AI app's
    assert hand.blank()["read_by"] is None
    theirs = {"workspace": K, "request_id": uid(), "session_id": hand.id, "expected_revision": 1}
    assert error_of(agent.call("import_add_blank", theirs))["code"] == "SESSION_UNKNOWN"
    refused = {"workspace": K, "request_id": uid(), "read_by": None}
    assert error_of(agent.call("import_add_blank", refused))["code"] == "VALIDATION_FAILED"


@pytest.mark.error_code("SESSION_HELD")
def test_a_line_in_a_proposed_import_drops_its_plan_and_a_held_one_takes_none(hand: ByHand) -> None:
    hand.blank()
    assert isinstance(hand.rig.store.stage(WINDOW, hand.id, uid(), Step("proposed", echo, plan_id="p1")), Answered)
    hand.revision += 1
    hand.blank()
    v = hand.rig.store.view(WINDOW, hand.id)
    assert isinstance(v, View)
    assert (v.state, v.plan_id) == ("reviewing", None)
    for event in ("proposed", "outcome_unknown"):
        assert isinstance(hand.rig.store.stage(WINDOW, hand.id, uid(), Step(event, echo, plan_id="p1")), Answered)
        hand.revision += 1
    held = hand.rig.files()
    assert body(hand.ask())["error"]["code"] == "SESSION_HELD"
    assert hand.rig.files() == held


@pytest.mark.op("import.drafts.list")
@pytest.mark.parametrize("op", ["import.drafts.list", "import.drafts.totals"])
def test_an_import_of_lines_by_hand_discarded_while_it_is_read_is_gone_never_empty(
    hand: ByHand, monkeypatch: pytest.MonkeyPatch, op: str
) -> None:
    hand.blank()
    real = SessionStore.view

    def then_gone(self: SessionStore, *a: Any) -> Any:
        seen = real(self, *a)
        monkeypatch.setattr(SessionStore, "view", real)
        self.discard(WINDOW, hand.id, uid(), Step("discarded", echo))
        return seen

    monkeypatch.setattr(SessionStore, "view", then_gone)
    r = hand.rig.request(op, session_id=hand.id)
    assert body(r)["error"]["code"] == "SESSION_UNKNOWN"


# --- the store --------------------------------------------------------------------------------------------------------


@pytest.mark.inv("INV-22")
@pytest.mark.cap("CAP-IMP-SESSION-PERSIST")
def test_folds_change_nothing_that_is_read_of_a_line_by_hand(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hand = ByHand(rig, tmp_path, Import(rig, tmp_path))
    with monkeypatch.context() as m:
        m.setattr(SessionStore, "_maybe_fold", lambda *_a: None)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
        line, gone = hand.cash("2026-03-04", "-12.50", "Corner Bakery"), hand.cash("2026-03-06", "-3.00", "COFFEE")
        split = [{"index": 1, "set": {"amount": "10.00"}}, {"add": {"account": FOOD, "amount": "2.50"}}]
        hand.edit(line, postings=split)
        hand.ok(decide={"draft_id": line, "decision": "keep"})
        hand.edit(gone, remove=True)
    held, store = (hand.lines(), hand.totals()), rig.store
    for _ in range(2):
        view = store.view(WINDOW, hand.id)
        assert isinstance(view, View)
        assert store._fold(rig.sessions_dir / hand.id, view, lambda: False, None)  # pyright: ignore[reportPrivateUsage]
        assert (hand.lines(), hand.totals()) == held
        hand.edit(line, set={"payee": "Corner Bakery"})
        held = (hand.lines(), hand.totals())
        assert held[0][-1]["draft_id"] == line


@pytest.mark.inv("INV-17")
def test_an_older_build_finds_an_import_with_a_line_by_hand_not_there(
    hand: ByHand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1517's build (format 5) reads past these edits: it would show the import without the line."""
    hand.blank()
    held, store = hand.rig.files(), hand.rig.store
    monkeypatch.setattr(sessions, "FORMAT", 5)
    assert store.views(WINDOW) == []
    assert store.view(WINDOW, hand.id) == Unknown()
    assert store.stage(WINDOW, hand.id, uid(), Step("edited", echo)) == Unknown()
    assert hand.rig.files() == held


def test_a_line_by_hand_reads_no_file_of_a_large_import(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Adding a line, and an edit of its texts while it has no match, cost the import's edits, not its drafts."""
    hand = ByHand(rig, tmp_path, Import(rig, tmp_path))
    line = hand.blank()["draft_id"]

    def never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError

    monkeypatch.setattr(sessions, "_records", never)
    hand.blank()
    hand.edit(line, set={"payee": "x"})


def test_a_line_equal_to_a_files_line_already_decided_opens_that_decision(rig: SessionRig, tmp_path: Path) -> None:
    file = Import(rig, tmp_path, trn("-3.00", "COFFEE", "20260306", "F-3"))
    decide(file, 0, "keep")
    hand = ByHand(rig, tmp_path, file)
    hand.cash("2026-03-06", "-3.00", "COFFEE")
    status = hand.lines()[0]["status"]
    assert (status["decision"], status["reopened"], status["needs"]) == (None, "keep", ["category", "review"])


def test_a_stale_completion_changes_nothing(hand: ByHand) -> None:
    line = hand.blank()["draft_id"]
    add(hand, "b.ofx", ofx(trn("-3.00", "COFFEE", "20260306", "F-3")))
    hand.revision -= 1
    edits = [{"draft_id": line, "set": {"amount": "1.00"}}]
    assert hand.refused(edits=edits) == ("SESSION_STALE", {"revision": hand.revision + 1})
    payload = {"request_id": uid(), "session_id": hand.id, "expected_revision": hand.revision + 1, "edits": edits}
    assert hand.rig.ok(UPDATE, payload) == hand.rig.ok(UPDATE, payload)


# --- any order of calls -----------------------------------------------------------------------------------------------


@pytest.mark.cap("CAP-IMP-DEDUPE")
@pytest.mark.parametrize("seed", range(4))
def test_after_any_calls_each_line_lists_what_the_spec_says(rig: SessionRig, tmp_path: Path, seed: int) -> None:
    """Lines added, changed, emptied and removed by hand and files added, in any order: at each step every line lists
    the ledger's entries and the other files' lines (those by hand are one file) of its account and currency, with its
    amount, at most 3 days away; and one that has any, or had before it was decided, needs review."""
    rng = random.Random(seed)  # noqa: S311 (a seeded test)
    hand = ByHand(rig, tmp_path)
    ledger = [(CHECKING, "2026-03-04", Decimal("-12.50"), "ledger"), (CHECKING, "2026-03-01", Decimal(1000), "ledger")]
    live: list[str] = []
    flagged: set[str] = set()
    fields: dict[str, list[Any]] = {
        "date": ["2026-03-04", "2026-03-06", "2026-03-09"],
        "amount": ["-12.50", "-3.00", "-12.5"],
        "anchor_account": [CHECKING, "Assets:Twin"],
        "currency": ["A", "EUR"],
        "payee": ["", "COFFEE"],
    }
    for step in range(30):
        what = rng.choice(["blank", "file", *["edit"] * 6, "remove"]) if live else "blank"
        if what == "blank":
            live.append(hand.blank()["draft_id"])
            start = {"date": "2026-03-04", "amount": "-12.50", "anchor_account": CHECKING, "currency": "EUR"}
            hand.edit(live[-1], set=start)
        elif what == "file" and step % 3 == 0:
            add(hand, f"{step}.ofx", ofx(trn("-12.50", "CORNER BAKERY", "20260305", f"S-{step}")))
        elif what == "remove":
            hand.edit(live.pop(rng.randrange(len(live))), remove=True)
        elif what == "edit":
            name = rng.choice([*fields])
            change = {"set": {name: rng.choice(fields[name])}} if rng.random() < 0.8 else {"set": {"payee": "X"}}
            if rng.random() < 0.2 and name != "payee":
                change = {"clear": [name]}
            hand.send(edits=[{"draft_id": rng.choice(live), **change}])  # refused when the account does not take it
            hand.revision = rig.get("import.drafts.list", session_id=hand.id)["data"]["session_revision"]
        lines = hand.lines()
        assert [x["draft_id"] for x in lines if x["source_id"] is None] == live
        seen = [(own["account"], x["date"], own["amount"], own["currency"], x) for x in lines for own in (x["anchor"],)]
        for account, day, amount, currency, line in seen:
            want = 0
            if None not in (account, day, amount, currency):
                others = [
                    (a, d, Decimal(n))
                    for a, d, n, c, x in seen
                    if None not in (a, d, n, c) and c == currency and x["source_id"] != line["source_id"]
                ]
                entries = [(a, d, n) for a, d, n, _ in ledger if currency == "EUR"]
                want = sum(
                    a == account
                    and n == Decimal(amount)
                    and abs((date.fromisoformat(d) - date.fromisoformat(day)).days) <= 3
                    for a, d, n in (*others, *entries)
                )
            match = line["status"]["match"]
            assert (0 if match is None else match["total"]) == want, (step, line)
            if want:
                flagged.add(line["draft_id"])
            assert ("review" in line["status"]["needs"]) == (line["draft_id"] in flagged)


@pytest.mark.inv("INV-22")
@pytest.mark.op("import.sessions.list")
def test_a_damaged_line_by_hand_is_damage_never_a_smaller_import(hand: ByHand) -> None:
    """A line changed in place, which no size tells. Must not pass: the import counted without it, or one damaged import
    that hides the others from the list."""
    for _ in range(3):
        hand.blank()
    agent = hand.rig.agent()
    data_of(agent.call("import_add_blank", {"workspace": K, "request_id": uid()}))
    path = hand.rig.sessions_dir / hand.id / "edits.jsonl"
    first, *rest = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(b"".join([b"x" * (len(first) - 1) + b"\n", *rest]))
    told = hand.rig.get("import.sessions.list")["data"]["sessions"]
    assert sorted((x["damaged"], x["drafts"]) for x in told) == [(False, 1), (True, 0)]
    for op in ("import.sessions.get", "import.drafts.list", "import.drafts.totals"):
        assert body(hand.rig.request(op, session_id=hand.id))["error"]["code"] == "SESSION_UNREADABLE"
    hand.rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": hand.id})
    assert [x["damaged"] for x in hand.rig.get("import.sessions.list")["data"]["sessions"]] == [False]


# --- fix round 1 ------------------------------------------------------------------------------------------------------


def saved(*payees: str, amount: str = "-3.00", day: str = "2026-03-06") -> list[T]:
    return [T(day, p, "", (P(CHECKING, amount), P(FOOD, amount.removeprefix("-")))) for p in payees]


def decision(line: dict[str, Any]) -> tuple[Any, Any]:
    return line["status"]["decision"], line["status"]["reopened"]


@pytest.mark.cap("CAP-IMP-DEDUPE")
@pytest.mark.parametrize("decided", ["keep", "leave_out"])
def test_a_line_that_becomes_an_unlisted_entrys_equal_opens_its_decision(tmp_path: Path, decided: str) -> None:
    """FR-1 (i): six saved entries, the last alone with a payee and past the five listed."""
    hand = ByHand(SessionRig(tmp_path, [*LEDGER, *saved(*[""] * 5, "COFFEE")], ACCOUNTS, META), tmp_path)
    line = hand.cash("2026-03-06", "-3.00")
    match = hand.line(line)["status"]["match"]
    assert (match["total"], [c["payee"] for c in match["candidates"]]) == (6, [""] * 5)
    hand.ok(decide={"draft_id": line, "decision": decided})
    hand.edit(line, set={"payee": "COFFEE"})
    assert decision(hand.line(line)) == (None, decided)


@pytest.mark.cap("CAP-IMP-DEDUPE")
@pytest.mark.parametrize("change", [{"payee": "COFFEE"}, {"date": "2026-03-04"}, {"date": "2026-03-09"}], ids=str)
def test_an_unlisted_line_by_hand_that_changes_opens_the_others_decision(
    rig: SessionRig, tmp_path: Path, change: dict[str, str]
) -> None:
    """FR-1 (ii)."""
    file = Import(rig, tmp_path, trn("-3.00", "COFFEE", "20260306", "F-3"))
    hand = ByHand(rig, tmp_path, file)
    made = [hand.cash("2026-03-06", "-3.00") for _ in range(6)]
    match = hand.line(file.ids[0])["status"]["match"]
    assert made[5] not in [c["draft_id"] for c in match["candidates"]]
    hand.ok(decide={"draft_id": file.ids[0], "decision": "keep"})
    hand.edit(made[5], set=change)
    assert decision(hand.line(file.ids[0])) == (None, "keep")


@pytest.mark.cap("CAP-IMP-DEDUPE")
def test_a_decision_stands_while_nothing_of_its_match_changes(rig: SessionRig, tmp_path: Path) -> None:
    """Texts the matcher reads nothing of, a payee that is no candidate's, an amount written another way (FR-3), and
    then an unrelated line that has every line of the account listed again."""
    file = Import(rig, tmp_path, trn("-3.00", "COFFEE", "20260306", "F-3"))
    hand = ByHand(rig, tmp_path, file)
    line = hand.cash("2026-03-06", "-3", "COFFEE")
    ids = (file.ids[0], line)
    for x in ids:
        hand.ok(decide={"draft_id": x, "decision": "keep"})
    hand.edit(line, set={"amount": "-3.00", "narration": "with Sam", "account": FOOD})
    hand.cash("2026-05-06", "-9.00", "OTHER")
    assert [decision(hand.line(x)) for x in ids] == [("keep", None)] * 2
    hand.edit(line, set={"amount": "-3.0"})
    hand.cash("2026-03-06", "-9.00", "OTHER")
    assert [decision(hand.line(x)) for x in ids] == [("keep", None)] * 2


@pytest.mark.cap("CAP-IMP-DEDUPE")
def test_an_amount_written_another_way_opens_no_decision_beyond_the_five_listed(
    rig: SessionRig, tmp_path: Path
) -> None:
    file = Import(rig, tmp_path, trn("-3.00", "COFFEE", "20260306", "F-3"))
    hand = ByHand(rig, tmp_path, file)
    made = [hand.cash("2026-03-06", "-3") for _ in range(6)]
    for x in (file.ids[0], made[5]):
        hand.ok(decide={"draft_id": x, "decision": "keep"})
    for x in made:
        hand.edit(x, set={"amount": "-3.00"})
    hand.cash("2026-03-06", "-9.00")
    assert [decision(hand.line(x)) for x in (file.ids[0], made[5])] == [("keep", None)] * 2


@pytest.mark.cap("CAP-IMP-DEDUPE")
def test_a_line_that_moves_to_an_unlisted_entrys_day_opens_its_decision(tmp_path: Path) -> None:
    """FR-1: the five listed are a day away before and after; the sixth was three days away and is one. A file that
    brings the line nothing opens nothing."""
    entries = [*saved(*[""] * 5, day="2026-03-05"), *saved("", day="2026-03-07")]
    hand = ByHand(SessionRig(tmp_path, [*LEDGER, *entries], ACCOUNTS, META), tmp_path)
    line = hand.cash("2026-03-04", "-3.00")
    hand.ok(decide={"draft_id": line, "decision": "keep"})
    add(hand, "b.ofx", ofx(trn("-77.00", "ALONE", "20260304", "Y-1")))
    before = hand.line(line)
    assert (before["status"]["match"]["total"], decision(before)) == (6, ("keep", None))
    hand.edit(line, set={"date": "2026-03-06"})
    after = hand.line(line)
    assert after["status"]["match"] == before["status"]["match"]
    assert decision(after) == (None, "keep")


@pytest.mark.cap("CAP-IMP-DEDUPE")
def test_a_payee_that_changes_nothing_said_of_the_candidates_opens_nothing(tmp_path: Path) -> None:
    """All of them are listed, so what is said of each is compared as it is."""
    hand = ByHand(SessionRig(tmp_path, [*LEDGER, *saved(*[""] * 5)], ACCOUNTS, META), tmp_path)
    line = hand.cash("2026-03-06", "-3.00")
    hand.ok(decide={"draft_id": line, "decision": "keep"})
    hand.edit(line, set={"payee": "COFFEE"})
    assert decision(hand.line(line)) == ("keep", None)


@pytest.mark.parametrize("op", ["import.sessions.get", "import.sessions.list"])
def test_an_import_discarded_while_its_lines_are_counted_is_gone(
    hand: ByHand, monkeypatch: pytest.MonkeyPatch, op: str
) -> None:
    """F3. Must not pass: an open import of 0 lines."""
    hand.blank()
    name = op.removeprefix("import.sessions.").replace("get", "view").replace("list", "views")
    real = getattr(SessionStore, name)

    def then_gone(self: SessionStore, *a: Any) -> Any:
        seen = real(self, *a)
        monkeypatch.setattr(SessionStore, name, real)
        self.discard(WINDOW, hand.id, uid(), Step("discarded", echo))
        return seen

    monkeypatch.setattr(SessionStore, name, then_gone)
    told = body(hand.rig.request(op, **({"session_id": hand.id} if name == "view" else {})))
    if name == "view":
        assert told["error"]["code"] == "SESSION_UNKNOWN"
    else:
        assert told["data"]["sessions"] == []


@pytest.mark.error_code("IMPORT_TOO_LARGE")
def test_at_the_size_limit_a_line_by_hand_can_still_be_removed(hand: ByHand, monkeypatch: pytest.MonkeyPatch) -> None:
    """F2: a line that cannot be completed there would keep the import from being saved. Must not pass: any other edit
    beside the removal let past the limit."""
    line, other = hand.blank()["draft_id"], hand.blank()["draft_id"]
    size = sum(len(v) for k, v in hand.rig.files().items() if k.endswith(".jsonl"))
    bounds = tuple(replace(b, max_bytes=size) if b.family == "import" else b for b in staged.BOUNDS)
    monkeypatch.setattr(staged, "BOUNDS", bounds)
    text = {"draft_id": other, "set": {"payee": "x"}}
    assert hand.refused(edits=[text])[0] == "IMPORT_TOO_LARGE"
    assert hand.refused(edits=[{"draft_id": line, "remove": True}, text])[0] == "IMPORT_TOO_LARGE"
    hand.edit(line, remove=True)
    assert [x["draft_id"] for x in hand.lines()] == [other]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"date": "2025-12-31"}, "ANCHOR_NOT_OPEN"),
        ({"currency": "eur"}, "CURRENCY_UNKNOWN"),
        ({"anchor_account": CARD}, "ANCHOR_WRONG_CURRENCY"),
        ({"anchor_account": FOOD}, "ANCHOR_WRONG_KIND"),
    ],
)
def test_a_refusal_of_one_edit_of_several_names_it(hand: ByHand, change: dict[str, str], code: str) -> None:
    """V-1."""
    a, b = hand.cash("2026-03-06", "-1.00"), hand.cash("2026-03-06", "-2.00")
    err = body(hand.send(edits=[{"draft_id": a, "set": {"date": "2026-03-07"}}, {"draft_id": b, "set": change}]))[
        "error"
    ]
    assert (err["code"], [i["path"] for i in err["issues"]]) == (code, ["/edits/1/set"])


def test_a_refusal_speaks_of_no_statement_or_rule_a_line_by_hand_does_not_have(hand: ByHand) -> None:
    """V-2: one wording for a file and for a line by hand."""
    asks = {
        "CURRENCY_NEEDED": {"anchor_account": CHECKING},
        "ANCHOR_WRONG_KIND": {"anchor_account": FOOD, "currency": "EUR"},
        "ANCHOR_WRONG_CURRENCY": {"anchor_account": CARD, "currency": "EUR"},
        "ANCHOR_NOT_OPEN": {"anchor_account": "Assets:Late", "currency": "EUR", "date": "2026-03-04"},
    }
    for code, facts in asks.items():
        err = body(hand.ask(**facts))["error"]
        assert err["code"] == code
        assert "statement's" not in err["message"]


@pytest.mark.op("import.drafts.totals")
def test_a_flagged_line_by_hand_is_in_no_sum_to_save_until_it_is_kept(hand: ByHand) -> None:
    """V-4."""
    line = hand.cash("2026-03-04", "-12.50")
    (group,) = hand.totals()["by_hand"]
    assert (group["all_lines"]["net"], group["to_save"]["net"]) == ("-12.50", "0")
    hand.ok(decide={"draft_id": line, "decision": "keep"})
    assert hand.totals()["by_hand"][0]["to_save"]["net"] == "-12.50"
