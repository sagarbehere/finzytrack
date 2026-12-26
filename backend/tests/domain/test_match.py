"""The import matcher (`app.domain.match.match`; A-import B.2 "Matching", Part A "Finance meaning"; ADR-0027 and its
amendments; ADR-0028; JA-5, JA-16, JB-18; slice I5). Every amount, payee and id is invented (INV-23).

Spec, from the design: a line matches a posting on its account (the caller gives only those) in its currency.
**Exact** by a shared key element, a legacy key included, within 30 days; a **bank reference alone** is exact only with
the same signed amount within the narrow window, else a possible duplicate (reconcile: a pair to check); a **transfer
counterpart** is a posting with no key of its own whose transaction's other leg is keyed, same amount, narrow window;
**possible** is the same amount within the narrow window (default 3 days), unless both carry differing ids of one kind
(`ofx` or a bank reference). **One to one**: exact first, then the closest dates, then the most alike payees, then
file order, and as many lines matched as can be. **Within the session**, after the ledger. **Reconcile mode**: exact
and transfer are `matched`, a possible pair `probable` only when the payees are alike (default 80), else nothing.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.match import (
    PAYEE_ALIKE,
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


def test_a_shared_key_element_is_exact_within_the_wide_window() -> None:
    f = one(match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-99.00", 30, "Y", "v1:ofx:F-1")]))
    assert (f.kind, f.against, f.target, f.days_apart, f.basis) == ("exact", "ledger", 0, 30, "key")


def test_a_shared_key_element_31_days_apart_is_no_match() -> None:
    assert match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", 31, "X", "v1:ofx:F-1")]) == [None]
    assert match([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", -31, "X", "v1:ofx:F-1")]) == [None]


def test_a_legacy_key_is_exact_and_says_so() -> None:
    f = one(match([line("-25.00", 0, "X", "v1:ofx:FIT-A001")], [post("-25.00", 2, legacy=("v1:ofx:FIT-A001",))]))
    assert (f.kind, f.basis) == ("exact", "legacy")


def test_an_element_is_compared_with_its_dup_suffix() -> None:
    # a line kept beside its match was written `~dup2`: the plain element is not it (another amount: no match at all)
    assert match([line("-3.00", 0, "COFFEE", "v1:h:abc")], [post("-9.00", 0, "Other", "v1:h:abc~dup2")]) == [None]
    assert one(match([line("-3.00", 0, "COFFEE", "v1:h:abc~dup2")], [post("-9.00", 0, "O", "v1:h:abc~dup2")])).kind == (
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


# --- within the session (T1) ------------------------------------------------------------------------------------------


def test_the_same_key_in_an_earlier_file_is_already_in_this_import() -> None:
    earlier = [line("-12.50", 0, "CORNER BAKERY", "v1:h:same")]
    f = one(match([line("-12.50", 0, "CORNER BAKERY", "v1:h:same")], [], session=earlier))
    assert (f.kind, f.against, f.target, f.basis) == ("exact", "session", 0, "key")


def test_the_same_amount_near_an_earlier_files_line_is_possible() -> None:
    f = one(match([line("-12.50", 1, "BAKERY", "v1:h:b")], [], session=[line("-12.50", 0, "CORNER BAKERY", "v1:h:a")]))
    assert (f.kind, f.against) == ("possible", "session")


def test_the_ledger_comes_first() -> None:
    f = one(
        match(
            [line("-12.50", 0, "B", "v1:h:same")],
            [post("-12.50", 1, "B")],
            session=[line("-12.50", 0, "B", "v1:h:same")],
        )
    )
    assert f.against == "ledger"


def test_the_session_is_not_read_in_reconcile_mode() -> None:
    assert match(
        [line("-1.00", 0, "B", "v1:h:s")], [], session=[line("-1.00", 0, "B", "v1:h:s")], mode="reconcile"
    ) == [None]


def test_an_earlier_line_is_never_a_transfer_counterpart() -> None:
    assert match([line("-1.00", 0, "B", "v1:h:x")], [], session=[line("-2.00", 0, "B", "v1:h:y")]) == [None]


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


def test_the_alike_threshold_is_a_rule_key() -> None:
    a, b = "Corner Bakery", "Corner Bakes"
    score = likeness(a, b)
    assert 0 < score < 100
    at = Thresholds(payee_alike=score)
    above = Thresholds(payee_alike=score + 1)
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
