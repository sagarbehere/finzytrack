"""`ratio` over frames (S2537, BB0b; B-boards B.8 item 13, B.6 "Savings rate fixture"). Every expected rate is
worked out by hand from the spec."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction
from random import Random
from typing import Any

import pytest

from app.domain.money import percent_of
from app.measures.periods import StepFlow
from app.recipes.core.frames import Cell, Column, Frame
from app.recipes.core.functions import KEEPS, RUNS, apply
from app.recipes.core.issues import Issue
from tests.recipes.sums_support import made, names

pytestmark = pytest.mark.cap("CAP-TX-RATIO")

MARCH = StepFlow(date(2026, 3, 1), date(2026, 3, 31), None, False, None, closed=True)
YEAR = StepFlow(date(2026, 1, 1), date(2026, 12, 31), "month", False, "period", closed=True)
CURRENCY = Column("currency", "text")
FLOW = (CURRENCY, Column("flow", "money", "currency", flow=MARCH))
SERIES = (
    Column("period", "text", period=True),
    Column("period_month", "number", adds="never", period=True),
    CURRENCY,
    Column("flow", "money", "currency", flow=YEAR),
)
ACCOUNT = Column("account", "account")
RATE = {"as": "percent", "places": 1}


def flow(*rows: tuple[Cell, ...], columns: Sequence[Column] = FLOW) -> Frame:
    return Frame("rows", tuple(columns), rows)


def tried(first: Frame, second: Frame, **args: Any) -> tuple[Frame | None, list[tuple[str, str, str]]]:
    issues: list[Issue] = []
    got = apply("ratio", first, {**RATE, **args}, ("steps", 2), issues.append, ("USD",), second)
    return got, [(one.code.value, one.path.removeprefix("/steps/2"), str(one.args.get("rule"))) for one in issues]


def rates(first: Frame, second: Frame, **args: Any) -> list[tuple[Cell, ...]]:
    """Each row's rate and note."""
    got, said = tried(first, second, **args)
    assert said == []
    assert got is not None
    assert names(got) == [*names(first), "rate", "note"]
    assert [row[:-2] for row in got.rows] == list(first.rows)  # every row of the first, as it was, in its order
    return [row[-2:] for row in got.rows]


def refused(first: Frame, second: Frame, **args: Any) -> tuple[str, str]:
    """The place and the words of the one `BAD_ARG`."""
    got, said = tried(first, second, **args)
    assert got is None
    ((code, path, rule),) = said
    assert code == "BAD_ARG"
    assert "…" not in rule  # no word of ours is cut
    return path, rule


# -- the spec's fixture ------------------------------------------------------------------------------------------------


def test_two_currencies_give_two_rates() -> None:
    """March: 2,812.50 of 5,312.50 USD, and 21,000 of 25,000 INR. Must not pass: one rate."""
    savings = flow(("USD", "2812.50"), ("INR", "21000.00"))
    income = flow(("INR", "25000.00"), ("USD", "5312.50"))
    assert rates(savings, income) == [(Decimal("52.9"), None), (Decimal("84.0"), None)]


@pytest.mark.parametrize(
    ("savings", "income", "rate"),
    [
        ("52.85", "100", "52.8"),  # a tie goes to the even digit; must not pass: 52.9
        ("52.95", "100", "53.0"),
        ("52.94", "100", "52.9"),
        ("-52.85", "100", "-52.8"),
        ("-620.00", "5000.00", "-12.4"),  # more spent than earned
        ("5210.00", "5000.00", "104.2"),  # refunds larger than the spending
        ("5000.00", "5000.00", "100.0"),
        ("0.00", "5000.00", "0.0"),
        ("-0.01", "5000.00", "0.0"),  # never "-0.0"
        ("1", "3", "33.3"),
    ],
)
def test_the_rate(savings: str, income: str, rate: str) -> None:
    ((found, note),) = rates(flow(("USD", savings)), flow(("USD", income)))
    assert (str(found), note) == (rate, None)


@pytest.mark.parametrize(
    ("income", "code"),
    [("0.00", "DIVISOR_ZERO"), ("0", "DIVISOR_ZERO"), ("-10.00", "DIVISOR_NEGATIVE"), ("-0.01", "DIVISOR_NEGATIVE")],
)
def test_an_income_of_zero_or_below_gives_no_rate_and_says_why(income: str, code: str) -> None:
    """Must not pass: 0%, an error, or the positive rate of two minus signs."""
    for savings in ("-45.00", "45.00", "0.00"):
        assert rates(flow(("INR", savings)), flow(("INR", income))) == [(None, code)]


def test_a_currency_with_no_income_row_is_kept_and_its_income_is_zero() -> None:
    savings = flow(("USD", "2812.50"), ("JPY", "-900"))
    assert rates(savings, flow(("USD", "5312.50"))) == [(Decimal("52.9"), None), (None, "DIVISOR_ZERO")]
    assert rates(savings, flow()) == [(None, "DIVISOR_ZERO")] * 2


def test_an_income_with_no_savings_row_gives_no_line() -> None:
    assert rates(flow(), flow(("USD", "5312.50"))) == []


# -- one rounding, of the exact quotient -------------------------------------------------------------------------------


def test_what_only_looks_like_a_tie_is_none() -> None:
    """52.85 and a 1 in the 60th place is above the tie. A `Decimal` division keeps 28 digits, in which it is the tie
    and would go down; 52.75 less as little is below its tie, and would go up."""
    above, below = f"52.85{'0' * 56}1", f"52.74{'9' * 57}"
    assert Decimal(above) / 100 * 100 == Decimal("52.85")  # what the context's precision does to it
    assert Decimal(below) / 100 * 100 == Decimal("52.75")
    assert rates(flow(("USD", above), ("EUR", below)), flow(("USD", "100"), ("EUR", "100"))) == [
        (Decimal("52.9"), None),
        (Decimal("52.7"), None),
    ]


def test_a_rate_is_never_rounded_from_a_rounded_one() -> None:
    """52.846 to two places is 52.85, whose one place would be 52.8; 52.8499 is 52.85, then 52.8; 52.9496 is 52.95, and
    would be 53.0, where the exact one is 52.9."""
    assert rates(flow(("USD", "52.9496")), flow(("USD", "100"))) == [(Decimal("52.9"), None)]
    assert rates(flow(("USD", "52.9496")), flow(("USD", "100")), places=2) == [(Decimal("52.95"), None)]
    assert rates(flow(("USD", "52.5")), flow(("USD", "100")), places=0) == [(Decimal(52), None)]


def test_the_threads_decimal_context_changes_nothing() -> None:
    with localcontext() as context:
        context.prec = 2
        assert str(percent_of("2812.50", "5312.50", 1)) == "52.9"
        assert str(percent_of("123456789012345678901234567890123", "1", 1)) == "12345678901234567890123456789012300.0"


def test_random_rates_are_within_half_a_unit_and_ties_are_even() -> None:
    """Held by multiplication alone: |rate - 100 a/b| is at most half a unit of the last place, and then it is even."""
    random, ties = Random(2537), 0  # noqa: S311 (a fixed seed)
    for _ in range(4000):
        places = random.randrange(5)
        a, b = Decimal(random.randrange(-(10**6), 10**6)).scaleb(-2), Decimal(random.choice((3, 8, 70, 80, 1600, 3999)))
        rate = percent_of(f"{a:f}", f"{b:f}", places)
        assert rate.as_tuple().exponent == -places
        off = abs(Fraction(rate) * Fraction(b) - 100 * Fraction(a)) * 2 * 10**places
        assert off <= Fraction(b)
        if off == Fraction(b):
            ties += 1
            assert rate.as_tuple().digits[-1] % 2 == 0
    assert ties > 20


# -- what is divided ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "column",
    [
        Column("flow", "money", "currency"),  # from SQL, under the very name
        Column("value", "money", "currency"),
        Column("flow", "units", "currency"),
        Column("flow", "number"),
        Column("flow", "text"),
        Column("rate", "percent", adds="never"),
    ],
    ids=["sql", "value", "units", "number", "text", "percent"],
)
def test_only_a_flow_its_step_states_is_divided(column: Column) -> None:
    """Must not pass: a name or a type read as a flow, such as a value or a cost, which may be unknown."""
    other, bad = flow(("USD", "10")), flow(("USD", "10"), columns=(CURRENCY, column))
    for place, inputs in enumerate(((bad, other), (other, bad))):
        path, rule = refused(*inputs)
        assert path == f"/inputs/{place}"
        assert 'it must be a "ledger" step\'s "flow"' in rule


CALLS: dict[str, dict[str, Any]] = {
    "firstRow": {},
    "firstValue": {},
    "sortBy": {"field": "account"},
    "limit": {"count": 99},
    "pluck": {"field": "flow"},
    "where": {"field": "account"},
    "groupBy": {"key": "currency", "sum": ["flow"]},
    "appendTotal": {"field": "flow", "labelField": "account"},
    "runningSum": {"fields": ["flow"]},
    "pivot": {"rowField": "account", "columnField": "k", "valueField": "flow"},
    "ratio": {"as": "percent", "places": 1},
}
"""Each function that runs, called so that it leaves no row out. Whoever adds one says here how it is called, and below
whether a flow is still whole after it."""
WHOLE_AFTER = {"sortBy", "groupBy"}


def test_every_function_is_judged() -> None:
    """A new function fails here until somebody says whether it keeps a flow whole (BB0's `join` is the next)."""
    assert set(CALLS) == set(RUNS)
    assert set(KEEPS) == WHOLE_AFTER


@pytest.mark.parametrize("fn", CALLS)
@pytest.mark.parametrize("rows", [1, 2])
def test_a_flow_is_divided_only_after_what_keeps_it_whole(fn: str, rows: int) -> None:
    """Whatever the rows are, also when none was left out. Must not pass: January's savings over the year's income, "no
    income in INR" beside an income of 25,000, or a total read as one more flow."""
    columns = (FLOW[1], CURRENCY, ACCOUNT, Column("k", "text"))
    by = flow(*(("100", "USD", "A", "x"), ("25000", "INR", "B", "y"))[:rows], columns=columns)
    whole = flow(("USD", "200"))
    issues: list[Issue] = []
    got = apply(fn, by, CALLS[fn], (), issues.append, ("USD",), *((whole,) if fn == "ratio" else ()))
    assert got is not None
    assert issues == []
    marked = [column.name for column in got.columns if column.flow is not None]
    assert marked == (["flow"] if fn in WHOLE_AFTER else [])
    if fn in WHOLE_AFTER:
        assert rates(got, whole)[0] == (Decimal("50.0"), None)
        return
    assert refused(got, whole)[0] == "/inputs/0"
    assert refused(whole, got)[0] == "/inputs/1"
    if fn in ("where", "limit", "firstRow"):  # nothing after it brings the rows back
        assert refused(made("groupBy", got, key="currency", sum=["flow"]), whole)[0] == "/inputs/0"


def test_a_flow_without_closed_accounts_names_its_own_setting() -> None:
    bad = flow(("USD", "10"), columns=(CURRENCY, replace(FLOW[1], flow=replace(MARCH, closed=False))))
    for place, inputs in enumerate(((bad, flow(("USD", "10"))), (flow(("USD", "10")), bad), (bad, bad))):
        path, rule = refused(*inputs)
        assert path == f"/inputs/{place % 2}"
        assert '"include_closed"' in rule


# -- which days --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("other", "words"),
    [
        (replace(MARCH, first=date(2025, 3, 1), last=date(2025, 3, 31)), "other days"),
        (replace(MARCH, first=date(2026, 1, 1)), "other days"),
        (replace(MARCH, first=None), "other days"),
        (replace(MARCH, last=date(2026, 3, 30)), "other days"),
        (replace(MARCH, exclude=True), '"future"'),
        (replace(MARCH, every="month", period="period"), '"every"'),
    ],
    ids=["year-over-year", "first", "since-the-start", "last", "future", "every"],
)
@pytest.mark.parametrize("empty", [False, True])
def test_two_flows_asked_for_otherwise_are_never_divided(other: StepFlow, words: str, *, empty: bool) -> None:
    """By what the steps say, also with no row at all, and each by what differs. Must not pass: 200.0% of last March."""
    rows = () if empty else (("USD", "10"),)
    one, two = flow(*rows), flow(*rows, columns=(CURRENCY, replace(FLOW[1], flow=other)))
    for inputs in ((one, two), (two, one)):
        path, rule = refused(*inputs)
        assert path == "/inputs/1"
        assert words in rule
        assert ("other days" in rule) == (words == "other days")


def test_each_period_is_divided_by_its_own() -> None:
    """Must not pass: March over January, or a period of one currency over another's."""
    savings = flow(("2026-01", 1, "USD", "50"), ("2026-01", 1, "INR", "7"), ("2026-03", 3, "USD", "10"), columns=SERIES)
    income = flow(("2026-01", 1, "USD", "200"), ("2026-03", 3, "INR", "70"), columns=SERIES)
    assert rates(savings, income) == [(Decimal("25.0"), None), (None, "DIVISOR_ZERO"), (None, "DIVISOR_ZERO")]


def test_a_period_is_known_by_its_name_alone() -> None:
    """In a series with no first day a period begins with its first entry, another one for each step. Must not pass:
    "no income" in a quarter that has some."""
    columns = (SERIES[0], Column("period_from", "date", period=True), *SERIES[2:])
    savings = flow(("2026-Q1", "2026-01-05", "USD", "900"), columns=columns)
    income = flow(("2026-Q1", "2026-02-10", "USD", "1000"), columns=columns)
    assert rates(savings, income) == [(Decimal("90.0"), None)]


def test_both_have_their_periods_or_neither() -> None:
    series = flow(("2026-01", 1, "USD", "60"), ("2026-03", 3, "USD", "40"), columns=SERIES)
    year = made("groupBy", series, key="currency", sum=["flow"])
    for inputs in ((series, year), (year, series)):
        path, rule = refused(*inputs)
        assert path == "/inputs/1"
        assert "periods" in rule
    assert rates(year, year) == [(Decimal("100.0"), None)]
    months = made("groupBy", series, key=["period", "currency"], sum=["flow"])
    assert rates(series, months) == [(Decimal("100.0"), None)] * 2


@pytest.mark.parametrize("key", ["period_month", "period_year"])
def test_a_part_of_the_period_names_none(key: str) -> None:
    """Must not pass: the same month of two years as one."""
    columns = (SERIES[0], replace(SERIES[1], name=key), *SERIES[2:])
    parts = made("groupBy", flow(("2026-03", 3, "USD", "1"), columns=columns), key=[key, "currency"], sum=["flow"])
    whole = flow(("2026-03", 3, "USD", "1"), columns=columns)
    for place, inputs in enumerate(((parts, whole), (whole, parts))):
        path, rule = refused(*inputs)
        assert path == f"/inputs/{place}"
        assert 'add "period"' in rule
        assert '"every": "year"' in rule
    years = [replace(one, columns=tuple(replace(c, flow=c.flow and replace(c.flow, every="year")) for c in one.columns))
             for one in (parts, whole)]  # fmt: skip
    assert '"year"' not in refused(years[0], years[1])[1]  # they are by year already


# -- which rows --------------------------------------------------------------------------------------------------------


def test_each_row_of_the_first_has_its_own_rate() -> None:
    """Food and rent, each of all the income in its currency."""
    spent = flow(
        ("Expenses:Food", "USD", "540"), ("Expenses:Rent", "USD", "1960"), ("Expenses:Rent", "INR", "5"),
        columns=(ACCOUNT, *FLOW),
    )  # fmt: skip
    income = flow(("USD", "5000"), ("INR", "50"))
    assert rates(spent, income) == [(Decimal("10.8"), None), (Decimal("39.2"), None), (Decimal("10.0"), None)]


@pytest.mark.parametrize(
    ("more", "key", "words"),
    [(FLOW, "currency", 'on "currency"'), (SERIES, ["period", "currency"], 'on "currency" and "period"')],
    ids=["whole", "series"],
)
@pytest.mark.parametrize("name", ["account", "account_kind", "payee", "meta.city"])
def test_the_second_has_one_row_a_currency_by_its_columns(
    more: tuple[Column, ...], key: Any, words: str, name: str
) -> None:
    """Whatever the rows are. Must not pass: the last of two rows, or an account's name that two steps give to other
    accounts (`account_level`), such as 125.0%."""
    row: tuple[Cell, ...] = ("USD", "10") if more is FLOW else ("2026-03", 3, "USD", "10")
    whole = flow(row, columns=more)
    for rows in ((), (("A", *row),), (("A", *row), ("B", *row))):
        by = flow(*rows, columns=(Column(name, "account" if name == "account" else "text"), *more))
        for first in (whole, by):
            path, rule = refused(first, by)
            assert path == "/inputs/1"
            assert f'go by "{name}"' in rule
            assert rule.endswith(words)
        added = made("groupBy", by, key=key, sum=["flow"])  # what the words say to do
        assert len(rates(by, added)) == len(rows)


def test_a_second_by_tag_is_told_what_helps() -> None:
    """`groupBy` adds nothing of it up. Must not pass: the words that send to it."""
    tagged = replace(FLOW[1], adds="repeated")
    for columns in ((Column("tag", "text"), CURRENCY, tagged), (ACCOUNT, Column("tag", "text"), CURRENCY, tagged)):
        by = flow(columns=columns)
        assert tried(by, flow(("USD", "1")))[1] == []  # each tag over the whole is well
        path, rule = refused(flow(("USD", "1")), by)
        assert path == "/inputs/1"
        assert 'take "tag" out' in rule
        assert "groupBy" not in rule


def test_a_second_figure_is_called_one() -> None:
    both = flow(("USD", "1", "5"), columns=(*FLOW, Column("balance", "money", "currency")))
    path, rule = refused(flow(("USD", "1")), both)
    assert path == "/inputs/1"
    assert 'a second figure, "balance"' in rule
    assert rates(both, flow(("USD", "4"))) == [(Decimal("25.0"), None)]


def test_two_rows_of_one_currency_are_a_fault_of_ours_never_a_rate() -> None:
    """No step and no kept function gives them; the card is `INTERNAL` then."""
    with pytest.raises(ValueError, match="two rows"):
        tried(flow(("USD", "10")), flow(("USD", "20"), ("USD", "40")))


# -- what the answer is ------------------------------------------------------------------------------------------------


def test_a_rate_is_a_percentage_that_never_adds_up() -> None:
    got, _ = tried(flow(("USD", "1")), flow(("USD", "4")))
    assert got is not None
    rate, note = got.columns[-2:]
    assert (rate.type, rate.adds, rate.additive, rate.currency_column) == ("percent", "never", False, None)
    assert (note.type, got.shape) == ("text", "rows")
    issues: list[Issue] = []
    assert apply("groupBy", got, {"key": "currency", "sum": ["rate"]}, (), issues.append, ()) is None
    assert [one.code.value for one in issues] == ["NOT_ADDITIVE"]
    assert made("sortBy", got, field="rate").rows == got.rows
