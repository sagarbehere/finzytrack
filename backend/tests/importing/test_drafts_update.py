"""`import.drafts.update` for texts and categories (`app.importing.operations`, `app.importing.edits`; A-import B.2;
S1516, I6 part P2), over the HTTP edge and through MCP, with a real session store and a synthetic mirror (INV-23).

Spec (S1515's brief, P2; S1516's): a call names an import of the caller's own, the revision it read, and either `edits`
(each line named once) or one `scope` (`all` or `draft_ids`, but the `excluded`). A line takes a category (a declared
account), a payee, a narration, a flag, tags and links (the whole set, or names added and removed); `clear` takes the
category away, and null is "not given". All or nothing, one revision a call. The category is the only posting besides
the statement's own: a line with several is refused. The first edit of a payee or narration keeps the text as read, and
matching reads that.

Must not pass: a statement line's date or amount changed; a scope reaching an excluded line; a stale revision applied;
a split line's category guessed; an unknown account; one bad edit of ten leaving nine applied; a payee edit that changes
a line's evidence; another caller's import; a proposed import that keeps its plan; a size refusal that speaks of a file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.importing.core.session import fold_draft
from app.platform import sessions, staged
from app.platform.sessions import Answered, SessionStore, Unknown, View, draft_target
from tests.api.support import body, client, create_app
from tests.importing.ofx_files import card, trn, v1
from tests.importing.session_support import WINDOW, SessionRig, echo, uid
from tests.importing.test_parse_file import ACCOUNTS, LEDGER, LINES, META, ofx, write
from tests.mcp.support import data_of, error_of
from tests.platform.steps import Step
from tests.transactions.support import K

pytestmark = [pytest.mark.op("import.drafts.update"), pytest.mark.cap("CAP-IMP-REVIEW")]

UPDATE = "import.drafts.update"
FOOD = "Expenses:Food"
CARD = "Liabilities:Card"


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return SessionRig(tmp_path, LEDGER, ACCOUNTS, META)


class Import:
    """An import of the window's, of `lines`, with its revision followed."""

    def __init__(self, rig: SessionRig, tmp: Path, *lines: str) -> None:
        self.rig, self.tmp = rig, tmp
        data = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp, ofx(*(lines or LINES)))}})
        self.id: str = data["session_id"]
        self.revision: int = data["session_revision"]
        self.ids: list[str] = [d["draft_id"] for d in data["drafts_page"]["items"]]

    def send(self, **change: Any) -> Any:
        payload = {"request_id": uid(), "session_id": self.id, "expected_revision": self.revision, **change}
        return self.rig.post(UPDATE, payload)

    def ok(self, **change: Any) -> Any:
        r = self.send(**change)
        assert r.status_code == 200, r.text
        data = body(r)["data"]
        assert data["session_revision"] == self.revision + 1
        self.revision += 1
        return data

    def refused(self, **change: Any) -> tuple[str, Any]:
        """The refusal's code and details; nothing in the import's files changed."""
        before = self.rig.files()
        r = self.send(**change)
        assert r.status_code >= 400, r.text
        assert self.rig.files() == before
        err = body(r)["error"]
        return err["code"], err["details"]

    def lines(self) -> list[dict[str, Any]]:
        return self.rig.get("import.drafts.list", session_id=self.id)["data"]["items"]

    def plant(self, *edits: tuple[str, Any]) -> None:
        out = self.rig.store.stage(
            WINDOW, self.id, uid(), Step("edited", echo, edits=tuple((draft_target(d), ops) for d, ops in edits))
        )
        assert isinstance(out, Answered)
        self.revision += 1


@pytest.fixture
def imp(rig: SessionRig, tmp_path: Path) -> Import:
    return Import(rig, tmp_path)


def category(line: dict[str, Any]) -> str | None:
    return line["other"][0]["account"]


# --- one line ---------------------------------------------------------------------------------------------------------


def test_a_line_takes_a_category_and_needs_none_then(imp: Import) -> None:
    before = imp.lines()
    data = imp.ok(edits=[{"draft_id": imp.ids[0], "set": {"account": FOOD}}])
    assert data == {
        "session_revision": 2,
        "changed": 1,
        "lines": [{"draft_id": imp.ids[0], "needs": []}],
    }
    now = imp.lines()
    assert now[0] == {
        **before[0],
        "other": [{"account": FOOD, "amount": "12.50", "currency": "EUR"}],
        "status": {"needs": [], "match": None, "decision": None, "reopened": None},
    }
    assert now[1:] == before[1:]


def test_a_category_is_taken_away_by_name_only(imp: Import) -> None:
    first = imp.ids[0]
    imp.ok(edits=[{"draft_id": first, "set": {"account": FOOD}}])
    # null is "not given" (U1): the category stays
    imp.ok(edits=[{"draft_id": first, "set": {"account": None, "payee": "Bakery"}}])
    assert category(imp.lines()[0]) == FOOD
    data = imp.ok(edits=[{"draft_id": first, "clear": ["account"]}])
    assert data["lines"] == [{"draft_id": first, "needs": ["category"]}]
    line = imp.lines()[0]
    assert (category(line), line["status"]["needs"]) == (None, ["category"])


def test_each_text_and_name_field_is_set(imp: Import) -> None:
    imp.ok(
        edits=[
            {
                "draft_id": imp.ids[0],
                "set": {"payee": "Bakery", "narration": "bread", "flag": "!", "tags": ["a", "b"], "links": ["l"]},
            }
        ]
    )
    line = imp.lines()[0]
    assert [line[k] for k in ("payee", "narration", "flag", "tags", "links")] == [
        "Bakery",
        "bread",
        "!",
        ["a", "b"],
        ["l"],
    ]
    imp.ok(edits=[{"draft_id": imp.ids[0], "set": {"payee": "", "tags": []}}])  # an empty text and an empty set
    line = imp.lines()[0]
    assert (line["payee"], line["narration"], line["tags"], line["links"]) == ("", "bread", [], ["l"])


def test_names_are_added_and_removed(imp: Import) -> None:
    first = imp.ids[0]
    imp.ok(edits=[{"draft_id": first, "tags": {"add": ["a", "b"]}, "links": {"add": ["l"]}}])
    imp.ok(
        edits=[{"draft_id": first, "tags": {"add": ["c", "a"], "remove": ["b", "never"]}, "links": {"remove": ["l"]}}]
    )
    line = imp.lines()[0]
    assert (line["tags"], line["links"]) == (["a", "c"], [])


def test_several_lines_in_one_call_are_one_revision(imp: Import) -> None:
    data = imp.ok(
        edits=[
            {"draft_id": imp.ids[2], "set": {"account": FOOD}},
            {"draft_id": imp.ids[0], "set": {"narration": "x"}},
        ]
    )
    assert data["changed"] == 2
    assert {x["draft_id"]: x["needs"] for x in data["lines"]} == {imp.ids[2]: [], imp.ids[0]: ["category"]}


# --- a scope ----------------------------------------------------------------------------------------------------------


def test_a_scope_over_all_reaches_every_line_but_the_excluded(imp: Import) -> None:
    before = imp.lines()
    data = imp.ok(scope={"all": True, "excluded": [imp.ids[1]], "set": {"account": FOOD, "tags": ["trip"]}})
    assert data == {"session_revision": 2, "changed": 2, "lines": None}
    now = imp.lines()
    assert [(category(x), x["tags"]) for x in now] == [(FOOD, ["trip"]), (None, []), (FOOD, ["trip"])]
    assert now[1] == before[1]


def test_a_scope_over_named_lines_changes_only_them(imp: Import) -> None:
    imp.ok(scope={"all": True, "set": {"account": FOOD}})
    data = imp.ok(scope={"draft_ids": imp.ids[:2], "excluded": imp.ids[:1], "clear": ["account"]})
    assert data["changed"] == 1
    assert [category(x) for x in imp.lines()] == [FOOD, None, FOOD]


def test_a_scope_reaches_every_file_of_the_import(imp: Import, tmp_path: Path) -> None:
    path = write(tmp_path, ofx(trn("-7.00", "KIOSK", "20260309", "G-1")), "b.ofx")
    imp.rig.ok("import.parse_file", {"request_id": uid(), "session_id": imp.id, "file": {"path": path}})
    imp.revision += 1
    assert imp.ok(scope={"all": True, "set": {"account": FOOD}})["changed"] == 4
    assert {category(x) for x in imp.lines()} == {FOOD}


# --- refused whole ----------------------------------------------------------------------------------------------------


@pytest.mark.error_code("ACCOUNT_UNKNOWN")
def test_an_account_the_ledger_does_not_declare_is_refused(imp: Import) -> None:
    edits = [
        {"draft_id": imp.ids[0], "set": {"account": FOOD}},
        {"draft_id": imp.ids[1], "set": {"account": "Expenses:Fod"}},
        {"draft_id": imp.ids[2], "set": {"account": "Expenses"}},  # a parent no `open` names
    ]
    assert imp.refused(edits=edits) == ("ACCOUNT_UNKNOWN", {"accounts": ["Expenses:Fod", "Expenses"]})
    assert imp.refused(scope={"all": True, "set": {"account": "expenses:food"}})[0] == "ACCOUNT_UNKNOWN"


@pytest.mark.error_code("IMPORT_LINE_UNKNOWN")
def test_one_line_the_import_does_not_hold_refuses_the_whole_call(imp: Import) -> None:
    other = uid()
    told = ("IMPORT_LINE_UNKNOWN", {"draft_ids": [other], "total": 1})
    edits = [{"draft_id": d, "set": {"account": FOOD}} for d in (*imp.ids, other)]
    assert imp.refused(edits=edits) == told
    assert imp.refused(scope={"draft_ids": [imp.ids[0], other], "set": {"flag": "!"}}) == told
    assert imp.refused(scope={"all": True, "excluded": [other], "set": {"flag": "!"}}) == told  # U2
    many = [uid() for _ in range(150)]
    _code, details = imp.refused(scope={"draft_ids": many, "set": {"flag": "!"}})
    assert (details["draft_ids"], details["total"]) == (many[:100], 150)


@pytest.mark.error_code("SEVERAL_CATEGORIES")
def test_a_line_with_several_categories_is_never_guessed(imp: Import) -> None:
    halves = [{"account": a, "amount": "6.25", "currency": "EUR"} for a in (FOOD, None)]
    imp.plant((imp.ids[0], {"set": {"other": halves}}))
    told = ("SEVERAL_CATEGORIES", {"draft_ids": [imp.ids[0]], "total": 1})
    assert imp.refused(edits=[{"draft_id": imp.ids[0], "set": {"account": FOOD}}]) == told
    assert imp.refused(edits=[{"draft_id": imp.ids[0], "clear": ["account"]}]) == told
    assert imp.refused(scope={"all": True, "set": {"account": FOOD}}) == told  # never "2 of 3 done"
    imp.ok(scope={"all": True, "set": {"narration": "x"}})  # its texts are no guess
    assert imp.lines()[0]["other"] == halves
    assert imp.ok(scope={"all": True, "excluded": imp.ids[:1], "set": {"account": FOOD}})["changed"] == 2


@pytest.mark.error_code("SESSION_STALE")
def test_a_stale_revision_is_refused_before_anything_else_is_judged(imp: Import) -> None:
    imp.ok(edits=[{"draft_id": imp.ids[0], "set": {"payee": "A"}}])
    imp.revision = 1
    told = ("SESSION_STALE", {"revision": 2})
    assert imp.refused(edits=[{"draft_id": imp.ids[0], "set": {"payee": "B"}}]) == told
    assert imp.refused(edits=[{"draft_id": uid(), "set": {"payee": "B"}}]) == told
    imp.revision = 3
    assert imp.refused(scope={"all": True, "set": {"payee": "B"}}) == told
    assert imp.refused(edits=[{"draft_id": uid(), "set": {"payee": "B"}}]) == told  # a later one than it has, too


ONE = {"flag": "!"}
SHAPES: list[Any] = [
    {},
    {"edits": []},
    {"edits": [{"draft_id": "D0", "set": ONE}], "scope": {"all": True, "set": ONE}},
    {"edits": [{"draft_id": "D0"}]},
    {"edits": [{"draft_id": "D0", "set": {}}]},
    {"edits": [{"draft_id": "D0", "set": {"account": None}}]},
    {"edits": [{"draft_id": "D0", "set": ONE}, {"draft_id": "D0", "set": {"payee": "x"}}]},  # U4
    {"edits": [{"draft_id": "D0", "set": {"date": "2026-03-05"}}]},
    {"edits": [{"draft_id": "D0", "set": {"amount": "1.00"}}]},
    {"edits": [{"draft_id": "D0", "set": {"anchor": {"account": FOOD}}}]},
    {"edits": [{"draft_id": "D0", "set": {"decision": "keep"}}]},
    {"edits": [{"draft_id": "D0", "set": {"status": {"needs": []}}}]},
    {"edits": [{"draft_id": "D0", "set": {"flag": "x"}}]},
    {"edits": [{"draft_id": "D0", "set": {"account": FOOD}, "clear": ["account"]}]},
    {"edits": [{"draft_id": "D0", "set": {"account": "A" * 1025}}]},
    {"edits": [{"draft_id": "D0", "set": {"tags": ["a", "a"]}}]},
    {"edits": [{"draft_id": "D0", "set": {"tags": ["a"]}, "tags": {"add": ["b"]}}]},
    {"edits": [{"draft_id": "D0", "tags": {"add": ["b"], "remove": ["b"]}}]},
    {"edits": [{"draft_id": "D0", "tags": {}}]},
    {"scope": {"set": ONE}},
    {"scope": {"all": False, "set": ONE}},
    {"scope": {"all": True, "draft_ids": ["D0"], "set": ONE}},
    {"scope": {"draft_ids": [], "set": ONE}},
    {"scope": {"draft_ids": ["D0", "D0"], "set": ONE}},
    {"scope": {"all": True}},
    {"scope": {"all": True, "decision": "leave_out"}},
    {"scope": {"all": True, "set": {"decision": "leave_out"}}},
    {"scope": {"all": True, "set": {"date": "2026-03-05"}}},
]


@pytest.mark.parametrize("change", SHAPES)
def test_a_change_of_another_shape_is_refused(imp: Import, change: dict[str, Any]) -> None:
    text = json.dumps(change).replace('"D0"', json.dumps(imp.ids[0]))
    assert imp.refused(**json.loads(text))[0] == "VALIDATION_FAILED"


@pytest.mark.parametrize("change", ['"set":{"payee":"X"}', '"set":{"account":"X"}', '"tags":{"add":["X"]}'])
def test_a_text_no_answer_could_be_written_with_is_refused(imp: Import, change: str) -> None:
    """A lone surrogate, which JSON's escape carries."""
    text = (
        f'{{"request_id":"{uid()}","session_id":"{imp.id}","expected_revision":1,'
        f'"edits":[{{"draft_id":"{imp.ids[0]}",{change.replace("X", chr(92) + "ud800")}}}]}}'
    )
    app = create_app(lambda: imp.rig.container)
    r = client(app, raise_app_exceptions=False).request(
        "POST", f"/api/w/{K}/ops/{UPDATE}", content=text, headers={"content-type": "application/json"}
    )
    assert (r.status_code, body(r)["error"]["code"]) == (422, "VALIDATION_FAILED")


def test_the_revision_is_required(imp: Import) -> None:
    payload = {"request_id": uid(), "session_id": imp.id, "scope": {"all": True, "set": ONE}}
    assert body(imp.rig.post(UPDATE, payload))["error"]["code"] == "VALIDATION_FAILED"


def issues(r: Any) -> list[tuple[str, str]]:
    assert (r.status_code, body(r)["error"]["code"]) == (422, "VALIDATION_FAILED"), r.text
    return [(i["path"], i["message"]) for i in body(r)["error"]["issues"]]


OWN = "Assets:Bank:Checking"


def test_a_lines_own_statement_account_is_no_category(imp: Import, tmp_path: Path) -> None:
    """V-2: both sides on one account. Must not pass: the line changed, or the call's other lines."""
    path = write(tmp_path, v1(cards=card(trn("42.50", "BOOKSHOP", "20260310", "C-1"))), "card.qfx")
    imp.rig.ok("import.parse_file", {"request_id": uid(), "session_id": imp.id, "file": {"path": path}})
    imp.revision += 1
    held, (a, b, c, on_card) = imp.rig.files(), [x["draft_id"] for x in imp.lines()]
    why = "this is the statement account of line {}, so it cannot be the line's category"
    edits = [{"draft_id": on_card, "set": {"account": OWN}}, {"draft_id": b, "set": {"account": OWN}}]
    assert issues(imp.send(edits=edits)) == [("/edits/1/set/account", why.format(b))]
    scope = {"all": True, "excluded": [b], "set": {"account": OWN}}
    assert issues(imp.send(scope=scope)) == [("/scope/set/account", why.format(x)) for x in (a, c)]
    assert imp.rig.files() == held
    imp.ok(edits=edits[:1])  # the card's line on the bank account: a transfer


def test_the_lines_named_for_their_own_account_are_at_most_100(rig: SessionRig, tmp_path: Path) -> None:
    imp = Import(rig, tmp_path, *(trn("-1.00", "SHOP", "20260304", f"N-{i}") for i in range(101)))
    assert len(issues(imp.send(scope={"all": True, "set": {"account": OWN}}))) == 100


def test_a_scope_that_reaches_no_line_is_refused(imp: Import) -> None:
    """It would change nothing, yet raise the revision and drop a held plan."""
    assert isinstance(imp.rig.store.stage(WINDOW, imp.id, uid(), Step("proposed", echo, plan_id="p1")), Answered)
    imp.revision += 1
    held = imp.rig.files()
    for reach in ({"all": True}, {"draft_ids": imp.ids}):
        r = imp.send(scope={**reach, "excluded": imp.ids, "set": ONE})
        assert issues(r) == [("/scope", "this reaches no line of the import")]
    assert imp.rig.files() == held


# --- an older build ---------------------------------------------------------------------------------------------------


@pytest.mark.inv("INV-17")
def test_an_older_build_finds_an_edited_import_not_there_and_changes_no_byte(
    imp: Import, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V-1, RT-1: a build that writes format 3 (S1515's) knows none of these edits; it read past them and its next fold
    dropped them. Must not pass: the import shown without them, or any byte changed."""
    imp.ok(scope={"all": True, "set": {"account": FOOD}})
    held, store = imp.rig.files(), imp.rig.store
    monkeypatch.setattr(sessions, "FORMAT", 3)
    assert store.views(WINDOW) == []
    assert store.view(WINDOW, imp.id) == Unknown()
    assert store.stage(WINDOW, imp.id, uid(), Step("edited", echo)) == Unknown()
    assert store.discard(WINDOW, imp.id, uid(), Step("discarded", echo)) == Unknown()
    assert store.remove_damaged(WINDOW, imp.id) is False
    assert imp.rig.files() == held


# --- whose import, and its state --------------------------------------------------------------------------------------


@pytest.mark.error_code("SESSION_UNKNOWN")
def test_only_the_owner_edits_an_import(imp: Import, tmp_path: Path) -> None:
    rig, agent = imp.rig, imp.rig.agent()
    args = {"workspace": K, "request_id": uid(), "expected_revision": 1, "scope": {"all": True, "set": {"flag": "!"}}}
    before = rig.files()
    assert error_of(agent.call("import_drafts_update", {**args, "session_id": imp.id}))["code"] == "SESSION_UNKNOWN"
    assert rig.files() == before
    path = write(tmp_path, ofx(*LINES), "theirs.ofx")
    theirs = data_of(agent.call("import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": path}}))
    mine = {k: v for k, v in args.items() if k != "workspace"} | {"session_id": theirs["session_id"]}
    before = rig.files()
    assert body(rig.post(UPDATE, mine))["error"]["code"] == "SESSION_UNKNOWN"  # the window, on an AI app's
    assert body(rig.post(UPDATE, {**mine, "expected_revision": 9}))["error"]["code"] == "SESSION_UNKNOWN"  # never stale
    assert rig.files() == before
    done = data_of(agent.call("import_drafts_update", {**args, "session_id": theirs["session_id"]}))
    assert (done["changed"], done["session_revision"]) == (3, 2)
    rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": theirs["session_id"]})
    again = {**args, "request_id": uid(), "session_id": theirs["session_id"], "expected_revision": 2}
    assert error_of(agent.call("import_drafts_update", again))["code"] == "SESSION_UNKNOWN"


@pytest.mark.error_code("SESSION_HELD")
def test_a_held_import_is_not_edited(imp: Import) -> None:
    for event in ("proposed", "outcome_unknown"):
        assert isinstance(imp.rig.store.stage(WINDOW, imp.id, uid(), Step(event, echo, plan_id="p1")), Answered)
        imp.revision += 1
    assert imp.refused(scope={"all": True, "set": {"flag": "!"}})[0] == "SESSION_HELD"


def test_an_edit_of_a_proposed_import_drops_its_plan(imp: Import) -> None:
    assert isinstance(imp.rig.store.stage(WINDOW, imp.id, uid(), Step("proposed", echo, plan_id="p1")), Answered)
    imp.revision += 1
    imp.ok(edits=[{"draft_id": imp.ids[0], "set": {"payee": "x"}}])
    v = imp.rig.store.view(WINDOW, imp.id)
    assert (getattr(v, "state", None), getattr(v, "plan_id", "?")) == ("reviewing", None)


def test_a_repeat_answers_the_first_answer_after_later_edits(imp: Import) -> None:
    payload: dict[str, Any] = {
        "request_id": uid(),
        "session_id": imp.id,
        "expected_revision": 1,
        "edits": [{"draft_id": imp.ids[0], "set": {"account": FOOD}}],
    }
    first = imp.rig.ok(UPDATE, payload)
    imp.revision = 2
    imp.ok(edits=[{"draft_id": imp.ids[0], "set": {"account": CARD}}])
    before = imp.rig.files()
    assert imp.rig.ok(UPDATE, payload) == first
    assert imp.rig.files() == before
    assert category(imp.lines()[0]) == CARD
    payload["edits"] = [{"draft_id": imp.ids[0], "clear": ["account"]}]
    assert body(imp.rig.post(UPDATE, payload))["error"]["code"] == "REQUEST_ID_REUSED"


# --- matching reads the text as read (E15) ----------------------------------------------------------------------------


def _evidence(line: dict[str, Any]) -> list[tuple[str, int]]:
    match = line["status"]["match"]
    return [] if match is None else [(c["evidence"], c["payee_likeness"]) for c in match["candidates"]]


@pytest.mark.parametrize("edited", [False, True])
def test_a_payee_edit_never_changes_a_lines_evidence(rig: SessionRig, tmp_path: Path, edited: bool) -> None:
    """The same second file, the first one's payee edited or not: the evidence of both lines is the same."""
    imp = Import(rig, tmp_path, trn("-12.50", "CORNER BAKERY", "20260304", "F-1"))
    if edited:
        imp.ok(edits=[{"draft_id": imp.ids[0], "set": {"payee": "Lunch", "narration": "with Sam"}}])
        imp.ok(edits=[{"draft_id": imp.ids[0], "set": {"payee": "Dinner", "account": FOOD}}])  # as read, not as edited
    path = write(tmp_path, ofx(trn("-12.50", "CORNER BAKERY", "20260304", "Z-9")), "b.ofx")
    rig.ok("import.parse_file", {"request_id": uid(), "session_id": imp.id, "file": {"path": path}})
    old, new = imp.lines()
    assert (_evidence(old), _evidence(new)) == ([("same_details", 100)], [("same_details", 100)])
    assert (old["payee"], category(old)) == (("Dinner", FOOD) if edited else ("CORNER BAKERY", None))
    assert old["status"]["needs"] == (["review"] if edited else ["category", "review"])


def test_a_flagged_line_stays_flagged_whatever_its_category(rig: SessionRig, tmp_path: Path) -> None:
    imp = Import(rig, tmp_path, trn("-12.50", "CORNER BAKERY", "20260304", "F-1"))
    path = write(tmp_path, ofx(trn("-12.50", "CORNER BAKERY", "20260304", "Z-9")), "b.ofx")
    rig.ok("import.parse_file", {"request_id": uid(), "session_id": imp.id, "file": {"path": path}})
    imp.revision += 1
    match = [x["status"]["match"] for x in imp.lines()]
    imp.ok(scope={"all": True, "set": {"account": FOOD, "payee": "x"}})
    assert [x["status"] for x in imp.lines()] == [
        {"needs": ["review"], "match": m, "decision": None, "reopened": None} for m in match
    ]
    imp.ok(scope={"all": True, "clear": ["account"]})
    assert [x["status"]["needs"] for x in imp.lines()] == [["category", "review"]] * 2


# --- the fold and the size --------------------------------------------------------------------------------------------


def test_a_fold_after_the_edits_changes_nothing_that_is_read(imp: Import, monkeypatch: pytest.MonkeyPatch) -> None:
    """The edits kept as lines, then folded into the drafts, then edited again: the same lines and the same text as
    read."""
    store, first = imp.rig.store, imp.ids[0]
    source = [s.source_id for s in getattr(store.view(WINDOW, imp.id), "sources", ())]

    def drafts() -> list[dict[str, Any]]:
        return store.drafts(WINDOW, imp.id, source, lambda d: d, lambda: False)

    as_read = {k: drafts()[0][k] for k in ("payee", "narration")}
    with monkeypatch.context() as m:
        m.setattr(SessionStore, "_maybe_fold", lambda *_a: None)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
        imp.ok(edits=[{"draft_id": first, "set": {"payee": "A", "account": FOOD}, "tags": {"add": ["t", "u"]}}])
        imp.ok(scope={"all": True, "set": {"narration": "n"}, "clear": ["account"]})
        imp.ok(edits=[{"draft_id": first, "set": {"payee": "B"}, "tags": {"remove": ["t"]}}])
    kept = drafts()
    folder, view = imp.rig.sessions_dir / imp.id, store.view(WINDOW, imp.id)
    assert isinstance(view, View)
    assert view.folded_through == 0
    folded = store._fold(folder, view, lambda: False, None)  # pyright: ignore[reportPrivateUsage]
    assert folded is not None
    assert folded.folded_through == imp.revision
    assert drafts() == kept
    imp.ok(edits=[{"draft_id": first, "set": {"payee": "C"}}])
    line = drafts()[0]
    assert (line["payee"], line["narration"], line["tags"], line["as_read"]) == ("C", "n", ["u"], as_read)


def test_the_fold_leaves_a_line_with_several_categories_as_it_is() -> None:
    draft = {"other": [{"account": None}, {"account": FOOD}], "status": {"needs": ["category"], "match": None}}
    assert fold_draft(draft, {"account": CARD}) == draft


def _bounded(monkeypatch: pytest.MonkeyPatch, bound: int) -> None:
    bounds = tuple(
        staged.FamilyBound(b.family, b.window, b.per_ai_client, bound) if b.family == "import" else b
        for b in staged.BOUNDS
    )
    monkeypatch.setattr(staged, "BOUNDS", bounds)


@pytest.mark.error_code("IMPORT_TOO_LARGE")
def test_an_edit_past_the_size_limit_changes_nothing_and_speaks_of_no_file(
    imp: Import, monkeypatch: pytest.MonkeyPatch
) -> None:
    size = sum(len(v) for k, v in imp.rig.files().items() if k.endswith(".jsonl"))
    _bounded(monkeypatch, size + 5_000)
    imp.ok(scope={"all": True, "set": {"narration": "n" * 1_000}})
    r = imp.send(edits=[{"draft_id": imp.ids[0], "set": {"narration": "n" * 9_000}}])
    err = body(r)["error"]
    assert (r.status_code, err["code"]) == (409, "IMPORT_TOO_LARGE")
    assert "this file was not added" not in err["message"]
    assert {x["narration"] for x in imp.lines()} == {"n" * 1_000}


def test_a_scope_larger_than_the_limit_is_refused_before_its_edits_are_written_out(
    imp: Import, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A long text over many lines (1 MB over 100,000 lines would be 100 GB) never reaches the store."""
    _bounded(monkeypatch, 20_000)

    class Asked(Exception):
        pass

    def never(*_a: Any, **_k: Any) -> None:
        raise Asked

    monkeypatch.setattr(SessionStore, "stage", never)
    assert imp.refused(scope={"all": True, "set": {"narration": "n" * 7_000}})[0] == "IMPORT_TOO_LARGE"
    # one that may fit is the store's to judge (the stand-in's fault is an internal error at the edge)
    r = imp.send(scope={"all": True, "set": {"narration": "n" * 6_000}})
    assert body(r)["error"]["code"] == "INTERNAL"


def test_a_stop_while_the_lines_are_read_changes_nothing(imp: Import, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.platform.sessions import StoppedRead

    def stopped(*_a: Any, **_k: Any) -> None:
        raise StoppedRead

    monkeypatch.setattr(SessionStore, "drafts", stopped)
    code, details = imp.refused(scope={"all": True, "set": {"flag": "!"}})
    assert (code, details["reason"]) == ("MIRROR_UNAVAILABLE", "busy")
