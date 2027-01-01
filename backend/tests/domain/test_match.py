"""The matcher (`app.domain.match`; A-import B.2 "Matching", Part A "Finance meaning"; ADR-0027 and its amendments;
ADR-0028; JA-5, JA-16, JB-18; slice I5). Every amount, payee and id is invented (INV-23).

Spec for Import (`find`), from the owner's answer of 2026-12-27 ("Show, don't pair (Rec.)": "The matcher stops
pairing. For each line it lists every same-amount candidate within the window (ledger entries and other files' lines)
with the evidence: same ID, same date, payee likeness, and "this bank repeats IDs". Every line with a candidate is
flagged for you, and no line ever points at another as its one twin, so chains and wrong groups can't happen"), with
the earlier answers in force: "Same amount, else review", "Stricter exact", "Same date for all", "Flag them all", "Bank
IDs only (Rec.)" (S1510 fix round 6), and "Remove the bulk buttons (Rec.)" (S1510 fix round 7, 2026-12-28: "Every
flagged line is decided by you one by one; the candidate list with its evidence stays and makes each decision quick.
No bulk action trusts a bank's ID anymore"). A line's candidates, in its currency, are the postings given (its
account's) and the lines of the import's other files: those sharing a plain element (no `~dup`) within 30 days, any
amount, and those of the same amount within the narrow window (the line's own for a posting, the wider of the two
lines' for a line of another file; default 3 days), whatever their ids and payees. Evidence, a label for the person
that decides nothing, strongest first: **identical** (a shared plain element of a bank-given kind, `ofx`, `email`,
`upi`, `imps`, `neft` or `rrn`, that the bank does not repeat, the same amount, the same date; the bank repeats an id
the call sees with a `~dup`, on two postings, or on two lines of one file), **transfer** (a posting with no key whose
transaction's other leg is keyed, the same amount, the narrow window), **same_details** (the same date, amount and
payee, the payees compared as written and not empty, whatever the keys), **same_id** (a shared plain element
otherwise), **nearby** (the same amount in the narrow window). The shared id's source is stated: `bank` (a bank-given
kind among the shared elements), `content` (Finzytrack's `h:` key), `other`. At most `MAX_LISTED` listed (identical,
then transfer, then the rest by days, the stronger evidence first on a tie; the ledger first, then date, file, place),
`total` all of them. Every line with a candidate is flagged; no bulk action exists (fix round 7).

Spec for Reconcile (`pair`, ADR-0028: one to one; first-match pairing rejected): the ledger only; `matched` (a shared
plain id of a bank-given kind that the bank does not repeat, with the same amount and date, or a transfer leg: "Bank
IDs only", S1510 fix round 7, V5-3), `probable` (the same amount in the window, payees alike, whatever else is
shared), `pair_to_check` (a shared id otherwise, or a crowded line left over); a rank-maximal matching (the most exact
pairs, then the most transfer pairs, then the most pairs).
"""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.match import (
    BANK_KINDS,
    ID_SCAN,
    KINDS,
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
        [("same_details", False)],  # the kiosk's `~dup2` shares no id; its date, amount and payee are the posting's
    ]
    two = find(
        [line("-5.00", 0, "B", "v1:ofx:7"), line("-6.00", 1, "K", "v1:ofx:7")], [post("-5.00", 0, "B", "v1:ofx:7")]
    )
    assert two[0] is not None
    # two lines of one file (no `files`: one file) hold it: the posting is only the same details
    assert (two[0].candidates[0].evidence, two[0].candidates[0].id_repeated) == ("same_details", True)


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


# --- bank IDs only (owner, 2026-12-27, S1510 fix round 6: "Bank IDs only (Rec.)") ------------------------------------


@pytest.mark.parametrize("kind", sorted(BANK_KINDS))
def test_a_bank_given_id_with_the_same_amount_and_date_is_identical(kind: str) -> None:
    got = find([line("-3.00", 0, "CAFE", f"v1:{kind}:R-1")], [post("-3.00", 0, "Cafe", f"v1:{kind}:R-1")])
    assert first(got)[0] == "identical"
    assert {"ofx", "email", "upi", "imps", "neft", "rrn"} == BANK_KINDS


def test_a_content_key_alone_is_only_the_same_details_in_the_ledger_and_in_the_import() -> None:
    # RT3-1: Finzytrack's `h:` key (date, amount, payee, ordinal) cannot tell two look-alike purchases apart
    got = find([line("-2.90", 0, "METRO", "v1:h:m0")], [post("-2.90", 0, "METRO", "v1:h:m0")])
    assert first(got) == ("same_details", "key", False, True, 0)
    two = find([line("-2.90", 0, "METRO", "v1:h:m0"), line("-2.90", 0, "METRO", "v1:h:m0")], [], files=[0, 1])
    assert [g.strongest if g else None for g in two] == ["same_details", "same_details"]


@pytest.mark.parametrize(("amount", "offset"), [("-9.00", 0), ("-2.90", 2), ("-9.00", 20)])
def test_a_content_key_with_another_amount_or_date_is_only_the_same_id(amount: str, offset: int) -> None:
    # a saved line whose amount or date was edited since: still listed by its key, never identical
    got = find([line("-2.90", 0, "METRO", "v1:h:m0")], [post(amount, offset, "METRO", "v1:h:m0")])
    assert first(got)[:2] == ("same_id", "key")


@pytest.mark.parametrize(
    ("key", "source"),
    [("v1:h:m0", "content"), ("v2:h:m0", "content"), ("v1:csv:m0", "other"), ("v1:x:7", "other"), ("m0", "other")],
)
@pytest.mark.parametrize(("payee", "evidence"), [("METRO", "same_details"), ("METRO CARD", "same_id")])
def test_no_other_kind_is_ever_identical(key: str, source: str, payee: str, evidence: str) -> None:
    got = only(find([line("-2.90", 0, "METRO", key)], [post("-2.90", 0, payee, key)]))
    assert got.strongest == evidence
    assert got.candidates[0].id_source == source  # V5-4: the wire tells a bank id from Finzytrack's key


def test_a_bank_id_beside_a_content_key_is_identical() -> None:
    # a ledger posting saved from an OFX line, read by its content key and its FITID: the FITID decides
    got = find([line("-3.00", 0, "CAFE", "v1:ofx:F")], [post("-3.00", 0, "Cafe", "v1:h:c", "v1:ofx:F")])
    assert first(got)[:2] == ("identical", "key")
    rep = find(
        [line("-3.00", 0, "CAFE", "v1:h:c", "v1:upi:R")],
        [post("-3.00", 0, "Cafe", "v1:h:c", "v1:upi:R"), post("-8.00", 5, "Shop", "v1:upi:R")],
    )
    assert first(rep)[:3] == ("same_id", "key", False)  # the reference repeats; the payees differ as written
    assert only(rep).candidates[0].id_source == "bank"


def test_a_key_shared_beside_a_legacy_reference_is_a_key() -> None:
    # V4-4 (the verifier's test): `shared_id` is "legacy" only when every shared element came from legacy keys
    p = Candidate(day(0), Decimal("-3.50"), "EUR", "CAFE", frozenset({"v1:ofx:F", "v1:upi:R"}), frozenset({"v1:upi:R"}))
    got = find([line("-3.50", 0, "CAFE", "v1:ofx:F", "v1:upi:R")], [p])
    assert first(got)[:2] == ("identical", "key")


def test_two_look_alike_purchases_either_side_of_a_statements_cut_off_are_both_flagged() -> None:
    # RT3-1 (the data-safety red team, run 3): metro A in statement 1, metro B (another ride, the same day, amount and
    # payee) in statement 2; each file keys its own at ordinal 0, so both carry one `h:` key
    one = [(csv_row("-40.00", "GROCER", 5), "grocer"), (csv_row("-2.90", "METRO", 10), "ride A")]
    two = [(csv_row("-2.90", "METRO", 10), "ride B"), (csv_row("-6.00", "BAKERY", 12), "bakery")]
    _check_flagged([one, two], [])
    items, _real, _added, got = _import([one, two], [])
    assert items[1].elements == items[2].elements
    assert [g.strongest if g else None for g in got] == [None, "same_details", "same_details", None]


def test_a_look_alike_of_a_ledger_line_is_never_identical() -> None:
    # RT3-1 against the ledger: ride A was saved from statement 1 with its `h:` key; statement 2 holds ride B
    key = line_keys([csv_row("-2.90", "METRO", 10)])[0]
    ledger = [(Candidate(date(2026, 3, 10), Decimal("-2.90"), "EUR", "METRO", frozenset(key)), "ride A")]
    two = [(csv_row("-2.90", "METRO", 10), "ride B"), (csv_row("-6.00", "BAKERY", 12), "bakery")]
    _check_flagged([two], ledger)
    _items, _real, _added, got = _import([two], ledger)
    assert got[0] is not None
    assert (got[0].strongest, got[0].candidates[0].id_source) == ("same_details", "content")


def test_a_line_the_bank_redated_and_a_later_purchase_are_both_flagged() -> None:
    # V4-2 (the verifier's test): coffee P1 saved on the 10th; the next download dates P1 the 9th and holds coffee P2
    # on the 10th, whose `h:` key is P1's saved one
    key = line_keys([csv_row("-3.50", "CAFE", 10)])[0]
    ledger = [(Candidate(date(2026, 3, 10), Decimal("-3.50"), "EUR", "CAFE", frozenset(key)), "P1")]
    dl = [(csv_row("-3.50", "CAFE", 9), "P1"), (csv_row("-3.50", "CAFE", 10), "P2")]
    _check_flagged([dl], ledger)
    _items, _real, _added, got = _import([dl], ledger)
    assert [g.strongest if g else None for g in got] == ["nearby", "same_details"]


# --- same details: the date, amount and payee as stated, whatever the keys (V5-2) -----------------------------------


def test_look_alikes_have_the_same_details_whatever_their_ordinal() -> None:
    # V5-2 (the verifier's probe): file A holds two look-alike rides (ordinals 0 and 1), file B one (ordinal 0): B's
    # ride has the same details as both of A's, though it shares a key with the first only
    a = line_keys([csv_row("-2.90", "METRO", 10), csv_row("-2.90", "METRO", 10)])
    b = line_keys([csv_row("-2.90", "METRO", 10)])
    items = [Item(date(2026, 3, 10), Decimal("-2.90"), "EUR", "METRO", k) for k in (*a, *b)]
    got = find(items, [], files=[0, 0, 1])
    assert got[2] is not None
    assert {s.target: (s.evidence, s.id_source) for s in got[2].candidates} == {
        0: ("same_details", "content"),
        1: ("same_details", None),
    }


def test_a_saved_line_whose_payee_was_edited_is_only_the_same_id() -> None:
    # V5-2: the saved ride's payee was edited since; its key still says METRO, so it is listed by the key, and the
    # label never says "same payee"
    key = line_keys([csv_row("-2.90", "METRO", 10)])[0]
    got = find(
        [Item(date(2026, 3, 10), Decimal("-2.90"), "EUR", "METRO", key)],
        [Candidate(date(2026, 3, 10), Decimal("-2.90"), "EUR", "Metro ride to work", frozenset(key))],
    )
    assert first(got)[:3] == ("same_id", "key", False)


@pytest.mark.parametrize(("a", "b", "evidence"), [("Cafe", "Cafe", "same_details"), ("Cafe", "CAFE", "nearby")])
def test_the_payees_are_compared_as_written(a: str, b: str, evidence: str) -> None:
    assert first(find([line("-3.00", 0, a)], [post("-3.00", 0, b)]))[0] == evidence


def test_no_payee_on_either_side_is_not_the_same_details() -> None:
    assert first(find([line("-3.00", 0, "")], [post("-3.00", 0, "")]))[0] == "nearby"
    assert first(find([line("-3.00", 1, "Cafe")], [post("-3.00", 0, "Cafe")]))[0] == "nearby"
    assert first(find([line("-3.00", 0, "Cafe")], [post("-3.00", 0, "Cafe")]))[0] == "same_details"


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


def test_each_line_reads_the_ledger_with_its_own_window() -> None:
    # RT3-2: the window is the rule key of the line's own file, never another file's
    lines = [line("-389.00", 0, "HONDA", "v1:h:a"), line("-389.00", 9, "SHOP", "v1:h:b")]
    got = find(lines, [post("-389.00", 2, "Honda"), post("-389.00", 11, "Shop")], files=[0, 1], windows=[3, 0])
    assert [[(s.against, s.target) for s in g.candidates] if g else None for g in got] == [[("ledger", 0)], None]


@pytest.mark.parametrize(
    ("windows", "listed"), [([3, 0], True), ([0, 3], True), ([2, 0], True), ([1, 0], False), ([1, 1], False)]
)
def test_two_lines_of_two_files_take_the_wider_of_their_windows(windows: list[int], listed: bool) -> None:
    # RT3-2: a coffee in a file read with a window of 3 and, two days on, in one read with 0: each lists the other or
    # neither, whatever the order the files were added
    lines = [line("-4.40", 0, "CAFE", "v1:h:a"), line("-4.40", 2, "CAFE", "v1:h:b")]
    got = find(lines, [], files=[0, 1], windows=windows)
    assert [g is not None for g in got] == [listed, listed]
    if listed:
        assert [(g.total, g.candidates[0].target) for g in got if g] == [(1, 1), (1, 0)]


@pytest.mark.parametrize("windows", [[-1], [WIDE_WINDOW_DAYS + 1], [3, 3]])
def test_a_window_out_of_range_or_missing_is_refused(windows: list[int]) -> None:
    with pytest.raises(ValueError, match="window"):
        find([line("-1.00", 0)], [], windows=windows)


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
        first(find([line("-250.00", 0, "T", "v1:h:t")], [post("-250.00", 0, "X", "v1:h:o", other_leg_keyed=True)]))[0]
        == "nearby"
    )
    assert first(find([line("-250.00", 0, "T", "v1:h:t")], [post("-250.00", 0, "X")]))[0] == "nearby"


def test_another_line_is_never_a_transfer() -> None:
    got = find([line("-1.00", 0, "B", "v1:h:y"), line("-1.00", 0, "C", "v1:h:x")], [], files=[0, 1])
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
    for key, evidence in (("v1:ofx:C", "identical"), ("v1:h:c", "same_details")):
        lines = [line("-3.50", 0, "CAFE", key), line("-3.50", 0, "CAFE", key)]
        got = find(lines, [], files=[0, 1])
        assert [[(s.target, s.evidence) for s in g.candidates] if g else None for g in got] == [
            [(1, evidence)],
            [(0, evidence)],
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


def _kind(e: str) -> str:
    parts = e.split(":")
    return parts[1] if len(parts) > 2 and parts[0].startswith("v") else ""


def _spec(
    lines: list[Item],
    files: list[int] | None,
    posts: list[Candidate],
    t: Thresholds,
    windows: list[int] | None = None,
    listed: int = MAX_LISTED,
) -> list[tuple[list[tuple[object, ...]], int] | None]:
    """Each line's candidates by the module docstring's spec, written out here: (the listed (against, target,
    evidence, shared id, its source, repeated, same amount, days), the total), or None."""
    fs = files if files is not None else [0] * len(lines)
    ws = windows if windows is not None else [t.window_days] * len(lines)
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
    order = ("identical", "transfer", "same_details", "same_id", "nearby")
    out: list[tuple[list[tuple[object, ...]], int] | None] = []
    for i, x in enumerate(lines):
        found: list[tuple[tuple[object, ...], tuple[object, ...]]] = []
        targets: list[tuple[str, int, Candidate, int, int]] = [("ledger", j, c, 0, ws[i]) for j, c in enumerate(posts)]
        if files is not None:
            targets += [
                (
                    "session",
                    j,
                    Candidate(y.day, y.amount, y.currency, y.payee, frozenset(y.elements)),
                    fs[j],
                    max(ws[i], ws[j]),
                )
                for j, y in enumerate(lines)
                if fs[j] != fs[i]
            ]
        for against, j, c, f, window in targets:
            if c.currency != x.currency:
                continue
            days = abs((x.day - c.day).days)
            same = c.amount == x.amount
            details = same and days == 0 and x.payee != "" and x.payee == c.payee
            shared = _plains(x.elements) & _plains(c.elements)
            if shared and days <= WIDE_WINDOW_DAYS:
                kinds = {_kind(e) for e in shared}
                basis = (
                    ("legacy" if shared <= c.legacy else "key")
                    if kinds - {"upi", "imps", "neft", "rrn"}
                    else "reference"
                )
                rep = shared <= repeated
                bank = {e for e in shared if _kind(e) in {"ofx", "email", "upi", "imps", "neft", "rrn"}}
                source = "bank" if bank else "content" if "h" in kinds else "other"
                if same and days == 0 and bank - repeated:
                    ev, rep = "identical", False
                elif details:
                    ev = "same_details"
                else:
                    ev = "same_id"
                found.append(
                    (
                        (min(order.index(ev), 2), days, False, against != "ledger", c.day, f, j),
                        (against, j, ev, basis, source, rep, same, days),
                    )
                )
            elif same and days <= window:
                ev = (
                    "transfer"
                    if against == "ledger" and not c.elements and c.other_leg_keyed
                    else "same_details"
                    if details
                    else "nearby"
                )
                found.append(
                    (
                        (min(order.index(ev), 2), days, True, against != "ledger", c.day, f, j),
                        (against, j, ev, None, None, False, True, days),
                    )
                )
        found.sort(key=lambda g: g[0])
        out.append(([v for _k, v in found[:listed]], len(found)) if found else None)
    return out


def _seen(g: Listing | None) -> tuple[list[tuple[object, ...]], int] | None:
    if g is None:
        return None
    assert g.total_exact
    return (
        [
            (s.against, s.target, s.evidence, s.shared_id, s.id_source, s.id_repeated, s.same_amount, s.days_apart)
            for s in g.candidates
        ],
        g.total,
    )


_POOL = ("v1:ofx:A", "v1:ofx:B", "v1:ofx:A~dup2", "v1:upi:R", "v1:h:x", "v1:h:y", "v1:csv:z")
_elements = st.lists(st.sampled_from(_POOL), max_size=2, unique=True)
_days = st.sampled_from([0, 1, 2, 3, 4, 12, 31])
_lines = st.lists(
    st.tuples(
        _days,
        st.sampled_from(["-1.00", "-2.00"]),
        _elements,
        st.sampled_from(["P", "Q", ""]),
        st.integers(0, 2),
        st.sampled_from([0, 1, 3]),
    ),
    max_size=7,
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


_KINDS = {"identical": "same_bank_id", "transfer": "transfer_half"}  # "Otherwise a possible duplicate"
_MARKS: dict[frozenset[tuple[object, ...]], int] = {}
_SAID: dict[int, frozenset[tuple[object, ...]]] = {}


@settings(max_examples=500, deadline=None)
@given(_lines, _posts, st.sampled_from([0, 1, 3]), st.sampled_from(["none", "files", "windows"]))
def test_every_line_lists_its_candidates_by_the_spec(
    lines_spec: list[tuple[int, str, list[str], str, int, int]],
    posts_spec: list[tuple[int, str, list[str], bool, bool, str]],
    window: int,
    shape: str,
) -> None:
    # never silently new, no pairing: each line's list is the spec's, whatever the other lines'
    lines = [replace(line(a, d, p, *ks), mark=1 << i) for i, (d, a, ks, p, _f, _w) in enumerate(lines_spec)]
    files = None if shape == "none" else [f for *_rest, f, _w in lines_spec]
    windows = [w for *_rest, w in lines_spec] if shape == "windows" else None
    posts = [
        post(a, d, "P", *([] if lg else ks), legacy=tuple(ks) if lg else (), other_leg_keyed=o, currency=c)
        for d, a, ks, o, lg, c in posts_spec
    ]
    posts = [replace(c, mark=1 << (100 + j)) for j, c in enumerate(posts)]
    t = Thresholds(window_days=window)
    got = find(lines, posts, files=files, thresholds=t, windows=windows)
    assert [_seen(g) for g in got] == _spec(lines, files, posts, t, windows)
    every = _spec(lines, files, posts, t, windows, listed=100)  # S1517: `mark` covers those not listed too
    marks = {("ledger", j): c.mark for j, c in enumerate(posts)} | {("session", j): x.mark for j, x in enumerate(lines)}
    for g, e in zip(got, every, strict=True):
        if g is None or e is None:
            assert g is e is None
            continue
        # S1521: the mark is one number for one set of candidates with what is said of each, across all examples; a
        # candidate by its amount alone is told by its own mark (`same_details` and `nearby` follow from its facts)
        said = frozenset(
            (marks[str(s[0]), int(str(s[1]))], *((s[0], *s[2:6]) if s[2] == "transfer" or s[3] is not None else ()))
            for s in e[0]
        )
        assert g.kinds == tuple(k for k in KINDS if any(_KINDS.get(str(s[2]), "possible_duplicate") == k for s in e[0]))
        assert _MARKS.setdefault(said, g.mark) == g.mark
        assert _SAID.setdefault(g.mark, said) == said
    for i, g in enumerate(got):
        for s in g.candidates if g else ():
            other = posts[s.target].payee if s.against == "ledger" else lines[s.target].payee
            assert s.likeness == likeness(lines[i].payee, other)


@settings(max_examples=200, deadline=None)
@given(
    st.lists(
        st.lists(
            st.tuples(
                st.integers(0, 5),
                st.sampled_from(["-1.00", "-2.00"]),
                st.sampled_from(["A", "B", "C"]),
                st.booleans(),
            ),
            min_size=1,
            max_size=3,
        ),
        min_size=1,
        max_size=3,
    ),
    st.permutations(range(3)),
)
def test_the_order_files_are_added_changes_no_flag_count_or_candidate(
    files_spec: list[list[tuple[int, str, str, bool]]], perm: list[int]
) -> None:
    # each file's number is its place in the session (the order it was added): that order breaks ties between equal
    # candidates (which are listed when more than `MAX_LISTED` are), never whether a line is flagged, its count, its
    # strongest evidence or, when all are listed, its candidates
    files = [[line(a, d, p, f"v1:ofx:{p}{d}" if bank else f"v1:h:{p}{d}") for d, a, p, bank in f] for f in files_spec]
    order = [k for k in perm if k < len(files)]

    def outcome(seq: list[int]) -> dict[tuple[int, int], object]:
        items = [x for k in seq for x in files[k]]
        who = [(k, p) for k in seq for p in range(len(files[k]))]
        added = [n for n, k in enumerate(seq) for _ in files[k]]
        got = find(items, [post("-1.00", 2, "A", "v1:ofx:A2")], files=added)
        return {
            who[i]: None
            if g is None
            else (
                g.total,
                g.strongest,
                sorted(
                    (s.against, s.target if s.against == "ledger" else who[s.target], s.evidence) for s in g.candidates
                )
                if g.total <= MAX_LISTED
                else None,
            )
            for i, g in enumerate(got)
        }

    assert outcome(order) == outcome(list(range(len(files))))


# --- every copy of a purchase is flagged; nothing leaves a line out (owner, 2026-12-28: "Remove the bulk buttons") ---


def _import(
    downloads: list[list[tuple[KeyRow, str]]], ledger: list[tuple[Candidate, str]], windows: list[int] | None = None
) -> tuple[list[Item], list[str], list[int], list[Listing | None]]:
    """The downloads parsed in their order as Import does (each keyed against what the ledger and the import hold,
    each file numbered by its place in the session), then listed: (the lines, each line's real purchase, its file's
    number, the lists). `windows[n]`: download n's rule window."""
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
    ws = None if windows is None else [windows[n] for n in added]
    got = find(items, [c for c, _r in ledger], files=added, windows=ws)
    return items, real, added, got


def _check_flagged(
    downloads: list[list[tuple[KeyRow, str]]],
    ledger: list[tuple[Candidate, str]],
    windows: list[int] | None = None,
) -> None:
    """In both orders the downloads may be added: every list is the spec's, and every line whose purchase is on
    another file's line or in the ledger is flagged (never silently new). Nothing here leaves a line out: each is the
    person's to decide."""
    for seq, ws in ((downloads, windows), (downloads[::-1], None if windows is None else windows[::-1])):
        items, real, added, got = _import(seq, ledger, ws)
        per_line = None if ws is None else [ws[f] for f in added]
        assert [_seen(g) for g in got] == _spec(items, added, [c for c, _r in ledger], Thresholds(), per_line)
        in_ledger = {r for _c, r in ledger}
        for i in range(len(items)):
            others = [j for j in range(len(items)) if j != i and real[j] == real[i] and added[j] != added[i]]
            if others or real[i] in in_ledger:
                assert got[i] is not None, f"line {i} ({real[i]}) has a copy but no flag"


def ofx_row(amount: str, payee: str, d: int, fitid: str) -> KeyRow:
    return KeyRow(date(2026, 3, d), Decimal(amount), "EUR", payee, ofx=fitid)


def csv_row(amount: str, payee: str, d: int) -> KeyRow:
    return KeyRow(date(2026, 3, d), Decimal(amount), "EUR", payee)


@pytest.mark.parametrize(
    ("a", "b"),
    [([10, 11], [10, 11]), ([8, 10, 12], [10, 12, 14]), ([8, 10], [10, 11])],
    ids=["same-twice", "rolling", "overlap-one"],
)
def test_overlapping_csv_downloads_flag_every_copy(a: list[int], b: list[int]) -> None:
    # RT2-1 (the data-safety red team's probes 7 and 7b)
    _check_flagged(
        [[(csv_row("-3.50", "CAFE", d), f"c{d}") for d in a], [(csv_row("-3.50", "CAFE", d), f"c{d}") for d in b]], []
    )


def test_two_coffees_with_their_own_fitids_in_one_file_read_twice_are_each_flagged_identical() -> None:
    rows = [(ofx_row("-3.50", "CAFE", 10, "F1"), "c1"), (ofx_row("-3.50", "CAFE", 10, "F2"), "c2")]
    _check_flagged([rows, rows], [])
    _items, _real, _added, got = _import([rows, rows], [])
    # each copy lists the other as identical and the other coffee as the same details; none is chosen as "the" copy
    assert [[(s.target, s.evidence, s.id_source) for s in g.candidates] if g else None for g in got] == [
        [(2, "identical", "bank"), (3, "same_details", None)],
        [(3, "identical", "bank"), (2, "same_details", None)],
        [(0, "identical", "bank"), (1, "same_details", None)],
        [(1, "identical", "bank"), (0, "same_details", None)],
    ]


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
    # and every line whose purchase has another copy is flagged
    _check_flagged(downloads, ledger)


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
def test_every_copy_of_a_purchase_is_flagged_by_the_spec(seed: int) -> None:
    # the verifier's recovery oracle (round 4), widened in fix round 6 and, with the bulk actions removed (fix round 7),
    # reduced to what the matcher answers: real purchases with look-alikes (the same day, amount and payee),
    # overlapping downloads (each a window of the real list, read as an OFX with one FITID per purchase or as a CSV
    # keyed by content), up to nine downloads (more copies than the bound), each with its own rule window, some
    # purchases already in the ledger (saved from an OFX with their FITID, or from a CSV with their content key). Every
    # list is the spec's and every line whose purchase has another line or posting is flagged
    rnd = random.Random(seed)  # noqa: S311 (test data)
    for _trial in range(120):
        n = rnd.randint(2, 12)
        real = sorted(
            (rnd.randint(1, 8), rnd.choice(["-3.5", "-3.5", "-7"]), rnd.choice(["CAFE", "CAFE", "METRO"]))
            for _ in range(n)
        )
        downloads: list[list[tuple[KeyRow, str]]] = []
        for _ in range(rnd.randint(1, 9)):
            lo = rnd.randint(0, n - 1)
            kind = rnd.choice(["ofx", "csv"])
            ks = range(lo, rnd.randint(lo, n - 1) + 1)
            downloads.append(
                [
                    (
                        ofx_row(real[k][1], real[k][2], real[k][0], f"F{k}")
                        if kind == "ofx"
                        else csv_row(real[k][1], real[k][2], real[k][0]),
                        str(k),
                    )
                    for k in ks
                ]
            )
        ledger: list[tuple[Candidate, str]] = []
        for k in sorted(rnd.sample(range(n), rnd.randint(0, n // 3))):
            d, a, p = real[k]
            key = f"v1:ofx:F{k}" if rnd.random() < 0.5 else line_keys([csv_row(a, p, d)])[0][0]
            ledger.append((Candidate(date(2026, 3, d), Decimal(a), "EUR", p, frozenset({key})), str(k)))
        _check_flagged(downloads, ledger, [rnd.choice([0, 1, 3]) for _ in downloads])


# --- R4 (the data-safety red team, run 4): a bank id the bank gives to two purchases is still only a label ----------

# download 1, taken 03-10 noon: 03-09 GROCER FITID 1, 03-10 METRO FITID 2 (ride A); download 2, from 03-10, numbered
# again: 03-10 METRO FITID 1 (ride A again), 03-10 METRO FITID 2 (ride B, new). Ride B's FITID 2 is ride A's in
# download 1
_D1 = [(ofx_row("-40.00", "GROCER", 9, "1"), "grocer"), (ofx_row("-2.90", "METRO", 10, "2"), "ride A")]
_D2 = [(ofx_row("-2.90", "METRO", 10, "1"), "ride A"), (ofx_row("-2.90", "METRO", 10, "2"), "ride B")]


def test_r4_1_ids_renumbered_per_download_flag_both_rides() -> None:
    # R4-1: ride B is labelled identical to ride A (the same FITID, amount and date): the label is all it is; both rides
    # of download 2 are flagged and each lists download 1's ride
    _check_flagged([_D1, _D2], [])
    _items, _real, _added, got = _import([_D1, _D2], [])
    assert [[(s.target, s.evidence) for s in g.candidates] if g else None for g in got[2:]] == [
        [(1, "same_details"), (0, "same_id")],  # and the grocer, by FITID 1
        [(1, "identical")],
    ]


@pytest.mark.parametrize(
    "posting",
    [
        Candidate(date(2026, 3, 10), Decimal("-2.90"), "EUR", "METRO", frozenset({"v1:ofx:2"})),  # R4-2
        Candidate(
            date(2026, 3, 10), Decimal("-2.90"), "EUR", "METRO", frozenset({"v1:ofx:2"}), frozenset({"v1:ofx:2"})
        ),  # R4-4: a v0.3 entry's `external_id: "2"`, `external_id_type: OFX`
    ],
    ids=["R4-2-saved", "R4-4-legacy"],
)
def test_r4_a_saved_ride_with_the_same_fitid_leaves_both_new_rides_flagged(posting: Candidate) -> None:
    _check_flagged([_D2], [(posting, "ride A")])
    _items, _real, _added, got = _import([_D2], [(posting, "ride A")])
    assert [g.strongest if g else None for g in got] == ["same_details", "identical"]


def test_r4_3_a_fitid_made_from_the_content_flags_the_second_ride() -> None:
    # R4-3: the bank's FITID is the date, amount and payee; ride A saved from statement 1, ride B in statement 2
    fit = "20260310-2.90-METRO"
    ledger = [(Candidate(date(2026, 3, 10), Decimal("-2.90"), "EUR", "METRO", frozenset({f"v1:ofx:{fit}"})), "A")]
    st2 = [(ofx_row("-2.90", "METRO", 10, fit), "B"), (ofx_row("-6.00", "BAKERY", 12, "20260312-6.00-BAKERY"), "bk")]
    _check_flagged([st2], ledger)
    _items, _real, _added, got = _import([st2], ledger)
    assert got[0] is not None
    assert (got[0].strongest, got[1]) == ("identical", None)


# --- Reconcile: one pair per line, the ledger only (ADR-0028) ---------------------------------------------------------


def test_reconcile_calls_an_identical_pair_matched_and_a_transfer_leg_matched() -> None:
    assert one(pair([line("-1.00", 0, "X", "v1:ofx:F")], [post("-1.00", 0, "X", "v1:ofx:F")])).kind == "matched"
    assert one(pair([line("-1.00", 0, "X", "v1:upi:R")], [post("-1.00", 0, "Y", "v1:upi:R")])).kind == "matched"
    f = one(pair([line("-250.00", 2, "TRANSFER", "v1:h:t")], [post("-250.00", 0, "x", other_leg_keyed=True)]))
    assert (f.kind, f.basis) == ("matched", "transfer")  # JA-5


@pytest.mark.parametrize("offset", [1, -WIDE_WINDOW_DAYS])
def test_reconcile_calls_a_shared_id_otherwise_a_pair_to_check(offset: int) -> None:
    f = one(pair([line("-12.50", 0, "X", "v1:ofx:F-1")], [post("-12.50", offset, "Y", "v1:ofx:F-1")]))
    assert (f.kind, f.basis) == ("pair_to_check", "key")
    r = one(pair([line("-500.00", 0, "RENT", "v1:h:1", "v1:upi:63")], [post("500.00", 0, "L", "v1:upi:63")]))
    assert (r.kind, r.basis) == ("pair_to_check", "reference")


@pytest.mark.parametrize("key", ["v1:h:m0", "v2:h:m0", "v1:csv:m0", "m0"])
def test_reconcile_never_calls_a_content_key_or_an_unknown_kind_matched(key: str) -> None:
    # V5-3 (the verifier's probe): "Bank IDs only" holds in Reconcile too; such a key is at most probable
    f = one(pair([line("-2.90", 0, "METRO", key)], [post("-2.90", 0, "METRO", key)]))
    assert (f.kind, f.basis) == ("probable", "amount")
    g = one(pair([line("-2.90", 0, "METRO", key)], [post("-2.90", 0, "BAKERY", key)]))
    assert (g.kind, g.basis) == ("pair_to_check", "key")


@pytest.mark.parametrize(
    ("lines", "posts"),
    [
        (
            [line("-5.00", 0, "KIOSK", "v1:ofx:0")],
            [post("-5.00", 0, "KIOSK", "v1:ofx:0"), post("-9.00", 3, "SHOP", "v1:ofx:0")],
        ),
        (
            [line("-5.00", 0, "KIOSK", "v1:ofx:0"), line("-7.00", 2, "SHOP", "v1:ofx:0")],
            [post("-5.00", 0, "KIOSK", "v1:ofx:0")],
        ),
        (
            [line("-5.00", 0, "KIOSK", "v1:ofx:0")],
            [post("-5.00", 0, "KIOSK", "v1:ofx:0"), post("-9.00", 3, "SHOP", "v1:ofx:0~dup2")],
        ),
    ],
    ids=["two-postings", "two-lines", "a-dup"],
)
def test_reconcile_never_calls_an_id_the_bank_repeats_matched(lines: list[Item], posts: list[Candidate]) -> None:
    # V5-3: an id on two postings, on two statement lines, or seen with a `~dup`, cannot tell two purchases apart
    found = pair(lines, posts)
    assert found[0] is not None
    assert found[0].kind != "matched"


@pytest.mark.parametrize("key", ["v1:h:m0", "v1:ofx:F-1"])
def test_in_reconcile_a_shared_id_past_the_window_is_a_pair_to_check_however_alike(key: str) -> None:
    # fix round 7's self-mutation (`pair-shared-window-ignored`): "probable" says the same amount within the window
    f = one(pair([line("-2.90", 0, "METRO", key)], [post("-2.90", WINDOW_DAYS + 1, "METRO", key)]))
    assert (f.kind, f.basis) == ("pair_to_check", "key")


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
    lines = [line("-5.00", 0, "P", "v1:ofx:A", "v1:upi:C"), line("-5.00", 0, "P", "v1:ofx:B")]
    posts = [post("-5.00", 0, "P", "v1:ofx:A", "v1:ofx:B"), post("-5.00", 0, "P", "v1:upi:C")]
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


def _pair_repeated(lines: list[Item], posts: list[Candidate]) -> set[str]:
    """The ids the bank repeats as `pair` sees them: with a `~dup`, on two postings, or on two statement lines."""
    groups = [[x.elements for x in lines], [tuple(c.elements) for c in posts]]
    out = {e.split("~dup")[0] for g in groups for es in g for e in es if "~dup" in e}
    for g in groups:
        seen = Counter(e for es in g for e in _plains(es))
        out |= {e for e, n in seen.items() if n > 1}
    return out


def _pair_tier(x: Item, c: Candidate, t: Thresholds, repeated: set[str]) -> int | None:
    """One pair's tier by Reconcile's spec, written out here: `matched` only on a bank-given id the bank does not
    repeat (V5-3)."""
    if x.currency != c.currency:
        return None
    days = abs((x.day - c.day).days)
    shared = _plains(x.elements) & _plains(c.elements)
    if shared and days <= WIDE_WINDOW_DAYS:
        bank = {e for e in shared if _kind(e) in BANK_KINDS} - repeated
        return _TIER["exact"] if x.amount == c.amount and days == 0 and bank else _TIER["possible"]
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
    repeated = _pair_repeated(lines, posts)
    found = pair(lines, posts, thresholds=t)
    counts = [0, 0, 0]
    taken: list[int] = []
    for i, f in enumerate(found):
        if f is None:
            continue
        assert not f.shared  # small inputs: no crowd
        tier = _pair_tier(lines[i], posts[f.target], t, repeated)
        assert tier is not None
        assert tier == _tier_of(f)
        counts[tier] += 1
        taken.append(f.target)
    assert len(taken) == len(set(taken))  # one to one
    options = [[(j, k) for j, p in enumerate(posts) if (k := _pair_tier(x, p, t, repeated)) is not None] for x in lines]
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


def test_an_id_on_a_crowd_of_postings_is_never_matched() -> None:
    # fix round 7 (V5-3): before it, the exact partner behind this crowd was `matched`; an id the bank gave to 21
    # postings cannot tell them apart, so the line is paired by its amount and payee at most
    posts = [post(f"-{k + 10}.00", 0, "Shop", legacy=("v1:ofx:0",)) for k in range(20)]
    posts += [post("-3.00", 0, "Coffee", f"v1:ofx:0~dup{k + 2}") for k in range(20)]
    posts.append(post("-3.00", 0, "Coffee", legacy=("v1:ofx:0",)))
    f = one(pair([line("-3.00", 0, "COFFEE", "v1:ofx:0")], posts))
    assert f.kind == "probable"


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


def test_two_halves_of_thirty_digits_are_told_apart_exactly() -> None:
    """INV-06, BR-27: a minus sign rounds at 28 digits. Must not pass: 30 digits of which the last two differ taken for
    the other half, and the true half not."""
    whole = "123456789012345678901234567.891"
    accounts, cats = ["Assets:Checking", "Liabilities:Card"], [frozenset({"Liabilities:Card"}), frozenset[str]()]
    assert transfer_halves([line(f"-{whole}", 0, "A"), line(whole, 0, "B")], accounts, cats) == [(), (0,)]
    rounded = "123456789012345678901234567.9"
    assert transfer_halves([line(f"-{whole}", 0, "A"), line(rounded, 0, "B")], accounts, cats) == [(), ()]


def test_the_last_day_of_the_window_counts() -> None:
    lines = [line("-500.00", 0, "A"), line("500.00", WINDOW_DAYS, "B")]
    cats = [frozenset({"Liabilities:Card"}), frozenset[str]()]
    assert transfer_halves(lines, ["Assets:Checking", "Liabilities:Card"], cats) == [(), (0,)]


def test_a_search_for_other_halves_stops_when_asked() -> None:
    lines = [line("-1.00", 0, "A")] * 40  # 1,600 pairs, asked every STOP_EVERY
    asked: list[int] = []

    def stopped() -> bool:
        asked.append(1)
        return True

    with pytest.raises(Stopped):
        transfer_halves(lines, ["Assets:Checking"] * 40, [frozenset[str]()] * 40, stopped=stopped)
    assert asked == [1]


def test_a_lines_mark_tells_which_candidate_is_the_transfers_other_half() -> None:
    """S1521 fix round 1. Must not pass: one entry that becomes the other half while another stops being it, under the
    mark the two had before."""

    def mark(*halves: bool) -> int:
        posts = [replace(post("-1.00", 0, "P", other_leg_keyed=h), mark=1 << j) for j, h in enumerate(halves)]
        (listing,) = find([line("-1.00", 0, "P")], posts)
        assert listing is not None
        return listing.mark

    cases = [(False, False), (True, False), (False, True), (True, True)]
    assert len({mark(*c) for c in cases}) == len(cases)


@pytest.mark.parametrize("others", [0, 1])
@pytest.mark.parametrize("halves", [0, 1, 5, 6, 400])
@pytest.mark.parametrize("same", [0, 1, 6, 9])
def test_the_kinds_are_those_of_every_candidate(others: int, halves: int, same: int) -> None:
    """S1523. A crowd of transfers' other halves is counted, not read, and hides no other kind; nor is one made up.
    The identical ones are lines of other files (two ledger postings with one id would be a repeated id): more of them
    than are listed are still no possible duplicate (the review's V3)."""
    posts = [
        *(post("-1.00", 0, "P", other_leg_keyed=True) for _ in range(halves)),
        *(post("-1.00", 3, "Q") for _ in range(others)),
        post("-1.00", 4, "P"),  # past the window
        post("-1.00", -4, "P", other_leg_keyed=True),
    ]
    copies = [line("-1.00", 0, "P", "v1:ofx:A")] * (1 + same)
    listing = find(copies, posts, files=range(len(copies)))[0]
    want = [k for k, n in (("same_bank_id", same), ("transfer_half", halves), ("possible_duplicate", others)) if n]
    assert (listing is None) == (not want)
    assert listing is None or (list(listing.kinds), listing.total) == (want, same + halves + others)
