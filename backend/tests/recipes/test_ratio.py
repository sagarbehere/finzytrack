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
from app.measures.periods import WholeFlow
from app.recipes.core.frames import Cell, Column, Frame
from app.recipes.core.functions import apply
from app.recipes.core.issues import Issue
from tests.recipes.sums_support import made, names

pytestmark = pytest.mark.cap("CAP-TX-RATIO")

MARCH = WholeFlow(date(2026, 3, 1), date(2026, 3, 31), None, False, None)
YEAR = WholeFlow(date(2026, 1, 1), date(2026, 12, 31), "month", False, "period")
CURRENCY = Column("currency", "text")
FLOW = (CURRENCY, Column("flow", "money", "currency", flow=MARCH))
SERIES = (
    Column("period", "text", period=True),
    Column("period_month", "number", adds="never", period=True),
    CURRENCY,
    Column("flow", "money", "currency", flow=YEAR),
)
MONTHLY = {"on": ["period", "currency"]}
RATE = {"on": ["currency"], "as": "percent", "places": 1}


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
        assert 'the whole "flow" of a "ledger" step' in rule


@pytest.mark.parametrize(
    ("fn", "args"),
    [
        ("where", {"field": "currency", "equals": "USD"}),
        ("where", {"field": "currency"}),
        ("limit", {"count": 1}),
        ("firstRow", {}),
        ("firstValue", {}),
        ("pluck", {"field": "flow"}),
    ],
    ids=["where", "where-all", "limit", "firstRow", "firstValue", "pluck"],
)
@pytest.mark.parametrize("rows", [(("100", "USD"), ("25000", "INR")), (("100", "USD"),)], ids=["cut", "nothing-cut"])
def test_what_may_have_lost_rows_is_refused_on_both_sides(
    fn: str, args: dict[str, Any], rows: tuple[tuple[Cell, ...], ...]
) -> None:
    """Whatever the rows are. Must not pass: January's savings over the year's income, or "no income in INR"."""
    whole = flow(*rows, columns=(FLOW[1], FLOW[0]))
    some = made(fn, whole, **args)
    for later in (some, made("sortBy", some, field="flow"), made("groupBy", some, key="currency", sum=["flow"])):
        assert refused(later, whole)[0] == "/inputs/0"
        assert refused(whole, later)[0] == "/inputs/1"


def test_what_keeps_every_flow_may_come_before() -> None:
    by = flow(("A", "USD", "30"), ("B", "USD", "10"), columns=(Column("account", "account"), *FLOW))
    added = made("groupBy", made("sortBy", by, field="flow"), key="currency", sum=["flow"])
    assert rates(by, added) == [(Decimal("75.0"), None), (Decimal("25.0"), None)]
    assert rates(flow(("INR", "1")), added) == [(None, "DIVISOR_ZERO")]
    assert rates(made("runningSum", by, fields=["flow"]), added) == [(Decimal("75.0"), None), (Decimal("25.0"), None)]


def test_a_total_and_a_running_total_are_no_flow() -> None:
    """Must not pass: a total row read as one more flow."""
    by = flow(("A", "USD", "30"), columns=(Column("account", "account"), *FLOW))
    total = made("appendTotal", by, field="flow", labelField="account")
    assert refused(total, by)[0] == "/inputs/0"
    assert [column.flow for column in made("runningSum", by, fields=["flow"]).columns] == [None, None, MARCH, None]


# -- which days --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "other",
    [
        replace(MARCH, first=date(2025, 3, 1), last=date(2025, 3, 31)),
        replace(MARCH, first=date(2026, 1, 1)),
        replace(MARCH, first=None),
        replace(MARCH, last=date(2026, 3, 30)),
        replace(MARCH, exclude=True),
        replace(MARCH, every="month", period="period"),
    ],
    ids=["year-over-year", "first", "since-the-start", "last", "future", "every"],
)
@pytest.mark.parametrize("empty", [False, True])
def test_two_flows_of_other_days_are_never_divided(other: WholeFlow, *, empty: bool) -> None:
    """By what the steps say, also with no row at all. Must not pass: 200.0% of last March, with no word."""
    rows = () if empty else (("USD", "10"),)
    one, two = flow(*rows), flow(*rows, columns=(CURRENCY, replace(FLOW[1], flow=other)))
    for inputs in ((one, two), (two, one)):
        path, rule = refused(*inputs)
        assert path == "/inputs/1"
        assert "other days" in rule


def test_each_period_is_divided_by_its_own() -> None:
    savings = flow(("2026-01", 1, "USD", "50"), ("2026-03", 3, "USD", "10"), columns=SERIES)
    income = flow(("2026-01", 1, "USD", "200"), columns=SERIES)
    assert rates(savings, income, **MONTHLY) == [(Decimal("25.0"), None), (None, "DIVISOR_ZERO")]


@pytest.mark.parametrize("on", [["currency"], ["currency", "period_month"]])
def test_a_series_is_divided_only_by_its_whole_period(on: list[str]) -> None:
    """Whatever the rows are. Must not pass: March over January, each the only row of its currency; or the same month
    of two years."""
    rows = [(("2026-03", 3, "USD", "10"),), (("2026-01", 1, "USD", "40"),), (("2026-03", 3, "INR", "40"),), ()]
    for second in rows:
        path, rule = refused(flow(*rows[0], columns=SERIES), flow(*second, columns=SERIES), on=on)
        assert path == "/args/on"
        assert '"period"' in rule


def test_both_have_their_periods_or_neither() -> None:
    series = flow(("2026-01", 1, "USD", "60"), ("2026-03", 3, "USD", "40"), columns=SERIES)
    year = made("groupBy", series, key="currency", sum=["flow"])
    for inputs in ((series, year), (year, series)):
        path, rule = refused(*inputs)
        assert path == "/inputs/1"
        assert "periods" in rule
    assert rates(year, year) == [(Decimal("100.0"), None)]
    months = made("groupBy", series, key=["period_month", "currency"], sum=["flow"])
    assert refused(months, months, on=["currency", "period_month"])[0] == "/args/on"


# -- which rows --------------------------------------------------------------------------------------------------------


def test_the_currency_is_always_a_key() -> None:
    """Whatever the rows are. Must not pass: USD over INR."""
    for inputs in ((flow(("USD", "10")), flow(("INR", "20"))), (flow(), flow())):
        by = [
            replace(one, columns=(*one.columns, Column("k", "text")), rows=tuple((*r, "x") for r in one.rows))
            for one in inputs
        ]
        path, rule = refused(by[0], by[1], on=["k"])
        assert path == "/args/on"
        assert '"currency"' in rule


def test_two_divisors_of_one_key_are_an_error_never_the_last() -> None:
    path, rule = refused(flow(("USD", "10")), flow(("USD", "20"), ("USD", "40")))
    assert path == "/args/on"
    assert "two rows" in rule
    refused(flow(("USD", "10")), flow(("USD", "20"), ("INR", "20"), ("INR", "40")))  # also one nobody asks for


def test_each_row_of_the_first_has_its_own_rate() -> None:
    """Food and rent, each of all the spending in its currency."""
    by = (Column("account", "account"), *FLOW)
    spent = flow(("Expenses:Food", "USD", "540"), ("Expenses:Rent", "USD", "1960"), columns=by)
    assert rates(spent, flow(("USD", "2500"))) == [(Decimal("21.6"), None), (Decimal("78.4"), None)]


def test_keys_meet_by_value_and_kind() -> None:
    def keyed(kind: Any, *cells: Cell) -> Frame:
        columns = (Column("k", kind), *FLOW)
        return flow(*((cell, "USD", "10") for cell in cells), columns=columns)

    on, hundred = ["k", "currency"], (Decimal("100.0"), None)
    assert rates(keyed("number", 1), keyed("number", Decimal("1.0")), on=on) == [hundred]
    assert rates(keyed("date", "2026-01-01"), keyed("text", "2026-01-01"), on=on) == [hundred]
    assert rates(keyed("text", None, ""), keyed("text", ""), on=on) == [(None, "DIVISOR_ZERO"), hundred]
    assert rates(keyed("text", "a"), keyed(None), on=on) == [(None, "DIVISOR_ZERO")]  # a key no row has
    assert rates(keyed("number", 1), keyed(None), on=on) == [(None, "DIVISOR_ZERO")]
    for one, other in (("number", "text"), ("text", "number"), ("bool", "text"), ("number", "bool")):
        cells: dict[str, Cell] = {"number": 1, "text": "1", "bool": True}
        path, rule = refused(keyed(one, cells[one]), keyed(other, cells[other]), on=["currency", "k"])
        assert path == "/args/on/1"
        assert "never equal" in rule


@pytest.mark.parametrize("name", ["nothing", "flow"])
def test_a_key_is_a_column_of_both_and_no_amount(name: str) -> None:
    """At its place as the author wrote it, also after a name written twice."""
    for on in ([name], ["currency", "currency", name]):
        assert refused(flow(("USD", "10")), flow(("USD", "10")), on=on)[0] == f"/args/on/{len(on) - 1}"
    assert rates(flow(("USD", "10")), flow(("USD", "10")), on=["currency"] * 2) == [(Decimal("100.0"), None)]


def test_a_key_the_second_lacks_says_which_input() -> None:
    first = flow(("A", "USD", "10"), columns=(Column("account", "account"), *FLOW))
    path, rule = refused(first, flow(("USD", "10")), on=["currency", "account"])
    assert (path, "second" in rule) == ("/args/on/1", True)


# -- what the answer is ------------------------------------------------------------------------------------------------


def test_the_answers_own_columns_are_not_given_twice() -> None:
    got, _ = tried(flow(("USD", "1")), flow(("USD", "4")))
    assert got is not None
    assert refused(got, flow(("USD", "4")))[0] == "/inputs/0"
    assert rates(flow(("USD", "4")), got) == [(Decimal("400.0"), None)]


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
