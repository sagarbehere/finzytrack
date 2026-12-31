"""A run's parameter values (B-core B.1 "Parameter" and "Generators", B.7 "Params"; B-boards B.8 items 15 and 21;
S2513, BC6a part 2).

`resolve` gives each declared parameter its value: the caller's, else (a card's parameter that `inherits`) the
dashboard's, else its default, read by the declared type (L5-09). Everything it acts on is stated: the recipe, the
caller's values, one `today` (INV-07; the caller reads the clock once) and the ledger's own facts (`Ledger`). Nothing
is guessed:

- **A value** is text from the address or a JSON value. A date is a real `YYYY-MM-DD`; a number as JSON
  (whole ones within 64 bits, which SQL can bind; one with a fraction at most 15 digits); a yes/no `true` or `false`; a
  `select`'s the option equal to it in value and type, else the option written the same. Any other value is
  `rejected` and the default stands in for it. `*` is an option only of a `select` with `allowAll`.
- **A card's parameter that `inherits`** and was given no value has the dashboard's, never its own default, so it never
  differs from the dashboard by itself: when the dashboard has no value, or one this parameter cannot take (its options
  lack it, or its type does), it has no value either and the card asks (S2513 F1). Only the dashboard's `*` leaves it
  at its own default (joint read L11).
- **A default** is read the same way, but one that is no option is kept. One of the wrong type is a located mistake.
- **No value** is no value: `problem` says why (`PARAM_UNSET`: "Choose a value for …"), for the cards that read the
  parameter. The first option is never taken.
- **`defaultCurrency`** is the ledger's first `operating_currency` (ADR-0052), also when nothing was earned or spent in
  it: the `currencies` source lists it all the same, so a card shows it, empty, and the user can switch away and back
  (the owner, 2026-12-29: "A"; S2515). With none stated, the one currency its income and expenses are in; with several,
  no value, so the card asks (the owner, 2026-12-29: "ask me for currency").
- `min`, `max`, `minParam` and `maxParam` bound the control and change no value.

`bind` and `period_of` give SQL and the arguments their form of the values. Pure.
"""

from __future__ import annotations

import json
from calendar import monthrange
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import partial
from typing import Final, Protocol, cast

from app.domain.accounts import KINDS
from app.domain.dates import MONTHS
from app.domain.money import plain
from app.recipes.core.issues import Code, Issue, Parts, issue

__all__ = [
    "ALL",
    "MAX_SENT",
    "MAX_TEXT",
    "NO_DATES",
    "SOURCES",
    "Ledger",
    "Option",
    "Resolved",
    "Value",
    "bind",
    "is_date",
    "option_list",
    "period_of",
    "resolve",
    "written",
]

type Value = str | int | Decimal | bool
type Json = object
type Contain = Callable[[str, Parts, Callable[[], Resolved]], Resolved]

ALL: Final = "*"
"""The value of "All" (`allowAll`)."""
MAX_SENT: Final = 10_000
"""The most options of one list an answer carries (`Resolved.sent`); a value is judged against the whole list."""
MAX_TEXT: Final = 1000
"""The characters of a text value (S2514): each `{{params.…}}` of a card's texts and arguments repeats it."""
INT64: Final = (-(2**63), 2**63 - 1)
MAX_EXACT_DIGITS: Final = 15
"""The digits, and the places, of a number with a fraction: what a recipe's JSON number holds exactly."""
MAX_NUMBER_CHARS: Final = 40
"""The longest number read: 64 bits take 20 characters, an exact fraction fewer than 40."""
LABELS: Final = (
    ("currentYear", "Current year"),
    ("currentMonth", "Current month"),
    ("defaultCurrency", "Default currency"),
    ("today", "Today"),
    ("startOfMonth", "Start of month"),
    ("endOfMonth", "End of month"),
    ("startOfYear", "Start of year"),
    ("endOfYear", "End of year"),
)
"""The words of each generator of a value (v0.3's `GENERATOR_LABELS`)."""
PRESETS: Final = (
    ("today", "Today"),
    ("yesterday", "Yesterday"),
    ("last-7-days", "Last 7 Days"),
    ("last-30-days", "Last 30 Days"),
    ("this-month", "This Month"),
    ("last-month", "Last Month"),
    ("this-quarter", "This Quarter"),
    ("this-year", "This Year"),
    ("last-year", "Last Year"),
)
SOURCES: Final = (
    "currencies",
    "holdings",
    "commodities",
    "years",
    "accounts",
    "expenseAccounts",
    "incomeAccounts",
)
"""The `optionsFrom` sources served here; `budgetTotals` is BC14's (`app.recipes.core.plan.NOT_BUILT`)."""


class Ledger(Protocol):
    """The ledger's facts a parameter may ask for (`app.mirror.listing.Choices`)."""

    @property
    def operating(self) -> tuple[str, ...]: ...

    @property
    def posted(self) -> tuple[str, ...]: ...

    @property
    def years(self) -> tuple[int, int] | None: ...

    @property
    def accounts(self) -> tuple[tuple[str, str | None], ...]: ...

    @property
    def commodities(self) -> tuple[tuple[str, bool], ...]: ...

    @property
    def roots(self) -> Mapping[str, tuple[str, ...]]: ...


@dataclass(frozen=True, slots=True)
class Option:
    value: Value
    label: str


@dataclass(frozen=True, slots=True)
class Resolved:
    """One parameter's value for this run (the module's docstring)."""

    name: str
    value: Value | None
    options: tuple[Option, ...] | None = None
    """The whole list a `select` offers; None when it states none."""
    generated: str | None = None
    """The generator the value came from; None for a value the caller gave or the recipe wrote."""
    rejected: bool = False
    """The caller's value did not fit, so the default stands in for it."""
    problem: Issue | None = None
    """Why there is no value: the issue of each card that reads this parameter."""

    @property
    def generated_label(self) -> str | None:
        """What the generator means, in words ("Current year"); the window puts the value beside it, in its own
        format."""
        return None if self.generated is None else dict(LABELS)[self.generated]

    @property
    def sent(self) -> tuple[Option, ...]:
        """The options an answer carries."""
        return (self.options or ())[:MAX_SENT]

    @property
    def cut(self) -> bool:
        return len(self.options or ()) > MAX_SENT


def written(value: Value) -> str:
    """A value as the address and a text around a token write it."""
    match value:
        case bool():
            return "true" if value else "false"
        case Decimal():
            return plain(value)
        case _:
            return str(value)


def resolve(
    params: Sequence[Json],
    given: Mapping[str, Json],
    today: date,
    ledger: Ledger,
    at: Parts = ("params",),
    inherited: Mapping[str, Resolved] | None = None,
    lists: dict[str, tuple[Option, ...]] | None = None,
    wrong: Mapping[str, Issue] | None = None,
    contain: Contain | None = None,
) -> dict[str, Resolved]:
    """The values of `params` (the dashboard's, or a card's with the dashboard's as `inherited`), declared at `at`.
    `lists` holds the options made so far, for a run to make each list once (S2514); `wrong`, the checker's error of
    each parameter that has one: it is not read, and has no value for that reason; `contain`, what works out each one of
    the dashboard's and answers for one our own code fails on (S2524). A parameter without a name is passed over."""
    lists = {} if lists is None else lists
    out: dict[str, Resolved] = {}
    for i, declared in enumerate(params):
        param = cast("dict[str, Json]", declared)
        name = param.get("name")
        if not isinstance(name, str):
            continue
        if wrong is not None and name in wrong:
            out[name] = Resolved(name, None, problem=wrong[name])
            continue
        work = partial(_one, param, name, given.get(name), today, ledger, (*at, i), inherited or {}, lists)
        out[name] = work() if contain is None else contain(name, (*at, i), work)
    return out


def _one(
    param: Mapping[str, Json],
    name: str,
    given: Json,
    today: date,
    ledger: Ledger,
    at: Parts,
    inherited: Mapping[str, Resolved],
    lists: dict[str, tuple[Option, ...]],
) -> Resolved:
    source = param.get("optionsFrom")
    if isinstance(source, str) and source not in SOURCES:
        return Resolved(name, None, problem=issue(Code.NOT_BUILT_YET, (*at, "optionsFrom"), name=source))
    options = _options(param, today, ledger, lists)
    value = None if given is None else _read(param, options, given)
    rejected = given is not None and value is None
    if value is not None:
        return Resolved(name, value, options)
    above = inherited.get(name) if param.get("inherits") is True else None
    if above is not None and above.value != ALL:
        value = None if above.value is None else _read(param, options, above.value)
        if value is None:
            return _unset(param, name, options, at, rejected=rejected)
        return Resolved(name, value, options, above.generated, rejected)
    default = param.get("default")
    gen = cast("dict[str, Json]", default) if isinstance(default, dict) else None
    raw = cast("Json", default) if gen is None else _generated(gen, today, ledger)
    if raw is None:
        return _unset(param, name, options, at, rejected=rejected)
    value = _read(param, options, raw, member=False)
    if value is None:
        problem = issue(Code.BAD_VALUE, (*at, "default"), rule=_rule(param))
        return Resolved(name, None, options, rejected=rejected, problem=problem)
    return Resolved(name, value, options, None if gen is None else cast("str", gen["$gen"]), rejected)


def _unset(
    param: Mapping[str, Json], name: str, options: tuple[Option, ...] | None, at: Parts, *, rejected: bool
) -> Resolved:
    label = param.get("label")
    problem = issue(Code.PARAM_UNSET, at, label=label if isinstance(label, str) else name)
    return Resolved(name, None, options, rejected=rejected, problem=problem)


# -- reading a value by its declared type ------------------------------------------------------------------------------


def _read(
    param: Mapping[str, Json], options: tuple[Option, ...] | None, raw: Json, *, member: bool = True
) -> Value | None:
    """`raw` as the parameter's type has it, or None when it does not fit; with `member`, a `select`'s value must be
    one of its options."""
    match param.get("type"):
        case "date":
            return raw if isinstance(raw, str) and is_date(raw) else None
        case "number":
            return _number(raw)
        case "boolean":
            if isinstance(raw, bool):
                return raw
            return {"true": True, "false": False}.get(raw) if isinstance(raw, str) else None
        case _:
            value = raw if isinstance(raw, str) else _number(raw)
            if isinstance(value, str) and len(value) > MAX_TEXT:
                return None
            if value is None or options is None:
                return value
            if any(type(o.value) is type(value) and o.value == value for o in options):
                return value
            same = (o.value for o in options if written(o.value) == written(value))
            return next(same, None if member else value)


def _rule(param: Mapping[str, Json]) -> str:
    match param.get("type"):
        case "date":
            return "a date is a day of the calendar written YYYY-MM-DD"
        case "boolean":
            return "a yes/no value is true or false"
        case "select":
            return "a value is a text of at most 1,000 characters, or a number of at most 15 digits with its fraction"
        case _:
            return "a number is whole, or has at most 15 digits with its fraction"


def is_date(text: str) -> bool:
    """Whether `text` is a day of the calendar written `YYYY-MM-DD`."""
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def _number(raw: Json) -> int | Decimal | None:
    """A whole number within SQLite's 64 bits, or a fraction a JSON number holds exactly; a text is read as JSON's
    number."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw, parse_float=Decimal) if len(raw) <= MAX_NUMBER_CHARS else None
        except (ValueError, ArithmeticError):  # an exponent past what a Decimal holds is an ArithmeticError (RT2-M1)
            return None
    if isinstance(raw, bool) or not isinstance(raw, int | Decimal | float):
        return None
    number = Decimal(str(raw))
    if not number.is_finite():
        return None
    if number == number.to_integral_value():
        return int(number) if INT64[0] <= number <= INT64[1] else None
    _, digits, exponent = number.as_tuple()
    places = -cast("int", exponent)
    return number if max(len(digits), places) <= MAX_EXACT_DIGITS else None


# -- options -----------------------------------------------------------------------------------------------------------


def _options(
    param: Mapping[str, Json], today: date, ledger: Ledger, lists: dict[str, tuple[Option, ...]]
) -> tuple[Option, ...] | None:
    source, stated = param.get("optionsFrom"), param.get("options")
    offers_all = param.get("allowAll") is True and param.get("type") == "select"
    if isinstance(stated, list) and not isinstance(source, str):
        options = tuple(_stated(cast("dict[str, Json]", o)) for o in cast("list[Json]", stated))
        return (Option(ALL, "All"), *options) if offers_all else options
    if not isinstance(source, str) and not isinstance(stated, dict):
        return (Option(ALL, "All"),) if offers_all else None
    # one list per source or generator, whatever the parameters that name it
    key = json.dumps([source if isinstance(source, str) else stated, offers_all], sort_keys=True)
    if key not in lists:
        if isinstance(source, str):
            options = option_list(source, ledger, today)
        else:
            options = _generated_options(cast("dict[str, Json]", stated), today, ledger)
        lists[key] = (Option(ALL, "All"), *options) if offers_all else options
    return lists[key]


def _stated(option: Mapping[str, Json]) -> Option:
    value, label = option["value"], cast("str", option["label"])
    if isinstance(value, str):
        return Option(value, label)
    number = _number(value)
    return Option(str(value) if number is None else number, label)


def option_list(source: str, ledger: Ledger, today: date) -> tuple[Option, ...]:
    """What `source` (one of `SOURCES`) offers (B-boards B.8 item 15)."""
    match source:
        case "years":
            first, last = ledger.years or (today.year, today.year)
            return tuple(Option(y, str(y)) for y in range(max(last, today.year), first - 1, -1))
        case "currencies":
            offered = {*ledger.posted, *ledger.operating[:1]}  # the main currency also with nothing posted in it
            first_ones = [c for c in dict.fromkeys(ledger.operating) if c in offered]
            names = [*first_ones, *sorted(offered.difference(first_ones))]
        case "commodities":
            names = sorted(code for code, _ in ledger.commodities)
        case "holdings":
            names = sorted(code for code, currency in ledger.commodities if not currency)
        case "expenseAccounts" | "incomeAccounts":
            wanted = "Expenses" if source == "expenseAccounts" else "Income"
            names = sorted(name for name, kind in ledger.accounts if kind == wanted)
        case _:
            names = sorted(name for name, _ in ledger.accounts)
    return tuple(Option(name, name) for name in names)


def _generated_options(gen: Mapping[str, Json], today: date, ledger: Ledger) -> tuple[Option, ...]:
    match gen.get("$gen"):
        case "yearRange":
            start = min(_whole(gen, "startYear", today.year), date.max.year)
            count = min(_whole(gen, "count", 5), start)  # the calendar starts at year 1
            return tuple(Option(y, str(y)) for y in range(start, start - count, -1))
        case "monthOptions":
            short = gen.get("format") == "short"
            return tuple(Option(n, name[:3] if short else name) for n, name in enumerate(MONTHS, start=1))
        case "quarterOptions":
            return tuple(Option(n, f"Q{n}") for n in range(1, 5))
        case "accountTypeOptions":
            return tuple(
                Option(root, root if root == kind else f"{root} ({kind})")
                for kind in KINDS
                for root in ledger.roots.get(kind, ())
            )
        case "datePresets":
            return tuple(Option(value, label) for value, label in PRESETS)
        case _:  # currencyOptions
            return tuple(Option(code, code) for code in cast("list[str]", gen["currencies"]))


# -- the generators of a value -----------------------------------------------------------------------------------------


def _generated(gen: Mapping[str, Json], today: date, ledger: Ledger) -> Value | None:
    """What a default's generator gives; None when it gives nothing (no default currency; no such day)."""
    offset = _whole(gen, "offset", 0)
    match gen.get("$gen"):
        case "currentYear":
            return today.year
        case "currentMonth":
            return today.month
        case "today":
            match gen.get("format"):
                case "year":
                    return f"{today.year:04}"
                case "month":
                    return f"{today.year:04}-{today.month:02}"
                case _:
                    return today.isoformat()
        case "startOfMonth":
            return _month_day(today, offset, last=False)
        case "endOfMonth":
            return _month_day(today, offset, last=True)
        case "startOfYear":
            return _month_day(today.replace(month=1, day=1), 12 * offset, last=False)
        case "endOfYear":
            return _month_day(today.replace(month=12, day=1), 12 * offset, last=True)
        case _:  # defaultCurrency
            if ledger.operating:
                return ledger.operating[0]
            return ledger.posted[0] if len(ledger.posted) == 1 else None


def _month_day(day: date, offset: int, *, last: bool) -> str | None:
    """The first or last day of the month `offset` months from `day`'s; None outside the calendar."""
    year, month = divmod(day.year * 12 + day.month - 1 + offset, 12)
    return _month_end(year, month + 1) if last else _day(year, month + 1, 1)


def _month_end(year: int, month: int) -> str | None:
    return _day(year, month, monthrange(year, month)[1]) if _day(year, month, 1) is not None else None


def _day(year: int, month: int, day: int) -> str | None:
    in_range = date.min.year <= year <= date.max.year and 1 <= month <= 12
    return date(year, month, day).isoformat() if in_range else None


def _whole(gen: Mapping[str, Json], key: str, default: int) -> int:
    value = gen.get(key)
    return value if isinstance(value, int) else default


# -- the values as the period, SQL and arguments take them -------------------------------------------------------------


def period_of(period: Mapping[str, Json] | None, values: Mapping[str, Resolved]) -> tuple[str, str] | None:
    """The first and last day of the period its parameters make, or None when they make none."""

    def of(key: str) -> Value | None:
        name = (period or {}).get(key)
        found = values.get(name) if isinstance(name, str) else None
        return None if found is None else found.value

    if period is None:
        return None
    if "from" in period:
        start, end = of("from"), of("to")
        return (start, end) if isinstance(start, str) and isinstance(end, str) else None
    year, month = of("year"), of("month")
    first_month, last_month = (1, 12) if period.get("month") is None else (month, month)
    if not all(type(n) is int for n in (year, first_month, last_month)):
        return None
    start = _day(cast("int", year), cast("int", first_month), 1)
    end = _month_end(cast("int", year), cast("int", last_month))
    return None if start is None or end is None else (start, end)


PERIOD_NAMES: Final = ("period_from", "period_to")
NO_DATES: Final = "the values of the period's parameters make no dates (a month is 1 to 12, a year four digits)"


def bind(
    names: Sequence[str],
    values: Mapping[str, Resolved],
    period: tuple[str, str] | None,
    at: Parts,
    add: Callable[[Issue], None],
    *,
    dated: bool = False,
) -> dict[str, int | str]:
    """The values SQLite binds for `names`, the names a passed statement asks for (`Passed.params`); a name with no
    value to bind gives an issue at `at` (the step's SQL); `dated`: a period is stated, so one that makes no dates has a
    wrong value."""
    dates = {} if period is None else {"period_from": period[0], "period_to": period[1]}
    out: dict[str, int | str] = {}
    for name in names:
        found = values.get(name)
        value = dates.get(name) if found is None else found.value
        if isinstance(value, Decimal):
            add(issue(Code.BAD_ARG, at, rule=f'SQL takes whole numbers only, and "{name}" is {written(value)}'))
        elif value is not None:
            out[name] = int(value) if isinstance(value, bool) else value
        elif found is not None and found.problem is not None:
            add(found.problem)
        elif dated and found is None and name in PERIOD_NAMES:
            add(issue(Code.BAD_ARG, at, rule=NO_DATES))
        else:
            add(issue(Code.UNKNOWN_REF, at, name=name, what="parameter"))
    return out
