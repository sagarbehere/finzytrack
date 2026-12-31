"""The run's plan: which steps run, in which order, and which parameters each card reads (B-core B.7 "Plan", B.11
`param_deps`; S2513, BC6a part 2; BL-2515).

A card draws its output step (`output`, else its last own step), so the steps that run are those the outputs read,
through `inputs`; each runs once, its inputs before it, and a step is named by its place in the document.

**What a card reads** is stated, never searched for in SQL: the names SQLite asks for of each statement the gate
passed (`app.mirror.schema_only.Passed.params`), the `{{params.…}}` tokens of the card's own texts and of its steps'
arguments, and the parameters its period names, wherever `{{period.…}}` or `:period_from` and `:period_to` stand. A
card with a statement the gate did not pass, or a `bql` step (nothing names its parameters before BC17), has no known
list. A shared step runs once, with the dashboard's values, whatever a card's own parameter of the same name says.
A parameter called `period_from` or `period_to` is what SQL of that name reads, never the period (`params.bind`).

`param_deps` names the dashboard's parameters only: a card's own parameter re-runs that card anyway. A card's own
parameter hides the dashboard's of its name, unless it `inherits` it: then the card depends on the dashboard's, read or
not, since a parameter without a value stops its card.

Read on a document whose broken parts hold their id or name alone (`app.recipes.usecases.check`, S2524);
a reference to nothing and a circle (stage 3's errors) end the walk there. Pure.
"""

from __future__ import annotations

from collections.abc import Container, Iterator, Mapping
from functools import partial
from typing import Final, cast

from app.recipes.core.issues import Each, Parts, plainly
from app.recipes.core.tokens import TOKEN, inner, param_name
from app.recipes.core.walk import texts

__all__ = [
    "NOT_BUILT",
    "dimension",
    "input_places",
    "ledger_names",
    "not_built",
    "order",
    "param_deps",
    "period_names",
    "reads",
    "shared_steps",
    "step_at",
]

NOT_BUILT: Final = (
    ("step_kinds", "bql"),  # BC17
    ("measures", "value"),  # BC13, with the two below
    ("measures", "cost"),
    ("measures", "unrealized_gain"),
    ("measures", "budget"),  # BC14, with the one below and "goal"
    ("measures", "budget_actual"),
    ("measures", "balance_check"),  # BC12d
    ("dimensions", "payee"),  # BL-2527, with the two below, "where" and "meta"
    ("dimensions", "tag"),
    ("dimensions", "meta"),
    ("dimensions", "goal"),
    ("ledger_keys", "where"),
    ("ledger_keys", "convert"),  # BC12b
    ("ledger_keys", "tree"),  # B-boards' BB0
    ("account_keys", "meta"),
    ("functions", "groupBy"),  # BC8, with the three below
    ("functions", "appendTotal"),
    ("functions", "runningSum"),
    ("functions", "pivot"),
    ("functions", "joinBudgetActual"),  # BC14, BC15a and BC15b, with the rest
    ("functions", "joinByPeriod"),
    ("functions", "joinBudgetActualByPeriod"),
    ("functions", "budgetSummary"),
    ("functions", "unbudgetedSpending"),
    ("functions", "envelopeRollover"),
    ("functions", "envelopeBalances"),
    ("functions", "budgetTree"),
    ("functions", "budget_for_range"),
    ("sources", "budgetTotals"),  # BC14
)
"""What the catalog names and a run does not do yet (`NOT_BUILT_YET`), by section: the slice that builds one takes it
out (a test holds this equal to the catalog minus what runs). `ledger_keys` and `account_keys` are the keys of a
`ledger` step's spec and of its `accounts` that the format has and no slice has built."""
META: Final = "meta."
"""How a metadata dimension starts: `meta.<key>`."""

type Json = object
type Obj = Mapping[str, Json]
_PERIOD: Final = ""
"""What a period token or SQL name is counted as (no parameter's name is empty), until the period's own parameters
replace it."""
_SQL_PERIOD: Final = ("period_from", "period_to")


def _list(value: Json) -> list[Obj]:
    return cast("list[Obj]", value) if isinstance(value, list) else []


def not_built(step: Obj) -> tuple[Parts, str] | None:
    """The first name in `step` a run does not do yet (`NOT_BUILT`), with its place in the step, or None."""
    return next(((at, name) for at, section, key, name in _names(step) if (section, key) in NOT_BUILT), None)


def _names(step: Obj) -> Iterator[tuple[Parts, str, str, str]]:
    """What `step` names of the catalog: each name's place, its section, its key there, and as it is written."""
    kind = cast("str", step.get("kind"))
    yield ("kind",), "step_kinds", kind, kind
    if kind == "fn":
        fn = cast("str", step.get("fn"))
        yield ("fn",), "functions", fn, fn
    if kind != "ledger":
        return
    spec = cast("Obj", step["ledger"])
    for at, section, name in ledger_names(spec):
        yield ("ledger", *at), section, dimension(name) if section == "dimensions" else name, name
    for key in spec:
        yield ("ledger", key), "ledger_keys", key, key
    for key in cast("Obj", spec.get("accounts") or {}):
        yield ("ledger", "accounts", key), "account_keys", key, key


def ledger_names(spec: Obj) -> Iterator[tuple[Parts, str, str]]:
    """The measures and dimensions a `ledger` spec names: each one's place in it, its section and its name."""
    for key, section in (("measure", "measures"), ("by", "dimensions")):
        named = spec.get(key)
        if isinstance(named, str) and key == "measure":
            yield (key,), section, named
        for i, name in enumerate(cast("list[Json]", named) if isinstance(named, list) else []):
            if isinstance(name, str):
                yield (key, i), section, name


def dimension(name: str) -> str:
    """The catalog's entry for the dimension `name`: `meta` for a `meta.<key>` with a key."""
    return "meta" if name.startswith(META) and len(name) > len(META) else name


def _steps_of(doc: Obj, widget: int | None) -> dict[str, Parts]:
    """The places of the shared steps, or of a card's own, by id."""
    at: Parts = ("steps",) if widget is None else ("widgets", widget, "steps")
    holder = doc if widget is None else _list(doc.get("widgets"))[widget]
    steps = enumerate(_list(holder.get("steps")))
    return {cast("str", step["id"]): (*at, i) for i, step in steps if "id" in step}


def shared_steps(doc: Obj) -> dict[str, Parts]:
    """The places of the dashboard's shared steps, by id."""
    return _steps_of(doc, None)


def input_places(doc: Obj, shared: Mapping[str, Parts], place: Parts) -> list[Parts]:
    """The steps the step at `place` names in its `inputs`: a card's own before a shared one."""
    scope = shared if len(place) == 2 else {**shared, **_steps_of(doc, cast("int", place[1]))}
    return [scope[name] for name in cast("list[str]", step_at(doc, place).get("inputs") or []) if name in scope]


def step_at(doc: Obj, place: Parts) -> Obj:
    """The step at `place`."""
    holder = doc if len(place) == 2 else _list(doc["widgets"])[cast("int", place[1])]
    return _list(holder["steps"])[cast("int", place[-1])]


def reads(doc: Obj, shared: Mapping[str, Parts], widget: int) -> list[Parts]:
    """The steps the card's output reads, itself last, each once and after its inputs."""
    card = _list(doc["widgets"])[widget]
    own = _steps_of(doc, widget)
    output = card.get("output") or next(reversed(own), None)
    first = None if output is None else own.get(cast("str", output), shared.get(cast("str", output)))
    done: list[Parts] = []
    seen: set[Parts] = set()
    stack: list[tuple[Parts, bool]] = [] if first is None else [(first, False)]
    while stack:
        place, inputs_done = stack.pop()
        if inputs_done:
            done.append(place)
            continue
        if place in seen:
            continue
        seen.add(place)
        stack.append((place, True))
        scope = shared if len(place) == 2 else {**shared, **own}
        for name in reversed(cast("list[str]", step_at(doc, place).get("inputs") or [])):
            if name in scope:
                stack.append((scope[name], False))
    return done


def order(doc: Obj, widgets: frozenset[str] | None = None) -> list[Parts]:
    """The places of the steps to run for the cards `widgets` (all when None), in an order that runs each one's inputs
    first."""
    shared = _steps_of(doc, None)
    out: dict[Parts, None] = {}
    for i, card in enumerate(_list(doc.get("widgets"))):
        if widgets is None or card.get("id") in widgets:
            out.update(dict.fromkeys(reads(doc, shared, i)))
    return list(out)


def _tokens(value: Json) -> Iterator[str]:
    """The parameters `value`'s tokens name, and `_PERIOD` for a period token."""
    for _, text, _ in texts(value):
        if "{{" not in text:
            continue
        for token in TOKEN.finditer(text):
            said = inner(token.group())
            if (name := param_name(said)) is not None:
                yield name
            elif said.startswith("period."):
                yield _PERIOD


def _step_names(step: Obj, asked: tuple[str, ...] | None, given: Container[str]) -> frozenset[str] | None:
    """What one step reads; None when nobody can say. `given`, the parameters it has a value of."""
    if step.get("kind") == "bql":
        return None
    if step.get("kind") == "sql":
        return (
            None
            if asked is None
            else frozenset(asked).union(_PERIOD for n in asked if n in _SQL_PERIOD and n not in given)
        )
    return frozenset(_tokens({key: step.get(key) for key in ("args", "ledger")}))


def _with_period(names: frozenset[str], period: Json) -> frozenset[str]:
    if _PERIOD not in names:
        return names
    named = [n for n in cast("Obj", period or {}).values() if isinstance(n, str)]
    return (names - {_PERIOD}).union(named)


def _named(params: Json) -> frozenset[str]:
    return frozenset(cast("str", p["name"]) for p in _list(params) if "name" in p)


def _hidden(card: Obj) -> frozenset[str]:
    """The names a card's own parameters hide of the dashboard's."""
    return _named([p for p in _list(card.get("params")) if p.get("inherits") is not True])


def period_names(
    doc: Obj, shared: Mapping[str, Parts], widget: int, asked: Mapping[Parts, tuple[str, ...]]
) -> frozenset[str]:
    """The names the dashboard's period gives that the card needs of the dashboard: all of them through a shared step,
    and in its own texts and steps, when it states no period, those its own parameters do not hide. `asked`, the
    parameter names of each passed `sql` step's statement, by the step's place."""
    card, dashboard = _list(doc["widgets"])[widget], _named(doc.get("params"))
    own_given = dashboard | _named(card.get("params"))
    mine = _PERIOD in _tokens({key: value for key, value in card.items() if key != "steps"})
    lent = False
    for place in reads(doc, shared, widget):
        given = dashboard if len(place) == 2 else own_given
        if _PERIOD in (_step_names(step_at(doc, place), asked.get(place), given) or ()):
            lent, mine = lent or len(place) == 2, mine or len(place) != 2
    names = _with_period(frozenset((_PERIOD,)), doc.get("period"))
    if lent:
        return names
    return names - _hidden(card) if mine and not card.get("period") else frozenset()


def param_deps(
    doc: Obj,
    asked: Mapping[Parts, tuple[str, ...] | None],
    broken: Container[Parts] = (),
    each: Each = plainly,
) -> dict[str, tuple[str, ...] | None]:
    """Each card's id with the dashboard's parameters it depends on, or None when that is not known (a card of the
    parts `broken`, or one that reads such a step); `asked` holds the parameter names of each `sql` step's statement by
    the step's place, None for one the gate did not pass. A card without an id has no line, and of two with one id the
    first has it."""
    shared = _steps_of(doc, None)
    dashboard = _named(doc.get("params"))
    names: dict[Parts, frozenset[str] | None] = {}
    out: dict[str, tuple[str, ...] | None] = {}

    def card_deps(i: int, card: Obj, wid: str) -> None:
        period = card.get("period") or doc.get("period")
        texts_of_card = {key: value for key, value in card.items() if key != "steps"}
        own_names: set[str] = set(_with_period(frozenset(_tokens(texts_of_card)), period))
        shared_names: set[str] = set()
        own_given = dashboard | _named(card.get("params"))
        for place in reads(doc, shared, i):
            if place not in names:  # a shared step is read once, whatever the cards that name it
                given = dashboard if len(place) == 2 else own_given
                names[place] = None if place in broken else _step_names(step_at(doc, place), asked.get(place), given)
            found = names[place]
            if found is None:
                return
            if len(place) == 2:
                shared_names |= _with_period(found, doc.get("period"))
            else:
                own_names |= _with_period(found, period)
        hidden = _hidden(card)
        inherited = _named(card.get("params")) - hidden
        out[wid] = tuple(sorted(dashboard & (shared_names | inherited | (own_names - hidden))))

    for i, card in enumerate(_list(doc.get("widgets"))):
        wid = card.get("id")
        if isinstance(wid, str) and wid not in out:
            out[wid] = None
            if ("widgets", i) not in broken:
                each(("widgets", i), partial(card_deps, i, card, wid))
    return out
