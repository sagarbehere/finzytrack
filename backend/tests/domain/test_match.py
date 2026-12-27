"""The import matcher (`app.domain.match.match`; A-import B.2 "Matching", Part A "Finance meaning"; ADR-0027 and its
amendments; ADR-0028; JA-5, JA-16, JB-18; slice I5). Every amount, payee and id is invented (INV-23).

Spec, from the design as amended by the owner (2026-12-27, S1510 fix round 2: "Stricter exact (Rec.)": "One matching
over all the import's lines and the ledger together (no file order), so no line ever loses a flag. \"Already in your
ledger\" needs the same ID, the same amount AND the same date. Anything near (same amount within the window, ~dup keys,
a changed ID scheme with a payee that looks alike, i.e. v0.3's same-day rule) becomes a possible duplicate for you to
review. Exact candidates are never cut by the 16-candidate bound, and legacy source_account is checked against the
entry's real legs."): a line matches a posting on its account (the caller gives only those) or a line of another file
of the import, in its currency. **Exact**: a shared plain element (no `~dup`; a legacy key included), the same amount
and the same date. **The same id otherwise** (another amount, owner 2026-12-26: "Same amount, else review (Rec.)"; or
another date) within 30 days: possible (reconcile: a pair to check). **Transfer counterpart**: a posting with no key
of its own whose transaction's other leg is keyed, same amount, narrow window. **Possible by amount**: the same amount
within the narrow window (default 3 days), unless both carry differing ids of one kind (`ofx` or a bank reference; an
id and its `~dup` are one id). **Possible by payee**: differing ids, same amount, same date, payees alike (default 80).
**One assignment** over the import's lines and the ledger, a maximum matching that keeps the tiers' order (the most
exact pairs, then the most transfer pairs, then the most lines matched); a line points at a posting or at a line of
another file before it in one order (date, then the file's number, then its place in its file), so the files' order of
adding never matters. **Never silently new**: a line left without a pair that has a candidate (other than a line whose
chain of pairs ends at it) is a possible duplicate of its best one (`shared`). **Reconcile mode**: exact and transfer
are `matched`, a possible pair `probable` only when the payees are alike, else nothing; only a crowded line left over
is a pair to check.
"""

from __future__ import annotations

import itertools
from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from app.domain.match import (
    LIKENESS_CHARS,
    MAX_PAIRS,
    PAYEE_ALIKE,
    WIDE_WINDOW_DAYS,
    WINDOW_DAYS,
    Candidate,
    Found,
    Item,
    KeyRow,
    Mode,
    Stopped,
    Thresholds,
    likeness,
    line_keys,
    match,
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


def one(found: list[Found | None]) -> Found:
    assert len(found) == 1
    assert found[0] is not None
    return found[0]


# --- exact: the same id, amount and date ------------------------------------------------------------------------------


def test_the_same_id_amount_and_date_is_exact() -> None:
    f = one(match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.500", 0, "Y", "v1:ofx:F-1")]))
    assert (f.kind, f.against, f.target, f.days_apart, f.basis, f.shared) == ("exact", "ledger", 0, 0, "key", False)


@pytest.mark.parametrize("offset", [1, -1, WINDOW_DAYS + 1, WIDE_WINDOW_DAYS, -WIDE_WINDOW_DAYS])
def test_the_same_id_and_amount_on_another_date_is_only_possible(offset: int) -> None:
    # owner, 2026-12-27: "a bank re-sending a line weeks later with a new date asks for one review click instead of
    # being skipped"
    f = one(match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", offset, "Y", "v1:ofx:F-1")]))
    assert (f.kind, f.basis, f.days_apart) == ("possible", "key", abs(offset))
    r = one(
        match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", offset, "Y", "v1:ofx:F-1")], mode="reconcile")
    )
    assert r.kind == "pair_to_check"
    legacy = one(match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", offset, "Y", legacy=("v1:ofx:F-1",))]))
    assert (legacy.kind, legacy.basis) == ("possible", "legacy")


@pytest.mark.parametrize("offset", [0, 18, -18, WIDE_WINDOW_DAYS])
def test_a_shared_key_with_another_amount_is_only_a_possible_duplicate(offset: int) -> None:
    # V-1 (owner, 2026-12-26): a bank reused the id: rent -1,450.00 against a bakery's -12.50 18 days before
    f = one(match([line("-1450.00", 0, "LANDLORD", "v1:ofx:1")], [post("-12.50", offset, "BAKERY", "v1:ofx:1")]))
    assert (f.kind, f.basis, f.days_apart) == ("possible", "key", abs(offset))
    legacy = one(match([line("-1450.00", 0, "L", "v1:ofx:1")], [post("-12.50", offset, "B", legacy=("v1:ofx:1",))]))
    assert (legacy.kind, legacy.basis) == ("possible", "legacy")
    sign = one(match([line("12.50", 0, "L", "v1:ofx:1")], [post("-12.50", offset, "B", "v1:ofx:1")]))
    assert sign.kind == "possible"
    r = one(match([line("-1450.00", 0, "L", "v1:ofx:1")], [post("-12.50", offset, "B", "v1:ofx:1")], mode="reconcile"))
    assert r.kind == "pair_to_check"
    found = match([line("-12.50", offset, "B", "v1:ofx:1"), line("-1450.00", 0, "L", "v1:ofx:1")], [], files=[0, 1])
    marked = [f for f in found if f is not None]
    assert [(f.kind, f.against, f.shared) for f in marked] == [("possible", "session", False)]
    assert marked[0].target == 1 - found.index(marked[0])  # one line points at the other, never both


def test_a_shared_key_past_the_wide_window_is_no_match() -> None:
    assert match([line("-1450.00", 0, "L", "v1:ofx:1")], [post("-12.50", WIDE_WINDOW_DAYS + 1, "B", "v1:ofx:1")]) == [
        None
    ]
    assert match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", 31, "Q", "v1:ofx:F-1")]) == [None]
    assert match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", -31, "Q", "v1:ofx:F-1")]) == [None]


def test_a_legacy_key_is_exact_and_says_so() -> None:
    f = one(match([line("-25.00", 0, "X", "v1:ofx:FIT-A001")], [post("-25.00", 0, legacy=("v1:ofx:FIT-A001",))]))
    assert (f.kind, f.basis) == ("exact", "legacy")


def test_a_dup_element_is_never_exact() -> None:
    # owner, 2026-12-27: "~dup keys" are possible duplicates: a `~dup` line is never "already in your ledger"
    f = one(match([line("-3.00", 0, "COFFEE", "v1:h:abc~dup2")], [post("-3.00", 0, "O", "v1:h:abc~dup2")]))
    assert (f.kind, f.basis) == ("possible", "amount")
    g = one(match([line("-3.00", 0, "COFFEE", "v1:ofx:0~dup3")], [post("-3.00", 0, "O", "v1:ofx:0~dup3")]))
    assert (g.kind, g.basis) == ("possible", "amount")
    assert (
        one(
            match(
                [line("-3.00", 0, "C", "v1:ofx:0~dup3")],
                [post("-3.00", 0, "O", "v1:ofx:0~dup3")],
                mode="reconcile",
                thresholds=Thresholds(payee_alike=0),
            )
        ).kind
        == "probable"
    )


def test_an_element_is_compared_with_its_dup_suffix() -> None:
    # a line kept beside its match was written `~dup2`: the plain element is not it (another amount: no match at all)
    assert match([line("-3.00", 0, "COFFEE", "v1:h:abc")], [post("-9.00", 0, "Other", "v1:h:abc~dup2")]) == [None]
    assert match([line("-3.00", 0, "COFFEE", "v1:h:abc")], [post("-3.00", 9, "COFFEE", "v1:h:abc~dup2")]) == [None]


def test_a_posting_in_another_currency_never_matches() -> None:
    assert match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", 0, "X", "v1:ofx:F-1", currency="USD")]) == [
        None
    ]


# --- a bank reference alone (ADR-0027 amendment of 2026-12-17; its date: the owner's pick of 2026-12-27) -------------


def test_a_reference_alone_with_the_same_amount_and_date_is_exact() -> None:
    f = one(match([line("-500.00", 0, "RENT", "v1:h:1", "v1:upi:63")], [post("-500.00", 0, "Landlord", "v1:upi:63")]))
    assert (f.kind, f.basis) == ("exact", "reference")


@pytest.mark.parametrize(
    ("amount", "offset"),
    [("500.00", 0), ("-499.00", 0), ("-500.00", 1), ("-500.00", 3), ("-500.00", 4), ("-500.00", -20)],
    ids=["reversal", "other-amount", "one-day", "three-days", "four-days", "twenty-days-before"],
)
def test_a_reference_alone_otherwise_is_only_possible(amount: str, offset: int) -> None:
    f = one(match([line("-500.00", 0, "RENT", "v1:h:1", "v1:upi:63")], [post(amount, offset, "L", "v1:upi:63")]))
    assert (f.kind, f.basis) == ("possible", "reference")
    r = one(
        match(
            [line("-500.00", 0, "RENT", "v1:h:1", "v1:upi:63")],
            [post(amount, offset, "L", "v1:upi:63")],
            mode="reconcile",
        )
    )
    assert r.kind == "pair_to_check"


def test_a_reversal_is_never_exact() -> None:
    f = one(match([line("500.00", 0, "RENT", "v1:h:2", "v1:upi:63")], [post("-500.00", 0, "RENT", "v1:upi:63")]))
    assert f.kind != "exact"


# --- possible --------------------------------------------------------------------------------------------------------


def test_the_same_amount_inside_the_narrow_window_is_possible() -> None:
    f = one(
        match(
            [line("-389.00", 0, "Honda Financial Services", "v1:h:x")], [post("-389.00", 0, "Honda Financial Services")]
        )
    )
    assert (f.kind, f.basis, f.days_apart, f.likeness) == ("possible", "amount", 0, 100)


@pytest.mark.parametrize("offset", [-WINDOW_DAYS, WINDOW_DAYS])
def test_the_narrow_windows_edges_are_inside(offset: int) -> None:
    assert one(match([line("-1.00", 0)], [post("-1.00", offset)])).kind == "possible"


@pytest.mark.parametrize("offset", [-WINDOW_DAYS - 1, WINDOW_DAYS + 1])
def test_one_day_past_the_narrow_window_is_no_match(offset: int) -> None:
    assert match([line("-1.00", 0)], [post("-1.00", offset)]) == [None]


def test_another_amount_is_no_match() -> None:
    assert match([line("-12.50", 0)], [post("-12.51", 0)]) == [None]
    assert match([line("-12.50", 0)], [post("12.50", 0)]) == [None]


def test_an_equal_amount_written_at_another_scale_is_the_same_amount() -> None:
    assert one(match([line("-12.5", 0)], [post("-12.500", 0)])).kind == "possible"


@pytest.mark.parametrize(
    ("line_keys_", "post_keys"),
    [(("v1:ofx:F-1",), ("v1:ofx:F-2",)), (("v1:h:1", "v1:upi:63"), ("v1:upi:64",))],
    ids=["ofx", "upi"],
)
@pytest.mark.parametrize("offset", [0, 1])
def test_two_different_ids_of_one_kind_are_two_lines(
    line_keys_: tuple[str, ...], post_keys: tuple[str, ...], offset: int
) -> None:
    # payees not alike (or another date): two coffees with two FITIDs are two lines
    assert match([line("-3.00", 0, "COFFEE", *line_keys_)], [post("-3.00", offset, "PHARMACY", *post_keys)]) == [None]
    assert match([line("-3.00", 0, "COFFEE", *line_keys_)], [post("-3.00", 1, "COFFEE", *post_keys)]) == [None]


def test_different_ids_on_one_date_with_one_amount_and_alike_payees_are_possible() -> None:
    # DR-5 (v0.3's same-day rule, `duplicate_detector`): the bank changed its id scheme between two downloads
    f = one(
        match(
            [line("-48.20", 0, "ALBERT HEIJN 1043", "v1:ofx:NEW-77")], [post("-48.20", 0, "Albert Heijn", "v1:ofx:7")]
        )
    )
    assert (f.kind, f.basis, f.days_apart, f.likeness) == ("possible", "payee", 0, 100)
    r = one(
        match(
            [line("-48.20", 0, "ALBERT HEIJN", "v1:ofx:N")],
            [post("-48.20", 0, "Albert Heijn", "v1:ofx:7")],
            mode="reconcile",
        )
    )
    assert (r.kind, r.basis) == ("probable", "payee")
    legacy = one(
        match(
            [line("-48.20", 0, "ALBERT HEIJN", "v1:ofx:N")], [post("-48.20", 0, "Albert Heijn", legacy=("v1:ofx:7",))]
        )
    )
    assert legacy.basis == "payee"
    assert match([line("-48.20", 0, "ALBERT HEIJN", "v1:ofx:N")], [post("-48.21", 0, "Albert Heijn", "v1:ofx:7")]) == [
        None
    ]


def test_the_alike_threshold_decides_the_same_day_rule() -> None:
    a, b = "Corner Bakery", "Corner Bakes"  # 95 alike
    assert (
        one(
            match(
                [line("-1.00", 0, a, "v1:ofx:A")],
                [post("-1.00", 0, b, "v1:ofx:B")],
                thresholds=Thresholds(payee_alike=95),
            )
        ).basis
        == "payee"
    )
    assert match(
        [line("-1.00", 0, a, "v1:ofx:A")], [post("-1.00", 0, b, "v1:ofx:B")], thresholds=Thresholds(payee_alike=96)
    ) == [None]


def test_an_id_and_its_dup_are_one_id_so_the_amount_may_make_them_possible() -> None:
    # a FITID the bank used twice in one file is written `v1:ofx:X` and `v1:ofx:X~dup2`; next month's file holds only
    # the second line, as `v1:ofx:X`: not "another id", so the same amount a day away is a possible duplicate
    f = one(match([line("-300.00", 0, "RENT", "v1:ofx:X")], [post("-300.00", 1, "RENT", "v1:ofx:X~dup2")]))
    assert (f.kind, f.basis) == ("possible", "amount")
    assert match([line("-300.00", 0, "RENT", "v1:ofx:X")], [post("-300.00", 1, "RENT", "v1:ofx:Y~dup2")]) == [None]


def test_a_legacy_id_that_differs_is_another_line_too() -> None:
    assert match([line("-3.00", 0, "COFFEE", "v1:ofx:F-1")], [post("-3.00", 0, "GYM", legacy=("v1:ofx:F-9",))]) == [
        None
    ]


def test_a_different_content_key_does_not_tell_lines_apart() -> None:
    # an `h:` key is no reference: the bank may change a line's text between two downloads
    f = one(match([line("-3.00", 0, "COFFEE SHOP", "v1:h:1")], [post("-3.00", 1, "COFFEE", "v1:h:2")]))
    assert f.kind == "possible"


def test_a_window_rule_key_is_used() -> None:
    t = Thresholds(window_days=0)
    assert match([line("-1.00", 0)], [post("-1.00", 1)], thresholds=t) == [None]
    assert one(match([line("-1.00", 0)], [post("-1.00", 0)], thresholds=t)).kind == "possible"
    assert one(match([line("-1.00", 0)], [post("-1.00", 7)], thresholds=Thresholds(window_days=7))).kind == "possible"


@pytest.mark.parametrize(("window", "alike"), [(-1, 80), (31, 80), (3, -1), (3, 101)])
def test_thresholds_out_of_range_are_refused(window: int, alike: int) -> None:
    with pytest.raises(ValueError, match="must be from"):
        Thresholds(window, alike)


# --- the transfer counterpart (T11) -----------------------------------------------------------------------------------


def test_the_unkeyed_leg_of_a_keyed_transfer_is_its_counterpart() -> None:
    f = one(
        match(
            [line("-250.00", 2, "TRANSFER TO SAVINGS", "v1:h:t")], [post("-250.00", 0, "Savings", other_leg_keyed=True)]
        )
    )
    assert (f.kind, f.basis, f.days_apart) == ("transfer_counterpart", "transfer", 2)
    r = one(
        match(
            [line("-250.00", 2, "TRANSFER", "v1:h:t")],
            [post("-250.00", 0, "x", other_leg_keyed=True)],
            mode="reconcile",
        )
    )
    assert (r.kind, r.basis) == ("matched", "transfer")  # JA-5


@pytest.mark.parametrize(
    ("amount", "offset"), [("-250.01", 0), ("250.00", 0), ("-250.00", WINDOW_DAYS + 1)], ids=["amount", "sign", "days"]
)
def test_a_transfer_leg_otherwise_is_no_counterpart(amount: str, offset: int) -> None:
    assert match([line("-250.00", 0, "T", "v1:h:t")], [post(amount, offset, "x", other_leg_keyed=True)]) == [None]


def test_a_keyed_leg_is_no_counterpart_but_may_be_possible() -> None:
    f = one(match([line("-250.00", 0, "T", "v1:h:t")], [post("-250.00", 0, "T", "v1:h:other", other_leg_keyed=True)]))
    assert f.kind == "possible"


def test_a_leg_with_no_keyed_other_leg_is_only_possible() -> None:
    assert one(match([line("-250.00", 0, "T", "v1:h:t")], [post("-250.00", 0, "T")])).kind == "possible"


# --- one to one (rule 6) and never silently new (rule 7) --------------------------------------------------------------


def test_two_identical_lines_never_both_take_one_posting() -> None:
    found = match(
        [line("-3.00", 0, "COFFEE", "v1:h:a"), line("-3.00", 0, "COFFEE", "v1:h:b")], [post("-3.00", 0, "COFFEE")]
    )
    assert [(f.target, f.shared) if f else None for f in found] == [(0, False), (0, True)]
    assert all(f is not None and f.kind == "possible" for f in found)  # the second is never silently new
    r = match([line("-3.00", 0, "COFFEE"), line("-3.00", 0, "COFFEE")], [post("-3.00", 0, "COFFEE")], mode="reconcile")
    assert [f is not None for f in r] == [True, False]  # Reconcile's leftover: one line the ledger lacks


def test_an_exact_pair_wins_over_a_closer_possible_one() -> None:
    lines = [line("-3.00", 0, "COFFEE", "v1:h:a"), line("-3.00", 0, "COFFEE", "v1:ofx:F-1")]
    found = match(lines, [post("-3.00", 0, "COFFEE", "v1:ofx:F-1")])
    assert found[1] is not None
    assert (found[1].kind, found[1].shared) == ("exact", False)
    assert found[0] is not None
    assert (found[0].kind, found[0].target, found[0].shared) == ("possible", 0, True)


def test_the_closest_date_then_the_most_alike_payee_wins() -> None:
    posts = [post("-3.00", 2, "COFFEE"), post("-3.00", 1, "TOTALLY UNRELATED"), post("-3.00", 1, "COFFEE CORNER")]
    assert one(match([line("-3.00", 0, "COFFEE")], posts)).target == 2


def test_as_many_lines_as_possible_are_matched() -> None:
    # A (03-04) and B (03-06); postings P1 (03-05) and P2 (03-02). Greedy by date gives A-P1 and leaves B with nothing
    # (P2 is 4 days from B); the most lines matched is A-P2, B-P1.
    lines = [line("-10.00", 0, "X"), line("-10.00", 2, "X")]
    found = match(lines, [post("-10.00", 1, "X"), post("-10.00", -2, "X")])
    assert [(f.target, f.shared) if f else None for f in found] == [(1, False), (0, False)]


def test_transfer_counterparts_are_a_maximum_matching_too() -> None:
    # V-2: lines 03-10 and 03-12, unkeyed transfer legs 03-12 and 03-15. The closest pair first (03-12 with 03-12)
    # leaves 03-10 with nothing (5 days from 03-15): a transfer written twice. The most matched: 03-10 with 03-12,
    # 03-12 with 03-15.
    lines = [line("-250.00", 0, "TRANSFER", "v1:h:a"), line("-250.00", 2, "TRANSFER", "v1:h:b")]
    posts = [post("-250.00", 2, "x", other_leg_keyed=True), post("-250.00", 5, "x", other_leg_keyed=True)]
    found = match(lines, posts)
    assert [(f.kind, f.target) if f else None for f in found] == [
        ("transfer_counterpart", 0),
        ("transfer_counterpart", 1),
    ]


def test_exact_pairs_are_a_maximum_matching_too() -> None:
    # a posting holding two lines' ids (A and B) and another holding A: A must take the second, so B gets the first
    lines = [line("-5.00", 0, "P", "v1:ofx:A"), line("-5.00", 0, "P", "v1:ofx:B")]
    posts = [post("-5.00", 0, "P", "v1:ofx:A", "v1:ofx:B"), post("-5.00", 0, "P", "v1:ofx:A")]
    found = match(lines, posts)
    assert [(f.kind, f.target) if f else None for f in found] == [("exact", 1), ("exact", 0)]


def test_a_possible_pair_never_takes_an_exact_pairs_place() -> None:
    # line 0 (03-06) is exact with P0 (03-06) and possible with P1 (03-08); line 1 (03-04) is possible with P0 only.
    # Two possible pairs would give both lines a pair of their own, but exact comes first: line 0 keeps P0, and line 1
    # is a possible duplicate of P0 all the same (rule 7), never left unmarked.
    lines = [line("-5.00", 2, "P", "v1:ofx:A"), line("-5.00", 0, "P", "v1:h:b")]
    posts = [post("-5.00", 2, "P", "v1:ofx:A"), post("-5.00", 4, "P")]
    found = match(lines, posts)
    assert [(f.kind, f.target, f.shared) if f else None for f in found] == [
        ("exact", 0, False),
        ("possible", 0, True),
    ]


@pytest.mark.parametrize(
    ("lines", "posts"),
    [
        (  # a candidate two lines are exact with: the one that keeps it must leave the other its possible pair
            [line("-1.00", 1, "B", "v1:ofx:A"), line("-1.00", 3, "AB"), line("-1.00", 1, "A", "v1:ofx:C")],
            [
                post("-2.00", 0, "B", "v1:ofx:A"),
                post("-1.00", 1, "A", "v1:ofx:A", "v1:upi:R", "v1:ofx:C"),
                post("-2.00", 0, "A", "v1:ofx:C", "v1:ofx:B"),
                post("-1.00", 1, "A", "v1:ofx:C"),
            ],
        ),
        (  # a line exact with two candidates, one of which a reference-only line wants as a possible pair
            [
                line("-2.00", 1, "B", "v1:upi:R"),
                line("-2.00", 1, "AB", "v1:ofx:B", "v1:ofx:C"),
                line("-2.00", -3, "AB"),
            ],
            [
                post("-1.00", -2, "B", "v1:ofx:C", "v1:ofx:A"),
                post("-2.00", 1, "B", "v1:ofx:C", "v1:upi:R", "v1:ofx:B"),
                post("-2.00", 1, "A", "v1:ofx:C", "v1:ofx:A"),
            ],
        ),
        (  # six and six: a pair of two candidates that every maximum matches (Irving's odd-odd pair) is in none
            [
                line("-1.00", -1, "B", "v1:ofx:A", "v1:ofx:C"),
                line("-1.00", -3, "B", "v1:ofx:A"),
                line("-1.00", 0, "AB"),
                line("-1.00", -3, "A", "v1:ofx:A", "v1:ofx:B"),
                line("-1.00", -1, "A"),
                line("-2.00", -2, "A", "v1:ofx:C", "v1:upi:R"),
            ],
            [
                post("-1.00", -2, "A", "v1:ofx:C", other_leg_keyed=True),
                post("-1.00", -1, "B", "v1:upi:R", "v1:ofx:C"),
                post("-2.00", -3, "B", "v1:ofx:A"),
                post("-2.00", -2, "B", "v1:ofx:A", "v1:ofx:C", other_leg_keyed=True),
                post("-1.00", -3, "A", "v1:ofx:A", "v1:ofx:B"),
                post("-1.00", -2, "A"),
            ],
        ),
    ],
    ids=["shared-candidate", "line-with-two", "odd-odd-pair"],
)
def test_more_possible_pairs_never_cost_an_exact_one(lines: list[Item], posts: list[Candidate]) -> None:
    # fix round 1's three fuzz-found cases, moved to the same dates so their pairs stay exact under the owner's rule of
    # 2026-12-27; each checked against the brute force over the matcher's own pair rule
    found = match(lines, posts)
    exact = sum(f is not None and f.kind == "exact" for f in found)
    possible = sum(f is not None and f.kind == "possible" and not f.shared for f in found)
    assert (exact, possible) == _best(lines, posts)
    assert exact >= 1


def _best(lines: list[Item], posts: list[Candidate]) -> tuple[int, int]:
    """The most exact pairs, then the most possible pairs, of any one-to-one assignment (by brute force over the pairs
    the matcher's own pair rule gives; these cases have no transfer pair the possible count could miss)."""
    kinds = {
        (i, j): f.kind for i, ln in enumerate(lines) for j, p in enumerate(posts) if (f := _pair(ln, p)) is not None
    }
    best = (0, 0)

    def go(i: int, used: frozenset[int], exact: int, possible: int) -> None:
        nonlocal best
        if i == len(lines):
            best = max(best, (exact, possible))
            return
        go(i + 1, used, exact, possible)
        for j in range(len(posts)):
            kind = kinds.get((i, j))
            if j not in used and kind is not None:
                go(i + 1, used | {j}, exact + (kind == "exact"), possible + (kind != "exact"))

    go(0, frozenset(), 0, 0)
    return best


def _pair(ln: Item, p: Candidate) -> Found | None:
    """The matcher's answer for one line and one candidate alone (its pair rule, rules 1-5)."""
    return match([ln], [p])[0]


def test_a_crowd_of_other_ids_never_hides_a_line_with_none() -> None:
    # 20 postings with other OFX ids and one typed by hand, all -3.00 that day, payees not alike: the other ids are
    # two lines (rule 4), so the hand-typed one is the line's possible duplicate
    posts = [post("-3.00", 0, f"PHARMACY {i}", f"v1:ofx:O-{i}") for i in range(20)] + [post("-3.00", 0, "COFFEE")]
    f = one(match([line("-3.00", 0, "COFFEE", "v1:ofx:F-1")], posts))
    assert (f.kind, f.target, f.shared) == ("possible", 20, False)


# --- the brute force: every rule, the import's files, `~dup` and crowds -----------------------------------------------

_POOL = ("v1:ofx:A", "v1:ofx:B", "v1:ofx:A~dup2", "v1:upi:R", "v1:h:x")
_DISTINCT = {"ofx", "upi"}


def _kind_of(element: str) -> str:
    return element.split(":")[1]


def _base(element: str) -> str:
    return element.split("~")[0]


def _spec_kind(ln: Item, c: Candidate, *, ledger: bool) -> str | None:
    """The kind of one pair by the spec (the module docstring's rules, written out here, not taken from the module)."""
    if ln.currency != c.currency:
        return None
    days = abs((ln.day - c.day).days)
    shared = {e for e in ln.elements if "~" not in e} & {e for e in c.elements if "~" not in e}
    if shared and days <= WIDE_WINDOW_DAYS:
        return "exact" if ln.amount == c.amount and days == 0 else "possible"
    if ln.amount != c.amount or days > WINDOW_DAYS:
        return None
    if ledger and not c.elements and c.other_leg_keyed:
        return "transfer_counterpart"
    mine = {(_kind_of(e), _base(e)) for e in ln.elements if _kind_of(e) in _DISTINCT}
    theirs = {(_kind_of(e), _base(e)) for e in c.elements if _kind_of(e) in _DISTINCT}
    kinds_shared = {k for k, _ in mine} & {k for k, _ in theirs}
    bases_shared = {b for _, b in mine} & {b for _, b in theirs}
    if kinds_shared and not bases_shared:
        return "possible" if days == 0 and likeness(ln.payee, c.payee) >= PAYEE_ALIKE else None
    return "possible"


_TIER = {"exact": 0, "transfer_counterpart": 1, "possible": 2}


def _as_candidate(x: Item) -> Candidate:
    return Candidate(x.day, x.amount, x.currency, x.payee, frozenset(x.elements))


def _brute(lines: list[Item], files: list[int], posts: list[Candidate]) -> tuple[int, int, int]:
    """The best (exact, transfer, all) counts of any assignment by the spec: each line takes at most one posting or a
    line of another file before it in the one order (date, file number, place), each target taken once."""
    n = len(lines)
    place = sorted(range(n), key=lambda i: (lines[i].day, files[i], i))
    rank = {i: k for k, i in enumerate(place)}
    options: list[list[tuple[tuple[str, int], int]]] = []
    for i, x in enumerate(lines):
        opts: list[tuple[tuple[str, int], int]] = []
        for j, p in enumerate(posts):
            if (k := _spec_kind(x, p, ledger=True)) is not None:
                opts.append((("p", j), _TIER[k]))
        for j, y in enumerate(lines):
            if files[j] != files[i] and rank[j] < rank[i] and (k := _spec_kind(x, _as_candidate(y), ledger=False)):
                opts.append((("l", j), _TIER[k]))
        options.append(opts)
    best = (0, 0, 0)

    def go(i: int, used: frozenset[tuple[str, int]], e: int, t: int, a: int) -> None:
        nonlocal best
        if i == n:
            best = max(best, (e, t, a))
            return
        go(i + 1, used, e, t, a)
        for target, tier in options[i]:
            if target not in used:
                go(i + 1, used | {target}, e + (tier == 0), t + (tier == 1), a + 1)

    go(0, frozenset(), 0, 0, 0)
    return best


def _check(lines: list[Item], files: list[int], posts: list[Candidate]) -> None:
    found = match(lines, posts, files=files)
    own = [(f.against, f.target) for f in found if f is not None and not f.shared]
    assert len(own) == len(set(own))  # one to one
    counts = [0, 0, 0]
    for i, f in enumerate(found):
        if f is None:
            continue
        cand = posts[f.target] if f.against == "ledger" else _as_candidate(lines[f.target])
        spec = _spec_kind(lines[i], cand, ledger=f.against == "ledger")
        assert spec is not None
        if f.against == "session":
            assert files[f.target] != files[i]
        if f.shared:
            assert f.kind == "possible"
            continue
        assert f.kind == spec
        if f.against == "session":  # a line points only at a line before it in the one order
            assert (lines[f.target].day, files[f.target], f.target) < (lines[i].day, files[i], i)
        counts[_TIER[f.kind]] += 1
    assert (counts[0], counts[1], sum(counts)) == _brute(lines, files, posts)

    # never silently new: a line with no match has no candidate but lines whose chain of pairs ends at it; no chain
    # comes back on itself
    def root(i: int) -> int:
        seen = {i}
        while (f := found[i]) is not None and f.against == "session":
            i = f.target
            assert i not in seen
            seen.add(i)
        return i

    for i, f in enumerate(found):
        if f is not None:
            root(i)
            continue
        assert all(_spec_kind(lines[i], p, ledger=True) is None for p in posts)
        for j, y in enumerate(lines):
            if files[j] != files[i] and _spec_kind(lines[i], _as_candidate(y), ledger=False) is not None:
                assert root(j) == i


_elements = st.lists(st.sampled_from(_POOL), max_size=2, unique=True)
_lines = st.lists(
    st.tuples(
        st.integers(0, 4),
        st.sampled_from(["-1.00", "-2.00"]),
        _elements,
        st.sampled_from(["P", "Q"]),
        st.integers(0, 2),
    ),
    max_size=4,
)
_posts = st.lists(
    st.tuples(
        st.integers(0, 4), st.sampled_from(["-1.00", "-2.00"]), _elements, st.booleans(), st.sampled_from(["P", "Q"])
    ),
    max_size=3,
)


@settings(max_examples=400, deadline=None)
@given(_lines, _posts)
def test_the_assignment_keeps_the_tiers_order_and_matches_the_most(
    lines_spec: list[tuple[int, str, list[str], str, int]], posts_spec: list[tuple[int, str, list[str], bool, str]]
) -> None:
    lines = [line(a, d, p, *ks) for d, a, ks, p, _f in lines_spec]
    files = [f for *_rest, f in lines_spec]
    posts = [post(a, d, p, *ks, other_leg_keyed=t) for d, a, ks, t, p in posts_spec]
    _check(lines, files, posts)


@settings(max_examples=150, deadline=None)
@given(
    st.lists(st.tuples(st.integers(0, 8), st.sampled_from(["-1.00", "-2.00"])), max_size=6),
    st.lists(st.tuples(st.integers(0, 8), st.sampled_from(["-1.00", "-2.00"])), max_size=6),
)
def test_one_to_one_and_maximal(lines_spec: list[tuple[int, str]], posts_spec: list[tuple[int, str]]) -> None:
    lines = [line(a, d, "P") for d, a in lines_spec]
    posts = [post(a, d, "P") for d, a in posts_spec]
    found = match(lines, posts)
    targets = [f.target for f in found if f is not None and not f.shared]
    assert len(targets) == len(set(targets))
    for i, f in enumerate(found):
        if f is not None:
            assert posts[f.target].amount == lines[i].amount
            assert abs((posts[f.target].day - lines[i].day).days) <= WINDOW_DAYS
    assert len(targets) == _maximum(lines, posts)


def _maximum(lines: list[Item], posts: list[Candidate]) -> int:
    """The size of a maximum matching by brute force over the postings' assignments (small inputs only)."""
    best = 0

    def go(i: int, used: frozenset[int], n: int) -> None:
        nonlocal best
        if i == len(lines):
            best = max(best, n)
            return
        go(i + 1, used, n)
        for j, p in enumerate(posts):
            if j not in used and p.amount == lines[i].amount and abs((p.day - lines[i].day).days) <= WINDOW_DAYS:
                go(i + 1, used | {j}, n + 1)

    go(0, frozenset(), 0)
    return best


# --- the import's files: one assignment, whatever the order they were added (owner, 2026-12-27) -----------------


def _outcomes(files: list[list[Item]], posts: list[Candidate], order: tuple[int, ...]) -> dict[tuple[int, int], object]:
    """Each line's match, by (its file, its place), when the files are added in `order`, numbered as Import numbers
    them (`file_numbers`: by content)."""
    lines: list[Item] = []
    added: list[int] = []
    who: list[tuple[int, int]] = []
    for k, f in enumerate(order):
        for p, x in enumerate(files[f]):
            lines.append(x)
            added.append(k)
            who.append((f, p))
    found = match(lines, posts, files=file_numbers(lines, added))
    out: dict[tuple[int, int], object] = {}
    for i, f in enumerate(found):
        if f is None:
            out[who[i]] = None
        else:
            target = f.target if f.against == "ledger" else who[f.target]
            out[who[i]] = (f.kind, f.against, target, f.shared)
    return out


@settings(max_examples=200, deadline=None)
@given(
    st.lists(
        st.lists(
            st.tuples(st.integers(0, 3), st.sampled_from(["-1.00", "-2.00"]), _elements, st.sampled_from(["P", "Q"])),
            min_size=1,
            max_size=3,
        ),
        min_size=2,
        max_size=3,
    ),
    _posts,
)
def test_the_order_files_are_added_never_changes_a_lines_match(
    files_spec: list[list[tuple[int, str, list[str], str]]], posts_spec: list[tuple[int, str, list[str], bool, str]]
) -> None:
    files = [[line(a, d, p, *ks) for d, a, ks, p in spec] for spec in files_spec]
    assume(len({signature(f) for f in files}) == len(files))  # two files of one content cannot be told apart
    posts = [post(a, d, p, *ks, other_leg_keyed=t) for d, a, ks, t, p in posts_spec]
    first = _outcomes(files, posts, tuple(range(len(files))))
    for order in itertools.permutations(range(len(files))):
        assert _outcomes(files, posts, order) == first


def test_a_pending_line_keeps_its_flag_when_the_posted_line_arrives_later() -> None:
    # DR-1: file A holds a pending CSV line (03-19), possible against the ledger's posting (03-20). File B brings the
    # posted line, the posting's own id: it is exact, and A's line is still a possible duplicate (never silently new),
    # in either order of adding
    a = [line("-50.00", -1, "POS PENDING GROCER", "v1:h:pending")]
    b = [line("-50.00", 0, "GROCER", "v1:ofx:X-1")]
    posts = [post("-50.00", 0, "Grocer", "v1:ofx:X-1")]
    for order in ((0, 1), (1, 0)):
        got = _outcomes([a, b], posts, order)
        assert got[(1, 0)] == ("exact", "ledger", 0, False)
        assert got[(0, 0)] == ("possible", "ledger", 0, True)


def test_a_file_added_again_never_clears_a_flag() -> None:
    # DR-1's re-add: a CSV (03-03), an OFX of the same purchase (03-04), then the CSV again: the CSV's two copies are
    # one line (one "already in this import"), and the OFX line stays a possible duplicate, in every order
    csv = [line("-50.00", -1, "POS GROCER", "v1:h:g")]
    ofx = [line("-50.00", 0, "GROCER", "v1:ofx:X-1")]
    for order in itertools.permutations(range(3)):
        got = _outcomes([csv, ofx, list(csv)], [], order)
        assert sorted(("new",) if v is None else (str(v[0]),) for v in got.values()) == [  # type: ignore[index]
            ("exact",),
            ("new",),
            ("possible",),
        ], (order, got)
        assert got[(1, 0)] is not None


def test_the_same_key_in_another_file_is_already_in_this_import() -> None:
    lines = [line("-12.50", 0, "CORNER BAKERY", "v1:h:same"), line("-12.50", 0, "CORNER BAKERY", "v1:h:same")]
    found = match(lines, [], files=[0, 1])
    assert found[0] is None
    assert found[1] is not None
    assert (found[1].kind, found[1].against, found[1].target, found[1].basis) == ("exact", "session", 0, "key")


def test_the_same_key_on_another_date_in_another_file_is_only_possible() -> None:
    # S1: a subscription whose FITID the bank reuses each month, in two files of one import: never "already in this
    # import"
    lines = [line("-15.99", 0, "NETFLIX", "v1:ofx:SUB"), line("-15.99", 28, "NETFLIX", "v1:ofx:SUB")]
    found = match(lines, [], files=[0, 1])
    assert [(f.kind, f.target) if f else None for f in found] == [None, ("possible", 0)]
    assert match([lines[0], line("-15.99", 59, "NETFLIX", "v1:ofx:SUB")], [], files=[0, 1]) == [None, None]


def test_the_same_amount_near_another_files_line_is_possible() -> None:
    found = match(
        [line("-12.50", 0, "CORNER BAKERY", "v1:h:a"), line("-12.50", 1, "BAKERY", "v1:h:b")], [], files=[0, 1]
    )
    assert found[0] is None
    assert found[1] is not None
    assert (found[1].kind, found[1].against) == ("possible", "session")


def test_two_lines_of_one_file_are_never_matched_with_each_other() -> None:
    assert match([line("-3.00", 0, "COFFEE", "v1:h:a"), line("-3.00", 0, "COFFEE", "v1:h:a")], [], files=[0, 0]) == [
        None,
        None,
    ]


def test_twins_and_a_ledger_posting_are_all_marked() -> None:
    # the same line in two files, and in the ledger: one twin is already in your ledger, the other already in this
    # import (it points at the first), whichever file came first
    lines = [line("-12.50", 0, "B", "v1:ofx:F-1"), line("-12.50", 0, "B", "v1:ofx:F-1")]
    for files in ([0, 1], [1, 0]):
        found = match(lines, [post("-12.50", 0, "B", "v1:ofx:F-1")], files=files)
        got = sorted((f.kind, f.against) for f in found if f is not None and not f.shared)
        assert got == [("exact", "ledger"), ("exact", "session")]


def test_a_later_files_closer_line_takes_the_posting_and_the_other_is_still_reviewed() -> None:
    # V-3 and R2-3: the first file's line (03-04) and the second's (03-07), two ids: a hand-typed posting (03-06) is
    # one day from the second and two from the first. The closer takes it; the other is a possible duplicate of it all
    # the same, never silently new
    lines = [line("-50.00", 0, "GROCER", "v1:ofx:A-1"), line("-50.00", 3, "GROCER", "v1:ofx:B-1")]
    found = match(lines, [post("-50.00", 2, "Grocer")], files=[0, 1])
    assert [(f.kind, f.against, f.target, f.shared) if f else None for f in found] == [
        ("possible", "ledger", 0, True),
        ("possible", "ledger", 0, False),
    ]


def test_the_import_marks_the_most_lines_across_its_files() -> None:
    # R2-3 (the verifier's case): A (file 0, 03-18), C (file 1, 03-21), a hand-typed posting (03-20), CSV keys. Two
    # pairs mark both: A with the posting, C with A; one assignment over the import finds them
    a = Item(date(2026, 3, 18), Decimal("-50"), "EUR", "GROCER", ("v1:h:a",))
    c = Item(date(2026, 3, 21), Decimal("-50"), "EUR", "GROCER", ("v1:h:c",))
    hand = Candidate(date(2026, 3, 20), Decimal("-50"), "EUR", "Grocer", frozenset())
    found = match([a, c], [hand], files=[0, 1])
    assert all(f is not None and not f.shared for f in found), found


def test_a_chain_of_twins_ends_at_one_kept_line() -> None:
    # the same key in files 0, 1 and 2 and nothing in the ledger: each points at a line before it, the first stays
    # with no flag (its twins point at it), and no two lines point at each other
    lines = [line("-1.00", 0, "X", "v1:ofx:Q"), line("-1.00", 0, "X", "v1:ofx:Q"), line("-1.00", 0, "X", "v1:ofx:Q")]
    for files in ([0, 1, 2], [2, 1, 0], [1, 0, 2]):
        found = match(lines, [], files=files)
        assert sorted((f.kind, f.shared) if f else ("kept", False) for f in found) == [
            ("exact", False),
            ("exact", False),
            ("kept", False),
        ]


def test_the_session_is_not_read_in_reconcile_mode() -> None:
    lines = [line("-1.00", 0, "B", "v1:h:s"), line("-1.00", 0, "B", "v1:h:s")]
    assert match(lines, [], files=[0, 1], mode="reconcile") == [None, None]


def test_another_line_is_never_a_transfer_counterpart() -> None:
    assert match([line("-2.00", 0, "B", "v1:h:y"), line("-1.00", 0, "B", "v1:h:x")], [], files=[0, 1]) == [None, None]


# --- `~dup` numbers (ADR-0026 amendment of 2026-12-17, item 2; R2-1) ------------------------------------------------


def _items(rows: list[KeyRow], held: frozenset[str] = frozenset()) -> list[Item]:
    return [
        Item(r.day, r.amount, r.currency, r.description, k) for r, k in zip(rows, line_keys(rows, held), strict=True)
    ]


def test_new_lines_of_a_reused_id_bank_are_never_already_in_the_ledger() -> None:
    # R2-1 / DR-2: a bank that gives every line FITID 0; a rolling download overlaps the saved one by five days. The
    # lines of 01-11 to 01-15 are in no saved file: never "already in your ledger". Each line with a saved coffee within
    # three days is a possible duplicate (the most lines marked: 01-06 to 01-13), the last two are new
    saved = [
        KeyRow(date(2026, 1, 1) + timedelta(days=k), Decimal("-3.00"), "EUR", "COFFEE", ofx="0") for k in range(10)
    ]
    ledger = [
        Candidate(r.day, r.amount, "EUR", r.description, frozenset(k))
        for r, k in zip(saved, line_keys(saved), strict=True)
    ]
    held = frozenset(e for c in ledger for e in c.elements)
    again = [
        KeyRow(date(2026, 1, 6) + timedelta(days=k), Decimal("-3.00"), "EUR", "COFFEE", ofx="0") for k in range(10)
    ]
    for items in (_items(again), _items(again, held)):  # numbered by the file alone (round 1), or as the ADR says
        got = match(items, ledger, files=[0] * 10)
        assert all(f is None or f.kind != "exact" for f in got)
        assert [f.kind if f else None for f in got] == ["possible"] * 8 + [None, None]


def test_a_reused_id_with_new_coffees_is_never_exact() -> None:
    # DR-2's probe A: the ledger holds 0, 0~dup2, 0~dup3; a download brings the grocer again and two NEW coffees
    ledger = [
        post("-3.50", -1, "Cafe", "v1:ofx:0"),
        post("-3.50", 6, "Cafe", "v1:ofx:0~dup2"),
        post("-100.00", 16, "Grocer", "v1:ofx:0~dup3"),
    ]
    rows = [
        KeyRow(day(16), Decimal("-100.00"), "EUR", "GROCER", ofx="0"),
        KeyRow(day(29), Decimal("-3.50"), "EUR", "CAFE", ofx="0"),
        KeyRow(day(36), Decimal("-3.50"), "EUR", "CAFE", ofx="0"),
    ]
    held = frozenset(e for c in ledger for e in c.elements)
    items = _items(rows, held)
    assert [x.elements for x in items] == [("v1:ofx:0",), ("v1:ofx:0~dup4",), ("v1:ofx:0~dup5",)]
    got = match(items, ledger, files=[0, 0, 0])
    assert got[0] is not None
    assert (got[0].kind, got[0].target, got[0].days_apart) == ("possible", 2, 0)  # the grocer: reviewed
    assert got[1:] == [None, None]  # the new coffees: new


# --- crowds (rule 8; R2-2, R2-4) -------------------------------------------------------------------------------------


def test_a_redownload_of_a_crowded_reused_id_is_never_silently_new() -> None:
    # R2-2 (the verifier's case): 20 lines on one day carrying one FITID, saved before; the same file again
    rows = [KeyRow(date(2026, 1, 5), Decimal(-(k + 1)), "EUR", f"SHOP {k}", ofx="X") for k in range(20)]
    keys = line_keys(rows)
    ledger = [Candidate(r.day, r.amount, "EUR", r.description, frozenset(k)) for r, k in zip(rows, keys, strict=True)]
    for held in (frozenset[str](), frozenset(e for k in keys for e in k)):
        got = match(_items(rows, held), ledger, files=[0] * 20)
        assert [k for k, f in enumerate(got) if f is None] == []
        assert all(f is not None and not f.shared for f in got)


def test_a_crowd_of_like_lines_meets_a_crowd_of_like_postings_one_to_one() -> None:
    # R2-4: 20 identical CSV lines and 20 identical hand-typed postings on one day: each line its own posting, in both
    # modes (reconcile: no false "missing from your ledger")
    lines = [line("-3.00", 0, "COFFEE", f"v1:h:{k}") for k in range(20)]
    posts = [post("-3.00", 0, "Coffee") for _ in range(20)]
    modes: tuple[Mode, ...] = ("import", "reconcile")
    for mode in modes:
        got = match(lines, posts, mode=mode)
        assert all(f is not None and not f.shared for f in got)
        assert sorted(f.target for f in got if f is not None) == list(range(20))


def test_a_crowd_of_like_lines_in_two_files_meets_one_to_one() -> None:
    # 20 lines of file 1 each find their own line of file 0's 20 (the lines of file 0, which every one of them points
    # at, may still be reviewed against the others: never silently new)
    a = [line("-3.00", 0, "COFFEE", f"v1:h:a{k}") for k in range(20)]
    b = [line("-3.00", 0, "COFFEE", f"v1:h:b{k}") for k in range(20)]
    got = match([*a, *b], [], files=[0] * 20 + [1] * 20)
    own = [f for f in got[20:] if f is not None and not f.shared]
    assert len(own) == 20
    assert sorted(f.target for f in own) == list(range(20))


def test_an_exact_class_larger_than_the_bound_matches_every_line() -> None:
    # "Exact candidates are never cut by the 16-candidate bound": one line in 40 files, and in the ledger once
    lines = [line("-9.99", 0, "BOOKS", "v1:ofx:Z") for _ in range(40)]
    got = match(lines, [post("-9.99", 0, "Books", "v1:ofx:Z")], files=list(range(40)))
    assert all(f is not None and f.kind == "exact" and not f.shared for f in got)
    assert sum(f.against == "ledger" for f in got if f is not None) == 1


def test_an_exact_partner_is_found_behind_a_crowd_of_its_ids_other_lines() -> None:
    # "Exact candidates are never cut by the 16-candidate bound": a v0.2.x ledger whose bank wrote one id on every
    # entry (a legacy `ofx_id` of 0), 20 of them that day with other amounts, and the line's own entry last
    # (with 20 of its `~dup` relatives of the same amount that day as well, so no other list reaches it either)
    posts = [post(f"-{k + 10}.00", 0, "Shop", legacy=("v1:ofx:0",)) for k in range(20)]
    posts += [post("-3.00", 0, "Coffee", f"v1:ofx:0~dup{k + 2}") for k in range(20)]
    posts.append(post("-3.00", 0, "Coffee", legacy=("v1:ofx:0",)))
    f = one(match([line("-3.00", 0, "COFFEE", "v1:ofx:0")], posts))
    assert (f.kind, f.target, f.shared) == ("exact", 40, False)


def test_ties_go_to_the_earlier_line_in_the_one_order() -> None:
    # one posting a day from two lines of two files with other ids: the earlier date takes it, whatever the files'
    # numbers; the other is a possible duplicate of it all the same
    lines = [line("-5.00", 0, "SHOP", "v1:ofx:A"), line("-5.00", 2, "SHOP", "v1:ofx:B")]
    found = match(lines, [post("-5.00", 1, "SHOP")], files=[1, 0])
    assert [(f.target, f.shared) if f else None for f in found] == [(0, False), (0, True)]


def test_a_crowded_line_still_reads_its_nearest_candidates() -> None:
    # 20 postings the day before, one that day, 20 the day after: the same day's is among the nearest it reads
    posts = [post("-1.00", -1) for _ in range(20)] + [post("-1.00", 0)] + [post("-1.00", 1) for _ in range(20)]
    f = one(match([line("-1.00", 0)], posts))
    assert (f.target, f.days_apart, f.shared) == (20, 0, False)


def test_a_line_reads_only_other_files() -> None:
    # 10 lines in file 0 and 20 in file 1, all -1.00 on one day: a line never reads its own file's lines
    lines = [line("-1.00", 0, "A", f"v1:h:a{i}") for i in range(10)] + [
        line("-1.00", 0, "B", f"v1:h:b{i}") for i in range(20)
    ]
    found = match(lines, [], files=[0] * 10 + [1] * 20)
    for i, f in enumerate(found):
        if f is not None:
            assert (i < 10) != (f.target < 10)


def test_a_line_with_few_candidates_is_never_shared() -> None:
    lines = [line("-1.00", 0, "SHOP", f"v1:h:{i}") for i in range(MAX_PAIRS)]
    found = match(lines, [post("-1.00", 0, "Shop") for _ in range(MAX_PAIRS)])
    assert all(f is not None and not f.shared for f in found)
    assert sorted(f.target for f in found if f is not None) == list(range(MAX_PAIRS))


def test_in_reconcile_mode_only_a_crowded_line_left_over_is_a_pair_to_check() -> None:
    n = 2 * MAX_PAIRS + 3
    lines = [line("-1.00", 0, f"SHOP {i}") for i in range(n)]
    posts = [post("-1.00", 0, f"Shop {i}") for i in range(n - 2)]
    r = match(lines, posts, mode="reconcile", thresholds=Thresholds(payee_alike=0))
    assert sum(f is not None and not f.shared for f in r) == n - 2
    assert all(f.kind == "pair_to_check" for f in r if f is not None and f.shared)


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


def test_in_reconcile_mode_a_possible_pair_counts_only_when_the_payees_are_alike() -> None:
    r = one(match([line("-16.00", 1, "Corner Bakery")], [post("-16.00", 0, "CORNER BAKERY")], mode="reconcile"))
    assert (r.kind, r.basis) == ("probable", "amount")
    assert match([line("-16.00", 1, "Corner Bakery")], [post("-16.00", 0, "City Gym")], mode="reconcile") == [None]
    assert one(match([line("-16.00", 1, "Corner Bakery")], [post("-16.00", 0, "City Gym")])).kind == "possible"


def test_likeness_is_rounded_down() -> None:
    # partial_ratio("corner bakery", "corner bakes") is 95.65...: shown as 95, never 96 (rounded) or 88 (ratio)
    assert likeness("Corner Bakery", "Corner Bakes") == 95


def test_likeness_reads_only_the_first_characters() -> None:
    head = "corner bakery amsterdam central station shop 42 card 1234 visa"[:LIKENESS_CHARS].ljust(LIKENESS_CHARS, "x")
    assert likeness(head + "a" * 5000, head + "b" * 5000) == 100
    assert likeness("a" * LIKENESS_CHARS, "b" * LIKENESS_CHARS) < 10


def test_the_alike_threshold_is_a_rule_key() -> None:
    a, b = "Corner Bakery", "Corner Bakes"
    at = Thresholds(payee_alike=95)
    above = Thresholds(payee_alike=96)
    assert one(match([line("-1.00", 0, a)], [post("-1.00", 0, b)], thresholds=at, mode="reconcile")).kind == "probable"
    assert match([line("-1.00", 0, a)], [post("-1.00", 0, b)], thresholds=above, mode="reconcile") == [None]
    assert Thresholds().payee_alike == PAYEE_ALIKE == 80


def test_a_not_alike_pair_takes_no_posting_in_reconcile_mode() -> None:
    lines = [line("-5.00", 0, "City Gym"), line("-5.00", 1, "Corner Bakery")]
    found = match(lines, [post("-5.00", 0, "Corner Bakery")], mode="reconcile")
    assert found[0] is None
    assert found[1] is not None
    assert found[1].kind == "probable"


def test_reconcile_mode_calls_an_exact_pair_matched() -> None:
    assert one(
        match([line("-1.00", 0, "X", "v1:ofx:F")], [post("-1.00", 0, "X", "v1:ofx:F")], mode="reconcile")
    ).kind == ("matched")


# --- the stop -------------------------------------------------------------------------------------------------------


def test_a_stop_decides_nothing() -> None:
    lines = [line("-1.00", i % 5) for i in range(200)]
    posts = [post("-1.00", i % 5) for i in range(200)]
    with pytest.raises(Stopped):
        match(lines, posts, stopped=lambda: True)


# --- the direct transfer within one import (Flow 2; wired by part 2, BL-1529) -----------------------------------------


def test_the_direct_transfers_other_half_is_left_out() -> None:
    lines = [line("-500.00", 0, "CARD PAYMENT"), line("500.00", 2, "PAYMENT THANK YOU")]
    accounts = ["Assets:Checking", "Liabilities:Card"]
    assert transfer_halves(lines, accounts, [frozenset({"Liabilities:Card"}), frozenset()], [0, 1]) == {1: 0}


def test_when_each_names_the_other_the_earlier_date_stays() -> None:
    lines = [line("-500.00", 2, "CARD PAYMENT"), line("500.00", 0, "PAYMENT")]
    accounts = ["Assets:Checking", "Liabilities:Card"]
    cats = [frozenset({"Liabilities:Card"}), frozenset({"Assets:Checking"})]
    assert transfer_halves(lines, accounts, cats, [0, 1]) == {0: 1}
    same_day = [line("-500.00", 0, "A"), line("500.00", 0, "B")]
    assert transfer_halves(same_day, accounts, cats, [1, 0]) == {0: 1}  # then the file added first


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
    assert transfer_halves(lines, ["Assets:Checking", "Liabilities:Card"], [cats, frozenset()], [0, 1]) == {}


def test_a_transfer_half_is_one_to_one() -> None:
    lines = [line("-500.00", 0, "A"), line("500.00", 1, "B"), line("500.00", 1, "C")]
    accounts = ["Assets:Checking", "Liabilities:Card", "Liabilities:Card"]
    out = transfer_halves(lines, accounts, [frozenset({"Liabilities:Card"}), frozenset(), frozenset()], [0, 1, 1])
    assert out == {1: 0}
