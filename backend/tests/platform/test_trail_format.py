"""The trail record's formats and the read by version (S0256, S-U2 U2-1;
`design/specs/verticals/S-U2-changes-activity.md` B.2 item 6, T1; shared-layer §3.1, §3.2; EP-14: the golden fixtures
in `corpora/trail/` are read by every reader of this format; INV-17, INV-22).

Spec, from the design: the pending record's format 2 adds `undoes`, each entry's `change` and `old` (BL-0401's record
half), `diff` (the proposal's hunks), `acknowledged_errors` and the accounts' kinds. The codec reads **by version**:
format 1 as today with the new fields null; a format above the newest this build knows, with its envelope (`kind`,
`change_id`, `at`, and for a pending record `seq`), is **newer** (never `Unreadable`, never damaged); anything else
malformed stays `Unreadable`.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import TrailFiles
from app.platform.engine import PreviewDelta, PreviewPosting, PreviewSplice
from app.platform.plans import BrokenBalance, PlanCaller
from app.platform.trail import (
    MAX_RECORD_BYTES,
    PENDING_FORMAT,
    AckedError,
    Newer,
    OldValues,
    OutcomeRecord,
    PendingRecord,
    RecordedDiff,
    RecordedFile,
    TrailEntry,
    TrailPolicy,
    Unreadable,
    damaged,
    decode_outcome,
    decode_pending,
    encode_pending,
    trim_facts,
    trimmed,
)
from tests.windows_pending import TRAIL_POSIX

pytestmark = pytest.mark.inv("INV-13")

CORPUS = Path(__file__).resolve().parents[3] / "corpora" / "trail"
F1 = "01938a5c-7e1b-7d2f-9a4e-6b3c8f1d2e4a"
F2 = "01938a5c-7e1b-7d2f-9a4e-6b3c8f1d2e5b"
F3 = "01938a5c-7e1b-7d2f-9a4e-6b3c8f1d2e6c"


def fixture(folder: str, change_id: str, kind: str) -> bytes:
    return (CORPUS / folder / f"{change_id}.{kind}.json").read_bytes()


DINNER = (PreviewPosting("Expenses:Food", "45.00", "EUR"), PreviewPosting("Liabilities:Card", "-45.00", "EUR"))
BREAKFAST = (PreviewPosting("Expenses:Food", "12.50", "EUR"), PreviewPosting("Assets:Cash", "-12.50", "EUR"))


def test_a_format_1_record_reads_as_today_with_the_new_fields_null() -> None:
    """Must not pass: a format-1 record answered `Unreadable`. Its entries are `added` (format 1 listed only added
    entries: S0235's "exact or absent"), and every field format 2 adds is null (not kept)."""
    r = decode_pending(fixture("format-1", F1, "pending"), F1)
    assert isinstance(r, PendingRecord)
    assert (r.seq, r.at, r.journal_tag) == (1, datetime(2026, 11, 2, 9, 30, tzinfo=UTC), "s1-job1")
    assert r.entries is not None
    assert [(e.change, e.old, e.key_digest, e.postings) for e in r.entries] == [("added", None, "1" * 64, DINNER)]
    assert (r.undoes, r.diff, r.acknowledged_errors, r.account_kinds) == (None, None, None, None)
    assert r.acknowledged == ("e" * 64,)
    assert r.breaks_reconciled == (
        BrokenBalance("e" * 64, "Liabilities:Card", "2026-11-30", "EUR", "-100.00", "-145.00", "-45.00"),
    )
    outcome = decode_outcome(fixture("format-1", F1, "outcome"), F1)
    assert outcome == OutcomeRecord(F1, datetime(2026, 11, 2, 9, 30, 1, tzinfo=UTC), "applied", None)


def test_a_format_1_record_with_an_undo_reads_it_as_the_one_change_it_undoes() -> None:
    """Format 1's `undo_of` (never set by a build so far) is read as `undoes` of that one change, never dropped."""
    value = json.loads(fixture("format-1", F1, "pending"))
    value["undo_of"] = F3
    r = decode_pending(json.dumps(value).encode(), F1)
    assert isinstance(r, PendingRecord)
    assert r.undoes == (F3,)


FORMAT_2 = PendingRecord(
    change_id=F2,
    at=datetime(2026, 11, 3, 8, 0, tzinfo=UTC),
    workspace="0123456789abcdef",
    lineage="lin-fixture",
    proposer=PlanCaller("window"),
    applier=PlanCaller("window"),
    reason=None,
    summary="Undo 1 change.",
    op="data.undo@1",
    mutator="data.undo",
    files=(
        RecordedFile(
            "/L/main.beancount",
            "b" * 64,
            "c" * 64,
            (PreviewSplice(20, 58, '2026-11-02 * "Corner Bistro" "Dinner"\n', "", 20),),
        ),
    ),
    entries=(
        TrailEntry(
            "1" * 64, "2" * 64, "2026-11-02", "*", "Corner Bistro", "Dinner", ("trip",), (), DINNER, "removed", None
        ),
        TrailEntry(
            "4" * 64,
            "5" * 64,
            "2026-11-01",
            "*",
            "Bakery",
            "Breakfast",
            (),
            (),
            BREAKFAST,
            "changed",
            OldValues(fields=("payee", "narration", "postings"), payee=None, narration="Lunch", postings=BREAKFAST),
        ),
        TrailEntry(
            "6" * 64,
            None,
            "2026-11-03",
            "!",
            None,
            "Cash count",
            (),
            ("count-1",),
            (PreviewPosting("Assets:Cash", None, None),),
            "added",
            None,
        ),
    ),
    accounts=("Assets:Cash", "Expenses:Food", "Liabilities:Card"),
    net_effect=(PreviewDelta("Expenses:Food", "EUR", "-45.00"), PreviewDelta("Liabilities:Card", "EUR", "45.00")),
    acknowledged=("7" * 64,),
    source_files=(),
    plan_id="plan-fixture-2",
    preview_hash="8" * 64,
    journal_tag="s2-job1",
    seq=2,
    breaks_reconciled=(BrokenBalance("7" * 64, "Liabilities:Card", "2026-11-30", "EUR", "-100.00", "-55.00", "45.00"),),
    undoes=(F1,),
    diff=(
        RecordedDiff(
            "/L/main.beancount",
            (
                '@@ -2,3 +2,2 @@\n option "title" "Example"\n-2026-11-02 * "Corner Bistro" "Dinner"\n'
                " 2026-11-01 open Assets:Cash\n",
            ),
        ),
    ),
    acknowledged_errors=(
        AckedError("7" * 64, "BalanceError", "Balance failed for 'Liabilities:Card'", "Liabilities:Card", "2026-11-30"),
    ),
    account_kinds=(("Expenses:Food", "Expenses"), ("Liabilities:Card", "Liabilities")),
)


def test_a_format_2_record_reads_exactly_and_is_written_as_those_bytes() -> None:
    """The fixture, written by hand, reads as the record above, and this build writes that record as exactly those
    bytes (the format is pinned both ways)."""
    data = fixture("format-2", F2, "pending")
    assert PENDING_FORMAT == 2
    assert decode_pending(data, F2) == FORMAT_2
    assert encode_pending(FORMAT_2) == data
    assert decode_outcome(fixture("format-2", F2, "outcome"), F2) == OutcomeRecord(
        F2, datetime(2026, 11, 3, 8, 0, 1, tzinfo=UTC), "applied", None
    )


def test_a_newer_record_reads_as_newer_with_its_time_and_place() -> None:
    """Must not pass: a newer record answered `Unreadable` (it would be told damaged and set aside). Its envelope is
    read; nothing else of it is."""
    assert decode_pending(fixture("format-3-newer", F3, "pending"), F3) == Newer(
        3, datetime(2026, 11, 4, 7, 15, tzinfo=UTC), 3
    )
    assert decode_outcome(fixture("format-3-newer", F3, "outcome"), F3) == Newer(
        3, datetime(2026, 11, 4, 7, 15, 2, tzinfo=UTC), None
    )


def test_an_outcome_of_format_2_is_newer_since_this_build_writes_outcomes_in_format_1() -> None:
    data = json.dumps({"format": 2, "kind": "outcome", "change_id": F1, "at": "2026-11-02T09:30:01+00:00"}).encode()
    assert decode_outcome(data, F1) == Newer(2, datetime(2026, 11, 2, 9, 30, 1, tzinfo=UTC), None)


type Edit = Callable[[dict[str, Any]], None]


def _set(key: str, value: object) -> Edit:
    def edit(v: dict[str, Any]) -> None:
        v[key] = value

    return edit


def _drop(key: str) -> Edit:
    def edit(v: dict[str, Any]) -> None:
        v.pop(key)

    return edit


def _edited(data: bytes, edit: Edit) -> bytes:
    value = json.loads(data)
    edit(value)
    return json.dumps(value).encode()


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(_drop("seq"), id="no seq"),
        pytest.param(_set("seq", 0), id="a seq of 0"),
        pytest.param(_set("seq", 10**18), id="a seq at the codec's bound"),
        pytest.param(_set("seq", "3"), id="a seq as text"),
        pytest.param(_drop("at"), id="no time"),
        pytest.param(_set("at", "2026-11-04T07:15:00"), id="a time with no zone"),
        pytest.param(_set("at", "0001-01-01T00:00:00+05:00"), id="a time with no instant in UTC"),
        pytest.param(_set("change_id", F1), id="another change's id"),
        pytest.param(_set("kind", "outcome"), id="another kind"),
        pytest.param(_drop("kind"), id="no kind"),
        pytest.param(_set("format", "3"), id="a format as text"),
        pytest.param(_set("format", True), id="a format a boolean"),
        pytest.param(_set("format", 3.0), id="a format with a fraction"),
        pytest.param(_set("format", 0), id="a format below the first"),
        pytest.param(_drop("format"), id="no format"),
    ],
)
def test_a_newer_record_without_its_envelope_is_damaged(edit: Edit) -> None:
    """Must not pass: a record that claims a newer format but lacks the envelope every format keeps read as newer."""
    good = fixture("format-3-newer", F3, "pending")
    assert isinstance(decode_pending(good, F3), Newer)  # must pass
    assert decode_pending(_edited(good, edit), F3) == Unreadable()


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(_drop("at"), id="no time"),
        pytest.param(_set("change_id", F1), id="another change's id"),
        pytest.param(_set("kind", "pending"), id="another kind"),
    ],
)
def test_a_newer_outcome_without_its_envelope_is_damaged(edit: Edit) -> None:
    good = fixture("format-3-newer", F3, "outcome")
    assert isinstance(decode_outcome(good, F3), Newer)  # must pass
    assert decode_outcome(_edited(good, edit), F3) == Unreadable()


def test_a_newer_record_over_the_size_bound_is_damaged() -> None:
    """The size bound is part of every format's envelope: a newer record over it is not read."""
    big = fixture("format-3-newer", F3, "pending")[:-1] + b',"pad":"' + b"x" * MAX_RECORD_BYTES + b'"}'
    assert decode_pending(big, F3) == Unreadable()


def _in_entry(i: int, key: str, value: object) -> Edit:
    def edit(v: dict[str, Any]) -> None:
        v["entries"][i][key] = value

    return edit


def _drop_in_entry(i: int, key: str) -> Edit:
    def edit(v: dict[str, Any]) -> None:
        v["entries"][i].pop(key)

    return edit


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(_drop("diff"), id="no diff"),
        pytest.param(_set("diff", None), id="a diff null"),
        pytest.param(_drop("acknowledged_errors"), id="no acknowledged errors"),
        pytest.param(_set("acknowledged_errors", None), id="acknowledged errors null"),
        pytest.param(_drop("undoes"), id="no undoes"),
        pytest.param(_set("undoes", None), id="undoes null"),
        pytest.param(_set("undoes", ["../x"]), id="an undo of a name outside the rule"),
        pytest.param(_drop("account_kinds"), id="no account kinds"),
        pytest.param(_set("account_kinds", None), id="account kinds null"),
        pytest.param(_set("account_kinds", {"Expenses:Food": "Expense"}), id="a kind of no kind"),
        pytest.param(_set("account_kinds", {"Expenses:Food": None}), id="a kind null"),
        pytest.param(_set("account_kinds", [["Expenses:Food", "Expenses"]]), id="kinds not an object"),
        pytest.param(_set("undo_of", None), id="format 1's undo_of in format 2"),
        pytest.param(_set("extra", 1), id="a key added"),
        pytest.param(_set("diff", [{"path": "/L/main.beancount", "hunks": [7]}]), id="a hunk not text"),
        pytest.param(_set("diff", [{"path": "/L/main.beancount"}]), id="a file's diff without hunks"),
        pytest.param(
            _set("acknowledged_errors", [{"key": "7" * 64, "type": "E", "message": "m", "account": None}]),
            id="an acknowledged error without its date",
        ),
        pytest.param(
            _set(
                "acknowledged_errors",
                [{"key": "7" * 64, "type": "E", "message": "m", "account": None, "date": "2026-02-30"}],
            ),
            id="an acknowledged error's date not a day",
        ),
        pytest.param(_drop_in_entry(0, "change"), id="an entry without its change"),
        pytest.param(_in_entry(0, "change", "moved"), id="an entry's change of no kind"),
        pytest.param(_drop_in_entry(0, "old"), id="an entry without old"),
        pytest.param(_in_entry(1, "old", None), id="a changed entry without its old values"),
        pytest.param(_in_entry(0, "old", {"narration": "x"}), id="a removed entry with old values"),
        pytest.param(_in_entry(2, "old", {"narration": "x"}), id="an added entry with old values"),
        pytest.param(_in_entry(1, "old", {}), id="a changed entry whose old values name nothing"),
        pytest.param(_in_entry(1, "old", {"amount": "1"}), id="old values with a field of no entry"),
        pytest.param(_in_entry(1, "old", {"date": "2026-13-01"}), id="an old date not a day"),
        pytest.param(_in_entry(1, "old", {"flag": ""}), id="an old flag empty"),
        pytest.param(_in_entry(1, "old", {"narration": None}), id="an old narration null"),
        pytest.param(_in_entry(1, "old", {"tags": "trip"}), id="old tags not a list"),
        pytest.param(_in_entry(1, "old", {"postings": [{"account": "A"}]}), id="an old posting of another shape"),
    ],
)
def test_a_format_2_record_of_another_shape_is_unreadable(edit: Edit) -> None:
    """Must not pass: a format-2 record missing a key, holding format 1's `undo_of` or a key of no format, or an
    entry whose `change` and `old` disagree, read as a record."""
    good = fixture("format-2", F2, "pending")
    assert decode_pending(good, F2) == FORMAT_2  # must pass
    assert decode_pending(_edited(good, edit), F2) == Unreadable()


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(_set("undoes", []), id="no undo"),
        pytest.param(_set("acknowledged_errors", []), id="no error acknowledged"),
        pytest.param(_set("diff", []), id="no file diff"),
        pytest.param(_set("account_kinds", {}), id="no kind known"),
        pytest.param(_set("entries", None), id="entries not listed"),
        pytest.param(_in_entry(1, "old", {"payee": "Old Bakery", "tags": ["a"], "links": [], "flag": "!"}), id="old"),
    ],
)
def test_the_shapes_a_format_2_record_may_hold_read_back(edit: Edit) -> None:
    """Must pass beside the refusals: empty lists, no kind known, entries not listed, and other old values."""
    r = decode_pending(_edited(fixture("format-2", F2, "pending"), edit), F2)
    assert isinstance(r, PendingRecord)
    assert decode_pending(encode_pending(r), F2) == r


def test_a_format_1_record_is_never_written() -> None:
    """INV-17's other side: this build writes only format 2; a record that holds no format-2 field cannot be
    written (a bug of ours), never written as format 1 or with nulls."""
    r = decode_pending(fixture("format-1", F1, "pending"), F1)
    assert isinstance(r, PendingRecord)
    with pytest.raises(ValueError, match="format 2"):
        encode_pending(r)


def test_a_1000_entry_change_fits_the_record_bound_with_room() -> None:
    """The size bound with the larger records (the brief's Neighbours): a 1000-entry import written as format 2 (its
    splice, its entries and its diff, which repeats the inserted text with context) is measured against the bound.
    Measured at S0256: about 0.53 MB as format 1 and about 0.66 MB as format 2 (+26%: the diff repeats the
    inserted text), under a twentieth of the 32 MiB bound.
    """
    lines = "".join(
        f'2026-11-{1 + i % 28:02d} * "Payee {i}" "Narration {i}"\n  Expenses:Food  {i}.00 EUR\n'
        f"  Liabilities:Card  -{i}.00 EUR\n"
        for i in range(1000)
    )
    entries = tuple(
        TrailEntry(
            f"{i:064x}",
            f"{i + 5000:064x}",
            f"2026-11-{1 + i % 28:02d}",
            "*",
            f"Payee {i}",
            f"Narration {i}",
            ("import",),
            (),
            (PreviewPosting("Expenses:Food", f"{i}.00", "EUR"), PreviewPosting("Liabilities:Card", f"-{i}.00", "EUR")),
        )
        for i in range(1000)
    )
    head = 'option "title" "Example"\n'
    hunk = "@@ -1 +1,3001 @@\n " + head + "".join("+" + line + "\n" for line in lines.splitlines())
    r = dataclasses.replace(
        FORMAT_2,
        files=(RecordedFile("/L/import.beancount", "b" * 64, "c" * 64, (PreviewSplice(26, 26, "", lines, 26),)),),
        entries=entries,
        diff=(RecordedDiff("/L/import.beancount", (hunk,)),),
    )
    size = len(encode_pending(r))
    assert decode_pending(encode_pending(r), F2) == r
    assert size < MAX_RECORD_BYTES // 20, size


# -- the fixtures in a trail folder: every reader of the files (the scan, the set-aside, the trim) --------------------

posix = pytest.mark.skipif(sys.platform == "win32", reason=TRAIL_POSIX)
KEY = "0123456789abcdef"


def corpus_trail(tmp_path: Path) -> tuple[TrailFiles, Path]:
    """The three fixtures' records copied, as their exact bytes, into one trail folder of the test's own."""
    root = tmp_path / "app-local-data"
    root.mkdir(mode=0o700)
    folder = root / "local" / KEY / "activity"
    folder.mkdir(mode=0o700, parents=True)
    for source in sorted(CORPUS.glob("*/*.json")):
        (folder / source.name).write_bytes(source.read_bytes())
    return TrailFiles(AppFolder.of(root)), folder


@posix
def test_the_scan_reads_each_format_and_finds_nothing_damaged(tmp_path: Path) -> None:
    trail, _ = corpus_trail(tmp_path)
    read = trail.scan(KEY, lambda c: (c.change_id, type(c.pending).__name__, type(c.outcome).__name__, damaged(c)))
    assert read == (
        (F1, "PendingRecord", "OutcomeRecord", False),
        (F2, "PendingRecord", "OutcomeRecord", False),
        (F3, "Newer", "Newer", False),
    )


@posix
def test_the_set_aside_moves_none_of_the_fixtures(tmp_path: Path) -> None:
    """Must not pass: a newer record (or a format-1 one) moved out of the trail."""
    trail, folder = corpus_trail(tmp_path)
    before = sorted(p.name for p in folder.iterdir())
    assert trail.set_aside(KEY, (F1, F2, F3)) == 0
    assert sorted(p.name for p in folder.iterdir()) == before


@posix
def test_the_trim_deletes_the_older_formats_past_the_bound_and_never_the_newer_change(tmp_path: Path) -> None:
    """A bound of one change: the newer change (the newest, place 3) stays, and the trim is not stopped by it: the two
    older changes go. Must not pass: nothing trimmed (a newer record taken as damage), or the newer change trimmed."""
    trail, folder = corpus_trail(tmp_path)
    facts = trail.scan(KEY, trim_facts)
    assert not isinstance(facts, Unreadable)
    gone = trimmed(facts, TrailPolicy(max_changes=1), "s9")
    assert gone == (F1, F2)
    assert gone is not None
    trail.trim(KEY, gone)
    assert sorted(p.name for p in folder.iterdir()) == [f"{F3}.outcome.json", f"{F3}.pending.json"]
    newest_first = trimmed(facts, TrailPolicy(max_changes=3), "s9")
    assert newest_first == ()
