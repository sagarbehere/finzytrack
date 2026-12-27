"""The matcher (`app.domain.match`; A-import B.2 "Matching", Part A "Finance meaning"; ADR-0027 and its amendments;
ADR-0028; JA-5, JA-16, JB-18; slice I5). Every amount, payee and id is invented (INV-23).

Spec for Import (`find`), from the owner's answer of 2026-12-27 ("Show, don't pair (Rec.)": "The matcher stops
pairing. For each line it lists every same-amount candidate within the window (ledger entries and other files' lines)
with the evidence: same ID, same date, payee likeness, and "this bank repeats IDs". Every line with a candidate is
flagged for you, and no line ever points at another as its one twin, so chains and wrong groups can't happen. Bulk
buttons work by evidence ("leave out lines with an identical candidate: same ID, amount and date")"), with the earlier
answers in force: "Same amount, else review", "Stricter exact", "Same date for all", "Flag them all". A line's
candidates, in its currency, are the postings given (its account's) and the lines of the import's other files: those
sharing a plain element (no `~dup`) within 30 days, any amount, and those of the same amount within the narrow window
(default 3 days), whatever their ids and payees. Evidence, strongest first: **identical** (a shared plain id the bank
does not repeat, the same amount, the same date; the bank repeats an id the call sees with a `~dup`, on two postings,
or on two lines of one file), **transfer** (a posting with no key whose transaction's other leg is keyed, the same
amount, the narrow window), **same_id** (a shared plain id otherwise), **nearby** (the same amount in the narrow
window). At most `MAX_LISTED` listed (identical, then transfer, then the rest by days with a shared id first on a
tie; the ledger first, then date, file, place), `total` all of them.

Spec for Reconcile (`pair`, ADR-0028: one to one; first-match pairing rejected): the ledger only; `matched` (a shared
plain id with the same amount and date, or a transfer leg), `probable` (the same amount in the window, payees alike),
`pair_to_check` (a shared id otherwise, or a crowded line left over); a rank-maximal matching (the most exact pairs,
then the most transfer pairs, then the most pairs).

**The bulk actions** (BL-1542 (2), A-import Part A; modelled here as `_left_out`, never by the matcher): "Leave out all
already in your ledger" leaves out the lines with an identical candidate in the ledger; "Leave out all already in this
import" the lines with an identical candidate in a file added before their own, so of the copies of one bank line the
first file's stays.
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from app.domain.match import (
    EVIDENCE,
    ID_SCAN,
    LIKENESS_CHARS,
    MAX_LISTED,
    MAX_PAIRS,
    PAYEE_ALIKE,
    WIDE_WINDOW_DAYS,
    WINDOW_DAYS,
    Candidate,
    Found,
    Item,
    KeyRow,
    Listing,
    Stopped,
    Thresholds,
    find,
    likeness,
    line_keys,
    pair,
    transfer_halves,
)
from app.importing.matching import file_numbers, signature

pytestmark = [pytest.mark.cap("CAP-IMP-DEDUPE"), pytest.mark.cap("CAP-IMP-TRANSFER-PAIR")]

D = date(2026, 3, 4)


def day(offset: int) -> date:
    return D + timedelta(days=offset)


def line(amount: str, offset: int = 0, payee: str = "CORNER BAKERY", *keys: str, currency: str = "EUR") -> Item:
    return Item(day(offset), Decimal(amount), currency, payee, keys)


def post(
    amount: str,
    offset: int = 0,
    payee: str = "Corner Bakery",
    *keys: str,
    legacy: tuple[str, ...] = (),
    other_leg_keyed: bool = False,
    currency: str = "EUR",
) -> Candidate:
    return Candidate(
        day(offset), Decimal(amount), currency, payee, frozenset((*keys, *legacy)), frozenset(legacy), other_leg_keyed
    )


def only(listed: list[Listing | None]) -> Listing:
    assert len(listed) == 1
    assert listed[0] is not None
    return listed[0]


def first(listed: list[Listing | None]) -> tuple[str, str | None, bool, bool, int]:
    """The one line's strongest candidate: (evidence, shared id, id repeated, same amount, days apart)."""
    s = only(listed).candidates[0]
    return (s.evidence, s.shared_id, s.id_repeated, s.same_amount, s.days_apart)


def one(found: list[Found | None]) -> Found:
    assert len(found) == 1
    assert found[0] is not None
    return found[0]


# --- identical: the same id (not repeated), amount and date ----------------------------------------------------------


def test_the_same_id_amount_and_date_is_identical() -> None:
    got = only(find([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.500", 0, "Y", "v1:ofx:F-1")]))
    (s,) = got.candidates
    assert (s.against, s.target, s.evidence, s.shared_id, s.id_repeated, s.same_amount, s.days_apart) == (
        "ledger",
        0,
        "identical",
        "key",
        False,
        True,
        0,
    )
    assert (got.strongest, got.total, got.total_exact) == ("identical", 1, True)


@pytest.mark.parametrize("offset", [1, -1, WINDOW_DAYS + 1, WIDE_WINDOW_DAYS, -WIDE_WINDOW_DAYS])
def test_the_same_id_and_amount_on_another_date_is_only_the_same_id(offset: int) -> None:
    # owner, 2026-12-27 ("Stricter exact"): a bank re-sending a line with a new date asks for one review
    assert first(find([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", offset, "Y", "v1:ofx:F-1")])) == (
        "same_id",
        "key",
        False,
        True,
        abs(offset),
    )
    legacy = find([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", offset, "Y", legacy=("v1:ofx:F-1",))])
    assert first(legacy)[:2] == ("same_id", "legacy")


@pytest.mark.parametrize("offset", [0, 18, -18, WIDE_WINDOW_DAYS])
def test_a_shared_key_with_another_amount_is_only_the_same_id(offset: int) -> None:
    # V-1 (owner, 2026-12-26: "Same amount, else review (Rec.)"): a bank reused the id for the rent
    got = first(find([line("-1450.00", 0, "LANDLORD", "v1:ofx:1")], [post("-12.50", offset, "BAKERY", "v1:ofx:1")]))
    assert got == ("same_id", "key", False, False, abs(offset))
    assert first(find([line("12.50", 0, "L", "v1:ofx:1")], [post("-12.50", offset, "B", "v1:ofx:1")]))[0] == "same_id"


def test_a_shared_key_past_the_wide_window_is_no_candidate() -> None:
    for offset in (WIDE_WINDOW_DAYS + 1, -WIDE_WINDOW_DAYS - 1):
        assert find([line("-1450.00", 0, "L", "v1:ofx:1")], [post("-12.50", offset, "B", "v1:ofx:1")]) == [None]
        assert find([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", offset, "Q", "v1:ofx:F-1")]) == [None]


def test_a_legacy_key_is_identical_and_says_so() -> None:
    got = find([line("-25.00", 0, "X", "v1:ofx:FIT-A001")], [post("-25.00", 0, legacy=("v1:ofx:FIT-A001",))])
    assert first(got)[:2] == ("identical", "legacy")


def test_a_dup_element_is_never_an_id() -> None:
    # a `~dup` element is a number chosen against what was held: never the same id, the amount alone may find it
    assert first(find([line("-3.00", 0, "C", "v1:h:abc~dup2")], [post("-3.00", 0, "O", "v1:h:abc~dup2")])) == (
        "nearby",
        None,
        False,
        True,
        0,
    )
    assert find([line("-3.00", 0, "COFFEE", "v1:h:abc")], [post("-9.00", 0, "Other", "v1:h:abc~dup2")]) == [None]
    assert find([line("-3.00", 0, "COFFEE", "v1:h:abc")], [post("-3.00", 9, "COFFEE", "v1:h:abc~dup2")]) == [None]


def test_a_posting_in_another_currency_is_never_a_candidate() -> None:
    assert find([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", 0, "X", "v1:ofx:F-1", currency="USD")]) == [
        None
    ]


# --- the bank repeats an id: never identical --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "posts",
    [
        [post("-5.00", 0, "KIOSK", "v1:ofx:0"), post("-9.00", 9, "SHOP", "v1:ofx:0~dup2")],  # a `~dup` in the ledger
        [post("-5.00", 0, "KIOSK", "v1:ofx:0"), post("-9.00", 9, "SHOP", "v1:ofx:0")],  # two postings hold it
        [post("-5.00", 0, "KIOSK", "v1:ofx:0"), post("-9.00", 9, "SHOP", legacy=("v1:ofx:0",))],  # a legacy one too
    ],
    ids=["dup-in-ledger", "two-postings", "legacy"],
)
def test_an_id_the_bank_repeats_is_never_identical(posts: list[Candidate]) -> None:
    got = only(find([line("-5.00", 0, "BAKERY", "v1:ofx:0")], posts))
    assert (got.candidates[0].evidence, got.candidates[0].id_repeated, got.candidates[0].target) == (
        "same_id",
        True,
        0,
    )


def test_an_id_its_own_file_repeats_is_never_identical() -> None:
    # p1_order's shape: one FITID on every line of a download; the second line of the file is `~dup2`
    lines = [line("-5.00", 0, "BAKERY", "v1:ofx:0"), line("-5.00", 0, "KIOSK", "v1:ofx:0~dup2")]
    got = find(lines, [post("-5.00", 0, "KIOSK", "v1:ofx:0")], files=[0, 0])
    assert [[(s.evidence, s.id_repeated) for s in g.candidates] if g else None for g in got] == [
        [("same_id", True)],
        [("nearby", False)],
    ]
    two = find(
        [line("-5.00", 0, "B", "v1:ofx:7"), line("-6.00", 1, "K", "v1:ofx:7")], [post("-5.00", 0, "B", "v1:ofx:7")]
    )
    assert two[0] is not None
    assert two[0].candidates[0].evidence == "same_id"  # two lines of one file (no `files`: one file) hold it


# --- a bank reference alone (ADR-0027 amendment of 2026-12-17; its date: "Same date for all (Rec.)") -----------------


def test_a_reference_alone_with_the_same_amount_and_date_is_identical() -> None:
    got = find([line("-500.00", 0, "RENT", "v1:h:1", "v1:upi:63")], [post("-500.00", 0, "Landlord", "v1:upi:63")])
    assert first(got)[:2] == ("identical", "reference")


@pytest.mark.parametrize(
    ("amount", "offset"),
    [("500.00", 0), ("-499.00", 0), ("-500.00", 1), ("-500.00", 3), ("-500.00", 4), ("-500.00", -20)],
    ids=["reversal", "other-amount", "one-day", "three-days", "four-days", "twenty-days-before"],
)
def test_a_reference_alone_otherwise_is_only_the_same_id(amount: str, offset: int) -> None:
    got = find([line("-500.00", 0, "RENT", "v1:h:1", "v1:upi:63")], [post(amount, offset, "L", "v1:upi:63")])
    assert first(got)[:2] == ("same_id", "reference")


# --- nearby: the same amount in the narrow window, whatever the ids and payees ----------------------------------------


def test_the_same_amount_inside_the_narrow_window_is_nearby() -> None:
    got = only(
        find(
            [line("-389.00", 0, "Honda Financial Services", "v1:h:x")], [post("-389.00", 0, "HONDA FINANCIAL SERVICES")]
        )
    )
    s = got.candidates[0]
    assert (s.evidence, s.shared_id, s.days_apart, s.likeness) == ("nearby", None, 0, 100)


@pytest.mark.parametrize("offset", [-WINDOW_DAYS, WINDOW_DAYS])
def test_the_narrow_windows_edges_are_inside(offset: int) -> None:
    assert first(find([line("-1.00", 0)], [post("-1.00", offset)]))[0] == "nearby"


@pytest.mark.parametrize("offset", [-WINDOW_DAYS - 1, WINDOW_DAYS + 1])
def test_one_day_past_the_narrow_window_is_no_candidate(offset: int) -> None:
    assert find([line("-1.00", 0)], [post("-1.00", offset)]) == [None]


def test_another_amount_is_no_candidate() -> None:
    assert find([line("-12.50", 0)], [post("-12.51", 0)]) == [None]
    assert find([line("-12.50", 0)], [post("12.50", 0)]) == [None]


def test_an_equal_amount_written_at_another_scale_is_the_same_amount() -> None:
    assert first(find([line("-12.5", 0)], [post("-12.500", 0)]))[0] == "nearby"


@pytest.mark.parametrize(
    ("line_keys_", "post_keys"),
    [(("v1:ofx:F-1",), ("v1:ofx:F-2",)), (("v1:h:1", "v1:upi:63"), ("v1:upi:64",)), (("v1:ofx:F-1",), ())],
    ids=["ofx", "upi", "none"],
)
@pytest.mark.parametrize("offset", [0, 1, -WINDOW_DAYS, WINDOW_DAYS])
def test_every_candidate_of_the_amount_in_the_window_is_nearby_whatever_its_id_and_payee(
    line_keys_: tuple[str, ...], post_keys: tuple[str, ...], offset: int
) -> None:
    # owner, 2026-12-27 ("Flag them all (Rec.)")
    got = find(
        [line("-3.00", 0, "POS 4411 SWIGGY", *line_keys_)], [post("-3.00", offset, "UPI/SWIGGY/BLR", *post_keys)]
    )
    assert first(got) == ("nearby", None, False, True, abs(offset))


def test_a_window_rule_key_is_used() -> None:
    t = Thresholds(window_days=0)
    assert find([line("-1.00", 0)], [post("-1.00", 1)], thresholds=t) == [None]
    assert first(find([line("-1.00", 0)], [post("-1.00", 0)], thresholds=t))[0] == "nearby"
    assert first(find([line("-1.00", 0)], [post("-1.00", 7)], thresholds=Thresholds(window_days=7)))[0] == "nearby"


@pytest.mark.parametrize(("window", "alike"), [(-1, 80), (31, 80), (3, -1), (3, 101)])
def test_thresholds_out_of_range_are_refused(window: int, alike: int) -> None:
    with pytest.raises(ValueError, match="must be from"):
        Thresholds(window, alike)


# --- the transfer counterpart (T11) -----------------------------------------------------------------------------------


def test_the_unkeyed_leg_of_a_keyed_transfer_is_a_transfer_candidate() -> None:
    got = find([line("-250.00", 2, "TRANSFER", "v1:h:t")], [post("-250.00", 0, "Savings", other_leg_keyed=True)])
    assert first(got) == ("transfer", None, False, True, 2)


@pytest.mark.parametrize(
    ("amount", "offset"), [("-250.01", 0), ("250.00", 0), ("-250.00", WINDOW_DAYS + 1)], ids=["amount", "sign", "days"]
)
def test_a_transfer_leg_otherwise_is_no_candidate(amount: str, offset: int) -> None:
    assert find([line("-250.00", 0, "T", "v1:h:t")], [post(amount, offset, "x", other_leg_keyed=True)]) == [None]


def test_a_keyed_leg_or_one_with_no_keyed_other_leg_is_only_nearby() -> None:
    assert (
        first(find([line("-250.00", 0, "T", "v1:h:t")], [post("-250.00", 0, "T", "v1:h:o", other_leg_keyed=True)]))[0]
        == "nearby"
    )
    assert first(find([line("-250.00", 0, "T", "v1:h:t")], [post("-250.00", 0, "T")]))[0] == "nearby"


def test_another_line_is_never_a_transfer() -> None:
    got = find([line("-1.00", 0, "B", "v1:h:y"), line("-1.00", 0, "B", "v1:h:x")], [], files=[0, 1])
    assert [g.strongest if g else None for g in got] == ["nearby", "nearby"]


# --- the list: every candidate, the strongest first, bounded, never silently empty -----------------------------------


def test_every_candidate_is_listed_identical_and_transfer_first_then_the_nearest() -> None:
    posts = [
        post("-3.00", 2, "Cafe"),  # nearby, 2 days
        post("-3.00", 0, "Cafe", other_leg_keyed=True),  # transfer
        post("-9.00", 12, "Cafe", "v1:upi:R"),  # same id (a reference), another amount
        post("-3.00", 0, "Cafe", "v1:ofx:C"),  # identical
        post("-3.00", -1, "Cafe"),  # nearby, 1 day
    ]
    got = only(find([line("-3.00", 0, "CAFE", "v1:ofx:C", "v1:upi:R")], posts))
    assert [(s.target, s.evidence) for s in got.candidates] == [
        (3, "identical"),
        (1, "transfer"),
        (4, "nearby"),
        (0, "nearby"),
        (2, "same_id"),
    ]
    assert (got.total, got.strongest) == (5, "identical")
    tie = only(
        find([line("-3.00", 0, "CAFE", "v1:ofx:C")], [post("-3.00", 1, "Cafe"), post("-3.00", 1, "Cafe", "v1:ofx:C")])
    )
    assert [s.target for s in tie.candidates] == [1, 0]  # one day each: the shared id first


def test_the_ledgers_candidates_come_before_the_imports_of_the_same_evidence_and_days() -> None:
    lines = [line("-3.00", 0, "CAFE", "v1:h:a"), line("-3.00", 0, "CAFE", "v1:h:b")]
    got = find(lines, [post("-3.00", 0, "Cafe")], files=[0, 1])
    assert got[0] is not None
    assert [(s.against, s.target) for s in got[0].candidates] == [("ledger", 0), ("session", 1)]


@pytest.mark.parametrize("crowd", [MAX_LISTED, MAX_LISTED + 1, 40])
def test_a_crowd_is_listed_to_the_bound_and_counted_whole(crowd: int) -> None:
    posts = [post("-3.00", (k % 7) - 3, f"Shop {k}") for k in range(crowd)]
    got = only(find([line("-3.00", 0, "SHOP", "v1:h:s")], posts))
    assert len(got.candidates) == min(crowd, MAX_LISTED)
    assert (got.total, got.total_exact) == (crowd, True)
    days = [s.days_apart for s in got.candidates]
    assert days == sorted(days)  # the nearest first


def test_an_identical_candidate_behind_a_crowd_is_listed_first() -> None:
    # 30 coffees of the amount that day, then the line's own entry: never hidden by the crowd
    posts = [post("-3.00", 0, f"ZZZZ {k:03d}", f"v1:ofx:P{k}") for k in range(30)]
    posts.append(post("-3.00", 0, "CORNER CAFE", "v1:ofx:MINE"))
    got = only(find([line("-3.00", 0, "CORNER CAFE", "v1:ofx:MINE")], posts))
    assert (got.candidates[0].evidence, got.candidates[0].target, got.total) == ("identical", 30, 31)


def test_a_candidate_found_by_id_and_by_amount_is_counted_once() -> None:
    posts = [post("-3.00", 1, "C", "v1:ofx:X"), post("-3.00", 2, "C"), post("-8.00", 20, "C", "v1:ofx:X")]
    got = only(find([line("-3.00", 0, "C", "v1:ofx:X")], posts))
    assert got.total == 3
    assert sorted(s.target for s in got.candidates) == [0, 1, 2]


def test_one_id_on_more_postings_than_the_scan_says_the_count_is_a_lower_bound() -> None:
    # a ledger whose bank wrote one id on hundreds of entries in a month (a v0.2.x `ofx_id` of 0)
    posts = [post(f"-{k + 10}.00", k % 25, "Shop", legacy=("v1:ofx:0",)) for k in range(ID_SCAN + 20)]
    got = only(find([line("-3.00", 0, "CAFE", "v1:ofx:0")], posts))
    assert got.total_exact is False
    assert got.total >= ID_SCAN
    assert len(got.candidates) == MAX_LISTED
    assert all(s.evidence == "same_id" and s.id_repeated for s in got.candidates)


def test_a_line_never_lists_a_line_of_its_own_file() -> None:
    lines = [line("-1.00", 0, "A", f"v1:h:a{i}") for i in range(10)] + [
        line("-1.00", 0, "B", f"v1:h:b{i}") for i in range(20)
    ]
    files = [0] * 10 + [1] * 20
    got = find(lines, [], files=files)
    for i, g in enumerate(got):
        assert g is not None
        assert all(files[s.target] != files[i] for s in g.candidates)
        assert g.total == (20 if i < 10 else 10)


def test_without_files_the_lines_are_never_each_others_candidates() -> None:
    assert find([line("-1.00", 0, "B", "v1:h:s"), line("-1.00", 0, "B", "v1:h:t")], []) == [None, None]


def test_no_line_points_at_one_twin_each_lists_the_other() -> None:
    # two copies of one coffee in two files: each lists the other (symmetric); nothing decides which is the copy
    lines = [line("-3.50", 0, "CAFE", "v1:h:c"), line("-3.50", 0, "CAFE", "v1:h:c")]
    got = find(lines, [], files=[0, 1])
    assert [[(s.target, s.evidence) for s in g.candidates] if g else None for g in got] == [
        [(1, "identical")],
        [(0, "identical")],
    ]


def test_a_stop_decides_nothing() -> None:
    lines = [line("-1.00", i % 5, "P", f"v1:h:{i}") for i in range(200)]
    posts = [post("-1.00", i % 5) for i in range(200)]
    with pytest.raises(Stopped):
        find(lines, posts, files=[i % 3 for i in range(200)], stopped=lambda: True)
    with pytest.raises(Stopped):
        pair(lines, posts, stopped=lambda: True)


# --- the brute force: every rule against the spec written out here ---------------------------------------------------


def _plains(es: object) -> set[str]:
    return {e for e in es if "~dup" not in e}  # type: ignore[attr-defined]


def _spec(
    lines: list[Item], files: list[int] | None, posts: list[Candidate], t: Thresholds
) -> list[tuple[list[tuple[object, ...]], int] | None]:
    """Each line's candidates by the module docstring's spec, written out here: (the listed (against, target,
    evidence, shared id, repeated, same amount, days), the total), or None."""
    fs = files if files is not None else [0] * len(lines)
    repeated: set[str] = set()
    for es in [x.elements for x in lines] + [tuple(c.elements) for c in posts]:
        repeated |= {e.split("~dup")[0] for e in es if "~dup" in e}
    held: dict[tuple[object, str], int] = {}
    for i, x in enumerate(lines):
        for e in _plains(x.elements):
            held[(fs[i], e)] = held.get((fs[i], e), 0) + 1
    for c in posts:
        for e in _plains(c.elements):
            held[("L", e)] = held.get(("L", e), 0) + 1
    repeated |= {e for (_w, e), n in held.items() if n > 1}
    out: list[tuple[list[tuple[object, ...]], int] | None] = []
    for i, x in enumerate(lines):
        found: list[tuple[tuple[object, ...], tuple[object, ...]]] = []
        targets: list[tuple[str, int, Candidate, int]] = [("ledger", j, c, 0) for j, c in enumerate(posts)]
        if files is not None:
            targets += [
                ("session", j, Candidate(y.day, y.amount, y.currency, y.payee, frozenset(y.elements)), fs[j])
                for j, y in enumerate(lines)
                if fs[j] != fs[i]
            ]
        for against, j, c, f in targets:
            if c.currency != x.currency:
                continue
            days = abs((x.day - c.day).days)
            same = c.amount == x.amount
            shared = _plains(x.elements) & _plains(c.elements)
            if shared and days <= WIDE_WINDOW_DAYS:
                kinds = {e.split(":")[1] for e in shared}
                basis = (
                    ("legacy" if shared <= c.legacy else "key")
                    if kinds - {"upi", "imps", "neft", "rrn"}
                    else "reference"
                )
                rep = shared <= repeated
                ev = "identical" if same and days == 0 and not rep else "same_id"
                found.append(
                    (
                        (min(EVIDENCE.index(ev), 2), days, EVIDENCE.index(ev), against != "ledger", c.day, f, j),
                        (against, j, ev, basis, rep, same, days),
                    )
                )
            elif same and days <= t.window_days:
                ev = "transfer" if against == "ledger" and not c.elements and c.other_leg_keyed else "nearby"
                found.append(
                    (
                        (min(EVIDENCE.index(ev), 2), days, EVIDENCE.index(ev), against != "ledger", c.day, f, j),
                        (against, j, ev, None, False, True, days),
                    )
                )
        found.sort(key=lambda g: g[0])
        out.append(([v for _k, v in found[:MAX_LISTED]], len(found)) if found else None)
    return out


def _seen(g: Listing | None) -> tuple[list[tuple[object, ...]], int] | None:
    if g is None:
        return None
    assert g.total_exact
    return (
        [
            (s.against, s.target, s.evidence, s.shared_id, s.id_repeated, s.same_amount, s.days_apart)
            for s in g.candidates
        ],
        g.total,
    )


_POOL = ("v1:ofx:A", "v1:ofx:B", "v1:ofx:A~dup2", "v1:upi:R", "v1:h:x")
_elements = st.lists(st.sampled_from(_POOL), max_size=2, unique=True)
_days = st.sampled_from([0, 1, 2, 3, 4, 12, 31])
_lines = st.lists(
    st.tuples(_days, st.sampled_from(["-1.00", "-2.00"]), _elements, st.sampled_from(["P", "Q"]), st.integers(0, 2)),
    max_size=5,
)
_posts = st.lists(
    st.tuples(
        _days,
        st.sampled_from(["-1.00", "-2.00"]),
        _elements,
        st.booleans(),
        st.booleans(),
        st.sampled_from(["EUR", "EUR", "USD"]),
    ),
    max_size=4,
)


@settings(max_examples=500, deadline=None)
@given(_lines, _posts, st.sampled_from([0, 1, 3]), st.booleans())
def test_every_line_lists_its_candidates_by_the_spec(
    lines_spec: list[tuple[int, str, list[str], str, int]],
    posts_spec: list[tuple[int, str, list[str], bool, bool, str]],
    window: int,
    with_files: bool,
) -> None:
    # never silently new, no pairing: each line's list is the spec's, whatever the other lines'
    lines = [line(a, d, p, *ks) for d, a, ks, p, _f in lines_spec]
    files = [f for *_rest, f in lines_spec] if with_files else None
    posts = [
        post(a, d, "P", *([] if lg else ks), legacy=tuple(ks) if lg else (), other_leg_keyed=o, currency=c)
        for d, a, ks, o, lg, c in posts_spec
    ]
    t = Thresholds(window_days=window)
    got = find(lines, posts, files=files, thresholds=t)
    assert [_seen(g) for g in got] == _spec(lines, files, posts, t)
    for i, g in enumerate(got):
        for s in g.candidates if g else ():
            other = posts[s.target].payee if s.against == "ledger" else lines[s.target].payee
            assert s.likeness == likeness(lines[i].payee, other)


@settings(max_examples=200, deadline=None)
@given(
    st.lists(
        st.lists(
            st.tuples(st.integers(0, 5), st.sampled_from(["-1.00", "-2.00"]), st.sampled_from(["A", "B", "C"])),
            min_size=1,
            max_size=3,
        ),
        min_size=1,
        max_size=3,
    ),
    st.permutations(range(3)),
)
def test_the_order_files_are_added_never_changes_a_lines_list(
    files_spec: list[list[tuple[int, str, str]]], perm: list[int]
) -> None:
    files = [[line(a, d, p, f"v1:ofx:{p}{d}") for d, a, p in f] for f in files_spec]
    assume(len({signature(f) for f in files}) == len(files))
    order = [k for k in perm if k < len(files)]

    def outcome(seq: list[int]) -> dict[tuple[int, int], object]:
        items = [x for k in seq for x in files[k]]
        who = [(k, p) for k in seq for p in range(len(files[k]))]
        added = [n for n, k in enumerate(seq) for _ in files[k]]
        got = find(items, [post("-1.00", 2, "A", "v1:ofx:A2")], files=file_numbers(items, added))
        return {
            who[i]: None
            if g is None
            else (
                g.total,
                [(s.against, s.target if s.against == "ledger" else who[s.target], s.evidence) for s in g.candidates],
            )
            for i, g in enumerate(got)
        }

    assert outcome(order) == outcome(list(range(len(files))))


# --- the bulk actions by evidence (BL-1542 (2)) never remove a real purchase -----------------------------------------


def _left_out(got: list[Listing | None], added: list[int]) -> set[int]:
    """The lines "Leave out all already in your ledger" and "Leave out all already in this import" leave out: an
    identical candidate in the ledger, or in a file added before the line's own."""
    out: set[int] = set()
    for i, g in enumerate(got):
        for s in g.candidates if g else ():
            if s.evidence == "identical" and (s.against == "ledger" or added[s.target] < added[i]):
                out.add(i)
    return out


def _import(
    downloads: list[list[tuple[KeyRow, str]]], ledger: list[tuple[Candidate, str]]
) -> tuple[list[Item], list[str], list[int], list[Listing | None]]:
    """The downloads parsed in their order as Import does (each keyed against what the ledger and the import hold),
    then listed: (the lines, each line's real purchase, the order its file was added, the lists)."""
    held = {e for c, _r in ledger for e in c.elements}
    items: list[Item] = []
    real: list[str] = []
    added: list[int] = []
    for n, rows in enumerate(downloads):
        keys = line_keys([r for r, _w in rows], held)
        for (r, who), k in zip(rows, keys, strict=True):
            items.append(Item(r.day, r.amount, r.currency, r.description, k))
            real.append(who)
            added.append(n)
            held.update(k)
    got = find(items, [c for c, _r in ledger], files=file_numbers(items, added))
    return items, real, added, got


def _check_bulk(downloads: list[list[tuple[KeyRow, str]]], ledger: list[tuple[Candidate, str]]) -> None:
    for seq in (downloads, downloads[::-1]):
        items, real, added, got = _import(seq, ledger)
        assert [_seen(g) for g in got] == _spec(
            items, file_numbers(items, added), [c for c, _r in ledger], Thresholds()
        )
        out = _left_out(got, added)
        kept = {real[i] for i in range(len(items)) if i not in out}
        in_ledger = {r for _c, r in ledger}
        assert set(real) - in_ledger <= kept, "a real purchase was left out by a bulk action"
        for i in range(len(items)):  # a line whose purchase has another line or posting is flagged: never silently new
            others = [j for j in range(len(items)) if j != i and real[j] == real[i] and added[j] != added[i]]
            if others or real[i] in in_ledger:
                assert got[i] is not None


def ofx_row(amount: str, payee: str, d: int, fitid: str) -> KeyRow:
    return KeyRow(date(2026, 3, d), Decimal(amount), "EUR", payee, ofx=fitid)


def csv_row(amount: str, payee: str, d: int) -> KeyRow:
    return KeyRow(date(2026, 3, d), Decimal(amount), "EUR", payee)


@pytest.mark.parametrize(
    ("a", "b"),
    [([10, 11], [10, 11]), ([8, 10, 12], [10, 12, 14]), ([8, 10], [10, 11])],
    ids=["same-twice", "rolling", "overlap-one"],
)
def test_overlapping_csv_downloads_keep_every_real_coffee(a: list[int], b: list[int]) -> None:
    # RT2-1 (the data-safety red team's probes 7 and 7b)
    _check_bulk(
        [[(csv_row("-3.50", "CAFE", d), f"c{d}") for d in a], [(csv_row("-3.50", "CAFE", d), f"c{d}") for d in b]], []
    )


def test_two_coffees_with_their_own_fitids_in_one_file_read_twice_keep_both() -> None:
    rows = [(ofx_row("-3.50", "CAFE", 10, "F1"), "c1"), (ofx_row("-3.50", "CAFE", 10, "F2"), "c2")]
    _check_bulk([rows, rows], [])
    _items, _real, added, got = _import([rows, rows], [])
    assert _left_out(got, added) == {2, 3}  # the second file's copies; the first file's lines stay


@pytest.mark.parametrize(
    ("downloads", "ledger"),
    [
        (  # P1: a constant FITID, a morning and an evening download of one day
            [
                [(ofx_row("-5.00", "KIOSK", 10, "0"), "kiosk")],
                [(ofx_row("-5.00", "BAKERY", 10, "0"), "bakery"), (ofx_row("-5.00", "KIOSK", 10, "0"), "kiosk")],
            ],
            [],
        ),
        (  # P2: the same, longer, newest first
            [
                [
                    (ofx_row("-5.00", "KIOSK", 10, "0"), "kiosk"),
                    *((ofx_row("-12.00", "SHOP", d, "0"), f"s{d}") for d in (9, 6, 3)),
                ],
                [
                    (ofx_row("-5.00", "BAKERY", 10, "0"), "bakery"),
                    (ofx_row("-5.00", "KIOSK", 10, "0"), "kiosk"),
                    *((ofx_row("-12.00", "SHOP", d, "0"), f"s{d}") for d in (9, 6, 3)),
                ],
            ],
            [],
        ),
        (  # P3: the ledger holds the kiosk (saved as v1:ofx:0); the evening download
            [[(ofx_row("-5.00", "BAKERY", 10, "0"), "bakery"), (ofx_row("-5.00", "KIOSK", 10, "0"), "kiosk")]],
            [(Candidate(date(2026, 3, 10), Decimal("-5.00"), "EUR", "KIOSK", frozenset({"v1:ofx:0"})), "kiosk")],
        ),
        (  # P4: FITID = date and amount
            [
                [(ofx_row("-5.00", "KIOSK", 10, "20260310-5"), "kiosk")],
                [
                    (ofx_row("-5.00", "BAKERY", 10, "20260310-5"), "bakery"),
                    (ofx_row("-5.00", "KIOSK", 10, "20260310-5"), "kiosk"),
                ],
            ],
            [],
        ),
        (  # C1: FITIDs renumbered per download
            [
                [(ofx_row("-12.00", "SHOP", d, f"A{d}"), f"s{d}") for d in (3, 6, 9, 12)],
                [(ofx_row("-12.00", "SHOP", d, f"B{d}"), f"s{d}") for d in (3, 6, 9, 12)],
            ],
            [],
        ),
        (  # C2: a CSV and an OFX of one statement
            [
                [(csv_row("-12.00", "SHOP", d), f"s{d}") for d in (3, 6, 9, 12)],
                [(ofx_row("-12.00", "SHOP", d, f"F{d}"), f"s{d}") for d in (3, 6, 9, 12)],
            ],
            [],
        ),
        (  # C3: a constant FITID, two downloads in the same order
            [
                [
                    (ofx_row("-40.00", "RENT", 1, "0"), "rent"),
                    *((ofx_row("-12.00", "SHOP", d, "0"), f"s{d}") for d in (3, 6, 9, 12)),
                ]
            ]
            * 2,
            [],
        ),
    ],
    ids=["P1", "P2", "P3", "P4", "C1", "C2", "C3"],
)
def test_the_red_teams_shapes_list_every_candidate_and_never_lose_a_purchase(
    downloads: list[list[tuple[KeyRow, str]]], ledger: list[tuple[Candidate, str]]
) -> None:
    # H1 (p1_order: a bank that reuses ids, two real purchases of one day and amount in another order) and H2 (p2_chain:
    # chains of possible duplicates across two downloads): every line lists its candidates, no line points at one twin,
    # and the bulk actions by evidence never leave out a real purchase
    _check_bulk(downloads, ledger)


def test_a_reused_id_with_new_coffees_is_never_identical() -> None:
    # DR-2's probe A: the ledger holds 0, 0~dup2, 0~dup3; a download brings the grocer again and two new coffees
    ledger = [
        post("-3.50", -1, "Cafe", "v1:ofx:0"),
        post("-3.50", 6, "Cafe", "v1:ofx:0~dup2"),
        post("-100.00", 16, "Grocer", "v1:ofx:0~dup3"),
    ]
    rows = [
        KeyRow(day(16), Decimal("-100.00"), "EUR", "GROCER", ofx="0"),
        KeyRow(day(29), Decimal("-3.50"), "EUR", "CAFE", ofx="0"),
    ]
    keys = line_keys(rows, frozenset(e for c in ledger for e in c.elements))
    items = [Item(r.day, r.amount, "EUR", r.description, k) for r, k in zip(rows, keys, strict=True)]
    got = find(items, ledger, files=[0, 0])
    assert all(s.evidence != "identical" for g in got if g for s in g.candidates)
    assert got[0] is not None
    # the grocer: the same amount that day first, then the id the bank repeats 17 days before
    assert [(c.target, c.evidence, c.days_apart) for c in got[0].candidates] == [(2, "nearby", 0), (0, "same_id", 17)]
    assert got[0].strongest == "same_id"


@pytest.mark.parametrize("seed", range(4))
def test_leaving_out_by_evidence_keeps_every_real_line_once(seed: int) -> None:
    # the verifier's recovery oracle (round 4): real purchases, overlapping downloads (each a window of the real list,
    # one unique id per line), some already in the ledger. After both bulk actions every real purchase not in the
    # ledger is kept exactly once and none in the ledger is kept
    rnd = random.Random(seed)  # noqa: S311 (test data)
    for _trial in range(150):
        n = rnd.randint(2, 14)
        real = sorted(
            (date(2026, 3, 1) + timedelta(days=rnd.randint(0, 10)), rnd.choice(["-3.5", "-3.5", "-7"]))
            for _ in range(n)
        )
        kind = rnd.choice(["ofx", "h"])
        keys = [f"v1:{kind}:{k:08x}" for k in range(n)]
        downloads: list[list[int]] = []
        for _ in range(rnd.randint(1, 4)):
            lo = rnd.randint(0, n - 1)
            downloads.append(list(range(lo, rnd.randint(lo, n - 1) + 1)))
        rnd.shuffle(downloads)
        inl = set(rnd.sample(range(n), rnd.randint(0, n // 3)))
        ledger = [Candidate(real[k][0], Decimal(real[k][1]), "EUR", "CAFE", frozenset({keys[k]})) for k in sorted(inl)]
        items: list[Item] = []
        who: list[int] = []
        added: list[int] = []
        for f, ks in enumerate(downloads):
            for k in ks:
                items.append(Item(real[k][0], Decimal(real[k][1]), "EUR", "CAFE", (keys[k],)))
                who.append(k)
                added.append(f)
        got = find(
            items, ledger, files=file_numbers(items, added), thresholds=Thresholds(window_days=rnd.choice([0, 1, 3]))
        )
        out = _left_out(got, added)
        kept = sorted(who[i] for i in range(len(items)) if i not in out)
        assert kept == sorted(set(who) - inl)


# --- Reconcile: one pair per line, the ledger only (ADR-0028) ---------------------------------------------------------


def test_reconcile_calls_an_identical_pair_matched_and_a_transfer_leg_matched() -> None:
    assert one(pair([line("-1.00", 0, "X", "v1:ofx:F")], [post("-1.00", 0, "X", "v1:ofx:F")])).kind == "matched"
    f = one(pair([line("-250.00", 2, "TRANSFER", "v1:h:t")], [post("-250.00", 0, "x", other_leg_keyed=True)]))
    assert (f.kind, f.basis) == ("matched", "transfer")  # JA-5


@pytest.mark.parametrize("offset", [1, -WIDE_WINDOW_DAYS])
def test_reconcile_calls_a_shared_id_otherwise_a_pair_to_check(offset: int) -> None:
    f = one(pair([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", offset, "Y", "v1:ofx:F-1")]))
    assert (f.kind, f.basis) == ("pair_to_check", "key")
    r = one(pair([line("-500.00", 0, "RENT", "v1:h:1", "v1:upi:63")], [post("500.00", 0, "L", "v1:upi:63")]))
    assert (r.kind, r.basis) == ("pair_to_check", "reference")


def test_in_reconcile_a_pair_by_amount_counts_only_when_the_payees_are_alike() -> None:
    r = one(pair([line("-16.00", 1, "Corner Bakery")], [post("-16.00", 0, "CORNER BAKERY")]))
    assert (r.kind, r.basis) == ("probable", "amount")
    assert pair([line("-16.00", 1, "Corner Bakery")], [post("-16.00", 0, "City Gym")]) == [None]


def test_the_alike_threshold_is_a_rule_key() -> None:
    a, b = "Corner Bakery", "Corner Bakes"
    assert (
        one(pair([line("-1.00", 0, a)], [post("-1.00", 0, b)], thresholds=Thresholds(payee_alike=95))).kind
        == "probable"
    )
    assert pair([line("-1.00", 0, a)], [post("-1.00", 0, b)], thresholds=Thresholds(payee_alike=96)) == [None]
    assert Thresholds().payee_alike == PAYEE_ALIKE == 80


def test_a_not_alike_pair_takes_no_posting_in_reconcile() -> None:
    found = pair([line("-5.00", 0, "City Gym"), line("-5.00", 1, "Corner Bakery")], [post("-5.00", 0, "Corner Bakery")])
    assert found[0] is None
    assert found[1] is not None
    assert found[1].kind == "probable"


def test_two_identical_lines_never_both_take_one_posting() -> None:
    r = pair([line("-3.00", 0, "COFFEE"), line("-3.00", 0, "COFFEE")], [post("-3.00", 0, "COFFEE")])
    assert [f is not None for f in r] == [True, False]  # Reconcile's leftover: one line the ledger lacks


def test_an_exact_pair_wins_over_a_closer_possible_one() -> None:
    found = pair(
        [line("-3.00", 0, "COFFEE", "v1:h:a"), line("-3.00", 0, "COFFEE", "v1:ofx:F-1")],
        [post("-3.00", 0, "COFFEE", "v1:ofx:F-1")],
    )
    assert [(f.kind, f.target) if f else None for f in found] == [None, ("matched", 0)]


def test_the_closest_date_then_the_most_alike_payee_wins() -> None:
    posts = [post("-3.00", 2, "COFFEE"), post("-3.00", 1, "TOTALLY UNRELATED"), post("-3.00", 1, "COFFEE")]
    assert one(pair([line("-3.00", 0, "COFFEE")], posts, thresholds=Thresholds(payee_alike=0))).target == 2


def test_as_many_lines_as_possible_are_paired() -> None:
    # A (03-04) and B (03-06); postings P1 (03-05) and P2 (03-02). Greedy by date gives A-P1 and leaves B with nothing
    found = pair([line("-10.00", 0, "X"), line("-10.00", 2, "X")], [post("-10.00", 1, "X"), post("-10.00", -2, "X")])
    assert [f.target if f else None for f in found] == [1, 0]


def test_transfer_legs_are_a_maximum_matching_too() -> None:
    lines = [line("-250.00", 0, "TRANSFER", "v1:h:a"), line("-250.00", 2, "TRANSFER", "v1:h:b")]
    posts = [post("-250.00", 2, "x", other_leg_keyed=True), post("-250.00", 5, "x", other_leg_keyed=True)]
    assert [(f.basis, f.target) if f else None for f in pair(lines, posts)] == [("transfer", 0), ("transfer", 1)]


def test_exact_pairs_are_a_maximum_matching_too() -> None:
    lines = [line("-5.00", 0, "P", "v1:ofx:A"), line("-5.00", 0, "P", "v1:ofx:B")]
    posts = [post("-5.00", 0, "P", "v1:ofx:A", "v1:ofx:B"), post("-5.00", 0, "P", "v1:ofx:A")]
    assert [(f.kind, f.target) if f else None for f in pair(lines, posts)] == [("matched", 1), ("matched", 0)]


@pytest.mark.parametrize(
    ("lines", "posts"),
    [
        (
            [line("-1.00", 1, "A", "v1:ofx:A"), line("-1.00", 3, "A"), line("-1.00", 1, "A", "v1:ofx:C")],
            [
                post("-2.00", 0, "A", "v1:ofx:A"),
                post("-1.00", 1, "A", "v1:ofx:A", "v1:upi:R", "v1:ofx:C"),
                post("-2.00", 0, "A", "v1:ofx:C", "v1:ofx:B"),
                post("-1.00", 1, "A", "v1:ofx:C"),
            ],
        ),
        (
            [line("-2.00", 1, "A", "v1:upi:R"), line("-2.00", 1, "A", "v1:ofx:B", "v1:ofx:C"), line("-2.00", -3, "A")],
            [
                post("-1.00", -2, "A", "v1:ofx:C", "v1:ofx:A"),
                post("-2.00", 1, "A", "v1:ofx:C", "v1:upi:R", "v1:ofx:B"),
                post("-2.00", 1, "A", "v1:ofx:C", "v1:ofx:A"),
            ],
        ),
        (
            [
                line("-1.00", -1, "A", "v1:ofx:A", "v1:ofx:C"),
                line("-1.00", -3, "A", "v1:ofx:A"),
                line("-1.00", 0, "A"),
                line("-1.00", -3, "A", "v1:ofx:A", "v1:ofx:B"),
                line("-1.00", -1, "A"),
                line("-2.00", -2, "A", "v1:ofx:C", "v1:upi:R"),
            ],
            [
                post("-1.00", -2, "A", "v1:ofx:C", other_leg_keyed=True),
                post("-1.00", -1, "A", "v1:upi:R", "v1:ofx:C"),
                post("-2.00", -3, "A", "v1:ofx:A"),
                post("-2.00", -2, "A", "v1:ofx:A", "v1:ofx:C", other_leg_keyed=True),
                post("-1.00", -3, "A", "v1:ofx:A", "v1:ofx:B"),
                post("-1.00", -2, "A"),
            ],
        ),
    ],
    ids=["shared-candidate", "line-with-two", "odd-odd-pair"],
)
def test_more_pairs_never_cost_an_exact_one(lines: list[Item], posts: list[Candidate]) -> None:
    # fix round 1's three fuzz-found cases (one per step of Irving et al.), against the brute force
    _check_pairs(lines, posts)


_TIER = {"exact": 0, "transfer": 1, "possible": 2}


def _pair_tier(x: Item, c: Candidate, t: Thresholds) -> int | None:
    """One pair's tier by Reconcile's spec, written out here."""
    if x.currency != c.currency:
        return None
    days = abs((x.day - c.day).days)
    if _plains(x.elements) & _plains(c.elements) and days <= WIDE_WINDOW_DAYS:
        return _TIER["exact"] if x.amount == c.amount and days == 0 else _TIER["possible"]
    if x.amount != c.amount or days > t.window_days:
        return None
    if not c.elements and c.other_leg_keyed:
        return _TIER["transfer"]
    return _TIER["possible"] if likeness(x.payee, c.payee) >= t.payee_alike else None


def _tier_of(f: Found) -> int:
    if f.kind == "matched":
        return _TIER["transfer"] if f.basis == "transfer" else _TIER["exact"]
    return _TIER["possible"]


def _check_pairs(lines: list[Item], posts: list[Candidate], t: Thresholds | None = None) -> None:
    t = t or Thresholds()
    found = pair(lines, posts, thresholds=t)
    counts = [0, 0, 0]
    taken: list[int] = []
    for i, f in enumerate(found):
        if f is None:
            continue
        assert not f.shared  # small inputs: no crowd
        tier = _pair_tier(lines[i], posts[f.target], t)
        assert tier is not None
        assert tier == _tier_of(f)
        counts[tier] += 1
        taken.append(f.target)
    assert len(taken) == len(set(taken))  # one to one
    options = [[(j, k) for j, p in enumerate(posts) if (k := _pair_tier(x, p, t)) is not None] for x in lines]
    best = (0, 0, 0)

    def go(i: int, used: frozenset[int], e: int, tr: int, a: int) -> None:
        nonlocal best
        if i == len(lines):
            best = max(best, (e, tr, a))
            return
        go(i + 1, used, e, tr, a)
        for j, k in options[i]:
            if j not in used:
                go(i + 1, used | {j}, e + (k == 0), tr + (k == 1), a + 1)

    go(0, frozenset(), 0, 0, 0)
    assert (counts[0], counts[1], sum(counts)) == best


@settings(max_examples=400, deadline=None)
@given(
    st.lists(
        st.tuples(st.integers(0, 4), st.sampled_from(["-1.00", "-2.00"]), _elements, st.sampled_from(["P", "Q"])),
        max_size=4,
    ),
    st.lists(
        st.tuples(
            st.integers(0, 4),
            st.sampled_from(["-1.00", "-2.00"]),
            _elements,
            st.booleans(),
            st.sampled_from(["P", "Q"]),
        ),
        max_size=3,
    ),
)
def test_reconcile_keeps_the_tiers_order_and_pairs_the_most(
    lines_spec: list[tuple[int, str, list[str], str]], posts_spec: list[tuple[int, str, list[str], bool, str]]
) -> None:
    lines = [line(a, d, p, *ks) for d, a, ks, p in lines_spec]
    posts = [post(a, d, p, *ks, other_leg_keyed=o) for d, a, ks, o, p in posts_spec]
    _check_pairs(lines, posts)


def test_a_crowd_of_like_lines_meets_a_crowd_of_like_postings_one_to_one() -> None:
    # R2-4: 20 identical statement lines and 20 identical hand-typed postings on one day: no false "missing"
    got = pair(
        [line("-3.00", 0, "COFFEE", f"v1:h:{k}") for k in range(20)], [post("-3.00", 0, "Coffee") for _ in range(20)]
    )
    assert all(f is not None and not f.shared for f in got)
    assert sorted(f.target for f in got if f is not None) == list(range(20))


def test_an_exact_partner_is_found_behind_a_crowd_of_its_ids_other_lines() -> None:
    posts = [post(f"-{k + 10}.00", 0, "Shop", legacy=("v1:ofx:0",)) for k in range(20)]
    posts += [post("-3.00", 0, "Coffee", f"v1:ofx:0~dup{k + 2}") for k in range(20)]
    posts.append(post("-3.00", 0, "Coffee", legacy=("v1:ofx:0",)))
    f = one(pair([line("-3.00", 0, "COFFEE", "v1:ofx:0")], posts))
    assert (f.kind, f.target, f.shared) == ("matched", 40, False)


def test_a_crowded_line_still_reads_its_nearest_candidates() -> None:
    posts = [post("-1.00", -1) for _ in range(20)] + [post("-1.00", 0)] + [post("-1.00", 1) for _ in range(20)]
    f = one(pair([line("-1.00", 0)], posts))
    assert (f.target, f.days_apart, f.shared) == (20, 0, False)


def test_a_line_with_few_candidates_is_never_shared() -> None:
    found = pair(
        [line("-1.00", 0, "SHOP", f"v1:h:{i}") for i in range(MAX_PAIRS)],
        [post("-1.00", 0, "Shop") for _ in range(MAX_PAIRS)],
    )
    assert all(f is not None and not f.shared for f in found)


def test_in_reconcile_only_a_crowded_line_left_over_is_a_pair_to_check() -> None:
    n = 2 * MAX_PAIRS + 3
    r = pair(
        [line("-1.00", 0, f"SHOP {i}") for i in range(n)],
        [post("-1.00", 0, f"Shop {i}") for i in range(n - 2)],
        thresholds=Thresholds(payee_alike=0),
    )
    assert sum(f is not None and not f.shared for f in r) == n - 2
    assert sum(f is not None and f.shared and f.kind == "pair_to_check" for f in r) == 2


# --- payee likeness ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "low", "high"),
    [
        ("Honda Financial Services", "HONDA FINANCIAL SERVICES", 100, 100),
        ("Corner Bakery", "CORNER BAKERY 0042 AMSTERDAM", 100, 100),  # partial_ratio: one inside the other
        ("Bakery Corner", "corner bakery", 100, 100),  # token_sort_ratio
        ("Corner Bakery", "City Gym", 0, 60),
        ("", "Corner Bakery", 0, 0),
        ("Corner Bakery", "", 0, 0),
    ],
)
def test_payee_likeness_is_v03s_best_of_four(a: str, b: str, low: int, high: int) -> None:
    assert low <= likeness(a, b) <= high


def test_likeness_is_rounded_down() -> None:
    # partial_ratio("corner bakery", "corner bakes") is 95.65...: shown as 95, never 96 (rounded) or 88 (ratio)
    assert likeness("Corner Bakery", "Corner Bakes") == 95


def test_likeness_reads_only_the_first_characters() -> None:
    head = "corner bakery amsterdam central station shop 42 card 1234 visa"[:LIKENESS_CHARS].ljust(LIKENESS_CHARS, "x")
    assert likeness(head + "a" * 5000, head + "b" * 5000) == 100
    assert likeness("a" * LIKENESS_CHARS, "b" * LIKENESS_CHARS) < 10


# --- the direct transfer within one import (Flow 2; wired by part 2, BL-1529) -----------------------------------------


def test_the_direct_transfers_other_half_is_listed() -> None:
    lines = [line("-500.00", 0, "CARD PAYMENT"), line("500.00", 2, "PAYMENT THANK YOU")]
    assert transfer_halves(
        lines, ["Assets:Checking", "Liabilities:Card"], [frozenset({"Liabilities:Card"}), frozenset()]
    ) == [(), (0,)]


def test_when_each_names_the_other_each_lists_the_other() -> None:
    # never paired: no rule says which one stays (owner, 2026-12-27: "Show, don't pair (Rec.)")
    lines = [line("-500.00", 2, "CARD PAYMENT"), line("500.00", 0, "PAYMENT")]
    cats = [frozenset({"Liabilities:Card"}), frozenset({"Assets:Checking"})]
    assert transfer_halves(lines, ["Assets:Checking", "Liabilities:Card"], cats) == [(1,), (0,)]


@pytest.mark.parametrize(
    ("amount", "offset", "cats"),
    [
        ("500.01", 2, frozenset({"Liabilities:Card"})),
        ("-500.00", 2, frozenset({"Liabilities:Card"})),
        ("500.00", WINDOW_DAYS + 1, frozenset({"Liabilities:Card"})),
        ("500.00", 2, frozenset({"Assets:Transfer"})),
    ],
    ids=["amount", "sign", "days", "holding-account"],
)
def test_otherwise_no_transfer_half(amount: str, offset: int, cats: frozenset[str]) -> None:
    lines = [line("-500.00", 0, "A"), line(amount, offset, "B")]
    assert transfer_halves(lines, ["Assets:Checking", "Liabilities:Card"], [cats, frozenset()]) == [(), ()]


def test_every_other_half_is_listed_the_nearest_first() -> None:
    lines = [line("-500.00", 0, "A"), line("500.00", 2, "B"), line("500.00", 1, "C"), line("-500.00", 1, "D")]
    accounts = ["Assets:Checking", "Liabilities:Card", "Liabilities:Card", "Assets:Checking"]
    cats: list[frozenset[str]] = [
        frozenset({"Liabilities:Card"}),
        frozenset(),
        frozenset(),
        frozenset({"Liabilities:Card"}),
    ]
    assert transfer_halves(lines, accounts, cats) == [(), (3, 0), (3, 0), ()]
