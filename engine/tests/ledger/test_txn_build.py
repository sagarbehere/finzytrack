"""The engine's one transaction builder (`ledger.core.txn_build`; A-transactions B-J16, TS4; I-investments [JR-M12];
S1011): each part's text, Beancount's reading of it, and each refusal.

Every expectation comes from Beancount: its own parse of the built text (never the builder's), with its parser's
record of the written cost and price (`beancount_port.recording_written`) where the form matters.
"""

from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Any

import pytest
from beancount.core import data
from beancount.core.number import MISSING
from beancount.parser import parser

from ledger_engine.ledger.core import meta_values, postings, txn_build
from ledger_engine.ledger.core import source_edit as se

pytestmark = [pytest.mark.inv("INV-02"), pytest.mark.inv("INV-21")]

PATH = "/x/main.beancount"


def txn(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "date": "2024-03-01",
        "flag": "*",
        "narration": "dinner",
        "postings": [
            {"account": "Expenses:Food", "units": "45.00", "commodity": "USD"},
            {"account": "Liabilities:Card"},
        ],
    }
    return {**base, **over}


def built(value: dict[str, Any], allowed: frozenset[str] = frozenset()) -> str:
    out = txn_build.build(value, PATH, allowed)
    assert not isinstance(out, se.Refusal), out
    return out[1]


def refused(value: object, reason: se.Reason = se.Reason.BAD_REQUEST) -> se.Refusal:
    out = txn_build.build(value, PATH)
    assert isinstance(out, se.Refusal), out
    assert out.reason == reason, out
    return out


def parse(text: str) -> data.Transaction:
    entries, errors, _ = parser.parse_string(text)
    assert not errors, errors
    (t,) = entries
    assert isinstance(t, data.Transaction)
    return t


def exact(a: object, b: str) -> bool:
    return isinstance(a, Decimal) and a.as_tuple() == Decimal(b).as_tuple()


# ---- the text -----------------------------------------------------------------------------------------------------


def test_the_brief_example_sale_is_written_for_beancount_to_book() -> None:
    value = {
        "date": "2024-03-01",
        "flag": "*",
        "payee": "Broker",
        "narration": "sell",
        "postings": [
            {
                "account": "Assets:Broker",
                "units": "-5",
                "commodity": "VTI",
                "cost": {"form": "{}"},
                "price": {"form": "@", "number": "120.00", "currency": "USD"},
            },
            {"account": "Assets:Cash", "units": "600.00", "commodity": "USD"},
            {"account": "Income:Gains"},
        ],
    }
    assert built(value) == (
        '2024-03-01 * "Broker" "sell"\n'
        "  Assets:Broker  -5 VTI {} @ 120.00 USD\n"
        "  Assets:Cash  600.00 USD\n"
        "  Income:Gains\n"
    )


def test_the_first_line_metadata_and_posting_metadata() -> None:
    value = txn(
        payee="",
        tags=["work", "a-b"],
        links=["r1"],
        meta=[
            {"key": "memo", "kind": "text", "value": 'say "hi" \\ there'},
            {"key": "when", "kind": "date", "value": "2024-02-29"},
            {"key": "rate", "kind": "number", "value": "-0.0100"},
            {"key": "ok", "kind": "bool", "value": "FALSE"},
            {"key": "acct", "kind": "account", "value": "Assets:Cash"},
            {"key": "cur", "kind": "commodity", "value": "EUR"},
            {"key": "fee", "kind": "amount", "value": "1.50 USD"},
        ],
        postings=[
            {
                "account": "Expenses:Food",
                "units": "45.00",
                "commodity": "USD",
                "meta": [{"key": "note", "kind": "text", "value": "x"}, {"key": "nn", "kind": "number", "value": "7"}],
            },
            {"account": "Liabilities:Card", "units": "-45.00", "commodity": "USD"},
        ],
    )
    text = built(value)
    assert text == (
        '2024-03-01 * "" "dinner" #a-b #work ^r1\n'
        '  memo: "say \\"hi\\" \\\\ there"\n'
        "  when: 2024-02-29\n"
        "  rate: -0.0100\n"
        "  ok: FALSE\n"
        "  acct: Assets:Cash\n"
        "  cur: EUR\n"
        "  fee: 1.50 USD\n"
        "  Expenses:Food  45.00 USD\n"
        '    note: "x"\n'
        "    nn: 7\n"
        "  Liabilities:Card  -45.00 USD\n"
    )
    t = parse(text)
    assert t.payee == ""
    assert t.meta["memo"] == 'say "hi" \\ there'
    assert t.meta["when"] == datetime.date(2024, 2, 29)
    assert exact(t.meta["rate"], "-0.0100")
    assert t.meta["ok"] is False
    assert exact((t.postings[0].meta or {})["nn"], "7")


@pytest.mark.parametrize(
    ("posting", "line"),
    [
        (
            {"units": "10", "commodity": "VTI", "cost": {"form": "{}", "per": "100.5", "currency": "USD"}},
            "10 VTI {100.5 USD}",
        ),
        (
            {"units": "10", "commodity": "VTI", "cost": {"form": "{}", "total": "1005.00", "currency": "USD"}},
            "10 VTI {# 1005.00 USD}",
        ),
        (
            {"units": "10", "commodity": "VTI", "cost": {"form": "{}", "per": "100", "total": "5", "currency": "USD"}},
            "10 VTI {100 # 5 USD}",
        ),
        (
            {
                "units": "10",
                "commodity": "VTI",
                "cost": {"form": "{{}}", "total": "26140.00", "currency": "USD", "date": "2026-11-30", "label": "stmt"},
            },
            '10 VTI {{26140.00 USD, 2026-11-30, "stmt"}}',
        ),
        ({"units": "-5", "commodity": "VTI", "cost": {"form": "{}"}}, "-5 VTI {}"),
        ({"units": "-5", "commodity": "VTI", "cost": {"form": "{}", "date": "2024-01-10"}}, "-5 VTI {2024-01-10}"),
        ({"units": "-5", "commodity": "VTI", "cost": {"form": "{}", "label": "first"}}, '-5 VTI {"first"}'),
        (
            {"units": "5", "commodity": "EUR", "price": {"form": "@", "number": "1.10", "currency": "USD"}},
            "5 EUR @ 1.10 USD",
        ),
        (
            {"units": "5", "commodity": "EUR", "price": {"form": "@@", "number": "5.50", "currency": "USD"}},
            "5 EUR @@ 5.50 USD",
        ),
        ({"units": "-12.500", "commodity": "USD"}, "-12.500 USD"),
        ({"units": "12"}, "12"),
        ({"commodity": "USD"}, "USD"),
    ],
    ids=lambda v: v if isinstance(v, str) else "",
)
def test_each_posting_form_is_written_and_read_back_as_beancount_reads_it(posting: dict[str, Any], line: str) -> None:
    other = (
        {"account": "Assets:Cash"}
        if "units" in posting
        else {"account": "Assets:Cash", "units": "1", "commodity": "USD"}
    )
    text = built(txn(postings=[{"account": "Assets:Broker", **posting}, other]))
    assert text.split("\n")[1] == f"  Assets:Broker  {line}"


def test_a_total_cost_and_a_total_price_are_held_as_written() -> None:
    """Beancount's parser divides `@@` and folds `{{}}` into `{}`: the read-back uses its record of the form."""
    p = postings.parse_alone(
        built(
            txn(
                postings=[
                    {
                        "account": "Assets:B",
                        "units": "10",
                        "commodity": "VTI",
                        "cost": {"form": "{{}}", "total": "1000.00", "currency": "USD"},
                    },
                    {
                        "account": "Assets:C",
                        "units": "5",
                        "commodity": "EUR",
                        "price": {"form": "@@", "number": "5.50", "currency": "USD"},
                    },
                    {"account": "Assets:Cash"},
                ]
            )
        ),
        PATH,
    )
    assert p is not None
    _, forms = p
    assert forms[0].cost == "{{}}"
    assert forms[1].price == "@@"


def test_an_elided_leg_is_left_for_beancount_to_fill_in() -> None:
    t = parse(built(txn()))
    assert t.postings[1].units is MISSING or getattr(t.postings[1].units, "number", None) is MISSING


def test_identity_keys_are_written_only_by_a_producer_that_may() -> None:
    """Import's key policy (I7): `import-key` on the anchor posting; never by `txn.batch` (B-J19)."""
    leg = {
        "account": "Assets:Bank",
        "units": "-45.00",
        "commodity": "USD",
        "meta": [{"key": "import-key", "kind": "text", "value": "v1:ofx:abc"}],
    }
    value = txn(postings=[{"account": "Expenses:Food"}, leg])
    text = built(value, frozenset({"import-key"}))
    assert '    import-key: "v1:ofx:abc"\n' in text
    refused(value, se.Reason.IDENTITY_KEY)


# ---- the refusals -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "x",
        {"date": "2024-03-01"},
        txn(extra=1),
        txn(date="2024-02-30"),
        txn(date="24-03-01"),
        txn(date="20240301"),
        txn(flag="x"),
        txn(flag="**"),
        txn(narration=3),
        txn(narration="a\nb"),
        txn(narration="bidi ‮"),
        txn(payee="zero​width"),
        txn(tags=["a b"]),
        txn(tags=["a", "a"]),
        txn(links="r1"),
        txn(meta={"memo": "x"}),
        txn(meta=[{"key": "memo", "kind": "text"}]),
        txn(meta=[{"key": "m", "kind": "text", "value": "x"}]),
        txn(meta=[{"key": "memo", "kind": "text", "value": "x"}, {"key": "memo", "kind": "text", "value": "y"}]),
        txn(meta=[{"key": "lineno", "kind": "number", "value": "3"}]),
        txn(meta=[{"key": "document", "kind": "text", "value": "a.pdf"}]),
        txn(meta=[{"key": "n", "kind": "number", "value": "1e3"}]),
        txn(postings=[]),
        txn(postings="x"),
        txn(postings=[{"units": "1", "commodity": "USD"}]),
        txn(postings=[{"account": "Assets:Cash", "units": "1", "commodity": "USD", "flag": "!"}]),
        txn(postings=[{"account": "Assets:Cash"}, {"account": "Expenses:Food"}]),
        txn(postings=[{"account": "Assets:Cash"}]),
        txn(
            postings=[
                {"account": "Assets:Cash", "units": "1", "commodity": "USD"},
                {"account": "Expenses:A"},
                {"account": "Expenses:B"},
            ]
        ),
        txn(postings=[{"account": "Assets:Cash", "units": "-0", "commodity": "USD"}, {"account": "Expenses:Food"}]),
        txn(postings=[{"account": "Assets:Cash", "units": "1,000", "commodity": "USD"}, {"account": "Expenses:Food"}]),
        txn(postings=[{"account": "Assets:Cash", "units": "1", "commodity": "usd"}, {"account": "Expenses:Food"}]),
        txn(postings=[{"account": "Assets Cash", "units": "1", "commodity": "USD"}, {"account": "Expenses:Food"}]),
        txn(
            postings=[
                {"account": "Assets:Cash", "units": "1", "commodity": "USD", "cost": {"form": "{{}}", "per": "1"}},
                {"account": "Expenses:Food"},
            ]
        ),
        txn(
            postings=[
                {"account": "Assets:Cash", "units": "1", "commodity": "USD", "price": {"form": "@", "number": "1"}},
                {"account": "Expenses:Food"},
            ]
        ),
        txn(
            postings=[
                {
                    "account": "Assets:Broker",
                    "units": "0",
                    "commodity": "VTI",
                    "price": {"form": "@@", "number": "10", "currency": "USD"},
                },
                {"account": "Assets:Cash"},
            ]
        ),
        txn(
            postings=[
                {
                    "account": "Assets:Broker",
                    "units": "0",
                    "commodity": "VTI",
                    "cost": {"form": "{{}}", "total": "10", "currency": "USD"},
                },
                {"account": "Assets:Cash"},
            ]
        ),
        txn(
            postings=[
                {
                    "account": "Assets:Broker",
                    "commodity": "VTI",
                    "price": {"form": "@@", "number": "10", "currency": "USD"},
                },
                {"account": "Assets:Cash", "units": "1", "commodity": "USD"},
            ]
        ),
        txn(
            postings=[
                {"account": "Assets:Cash", "units": "-" + "9" * 30, "commodity": "USD"},
                {"account": "Expenses:Food"},
            ]
        ),
        txn(
            postings=[
                {
                    "account": "Assets:Cash",
                    "units": "1",
                    "commodity": "USD",
                    "meta": [{"key": "import-key", "kind": "text", "value": "v1:h:x"}],
                },
                {"account": "Expenses:Food"},
            ]
        ),
    ],
    ids=lambda v: "",
)
def test_a_request_that_is_not_one_transaction_beancount_reads_as_asked_is_refused(value: object) -> None:
    out = txn_build.build(value, PATH)
    assert isinstance(out, se.Refusal), out
    # S1079: a posting shape is refused with its own reason (each pinned in `test_refusal_reasons.py`)
    shapes = (se.Reason.NEGATIVE_PRICE, se.Reason.UNITS_LEFT_OUT, se.Reason.ZERO_UNDER_TOTAL)
    assert out.reason in (se.Reason.BAD_REQUEST, se.Reason.IDENTITY_KEY, *shapes), out


@pytest.mark.parametrize("key", sorted(meta_values.IDENTITY_KEYS))
def test_every_identity_key_is_refused_on_the_transaction_and_on_a_posting(key: str) -> None:
    on_txn = txn(meta=[{"key": key, "kind": "text", "value": "v"}])
    refused(on_txn, se.Reason.IDENTITY_KEY)
    leg = {
        "account": "Expenses:Food",
        "units": "1",
        "commodity": "USD",
        "meta": [{"key": key, "kind": "text", "value": "v"}],
    }
    refused(txn(postings=[leg, {"account": "Assets:Cash"}]), se.Reason.IDENTITY_KEY)


def test_the_read_back_refuses_a_text_beancount_reads_otherwise() -> None:
    """Faults injected into the text (never produced by `text_of`): each is caught by Beancount's reading."""
    t = txn_build.spec_of(txn(meta=[{"key": "memo", "kind": "text", "value": "x"}], tags=["a"]))
    assert isinstance(t, txn_build.Txn)
    good = txn_build.text_of(t)
    assert txn_build.reads(good, PATH, t) is None
    for bad in (
        good.replace("2024-03-01", "2024-03-02"),
        good.replace("* ", "! ", 1),
        good.replace('"dinner"', '"Dinner"'),
        good.replace('"dinner"', '"x" "dinner"'),
        good.replace(" #a", ""),
        good.replace(" #a", " #a ^l"),
        good.replace('memo: "x"', 'memo: "y"'),
        good.replace('  memo: "x"\n', ""),
        good.replace("45.00 USD", "45.0 USD"),
        good.replace("45.00 USD", "45.00 EUR"),
        good.replace("Expenses:Food", "Expenses:Fun"),
        good.replace("  Liabilities:Card\n", "  Liabilities:Card  -45.00 USD\n"),
        good.replace("  Liabilities:Card\n", "  ! Liabilities:Card\n"),
        good.replace("  Liabilities:Card\n", "  Liabilities:Card\n    k: 1\n"),
        good.replace("  Liabilities:Card\n", "  Liabilities:Card\n  Assets:Cash  0 USD\n"),
        good.replace("45.00 USD", "45.00 USD @ 1 EUR"),
        good.replace("45.00 USD", "45.00 USD {1 EUR}"),
        good + '2024-03-02 * "more"\n  Assets:Cash  0 USD\n',
    ):
        assert bad != good
        assert txn_build.reads(bad, PATH, t) is not None, bad


def test_no_count_or_length_cap_of_txn_add_applies() -> None:
    """R2-T20: `txn_add`'s caps (100 postings, 1,000 characters) are not the builder's."""
    legs = [{"account": f"Expenses:E{i}", "units": "1.00", "commodity": "USD"} for i in range(150)]
    text = built(txn(narration="n" * 1500, postings=[*legs, {"account": "Assets:Cash"}]))
    assert len(parse(text).postings) == 151


def test_the_read_back_holds_an_added_postings_metadata_by_type_and_scale() -> None:
    """Faults in a posting's metadata lines (never produced by `text_of`)."""
    leg = {
        "account": "Expenses:Food",
        "units": "45.00",
        "commodity": "USD",
        "meta": [{"key": "rate", "kind": "number", "value": "1.50"}],
    }
    t = txn_build.spec_of(txn(postings=[leg, {"account": "Assets:Cash"}]))
    assert isinstance(t, txn_build.Txn)
    good = txn_build.text_of(t)
    assert "    rate: 1.50\n" in good
    assert txn_build.reads(good, PATH, t) is None
    for bad in (
        good.replace("    rate: 1.50\n", "    rate: 1.5\n"),
        good.replace("    rate: 1.50\n", "    rate: 2.50\n"),
        good.replace("    rate: 1.50\n", '    rate: "1.50"\n'),
        good.replace("    rate: 1.50\n", ""),
        good.replace("    rate: 1.50\n", "    rate: 1.50\n    more: 1\n"),
        good.replace("  Assets:Cash\n", "  Assets:Cash\n    more: 1\n"),
    ):
        assert bad != good
        assert txn_build.reads(bad, PATH, t) is not None, bad


def test_a_key_given_twice_is_refused_by_beancounts_parse() -> None:
    meta = [{"key": "memo", "kind": "text", "value": "x"}, {"key": "memo", "kind": "text", "value": "y"}]
    refused(txn(meta=meta))


def test_the_read_back_holds_the_transactions_metadata_by_type_scale_and_order() -> None:
    """The verifier's F3: the head's metadata is compared as `repr` (type, scale, order), never by value."""
    meta = [{"key": "rate", "kind": "number", "value": "1.50"}, {"key": "memo", "kind": "text", "value": "x"}]
    t = txn_build.spec_of(txn(meta=meta))
    assert isinstance(t, txn_build.Txn)
    good = txn_build.text_of(t)
    assert txn_build.reads(good, PATH, t) is None
    for bad in (
        good.replace("  rate: 1.50\n", "  rate: 1.5\n"),
        good.replace("  rate: 1.50\n", "  rate: 1.500\n"),
        good.replace('  memo: "x"\n', "  memo: TRUE\n"),
        good.replace('  rate: 1.50\n  memo: "x"\n', '  memo: "x"\n  rate: 1.50\n'),
    ):
        assert bad != good
        assert txn_build.reads(bad, PATH, t) is not None, bad


def test_units_left_out_under_a_cost_are_refused() -> None:
    """RT-1: Beancount would book a lot with no date."""
    for cost in (
        {"form": "{}", "per": "100.00", "currency": "USD"},
        {"form": "{}"},
        {"form": "{{}}", "total": "300.00", "currency": "USD"},
    ):
        leg = {"account": "Assets:Broker", "commodity": "VTI", "cost": cost}
        legs = [leg, {"account": "Assets:Cash", "units": "-300.00", "commodity": "USD"}]
        out = refused(txn(postings=legs), se.Reason.UNITS_LEFT_OUT)  # S1079: its own reason
        assert out.detail == postings.UNITS_UNDER_COST, cost


# -- S1021 (BL-0493, R-19): the one read-back holds each written number's characters; a flag's type -----------------


def test_s1021_the_read_back_holds_each_written_number_to_the_request() -> None:
    """D2 (`txn_add.matches`' rule, now the one builder's): the first number Beancount's lexer reads on a posting's
    line is its units, alone, with exactly the request's characters. Each text below books the same number as asked
    (digits and scale), so only this rule refuses it."""
    t = txn_build.spec_of(
        txn(postings=[*txn()["postings"][:1], {"account": "Assets:Cash", "units": "-45.00", "commodity": "USD"}])
    )
    assert isinstance(t, txn_build.Txn)
    good = txn_build.text_of(t)
    assert txn_build.reads(good, PATH, t) is None
    for bad in (
        good.replace("  45.00 USD", "  +45.00 USD"),
        good.replace("  45.00 USD", "  045.00 USD"),
        good.replace("  45.00 USD", "  (45.00) USD"),
        good.replace("  45.00 USD", "  40.00 + 5.00 USD"),
        good.replace("  45.00 USD", "  45.00 + 0.00 USD"),
        good.replace("  45.00 USD", "  45.00 * 1 USD"),
        good.replace("  -45.00 USD", "  -(45.00) USD"),
        good.replace("  -45.00 USD", "  -045.00 USD"),
    ):
        assert bad != good, bad
        assert txn_build.reads(bad, PATH, t) is not None, bad


def test_s1021_a_negative_amount_beancount_rounds_is_refused() -> None:
    """@regression-guard (the builder's `_exact` held it on the base). S0235 round 1, DS-F1, on the one builder:
    Beancount negates a written number in its 28-digit context, so a negative amount of 29 digits would be booked
    rounded; refused. The positive one is kept exactly and planned."""
    refused(
        txn(
            postings=[
                {"account": "Expenses:Food", "units": "-11111111111111111111111111111", "commodity": "USD"},
                {"account": "Assets:Cash"},
            ]
        )
    )
    built(
        txn(
            postings=[
                {"account": "Expenses:Food", "units": "11111111111111111111111111111", "commodity": "USD"},
                {"account": "Assets:Cash"},
            ]
        )
    )


@pytest.mark.parametrize("flag", [["*"], {"f": 1}, 42, None])
def test_s1021_a_flag_of_another_type_is_refused_never_a_fault(flag: object) -> None:
    """D5: a flag that is not text is the caller's error (`bad_request`), never a `TypeError`."""
    refused(txn(flag=flag))
