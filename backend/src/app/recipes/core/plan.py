"""The run's plan: which steps run, in which order, and which parameters each card reads (B-core B.7 "Plan", B.11
`param_deps`; S2513, BC6a part 2; BL-2515).

A card draws its output step (`output`, else its last own step), so the steps that run are those the outputs read,
through `inputs`; each runs once, its inputs before it, and a step is named by its place in the document.

**What a card reads** is stated, never searched for in SQL: the names SQLite asks for of each statement the gate
passed (`app.mirror.schema_only.Passed.params`), the `{{params.…}}` tokens of the card's own texts and of its steps'
arguments, and the parameters its period names, wherever `{{period.…}}` or `:period_from` and `:period_to` stand. A
card with a statement the gate did not pass, or a `bql` step (nothing names its parameters before BC17), has no known
list. A shared step runs once, with the dashboard's values, whatever a card's own parameter of the same name says.

`param_deps` names the dashboard's parameters only: a card's own parameter re-runs that card anyway. A card's own
parameter hides the dashboard's of its name, unless it `inherits` it.

Read on a document of the right shape; a reference to nothing and a circle (stage 3's errors) end the walk there. Pure.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Final, cast

from app.recipes.core.issues import Parts
from app.recipes.core.tokens import TOKEN, inner
from app.recipes.core.walk import texts

__all__ = ["NOT_BUILT", "order", "param_deps"]

NOT_BUILT: Final = (
    ("step_kinds", "ledger"),  # BC12a
    ("step_kinds", "bql"),  # BC17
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
out (a test holds this equal to the catalog minus what runs)."""

type Json = object
type Obj = Mapping[str, Json]
_PARAMS: Final = "params."
_PERIOD: Final = ""
"""What a period token or SQL name is counted as (no parameter's name is empty), until the period's own parameters
replace it."""
_SQL_PERIOD: Final = ("period_from", "period_to")


def _list(value: Json) -> list[Obj]:
    return cast("list[Obj]", value) if isinstance(value, list) else []


def _steps_of(doc: Obj, widget: int | None) -> dict[str, Parts]:
    """The places of the shared steps, or of a card's own, by id."""
    at: Parts = ("steps",) if widget is None else ("widgets", widget, "steps")
    holder = doc if widget is None else _list(doc.get("widgets"))[widget]
    return {cast("str", step["id"]): (*at, i) for i, step in enumerate(_list(holder.get("steps")))}


def _step(doc: Obj, place: Parts) -> Obj:
    holder = doc if len(place) == 2 else _list(doc["widgets"])[cast("int", place[1])]
    return _list(holder["steps"])[cast("int", place[-1])]


def _reads(doc: Obj, shared: Mapping[str, Parts], widget: int) -> list[Parts]:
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
        for name in reversed(cast("list[str]", _step(doc, place).get("inputs") or [])):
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
            out.update(dict.fromkeys(_reads(doc, shared, i)))
    return list(out)


def _tokens(value: Json) -> Iterator[str]:
    """The parameters `value`'s tokens name, and `_PERIOD` for a period token."""
    for _, text, _ in texts(value):
        if "{{" not in text:
            continue
        for token in TOKEN.finditer(text):
            said = inner(token.group())
            if said.startswith(_PARAMS):
                yield said.removeprefix(_PARAMS).split(":", 1)[0]
            elif said.startswith("period."):
                yield _PERIOD


def _step_names(step: Obj, asked: tuple[str, ...] | None) -> frozenset[str] | None:
    """What one step reads; None when nobody can say."""
    if step.get("kind") == "bql":
        return None
    if step.get("kind") == "sql":
        return None if asked is None else frozenset(asked).union(_PERIOD for n in asked if n in _SQL_PERIOD)
    return frozenset(_tokens({key: step.get(key) for key in ("args", "ledger")}))


def _with_period(names: frozenset[str], period: Json) -> frozenset[str]:
    if _PERIOD not in names:
        return names
    named = [n for n in cast("Obj", period or {}).values() if isinstance(n, str)]
    return (names - {_PERIOD}).union(named)


def param_deps(doc: Obj, asked: Mapping[Parts, tuple[str, ...] | None]) -> dict[str, tuple[str, ...] | None]:
    """Each card's id with the dashboard's parameters it depends on, or None when that is not known; `asked` holds the
    parameter names of each `sql` step's statement by the step's place, None for one the gate did not pass."""
    shared = _steps_of(doc, None)
    dashboard = {cast("str", p["name"]) for p in _list(doc.get("params"))}
    names: dict[Parts, frozenset[str] | None] = {}
    out: dict[str, tuple[str, ...] | None] = {}
    for i, card in enumerate(_list(doc.get("widgets"))):
        period = card.get("period") or doc.get("period")
        texts_of_card = {key: value for key, value in card.items() if key != "steps"}
        own_names: set[str] = set(_with_period(frozenset(_tokens(texts_of_card)), period))
        shared_names: set[str] = set()
        known = True
        for place in _reads(doc, shared, i):
            if place not in names:  # a shared step is read once, whatever the cards that name it
                names[place] = _step_names(_step(doc, place), asked.get(place))
            found = names[place]
            if found is None:
                known = False
                break
            if len(place) == 2:
                shared_names |= _with_period(found, doc.get("period"))
            else:
                own_names |= _with_period(found, period)
        hidden = {cast("str", p["name"]) for p in _list(card.get("params")) if p.get("inherits") is not True}
        wid = cast("str", card["id"])
        out[wid] = (
            tuple(sorted(dashboard & (shared_names | (own_names - hidden)))) if known and wid not in out else None
        )
    return out
