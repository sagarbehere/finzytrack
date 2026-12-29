"""Parameter values (B-core B.1 "Parameter", "Templates", "Generators"; B.7 "Params"; B-boards B.8 items 15 and 21;
S2512's Brief items 7-11; S2513, BC6a part 2). Must-not-pass cases sit beside what must pass (EP-29)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.domain.dates import civil_date
from app.recipes.catalog.registry import catalog
from app.recipes.core.issues import Issue
from app.recipes.core.params import MAX_SENT, Resolved, bind, period_of, resolve
from app.recipes.usecases.arguments import arguments

pytestmark = [pytest.mark.cap("CAP-DASH-PARAMS"), pytest.mark.cap("CAP-GEN-VALUE"), pytest.mark.cap("CAP-GEN-DATES")]

TODAY = date(2026, 3, 31)


@dataclass(frozen=True)
class Facts:
    """A ledger's facts, as the mirror gives them (`app.mirror.listing.Choices`)."""

    operating: tuple[str, ...] = ()
    posted: tuple[str, ...] = ()
    years: tuple[int, int] | None = (2023, 2026)
    accounts: tuple[tuple[str, str | None], ...] = ()
    commodities: tuple[tuple[str, bool], ...] = ()
    roots: dict[str, tuple[str, ...]] = field(default_factory=dict[str, tuple[str, ...]])


USD_EUR = Facts(posted=("EUR", "USD"))


def one(param: dict[str, Any], given: object = None, facts: Facts = USD_EUR, today: date = TODAY) -> Resolved:
    values = {} if given is None else {"p": given}
    return resolve([{"name": "p", **param}], values, today, facts)["p"]


def select(*values: object, **more: Any) -> dict[str, Any]:
    return {"type": "select", "options": [{"value": v, "label": str(v)} for v in values], **more}


def gen(name: str, **args: Any) -> dict[str, Any]:
    return {"$gen": name, **args}


CURRENCY = {"label": "Currency", "type": "select", "default": gen("defaultCurrency"), "optionsFrom": "currencies"}


# -- the default currency ----------------------------------------------------------------------------------------------


def test_the_default_currency_is_the_ledgers_first_operating_currency() -> None:
    assert one(CURRENCY, facts=replace(USD_EUR, operating=("USD",))).value == "USD"
    got = one(CURRENCY, facts=replace(USD_EUR, operating=("USD", "EUR")))
    assert (got.value, got.generated) == ("USD", "defaultCurrency")


def test_a_main_currency_with_nothing_posted_is_the_default_and_can_be_chosen() -> None:
    """S2515 (the owner, 2026-12-29: "A": empty, in INR; B-boards A1). Must not pass: `PARAM_UNSET`; USD or EUR by
    itself; a list that offers no way back to INR."""
    facts = replace(USD_EUR, operating=("INR",))
    got = one(CURRENCY, facts=facts)
    assert (got.value, got.generated, got.problem) == ("INR", "defaultCurrency", None)
    assert [o.value for o in got.options or ()] == ["INR", "EUR", "USD"]
    away, back = one(CURRENCY, "USD", facts), one(CURRENCY, "INR", facts)
    assert (away.value, away.rejected, back.value, back.rejected) == ("USD", False, "INR", False)
    alone = one(CURRENCY, facts=Facts(operating=("INR",)))
    assert (alone.value, [o.value for o in alone.options or ()]) == ("INR", ["INR"])
    # one other currency in use does not take its place
    assert one(CURRENCY, facts=Facts(operating=("INR",), posted=("USD",))).value == "INR"


def test_with_none_stated_one_currency_is_used_and_several_are_asked_for() -> None:
    """The owner, 2026-12-29: "ask me for currency". Must not pass: the most used, the first, or an app default."""
    assert one(CURRENCY, facts=Facts(posted=("EUR",))).value == "EUR"
    asked = one(CURRENCY)
    assert (asked.value, asked.generated, asked.rejected) == (None, None, False)
    assert asked.problem is not None
    assert (asked.problem.code.value, dict(asked.problem.args)) == ("PARAM_UNSET", {"label": "Currency"})
    assert [o.value for o in asked.options or ()] == ["EUR", "USD"]
    assert one(CURRENCY, facts=Facts()).value is None
    assert one(CURRENCY, "USD").value == "USD"  # once chosen


# -- dates -------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("made", "value"),
    [
        (gen("today"), "2026-03-31"),
        (gen("startOfYear", offset=-2025), "0001-01-01"),
        (gen("startOfMonth"), "2026-03-01"),
        (gen("startOfMonth", offset=-11), "2025-04-01"),
        (gen("endOfMonth", offset=-1), "2026-02-28"),
        (gen("endOfMonth", offset=9), "2026-12-31"),
        (gen("startOfYear", offset=1), "2027-01-01"),
        (gen("endOfYear"), "2026-12-31"),
    ],
)
def test_a_date_generator_gives_a_date(made: dict[str, Any], value: str) -> None:
    assert one({"type": "date", "default": made}).value == value


def test_today_is_the_civil_date_given() -> None:
    """INV-07: 21:30 on 31 March in Los Angeles is 1 April in UTC."""
    evening = datetime(2026, 4, 1, 4, 30, tzinfo=UTC)
    today = civil_date(evening, ZoneInfo("America/Los_Angeles"))
    assert one({"type": "date", "default": gen("today")}, today=today).value == "2026-03-31"
    assert one({"type": "number", "default": gen("currentMonth")}, today=today).value == 3
    assert one({"type": "number", "default": gen("today", format="year")}, today=today).value == 2026


def test_a_generated_value_says_what_it_means() -> None:
    """B.7: a generator's value "comes with its meaning and label"; its absence means a pinned value."""
    names = [e.name for e in catalog().section("generators") if e.output == "value"]
    facts = replace(USD_EUR, operating=("USD",))
    for name in names:
        got = one({"type": "select", "default": gen(name)}, facts=facts)
        assert got.generated == name
        assert got.generated_label
    assert one({"type": "select", "default": gen("currentYear")}).generated_label == "Current year"
    assert one({"type": "select", "default": gen("currentYear")}, 2026).generated_label is None


def test_an_offset_past_the_calendar_gives_no_value() -> None:
    got = one({"type": "date", "default": gen("startOfMonth", offset=10**12)})
    assert got.value is None
    assert got.problem is not None
    assert got.problem.code.value == "PARAM_UNSET"


# -- values ------------------------------------------------------------------------------------------------------------


def test_no_value_and_no_default_is_unset_never_the_first_option() -> None:
    got = one(select(2026, 2025))
    assert got.value is None
    assert got.problem is not None
    assert dict(got.problem.args) == {"label": "p"}


@pytest.mark.parametrize(
    ("param", "given", "value"),
    [
        (select(2026, 2025, default=2025), "2026", 2026),
        (select("2026", default="2026"), "2026", "2026"),
        (select("2026"), 2026, "2026"),
        (select("a", allowAll=True), "*", "*"),
        ({"type": "number"}, "12", 12),
        ({"type": "number"}, 12, 12),
        ({"type": "number"}, str(-(2**63)), -(2**63)),
        ({"type": "number"}, 2.0, 2),
        ({"type": "number"}, "-1.50", Decimal("-1.50")),
        ({"type": "number"}, 1.5, Decimal("1.5")),
        ({"type": "boolean"}, "true", True),
        ({"type": "boolean"}, False, False),
        ({"type": "date"}, "2026-02-28", "2026-02-28"),
    ],
)
def test_a_given_value_is_read_by_its_declared_type(param: dict[str, Any], given: object, value: object) -> None:
    got = one(param, given)
    assert (got.value, type(got.value), got.rejected) == (value, type(value), False)


@pytest.mark.parametrize(
    ("param", "given"),
    [
        (select(2026, 2025, default=2025), "1999"),
        (select(2025, "2025", 2026, default=2025), 2025.5),
        (select(2025, default=2025), "*"),
        ({"type": "number", "default": 2025}, "1,000"),
        ({"type": "number", "default": 2025}, "[1]"),
        ({"type": "number", "default": 2025}, "NaN"),
        ({"type": "number", "default": 2025}, "1e999999999"),
        ({"type": "number", "default": 2025}, "1e-999999999"),
        ({"type": "number", "default": 2025}, "9" * 19),
        ({"type": "number", "default": 2025}, True),
        ({"type": "number", "default": 2025}, "0.1234567890123456"),
    ],
)
def test_a_value_that_does_not_fit_is_rejected_for_the_default(param: dict[str, Any], given: object) -> None:
    got = one(param, given)
    assert (got.value, got.rejected) == (2025, True)


@pytest.mark.parametrize("given", ["2026-02-30", "20260228", "2026-W01-1", "28/02/2026", 5])
def test_only_a_real_date_is_a_date(given: object) -> None:
    assert one({"type": "date", "default": "2026-01-01"}, given).rejected


def test_one_option_listed_twice_is_still_that_option() -> None:
    assert one(select(2026, 2026, default=2025), "2026").value == 2026


@pytest.mark.parametrize("kind", ["date", "number", "boolean"])
def test_all_is_offered_only_where_it_can_be_chosen(kind: str) -> None:
    """S2513 F10: `*` is no date, number or yes/no."""
    got = one({"type": kind, "allowAll": True}, "*")
    assert (got.options, got.value, got.rejected) == (None, None, True)


def test_two_options_written_the_same_are_told_apart_by_type_only() -> None:
    both = select(2026, "2026")
    assert one(both, "2026").value == "2026"
    assert one(both, 2026).value == 2026


def test_a_default_of_the_wrong_type_is_a_located_mistake() -> None:
    got = resolve([{"name": "a", "type": "date", "default": "soon"}], {}, TODAY, USD_EUR, ("widgets", 2, "params"))["a"]
    assert got.value is None
    assert got.problem is not None
    assert (got.problem.code.value, got.problem.path) == ("BAD_VALUE", "/widgets/2/params/0/default")


def test_a_long_list_is_cut_for_sending_but_still_judges_values() -> None:
    accounts = tuple((f"Assets:A{n:05}", "Assets") for n in range(MAX_SENT + 5))
    got = one({"type": "select", "optionsFrom": "accounts"}, f"Assets:A{MAX_SENT + 4:05}", Facts(accounts=accounts))
    assert got.rejected is False
    assert got.value == f"Assets:A{MAX_SENT + 4:05}"
    assert len(got.sent) == MAX_SENT
    assert got.cut


def test_a_source_not_built_yet_says_so() -> None:
    got = one({"type": "select", "optionsFrom": "budgetTotals"}, "Expenses")
    assert got.value is None
    assert got.problem is not None
    assert (got.problem.code.value, dict(got.problem.args)) == ("NOT_BUILT_YET", {"name": "budgetTotals"})


# -- inherits ----------------------------------------------------------------------------------------------------------


def card(dash: object, own: object = None, **more: Any) -> Resolved:
    facts = replace(USD_EUR, operating=("USD",))
    board = resolve([{**CURRENCY, "name": "currency", "allowAll": True}], {"currency": dash}, TODAY, facts)
    param = {**CURRENCY, "name": "currency", **more}
    return resolve([param], {} if own is None else {"currency": own}, TODAY, facts, inherited=board)["currency"]


def test_a_card_that_inherits_takes_the_dashboards_value_unless_it_has_its_own() -> None:
    assert card("EUR", inherits=True).value == "EUR"
    assert card("EUR", "USD", inherits=True).value == "USD"
    assert card("EUR").value == "USD"  # no `inherits`: its own default


def under(above: dict[str, Any], own: dict[str, Any], given: object = None, card_given: object = None) -> Resolved:
    """A card's parameter `p` that inherits the dashboard's `p`, on a ledger whose main currency, INR, has no
    income or expenses."""
    facts = replace(USD_EUR, operating=("INR",))
    board = resolve([{"name": "p", **above}], {} if given is None else {"p": given}, TODAY, facts)
    values = {} if card_given is None else {"p": card_given}
    return resolve([{"name": "p", "inherits": True, **own}], values, TODAY, facts, ("params",), board)["p"]


@pytest.mark.parametrize(
    ("above", "own", "given"),
    [
        (CURRENCY, select("USD", "EUR", default="USD"), None),  # the card's own options leave out the dashboard's INR
        ({"type": "select"}, select("a", default="a"), "b"),
        ({"type": "select"}, {"type": "date", "default": "2026-01-01"}, "soon"),
        ({"type": "select"}, {"type": "number", "default": 1}, "many"),
        ({"type": "select"}, {"type": "boolean", "default": True}, "maybe"),
        ({"type": "number"}, select(2026, 2025, default=2026), 1999),
        (select("USD", "EUR"), select("USD", "EUR", default="USD"), None),  # the dashboard itself has none
    ],
)
def test_a_card_that_cannot_take_the_dashboards_value_asks_and_never_uses_its_own_default(
    above: dict[str, Any], own: dict[str, Any], given: object
) -> None:
    """S2513 F1 (the owner, 2026-12-29: "ask me for currency"). Must not pass: the dashboard in INR beside a card in
    USD; the first option; a value the card does not offer."""
    got = under(above, own, given)
    assert (got.value, got.generated, got.rejected) == (None, None, False)
    assert got.problem is not None
    assert got.problem.code.value == "PARAM_UNSET"
    if got.options:
        first = got.options[0].value
        assert under(above, own, given, first).value == first  # once chosen on the card


@pytest.mark.parametrize("own", [CURRENCY, {**CURRENCY, "default": "USD"}])
def test_a_card_that_inherits_a_main_currency_with_nothing_posted_shows_it(own: dict[str, Any]) -> None:
    """S2515 (the owner, 2026-12-29: "A"). Must not pass: the card asks, or shows its own USD."""
    got = under(CURRENCY, own)
    assert (got.value, got.generated, got.rejected, got.problem) == ("INR", "defaultCurrency", False, None)
    assert under(CURRENCY, own, None, "EUR").value == "EUR"
    assert under(CURRENCY, own, "USD", "INR").value == "INR"


def test_an_inherited_value_says_where_it_came_from_and_that_the_cards_own_was_refused() -> None:
    above = {**CURRENCY, "default": gen("currentYear"), "optionsFrom": "years"}
    got = under(above, {**above, "default": 2023})
    assert (got.value, got.generated, got.rejected) == (2026, "currentYear", False)
    got = under(above, above, 2024, 1999)
    assert (got.value, got.generated, got.rejected) == (2024, None, True)


def test_all_on_the_dashboard_leaves_the_card_at_its_own_default() -> None:
    assert card("*", inherits=True).value == "USD"  # joint read L11
    assert card("*", inherits=True, allowAll=True).value == "USD"


# -- the period, SQL and arguments -------------------------------------------------------------------------------------


def values(**given: Any) -> dict[str, Resolved]:
    kinds = {str: "date", int: "number", float: "number", bool: "boolean"}
    params = [{"name": k, "type": kinds[type(v)]} for k, v in given.items()]
    return resolve(params, given, TODAY, USD_EUR)


def test_the_periods_days() -> None:
    v = values(y=2024, m=2, a="2026-01-05", b="2026-02-06")
    assert period_of({"year": "y", "month": "m"}, v) == ("2024-02-01", "2024-02-29")
    assert period_of({"year": "y"}, v) == ("2024-01-01", "2024-12-31")
    assert period_of({"from": "a", "to": "b"}, v) == ("2026-01-05", "2026-02-06")
    assert period_of({"year": "y", "month": "y"}, v) is None
    assert period_of({"year": "nope"}, v) is None
    assert period_of(None, v) is None


def test_sql_gets_whole_numbers_texts_and_yes_no_as_1_or_0() -> None:
    issues: list[Issue] = []
    got = bind(("n", "yes", "d", "period_to"), values(n=3, yes=True, d="2026-01-01"), ("a", "b"), ("s",), issues.append)
    assert (got, issues) == ({"n": 3, "yes": 1, "d": "2026-01-01", "period_to": "b"}, [])
    assert type(got["yes"]) is int


@pytest.mark.parametrize(
    ("name", "code"), [("half", "BAD_ARG"), ("nobody", "UNKNOWN_REF"), ("period_from", "UNKNOWN_REF")]
)
def test_sql_never_gets_a_fraction_or_a_name_nobody_declares(name: str, code: str) -> None:
    """Must not pass: "1.5" bound as a text, which makes `SUM(…) > :half` false for every sum, with no error."""
    issues: list[Issue] = []
    assert bind((name,), values(half=1.5), None, ("steps", 0, "sql"), issues.append) == {}
    assert [(i.code.value, i.path) for i in issues] == [(code, "/steps/0/sql")]


def run_args(fn: str, args: dict[str, Any], **given: Any) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    issues: list[Issue] = []
    got = arguments(
        {"fn": fn, "args": args}, ("steps", 0), values(**given), ("2026-01-01", "2026-12-31"), issues.append
    )
    return got, [(i.code.value, i.path) for i in issues]


def test_a_whole_token_keeps_its_type_and_text_around_one_makes_text() -> None:
    assert run_args("limit", {"count": "{{params.n}}"}, n=5) == ({"count": 5}, [])
    got, issues = run_args("budget_for_range", {"from": "{{params.y}}-01-01", "to": "{{ period.to }}"}, y=2026)
    assert (got, issues) == ({"from": "2026-01-01", "to": "2026-12-31"}, [])


def test_an_argument_is_read_again_after_substitution() -> None:
    """BL-2506's must-not-pass."""
    args = {"from": "{{params.y}}-{{params.m}}-01", "to": "2026-12-31"}
    assert run_args("budget_for_range", args, y=2026, m=1) == (None, [("BAD_VALUE", "/steps/0/args/from")])
    assert run_args("limit", {"count": "{{params.n}}"}, n=0) == (None, [("BAD_VALUE", "/steps/0/args/count")])


def test_a_value_holding_a_token_or_a_display_format_never_stands_in_an_argument() -> None:
    params = [{"name": "t", "type": "select"}]
    v = resolve(params, {"t": "{{params.t}}"}, TODAY, USD_EUR)
    issues: list[Issue] = []
    step = {"fn": "budget_for_range", "args": {"to": "{{params.t}}"}}
    assert arguments(step, ("steps", 0), v, None, issues.append) is None
    assert [i.code.value for i in issues] == ["BAD_ARG"]
    assert run_args("limit", {"count": "{{params.n:currency}}"}, n=5) == (None, [("BAD_ARG", "/steps/0/args/count")])


def test_values_that_make_a_token_together_never_stand_in_an_argument() -> None:
    """S2513 F4. Must not pass: `{{x` and `}}`, each harmless, read by the arguments' model as a token."""
    v = resolve([{"name": n, "type": "select"} for n in "ab"], {"a": "{{x", "b": "}}"}, TODAY, USD_EUR)
    for text in ("{{params.a}}{{params.b}}", "{{{{params.a}}}}"):
        issues: list[Issue] = []
        step = {"fn": "budget_for_range", "args": {"to": text}}
        given = v if "b}}" in text else values(a="2026-01-01")
        assert arguments(step, ("steps", 0), given, None, issues.append) is None
        assert [(i.code.value, i.path) for i in issues] == [("BAD_ARG", "/steps/0/args/to")]


# -- the generators of options -----------------------------------------------------------------------------------------


def listed(made: dict[str, Any], facts: Facts = USD_EUR) -> list[tuple[object, str]]:
    got = one({"type": "select", "options": made}, facts=facts)
    return [(o.value, o.label) for o in got.options or ()]


@pytest.mark.cap("CAP-GEN-OPTIONS")
def test_the_option_generators() -> None:
    assert listed(gen("yearRange", count=2)) == [(2026, "2026"), (2025, "2025")]
    assert [v for v, _ in listed(gen("yearRange"))] == [2026, 2025, 2024, 2023, 2022]
    assert [v for v, _ in listed(gen("yearRange", count=10**15, startYear=3))] == [3, 2, 1]
    assert listed(gen("monthOptions"))[11] == (12, "December")
    assert listed(gen("monthOptions", format="short"))[0] == (1, "Jan")
    assert listed(gen("quarterOptions")) == [(1, "Q1"), (2, "Q2"), (3, "Q3"), (4, "Q4")]
    assert listed(gen("currencyOptions", currencies=["INR"])) == [("INR", "INR")]
    assert listed(gen("datePresets"))[0] == ("today", "Today")


@pytest.mark.cap("CAP-GEN-OPTIONS")
def test_the_account_types_are_the_ledgers_own_roots_with_their_kinds() -> None:
    facts = Facts(roots={"Assets": ("Assets",), "Liabilities": (), "Income": ("Revenue",)})
    assert listed(gen("accountTypeOptions"), facts) == [("Assets", "Assets"), ("Revenue", "Revenue (Income)")]
