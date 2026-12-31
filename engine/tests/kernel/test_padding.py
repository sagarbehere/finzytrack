"""The one reader of Beancount's padding (S1070, broad review BR-8): each padding transaction's pad and check, by what
Beancount states on it (`beancount.ops.pad`: the transaction's metadata is a copy of the pad's, its two postings carry
the check's, in the check's commodity). Every ledger is loaded by Beancount itself; the expected pad and check are read
off the ledger text by hand.
"""

from __future__ import annotations

import datetime

import pytest
from beancount import loader

from ledger_engine.kernel import padding
from ledger_engine.ledger import beancount_port as port

pytestmark = [pytest.mark.inv("INV-22")]

D = datetime.date
OPENS = (
    "2020-01-01 open Assets:Cash\n"
    "2020-01-01 open Assets:Bank\n"
    "2020-01-01 open Equity:Opening\n"
    "2020-01-01 open Equity:Other\n"
    "2020-01-01 open Income:X\n"
)


def read(text: str) -> tuple[padding.Padding, ...]:
    entries, errors, _ = loader.load_string(OPENS + text)
    assert [e.message for e in errors] == []
    return padding.read(entries)


def told(p: padding.Padding) -> tuple[D, str, str, str | None, D | None]:
    check = p.check
    return (
        p.pad.date,
        p.pad.account,
        p.pad.source_account,
        None if check is None else check.account,
        None if check is None else check.date,
    )


def test_a_pad_and_the_check_it_fills_are_told() -> None:
    got = read("2020-01-04 pad Assets:Cash Equity:Opening\n2020-01-05 balance Assets:Cash  50.00 USD\n")
    assert [told(p) for p in got] == [(D(2020, 1, 4), "Assets:Cash", "Equity:Opening", "Assets:Cash", D(2020, 1, 5))]


def test_a_users_lineno_on_the_check_is_a_place_like_any_other() -> None:
    """Broad review A-1's ledger: the check carries `lineno: 7`, so its place is not Beancount's own line. The padding's
    postings carry the same metadata, so the check is told (today's contract raised on it)."""
    got = read("2020-01-01 pad Assets:Cash Equity:Opening\n2020-01-05 balance Assets:Cash  100.00 USD\n  lineno: 7\n")
    assert [told(p) for p in got] == [(D(2020, 1, 1), "Assets:Cash", "Equity:Opening", "Assets:Cash", D(2020, 1, 5))]


def test_a_users_lineno_on_the_pad_is_a_place_like_any_other() -> None:
    got = read("2020-01-01 pad Assets:Cash Equity:Opening\n  lineno: 3\n2020-01-05 balance Assets:Cash  100.00 USD\n")
    assert [told(p) for p in got] == [(D(2020, 1, 1), "Assets:Cash", "Equity:Opening", "Assets:Cash", D(2020, 1, 5))]


def test_a_users_filename_line_is_a_place_like_any_other() -> None:
    got = read(
        '2020-01-01 pad Assets:Cash Equity:Opening\n2020-01-05 balance Assets:Cash  100.00 USD\n  filename: "x"\n'
    )
    assert [told(p) for p in got] == [(D(2020, 1, 1), "Assets:Cash", "Equity:Opening", "Assets:Cash", D(2020, 1, 5))]


SHARED = (
    "2020-01-01 pad Assets:Cash Equity:Opening\n"
    "2020-01-05 balance Assets:Cash  100.00 USD\n"
    "  lineno: 50\n"
    "2020-01-06 balance Assets:Bank  0.00 USD\n"
    "  lineno: 50\n"
)
"""Two checks at one place (both claim line 50), in one commodity: the padding cannot say which it fills."""


def test_two_checks_that_share_a_place_and_differ_are_not_told() -> None:
    (p,) = read(SHARED)
    assert {(c.account, c.date) for c in p.checks} == {("Assets:Cash", D(2020, 1, 5)), ("Assets:Bank", D(2020, 1, 6))}
    assert p.check is None  # never the first or the last: unknown


def test_two_checks_that_share_a_place_and_name_the_same_account_and_day_are_told() -> None:
    """Alike in all a fill names (the account and the day), so either is the answer."""
    (p,) = read(
        "2020-01-01 pad Assets:Cash Equity:Opening\n"
        "2020-01-05 balance Assets:Cash  100.00 USD\n  lineno: 50\n"
        "2020-01-05 balance Assets:Cash  100.00 USD\n  lineno: 50\n"
    )
    assert len(p.checks) == 2
    assert told(p) == (D(2020, 1, 1), "Assets:Cash", "Equity:Opening", "Assets:Cash", D(2020, 1, 5))


def test_a_check_in_another_commodity_at_the_same_place_is_not_its_check() -> None:
    """The padding states the check's commodity: an EUR check claiming the USD check's place is not a candidate."""
    (p,) = read(
        "2020-01-01 pad Assets:Cash Equity:Opening\n"
        "2020-01-05 balance Assets:Cash  100.00 USD\n  lineno: 50\n"
        '2020-01-06 * "in"\n  Assets:Bank  5.00 EUR\n  Income:X\n'
        "2020-01-07 balance Assets:Bank  5.00 EUR\n  lineno: 50\n"
    )
    assert [(c.account, c.amount.currency) for c in p.checks] == [("Assets:Cash", "USD")]
    assert told(p) == (D(2020, 1, 1), "Assets:Cash", "Equity:Opening", "Assets:Cash", D(2020, 1, 5))


def test_a_transaction_the_ledger_flags_p_itself_is_no_padding() -> None:
    assert read('2020-01-06 P "by hand"\n  Assets:Cash  1.00 USD\n  Income:X\n') == ()


def test_a_p_transaction_claiming_a_pads_place_with_other_accounts_is_not_beancounts_shape() -> None:
    """A user's `P` transaction given the pad's line by a `lineno:` key differs in what the pad states (its accounts):
    it is read by place only (`exact` False, as v0.2.2 paired it), never as Beancount's statement; Beancount's own
    padding beside it is."""
    got = read(
        "2020-01-04 pad Assets:Cash Equity:Opening\n"  # line 6
        "2020-01-05 balance Assets:Cash  10.00 USD\n"
        '2020-01-04 P "by hand"\n  lineno: 6\n  Assets:Bank  1.00 USD\n  Income:X\n'
    )
    assert sorted(((p.transaction.narration or "").startswith("(Padding"), p.exact) for p in got) == [
        (False, False),
        (True, True),
    ]
    (own,) = [p for p in got if p.exact]
    assert told(own) == (D(2020, 1, 4), "Assets:Cash", "Equity:Opening", "Assets:Cash", D(2020, 1, 5))


def test_two_pads_at_one_place_are_told_apart_by_their_day_and_accounts() -> None:
    """Two pads claiming one line: each padding's day and accounts say which pad made it."""
    got = read(
        "2020-01-04 pad Assets:Cash Equity:Opening\n  lineno: 90\n"
        "2020-01-04 pad Assets:Bank Equity:Other\n  lineno: 90\n"
        "2020-01-05 balance Assets:Cash  50.00 USD\n"
        "2020-01-05 balance Assets:Bank  9.00 USD\n"
    )
    assert sorted(told(p) for p in got) == [
        (D(2020, 1, 4), "Assets:Bank", "Equity:Other", "Assets:Bank", D(2020, 1, 5)),
        (D(2020, 1, 4), "Assets:Cash", "Equity:Opening", "Assets:Cash", D(2020, 1, 5)),
    ]
    assert [len(p.pads) for p in got] == [1, 1]


def test_the_reader_reads_only_what_beancount_states() -> None:
    """A check its padding's postings do not point at (no balance at their place) is not told: the reader never falls
    back to the pad's account or the next check by date."""
    entries, _, _ = loader.load_string(
        OPENS + "2020-01-04 pad Assets:Cash Equity:Opening\n2020-01-05 balance Assets:Cash  50.00 USD\n"
    )
    moved = [
        e._replace(meta={**e.meta, "lineno": 999}) if isinstance(e, port.Balance) else e
        for e in entries  # a plugin that rebuilt the check's metadata after the pad ran
    ]
    (p,) = padding.read(moved)
    assert p.checks == ()
    assert p.check is None


# ---- S1070 fix round 1 (verifier V1, red team RT1-1, RT1-2): each fact the reader matches has a case where only it
# differs, so dropping it is seen. Expected values read off the ledger text and Beancount's `ops/pad.py`.


def read_with_errors(text: str) -> tuple[padding.Padding, ...]:
    """A load whose only errors are Beancount's "Unused Pad entry" (a twin pad that Beancount never uses)."""
    entries, errors, _ = loader.load_string(OPENS + text)
    assert [e.message for e in errors if e.message != "Unused Pad entry"] == []
    return padding.read(entries)


def test_two_checks_at_one_place_differing_only_in_account_are_not_told() -> None:
    (p,) = read(
        "2020-01-01 pad Assets:Cash Equity:Opening\n"
        "2020-01-05 balance Assets:Cash  100.00 USD\n  lineno: 50\n"
        "2020-01-05 balance Assets:Bank  0.00 USD\n  lineno: 50\n"
    )
    assert len(p.checks) == 2
    assert p.check is None


def test_two_checks_of_one_account_at_one_place_differing_only_in_day_are_not_told() -> None:
    """The pad, dated after the first check, fills the second (2020-01-09); the first (passing, before any pad)
    claims the same place. A fill names the check's day, so it is not told."""
    (p,) = read(
        "2020-01-05 balance Assets:Cash  0.00 USD\n  lineno: 50\n"
        "2020-01-06 pad Assets:Cash Equity:Opening\n"
        "2020-01-09 balance Assets:Cash  100.00 USD\n  lineno: 50\n"
    )
    assert p.check is None


def test_two_pads_at_one_place_differing_only_in_day_are_told_apart() -> None:
    got = read(
        "2020-01-02 pad Assets:Cash Equity:Opening\n  lineno: 90\n"
        "2020-01-05 balance Assets:Cash  10.00 USD\n"
        "2020-01-07 pad Assets:Cash Equity:Opening\n  lineno: 90\n"
        "2020-01-09 balance Assets:Cash  15.00 USD\n"
    )
    assert sorted((p.transaction.date, [q.date for q in p.pads]) for p in got) == [
        (D(2020, 1, 2), [D(2020, 1, 2)]),
        (D(2020, 1, 7), [D(2020, 1, 7)]),
    ]


def test_two_pads_of_one_account_and_day_at_one_place_differing_only_in_source_are_told_apart() -> None:
    """Beancount's later pad is the active one (the earlier is unused); the padding is its pad's only."""
    (p,) = read_with_errors(
        "2020-01-02 pad Assets:Cash Equity:Opening\n  lineno: 90\n"
        "2020-01-02 pad Assets:Cash Equity:Other\n  lineno: 90\n"
        "2020-01-05 balance Assets:Cash  10.00 USD\n"
    )
    assert [q.source_account for q in p.pads] == ["Equity:Other"] == [p.transaction.postings[1].account]


def test_two_pads_of_one_day_and_source_at_one_place_differing_only_in_account_are_told_apart() -> None:
    got = read(
        "2020-01-02 pad Assets:Cash Equity:Opening\n  lineno: 90\n"
        "2020-01-02 pad Assets:Bank Equity:Opening\n  lineno: 90\n"
        "2020-01-05 balance Assets:Cash  10.00 USD\n"
        "2020-01-05 balance Assets:Bank  7.00 USD\n"
    )
    assert sorted((p.into.account, [q.account for q in p.pads]) for p in got) == [
        ("Assets:Bank", ["Assets:Bank"]),
        ("Assets:Cash", ["Assets:Cash"]),
    ]


def test_a_posting_a_plugin_adds_keeps_the_padding_paired_by_place() -> None:
    """Verifier V4: a plugin that appends a posting to Beancount's padding transaction: the padding is still paired
    by place (v0.2.2 paired it so too)."""
    entries, _, _ = loader.load_string(
        OPENS + "2020-01-04 pad Assets:Cash Equity:Opening\n2020-01-05 balance Assets:Cash  50.00 USD\n"
    )

    def third(e: port.Directive) -> port.Directive:
        if isinstance(e, port.Transaction) and e.flag == "P":
            return e._replace(postings=[*e.postings, e.postings[1]._replace(account="Equity:Other")])
        return e

    (p,) = padding.read([third(e) for e in entries])
    assert told(p) == (D(2020, 1, 4), "Assets:Cash", "Equity:Opening", "Assets:Cash", D(2020, 1, 5))
    assert not p.exact  # not Beancount's shape: a fill the plan needs from it is refused (V2-3)


def test_a_padding_whose_postings_a_plugin_reordered_is_still_paired_by_place() -> None:
    """Verifier round 2, V2-3: read by place as v0.2.2 did (the mirror's pairing), never as Beancount's statement."""
    entries, _, _ = loader.load_string(
        OPENS + "2020-01-04 pad Assets:Cash Equity:Opening\n2020-01-05 balance Assets:Cash  50.00 USD\n"
    )
    swapped = [
        e._replace(postings=list(reversed(e.postings))) if isinstance(e, port.Transaction) and e.flag == "P" else e
        for e in entries
    ]
    (p,) = padding.read(swapped)
    assert told(p) == (D(2020, 1, 4), "Assets:Cash", "Equity:Opening", "Assets:Cash", D(2020, 1, 5))
    assert not p.exact


def test_a_reshaped_padding_at_a_place_two_pads_share_names_the_pad_of_its_own_day() -> None:
    """Verifier round 3, V3-3: an older pad of Assets:Bank whose `lineno: 7` claims the Assets:Cash pad's line, and a
    plugin that reorders both paddings. Each padding is read by place; of the pads there, the one dated the padding's
    own day is its pad (a stated fact: Beancount dates the padding its pad's day), so the mirror shows the right one."""
    entries, errors, _ = loader.load_string(
        OPENS
        + "2020-01-03 pad Assets:Bank Equity:Other\n  lineno: 8\n"  # lines 6-7, claims line 8
        + "2020-01-02 pad Assets:Cash Equity:Opening\n"  # line 8
        + "2020-01-05 balance Assets:Cash  10.00 USD\n"
        + "2020-01-06 balance Assets:Bank  3.00 USD\n"
    )
    assert [e.message for e in errors] == []
    swapped = [
        e._replace(postings=list(reversed(e.postings))) if isinstance(e, port.Transaction) and e.flag == "P" else e
        for e in entries
    ]
    got = padding.read(swapped)
    assert sorted((p.transaction.date, p.exact, [(q.date, q.account) for q in p.pads]) for p in got) == [
        (D(2020, 1, 2), False, [(D(2020, 1, 2), "Assets:Cash")]),
        (D(2020, 1, 3), False, [(D(2020, 1, 3), "Assets:Bank")]),
    ]
