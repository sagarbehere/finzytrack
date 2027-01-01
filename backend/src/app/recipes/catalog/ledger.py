"""A `ledger` step's spec, as a closed model (B-core B.4; S2522, BC12a).

Strict and closed as the functions' arguments are (`app.recipes.catalog.args`, whose rules for `{{…}}` tokens hold
here), so stage 4 locates an unknown key, a missing one and a wrong value. The names of `measure` and `by` are the
catalog's (its `measures` and `dimensions`), judged there with a near-miss (`app.recipes.usecases.stage4`), and take no
token. What the keys say together is judged here, on what is written: two dates that differ only in their tokens are
judged again by the run, which reads the filled spec with this model.

**Metadata** (S2533, BC12e): a key is one Beancount can read (`meta_key`), never one of its own (`filename`, `lineno`).
A key the vocabulary knows as a date takes days alone, and only such a key takes `after` and its like
(`app.domain.account_keys.read_as`): a day is never read off how a value looks.

A key a later slice builds is `Later`: the checker lets it stand and the run refuses it by name
(`app.recipes.core.plan.NOT_BUILT`), so none is ever passed over."""

from __future__ import annotations

import re
from typing import Annotated, Any, Final, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    Discriminator,
    Field,
    JsonValue,
    StringConstraints,
    Tag,
    ValidationInfo,
    field_validator,
    model_validator,
)

from app.domain.account_keys import read_as
from app.domain.accounts import AccountKind
from app.domain.dates import is_date
from app.recipes.catalog.args import Built, Date, Fields, Text, Tok
from app.recipes.core.limits import MAX_ENTRIES
from app.recipes.core.tokens import TOKEN

__all__ = ["LATER", "Accounts", "Dates", "LedgerSpec", "Where", "meta_keys"]

LATER: Final = "Does not work yet in this version: a run refuses it (`NOT_BUILT_YET`), whatever its value."
"""What the catalog says of such a key (`contracts/dashboard-catalog.json`), and how it is told from the others."""
HELD: Final = ("balance", "value", "cost", "unrealized_gain")
"""The measures of a day, which the rules between the keys take alike."""
Later = Annotated[JsonValue, Field(description=LATER)]


META: Final = "meta."
MAX_META: Final = 20
"""The metadata keys of one place: each is looked for in every posting read."""
MAX_TEXT: Final = 500
"""The characters of a text to look for, as on the Transactions page."""
MAX_KEY: Final = 200
_KEY: Final = re.compile(r"[a-z][a-zA-Z0-9_-]+")
"""Beancount's lexer's metadata key: two characters or more."""


def meta_key(key: str) -> str:
    """`key`, refused when no ledger can have it or when it is Beancount's own (a file's place on this computer)."""
    if len(key) > MAX_KEY:
        msg = f"a metadata key has at most {MAX_KEY} characters here"
        raise ValueError(msg)
    if _KEY.fullmatch(key) is None:
        msg = "a metadata key starts with a-z, then has a-z, A-Z, 0-9, - or _, two characters at least"
        raise ValueError(msg)
    if key in ("filename", "lineno"):
        msg = "filename and lineno are Beancount's own, never what the ledger says"
        raise ValueError(msg)
    return key


def meta_keys(by: list[str]) -> list[str]:
    """The keys of the `meta.<key>` names of `by`."""
    return [name.removeprefix(META) for name in by if name.startswith(META)]


class Dates(BaseModel, extra="forbid", strict=True, frozen=True):
    """The days a date key's value may be: those that meet every line given; "as_of" is the step's own `as_of`."""

    after: Date | Literal["as_of"] | None = None
    on_or_after: Date | Literal["as_of"] | None = None
    before: Date | Literal["as_of"] | None = None
    on_or_before: Date | Literal["as_of"] | None = None

    @model_validator(mode="after")
    def _says_one(self) -> Self:
        if not self.model_dump(exclude_none=True):
            msg = 'it needs "after", "on_or_after", "before" or "on_or_before"'
            raise ValueError(msg)
        return self


def _form(value: Any) -> str:
    return "several" if isinstance(value, list) else "days" if isinstance(value, dict | Dates) else "one"


type Said = Annotated[str | bool, Field(description="A text as the ledger has it, or true or false for a yes or no.")]
type Condition = Annotated[
    Annotated[Said, Tag("one")]
    | Annotated[list[Said], Field(min_length=1, max_length=MAX_ENTRIES), Tag("several")]
    | Annotated[Dates, Tag("days")],
    Discriminator(_form),
]


def _fits(meta: dict[str, Condition]) -> dict[str, Condition]:
    for key, asked in meta.items():
        dated = read_as(key)[1] == "date"
        if isinstance(asked, Dates):
            if not dated:
                msg = f'"{key[:40]}" is no date key of metadata.vocabulary, so it has no days to compare'
                raise ValueError(msg)
            continue
        for one in asked if isinstance(asked, list) else [asked]:
            if dated and not (isinstance(one, str) and (is_date(one) or TOKEN.search(one))):
                msg = f'"{key[:40]}" holds a date, written YYYY-MM-DD'
                raise ValueError(msg)
    return meta


Meta = Annotated[
    dict[Annotated[str, AfterValidator(meta_key)], Condition],
    Field(min_length=1, max_length=MAX_META),
    AfterValidator(_fits),
]


def _no_nul(text: str) -> str:
    if "\0" in text:
        msg = "a text to look for has no NUL character, which would end it there"
        raise ValueError(msg)
    return text


Sought = Annotated[str, StringConstraints(min_length=1, max_length=MAX_TEXT), AfterValidator(_no_nul)]


class Where(BaseModel, extra="forbid", strict=True, frozen=True):
    """Which postings a flow counts: those that meet every key given. `payee_contains` and `narration_contains` find
    the text anywhere, capital or small a-z alike, and `tag` and `link` name one whole, without its # or ^, as on the
    Transactions page. `meta`: for each key a value, a list of them (any one), or for a date key days, `{"after":
    "as_of"}`; a posting says a key itself, else its transaction, else its account's `open`."""

    payee_contains: Sought | None = None
    narration_contains: Sought | None = None
    tag: Sought | None = None
    link: Sought | None = None
    meta: Meta | None = None

    @field_validator("tag", "link")
    @classmethod
    def _without_its_mark(cls, value: str | None) -> str | None:
        if value is not None and value[0] in "#^":
            msg = "a tag is written without its #, a link without its ^"
            raise ValueError(msg)
        return value


class Accounts(BaseModel, extra="forbid", strict=True, frozen=True):
    """Which accounts count: those that meet every key given. `kind`, one of these kinds; `under`, one of these accounts
    and all below it (`self_only`: these alone); `not_under`, none of these nor below them. `include_closed` (true
    unless given) decides only whether a closed account has a row of its own: in any other row its money counts.
    `meta`, as `where`'s, by what each account's own `open` says, never one above it."""

    kind: Annotated[list[AccountKind | Built], Field(min_length=1, max_length=MAX_ENTRIES)] | None = None
    under: Annotated[list[Text], Field(min_length=1, max_length=MAX_ENTRIES)] | None = None
    not_under: Fields | None = None
    self_only: bool | Tok | None = None
    include_closed: bool | Tok | None = None
    meta: Meta | None = None

    @model_validator(mode="after")
    def _names_what_is_alone(self) -> Self:
        if self.self_only and self.under is None:
            msg = '"self_only" counts the accounts of "under" alone, so it needs "under"'
            raise ValueError(msg)
        return self


class LedgerSpec(BaseModel, extra="forbid", strict=True, frozen=True):
    """Finzytrack's own figures by dimension, one row for each currency at least. `measure`: a name of the "measures"
    section, or a list of them; `by`: names of the "dimensions" section. `as_of` (today unless given) is a balance's
    day, and that of "value", "cost" and "unrealized_gain", which take all that a balance takes and are never beside
    "flow" (make two steps, on two cards) nor with `zeros` "keep"; `from` and `to`
    (`as_of` unless given) a flow's first and last. `every` makes a series: a flow of each period,
    a balance at each one's end. `account_level`, with `by` "account": each posting counts in its account's ancestor at
    that depth, 1 being the accounts right below a root. `sign` "negated" turns every amount of the step. `future`
    "exclude" leaves out what is dated after today. `zeros` "keep" gives a row also where the figure is zero, and with
    `every` one in every period. `where` picks a flow's postings. By "payee", "tag" or "meta.<key>" what does not say
    has a row with an empty cell; a posting counts whole under each of its tags, so those rows are never added, and
    with `where` `tag` the other tags of the postings it takes have rows too. A balance goes by no payee or tag, and by
    the metadata of each account's own `open`."""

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
    where: Where | None = None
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

    @field_validator("measure")
    @classmethod
    def _of_one_time(cls, value: str | list[str]) -> str | list[str]:
        """The owner, 2027-01-01: "B" (S2532): on one line the two gave figures of 0 that were none."""
        held = next((one for one in HELD[1:] if one in value), None)
        if "flow" in value and held is not None:
            both = f'"flow" is over time, "{held}" on a day'  # an issue repeats at most 120 characters of this
            msg = f'{both}: make two steps and two cards, "Moved this year" and "What I hold"'
            raise ValueError(msg)
        return value

    @field_validator("zeros")
    @classmethod
    def _zeros_of_what_adds_up(cls, value: str | None, info: ValidationInfo) -> str | None:
        """The owner, 2027-01-01: "A" (S2532): an emptied account's 0, added to an amount not known, read as a loss."""
        held = next((one for one in HELD[1:] if one in info.data.get("measure", ())), None)
        if value == "keep" and held is not None:
            only = 'a step of only "balance" or "flow" can keep its zeros'
            msg = f'leave it out beside "{held}": it makes totals wrong; {only}'
            raise ValueError(msg)
        return value

    @field_validator("by")
    @classmethod
    def _names_keys(cls, value: list[str] | None) -> list[str] | None:
        if "meta" in (value or []):
            msg = 'a metadata dimension names its key: "meta.<key>", such as "meta.maturity-date"'
            raise ValueError(msg)
        keys = [name for name in meta_keys(value or []) if name]  # a "meta." alone is no dimension: stage 4 says so
        if len([meta_key(key) for key in keys]) > MAX_META:
            msg = f"it names at most {MAX_META} metadata keys"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _holds_together(self) -> Self:
        if (why := self._apart()) is not None:
            held = next((one for one in HELD if one in self.measures), "balance")
            raise ValueError(why if held == "balance" else why.replace("a balance", f'"{held}"'))
        return self

    def _apart(self) -> str | None:
        by, measures = self.by or [], {"balance" if one in HELD else one for one in self.measures}
        if "period" in by and self.every is None:
            return '"by": ["period"] needs "every", which says how long a period is'
        if self.account_level is not None and "account" not in by:
            return '"account_level" needs "by": ["account"]'
        if "balance" in measures:
            if "payee" in by or "tag" in by or self.where is not None:
                return '"payee", "tag" and "where" are of a "flow"; a balance is what an account holds on a day'
            if "flow" in measures and meta_keys(by):
                return "a balance goes by its account's metadata, a flow by each posting's: one measure a step"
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
