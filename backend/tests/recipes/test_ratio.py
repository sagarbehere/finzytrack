"""`ratio` over frames (S2537, BB0b; B-boards B.8 item 13, B.6 "Savings rate fixture"). Every expected rate is
worked out by hand from the spec."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, localcontext
from fractions import Fraction
from random import Random
from typing import Any

import pytest

from app.domain.money import percent_of
from app.recipes.core.frames import Cell, Column, Frame
from app.recipes.core.functions import apply
from app.recipes.core.issues import Issue
from tests.recipes.sums_support import held, made, money, names

pytestmark = pytest.mark.cap("CAP-TX-RATIO")

FLOW = (Column("currency", "text"), Column("flow", "money", "currency"))
SERIES = (
    Column("period", "text", period=True),
    Column("period_month", "number", adds="never", period=True),
    *FLOW,
)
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


# -- which rows, which amounts -----------------------------------------------------------------------------------------


def test_an_amount_not_known_is_never_zero() -> None:
    """Must not pass: 0.0 for an unknown saving, or `DIVISOR_ZERO` for an unknown income."""
    known, unknown = flow(("USD", "10.00")), flow(("USD", None))
    for first, second in ((known, unknown), (unknown, known), (unknown, unknown), (unknown, flow(("USD", "0")))):
        assert rates(first, second) == [(None, "NOT_KNOWN")]


def test_an_amount_with_no_currency_may_be_the_one_that_is_missing() -> None:
    income = flow(("USD", "100"), (None, None))
    assert rates(flow(("USD", "50"), ("EUR", "1")), income) == [(Decimal("50.0"), None), (None, "NOT_KNOWN")]
    assert rates(flow((None, None)), flow(("USD", "100"))) == [(None, "NOT_KNOWN")]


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


def test_two_currencies_on_one_row_are_refused_never_converted() -> None:
    first = flow(("2026-03", 3, "USD", "10"), columns=SERIES)
    path, rule = refused(first, flow(("2026-03", 3, "INR", "20"), columns=SERIES), on=["period"])
    assert path == "/args/on"
    assert "two currencies" in rule
    # also when `on` names a column called currency that is not the amounts' own
    paid = (Column("currency", "text"), Column("paid_in", "text"), Column("flow", "money", "paid_in"))
    assert "two currencies" in refused(flow(("USD", "10")), flow(("USD", "EUR", "20"), columns=paid))[1]
    assert rates(first, flow(("2026-03", 3, "USD", "20"), columns=SERIES), on=["period"]) == [(Decimal("50.0"), None)]


def test_amounts_of_two_periods_are_divided_only_when_on_says_how() -> None:
    """Must not pass: March's savings over January's income, each the only row of its currency."""
    march, january = (flow((f"2026-0{n}", n, "USD", "10"), columns=SERIES) for n in (3, 1))
    path, rule = refused(march, january)
    assert path == "/args/on"
    assert "period" in rule
    assert rates(march, march) == [(Decimal("100.0"), None)]
    last_year = flow(("2025-03", 3, "USD", "20"), columns=SERIES)
    assert rates(march, last_year, on=["period_month", "currency"]) == [(Decimal("50.0"), None)]
    unmarked = flow(("2025", "USD", "20"), columns=(Column("period", "text"), *FLOW))
    assert rates(march, unmarked) == [(Decimal("50.0"), None)]  # its step does not say that this is its period
    assert rates(unmarked, march) == [(Decimal("200.0"), None)]
    assert rates(march, flow(("USD", "40"))) == [(Decimal("25.0"), None)]  # a month of the whole: one says no period


def test_balances_of_two_days_are_held_to_the_same() -> None:
    of_march, of_april = held(("A", "2026-03", "USD", "10")), held(("A", "2026-01", "USD", "20"))
    assert "period" in refused(of_march, of_april)[1]
    assert rates(of_march, of_march, on=["account", "currency"]) == [(Decimal("100.0"), None)]


def test_keys_meet_by_value_and_kind() -> None:
    def keyed(kind: Any, *cells: Cell) -> Frame:
        columns = (Column("k", kind), *FLOW)
        return flow(*((cell, "USD", "10") for cell in cells), columns=columns)

    hundred = (Decimal("100.0"), None)
    assert rates(keyed("number", 1), keyed("number", Decimal("1.0")), on=["k"]) == [hundred]
    assert rates(keyed("account", "A"), keyed("text", "A"), on=["k"]) == [hundred]
    assert rates(keyed("date", "2026-01-01"), keyed("text", "2026-01-01"), on=["k"]) == [hundred]
    assert rates(keyed("text", None, ""), keyed("text", ""), on=["k"]) == [(None, "DIVISOR_ZERO"), hundred]
    assert rates(keyed("text", "a"), keyed(None), on=["k"]) == [(None, "DIVISOR_ZERO")]  # a column with no cell
    for one, other in (("number", "text"), ("text", "number"), ("bool", "text"), ("number", "bool")):
        cells: dict[str, Cell] = {"number": 1, "text": "1", "bool": True}
        path, rule = refused(keyed(one, cells[one]), keyed(other, cells[other]), on=["currency", "k"])
        assert path == "/args/on/1"
        assert "never equal" in rule
    assert refused(keyed(None, "a", 1), keyed("text", "a"), on=["k"])[0] == "/args/on/0"


@pytest.mark.parametrize("on", [["nothing"], ["flow"]])
def test_a_key_is_a_column_of_both_and_no_amount(on: list[str]) -> None:
    assert refused(flow(("USD", "10")), flow(("USD", "10")), on=on)[0] == "/args/on/0"


def test_a_key_the_second_lacks_says_which_input() -> None:
    first = flow(("2026-03", 3, "USD", "10"), columns=SERIES)
    path, rule = refused(first, flow(("USD", "10")), on=["currency", "period"])
    assert (path, "second" in rule) == ("/args/on/1", True)


@pytest.mark.parametrize(
    "columns",
    [
        (Column("currency", "text"), Column("flow", "text")),
        (Column("currency", "text"), Column("flow", "number", adds="unstated")),
        (Column("currency", "text"), Column("flow", "number")),
        (Column("currency", "text"), Column("flow", "percent")),
        (Column("currency", "text"), Column("flow", "money", "gone")),
        (Column("currency", "text"), Column("flow", "money", "currency", adds="totalled")),
    ],
    ids=["text", "untyped", "number", "percent", "no-currency", "total"],
)
def test_only_an_amount_with_its_currency_is_divided(columns: tuple[Column, ...]) -> None:
    other, bad = flow(("USD", "10")), flow(("USD", "10"), columns=columns)
    assert refused(bad, other)[0] == "/inputs/0"
    assert refused(other, bad)[0] == "/inputs/1"


def test_two_amounts_are_the_authors_to_choose_between() -> None:
    two = flow(("USD", "10", "0"), columns=(*FLOW, Column("closed", "money", "currency")))
    path, rule = refused(flow(("USD", "10")), two)
    assert path == "/inputs/1"
    assert "2 amounts" in rule
    one = made("groupBy", two, key=["currency"], sum=["flow"])  # what the words say to do
    assert rates(flow(("USD", "5")), one) == [(Decimal("50.0"), None)]


def test_a_total_and_a_running_total_are_not_divided() -> None:
    """Must not pass: a total row, which has no month, read as a month with no income."""
    by = money(("A", "2026-01", "USD", "5"), ("B", "2026-02", "USD", "7"))
    total = made("appendTotal", by, field="amount", labelField="account")
    assert refused(total, by, on=["period", "currency"])[0] == "/inputs/0"
    running = made("runningSum", by, fields=["amount"])
    assert refused(by, made("pluck", running, field="cumulativeAmount"))[0] == "/inputs/1"


def test_the_answers_own_columns_are_not_given_twice() -> None:
    for name in ("rate", "note"):
        columns = (*FLOW, Column(name, "text"))
        assert refused(flow(("USD", "1", "x"), columns=columns), flow(("USD", "1")))[0] == "/inputs/0"
        assert rates(flow(("USD", "1")), flow(("USD", "1", "x"), columns=columns)) == [(Decimal("100.0"), None)]


# -- a row that was left out is not zero -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fn", "args"),
    [
        ("where", {"field": "currency", "equals": "USD"}),
        ("limit", {"count": 1}),
        ("firstRow", {}),
    ],
)
def test_a_row_a_function_left_out_is_never_read_as_zero(fn: str, args: dict[str, Any]) -> None:
    """Must not pass: "no income in INR" beside an INR income of 25,000."""
    income = flow(("USD", "100"), ("INR", "25000"))
    cut = made(fn, income, **args)
    for some in (cut, made("sortBy", cut, field="flow"), made("groupBy", cut, key="currency", sum=["flow"])):
        path, rule = refused(flow(("USD", "50"), ("INR", "1")), some)
        assert path == "/inputs/1"
        assert 'after "ratio"' in rule
        assert rates(flow(("USD", "50")), some) == [(Decimal("50.0"), None)]  # none is missing


def test_the_first_value_alone_is_no_whole_income() -> None:
    income = flow(("100", "USD"), ("25000", "INR"), columns=(FLOW[1], FLOW[0]))
    assert refused(flow(("INR", "1")), made("firstValue", income))[0] == "/inputs/1"


def test_a_function_that_left_nothing_out_changes_nothing() -> None:
    savings, income = flow(("INR", "-1")), flow(("USD", "100"))
    calls: dict[str, dict[str, Any]] = {
        "where": {"field": "currency", "equals": "USD"},
        "limit": {"count": 5},
        "firstRow": {},
    }
    for fn, args in calls.items():
        assert rates(savings, made(fn, income, **args)) == [(None, "DIVISOR_ZERO")]
    added = made("groupBy", flow(("USD", "60"), ("USD", "40")), key="currency", sum=["flow"])  # fewer rows, all counted
    assert rates(savings, added) == [(None, "DIVISOR_ZERO")]


def test_rows_left_out_of_the_first_are_its_authors_choice() -> None:
    savings = made("where", flow(("USD", "50"), ("INR", "1")), field="currency", equals="INR")
    assert rates(savings, flow(("USD", "100"))) == [(None, "DIVISOR_ZERO")]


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
