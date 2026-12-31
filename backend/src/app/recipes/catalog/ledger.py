"""A `ledger` step's spec, as a closed model (B-core B.4; S2522, BC12a).

Strict and closed as the functions' arguments are (`app.recipes.catalog.args`, whose rules for `{{…}}` tokens hold
here), so stage 4 locates an unknown key, a missing one and a wrong value. The names of `measure` and `by` are the
catalog's (its `measures` and `dimensions`), judged there with a near-miss (`app.recipes.usecases.stage4`), and take no
token. What the keys say together is judged here, on what is written: two dates that differ only in their tokens are
judged again by the run, which reads the filled spec with this model.

A key a later slice builds is `Later`: the checker lets it stand and the run refuses it by name
(`app.recipes.core.plan.NOT_BUILT`), so none is ever passed over."""

from __future__ import annotations

from typing import Annotated, Final, Literal, Self

from pydantic import BaseModel, Field, JsonValue, field_validator, model_validator

from app.domain.accounts import AccountKind
from app.recipes.catalog.args import Built, Date, Fields, Text, Tok
from app.recipes.core.limits import MAX_ENTRIES
from app.recipes.core.tokens import TOKEN

__all__ = ["LATER", "Accounts", "LedgerSpec"]

LATER: Final = "Does not work yet in this version: a run refuses it (`NOT_BUILT_YET`), whatever its value."
"""What the catalog says of such a key (`contracts/dashboard-catalog.json`), and how it is told from the others."""
Later = Annotated[JsonValue, Field(description=LATER)]


class Accounts(BaseModel, extra="forbid", strict=True, frozen=True):
    """Which accounts count: those that meet every key given. `kind`, one of these kinds; `under`, one of these accounts
    and all below it (`self_only`: these alone); `not_under`, none of these nor below them. `include_closed` (true
    unless given) decides only whether a closed account has a row of its own: in any other row its money counts."""

    kind: Annotated[list[AccountKind | Built], Field(min_length=1, max_length=MAX_ENTRIES)] | None = None
    under: Annotated[list[Text], Field(min_length=1, max_length=MAX_ENTRIES)] | None = None
    not_under: Fields | None = None
    self_only: bool | Tok | None = None
    include_closed: bool | Tok | None = None
    meta: Later = None

    @model_validator(mode="after")
    def _names_what_is_alone(self) -> Self:
        if self.self_only and self.under is None:
            msg = '"self_only" counts the accounts of "under" alone, so it needs "under"'
            raise ValueError(msg)
        return self


class LedgerSpec(BaseModel, extra="forbid", strict=True, frozen=True):
    """Finzytrack's own figures by dimension, one row for each currency at least. `measure`: a name of the "measures"
    section, or a list of them; `by`: names of the "dimensions" section. `as_of` (today unless given) is a balance's
    day; `from` and `to` (`as_of` unless given) a flow's first and last. `every` makes a series: a flow of each period,
    a balance at each one's end. `account_level`, with `by` "account": each posting counts in its account's ancestor at
    that depth, 1 being the accounts right below a root. `sign` "negated" turns every amount of the step. `future`
    "exclude" leaves out what is dated after today. `zeros` "keep" gives a row also where the figure is zero, and with
    `every` one in every period."""

    measure: Text | Annotated[list[Text], Field(min_length=1, max_length=MAX_ENTRIES)]
    by: Fields | None = None
    account_level: Annotated[int, Field(ge=1)] | Tok | None = None
    as_of: Date | None = None
    from_: Date | None = Field(default=None, alias="from")
    to: Date | None = None
    every: Literal["day", "week", "month", "quarter", "year"] | Built | None = None
    accounts: Accounts | None = None
    future: Literal["include", "exclude"] | Built | None = None
    sign: Literal["as_stored", "negated"] | Built | None = None
    zeros: Literal["omit", "keep"] | Built | None = None
    where: Later = None
    convert: Later = None
    tree: Later = None

    @property
    def measures(self) -> list[str]:
        return [self.measure] if isinstance(self.measure, str) else self.measure

    @field_validator("measure", "by")
    @classmethod
    def _each_once(cls, value: str | list[str] | None) -> str | list[str] | None:
        if isinstance(value, list) and len(set(value)) < len(value):
            msg = "it names one of them twice"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _holds_together(self) -> Self:
        if (why := self._apart()) is not None:
            raise ValueError(why)
        return self

    def _apart(self) -> str | None:
        by, measures = self.by or [], set(self.measures)
        if "period" in by and self.every is None:
            return '"by": ["period"] needs "every", which says how long a period is'
        if self.account_level is not None and "account" not in by:
            return '"account_level" needs "by": ["account"]'
        if measures == {"balance"}:
            if self.to is not None:
                return '"to" is a flow\'s last day; a balance is of the day "as_of"'
            if self.from_ is not None and self.every is None:
                return '"from" is a flow\'s first day, or a series\'; a balance is of the day "as_of"'
        if measures == {"balance", "flow"} and self.every is not None and self.to is not None:
            tokens = any(TOKEN.search(text) for text in (self.to, self.as_of or ""))
            if self.to != self.as_of and not (tokens and self.as_of is not None):
                return 'a series of both measures has one last day: give "to" and "as_of" the same one'
        return None
