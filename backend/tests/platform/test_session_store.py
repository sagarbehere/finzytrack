"""The one session store (`app.platform.sessions`; A-import B.2 "The session", "One store, two families", JB-3, JB-20;
B.3 "Session store"; B.4 "Session store"; shared-layer §2.8; S0307).

Spec: a session lives on disk and is read per call; a repeated `request_id` answers the first answer and changes
nothing; the revision rises by one per applied call and an older `expected_revision` is refused; only the owner stages
into it, another caller's id is unknown; the window reads an AI caller's sessions and may discard any of them, unless
it is held, never edit one (no take-over: owner, 2026-12-12); the count bound refuses, never evicts; a torn last line
is dropped whole; a crash after the commit point is repaired by the next call; the fold keeps every edit; a stop
writes nothing; a damaged session is refused whole; nothing is deleted by age.
"""

from __future__ import annotations

import errno
import json
import uuid
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.importing.core.session import CHART, set_fields
from app.importing.session_family import FAMILY
from app.platform.callers import Caller, caller_json
from app.platform.sessions import (
    EDITS,
    SESSION,
    Answered,
    Damaged,
    Family,
    Full,
    NewSource,
    NotNow,
    SessionStore,
    Stale,
    StoppedWrite,
    Unknown,
    Unreadable,
    View,
    draft_target,
    ledger_target,
)
from app.platform.staged import Chart, Row
from tests.platform.steps import Step

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.inv("INV-10")]

WINDOW = Caller("window")
KEY_A = "AbCdEfGh-_1"  # S1006: an AI app is known by its key's id
KEY_B = "ZyXwVuTs012"
AGENT = Caller("agent", "Claude Desktop", "conv-1", KEY_A)
AGENT_OTHER_THREAD = Caller("agent", "Claude Desktop", "conv-2", KEY_A)
OTHER = Caller("agent", "Other Agent", None, KEY_B)
RENAMED = Caller("agent", "Ledger helper", "conv-1", KEY_A)  # AGENT's key, renamed by the user
SAME_NAME = Caller("agent", "Claude Desktop", "conv-1", KEY_B)  # another key that claims AGENT's name
T0 = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


def uid() -> str:
    return str(uuid.uuid4())


class Clock:
    def __init__(self) -> None:
        self.at = T0

    def now(self) -> datetime:
        return self.at


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path, clock: Clock) -> SessionStore:
    return SessionStore(tmp_path / "local" / "k", FAMILY, clock.now)


def root(tmp_path: Path) -> Path:
    return tmp_path / "local" / "k" / "import-sessions"


def echo(v: View) -> dict[str, Any]:
    return {"revision": v.revision, "state": v.state}


def drafts(n: int, start: int = 0) -> Iterator[dict[str, Any]]:
    for i in range(start, start + n):
        yield {"draft_id": f"d{i}", "payee": f"Payee {i}", "amount": "1.00"}


def source(n: int = 3) -> tuple[str, NewSource]:
    """Its last draft is padded so that the drafts are about 650 bytes: with the create's line (about 300) and an
    edit's (about 240) counted whole (S1515), the first edit does not fold and the second does."""
    sid = uid()
    made = [*drafts(n)]
    if 0 < n < 11:
        made[-1]["memo"] = "m" * (590 - 52 * (n - 1))
    return sid, NewSource(sid, {"path_name": "statement.csv"}, made)


def created(store: SessionStore, owner: Caller = WINDOW, n: int = 3) -> tuple[str, str]:
    """A session with one source of `n` drafts: (session id, source id)."""
    session_id, (source_id, src) = uid(), source(n)
    out = store.create(owner, session_id, uid(), Step("source_added", echo, source=src))
    assert isinstance(out, Answered), out
    return session_id, source_id


def edit_with(store: SessionStore, session_id: str, rid: str, owner: Caller = WINDOW) -> Any:
    """An edit of `d0` under the request id `rid`."""
    return store.stage(owner, session_id, rid, Step("edited", echo, edits=((draft_target("d0"), set_fields({})),)))


def edit(store: SessionStore, session_id: str, draft: str, owner: Caller = WINDOW, **fields: Any) -> Any:
    return store.stage(
        owner, session_id, uid(), Step("edited", echo, edits=((draft_target(draft), set_fields(fields)),))
    )


# -- one session on disk, read per call -----------------------------------------------------------------------------


def test_a_session_is_made_whole_with_its_first_call_and_read_back_by_a_new_store(
    store: SessionStore, tmp_path: Path, clock: Clock
) -> None:
    session_id, source_id = created(store, n=3)
    again = SessionStore(tmp_path / "local" / "k", FAMILY, clock.now)  # a restart: nothing kept in memory
    v = again.view(WINDOW, session_id)
    assert isinstance(v, View)
    assert (v.state, v.revision, v.owner, len(v.sources), v.sources[0].drafts) == ("reviewing", 1, WINDOW, 1, 3)
    assert [d["draft_id"] for d in again.page(WINDOW, session_id, source_id, 0, 10)] == ["d0", "d1", "d2"]
    assert not [p for p in root(tmp_path).iterdir() if p.name.startswith(".")]  # no temporary left


def test_an_edit_appends_one_line_and_never_rewrites_the_drafts(store: SessionStore, tmp_path: Path) -> None:
    session_id, source_id = created(store)
    folder = root(tmp_path) / session_id
    drafts_file = next(folder.glob("drafts-*.jsonl"))
    before = drafts_file.read_bytes()
    out = edit(store, session_id, "d1", payee="Grocer")
    assert isinstance(out, Answered)
    assert out.answer == {"revision": 2, "state": "reviewing"}
    assert drafts_file.read_bytes() == before
    assert len((folder / EDITS).read_bytes().splitlines()) == 2
    page = store.page(WINDOW, session_id, source_id, 0, 3)
    assert [d["payee"] for d in page] == ["Payee 0", "Grocer", "Payee 2"]


def test_edits_fold_in_revision_order_and_a_page_is_read_from_its_offset(store: SessionStore) -> None:
    session_id, source_id = created(store, n=50)
    edit(store, session_id, "d30", payee="First")
    edit(store, session_id, "d30", payee="Second", narration="kept")
    page = store.page(WINDOW, session_id, source_id, 29, 3)
    assert [d["draft_id"] for d in page] == ["d29", "d30", "d31"]
    assert (page[1]["payee"], page[1]["narration"]) == ("Second", "kept")
    assert store.page(WINDOW, session_id, source_id, 49, 5) == [
        {"draft_id": "d49", "payee": "Payee 49", "amount": "1.00"}
    ]
    assert store.page(WINDOW, session_id, source_id, 50, 5) == []


def test_an_edit_never_changes_a_drafts_own_id(store: SessionStore) -> None:
    session_id, source_id = created(store, n=1)
    edit(store, session_id, "d0", draft_id="d9", payee="P")
    assert store.page(WINDOW, session_id, source_id, 0, 1)[0]["draft_id"] == "d0"


# -- request_id, revision --------------------------------------------------------------------------------------------


def test_a_repeated_request_id_answers_the_first_answer_and_changes_nothing(
    store: SessionStore, tmp_path: Path
) -> None:
    session_id, source_id = created(store)
    rid = uid()
    step = Step("edited", echo, edits=((draft_target("d0"), set_fields({"payee": "Once"})),))
    first = store.stage(WINDOW, session_id, rid, step)
    lines = (root(tmp_path) / session_id / EDITS).read_bytes()
    again = store.stage(
        WINDOW, session_id, rid, Step("edited", echo, edits=((draft_target("d0"), {"set": {"payee": "Twice"}}),))
    )
    assert isinstance(first, Answered)
    assert isinstance(again, Answered)
    assert (again.answer, again.repeated) == (first.answer, True)
    assert (root(tmp_path) / session_id / EDITS).read_bytes() == lines
    assert store.page(WINDOW, session_id, source_id, 0, 1)[0]["payee"] == "Once"


def test_a_repeat_is_answered_before_the_revision_check(store: SessionStore) -> None:
    """A retry after a lost answer names the revision it read before its first try: it is answered, never stale."""
    session_id, _ = created(store)
    rid = uid()
    step = Step("edited", echo, edits=((draft_target("d0"), set_fields({"payee": "A"})),))
    assert isinstance(store.stage(WINDOW, session_id, rid, step, expected_revision=1), Answered)
    again = store.stage(WINDOW, session_id, rid, step, expected_revision=1)
    assert isinstance(again, Answered)
    assert again.repeated


def test_a_stale_expected_revision_is_refused_with_the_revision_now(store: SessionStore) -> None:
    session_id, source_id = created(store)
    edit(store, session_id, "d0", payee="A")
    step = Step("edited", echo, edits=((draft_target("d0"), set_fields({"payee": "B"})),))
    assert store.stage(WINDOW, session_id, uid(), step, expected_revision=1) == Stale(2)
    assert store.page(WINDOW, session_id, source_id, 0, 1)[0]["payee"] == "A"
    ok = store.stage(WINDOW, session_id, uid(), step, expected_revision=2)
    assert isinstance(ok, Answered)
    assert ok.view is not None
    assert ok.view.revision == 3


def test_a_repeated_create_answers_the_session_it_made(store: SessionStore, tmp_path: Path) -> None:
    rid, (_, src) = uid(), source()
    first = store.create(AGENT, uid(), rid, Step("source_added", echo, source=src))
    again = store.create(AGENT, uid(), rid, Step("source_added", echo, source=source()[1]))
    assert isinstance(first, Answered)
    assert isinstance(again, Answered)
    assert again.repeated
    assert len([p for p in root(tmp_path).iterdir() if not p.name.startswith(".")]) == 1


# -- one writer ------------------------------------------------------------------------------------------------------


def test_another_callers_session_is_unknown_to_it_and_unchanged(store: SessionStore, tmp_path: Path) -> None:
    session_id, _ = created(store, owner=AGENT)
    lines = (root(tmp_path) / session_id / EDITS).read_bytes()
    for caller in (OTHER, AGENT_OTHER_THREAD, WINDOW):
        assert edit(store, session_id, "d0", owner=caller, payee="X") == Unknown()
    assert store.view(OTHER, session_id) == Unknown()
    assert store.views(OTHER) == []
    assert (root(tmp_path) / session_id / EDITS).read_bytes() == lines


def test_a_session_is_its_keys_whatever_the_keys_name(store: SessionStore, tmp_path: Path) -> None:
    """S1006 (K1c, T4's rename test for the session owner): the key renamed still owns, reads and repeats in its
    session; another key under the same name is another caller (`Unknown`, nothing changed). Must not pass: owners
    compared by name."""
    session_id, _ = created(store, owner=AGENT)
    lines = (root(tmp_path) / session_id / EDITS).read_bytes()
    assert edit(store, session_id, "d0", owner=SAME_NAME, payee="X") == Unknown()
    assert store.view(SAME_NAME, session_id) == Unknown()
    assert store.views(SAME_NAME) == []
    assert (root(tmp_path) / session_id / EDITS).read_bytes() == lines
    assert isinstance(edit(store, session_id, "d0", owner=RENAMED, payee="Y"), Answered)
    assert isinstance(store.view(RENAMED, session_id), View)
    assert [v.session_id for v in store.views(RENAMED) if isinstance(v, View)] == [session_id]
    rid = uid()
    assert isinstance(edit_with(store, session_id, rid, owner=AGENT), Answered)
    again = edit_with(store, session_id, rid, owner=RENAMED)
    assert isinstance(again, Answered)
    assert again.repeated


@pytest.mark.parametrize("folder_kept", [False, True], ids=["folder gone, the ended file", "folder kept"])
def test_a_renamed_keys_repeat_of_the_call_that_ended_its_session_answers_it(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder_kept: bool
) -> None:
    """S1006 verifier V1-F4 (T4's rename test at `_after_end`): the key discards its own session, is renamed, and
    retries the discard with the same request id: the first answer, repeated (from the ended file, or from the last
    line while the folder's removal failed). Another key under the same name is told `Unknown`. Must not pass: the
    ender compared by `==` (the retry answered `Unknown`)."""
    from app.platform import sessions

    if folder_kept:

        def fails(parent: Path, name: str) -> None:
            raise OSError(errno.EIO, "remove")

        monkeypatch.setattr(sessions.files, "retire_folder", fails)
    session_id, _ = created(store, owner=AGENT)
    rid = uid()
    first = store.discard(AGENT, session_id, rid, Step("discarded", echo))
    assert isinstance(first, Answered)
    assert (root(tmp_path) / session_id).exists() is folder_kept
    again = store.discard(RENAMED, session_id, rid, Step("discarded", echo))
    assert isinstance(again, Answered)
    assert (again.answer, again.repeated) == (first.answer, True)
    assert store.discard(SAME_NAME, session_id, rid, Step("discarded", echo)) == Unknown()


def test_a_renamed_keys_own_stage_is_recorded_as_its_own(store: SessionStore, tmp_path: Path) -> None:
    """S1006 verifier V1-F4 (`by`): a stage by the renamed key in its own session writes no `by` (which names the
    window ending another caller's session). Must not pass: `by` written for the owner's own call."""
    session_id, _ = created(store, owner=AGENT)
    assert isinstance(edit(store, session_id, "d0", owner=RENAMED, payee="Y"), Answered)
    lines = [json.loads(line) for line in (root(tmp_path) / session_id / EDITS).read_bytes().splitlines()]
    assert all("by" not in line for line in lines)


def test_a_repeated_create_under_a_new_name_answers_the_session_it_made(store: SessionStore, tmp_path: Path) -> None:
    rid = uid()
    first = store.create(AGENT, uid(), rid, Step("source_added", echo, source=source()[1]))
    again = store.create(RENAMED, uid(), rid, Step("source_added", echo, source=source()[1]))
    assert isinstance(first, Answered)
    assert isinstance(again, Answered)
    assert again.repeated
    theirs = store.create(SAME_NAME, uid(), rid, Step("source_added", echo, source=source()[1]))
    assert isinstance(theirs, Answered)
    assert not theirs.repeated


def _snapshot(tmp_path: Path, session_id: str) -> tuple[Path, dict[str, Any]]:
    path = root(tmp_path) / session_id / SESSION
    return path, json.loads(path.read_bytes())


@pytest.mark.inv("INV-17")
def test_a_session_is_written_in_format_4_with_its_owner_as_the_caller_codec_writes_it(
    store: SessionStore, tmp_path: Path
) -> None:
    """S1035 (BL-1037): the session file's owner is the caller codec's object, the trail's shape (`caller_json`), by a
    format bump (shared-layer §2.8). Must not pass: the format-1 list, or format 1 with an object."""
    session_id, _ = created(store, owner=AGENT)
    _, value = _snapshot(tmp_path, session_id)
    assert value["format"] == 4
    assert value["owner"] == caller_json(AGENT)
    assert value["owner"] == {"kind": "agent", "client": "Claude Desktop", "conversation": "conv-1", "key": KEY_A}


KEYLESS = Caller("agent", "Claude Desktop", "conv-1", None)


@pytest.mark.inv("INV-17")
@pytest.mark.parametrize(
    ("written", "owner"),
    [
        pytest.param(["agent", "Claude Desktop", "conv-1"], KEYLESS, id="three items, before keys"),
        pytest.param(["agent", "Claude Desktop", "conv-1", KEY_A], AGENT, id="four items, S1006"),
        pytest.param(["window", None, None], WINDOW, id="the window, three items"),
        pytest.param(["window", None, None, None], WINDOW, id="the window, four items"),
    ],
)
def test_a_format_1_session_still_reads_and_its_next_call_writes_it_as_format_4(
    store: SessionStore, tmp_path: Path, written: list[Any], owner: Caller
) -> None:
    """INV-21 as S1006 asked it, and shared-layer §2.8: a session written before this build (format 1, its owner a list
    of three items before keys or four since S1006) still reads, never damaged and never another caller's; its next
    call replaces the snapshot, as every call does, in format 4. Must not pass: format 1 read as damage, or an old owner
    read as another caller."""
    session_id, _ = created(store, owner=owner)
    path, value = _snapshot(tmp_path, session_id)
    value["format"], value["owner"] = 1, written
    path.write_bytes(json.dumps(value).encode())
    seen = store.view(WINDOW, session_id)
    assert isinstance(seen, View)
    assert seen.owner == owner
    if owner is KEYLESS:
        assert store.view(AGENT, session_id) == Unknown()  # no app with a key owns a session written before keys
    assert isinstance(edit(store, session_id, "d0", owner=owner, payee="Y"), Answered)
    _, value = _snapshot(tmp_path, session_id)
    assert (value["format"], value["owner"]) == (4, caller_json(owner))


@pytest.mark.inv("INV-17")
@pytest.mark.parametrize(
    ("fmt", "owner"),
    [
        pytest.param(1, ["agent", "A", None, None, None], id="1: five items"),
        pytest.param(1, ["agent", "A", None, 7], id="1: a number for the key"),
        pytest.param(1, ["window", None, None, KEY_A], id="1: a window with a key"),
        pytest.param(1, ["agent", "A", None, "not a key id"], id="1: a key of another shape"),
        pytest.param(1, ["robot", None, None], id="1: an unknown kind"),
        pytest.param(1, ["agent", 7, None], id="1: a number for the name"),
        pytest.param(1, caller_json(AGENT), id="1: the codec's object"),
        pytest.param(2, ["agent", "Claude Desktop", "conv-1", KEY_A], id="2: format 1's list"),
        pytest.param(2, {**caller_json(AGENT), "extra": 1}, id="2: an extra member"),
        pytest.param(2, {"kind": "agent", "client": "A", "conversation": None}, id="2: no key member"),
        pytest.param(2, {**caller_json(AGENT), "client": "\ud800"}, id="2: a lone surrogate in the name"),
        pytest.param(2, {**caller_json(WINDOW), "key": KEY_A}, id="2: a window with a key"),
        pytest.param(2, None, id="2: no owner"),
        pytest.param(True, caller_json(AGENT), id="true for the format"),
        pytest.param(True, ["agent", "Claude Desktop", "conv-1", KEY_A], id="true for the format, a list"),
        pytest.param(0, caller_json(AGENT), id="format 0"),
        pytest.param("2", caller_json(AGENT), id="a text for the format"),
        pytest.param(2.0, caller_json(AGENT), id="a fraction for the format"),
        pytest.param(1.0, ["agent", "Claude Desktop", "conv-1", KEY_A], id="a fraction for format 1"),
    ],
)
def test_an_owner_or_a_format_of_another_shape_is_damaged(
    store: SessionStore, tmp_path: Path, fmt: object, owner: object
) -> None:
    """INV-22: a snapshot is read by its format, each format's owner by its own shape (1: a list; 2: the codec's
    object), anything else is damage (the window is told, an AI caller sees nothing). Must not pass: any of these read
    as a session."""
    session_id, _ = created(store, owner=AGENT)
    path, value = _snapshot(tmp_path, session_id)
    value["format"], value["owner"] = fmt, owner
    path.write_bytes(json.dumps(value).encode())
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)
    assert store.view(AGENT, session_id) == Unknown()
    assert store.views(WINDOW) == [Damaged(session_id)]


def test_s1513_a_format_1_session_answers_its_repeat_its_count_and_its_drafts(
    store: SessionStore, tmp_path: Path
) -> None:
    """Import's reads before a call works (`earlier`, `full`, S1500) and its whole read (`drafts`, S1510) on a session
    format 1 wrote (S1035's codec came by the merge S1513): its owner is found, its request answered, its count kept
    and its drafts read. Must not pass: a repeat after the update makes a second import."""
    session_id, request_id, (source_id, src) = uid(), uid(), source(3)
    step = Step("source_added", echo, source=src)
    assert isinstance(store.create(WINDOW, session_id, request_id, step), Answered)
    path, value = _snapshot(tmp_path, session_id)
    value["format"], value["owner"] = 1, ["window", None, None, None]
    path.write_bytes(json.dumps(value).encode())
    for named in (None, session_id):
        found = store.earlier(WINDOW, named, request_id, step.body)
        assert isinstance(found, Answered)
        assert found.view is not None
        assert (found.view.session_id, found.repeated) == (session_id, True)
    assert store.earlier(AGENT, None, request_id, step.body) is None
    assert isinstance(store.full(WINDOW), Full)  # the window's bound is one
    assert store.full(AGENT) is None
    ids = store.drafts(WINDOW, session_id, [source_id], lambda d: d["draft_id"], lambda: False)
    assert ids == ["d0", "d1", "d2"]


@pytest.mark.inv("INV-17")
def test_s1513_a_later_builds_session_answers_no_repeat_takes_no_place_and_shows_no_draft(
    store: SessionStore, tmp_path: Path
) -> None:
    """The same three reads on a session a later build wrote (shared-layer §2.8): not there for this build, so none
    raises and none tells anything of it."""
    session_id, request_id, (source_id, src) = uid(), uid(), source(3)
    step = Step("source_added", echo, source=src)
    assert isinstance(store.create(WINDOW, session_id, request_id, step), Answered)
    _as_newer(tmp_path, session_id)
    before = _files(root(tmp_path) / session_id)
    assert store.earlier(WINDOW, None, request_id, step.body) is None
    assert store.earlier(WINDOW, session_id, request_id, step.body) is None
    assert store.full(WINDOW) is None
    assert store.drafts(WINDOW, session_id, [source_id], lambda d: d["draft_id"], lambda: False) == []
    assert _files(root(tmp_path) / session_id) == before


def _as_newer(tmp_path: Path, session_id: str, **change: Any) -> None:
    """The session as a later build might write it: a higher format, an owner and a member this build cannot read."""
    path, value = _snapshot(tmp_path, session_id)
    value.update({"format": 5, "owner": {"who": "a later build's owner"}, "later": [1, 2]}, **change)
    path.write_bytes(json.dumps(value).encode())


def _files(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


@pytest.mark.inv("INV-17")
def test_a_session_a_later_build_wrote_is_left_alone_and_never_called_damaged(
    store: SessionStore, tmp_path: Path
) -> None:
    """Shared-layer §2.8 (S1006 RT-3's rule, as the trail's record, INV-17): a session in a format above this build's,
    with its envelope (its `id` and `family`), reads as not there: listed to nobody, never `Damaged` (which the window
    may remove), every call on it `Unknown`, and its files never changed by a create, a stage, a discard, a removal
    of damage or a read. Must not pass: told damaged, removed, or any byte of it changed."""
    mine, _ = created(store, owner=WINDOW)
    theirs, source_id = created(store, owner=AGENT)
    _as_newer(tmp_path, theirs)
    folder = root(tmp_path) / theirs
    before = _files(folder)
    assert [v.session_id for v in store.views(WINDOW)] == [mine]
    assert store.views(AGENT) == []
    assert store.view(WINDOW, theirs) == Unknown()
    assert store.view(AGENT, theirs) == Unknown()
    assert store.page(WINDOW, theirs, source_id, 0, 3) == []
    assert store.edits(AGENT, theirs) == Unknown()
    assert store.last_edits(AGENT, theirs) == Unknown()
    assert store.remove_damaged(WINDOW, theirs) is False
    assert edit(store, theirs, "d0", owner=AGENT, payee="X") == Unknown()
    assert store.discard(WINDOW, theirs, uid(), Step("discarded", echo)) == Unknown()
    assert store.discard(AGENT, theirs, uid(), Step("discarded", echo)) == Unknown()
    assert isinstance(store.create(AGENT, uid(), uid(), Step("source_added", echo, source=source()[1])), Answered)
    assert _files(folder) == before


@pytest.mark.inv("INV-17")
@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"id": "0b7e6c1a-0000-4000-8000-000000000000"}, id="another id"),
        pytest.param({"family": "transactions-draft"}, id="another family"),
        pytest.param({"format": 5.0}, id="a fraction for the format"),
        pytest.param({"format": -5}, id="a negative format"),
    ],
)
def test_a_later_format_without_its_envelope_is_damaged(
    store: SessionStore, tmp_path: Path, change: dict[str, Any]
) -> None:
    """Only a snapshot that holds the envelope every format keeps (an integer format, the folder's id and the store's
    family) is a later build's; any other is damage, as the trail's rule (S0256). Must not pass: read as newer."""
    session_id, _ = created(store, owner=AGENT)
    _as_newer(tmp_path, session_id, **change)
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)


@pytest.mark.inv("INV-17")
def test_a_format_1_ending_record_still_answers_the_repeat_of_the_call_that_ended_it(
    store: SessionStore, tmp_path: Path
) -> None:
    """An ended session's kept answer (`.ended/<id>.json`) carries no format: written by format 1 (a list owner) it is
    still read, by its shape. Must not pass: the old record unread (the retry told `Unknown`)."""
    session_id, _ = created(store, owner=AGENT)
    rid = uid()
    first = store.discard(AGENT, session_id, rid, Step("discarded", echo))
    assert isinstance(first, Answered)
    ended = root(tmp_path) / ".ended" / f"{session_id}.json"
    value = json.loads(ended.read_bytes())
    assert value["owner"] == caller_json(AGENT)
    value["owner"] = ["agent", "Claude Desktop", "conv-1", KEY_A]
    ended.write_bytes(json.dumps(value).encode())
    again = store.discard(RENAMED, session_id, rid, Step("discarded", echo))
    assert isinstance(again, Answered)
    assert (again.answer, again.repeated) == (first.answer, True)
    assert store.discard(SAME_NAME, session_id, rid, Step("discarded", echo)) == Unknown()


@pytest.mark.inv("INV-17")
def test_a_format_1_by_still_names_the_window_that_ended_the_session(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A line's `by` (the window ending another caller's session) carries no format: written by format 1 (a list) it is
    still read, by its shape, while the ended folder's removal has not finished. Must not pass: the old line read as
    damage, or its ender as the owner."""
    from app.platform import sessions

    def fails(parent: Path, name: str) -> None:
        raise OSError(errno.EIO, "remove")

    monkeypatch.setattr(sessions.files, "retire_folder", fails)
    session_id, _ = created(store, owner=AGENT)
    rid = uid()
    first = store.discard(WINDOW, session_id, rid, Step("discarded", echo))
    assert isinstance(first, Answered)
    edits = root(tmp_path) / session_id / EDITS
    lines = [json.loads(line) for line in edits.read_bytes().splitlines()]
    assert lines[-1]["by"] == caller_json(WINDOW)
    lines[-1]["by"] = ["window", None, None, None]
    edits.write_bytes(b"".join(json.dumps(line).encode() + b"\n" for line in lines))
    again = store.discard(WINDOW, session_id, rid, Step("discarded", echo))
    assert isinstance(again, Answered)
    assert (again.answer, again.repeated) == (first.answer, True)
    assert store.discard(AGENT, session_id, rid, Step("discarded", echo)) == Unknown()


def test_the_window_reads_an_agents_session_but_an_agent_never_reads_the_windows(store: SessionStore) -> None:
    mine, _ = created(store, owner=WINDOW)
    theirs, _ = created(store, owner=AGENT)
    assert {v.session_id for v in store.views(WINDOW) if isinstance(v, View)} == {mine, theirs}
    assert [v.session_id for v in store.views(AGENT) if isinstance(v, View)] == [theirs]
    assert store.view(AGENT, mine) == Unknown()


def test_the_assistant_reads_only_its_own_session_and_the_window_reads_the_assistants(store: SessionStore) -> None:
    """S1048 (BL-1138; the mutant `assistant-sees-sessions`): the built-in assistant is an AI caller (`is_ai_caller`),
    so like an AI app it never reads another caller's session, an AI app's or another chat's; the window reads its."""
    chat = Caller("assistant", None, "chat-1")
    agents, _ = created(store, owner=AGENT)
    other_chat, _ = created(store, owner=Caller("assistant", None, "chat-2"))
    its, _ = created(store, owner=chat)
    assert [v.session_id for v in store.views(chat) if isinstance(v, View)] == [its]
    assert store.view(chat, agents) == Unknown()
    assert store.view(chat, other_chat) == Unknown()
    assert its in {v.session_id for v in store.views(WINDOW) if isinstance(v, View)}


def test_s1048_the_assistant_never_discards_another_callers_session(store: SessionStore, tmp_path: Path) -> None:
    """S1048 (BL-1138; verifier F3, mutant M18): only the window discards another caller's session; the built-in
    assistant, an AI caller (`is_ai_caller`), discards only its own, as an AI app does."""
    chat = Caller("assistant", None, "chat-1")
    agents, _ = created(store, owner=AGENT)
    its, _ = created(store, owner=chat)
    assert store.discard(chat, agents, uid(), Step("discarded", echo)) == Unknown()
    assert (root(tmp_path) / agents).exists()
    assert isinstance(store.discard(chat, its, uid(), Step("discarded", echo)), Answered)


def test_the_window_discards_an_agents_session_and_the_agents_next_call_is_unknown(
    store: SessionStore, tmp_path: Path
) -> None:
    """Owner, 2026-12-12: the user may trash any in-progress session of the workspace, an AI's included, even while it
    works; the AI's next call fails (`Unknown`), so it tells the user to start again. Its repeat of an earlier call is
    `Unknown` too: only the call that ended a session keeps its answer, and that call was the window's."""
    session_id, _ = created(store, owner=AGENT)
    earlier = uid()
    assert isinstance(edit_with(store, session_id, earlier, owner=AGENT), Answered)
    rid = uid()
    first = store.discard(WINDOW, session_id, rid, Step("discarded", echo))
    assert isinstance(first, Answered)
    assert not (root(tmp_path) / session_id).exists()
    assert edit(store, session_id, "d0", owner=AGENT, payee="late") == Unknown()
    assert edit_with(store, session_id, earlier, owner=AGENT) == Unknown()
    assert store.discard(AGENT, session_id, uid(), Step("discarded", echo)) == Unknown()
    again = store.discard(WINDOW, session_id, rid, Step("discarded", echo))
    assert isinstance(again, Answered)
    assert (again.answer, again.repeated) == (first.answer, True)
    assert store.views(WINDOW) == []


def test_only_the_window_discards_another_callers_session(store: SessionStore, tmp_path: Path) -> None:
    """An AI caller discards only its own; another's id is unknown to it, and nothing changes (F5)."""
    mine, _ = created(store, owner=WINDOW)
    theirs, _ = created(store, owner=OTHER)
    before = {p: p.read_bytes() for p in root(tmp_path).rglob("*") if p.is_file()}
    for session_id in (mine, theirs):
        assert store.discard(AGENT, session_id, uid(), Step("discarded", echo)) == Unknown()
    assert {p: p.read_bytes() for p in root(tmp_path).rglob("*") if p.is_file()} == before
    assert isinstance(store.discard(OTHER, theirs, uid(), Step("discarded", echo)), Answered)


def test_the_windows_discard_of_another_callers_session_only_ever_ends_it(store: SessionStore) -> None:
    """A call through `discard` that would not end the session, or that carries edits, is a bug of ours (`BadCall`)."""
    from app.platform.sessions import BadCall

    session_id, _ = created(store, owner=AGENT)
    with pytest.raises(BadCall):
        store.discard(WINDOW, session_id, uid(), Step("edited", echo))
    with pytest.raises(BadCall):
        store.discard(WINDOW, session_id, uid(), Step("discarded", echo, edits=((draft_target("d0"), {}),)))
    v = store.view(AGENT, session_id)
    assert isinstance(v, View)
    assert v.revision == 1


def test_the_window_discards_but_never_edits_an_agents_session(store: SessionStore) -> None:
    session_id, _ = created(store, owner=AGENT)
    assert edit(store, session_id, "d0", owner=WINDOW, payee="X") == Unknown()


def test_a_held_session_is_not_discarded_by_the_window_either(store: SessionStore) -> None:
    """A held session's save has no known outcome: discarding it would lose the link to that outcome."""
    session_id, _ = created(store, owner=AGENT)
    for event in ("proposed", "outcome_unknown"):
        assert isinstance(store.stage(AGENT, session_id, uid(), Step(event, echo, plan_id="p1")), Answered)
    assert store.discard(WINDOW, session_id, uid(), Step("discarded", echo)) == NotNow("held", True)


# -- the count bound -------------------------------------------------------------------------------------------------


def test_an_ai_client_holds_at_most_four_and_a_fifth_is_refused_without_evicting(store: SessionStore) -> None:
    ids = [created(store, owner=AGENT if i % 2 else AGENT_OTHER_THREAD)[0] for i in range(4)]  # one client, two threads
    out = store.create(AGENT, uid(), uid(), Step("source_added", echo, source=source()[1]))
    assert out == Full(4)
    assert all(isinstance(store.view(WINDOW, i), View) for i in ids)
    assert isinstance(store.create(OTHER, uid(), uid(), Step("source_added", echo, source=source()[1])), Answered)


def test_the_count_is_the_keys_whatever_its_name(store: SessionStore) -> None:
    """S1006: a renamed key's sessions count as one app's; another key with the same name has its own four."""
    for i in range(4):
        created(store, owner=AGENT if i % 2 else RENAMED)
    assert store.create(AGENT, uid(), uid(), Step("source_added", echo, source=source()[1])) == Full(4)
    assert isinstance(store.create(SAME_NAME, uid(), uid(), Step("source_added", echo, source=source()[1])), Answered)


def test_s1513_full_counts_the_keys_own_sessions_never_another_apps(store: SessionStore) -> None:
    """`full`, asked before a call works, counts as `create` does: by key, whatever the name or the conversation. Must
    not pass: one AI app's four imports refuse another app's first."""
    for i in range(4):
        assert store.full(AGENT) is None
        created(store, owner=(AGENT, RENAMED, AGENT_OTHER_THREAD, AGENT)[i])
    assert store.full(AGENT) == Full(4)
    assert store.full(OTHER) is None
    assert store.full(SAME_NAME) is None
    assert store.full(WINDOW) is None


@pytest.mark.parametrize(
    ("owner", "readers"),
    [
        pytest.param(WINDOW, {"window"}, id="the-windows"),
        pytest.param(AGENT, {"window", "agent"}, id="an-apps"),
    ],
)
def test_s1513_drafts_are_read_by_their_owner_and_an_apps_by_the_window(
    store: SessionStore, owner: Caller, readers: set[str]
) -> None:
    """`drafts` asks who reads, as `view` does: the owner, or the window an AI app's. Must not pass: another caller
    that knows a session's id reads its lines."""
    session_id, source_id = created(store, owner=owner)
    callers = {"window": WINDOW, "agent": AGENT, "other": OTHER, "same-name": SAME_NAME}
    for who, viewer in callers.items():
        got = store.drafts(viewer, session_id, [source_id], lambda d: d["draft_id"], lambda: False)
        assert got == (["d0", "d1", "d2"] if who in readers else []), who


def test_the_window_holds_one_import(store: SessionStore) -> None:
    created(store, owner=WINDOW)
    assert store.create(WINDOW, uid(), uid(), Step("source_added", echo, source=source()[1])) == Full(1)


def test_a_discarded_session_frees_its_place(store: SessionStore, tmp_path: Path) -> None:
    session_id, _ = created(store, owner=WINDOW)
    assert isinstance(store.stage(WINDOW, session_id, uid(), Step("discarded", echo)), Answered)
    assert not (root(tmp_path) / session_id).exists()
    assert isinstance(store.create(WINDOW, uid(), uid(), Step("source_added", echo, source=source()[1])), Answered)


# -- the statechart --------------------------------------------------------------------------------------------------


def test_an_event_the_table_has_no_row_for_is_refused_and_held_is_named(store: SessionStore) -> None:
    session_id, _ = created(store, owner=WINDOW)
    assert store.stage(WINDOW, session_id, uid(), Step("applied", echo)) == NotNow("reviewing", False)
    store.stage(WINDOW, session_id, uid(), Step("proposed", echo, plan_id="p1"))
    store.stage(WINDOW, session_id, uid(), Step("outcome_unknown", echo))
    assert store.stage(WINDOW, session_id, uid(), Step("discarded", echo)) == NotNow("held", True)


def test_jb20_a_plan_gone_returns_a_proposed_session_to_reviewing_without_its_plan(store: SessionStore) -> None:
    session_id, _ = created(store, owner=WINDOW)
    store.stage(WINDOW, session_id, uid(), Step("proposed", echo, plan_id="p1"))
    out = store.stage(WINDOW, session_id, uid(), Step("plan_gone", echo, plan_id=None))
    assert isinstance(out, Answered)
    assert out.view is not None
    assert (out.view.state, out.view.plan_id) == ("reviewing", None)


def test_an_applied_plan_ends_the_session_and_removes_it(store: SessionStore, tmp_path: Path) -> None:
    session_id, _ = created(store, owner=WINDOW)
    store.stage(WINDOW, session_id, uid(), Step("proposed", echo, plan_id="p1"))
    out = store.stage(WINDOW, session_id, uid(), Step("applied", echo))
    assert isinstance(out, Answered)
    assert out.view is not None
    assert out.view.state == "committed"
    assert store.view(WINDOW, session_id) == Unknown()
    assert not (root(tmp_path) / session_id).exists()


def test_nothing_is_deleted_by_age(store: SessionStore, clock: Clock) -> None:
    session_id, _ = created(store, owner=AGENT)
    clock.at = T0 + timedelta(days=4000)
    created(store, owner=OTHER)
    v = store.view(AGENT, session_id)
    assert isinstance(v, View)
    assert v.touched == T0.isoformat()


# -- crashes and damage ----------------------------------------------------------------------------------------------


def test_a_torn_last_line_was_never_applied_and_is_cut_before_the_next_append(
    store: SessionStore, tmp_path: Path
) -> None:
    session_id, source_id = created(store)
    edits = root(tmp_path) / session_id / EDITS
    whole = edits.read_bytes()
    edits.write_bytes(whole + b'{"r":2,"q":"' + uid().encode() + b'","e":"edited","st":"rev')  # a crash mid-write
    v = store.view(WINDOW, session_id)
    assert isinstance(v, View)
    assert v.revision == 1
    out = edit(store, session_id, "d0", payee="after")
    assert isinstance(out, Answered)
    assert out.view is not None
    assert out.view.revision == 2
    assert edits.read_bytes().startswith(whole)
    assert edits.read_bytes().count(b"\n") == 2
    assert store.page(WINDOW, session_id, source_id, 0, 1)[0]["payee"] == "after"


def test_a_crash_after_the_line_before_its_answer_and_snapshot_is_repaired(store: SessionStore, tmp_path: Path) -> None:
    """B.4: a crash between the append and the snapshot; the next read takes the revision from the last whole line,
    and a retry of the crashed call gets its own answer (never applied twice)."""
    session_id, _source_id = created(store)
    folder = root(tmp_path) / session_id
    snapshot = (folder / SESSION).read_bytes()
    rid = uid()
    step = Step("proposed", echo, plan_id="p1")
    assert isinstance(store.stage(WINDOW, session_id, rid, step), Answered)
    (folder / SESSION).write_bytes(snapshot)  # as if the snapshot was never replaced
    (folder / "answers" / f"{rid}.json").unlink()  # nor the answer written
    v = store.view(WINDOW, session_id)
    assert isinstance(v, View)
    assert (v.revision, v.state, v.plan_id) == (2, "proposed", "p1")
    again = store.stage(WINDOW, session_id, rid, step)
    assert isinstance(again, Answered)
    assert again.repeated
    assert again.answer == {"revision": 2, "state": "proposed"}
    assert (folder / EDITS).read_bytes().count(b"\n") == 2


def test_a_damaged_line_inside_the_edits_makes_the_session_unreadable(store: SessionStore, tmp_path: Path) -> None:
    session_id, _ = created(store)
    edit(store, session_id, "d0", payee="A")
    edits = root(tmp_path) / session_id / EDITS
    lines = edits.read_bytes().splitlines(keepends=True)
    edits.write_bytes(lines[0] + b"not json\n" + lines[1])
    snap = json.loads((root(tmp_path) / session_id / SESSION).read_text())
    snap["revision"] = 1
    (root(tmp_path) / session_id / SESSION).write_text(json.dumps(snap))
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)
    with pytest.raises(Unreadable):
        edit(store, session_id, "d0", payee="B")
    assert edit(store, session_id, "d0", owner=AGENT, payee="B") == Unknown()  # never told to an AI caller


def test_a_damaged_snapshot_is_listed_to_the_window_only_and_the_window_may_remove_it(
    store: SessionStore, tmp_path: Path
) -> None:
    session_id, _ = created(store, owner=AGENT)
    (root(tmp_path) / session_id / SESSION).write_bytes(b"{")
    assert store.views(WINDOW) == [Damaged(session_id)]
    assert store.views(AGENT) == []
    assert store.view(AGENT, session_id) == Unknown()
    assert store.remove_damaged(AGENT, session_id) is False
    assert store.remove_damaged(WINDOW, session_id) is True
    assert not (root(tmp_path) / session_id).exists()


def test_a_session_whose_snapshot_is_missing_is_damaged_not_absent(store: SessionStore, tmp_path: Path) -> None:
    session_id, _ = created(store)
    (root(tmp_path) / session_id / SESSION).unlink()
    assert store.views(WINDOW) == [Damaged(session_id)]


def test_a_link_at_the_snapshot_is_refused_not_followed(store: SessionStore, tmp_path: Path) -> None:
    session_id, _ = created(store)
    snap = root(tmp_path) / session_id / SESSION
    elsewhere = tmp_path / "elsewhere.json"
    elsewhere.write_bytes(snap.read_bytes())
    snap.unlink()
    try:
        snap.symlink_to(elsewhere)
    except OSError:
        pytest.skip("this OS refuses links here")
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)


# -- the fold --------------------------------------------------------------------------------------------------------


def test_edits_past_the_drafts_size_are_folded_and_nothing_is_lost(store: SessionStore, tmp_path: Path) -> None:
    session_id, source_id = created(store, n=2)
    folder = root(tmp_path) / session_id
    for i in range(12):
        edit(store, session_id, f"d{i % 2}", payee=f"P{i}", note="x" * 20)
    v = store.view(WINDOW, session_id)
    assert isinstance(v, View)
    assert v.folded_through > 0
    assert v.sources[0].segments[0].number > 0
    assert [d["payee"] for d in store.page(WINDOW, session_id, source_id, 0, 2)] == ["P10", "P11"]
    assert sorted(p.name for p in folder.glob("drafts-*")) == [
        f"drafts-{source_id}.{v.sources[0].segments[0].number}.idx",
        f"drafts-{source_id}.{v.sources[0].segments[0].number}.jsonl",
    ]
    assert (folder / EDITS).stat().st_size < 400  # the folded draft edits are gone from the edits


def test_a_fold_that_fails_before_its_snapshot_keeps_the_old_generation_and_the_call_applied(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fold runs after the call's commit point: its failure never turns an applied edit into an error, the new
    generation it wrote is removed, and a later fold succeeds."""
    session_id, source_id = created(store, n=2)
    from app.platform import sessions

    real = sessions.files.replace
    calls = {"n": 0}

    def failing(folder: Path, name: str, data: Iterable[bytes]) -> None:
        data = list(data)
        if name == SESSION and b'"folded_through":0,' not in b"".join(data):
            calls["n"] += 1
            raise OSError(errno.EIO, "fold")
        real(folder, name, data)

    monkeypatch.setattr(sessions.files, "replace", failing)
    for i in range(12):
        assert isinstance(edit(store, session_id, f"d{i % 2}", payee=f"P{i}", note="x" * 20), Answered)
    assert calls["n"] >= 1
    v = store.view(WINDOW, session_id)
    assert isinstance(v, View)
    assert (v.folded_through, v.sources[0].segments[0].number) == (0, 0)
    assert len(list((root(tmp_path) / session_id).glob("drafts-*"))) == 2  # no orphan generation
    assert [d["payee"] for d in store.page(WINDOW, session_id, source_id, 0, 2)] == ["P10", "P11"]
    monkeypatch.setattr(sessions.files, "replace", real)
    edit(store, session_id, "d0", payee="P12")
    v = store.view(WINDOW, session_id)
    assert isinstance(v, View)
    assert v.folded_through == v.revision
    assert [d["payee"] for d in store.page(WINDOW, session_id, source_id, 0, 2)] == ["P12", "P11"]


def test_edits_of_other_targets_are_kept_by_the_fold(tmp_path: Path, clock: Clock) -> None:
    """Reconcile's edits name ledger entries and pairs: a fold of the draft edits keeps them (JB-3)."""
    s = SessionStore(tmp_path / "local" / "k", FAMILY, clock.now)
    session_id, _ = created(s, n=1)
    target = ledger_target("txn-1", "digest-1")
    s.stage(WINDOW, session_id, uid(), Step("edited", echo, edits=((target, {"set": {"matched": True}}),)))
    for i in range(10):
        edit(s, session_id, "d0", payee=f"P{i}", note="x" * 30)
    v = s.view(WINDOW, session_id)
    assert isinstance(v, View)
    assert v.folded_through > 0
    text = (root(tmp_path) / session_id / EDITS).read_text()
    assert target in text
    lines = [json.loads(t) for t in text.splitlines()]
    assert all(line["r"] > v.folded_through for line in lines if "d:d0" in json.dumps(line))


# -- the stop check --------------------------------------------------------------------------------------------------


def test_a_stop_while_a_source_is_written_writes_nothing_and_keeps_the_revision(
    store: SessionStore, tmp_path: Path
) -> None:
    session_id, _ = created(store)
    asked = {"n": 0}

    def stop() -> bool:
        asked["n"] += 1
        return asked["n"] > 5

    src = NewSource(uid(), {}, drafts(1000))
    out = store.stage(WINDOW, session_id, uid(), Step("source_added", echo, source=src), stop=stop)
    assert out == StoppedWrite()
    assert asked["n"] == 6  # asked before each draft: it ends at the next one
    v = store.view(WINDOW, session_id)
    assert isinstance(v, View)
    assert (v.revision, len(v.sources)) == (1, 1)
    assert len(list((root(tmp_path) / session_id).glob("drafts-*"))) == 2
    assert not list((root(tmp_path) / session_id).glob("*.part"))


def test_a_stop_during_a_create_leaves_no_session(store: SessionStore, tmp_path: Path) -> None:
    out = store.create(
        AGENT, uid(), uid(), Step("source_added", echo, source=NewSource(uid(), {}, drafts(50))), stop=lambda: True
    )
    assert out == StoppedWrite()
    assert store.views(WINDOW) == []
    assert not [p for p in root(tmp_path).iterdir() if not p.name.startswith(".")]


# -- a second family -------------------------------------------------------------------------------------------------


def test_a_second_family_keeps_its_own_folder_chart_and_count(tmp_path: Path, clock: Clock) -> None:
    chart = Chart(
        first="open",
        rows=(Row("open", "staged", "open"), Row("open", "closed", "done")),
        ends=frozenset({"done"}),
        held=frozenset(),
    )
    other = SessionStore(
        tmp_path / "local" / "k", Family("reconcile", "reconcile-sessions", chart, FAMILY.fold), clock.now
    )
    imports = SessionStore(tmp_path / "local" / "k", FAMILY, clock.now)
    for _ in range(4):
        created(imports, owner=AGENT)
    out = other.create(AGENT, uid(), uid(), Step("staged", echo))
    assert isinstance(out, Answered)
    assert out.view is not None
    assert out.view.state == "open"
    assert (tmp_path / "local" / "k" / "reconcile-sessions").is_dir()
    assert other.create(AGENT, uid(), uid(), Step("source_added", echo)) == NotNow("open", False)
    assert len(imports.views(AGENT)) == 4


def test_a_create_sweeps_only_its_own_owners_leftovers(store: SessionStore, tmp_path: Path) -> None:
    """Another owner's create may be filling its hidden folder now (it holds another creation turn): never removed."""
    created(store, owner=OTHER)  # makes the folder
    from app.platform.sessions import _prefix  # pyright: ignore[reportPrivateUsage]

    theirs = root(tmp_path) / f".{_prefix(WINDOW)}-{uid()}.part"
    mine = root(tmp_path) / f".{_prefix(AGENT)}-{uid()}.part"
    gone = root(tmp_path) / f".{uid()}.gone"
    for folder in (theirs, mine, gone):
        folder.mkdir()
    created(store, owner=AGENT_OTHER_THREAD)  # the same count as AGENT: its leftovers are this create's
    assert theirs.exists()
    assert not mine.exists()
    assert not gone.exists()


# -- the survivors of the hand-off's mutant run -----------------------------------------------------------------------


def test_a_page_read_never_applies_a_torn_last_line(store: SessionStore, tmp_path: Path) -> None:
    """A query reads without repairing: a last line with no line break was never applied, even when it parses."""
    session_id, source_id = created(store)
    edits = root(tmp_path) / session_id / EDITS
    torn: dict[str, Any] = {
        "r": 2,
        "q": uid(),
        "e": "edited",
        "st": "reviewing",
        "t": [["d:d0", {"set": {"payee": "torn"}}]],
        "a": {},
    }
    edits.write_bytes(edits.read_bytes() + json.dumps(torn).encode())
    assert store.page(WINDOW, session_id, source_id, 0, 1)[0]["payee"] == "Payee 0"


def test_a_gap_in_the_revisions_past_the_snapshot_is_unreadable(store: SessionStore, tmp_path: Path) -> None:
    session_id, _ = created(store)
    edits = root(tmp_path) / session_id / EDITS
    line: dict[str, Any] = {"r": 3, "q": uid(), "e": "edited", "st": "reviewing", "a": {}}
    edits.write_bytes(edits.read_bytes() + json.dumps(line).encode() + b"\n")
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)


def test_an_ended_session_whose_removal_failed_reads_as_gone(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.platform import sessions

    session_id, _ = created(store)

    def fails(parent: Path, name: str) -> None:
        raise OSError(errno.EIO, "remove")

    monkeypatch.setattr(sessions.files, "retire_folder", fails)
    assert isinstance(store.stage(WINDOW, session_id, uid(), Step("discarded", echo)), Answered)
    assert (root(tmp_path) / session_id).exists()
    assert store.view(WINDOW, session_id) == Unknown()
    assert store.views(WINDOW) == []


def test_edits_folded_into_the_drafts_are_never_applied_again(
    tmp_path: Path, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fold whose edits file was not replaced (a crash after its snapshot) leaves the folded edits in it: they are
    skipped by `folded_through`, so an op that is not idempotent (here, a count) is applied once."""

    def count(record: dict[str, Any], ops: Any) -> dict[str, Any]:
        return {**record, "n": record.get("n", 0) + 1, "pad": ops}

    s = SessionStore(tmp_path / "local" / "k", Family("import", "import-sessions", CHART, count), clock.now)
    session_id, source_id = created(s, n=1)
    from app.platform import sessions

    real = sessions.files.replace

    def keep_edits(folder: Path, name: str, data: Iterable[bytes]) -> None:
        if name == EDITS:
            raise OSError(errno.EIO, "edits")
        real(folder, name, data)

    monkeypatch.setattr(sessions.files, "replace", keep_edits)
    for _ in range(6):
        s.stage(WINDOW, session_id, uid(), Step("edited", echo, edits=((draft_target("d0"), "x" * 40),)))
    v = s.view(WINDOW, session_id)
    assert isinstance(v, View)
    assert v.folded_through > 0
    assert s.page(WINDOW, session_id, source_id, 0, 1)[0]["n"] == 6


def test_a_step_without_its_requests_digest_is_refused(store: SessionStore) -> None:
    # S0307 verifier r3, V3-2 (S1500): a stage that forgot its digest would answer a repeat of its request id with
    # another body as if it were the same request; the store refuses it before anything is written
    from app.platform import sessions
    from app.platform.sessions import BadCall

    with pytest.raises(TypeError):
        sessions.Step("edited", echo)  # pyright: ignore[reportCallIssue]
    session_id, _ = created(store)
    empty = sessions.Step("edited", echo, body="")
    with pytest.raises(BadCall):
        store.stage(WINDOW, session_id, uid(), empty)
    with pytest.raises(BadCall):
        store.create(WINDOW, uid(), uid(), sessions.Step("source_added", echo, source=source()[1], body=""))
    with pytest.raises(BadCall):
        store.discard(WINDOW, session_id, uid(), sessions.Step("discarded", echo, body=""))
    assert isinstance(store.view(WINDOW, session_id), View)
