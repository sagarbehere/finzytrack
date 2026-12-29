"""The record a plan's apply writes, measured at the propose (S0268 round 1, F5; `app.workspaces.records`): the
preview's list of entries is kept only while the change's record, written with it, stays within
`trail.MAX_RECORD_BYTES` less the room the apply may still add (owner, 2026-12-08, policy 3: "the save never fails
because of the list"); over it there is no list, never a cut one."""

from __future__ import annotations

import dataclasses
import json
import random
from datetime import UTC, datetime
from typing import Final

import pytest

from app.platform.callers import Caller
from app.platform.engine import PreviewDelta, PreviewEntry, PreviewError, PreviewOld, PreviewPosting, PreviewSplice
from app.platform.plans import Binding, PlanId, PlannedFile, WritePlan, new_plan
from app.platform.trail import MAX_RECORD_BYTES, MAX_SEQ, PendingRecord, encode_pending
from app.workspaces import records

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.inv("INV-32")]

T0 = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
CID = "0193a8f0-1234-7abc-8def-0123456789ab"
PATH = "/L/main.bean"
TEXT = '2026-12-03 * "Shop" "lunch"\n  Expenses:Food  1 USD\n  Assets:Cash\n'
BUDGET = MAX_RECORD_BYTES - records.APPLY_ROOM


def legs(n: int, word: str) -> tuple[PreviewPosting, ...]:
    return tuple(PreviewPosting(f"Expenses:{word}:{i:02d}", f"-{100 + i}.37", "JPY") for i in range(n))


def entry(narration: str, n: int = 2, word: str = "Food", k: int = 0) -> PreviewEntry:
    return PreviewEntry(
        f"{k:064x}",
        "c" * 64,
        "2026-12-03",
        "*",
        "Shop",
        narration,
        (),
        (),
        legs(n, word),
        "changed",
        PreviewOld(("postings",), postings=legs(n, word + "Old")),
    )


def plan(entries: tuple[PreviewEntry, ...] | None, errors: tuple[PreviewError, ...] = ()) -> WritePlan:
    return new_plan(
        plan_id=PlanId("p1"),
        workspace="ws-1",
        root=PATH,
        mutator="txn.add",
        generation=3,
        fingerprint="f",
        files=(PlannedFile(PATH, "a" * 64, "b" * 64, TEXT, (PreviewSplice(0, 0, "", TEXT, 0),)),),
        new_error_keys=tuple(e.key for e in errors),
        made_at=T0,
        binding=Binding(
            op="transactions.add@1",
            proposer=Caller("agent", "Claude", "c1"),
            summary="Rename an account.",
            net_effect=(PreviewDelta("Expenses:Food", "JPY", "1"),),
            entries=entries,
            breaks_reconciled=(),
        ),
        new_errors=errors,
    )


def at_the_bound(over: int) -> WritePlan:
    """A plan whose measured record is `BUDGET + over` bytes: one entry of 16 postings, its narration non-ASCII text
    (6 bytes each as the record writes it, `\\uXXXX`) padded with ASCII to the byte."""
    base = records.measured(plan((entry("", 16),)), "lin-1")
    room = BUDGET + over - base
    cjk, ascii_ = divmod(room, 6)
    p = plan((entry("文" * cjk + "a" * ascii_, 16),))
    assert records.measured(p, "lin-1") == BUDGET + over
    return p


def test_a_list_is_kept_while_its_record_fits_and_never_one_byte_over() -> None:
    assert records.keeps_list(at_the_bound(0), "lin-1")
    assert not records.keeps_list(at_the_bound(1), "lin-1")


def test_a_kept_list_never_makes_the_apply_s_record_pass_its_bound() -> None:
    """What the owner's rule needs: at the bound, the record the apply writes (the proposing AI app applying with its
    key renamed to the widest name, every error acknowledged, a real change id, the widest time, journal tag and
    place) still fits. S1060 round 1 (RT1-F1; owner, 2026-12-29, "Measured worst + 4 KiB (Rec.)"): the room is now
    the derived worst plus 4 KiB, so the applier is one the product can build (a window caller has no name; an AI
    caller's name is its key's, at most `NAME_MOST` characters), no longer a window with 8,000 characters of name."""
    from app.platform.agent_keys import NAME_MOST

    p = at_the_bound(0)
    proposer = p.binding.proposer
    applier = dataclasses.replace(proposer, client="😀" * NAME_MOST)
    written = records.pending_record(
        p,
        change_id=CID,
        workspace=p.workspace,
        lineage="lin-1",
        applier=applier,
        acknowledged=frozenset(p.new_error_keys),
        at=datetime(2026, 12, 9, 10, 0, 0, 123456, tzinfo=UTC),
        journal_tag="s" * 64 + "-" + "j" * 32,
        seq=MAX_SEQ - 1,
    )
    assert len(encode_pending(written)) <= MAX_RECORD_BYTES


def test_the_measure_counts_every_error_the_apply_may_record() -> None:
    """Must not pass: a list that fits only if the new errors' texts are left out (the apply records them when the
    user saves anyway, ADR-0067) is not kept."""
    errors = tuple(
        PreviewError(f"{k:064x}", "BalanceError", "m" * 100_000, PATH, 1, None, None, None) for k in range(40)
    )
    fits = at_the_bound(0)
    p = plan(fits.binding.entries, errors)
    assert not records.keeps_list(p, "lin-1")
    assert records.measured(p, "lin-1") > records.measured(dataclasses.replace(p, new_errors=()), "lin-1")


def test_a_plan_with_no_list_keeps_none() -> None:
    assert records.keeps_list(plan(None), "lin-1")


def test_ten_thousand_entries_are_kept_or_not_by_their_bytes_never_by_their_number() -> None:
    """The verifier's measurement (round 1, F5): 10,000 two-posting entries fit; 10,000 of 20 postings in non-ASCII
    text pass the bound (the count cap of the hand-off kept them, and the save would have failed)."""
    small = tuple(entry("lunch", 2, k=k) for k in range(10_000))
    assert records.keeps_list(plan(small), "lin-1")
    large = tuple(entry("昼食 お弁当", 20, word="食費", k=k) for k in range(10_000))
    assert not records.keeps_list(plan(large), "lin-1")


def test_a_plan_whose_splices_make_no_hunks_keeps_no_list() -> None:
    """A bug of ours (`diff.hunks` raises): no list is kept, never one measured without its diff; the apply refuses
    such a plan as before."""
    p = plan((entry("lunch"),))
    bad = (PreviewSplice(0, 0, "", "zz", 0),)
    broken = dataclasses.replace(p, files=(dataclasses.replace(p.files[0], splices=bad),))
    with pytest.raises(ValueError, match="not where it says"):
        records.measured(broken, "lin-1")
    assert not records.keeps_list(broken, "lin-1")
    assert records.keeps_list(p, "lin-1")


# -- S0276 (S-W2 part W2d, BL-0453): an undo's record names the change it undoes ---------------------------------------

UNDONE = "0193a8f0-1234-7abc-8def-0123456789aa"


def undo_plan(p: WritePlan, undoes: tuple[str, ...] = (UNDONE,)) -> WritePlan:
    """`p` as an undo's plan: its binding names `undoes` (as `changes.propose_undo` binds it)."""
    binding = dataclasses.replace(p.binding, op="changes.propose_undo@1", summary="Undo 1 change.", undoes=undoes)
    return dataclasses.replace(p, mutator="data.undo", binding=binding)


def written(p: WritePlan) -> PendingRecord:
    return records.pending_record(
        p,
        change_id=CID,
        workspace=p.workspace,
        lineage="lin-1",
        applier=p.binding.proposer,
        acknowledged=frozenset(p.new_error_keys),
        at=T0,
        journal_tag="",
        seq=1,
    )


def test_an_undos_record_names_exactly_the_change_its_plans_binding_undoes() -> None:
    """BL-0453 (S0268 round 2, L2): the apply records `undoes` from the plan's binding, which the preview hash binds.
    Must not pass: an undo recorded with `undoes: []` (W2a would read it as a plain change, and it could be undone);
    a plain change recorded with `undoes`."""
    plain = plan((entry("lunch"),))
    assert written(undo_plan(plain)).undoes == (UNDONE,)
    assert written(undo_plan(plain, ("x", "y"))).undoes == ("x", "y")  # whatever the binding names, never more
    assert written(plain).undoes == ()
    assert json.loads(encode_pending(written(undo_plan(plain))))["undoes"] == [UNDONE]


def test_the_measure_counts_the_undoes_the_apply_writes() -> None:
    """The propose's measure and the apply's record are one record (S0268 round 1, F5): an undo's measure counts its
    `undoes`. Must not pass: the measure written without `undoes` while the apply writes it."""
    plain = plan((entry("lunch"),))
    undo = undo_plan(plain)
    assert records.measured(undo, "lin-1") > records.measured(dataclasses.replace(undo, binding=plain.binding), "lin-1")
    measured_record = records.pending_record(
        undo,
        change_id="00000000-0000-7000-8000-000000000000",
        workspace=undo.workspace,
        lineage="lin-1",
        applier=undo.binding.proposer,
        acknowledged=frozenset(undo.new_error_keys),
        at=undo.made_at,
        journal_tag="",
        seq=MAX_SEQ - 1,
    )
    assert records.measured(undo, "lin-1") == len(encode_pending(measured_record))
    assert measured_record.undoes == (UNDONE,)


# -- S1060 (BL-1137; ADR-0072 amendment of 2026-12-27, T6, D1): a change too large for one record, refused at propose


def listless(over: int) -> WritePlan:
    """A plan with no list whose measured record is `BUDGET + over` bytes: its reason padded with ASCII to the byte
    (one byte each as the record writes it)."""
    bare = plan(None)
    base = records.measured(bare, "lin-1")
    pad = BUDGET + over - base
    p = dataclasses.replace(
        bare, binding=dataclasses.replace(bare.binding, reason="a" * (pad + 2))
    )  # null (4 bytes) -> "a…" (2 + n)
    assert records.measured(p, "lin-1") == BUDGET + over
    return p


def test_a_record_without_its_list_is_too_large_one_byte_over_the_budget_and_never_at_it() -> None:
    """The threshold is the list's own (`MAX_RECORD_BYTES` less `APPLY_ROOM`), on the record's actual bytes. Must not
    pass: a record at the budget refused; one a byte over kept."""
    assert not records.too_large(listless(0), "lin-1")
    assert records.too_large(listless(1), "lin-1")


def test_too_large_reads_the_bound_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """The bound is read at each measure (a test lowers it), as the list's rule reads it."""
    p = plan(None)
    size = records.measured(p, "lin-1")
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", size + records.APPLY_ROOM)
    assert not records.too_large(p, "lin-1")
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", size + records.APPLY_ROOM - 1)
    assert records.too_large(p, "lin-1")


def test_a_plan_that_cannot_be_measured_is_never_called_too_large() -> None:
    """A plan whose splices make no hunks is a bug of ours, not a large change: "too large" would be a false reason
    (the brief's I3); its apply refuses as before."""
    p = plan(None)
    broken = dataclasses.replace(
        p, files=(dataclasses.replace(p.files[0], splices=(PreviewSplice(0, 0, "", "zz", 0),)),)
    )
    assert not records.too_large(broken, "lin-1")


def test_the_measure_is_the_stand_in_record_s_encoded_bytes() -> None:
    """The measure is the bytes the trail's own encoder gives the record the apply builds, with the apply's own
    fields stood in (never an estimate from counts)."""
    p = plan((entry("lunch"),), (PreviewError("e" * 64, "BalanceError", "m", PATH, 1, None, None, None),))
    stand_in = records.stand_in(p, "lin-1")
    assert records.measured(p, "lin-1") == len(encode_pending(stand_in))
    assert (stand_in.change_id, stand_in.journal_tag, stand_in.seq, stand_in.at) == (
        "00000000-0000-7000-8000-000000000000",
        "",
        MAX_SEQ - 1,
        p.made_at,
    )
    assert stand_in.applier == p.binding.proposer
    assert stand_in.acknowledged == tuple(sorted(p.new_error_keys))


APPLY_FIELDS: Final = frozenset(
    {"change_id", "workspace", "lineage", "applier", "acknowledged", "at", "journal_tag", "seq"}
)
"""The fields the apply gives the record and the propose cannot know (the brief's I2): `pending_record`'s keyword
parameters. `workspace` and `lineage` are the plan's own at both (the same open workspace)."""


def test_the_apply_gives_the_record_only_the_fields_the_room_was_derived_for() -> None:
    """Inventory (the brief's I2): a field the apply starts to set must be bounded here before it is added."""
    import inspect

    params = inspect.signature(records.pending_record).parameters
    assert {n for n, q in params.items() if q.kind is inspect.Parameter.KEYWORD_ONLY} == APPLY_FIELDS


def test_the_widths_the_room_counts_on_are_the_code_s() -> None:
    """The bounds `APPLY_GROWTH_MOST` is derived from are the ones the code enforces: a session id of at most
    `SESSION_ID_MOST` characters (one more is refused), a job name of `JOB_NAME_CHARS`, a key's name of at most
    `NAME_MOST`."""
    from app.platform.agent_keys import NAME_MOST, valid_name
    from app.platform.engine_jobs.save import JOB_NAME_CHARS, new_job_name, new_session_id
    from app.platform.observability.log import SESSION_ID_MOST, valid_session_id

    assert valid_session_id("s" * SESSION_ID_MOST)
    assert not valid_session_id("s" * (SESSION_ID_MOST + 1))
    assert len(new_session_id()) <= SESSION_ID_MOST
    assert len(new_job_name()) == JOB_NAME_CHARS
    assert valid_name("😀" * NAME_MOST)
    assert not valid_name("😀" * (NAME_MOST + 1))


def widest_apply(p: WritePlan, applier: Caller) -> PendingRecord:
    """The record the apply writes for `p` with each of its own fields at its widest (the module's docstring)."""
    from app.platform.engine_jobs.save import JOB_NAME_CHARS
    from app.platform.observability.log import SESSION_ID_MOST

    return records.pending_record(
        p,
        change_id=CID,
        workspace=p.workspace,
        lineage="lin-1",
        applier=applier,
        acknowledged=frozenset(p.new_error_keys),
        at=datetime(2026, 12, 9, 10, 0, 0, 999999, tzinfo=UTC),
        journal_tag="s" * SESSION_ID_MOST + "-" + "f" * JOB_NAME_CHARS,
        seq=MAX_SEQ - 1,
    )


@pytest.mark.parametrize("who", ["window", "the-proposing-app-renamed"])
def test_the_apply_s_own_additions_stay_within_the_room_and_the_room_is_the_widest_plus_4_kib(who: str) -> None:
    """`APPLY_ROOM` holds the widest the apply's own fields can be, derived from the code's bounds: a uuid7's 36
    characters for the change id; the clock's microseconds (7 bytes) for the time; `<session>-<job>` for the journal
    tag; the place at its widest; every listed error acknowledged (never more); and the applier: the window, or the
    proposing AI app itself (the proposer rule, `may_apply`: the same kind, key and conversation), whose shown name
    (its key's, at most `NAME_MOST` characters) may have changed since, each character at most 12 bytes as the record
    escapes it (one outside the BMP: two `\\uXXXX`). S1060 round 1 (RT1-F1; owner, 2026-12-29: "Measured worst + 4 KiB
    (Rec.)"): the widest is exactly `APPLY_GROWTH_MOST` and the room is it plus 4 KiB. Must not pass: any of these
    bounds grown past the room; a room wider than the widest by more than 4 KiB."""
    from app.platform.agent_keys import NAME_MOST

    proposer = Caller("agent", None, "thread-1", "k" * 11)
    p = dataclasses.replace(plan(None), binding=dataclasses.replace(plan(None).binding, proposer=proposer))
    p = dataclasses.replace(p, made_at=datetime(2026, 12, 9, 10, 0, tzinfo=UTC))  # no microseconds: the narrowest
    applier = Caller("window") if who == "window" else dataclasses.replace(proposer, client="😀" * NAME_MOST)
    grown = len(encode_pending(widest_apply(p, applier))) - records.measured(p, "lin-1")
    assert 0 < grown <= records.APPLY_GROWTH_MOST
    if who != "window":
        assert grown == records.APPLY_GROWTH_MOST  # the derivation is the worst case, not a guess above it
    assert records.APPLY_ROOM - records.APPLY_GROWTH_MOST == records.APPLY_MARGIN == 4096


def test_s1060_the_undo_of_a_change_at_the_budget_is_too_large_a_stated_limit() -> None:
    """Stated limit (S1060 round 1, V1): an undo's record holds its `undoes` and its own texts, so the undo of a
    change kept within a few dozen bytes of the budget is itself too large (refused `UNDO_TOO_LARGE`)."""
    saved = listless(0)
    assert not records.too_large(saved, "lin-1")
    undo = undo_plan(saved)
    assert 0 < records.measured(undo, "lin-1") - records.measured(saved, "lin-1") < 100
    assert records.too_large(undo, "lin-1")


# -- the short-cut (S1060 round 1, verifier V2): an upper bound that skips the exact measure when it is under the budget


_ALPHABET: Final = ["a", "b", " ", "\t", '"', "\\", "\x01", "é", "文", "😀", "\u2028"]


def _random_line(rng: random.Random) -> str:
    return "".join(rng.choice(_ALPHABET) for _ in range(rng.randint(0, 30))) + "\n"


def _random_plan(rng: random.Random, *, whole_lines: bool = True) -> WritePlan:
    """A plan of one file of random lines (ASCII, other BMP, outside the BMP, controls; its last line with or without
    a line end) and random splices that hold together (in order, not overlapping; pure inserts, deletions and
    splices side by side among them): of whole lines, or (`whole_lines` false) cut anywhere."""
    lines = [_random_line(rng) for _ in range(rng.randint(0, 25))]
    if lines and rng.random() < 0.3:
        lines[-1] = lines[-1][:-1]  # no line end at the end of the file
    old = "".join(lines)
    line_starts = sorted({0} | {k + 1 for k, c in enumerate(old) if c == "\n"})
    places = line_starts if whole_lines else list(range(len(old) + 1))
    cuts = sorted(rng.choices(places, k=2 * rng.randint(0, 6)))
    splices: list[PreviewSplice] = []
    parts: list[str] = []
    old_at = new_at = 0
    for start, end in zip(cuts[::2], cuts[1::2], strict=False):
        same = old[old_at:start]
        new_at += len(same)
        if whole_lines:
            repl = "".join(_random_line(rng) for _ in range(rng.randint(0, 3)))
        else:
            repl = "".join(rng.choice([*_ALPHABET, "\n"]) for _ in range(rng.randint(0, 40)))
        parts += [same, repl]
        splices.append(PreviewSplice(start, end, old[start:end], repl, new_at))
        new_at += len(repl)
        old_at = end
    parts.append(old[old_at:])
    text = "".join(parts)
    path = rng.choice([PATH, "/L/Bücher/文.bean"])
    base = plan(None)
    return dataclasses.replace(base, files=(PlannedFile(path, "a" * 64, "b" * 64, text, tuple(splices)),))


def test_s1060_the_short_cut_s_bound_is_never_under_the_measure() -> None:
    """Must not pass: a plan of whole-line splices whose bound is under its exact measure (the short-cut would then
    skip a record that is over the budget). 5,000 random plans, each held to the exact measure (80,000 when the
    slice was built, none under)."""
    rng = random.Random(1060)  # noqa: S311 (test data, not a secret)
    for _ in range(5000):
        p = _random_plan(rng)
        bound = records._upper_bound(p, "lin-1", 10**12)  # pyright: ignore[reportPrivateUsage]
        assert bound is not None
        assert bound >= records.measured(p, "lin-1"), p


def test_s1060_a_splice_that_is_not_whole_lines_is_measured_exactly() -> None:
    """`diff.hunks` is exact for whole lines only, and writes a line two splices share once per splice: a plan with a
    splice cut inside a line has no bound, so the exact measure decides."""
    rng = random.Random(1061)  # noqa: S311 (test data, not a secret)
    seen = 0
    for _ in range(2000):
        p = _random_plan(rng, whole_lines=False)
        text = p.files[0].text
        cut = [
            s
            for s in p.files[0].splices
            if not (s.at == 0 or text[s.at - 1] == "\n") or s.old[-1:] not in ("", "\n") or s.new[-1:] not in ("", "\n")
        ]
        if cut:
            seen += 1
            assert records._upper_bound(p, "lin-1", 10**12) is None  # pyright: ignore[reportPrivateUsage]
    assert seen > 1000


def _one_line_replaced(char: str, *, width: int = 40, lines: int = 20, at_line: int = 10) -> WritePlan:
    """A file of `lines` lines of `width` copies of `char`, its line `at_line` replaced by a line of another width."""
    line = char * width + "\n"
    text_old = line * lines
    start = at_line * len(line)
    new_line = char * (width + 7) + "\n"
    text = text_old[:start] + new_line + text_old[start + len(line) :]
    splice = PreviewSplice(start, start + len(line), line, new_line, start)
    return dataclasses.replace(plan(None), files=(PlannedFile(PATH, "a" * 64, "b" * 64, text, (splice,)),))


@pytest.mark.parametrize("char", ["a", "\x01", '"', "文", "😀"], ids=["ascii", "control", "quote", "bmp", "astral"])
@pytest.mark.parametrize("at_line", [0, 10, 19], ids=["first", "middle", "last"])
def test_s1060_the_short_cut_s_bound_is_tight_on_a_whole_line_change(char: str, at_line: int) -> None:
    """The bound is the record's bytes but for a few of the hunk's header digits and marks: each of its terms (the
    context on each side, the old side, the marks, the escapes, the header) is needed, so none can be dropped or
    narrowed without the bound passing under the measure here. Must not pass: a bound under the measure, or one more
    than 48 bytes over it."""
    p = _one_line_replaced(char, at_line=at_line)
    bound = records._upper_bound(p, "lin-1", 10**12)  # pyright: ignore[reportPrivateUsage]
    assert bound is not None
    assert 0 <= bound - records.measured(p, "lin-1") <= 48


class ExactMeasureRanError(Exception):
    """The exact measure made hunks where the short-cut should have judged alone."""


def test_s1060_the_short_cut_skips_the_hunks_of_a_small_change(monkeypatch: pytest.MonkeyPatch) -> None:
    """V2: a small change in a large file is judged by the bound alone (its hunks, which re-read the whole file, are
    never made); a change whose bound passes the budget is measured exactly."""
    big = TEXT * 50_000
    ins = '2026-12-04 * "X" "y"\n  Expenses:Food  1 USD\n  Assets:Cash\n'
    p = dataclasses.replace(
        plan(None),
        files=(
            PlannedFile(PATH, "a" * 64, "b" * 64, big + ins, (PreviewSplice(len(big), len(big), "", ins, len(big)),)),
        ),
    )
    exact = records.measured(p, "lin-1")

    def no_hunks(_new: str, _splices: object) -> list[str]:
        raise ExactMeasureRanError

    monkeypatch.setattr(records, "hunks", no_hunks)
    assert not records.too_large(p, "lin-1")
    assert records.keeps_list(
        dataclasses.replace(p, binding=dataclasses.replace(p.binding, entries=(entry("x"),))), "lin-1"
    )
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", records.APPLY_ROOM + exact)  # the bound passes this budget
    with pytest.raises(ExactMeasureRanError):
        records.too_large(p, "lin-1")


def test_s1060_the_short_cut_never_hides_splices_that_do_not_hold_together() -> None:
    """A splice whose old text is not where it says has no bound (the exact measure raises): the list is still not
    kept, as before the short-cut."""
    p = plan((entry("lunch"),))
    bad = (PreviewSplice(5, 5, "", TEXT, 0),)  # `start` should be 0
    broken = dataclasses.replace(p, files=(dataclasses.replace(p.files[0], splices=bad),))
    assert records._upper_bound(broken, "lin-1", 10**12) is None  # pyright: ignore[reportPrivateUsage]
    assert not records.keeps_list(broken, "lin-1")
