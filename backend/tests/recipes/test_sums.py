"""`groupBy`, `appendTotal` and `runningSum` (B-core B.4, B.8, B.15 BC8; S2526's Brief, its table of what is never
guessed, and the owner's two answers of 2026-12-31). The figures are worked out by hand."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal, localcontext
from typing import Any

import pytest

from app.recipes.core.frames import Column, Frame, typed
from app.recipes.core.issues import Issue
from tests.recipes.sums_support import MONEY, held, made, money, names, refused, tried

pytestmark = [
    pytest.mark.cap("CAP-TX-GROUPBY"),
    pytest.mark.cap("CAP-TX-APPENDTOTAL"),
    pytest.mark.cap("CAP-TX-RUNNINGSUM"),
    pytest.mark.inv("INV-06"),
]

TWO = money(
    ("Food", "2026-01", "USD", "10.10"),
    ("Food", "2026-01", "EUR", "5"),
    ("Rent", "2026-01", "USD", "0.20"),
    ("Food", "2026-02", "USD", "-3.00"),
)
SUMMING: dict[str, dict[str, Any]] = {
    "groupBy": {"key": "currency", "sum": ["amount"]},
    "appendTotal": {"field": "amount"},
    "runningSum": {"fields": ["amount"]},
}
"""A call of each function that adds up the column `amount`, and where the argument that names it stands."""
AT = {"groupBy": "/sum/0", "appendTotal": "/field", "runningSum": "/fields/0"}
each = pytest.mark.parametrize("fn", list(SUMMING))


# -- one currency, one day ---------------------------------------------------------------------------------------------


def test_a_group_of_two_currencies_is_two_rows() -> None:
    """L5-13. Must not pass: 12.30 of two currencies under one name."""
    got = made("groupBy", TWO, key="account", sum=["amount"])
    assert names(got) == ["account", "currency", "amount"]
    assert got.columns[2] == MONEY[3]  # still money of its currency, and still to be added
    assert got.rows == (("Food", "USD", "7.10"), ("Food", "EUR", "5"), ("Rent", "USD", "0.20"))


def test_a_total_is_of_one_currency_whatever_the_group_says() -> None:
    got = made("appendTotal", TWO, field="amount", groupField="period", label="All")
    assert got.rows[4:] == (
        ("All", "2026-01", "USD", "10.30", True),
        ("All", "2026-01", "EUR", "5", True),
        ("All", "2026-02", "USD", "-3.00", True),
    )
    assert [row[-1] for row in got.rows[:4]] == [False] * 4
    assert made("appendTotal", TWO, field="amount").rows[4:] == (
        ("Total", None, "USD", "7.30", True),
        ("Total", None, "EUR", "5", True),
    )


def test_a_running_total_is_of_one_currency() -> None:
    got = made("runningSum", TWO, fields=["amount"], orderBy="account")
    assert names(got)[-1] == "cumulativeAmount"
    assert [(row[0], row[2], row[-1]) for row in got.rows] == [
        ("Food", "USD", "10.10"),
        ("Food", "EUR", "5"),
        ("Food", "USD", "7.10"),
        ("Rent", "USD", "7.30"),
    ]


def test_two_amounts_of_a_row_in_two_currencies_stand_apart() -> None:
    """Units of a fund and what was paid: a group for each pair, each sum beside its own unit."""
    columns = (
        Column("n", "units", "fund"),
        Column("fund", "text"),
        Column("paid", "money", "ccy"),
        Column("ccy", "text"),
        Column("broker", "text"),
    )
    rows = (("1.5", "VTI", "100", "USD", "x"), ("2", "VTI", "150.5", "USD", "x"), ("1", "VTI", "90", "EUR", "x"))
    got = made("groupBy", Frame("rows", columns, rows), key="broker", sum=["n", "paid"])
    assert names(got) == ["broker", "fund", "ccy", "n", "paid"]
    assert got.rows == (("x", "VTI", "USD", "3.5", "250.5"), ("x", "VTI", "EUR", "1", "90"))


DAYS = held(
    ("Bank", "2026-01", "USD", "1000"),
    ("Cash", "2026-01", "USD", "100"),
    ("Bank", "2026-02", "USD", "1100"),
    ("Bank", "2026-02", "EUR", "7"),
)


def test_balances_of_different_days_are_an_error_that_says_why() -> None:
    """The owner: "Never add them". Must not pass: 2,200, which nobody ever had."""
    for fn, args, at in (
        ("groupBy", {"key": "account", "sum": ["balance"]}, "/args/sum/0"),
        ("groupBy", {"key": "currency", "sum": ["balance"]}, "/args/sum/0"),
        ("appendTotal", {"field": "balance"}, "/args/field"),
        ("appendTotal", {"field": "balance", "labelField": "period", "groupField": "account"}, "/args/field"),
        ("runningSum", {"fields": ["balance"], "orderBy": "period"}, "/args/fields/0"),
        ("runningSum", {"fields": ["balance"]}, "/args/fields/0"),
    ):
        got, said = tried(fn, DAYS, **args)
        assert got is None
        why = '"balance" is what is held on one day, and these rows are of different days'
        assert said == [("NOT_ADDITIVE", at, {"why": why})], (fn, args)


def test_balances_of_one_day_add_up() -> None:
    by_month = made("groupBy", DAYS, key="period", sum=["balance"])
    assert names(by_month) == ["period", "currency", "period_to", "balance"]
    assert by_month.rows == (
        ("2026-01", "USD", "2026-01-31", "1100"),
        ("2026-02", "USD", "2026-02-28", "1100"),
        ("2026-02", "EUR", "2026-02-28", "7"),
    )
    totals = made("appendTotal", DAYS, field="balance", groupField="period").rows[4:]
    assert [(row[1], row[3], row[4], row[5]) for row in totals] == [
        ("2026-01", "2026-01-31", "USD", "1100"),
        ("2026-02", "2026-02-28", "USD", "1100"),
        ("2026-02", "2026-02-28", "EUR", "7"),
    ]
    january = made("where", DAYS, field="period", equals="2026-01")
    assert [row[-1] for row in made("runningSum", january, fields=["balance"]).rows] == ["1000", "1100"]


@pytest.mark.parametrize(
    "chain",
    [
        [("sortBy", {"field": "balance"})],
        [("where", {"field": "currency", "equals": "USD"})],
        [("limit", {"count": 3})],
        [("pluck", {"field": "balance"})],
        [("groupBy", {"key": "period", "sum": ["balance"]})],
        [
            ("groupBy", {"key": "period", "sum": ["balance"]}),
            ("pluck", {"field": "balance"}),
            ("sortBy", {"field": "balance"}),
        ],
    ],
    ids=lambda chain: "-".join(fn for fn, _ in chain),
)
def test_a_balance_stays_of_its_day_through_every_function(chain: list[tuple[str, dict[str, Any]]]) -> None:
    """Must not pass: a mark lost on the way, and the next function adding January to February."""
    frame = DAYS
    for fn, args in chain:
        frame = made(fn, frame, **args)
    for fn, args in (("groupBy", {"key": [], "sum": ["balance"]}), ("runningSum", {"fields": ["balance"]})):
        assert refused(fn, frame, **args)[0] == "NOT_ADDITIVE"


def test_a_balance_not_known_is_still_of_its_day() -> None:
    frame = held(("Bank", "2026-01", "USD", "1000"), ("Bank", "2026-02", "USD", None))
    assert refused("appendTotal", frame, field="balance")[0] == "NOT_ADDITIVE"


# -- what is not known -------------------------------------------------------------------------------------------------

GAPS = money(
    ("A", "2026-01", "USD", None),
    ("B", "2026-01", "USD", "10"),
    ("C", "2026-02", "USD", None),
    ("D", "2026-02", None, None),
)


def test_what_is_known_is_added_and_the_rest_is_told() -> None:
    """The owner: "Total what is known, say so". Must not pass: 0 for a total of nothing known, or no word of it."""
    assert made("groupBy", GAPS, unknown=3, key="period", sum=["amount"]).rows == (
        ("2026-01", "USD", "10"),
        ("2026-02", "USD", None),
        ("2026-02", None, None),
    )
    assert [row[2:] for row in made("appendTotal", GAPS, unknown=3, field="amount").rows[4:]] == [
        ("USD", "10", True),
        (None, None, True),
    ]
    made("appendTotal", GAPS, unknown=3, field="amount", count=1)  # of all the rows, as the total is
    running = made("runningSum", GAPS, unknown=3, fields=["amount"])
    assert [row[-1] for row in running.rows] == [None, "10", "10", None]


def test_a_known_zero_is_known() -> None:
    frame = money(("A", "2026-01", "USD", "0.00"), ("B", "2026-01", "USD", "-0.00"))
    assert made("groupBy", frame, key="currency", sum=["amount"]).rows == (("USD", "0.00"),)


# -- only what is known to add up --------------------------------------------------------------------------------------


@each
@pytest.mark.parametrize(
    ("column", "code"),
    [
        (Column("amount", None), "BAD_ARG"),
        (Column("amount", "text"), "BAD_ARG"),
        (Column("amount", "account"), "BAD_ARG"),
        (Column("amount", "date"), "BAD_ARG"),
        (Column("amount", "bool"), "BAD_ARG"),
        (Column("amount", "number", adds="unstated"), "BAD_ARG"),
        (Column("amount", "percent"), "NOT_ADDITIVE"),
        (Column("amount", "number", adds="never"), "NOT_ADDITIVE"),
        (Column("amount", "money", "currency", adds="totalled"), "NOT_ADDITIVE"),
    ],
    ids=lambda one: f"{one.type}-{one.adds}" if isinstance(one, Column) else one,
)
def test_a_column_adds_up_by_its_type_alone(fn: str, column: Column, code: str) -> None:
    """Must not pass: `amount` taken for money by its name, or its cells by their look."""
    frame = money(("A", "2026-01", "USD", "10"), columns=(*MONEY[:3], column))
    assert refused(fn, frame, **SUMMING[fn]) == (code, AT[fn])
    if column.type is None:  # it says what to do, not that it "holds None values"
        assert 'type "amount" in "columns"' in tried(fn, frame, **SUMMING[fn])[1][0][2]["rule"]
    assert refused(fn, replace(frame, rows=()), **SUMMING[fn]) == (code, AT[fn])  # with no row it says the same


@each
def test_a_querys_numbers_are_added_only_when_its_step_types_them(fn: str) -> None:
    """Brief, item 1. Must not pass: dollars and euros a query cast to REAL, added because SQLite calls them numbers."""
    issues: list[Issue] = []
    query = ["account", "currency", "amount"], [("A", "USD", 1.5), ("B", "EUR", 2)]
    guess = typed(*query, {}, (), issues.append)
    stated = typed(*query, {"amount": "number"}, (), issues.append)
    assert guess is not None
    assert stated is not None
    got, said = tried(fn, guess, **SUMMING[fn])
    assert got is None
    rule = 'type "amount" in "columns": "money:<currency column>"; a "number" has no currency: all rows are added'
    assert said == [("BAD_ARG", f"/args{AT[fn]}", {"rule": rule})]
    args: dict[str, Any] = SUMMING[fn] | ({"key": []} if fn == "groupBy" else {})
    assert made(fn, stated, **args).rows[-1][-1 - (fn == "appendTotal")] == Decimal("3.5")


def test_totals_are_never_added_again() -> None:
    """Must not pass: v0.3's groups over a frame with a total row, each figure counted twice."""
    totalled = made("appendTotal", TWO, field="amount")
    assert refused("groupBy", totalled, key="currency", sum=["amount"]) == ("NOT_ADDITIVE", "/sum/0")
    assert refused("runningSum", totalled, fields=["amount"]) == ("NOT_ADDITIVE", "/fields/0")
    assert refused("appendTotal", made("sortBy", totalled, field="amount"), field="amount")[0] == "NOT_ADDITIVE"
    running = made("runningSum", TWO, fields=["amount"])
    assert refused("groupBy", running, key="currency", sum=["cumulativeAmount"]) == ("NOT_ADDITIVE", "/sum/0")
    assert made("groupBy", running, key="currency", sum=["amount"]).rows == (("USD", "7.30"), ("EUR", "5"))


# -- exact -------------------------------------------------------------------------------------------------------------


@each
def test_a_sum_is_exact(fn: str) -> None:
    """INV-06. Must not pass: Python's 28 digits, or floats."""
    frame = money(
        ("A", "2026-01", "USD", "1234567890123456789012345678901234567890.01"),
        ("B", "2026-01", "USD", "0.0000000001"),
        ("C", "2026-01", "USD", "0.10"),
        ("D", "2026-01", "USD", "0.20"),
    )
    with localcontext(prec=5):
        last = made(fn, frame, **SUMMING[fn]).rows[-1]
    assert "1234567890123456789012345678901234567890.3100000001" in last


# -- keys --------------------------------------------------------------------------------------------------------------


def test_keys_are_one_only_when_they_are_equal_and_of_one_kind() -> None:
    columns = (Column("k", None), Column("amount", "number"))
    cells = (1, "1", Decimal("1.0"), True, None, "", "None", "1.0", False, 0)
    frame = Frame("rows", columns, tuple((cell, 1) for cell in cells))
    got = made("groupBy", frame, key="k", sum=["amount"])
    assert [(str(k), n) for k, n in got.rows] == [
        ("1", 2),  # 1 and 1.0, one number
        ("1", 1),
        ("True", 1),
        ("None", 1),
        ("", 1),
        ("None", 1),
        ("1.0", 1),
        ("False", 1),
        ("0", 1),
    ]


@pytest.mark.parametrize("pair", [("A:B", "C"), ("A B", "C"), ("A\0B", "C"), ('A","B', "C"), ("A\u200b", "BC")])
def test_two_accounts_never_merge_by_how_they_are_written(pair: tuple[str, str]) -> None:
    a, b = pair
    joined = f"{a}{b}"
    frame = money(
        (a, b, "USD", "1"), (joined, "", "USD", "2"), ("", joined, "USD", "4"), (a[:1], a[1:] + b, "USD", "8")
    )
    got = made("groupBy", frame, key=["account", "period"], sum=["amount"])
    assert [row[-1] for row in got.rows] == ["1", "2", "4", "8"]


def test_rows_are_never_put_together_by_an_amount() -> None:
    """10 USD and 10 EUR are no group."""
    assert refused("groupBy", TWO, key=["account", "amount"], sum=["amount"]) == ("BAD_ARG", "/key/1")
    assert refused("groupBy", TWO, key="amount", sum=["amount"]) == ("BAD_ARG", "/key")
    assert refused("appendTotal", TWO, field="amount", groupField="amount") == ("BAD_ARG", "/groupField")
    shares = Frame(
        "rows", (Column("n", "units", "fund"), Column("fund", "text"), Column("v", "number")), (("1", "X", 1),)
    )
    assert refused("groupBy", shares, key="n", sum=["v"]) == ("BAD_ARG", "/key")


def test_a_number_is_a_key_or_a_sum_never_both() -> None:
    frame = Frame("rows", (Column("n", "number"), Column("m", "number")), ((1, 2), (1, 3)))
    assert refused("groupBy", frame, key="n", sum=["n"]) == ("BAD_ARG", "/sum/0")
    assert made("groupBy", frame, key=["n", "n"], sum=["m", "m"]).rows == ((1, 5),)


# -- the names ---------------------------------------------------------------------------------------------------------


def test_a_column_nobody_named_is_v03s_only_when_the_frame_has_it() -> None:
    """Brief, item 5."""
    actual = replace(TWO, columns=(*MONEY[:3], replace(MONEY[3], name="actual")))
    assert made("appendTotal", actual).rows[-2][:4] == ("Total", None, "USD", "7.30")
    got, said = tried("appendTotal", TWO)
    assert got is None
    rule = 'name the column in "field"; the step it reads gives no "actual"'
    assert said == [("BAD_ARG", "/args/field", {"rule": rule})]
    other = replace(TWO, columns=(Column("payee", "text"), *MONEY[1:]))
    assert refused("appendTotal", other, field="amount") == ("BAD_ARG", "/labelField")


@pytest.mark.parametrize(
    ("args", "place"),
    [
        ({"field": "nope"}, "/field"),
        ({"field": "amount", "labelField": "nope"}, "/labelField"),
        ({"field": "amount", "groupField": "nope"}, "/groupField"),
        ({"field": "amount", "labelField": "amount"}, "/labelField"),
        ({"field": "amount", "labelField": "currency"}, "/labelField"),
        ({"field": "amount", "labelField": "period", "groupField": "period"}, "/labelField"),
        ({"field": "amount", "groupField": "account"}, "/labelField"),
    ],
)
def test_a_total_needs_a_place_for_its_word(args: dict[str, Any], place: str) -> None:
    """Must not pass: the word written over the total's own currency or group."""
    assert refused("appendTotal", TWO, **args) == ("BAD_ARG", place)


def test_the_word_of_a_total_never_stands_among_dates() -> None:
    assert refused("appendTotal", DAYS, field="balance", labelField="period_from", groupField="period") == (
        "BAD_ARG",
        "/labelField",
    )


def test_no_column_is_given_twice() -> None:
    marked = Frame("rows", (*MONEY, Column("isTotal", "bool")), (("A", "x", "USD", "1", False),))
    assert refused("appendTotal", marked, field="amount") == ("BAD_ARG", "")
    named = Frame("rows", (*MONEY, Column("cumulativeAmount", "text")), (("A", "x", "USD", "1", "?"),))
    assert refused("runningSum", named, fields=["amount"]) == ("BAD_ARG", "/fields/0")
    twins = Frame("rows", (Column("a", "number"), Column("A", "number")), ((1, 2),))
    assert refused("runningSum", twins, fields=["a", "A"]) == ("BAD_ARG", "/fields/1")
    assert names(made("runningSum", twins, fields=["a", "a"])) == ["a", "A", "cumulativeA"]


@each
def test_a_hostile_name_is_a_name(fn: str) -> None:
    name = '=1+1"<b>\n\0{x}'
    frame = replace(TWO, columns=(*MONEY[:3], replace(MONEY[3], name=name)))
    args: dict[str, Any] = {
        k: [name] if v == ["amount"] else name if v == "amount" else v for k, v in SUMMING[fn].items()
    }
    assert "7.30" in {row[-1 - (fn == "appendTotal")] for row in made(fn, frame, **args).rows}


# -- rows --------------------------------------------------------------------------------------------------------------


def test_the_totals_are_of_all_rows_when_only_the_first_are_shown() -> None:
    got = made("appendTotal", TWO, field="amount", count=1)
    assert [(row[0], row[3]) for row in got.rows] == [("Food", "10.10"), ("Total", "7.30"), ("Total", "5")]


def test_a_running_total_goes_in_the_columns_own_order() -> None:
    """Numbers as numbers: v0.3 put 10 before 9."""
    frame = Frame("rows", (Column("n", "number"), Column("m", "number")), ((10, 1), (9, 2), (None, 4)))
    got = made("runningSum", frame, fields=["m"], orderBy="n")
    assert [(row[0], row[2]) for row in got.rows] == [(None, 4), (9, 6), (10, 7)]
    untyped = Frame("rows", (Column("n", None), Column("m", "number")), ((10, 1), ("a", 2)))
    assert refused("runningSum", untyped, fields=["m"], orderBy="n") == ("BAD_ARG", "/orderBy")


@each
def test_no_row_gives_no_sum(fn: str) -> None:
    assert made(fn, money(), **SUMMING[fn]).rows == ()


def test_numbers_stay_numbers() -> None:
    frame = Frame("rows", (Column("k", "text"), Column("n", "number")), (("a", 1), ("a", Decimal("0.5"))))
    assert made("groupBy", frame, key="k", sum=["n"]).rows == (("a", Decimal("1.5")),)
