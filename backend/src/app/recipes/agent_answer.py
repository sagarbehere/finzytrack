"""A run's answer as an AI app gets it (B-core B.7 "Agent limits", T6; S2520, BC6c): the window's own answer, shortened.

The run is the window's: the same steps over the same rows, so a figure, a card's status and a mistake are the ones the
person sees. Only then is the answer cut to `AgentLimits`, a budget for all of it together: its rows, and the bytes of
its JSON as the AI app reads it, each text counted with its mark (`{"untrusted": …}`). (The tool's text block repeats
that JSON, escaped once more.) **Every part that is cut says so**, and by its own field:

- the rows of a frame: `truncated`, and `ROWS_CAPPED` with how many are there, one issue also when the run itself had
  cut the frame. A card whose first row does not fit keeps its status, with none of its rows: `ok`, never `empty`;
- a parameter's options: `cut`; a value is judged by the whole list, before this;
- the issues of a card and of the dashboard: `issues_total`; the first ones are listed, a card's at least one.

What says no such thing is never cut: the parameters, the help texts, the ids and the columns. When they leave less than
half of the budget, the run is `RecipeInvalid` (`TOO_MANY`), as the window's is against its own limit; asking for fewer
cards (`widgets`) helps.

**The room is shared evenly**: every card may take the same part of what is left, the smallest first, and what it leaves
goes to the others. Nothing here says that one card matters more than another. Pure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, cast

from pydantic import BaseModel
from pydantic_core import to_json

from app.recipes.core.issues import Code, issue
from app.recipes.operations import RecipeIssue, issue_out
from app.recipes.usecases.check import named
from app.recipes.usecases.run import RecipeInvalid

if TYPE_CHECKING:
    from app.recipes.run_operation import CardOut, RunOutput

__all__ = ["AgentLimits", "shortened"]


@dataclass(frozen=True, slots=True)
class AgentLimits:
    """The bounds of one answer: those of an AI app's `query.sql` (`app.query.operations`; a test holds them equal)."""

    rows: int = 1000
    answer_bytes: int = 1024 * 1024


MARK: Final = 14
"""The bytes a mark adds to a text: `{"untrusted":}`."""
ISSUES_PART: Final = 8
"""One part in this many is the most the cards' issues take, unless each has one only; the dashboard's as much."""
OPTIONS_PART: Final = 4
"""One part in this many of the room left is the options'."""


def shortened(out: RunOutput, doc: Mapping[str, Any], limits: AgentLimits) -> RunOutput:
    """`out` within `limits` (the module's docstring); `doc`, the dashboard it is of."""
    places = {card["id"]: i for i, card in enumerate(doc["widgets"])}

    def capped(card: CardOut, rows: int) -> RecipeIssue:
        return issue_out(named(issue(Code.ROWS_CAPPED, ("widgets", places[card.id]), rows=rows), doc))

    part = limits.answer_bytes // ISSUES_PART
    bare = [_bare(card, part // len(out.widgets)) for card in out.widgets]
    lists = [one.model_copy(update={"options": []}) for one in out.option_lists]
    issues = _first(out.issues, part, least=0)
    said = out.model_copy(update={"option_lists": lists, "widgets": bare, "issues": issues})
    fixed = _size(said) + sum(_size(capped(card, limits.rows)) + 1 for card in bare if card.frame is not None)
    if fixed > limits.answer_bytes // 2:
        what = "bytes of parameters, help texts and column names for an AI app's answer"
        raise RecipeInvalid((issue(Code.TOO_MANY, (), count=fixed, limit=limits.answer_bytes // 2, what=what),), 1)
    room = limits.answer_bytes - fixed
    counts, used = _shares([one.options for one in out.option_lists], None, room // OPTIONS_PART)
    lists = [
        one.model_copy(update={"options": one.options[:n], "cut": one.cut or n < len(one.options)})
        for one, n in zip(out.option_lists, counts, strict=True)
    ]
    counts, _ = _shares(
        [() if card.frame is None else card.frame.rows for card in out.widgets], limits.rows, room - used
    )
    cards: list[CardOut] = []
    for whole, card, n in zip(out.widgets, bare, counts, strict=True):
        frame = whole.frame
        if frame is None:
            cards.append(card)
            continue
        cut = frame.truncated or n < len(frame.rows)
        update: dict[str, Any] = {"frame": frame.model_copy(update={"rows": frame.rows[:n], "truncated": cut})}
        if cut:
            update |= {"issues": [capped(card, n), *card.issues], "issues_total": card.issues_total + 1}
        cards.append(card.model_copy(update=update))
    return said.model_copy(update={"option_lists": lists, "widgets": cards})


def _bare(card: CardOut, room: int) -> CardOut:
    """`card` without its rows and what the run said of cutting them, its first issues that fit in `room`."""
    issues = [one for one in card.issues if one.code is not Code.ROWS_CAPPED]
    return card.model_copy(
        update={
            "frame": None if card.frame is None else card.frame.model_copy(update={"rows": []}),
            "issues": _first(issues, room, least=1),
            "issues_total": card.issues_total - (len(card.issues) - len(issues)),
        }
    )


def _first(issues: Sequence[RecipeIssue], room: int, *, least: int) -> list[RecipeIssue]:
    n, _ = _fitting(issues, room)
    return list(issues[: max(n, least)])


def _shares(parts: Sequence[Sequence[object]], count: int | None, room: int) -> tuple[list[int], int]:
    """How many of each part's entries fit, `count` of them in all and `room` bytes, shared evenly (the module's
    docstring), and the bytes they take."""
    kept = [0] * len(parts)
    left = count
    used = 0
    order = sorted(range(len(parts)), key=lambda i: len(parts[i]))
    for others, i in zip(range(len(parts), 0, -1), order, strict=True):
        most = parts[i] if left is None else parts[i][: left // others]
        kept[i], size = _fitting(most, (room - used) // others)
        used += size
        left = None if left is None else left - kept[i]
    return kept, used


def _fitting(entries: Sequence[object], room: int) -> tuple[int, int]:
    """How many of the first `entries` fit in `room` bytes, and what they take, their commas included."""
    used = 0
    for n, one in enumerate(entries):
        size = _size(one) + 1
        if used + size > room:
            return n, used
        used += size
    return len(entries), used


def _size(value: object) -> int:
    """The bytes of `value`'s JSON with a mark on each text: at least as many as the AI app gets."""
    data = value.model_dump(mode="json") if isinstance(value, BaseModel) else value
    return len(to_json(data)) + MARK * _texts(data)


def _texts(value: object) -> int:
    if isinstance(value, str):
        return 1
    if isinstance(value, dict):
        return sum(map(_texts, cast("dict[str, object]", value).values()))
    return sum(map(_texts, cast("list[object]", value))) if isinstance(value, list) else 0
