"""An `fn` step's arguments, or a `ledger` step's spec, with the run's values in place of their tokens, read again
(B-core B.1 "Templates"; BL-2506; S2513, BC6a part 2; the spec S2522).

A whole-value token keeps its parameter's type (a number stays one); a token with text around it makes text. What comes
out is read with the very model stage 4 read the recipe with (`function_args`, `LedgerSpec`), so a date or a choice
built from tokens is held to its form, and a wrong one is an issue at its argument, never passed on. So that no token
is left for that model to accept, an argument that still holds a `{{…}}` with the values in place is refused; so is
`{{params.x:format}}`, whose formats are for showing (the window's, ADR-0023; the checker refuses it too).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import cast

from pydantic import BaseModel

from app.recipes.catalog.args import function_args
from app.recipes.catalog.ledger import LedgerSpec
from app.recipes.core.issues import Code, Issue, Parts, issue
from app.recipes.core.params import NO_DATES, Resolved, Value, written
from app.recipes.core.tokens import TOKEN, inner
from app.recipes.usecases.shape import Reader

__all__ = ["arguments", "ledger_spec"]


class _Bad(Exception):
    def __init__(self, at: Parts, found: Issue | None, rule: str = "") -> None:
        super().__init__(rule)
        self.issue = issue(Code.BAD_ARG, at, rule=rule) if found is None else found


def arguments(
    step: Mapping[str, object],
    at: Parts,
    values: Mapping[str, Resolved],
    period: tuple[str, str] | None,
    add: Callable[[Issue], None],
) -> dict[str, object] | None:
    """The arguments the function gets, or None after an issue (the step stands at `at`)."""
    return _read(function_args(cast("str", step["fn"])), step.get("args") or {}, (*at, "args"), values, period, add)


def ledger_spec(
    step: Mapping[str, object],
    at: Parts,
    values: Mapping[str, Resolved],
    period: tuple[str, str] | None,
    add: Callable[[Issue], None],
) -> LedgerSpec | None:
    """The spec of the `ledger` step at `at`, or None after an issue."""
    spec = _read(LedgerSpec, step["ledger"], (*at, "ledger"), values, period, add)
    return None if spec is None else LedgerSpec.model_validate(spec)


def _read(
    model: type[BaseModel] | None,
    written_: object,
    place: Parts,
    values: Mapping[str, Resolved],
    period: tuple[str, str] | None,
    add: Callable[[Issue], None],
) -> dict[str, object] | None:
    try:
        filled = cast("dict[str, object]", _filled(written_, place, values, period))
    except _Bad as bad:
        add(bad.issue)
        return None
    reader = Reader(add)
    if model is not None:
        reader.read(model, filled, place)
    return filled if reader.shaped else None


def _filled(value: object, at: Parts, values: Mapping[str, Resolved], period: tuple[str, str] | None) -> object:
    if isinstance(value, dict):
        return {k: _filled(v, (*at, k), values, period) for k, v in cast("dict[str, object]", value).items()}
    if isinstance(value, list):
        return [_filled(v, (*at, i), values, period) for i, v in enumerate(cast("list[object]", value))]
    if not isinstance(value, str) or "{{" not in value:
        return value
    if TOKEN.fullmatch(value):
        found = _value(value, at, values, period)
    else:
        found = TOKEN.sub(lambda m: written(_value(m.group(), at, values, period)), value)
    if isinstance(found, str) and TOKEN.search(found):
        raise _Bad(at, None, "with its values in place it still holds a {{…}} token")
    return float(found) if isinstance(found, Decimal) else found  # not money: a parameter of at most 15 digits


def _value(token: str, at: Parts, values: Mapping[str, Resolved], period: tuple[str, str] | None) -> Value:
    said = inner(token)
    if said in ("period.from", "period.to"):
        if period is None:
            raise _Bad(at, None, NO_DATES)
        return period[0] if said == "period.from" else period[1]
    name = said.removeprefix("params.")
    found = values.get(name)
    if found is None:
        raise _Bad(at, None, f'"{said}" gives no value here')
    if found.value is None:
        raise _Bad(at, found.problem, f'"{name}" has no value')
    return found.value
