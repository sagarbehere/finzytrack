"""A `ledger` step's figures in a run (B-core B.4; S2522, BC12a): its spec with the run's values in place, read again,
as what `app.measures.ledger` is asked, and what that finds wrong as an issue at its place in the recipe.

The dates it does not write are the run's today (`as_of`) and `as_of` (`to`); with no `from` a flow counts from the
start. A day no calendar has, and a name the ledger has no account of, is an error, never a figure."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import cast, get_args

from app.domain.dates import is_date
from app.measures.facts import BOUNDS, Bound, MetaIs, Where
from app.measures.holdings import Market
from app.measures.ledger import MEASURES, Ask, BadAsk, Dimension, MeasuredRows, measured
from app.measures.periods import Every
from app.mirror.listing import MeasuredAccounts
from app.mirror.reader import Reader
from app.recipes.catalog.ledger import Accounts, Dates, LedgerSpec, Meta, meta_keys
from app.recipes.core.issues import Code, Issue, Parts, issue
from app.recipes.core.params import Resolved
from app.recipes.usecases.arguments import ledger_spec

__all__ = ["figures"]


def figures(
    step: Mapping[str, object],
    place: Parts,
    values: Mapping[str, Resolved],
    period: tuple[str, str] | None,
    accounts: MeasuredAccounts,
    reader: Reader,
    operating: Sequence[str],
    today: date,
    limit: int,
    tick: Callable[[], None],
    add: Callable[[Issue], None],
    market: Market | None = None,
) -> MeasuredRows | None:
    """The rows of the step at `place`, or None after an issue."""
    spec = ledger_spec(step, place, values, period, add)
    if spec is None:
        return None
    at = (*place, "ledger")
    dates: dict[str, date | None] = {}
    for key, text in (("as_of", spec.as_of), ("from", spec.from_), ("to", spec.to)):
        if text is not None and not is_date(text):
            add(issue(Code.BAD_ARG, (*at, key), rule="the calendar has no such day"))
            return None
        dates[key] = None if text is None else date.fromisoformat(text)
    metas: dict[str, tuple[MetaIs, ...]] = {}
    for holder, part in (("accounts", spec.accounts), ("where", spec.where)):
        try:
            metas[holder] = _conditions(None if part is None else part.meta)
        except _NoDay as bad:
            add(issue(Code.BAD_ARG, (*at, holder, "meta", *bad.at), rule="the calendar has no such day"))
            return None
    try:
        return measured(_ask(spec, dates, metas, today), accounts, reader, operating, today, limit, tick, market)
    except BadAsk as bad:
        where = (*at, *_place(bad))
        if bad.unknown is None:
            add(issue(Code.BAD_ARG, where, rule=bad.why))
        else:
            add(issue(Code.UNKNOWN_REF, where, name=bad.unknown, what="account of the ledger"))
        return None


def _place(bad: BadAsk) -> Parts:
    """Where in the spec the part of the `Ask` that is wrong stands."""
    if bad.at is not None:
        return "accounts", bad.key, bad.at
    return ("from" if bad.key == "start" else bad.key,)


class _NoDay(Exception):
    def __init__(self, *at: str) -> None:
        super().__init__(*at)
        self.at = at


def _conditions(meta: Meta | None) -> tuple[MetaIs, ...]:
    out: list[MetaIs] = []
    for key, asked in (meta or {}).items():
        if not isinstance(asked, Dates):
            out.append(MetaIs(key, values=tuple(asked) if isinstance(asked, list) else (asked,)))
            continue
        days: list[tuple[Bound, date | None]] = []
        for bound in BOUNDS:
            text: str | None = getattr(asked, bound)
            if text is not None and text != "as_of" and not is_date(text):
                raise _NoDay(key, bound)
            if text is not None:
                days.append((bound, None if text == "as_of" else date.fromisoformat(text)))
        out.append(MetaIs(key, days=tuple(days)))
    return tuple(out)


def _ask(
    spec: LedgerSpec, dates: Mapping[str, date | None], metas: Mapping[str, tuple[MetaIs, ...]], today: date
) -> Ask:
    accounts = spec.accounts or Accounts()
    where = spec.where
    as_of = dates["as_of"] or today
    by = spec.by or []
    return Ask(
        measures=tuple(one for name in spec.measures for one in MEASURES if one == name),
        as_of=as_of,
        end=dates["to"] or as_of,
        start=dates["from"],
        by=tuple(one for one in get_args(Dimension.__value__) if one in by),
        keys=tuple(meta_keys(by)),
        level=cast("int | None", spec.account_level),
        every=cast("Every | None", spec.every),
        kinds=None if accounts.kind is None else tuple(accounts.kind),
        under=None if accounts.under is None else tuple(accounts.under),
        not_under=tuple(accounts.not_under or ()),
        self_only=accounts.self_only is True,
        include_closed=accounts.include_closed is not False,
        account_meta=metas["accounts"],
        where=None
        if where is None
        else Where(where.payee_contains, where.narration_contains, where.tag, where.link, metas["where"]),
        exclude=spec.future == "exclude",
        negate=spec.sign == "negated",
        keep_zeros=spec.zeros == "keep",
    )
