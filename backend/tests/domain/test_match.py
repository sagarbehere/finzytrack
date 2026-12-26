"""The import matcher (`app.domain.match.match`; A-import B.2 "Matching", Part A "Finance meaning"; ADR-0027 and its
amendments; ADR-0028; JA-5, JA-16, JB-18; slice I5). Every amount, payee and id is invented (INV-23).

Spec, from the design: a line matches a posting on its account (the caller gives only those) in its currency.
**Exact** by a shared key element, a legacy key included, with the same amount, within 30 days; the same element with
another amount is only a possible duplicate (owner, 2026-12-26: "Same amount, else review (Rec.)": "\"Already in your
ledger\" only when the ID AND the amount match (v0.3's rule). Same ID with a different amount becomes a possible
duplicate, flagged for you to review, never silently dropped or silently added."); a **bank reference alone** is exact
only with the same signed amount within the narrow window, else a possible duplicate (reconcile: a pair to check); a
**transfer counterpart** is a posting with no key of its own whose transaction's other leg is keyed, same amount,
narrow window; **possible** is the same amount within the narrow window (default 3 days), unless both carry differing
ids of one kind (`ofx` or a bank reference; an id and its `~dup` are one id). **One to one** over the whole import,
a maximum matching that keeps the tiers' order (the most exact pairs, then the most transfer pairs, then the most
lines matched), each tier by the closest dates, then the most alike payees, then file order. **Within the session**,
after the ledger: a line the ledger left unmatched against the lines of the import's other files (an earlier file's,
or a later file's that the ledger matched). A line with more than `MAX_PAIRS` candidates that ends unmatched is a
possible duplicate of its best one (never silently new). **Reconcile mode**: exact and transfer are `matched`, a
possible pair `probable` only when the payees are alike (default 80), else nothing.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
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
    Stopped,
    Thresholds,
    likeness,
    match,
    transfer_halves,
)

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


# --- exact -----------------------------------------------------------------------------------------------------------


def test_a_shared_key_element_with_the_same_amount_is_exact_within_the_wide_window() -> None:
    f = one(match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.500", 30, "Y", "v1:ofx:F-1")]))
    assert (f.kind, f.against, f.target, f.days_apart, f.basis) == ("exact", "ledger", 0, 30, "key")


@pytest.mark.parametrize("offset", [18, -18, WIDE_WINDOW_DAYS])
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
    session = one(
        match([line("-12.50", offset, "B", "v1:ofx:1"), line("-1450.00", 0, "L", "v1:ofx:1")], [], files=[0, 1])[1:]
    )
    assert (session.kind, session.against, session.target) == ("possible", "session", 0)


def test_a_shared_key_with_another_amount_past_the_wide_window_is_no_match() -> None:
    assert match([line("-1450.00", 0, "L", "v1:ofx:1")], [post("-12.50", WIDE_WINDOW_DAYS + 1, "B", "v1:ofx:1")]) == [
        None
    ]


def test_a_shared_key_element_31_days_apart_is_no_match() -> None:
    assert match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", 31, "X", "v1:ofx:F-1")]) == [None]
    assert match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", -31, "X", "v1:ofx:F-1")]) == [None]


def test_a_legacy_key_is_exact_and_says_so() -> None:
    f = one(match([line("-25.00", 0, "X", "v1:ofx:FIT-A001")], [post("-25.00", 2, legacy=("v1:ofx:FIT-A001",))]))
    assert (f.kind, f.basis) == ("exact", "legacy")


def test_an_element_is_compared_with_its_dup_suffix() -> None:
    # a line kept beside its match was written `~dup2`: the plain element is not it (another amount: no match at all)
    assert match([line("-3.00", 0, "COFFEE", "v1:h:abc")], [post("-9.00", 0, "Other", "v1:h:abc~dup2")]) == [None]
    assert one(match([line("-3.00", 0, "COFFEE", "v1:h:abc~dup2")], [post("-3.00", 0, "O", "v1:h:abc~dup2")])).kind == (
        "exact"
    )
    assert match([line("-3.00", 0, "COFFEE", "v1:h:abc")], [post("-3.00", 9, "COFFEE", "v1:h:abc~dup2")]) == [None]


def test_a_posting_in_another_currency_never_matches() -> None:
    assert match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", 0, "X", "v1:ofx:F-1", currency="USD")]) == [
        None
    ]


# --- a bank reference alone (ADR-0027 amendment of 2026-12-17) --------------------------------------------------------


def test_a_reference_alone_with_the_same_amount_inside_the_window_is_exact() -> None:
    f = one(match([line("-500.00", 0, "RENT", "v1:h:1", "v1:upi:63")], [post("-500.00", 3, "Landlord", "v1:upi:63")]))
    assert (f.kind, f.basis) == ("exact", "reference")


@pytest.mark.parametrize(
    ("amount", "offset"),
    [("500.00", 0), ("-499.00", 0), ("-500.00", 4), ("-500.00", -20)],
    ids=["reversal", "other-amount", "four-days", "twenty-days-before"],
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
    ("line_keys", "post_keys"),
    [(("v1:ofx:F-1",), ("v1:ofx:F-2",)), (("v1:h:1", "v1:upi:63"), ("v1:upi:64",))],
    ids=["ofx", "upi"],
)
def test_two_different_ids_of_one_kind_are_two_lines(line_keys: tuple[str, ...], post_keys: tuple[str, ...]) -> None:
    assert match([line("-3.00", 0, "COFFEE", *line_keys)], [post("-3.00", 0, "COFFEE", *post_keys)]) == [None]


def test_an_id_and_its_dup_are_one_id_so_the_amount_may_make_them_possible() -> None:
    # a FITID the bank used twice in one file is written `v1:ofx:X` and `v1:ofx:X~dup2`; next month's file holds only
    # the second line, as `v1:ofx:X`: not "another id", so the same amount a day away is a possible duplicate
    f = one(match([line("-300.00", 0, "RENT", "v1:ofx:X")], [post("-300.00", 1, "RENT", "v1:ofx:X~dup2")]))
    assert (f.kind, f.basis) == ("possible", "amount")
    assert match([line("-300.00", 0, "RENT", "v1:ofx:X")], [post("-300.00", 1, "RENT", "v1:ofx:Y~dup2")]) == [None]


def test_a_legacy_id_that_differs_is_another_line_too() -> None:
    assert match([line("-3.00", 0, "COFFEE", "v1:ofx:F-1")], [post("-3.00", 0, "COFFEE", legacy=("v1:ofx:F-9",))]) == [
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


# --- one to one (rule 5) -------------------------------------------------------------------------------------------


def test_two_identical_lines_never_match_one_posting() -> None:
    found = match(
        [line("-3.00", 0, "COFFEE", "v1:h:a"), line("-3.00", 0, "COFFEE", "v1:h:b")], [post("-3.00", 0, "COFFEE")]
    )
    assert [f is not None for f in found] == [True, False]  # file order breaks the tie


def test_an_exact_pair_wins_over_a_closer_possible_one() -> None:
    lines = [line("-3.00", 0, "COFFEE", "v1:h:a"), line("-3.00", 2, "COFFEE", "v1:ofx:F-1")]
    found = match(lines, [post("-3.00", 0, "COFFEE", "v1:ofx:F-1")])
    assert found[0] is None
    assert found[1] is not None
    assert found[1].kind == "exact"


def test_the_closest_date_then_the_most_alike_payee_wins() -> None:
    posts = [post("-3.00", 2, "COFFEE"), post("-3.00", 1, "TOTALLY UNRELATED"), post("-3.00", 1, "COFFEE CORNER")]
    assert one(match([line("-3.00", 0, "COFFEE")], posts)).target == 2


def test_as_many_lines_as_possible_are_matched() -> None:
    # A (03-04) and B (03-06); postings P1 (03-05) and P2 (03-02). Greedy by date gives A-P1 and leaves B with nothing
    # (P2 is 4 days from B); the most lines matched is A-P2, B-P1.
    lines = [line("-10.00", 0, "X"), line("-10.00", 2, "X")]
    found = match(lines, [post("-10.00", 1, "X"), post("-10.00", -2, "X")])
    assert [f.target if f else None for f in found] == [1, 0]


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
    posts = [post("-5.00", 0, "P", "v1:ofx:A", "v1:ofx:B"), post("-5.00", 10, "P", "v1:ofx:A")]
    found = match(lines, posts)
    assert [(f.kind, f.target) if f else None for f in found] == [("exact", 1), ("exact", 0)]


def test_a_possible_pair_never_takes_an_exact_pairs_place() -> None:
    # line 0 (03-06) is exact with P0 (03-06) and possible with P1 (03-08); line 1 (03-04) is possible with P0 only.
    # Two possible pairs would mark both lines, but exact comes first: line 0 keeps P0 and line 1 is left unmarked.
    lines = [line("-5.00", 2, "P", "v1:ofx:A"), line("-5.00", 0, "P", "v1:h:b")]
    posts = [post("-5.00", 2, "P", "v1:ofx:A"), post("-5.00", 4, "P")]
    found = match(lines, posts)
    assert [(f.kind, f.target) if f else None for f in found] == [("exact", 0), None]


@pytest.mark.parametrize(
    ("lines", "posts"),
    [
        (  # a candidate two lines are exact with: the one that keeps it must leave the other its possible pair
            [line("-1.00", 5, "B", "v1:ofx:A"), line("-1.00", 3, "AB"), line("-1.00", -1, "A", "v1:ofx:C")],
            [
                post("-2.00", 0, "B", "v1:ofx:A"),
                post("-1.00", 1, "A", "v1:ofx:A", "v1:upi:R", "v1:ofx:C"),
                post("-2.00", 0, "A", "v1:ofx:C", "v1:ofx:B"),
            ],
        ),
        (  # a line exact with two candidates, one of which a reference-only line wants as a possible pair
            [
                line("-2.00", 4, "B", "v1:upi:R"),
                line("-2.00", 4, "AB", "v1:ofx:B", "v1:ofx:C"),
                line("-2.00", -3, "AB"),
            ],
            [
                post("-1.00", -2, "B", "v1:ofx:C", "v1:ofx:A"),
                post("-2.00", 0, "B", "v1:ofx:C", "v1:upi:R", "v1:ofx:B"),
                post("-2.00", 1, "A", "v1:ofx:C", "v1:ofx:A"),
            ],
        ),
        (  # six and six: a pair of two candidates that every maximum matches (Irving's odd-odd pair) is in none
            [
                line("-1.00", -1, "B", "v1:ofx:A", "v1:ofx:C"),
                line("-1.00", -2, "B", "v1:ofx:A"),
                line("-1.00", 0, "AB"),
                line("-1.00", -1, "A", "v1:ofx:A", "v1:ofx:B"),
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
    # found by fuzzing the rank-maximal step against a brute force (each case: the best is one exact pair fewer
    # possible pairs than the lines would allow, so a step left out trades an exact pair for more possible ones)
    found = match(lines, posts)
    exact = sum(f is not None and f.kind == "exact" for f in found)
    possible = sum(f is not None and f.kind == "possible" for f in found)
    assert (exact, possible) == _best(lines, posts)


def _best(lines: list[Item], posts: list[Candidate]) -> tuple[int, int]:
    """The most exact pairs, then the most possible pairs, of any one-to-one assignment (by brute force over the pairs
    the matcher's own pair rule gives; these cases have no transfer pair)."""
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
                go(i + 1, used | {j}, exact + (kind == "exact"), possible + (kind == "possible"))

    go(0, frozenset(), 0, 0)
    return best


def _pair(ln: Item, p: Candidate) -> Found | None:
    """The matcher's answer for one line and one candidate alone (its pair rule, rules 1-4)."""
    return match([ln], [p])[0]


def test_a_crowd_of_other_ids_never_hides_a_line_with_none() -> None:
    # 20 postings with other OFX ids and one typed by hand, all -3.00 that day: the other ids are two lines (rule 4)
    # and are never read for the amount, so the hand-typed one is the line's possible duplicate, and it is no crowd
    posts = [post("-3.00", 0, "COFFEE", f"v1:ofx:O-{i}") for i in range(20)] + [post("-3.00", 0, "COFFEE")]
    f = one(match([line("-3.00", 0, "COFFEE", "v1:ofx:F-1")], posts))
    assert (f.kind, f.target, f.crowded) == ("possible", 20, False)


_POOL = ("v1:ofx:A", "v1:ofx:B", "v1:ofx:C")


def _spec_kind(ln: Item, c: Candidate) -> str | None:
    """The kind of one pair by the spec (the module docstring's rules, written out here, not taken from the module)."""
    days = abs((ln.day - c.day).days)
    if set(ln.elements) & c.elements:
        return "exact" if ln.amount == c.amount else "possible"
    if ln.amount != c.amount or days > WINDOW_DAYS:
        return None
    if not c.elements and c.other_leg_keyed:
        return "transfer_counterpart"
    if ln.elements and c.elements:  # every pool element is an `ofx` id: two different ids are two lines
        return None
    return "possible"


_TIER = {"exact": 0, "transfer_counterpart": 1, "possible": 2}


def _best_signature(lines: list[Item], posts: list[Candidate]) -> tuple[int, int, int]:
    """The best (exact, transfer, possible) counts of any one-to-one assignment, by brute force (small inputs)."""
    best = (0, 0, 0)

    def go(i: int, used: frozenset[int], counts: tuple[int, int, int]) -> None:
        nonlocal best
        if i == len(lines):
            best = max(best, counts)
            return
        go(i + 1, used, counts)
        for j, p in enumerate(posts):
            kind = _spec_kind(lines[i], p)
            if j not in used and kind is not None:
                c = list(counts)
                c[_TIER[kind]] += 1
                go(i + 1, used | {j}, (c[0], c[1], c[2]))

    go(0, frozenset(), (0, 0, 0))
    return best


_elements = st.lists(st.sampled_from(_POOL), max_size=2, unique=True)


@settings(max_examples=400, deadline=None)
@given(
    st.lists(st.tuples(st.integers(0, 3), st.sampled_from(["-1.00", "-2.00"]), _elements), max_size=5),
    st.lists(st.tuples(st.integers(0, 3), st.sampled_from(["-1.00", "-2.00"]), _elements, st.booleans()), max_size=5),
)
def test_the_assignment_keeps_the_tiers_order_and_matches_the_most(
    lines_spec: list[tuple[int, str, list[str]]], posts_spec: list[tuple[int, str, list[str], bool]]
) -> None:
    lines = [line(a, d, "P", *ks) for d, a, ks in lines_spec]
    posts = [post(a, d, "P", *ks, other_leg_keyed=t) for d, a, ks, t in posts_spec]
    found = match(lines, posts)
    targets = [f.target for f in found if f is not None]
    assert len(targets) == len(set(targets))
    counts = [0, 0, 0]
    for i, f in enumerate(found):
        if f is not None:
            assert f.kind == _spec_kind(lines[i], posts[f.target])
            counts[_TIER[f.kind]] += 1
    assert (counts[0], counts[1], counts[2]) == _best_signature(lines, posts)


@settings(max_examples=200, deadline=None)
@given(
    st.lists(st.tuples(st.integers(0, 8), st.sampled_from(["-1.00", "-2.00"])), max_size=7),
    st.lists(st.tuples(st.integers(0, 8), st.sampled_from(["-1.00", "-2.00"])), max_size=7),
)
def test_one_to_one_and_maximal(lines_spec: list[tuple[int, str]], posts_spec: list[tuple[int, str]]) -> None:
    lines = [line(a, d, "P") for d, a in lines_spec]
    posts = [post(a, d, "P") for d, a in posts_spec]
    found = match(lines, posts)
    targets = [f.target for f in found if f is not None]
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


# --- within the session (T1): the import's other files --------------------------------------------------------------


def test_the_same_key_in_an_earlier_file_is_already_in_this_import() -> None:
    lines = [line("-12.50", 0, "CORNER BAKERY", "v1:h:same"), line("-12.50", 0, "CORNER BAKERY", "v1:h:same")]
    found = match(lines, [], files=[0, 1])
    assert found[0] is None
    assert found[1] is not None
    assert (found[1].kind, found[1].against, found[1].target, found[1].basis) == ("exact", "session", 0, "key")


def test_the_same_amount_near_an_earlier_files_line_is_possible() -> None:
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


def test_an_earlier_files_twin_comes_before_the_ledger() -> None:
    found = match(
        [line("-12.50", 0, "B", "v1:h:same"), line("-12.50", 0, "B", "v1:h:same")],
        [post("-12.50", 1, "B")],
        files=[0, 1],
    )
    assert found[0] is not None
    assert (found[0].against, found[0].kind) == ("ledger", "possible")
    assert found[1] is not None
    assert (found[1].against, found[1].kind, found[1].target) == ("session", "exact", 0)


def test_a_later_files_closer_line_takes_the_posting_from_an_earlier_files_line() -> None:
    # V-3: the first file's line (03-04) and the second file's (03-07), two ids: a hand-typed posting (03-06) is one
    # day from the second and two from the first. One assignment over the import: the closer line takes it.
    lines = [line("-50.00", 0, "GROCER", "v1:ofx:A-1"), line("-50.00", 3, "GROCER", "v1:ofx:B-1")]
    found = match(lines, [post("-50.00", 2, "Grocer")], files=[0, 1])
    assert found[0] is None
    assert found[1] is not None
    assert (found[1].kind, found[1].against, found[1].target) == ("possible", "ledger", 0)


def test_a_later_files_twin_is_already_in_this_import_whatever_its_date() -> None:
    # the bank re-sent F-1 a day earlier in the second file, closer to the saved F-1: still the first file's line
    # takes the posting and the second's is that line again (twins first): never the first file's line left unmarked
    lines = [line("-12.50", 2, "BAKERY", "v1:ofx:F-1"), line("-12.50", 1, "BAKERY", "v1:ofx:F-1")]
    found = match(lines, [post("-12.50", 0, "Bakery", "v1:ofx:F-1")], files=[0, 1])
    assert found[0] is not None
    assert (found[0].kind, found[0].against, found[0].target) == ("exact", "ledger", 0)
    assert found[1] is not None
    assert (found[1].kind, found[1].against, found[1].target) == ("exact", "session", 0)


def test_a_twin_of_a_possible_line_is_in_this_import_and_the_earlier_line_is_reviewed() -> None:
    # the same bank line in two files and a hand-typed posting near it: one is a possible duplicate of the posting,
    # the other already in this import (never both kept unmarked beside the posting)
    lines = [line("-50.00", 0, "GROCER", "v1:ofx:A-1"), line("-50.00", 3, "GROCER", "v1:ofx:A-1")]
    found = match(lines, [post("-50.00", 2, "Grocer")], files=[0, 1])
    assert [(f.kind, f.against, f.target) if f else None for f in found] == [
        ("possible", "ledger", 0),
        ("exact", "session", 0),
    ]


def test_unmatched_lines_point_only_at_earlier_files() -> None:
    # the same key in files 0, 1 and 2 and nothing in the ledger: each points at an earlier file's line, so the first
    # stays and no two lines point at each other
    lines = [line("-1.00", 0, "X", "v1:ofx:Q"), line("-1.00", 0, "X", "v1:ofx:Q"), line("-1.00", 0, "X", "v1:ofx:Q")]
    found = match(lines, [], files=[0, 1, 2])
    assert [(f.kind, f.target) if f else None for f in found] == [None, ("exact", 0), ("exact", 1)]


def test_the_session_is_not_read_in_reconcile_mode() -> None:
    lines = [line("-1.00", 0, "B", "v1:h:s"), line("-1.00", 0, "B", "v1:h:s")]
    assert match(lines, [], files=[0, 1], mode="reconcile") == [None, None]


def test_an_earlier_line_is_never_a_transfer_counterpart() -> None:
    assert match([line("-2.00", 0, "B", "v1:h:y"), line("-1.00", 0, "B", "v1:h:x")], [], files=[0, 1]) == [None, None]


# --- a line with more candidates than the bound (V-4) -----------------------------------------------------------------


def test_a_crowded_line_left_unmatched_is_a_possible_duplicate_never_new() -> None:
    n = 2 * MAX_PAIRS + 3
    lines = [line("-1.00", 0, f"SHOP {i}", f"v1:h:{i}") for i in range(n)]
    posts = [post("-1.00", 0, f"Shop {i}") for i in range(n)]
    found = match(lines, posts)
    assert all(f is not None and f.kind == "possible" for f in found)
    shared = [f for f in found if f is not None and f.crowded]
    assert shared  # some lines' only candidates went to other lines: each says so and still asks for review
    r = match(lines, posts, mode="reconcile", thresholds=Thresholds(payee_alike=0))
    assert all(f is not None and f.kind in ("probable", "pair_to_check") for f in r)


def test_a_crowded_line_still_reads_its_nearest_candidates() -> None:
    # 20 postings the day before, one that day, 20 the day after: the same day's is among the nearest it reads
    posts = [post("-1.00", -1) for _ in range(20)] + [post("-1.00", 0)] + [post("-1.00", 1) for _ in range(20)]
    f = one(match([line("-1.00", 0)], posts))
    assert (f.target, f.days_apart, f.crowded) == (20, 0, False)


def test_a_crowded_line_reads_only_earlier_files() -> None:
    # 10 lines in file 0 and 20 in file 1, all -1.00 on one day: a file-1 line reads file 0's lines only, never its own
    # file's, however many share the day
    lines = [line("-1.00", 0, "A", f"v1:h:a{i}") for i in range(10)] + [
        line("-1.00", 0, "B", f"v1:h:b{i}") for i in range(20)
    ]
    found = match(lines, [], files=[0] * 10 + [1] * 20)
    assert found[:10] == [None] * 10
    got = [f for f in found[10:] if f is not None]
    assert all(f.against == "session" and not f.crowded for f in got)
    assert sorted(f.target for f in got) == list(range(10))  # ten earlier lines: ten of the twenty are new


def test_a_line_an_earlier_files_twin_took_is_offered_to_no_other_line() -> None:
    # one to one across the import: file 1's twin takes file 0's line; file 1's other line of that amount gets nothing
    lines = [line("-5.00", 0, "P", "v1:h:1"), line("-5.00", 0, "P", "v1:h:1"), line("-5.00", 1, "P", "v1:h:2")]
    found = match(lines, [], files=[0, 1, 1])
    assert [(f.kind, f.target) if f else None for f in found] == [None, ("exact", 0), None]


def test_a_line_with_few_candidates_is_never_crowded() -> None:
    lines = [line("-1.00", 0, "SHOP", f"v1:h:{i}") for i in range(MAX_PAIRS)]
    found = match(lines, [post("-1.00", 0, "Shop") for _ in range(MAX_PAIRS)])
    assert all(f is not None and not f.crowded for f in found)
    assert sorted(f.target for f in found if f is not None) == list(range(MAX_PAIRS))


# --- payee likeness and reconcile mode (JA-16, JB-18) -----------------------------------------------------------------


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
