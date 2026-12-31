"""A run's answer as an AI app gets it (B-core B.7 "Agent limits", T6; S2520, BC6c): the window's own answer, shortened.

The run is the window's: the same steps over the same rows, so a figure, a card's status and a mistake are the ones the
person sees. Only then is the answer cut to `AgentLimits`, a budget for all of it together: its rows, and the bytes of
its JSON as the AI app reads it, each text counted with its mark (`{"untrusted": …}`). (The tool's text block repeats
that JSON, escaped once more.) **Every part that is cut says so**, and by its own field:

- the rows of a frame: `truncated`, and `ROWS_CAPPED` with how many are there, one issue also when the run itself had
  cut the frame. A card whose first row does not fit keeps its status, with none of its rows: `ok`, never `empty`. With
  `check_only` there are no rows to cut, so what the run said of its own cut stands;
- a parameter's options: `cut`; a value is judged by the whole list, before this;
- the issues of a card and of the dashboard: `issues_total`. Their size never refuses a run: a card may keep its count
  alone. The ledger's own notices (`LEDGER`) are always listed.

What says no such thing is never cut: the parameters, the help texts, the ids and the columns. When they leave less than
half of the budget, the card with the most of them is set aside (`TOO_MANY`, S2524), the later of two alike, until the
rest fit: only here does a card's status differ from what the person sees. There is no answer (`AnswerTooLarge`) when
the dashboard's own parts alone take that half. A bug of ours in shortening one card is that card's `INTERNAL`.

**The room is given in turns** (`_turns`): each card gets one row more, for as long as its next one fits. So each cap is
used up before a row is left out, whether cards differ by their count of rows or by the size of one, and what a small
card does not need reaches the others. The options and the issues are given out in the same way.
Nothing here says that one card matters more than another. Pure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Final, cast

from pydantic import BaseModel
from pydantic_core import to_json

from app.recipes.core.issues import Code, issue
from app.recipes.operations import RecipeIssue, issue_out
from app.recipes.usecases.check import named
from app.recipes.usecases.contained import Contained, EndsAll

if TYPE_CHECKING:
    from app.recipes.run_operation import CardOut, RunOutput

__all__ = ["AgentLimits", "AnswerTooLarge", "shortened"]


@dataclass(frozen=True, slots=True)
class AgentLimits:
    """The bounds of one answer: those of an AI app's `query.sql` (`app.query.operations`; a test holds them equal)."""

    rows: int = 1000
    answer_bytes: int = 1024 * 1024


MARK: Final = 14
"""The bytes a mark adds to a text: `{"untrusted":}`."""
TEXTS: Final = "bytes of parameters, help and columns for an AI app"
PART: Final = 4
"""One part in this many of the budget is the most that all issues take, and of the room left then the options."""

LEDGER: Final = (Code.LEDGER_ERRORS, Code.STALE)
"""What is said of the ledger the figures are of: at most one of each, always listed, before any other issue takes its
turn (S2520 R2-1; the owner, 2026-12-31)."""


class AnswerTooLarge(EndsAll):
    """What is never cut of the dashboard's own leaves the figures less than half of the budget."""


def shortened(
    out: RunOutput, doc: Mapping[str, Any], places: Sequence[int], limits: AgentLimits, contained: Contained
) -> RunOutput:
    """`out` within `limits` (the module's docstring); `doc`, the dashboard it is of, and `places`, where each of its
    cards stands there."""

    def failing(widgets: list[CardOut], where: Sequence[int]) -> RunOutput:
        return _shortened(out.model_copy(update={"widgets": widgets}), doc, where, limits)

    whole = contained.run("answer", (), partial(failing, out.widgets, places), lambda: None)
    if whole is not None:
        return whole
    # which card it was: each is shortened alone, and one that fails again is sent as an error
    cards: list[CardOut] = []
    for card, place in zip(out.widgets, places, strict=True):
        alone = contained.run("answer", ("widgets", place), partial(failing, [card], [place]), lambda: None)
        said = issue_out(named(issue(Code.INTERNAL, ("widgets", place)), doc))
        cards.append(card if alone is not None else _only(card, said))
    return failing(cards, places)


def _only(card: CardOut, said: RecipeIssue) -> CardOut:
    """`card` as an error with nothing but why."""
    update = {"status": "error", "frame": None, "issues": [said], "issues_total": 1, "params": [], "help": None}
    return card.model_copy(update=update)


def _set_aside(
    out: RunOutput, doc: Mapping[str, Any], places: Sequence[int], half: int
) -> tuple[RunOutput, list[CardOut], int]:
    """`out` with the cards of the most texts set aside until what is never cut fits in `half`; those cards without
    their rows and issues; and the bytes of all that is never cut."""
    cards = list(out.widgets)
    bare = [_bare(card) for card in cards]
    sizes = [_size(card) + 1 for card in bare]
    lists = [one.model_copy(update={"options": []}) for one in out.option_lists]
    fixed = _size(out.model_copy(update={"option_lists": lists, "widgets": [], "issues": []})) + sum(sizes)
    left = set(range(len(cards)))
    while fixed > half:
        if not left:
            raise AnswerTooLarge
        i = max(left, key=lambda i: (sizes[i], i))
        left.remove(i)
        why = issue(Code.TOO_MANY, ("widgets", places[i]), count=fixed, limit=half, what=TEXTS)
        cards[i] = _only(cards[i], issue_out(named(why, doc)))
        bare[i] = _bare(cards[i])
        fixed += _size(bare[i]) + 1 - sizes[i]
    return out.model_copy(update={"widgets": cards}), bare, fixed


def _shortened(out: RunOutput, doc: Mapping[str, Any], places: Sequence[int], limits: AgentLimits) -> RunOutput:
    out, bare, fixed = _set_aside(out, doc, places, limits.answer_bytes // 2)
    where = dict(zip(map(id, bare), places, strict=True))

    def capped(card: CardOut, rows: int) -> RecipeIssue:
        return issue_out(named(issue(Code.ROWS_CAPPED, ("widgets", where[id(card)]), rows=rows), doc))

    notices = [one for one in out.issues if one.code in LEDGER]
    told = sum(_size(one) + 1 for one in notices)
    found = [[one for one in out.issues if one.code not in LEDGER], *(_uncapped(card) for card in out.widgets)]
    issues, used = _turns(found, None, limits.answer_bytes // PART - told)
    used += told
    room = limits.answer_bytes - fixed - used
    room -= sum(_size(capped(card, limits.rows)) + 1 for card in bare if card.frame is not None)
    offered = {one.options for some in (out.params, *(card.params for card in out.widgets)) for one in some}
    stated = [one.options if i in offered else () for i, one in enumerate(out.option_lists)]
    counts, used = _turns(stated, None, room // PART)
    lists = [
        one.model_copy(update={"options": one.options[:n], "cut": one.cut or n < len(one.options)})
        for one, n in zip(out.option_lists, counts, strict=True)
    ]
    counts, _ = _turns([() if one.frame is None else one.frame.rows for one in out.widgets], limits.rows, room - used)
    cards: list[CardOut] = []
    for whole, card, own, listed, n in zip(out.widgets, bare, found[1:], issues[1:], counts, strict=True):
        frame = whole.frame
        update: dict[str, Any] = {"issues": own[:listed]}
        if frame is not None:
            cut = frame.truncated or n < len(frame.rows)
            update["frame"] = frame.model_copy(update={"rows": frame.rows[:n], "truncated": cut})
            if cut:
                update |= {"issues": [capped(card, n), *own[:listed]], "issues_total": card.issues_total + 1}
        cards.append(card.model_copy(update=update))
    return out.model_copy(
        update={"option_lists": lists, "widgets": cards, "issues": [*notices, *found[0][: issues[0]]]}
    )


def _uncapped(card: CardOut) -> list[RecipeIssue]:
    """`card`'s issues without what the run said of cutting rows that are sent: `shortened` says it of its own cut."""
    return [one for one in card.issues if card.frame is None or one.code is not Code.ROWS_CAPPED]


def _bare(card: CardOut) -> CardOut:
    """`card` without its rows and its issues, those `_uncapped` leaves out not counted."""
    return card.model_copy(
        update={
            "frame": None if card.frame is None else card.frame.model_copy(update={"rows": []}),
            "issues": [],
            "issues_total": card.issues_total - (len(card.issues) - len(_uncapped(card))),
        }
    )


def _turns(parts: Sequence[Sequence[object]], count: int | None, room: int) -> tuple[list[int], int]:
    """How many of each part's first entries fit in `room` bytes, their commas included, `count` of them in all, given
    one in turn (the module's docstring); and the bytes they take. A part whose next entry does not fit gets no more:
    the room only shrinks."""
    kept = [0] * len(parts)
    used = 0
    waiting = [i for i, part in enumerate(parts) if part]
    while waiting:
        still: list[int] = []
        for i in waiting:
            size = _size(parts[i][kept[i]]) + 1
            if used + size > room or sum(kept) == count:
                continue
            used += size
            kept[i] += 1
            if kept[i] < len(parts[i]):
                still.append(i)
        waiting = still
    return kept, used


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
