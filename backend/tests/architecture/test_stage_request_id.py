"""A repeated `request_id` over every registered stage operation (shared-layer §2.8, B-J13; BL-0498 part 1; S0307).

Spec: for each stage of the product's registry, a second call with the same `request_id` answers the first answer
and changes nothing, even when a fresh call would now answer otherwise (S0307 fix round 1, F7: each case changes the
state between the two calls so that a missing repeat lookup fails). A stage added without a case here fails, so each
new stage op brings its own. Every stage carries a `request_id` (owner, 2026-12-12, F9: "Add request_id
(Recommended)"). No app stage has an answer book, and of the workspace's stages only `secrets.set` and `secrets.clear`
are answered outside it (A-email-import B.3 "Departures" (a), T23; shared-layer §2.8 "Named exemptions"; S1506): a
repeat writes the same value again, and keeping the answer would keep a digest of a password.
`tests/secrets/test_secrets_operations.py` holds their repeat.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from app.main import REGISTRY
from app.platform.callers import Caller
from app.platform.sessions import Answered
from app.platform.sessions import Step as SessionCall
from tests.api.support import body, client, create_app
from tests.changes.list_operation_support import CLAUDE, ListRig, cid, listed
from tests.importing.session_support import WINDOW, SessionRig, uid
from tests.transactions.draft_support import DraftRig, step
from tests.transactions.support import K


@dataclass
class Case:
    post: Callable[[dict[str, Any]], Any]
    payload: dict[str, Any]
    between: Callable[[], None]
    """Changes the state after the first call so that a fresh call would answer otherwise."""
    effects: Callable[[], Any]
    """What a call changes (the files, the calls the fake was asked): the same before and after the repeat."""


def _post(container: Any, name: str) -> Callable[[dict[str, Any]], Any]:
    def post(payload: dict[str, Any]) -> Any:
        app = create_app(lambda: container)
        return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/{name}", json=payload)

    return post


def _discard(tmp: Path) -> Case:
    rig = SessionRig(tmp)
    # a fresh discard of a session that is gone answers SESSION_UNKNOWN; the repeat answers the first `{}`
    session_id = rig.session(WINDOW)
    return Case(_post(rig.container, "import.sessions.discard"), {"session_id": session_id}, lambda: None, rig.files)


def _set_aside(tmp: Path) -> Case:
    rig = ListRig(tmp)
    rig.applies.set_aside_answer = 2

    def between() -> None:  # nothing is damaged now: a fresh call would move none
        rig.applies.set_aside_answer = 0

    return Case(
        _post(rig.container, "changes.set_aside_damaged"), {}, between, lambda: list(rig.applies.set_aside_asked)
    )


def _mark_reviewed(tmp: Path) -> Case:
    rig = ListRig(tmp)
    rig.applies.rows = tuple(listed(n, pre=n - 1, post=n, applier=CLAUDE) for n in (1, 2))  # an agent's: not reviewed
    rig.applies.refuse_marks = frozenset({cid(2)})

    def between() -> None:  # the mark could be written now: a fresh call would answer not_marked 0
        rig.applies.refuse_marks = frozenset()

    return Case(
        _post(rig.container, "changes.mark_reviewed"),
        {"change_ids": [cid(2)]},
        between,
        lambda: list(rig.applies.marks_asked),
    )


def _parse_file(tmp: Path) -> Case:
    from tests.importing.parse_file_support import ACCOUNTS, LEDGER, LINES, META, ofx

    rig = SessionRig(tmp, LEDGER, ACCOUNTS, META)
    path = tmp / "march.ofx"
    path.write_bytes(ofx(*LINES))

    def between() -> None:  # the file is gone: a fresh call answers FILE_UNREADABLE
        path.unlink()

    return Case(_post(rig.container, "import.parse_file"), {"file": {"path": str(path)}}, between, rig.files)


def _update(tmp: Path) -> Case:
    from tests.importing.parse_file_support import ACCOUNTS, LEDGER, LINES, META, ofx

    rig = SessionRig(tmp, LEDGER, ACCOUNTS, META)
    path = tmp / "march.ofx"
    path.write_bytes(ofx(*LINES))
    session_id = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": str(path)}})["session_id"]
    # a fresh call at the revision the first one raised answers SESSION_STALE; the repeat answers the first (S1516)
    payload = {"session_id": session_id, "expected_revision": 1, "scope": {"all": True, "set": {"flag": "!"}}}
    return Case(_post(rig.container, "import.drafts.update"), payload, lambda: None, rig.files)


def _add_blank(tmp: Path) -> Case:
    rig = SessionRig(tmp)
    # a fresh call answers IMPORT_SESSIONS_FULL (the window holds one import); the repeat answers the first line
    return Case(_post(rig.container, "import.add_blank"), {"date": "2026-03-04"}, lambda: None, rig.files)


def _stage_rows(tmp: Path) -> Case:
    from tests.importing.parse_file_support import ACCOUNTS, LEDGER, META
    from tests.importing.stage_rows_support import Rows, row

    rig = SessionRig(tmp, LEDGER, ACCOUNTS, META)
    sent = Rows(rig)
    sent.ok([row("2026-03-04", "1.00")])
    # a fresh call at the revision the first one raised answers SESSION_STALE; the repeat answers the first
    payload = {k: v for k, v in sent.payload([row("2026-03-05", "2.00")]).items() if k != "request_id"}
    return Case(_post(rig.container, "import.stage_rows"), payload, lambda: None, rig.files)


def _draft_stage(tmp: Path) -> Case:
    rig = DraftRig(tmp)
    # a fresh create would answer DRAFTS_FULL (the window holds one draft); the repeat answers the first draft (S1012)
    return Case(_post(rig.container, "transactions.drafts.stage"), {"append": [step()]}, lambda: None, rig.files)


def _draft_discard(tmp: Path) -> Case:
    rig = DraftRig(tmp)
    # a fresh discard of the discarded draft answers DRAFT_UNKNOWN; the repeat answers the first `{}` (S1012)
    draft_id = rig.staged(append=[step()])["draft_id"]
    return Case(_post(rig.container, "transactions.drafts.discard"), {"draft_id": draft_id}, lambda: None, rig.files)


class _FreePlans:
    """This run's plan store as the settle asks it: the draft's plan was let go unconfirmed (proved never saved)."""

    def release_plan(self, _key: str, _plan_id: str) -> str:
        return "free"


def _draft_settle(tmp: Path) -> Case:
    rig = DraftRig(tmp)
    # a proposed draft whose plan this run proves never saved (S1066): the first settle opens it again; a fresh settle
    # of the open draft answers `none`, the repeat the first's `not_saved` (an open draft's settle writes nothing,
    # round 1 V9, so only a proposed one makes this case)
    draft_id = rig.staged(append=[step()])["draft_id"]
    call = SessionCall("proposed", lambda v: {"revision": v.revision}, plan_id="plan-s", body="propose:plan-s")
    assert isinstance(rig.store.stage(Caller("window"), draft_id, uid(), call, 1), Answered)
    ws = rig.container.containers[K]
    object.__setattr__(ws, "applies", _FreePlans())
    return Case(_post(rig.container, "transactions.drafts.settle"), {"draft_id": draft_id}, lambda: None, rig.files)


CASES: dict[str, Callable[[Path], Case]] = {
    "import.add_blank": _add_blank,  # S1526
    "import.drafts.update": _update,  # S1516
    "import.parse_file": _parse_file,  # S1500
    "import.sessions.discard": _discard,
    "import.stage_rows": _stage_rows,  # S1518
    "changes.set_aside_damaged": _set_aside,
    "changes.mark_reviewed": _mark_reviewed,
    "transactions.drafts.stage": _draft_stage,
    "transactions.drafts.discard": _draft_discard,
    "transactions.drafts.settle": _draft_settle,
}
"""Each stage's case on a fresh rig: its payload but the `request_id`."""

STAGES = [op.name for op in REGISTRY.ops if op.kind == "stage" and op.scope != "app" and op.answer_book]
"""Every workspace stage in the answer book, which is the open workspace's (`app.workspaces.answers`). An app stage has
none yet (S1038; L-workspaces WS1 builds it) and a window-only stage may be declared outside it (S1506, below), so
their repeats run again: `test_an_app_stage_says_a_repeat_runs_again`."""
OUTSIDE_THE_BOOK = [
    "ai.provider.header.clear",  # S1508: the window's app stages (no workspace's book; a repeat runs again)
    "ai.provider.header.set",
    "ai.provider.key.clear",
    "ai.provider.key.set",
    "ai.provider.set",
    "ai.provider.test",
    "secrets.clear",
    "secrets.set",
]
"""The named exemptions (shared-layer §2.8): exactly these stages keep no answer (`answer_book=False`)."""
LISTED = [
    "changes.mark_reviewed",
    "changes.set_aside_damaged",
    "import.add_blank",
    "import.drafts.update",
    "import.parse_file",
    "import.sessions.discard",
    "import.stage_rows",
    "transactions.drafts.discard",
    "transactions.drafts.settle",
    "transactions.drafts.stage",
]


def test_every_stage_has_a_case() -> None:
    assert sorted(STAGES) == sorted(CASES)
    assert sorted(STAGES) == LISTED


def test_only_the_named_stages_are_outside_the_answer_book() -> None:
    outside = sorted(op.name for op in REGISTRY.ops if not op.answer_book)
    assert outside == OUTSIDE_THE_BOOK
    assert all(REGISTRY.get(name).kind == "stage" and not REGISTRY.get(name).agents for name in outside)


@pytest.mark.parametrize(
    "name",
    [
        "changes.mark_reviewed",
        "changes.set_aside_damaged",
        "import.drafts.update",
        "import.parse_file",
        "import.sessions.discard",
        "import.stage_rows",
        "transactions.drafts.discard",
        "transactions.drafts.settle",
        "transactions.drafts.stage",
    ],
)
def test_a_repeated_request_id_answers_the_first_answer_and_changes_nothing(name: str, tmp_path: Path) -> None:
    case = CASES[name](tmp_path)
    payload = {"request_id": uid(), **case.payload}
    first = case.post(payload)
    assert first.status_code == 200, first.text
    case.between()
    after_first = case.effects()
    second = case.post(payload)
    assert second.status_code == 200, second.text
    assert body(second)["data"] == body(first)["data"]
    assert case.effects() == after_first
    fresh = case.post({**payload, "request_id": uid()})  # the case's own check: a fresh call answers otherwise
    assert fresh.status_code != 200 or body(fresh)["data"] != body(first)["data"]


def test_an_app_stage_says_a_repeat_runs_again() -> None:
    """S1038: the app's stages (the AI apps' switch and keys, S1508's AI provider) are outside any answer book; their
    `request_id` tells a caller so, and none declares `REQUEST_ID_REUSED`, which only the book raises."""
    app_stages = [op for op in REGISTRY.ops if op.kind == "stage" and op.scope == "app"]
    assert sorted(op.name for op in app_stages) == [
        "agents.allow",
        "agents.keys.change",
        "agents.keys.create",
        "agents.keys.remove",
        "agents.keys.revoke",
        "ai.provider.header.clear",
        "ai.provider.header.set",
        "ai.provider.key.clear",
        "ai.provider.key.set",
        "ai.provider.set",
        "ai.provider.test",
    ]
    for op in app_stages:
        field = op.input.model_json_schema()["properties"]["request_id"]
        assert "runs again" in field["description"], op.name
        assert "REQUEST_ID_REUSED" not in op.errors, op.name
