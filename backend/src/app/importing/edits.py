"""What `import.drafts.update` and `import.add_blank` ask, checked at the edge, and the change an update makes to each
line (A-import B.2; S1516, S1517 and S1526, I6 parts P2, P3 and P6). Pure: the operation (`app.importing.operations`)
reads the import and stages the edits; how an edit applies to a draft is the core's
(`app.importing.core.session.fold_draft`).

- **`edits`**: one change per line, each line named once. **`scope`**: one change for `all` lines or for `draft_ids`,
  but the `excluded`.
- **A change** sets the category (`account`), payee, narration, flag, `tags` and `links` (the whole set); an edit of one
  line can add and remove tags and links by name instead. `clear: ["account"]` takes the category away. A field given as
  null is not given, so a caller that fills unused fields with null empties nothing.
- **`decide`**: one line kept, left out or put back to undecided (the owner, 2026-12-28: "Every flagged line is decided
  by you one by one"; of AI apps, 2026-12-29: "yes one line at a time"). It names one line, and neither `edits` nor
  `scope` has a field for a decision, so no call decides two.
- **A line by hand** (S1526) also takes its date and its own posting's account (`anchor_account`, as `account` is the
  category), amount and currency, each of which `clear` takes away again, and `remove`. They are fields of one line's
  edit only, never of a scope; for a statement's line the operation refuses them (`DRAFT_FIELD_READ_ONLY`).
- **`postings`** (S1526) changes, removes and adds the postings beside the line's own, which has no number here (0, the
  first), so nothing can name it. Each is named once, by its place at `expected_revision`. An added one is as stated: a
  part left out stays empty.
- **`AddBlank`** has no amount, and nothing in it is filled in here.
- **An amount** is a plain number of at most 64 digits, kept as written.
- **Bounds** (INV-10): the API's request guard and an account's `MAX_ACCOUNT` characters; a scope's text times its lines
  is bounded by the operation before any edit is made.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Any, Final, Literal, Self, override

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, StrictInt, field_validator, model_validator

from app.domain.money import plain
from app.ops.fields import AmountInput, CivilDateInput, RequestId, SessionId

__all__ = [
    "MAX_ACCOUNT",
    "AddBlank",
    "Change",
    "Decide",
    "DraftEdit",
    "DraftScope",
    "DraftSet",
    "LinePostingEdit",
    "LineSet",
    "NameEdit",
    "PostingFields",
    "Text",
    "UpdateDrafts",
    "change_of",
    "stated_postings",
]

MAX_ACCOUNT: Final = 1024


def _utf8(text: str) -> str:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate, which JSON's escape can carry and no answer can be written with
        msg = "a text UTF-8 cannot write (a lone surrogate)"
        raise ValueError(msg) from None
    return text


def _once(names: list[str]) -> list[str]:
    if len(set(names)) != len(names):
        msg = "each is given once"
        raise ValueError(msg)
    return names


Text = Annotated[str, AfterValidator(_utf8)]
Name = Annotated[str, Field(min_length=1), AfterValidator(_utf8)]
Names = Annotated[list[Name], AfterValidator(_once)]
DraftIds = Annotated[list[SessionId], Field(min_length=1), AfterValidator(_once)]
Account = Annotated[str, Field(min_length=1, max_length=MAX_ACCOUNT), AfterValidator(_utf8)]
Currency = Annotated[str, Field(min_length=1, max_length=24), AfterValidator(_utf8)]
Clear = Annotated[
    list[Literal["account"]],
    Field(min_length=1, max_length=1, description="Take the category away: the line needs one again."),
]
ClearLine = Annotated[
    list[Literal["account", "date", "amount", "anchor_account", "currency"]],
    Field(min_length=1, description="Take these away: account is the category; the others of a line added by hand."),
    AfterValidator(_once),
]
_OWN: Final = (("date", "date"), ("anchor_account", "account"), ("amount", "amount"), ("currency", "currency"))
"""A line by hand's own fields as the input names them, and as the draft does."""


def _written(fields: dict[str, Any]) -> dict[str, Any]:
    """`fields` with an amount as it is kept: as written, but for zeros in front."""
    amount: str | None = fields.get("amount")
    return fields if amount is None else {**fields, "amount": plain(Decimal(amount))}  # exact: `AmountInput`'s text


class DraftSet(BaseModel, frozen=True, extra="forbid"):
    """The fields to set; one left out or null stays as it is."""

    account: Account | None = Field(default=None, description="The category: an account your ledger has.")
    payee: Text | None = None
    narration: Text | None = None
    flag: Literal["*", "!"] | None = None
    tags: Names | None = Field(default=None, description="The line's whole set of tags.")
    links: Names | None = Field(default=None, description="The line's whole set of links.")

    def given(self) -> dict[str, Any]:
        return self.model_dump(exclude_none=True)


class LineSet(DraftSet, frozen=True, extra="forbid"):
    """As `DraftSet`, and a line by hand's own date, account, amount and currency."""

    date: CivilDateInput | None = Field(default=None, description="Of a line added by hand only: YYYY-MM-DD.")
    anchor_account: Account | None = Field(
        default=None,
        description="Of a line added by hand only: its own Assets or Liabilities account, not its category.",
    )
    amount: AmountInput | None = Field(
        default=None,
        description=(
            "Of a line added by hand only: a plain number, such as -12.50. A minus is money out of its account. No "
            "other posting follows it: give theirs in postings."
        ),
    )
    currency: Currency | None = Field(default=None, description="Of a line added by hand only, such as EUR.")


class PostingFields(BaseModel, frozen=True, extra="forbid"):
    """A posting beside the line's own; a part left out or null is not stated."""

    account: Account | None = Field(default=None, description="An account your ledger has.")
    amount: AmountInput | None = Field(
        default=None, description="A plain number, such as 12.50 or -12.50. It is never worked out from the others."
    )
    currency: Currency | None = Field(default=None, description="Such as EUR. It is never taken from the line.")


class LinePostingEdit(BaseModel, frozen=True, extra="forbid"):
    """One posting changed (`index`, with `set` or `clear`), removed (`remove`) or added (`add`)."""

    index: StrictInt | None = Field(
        default=None,
        ge=1,
        description=(
            "The posting to change: its place in `other` as you last read it, from 1. The line's own posting is not in "
            "`other` and cannot be named."
        ),
    )
    set: PostingFields | None = None
    clear: (
        Annotated[list[Literal["account", "amount", "currency"]], Field(min_length=1), AfterValidator(_once)] | None
    ) = Field(default=None, description="Parts to take away.")
    remove: StrictInt | None = Field(default=None, ge=1, description="The posting to remove, by its place as `index`.")
    add: PostingFields | None = Field(default=None, description="A posting to add.")
    at: StrictInt | None = Field(
        default=None, ge=1, description="With add: before the posting at this place, as `index`. Else it goes last."
    )

    @model_validator(mode="after")
    def _one_change(self) -> Self:
        changes = self.set is not None or self.clear is not None
        if sum((self.index is not None, self.remove is not None, self.add is not None)) != 1:
            msg = "give index, remove or add, one of them"
            raise ValueError(msg)
        if changes != (self.index is not None) or (self.at is not None and self.add is None):
            msg = "set and clear go with index, and at with add"
            raise ValueError(msg)
        if self.index is not None and not self.fields():
            msg = "change at least one part of the posting"
            raise ValueError(msg)
        if self.set is not None and set(self.clear or ()) & self.set.model_dump(exclude_none=True).keys():
            msg = "a part is set or cleared, not both"
            raise ValueError(msg)
        return self

    def fields(self) -> dict[str, Any]:
        """The parts it states of the posting it changes or adds; null: taken away, or not stated."""
        if self.add is not None:
            return _written(self.add.model_dump())
        given = {} if self.set is None else self.set.model_dump(exclude_none=True)
        return _written({**given, **dict.fromkeys(self.clear or ())})

    def ops(self) -> dict[str, Any]:
        """As `core.session.postings_after` applies it."""
        if self.remove is not None:
            return {"remove": self.remove}
        if self.add is not None:
            return {"add": self.fields()} if self.at is None else {"add": self.fields(), "at": self.at}
        return {"index": self.index, "set": self.fields()}


class NameEdit(BaseModel, frozen=True, extra="forbid"):
    add: Names = Field(default_factory=list[str])
    remove: Names = Field(default_factory=list[str])

    @model_validator(mode="after")
    def _a_change(self) -> Self:
        if not (self.add or self.remove):
            msg = "add or remove at least one name"
            raise ValueError(msg)
        if set(self.add) & set(self.remove):
            msg = "a name is either added or removed"
            raise ValueError(msg)
        return self


class _Fields(BaseModel, frozen=True, extra="forbid"):
    set: DraftSet | None = None
    clear: Sequence[str] | None = None

    def ops(self) -> dict[str, Any]:
        """The change as `fold_draft` applies it: `set` the plain fields, `account` the category (null: none)."""
        fields = {} if self.set is None else self.set.given()
        out: dict[str, Any] = {}
        if "account" in (self.clear or ()):
            out["account"] = None
        if "account" in fields:
            out["account"] = fields.pop("account")
        if fields:
            out["set"] = fields
        return out

    @model_validator(mode="after")
    def _a_change(self) -> Self:
        if self.set is not None and set(self.clear or ()) & self.set.given().keys():
            msg = "a field is set or cleared, not both"
            raise ValueError(msg)
        if not self.ops():
            msg = "change at least one field"
            raise ValueError(msg)
        return self


def _true(value: object) -> object:
    """`true` itself: `Literal[True]` also takes what equals it, and 1 is how a posting is named (S1526, W-1), or a
    change of every line (BL-1573)."""
    if value is not True:
        msg = "true, or not given"
        raise ValueError(msg)
    return value


class DraftEdit(_Fields, frozen=True, extra="forbid"):
    """One line's change."""

    draft_id: SessionId
    set: LineSet | None = None
    clear: ClearLine | None = None
    tags: NameEdit | None = Field(default=None, description="Tags to add and to remove, the others kept.")
    links: NameEdit | None = Field(default=None, description="Links to add and to remove, the others kept.")
    postings: Annotated[list[LinePostingEdit], Field(min_length=1)] | None = Field(
        default=None,
        description=(
            "Split the line over several postings, or put it together again. No amount is worked out for you: state "
            "each one. Not with a category in set or clear."
        ),
    )
    remove: Annotated[Literal[True], BeforeValidator(_true)] | None = Field(
        default=None,
        description="Remove a line added by hand, for good. A statement's line is left out instead (decide).",
    )

    def read_only(self) -> str | None:
        """The first field it gives that a statement's line never takes, as the caller names it."""
        given = {*({} if self.set is None else self.set.given()), *(self.clear or ())}
        return next((name for name, _of in _OWN if name in given), "remove" if self.remove else None)

    @override
    def ops(self) -> dict[str, Any]:
        out = super().ops()
        fields = out.get("set", {})
        own = {of: fields.pop(name) for name, of in _OWN if name in fields}
        own.update({of: None for name, of in _OWN if name in (self.clear or ())})
        if own:
            out["own"] = _written(own)
        if not fields:
            out.pop("set", None)
        if self.postings is not None:
            out["postings"] = [p.ops() for p in self.postings]
        if self.remove:
            out["remove"] = True
        for name, edit in (("tags", self.tags), ("links", self.links)):
            if edit is not None:
                out[name] = {"add": edit.add, "remove": edit.remove}
        return out

    @model_validator(mode="after")
    def _one_way(self) -> Self:
        for name in ("tags", "links"):
            if self.set is not None and getattr(self.set, name) is not None and getattr(self, name) is not None:
                msg = f"{name} are set whole, or added and removed, not both"
                raise ValueError(msg)
        ops = self.ops()
        if "postings" in ops and "account" in ops:
            msg = "the category is given by set or clear, or with postings, not both"
            raise ValueError(msg)
        named = [place for p in self.postings or () for place in (p.index, p.remove) if place is not None]
        if len(set(named)) != len(named):
            msg = "each posting is named once"
            raise ValueError(msg)
        if self.remove and len(ops) > 1:
            msg = "a line is removed or changed, not both"
            raise ValueError(msg)
        return self


class DraftScope(_Fields, frozen=True, extra="forbid"):
    """One change for many lines: every line (`all`) or the lines named, but the excluded."""

    clear: Clear | None = None
    all: Annotated[Literal[True], BeforeValidator(_true)] | None = Field(
        default=None, description="Every line of the import, those with a category already included."
    )
    draft_ids: DraftIds | None = None
    excluded: DraftIds | None = Field(default=None, description="Lines to leave as they are.")

    @model_validator(mode="after")
    def _one_scope(self) -> Self:
        if (self.all is None) == (self.draft_ids is None):
            msg = "give all or draft_ids, one of them"
            raise ValueError(msg)
        return self


class Decide(BaseModel, frozen=True, extra="forbid"):
    """One line's decision."""

    draft_id: SessionId
    decision: Literal["keep", "leave_out", "undecided"] = Field(
        description=(
            "keep: save the line though your ledger or another file may have it; leave_out: do not save it; "
            "undecided: take the decision back."
        )
    )


class UpdateDrafts(BaseModel, frozen=True, extra="forbid"):
    request_id: RequestId
    session_id: SessionId
    expected_revision: StrictInt = Field(
        ge=1, le=10**15, description="The import's session_revision as you last read it. Another one changes nothing."
    )
    edits: list[DraftEdit] | None = Field(
        default=None, min_length=1, description="A change per line, each line once. Give edits, scope or decide."
    )
    scope: DraftScope | None = Field(
        default=None, description="The same change for many lines, whatever their number. Give edits, scope or decide."
    )
    decide: Decide | None = Field(
        default=None,
        description=(
            "Keep one line, leave it out, or take that back. One line per call: ask the user about each flagged line "
            "first. Give edits, scope or decide."
        ),
    )

    @field_validator("edits")
    @classmethod
    def _each_line_once(cls, edits: list[DraftEdit] | None) -> list[DraftEdit] | None:
        _once([e.draft_id for e in edits or ()])
        return edits

    @model_validator(mode="after")
    def _one_way(self) -> Self:
        if sum(x is not None for x in (self.edits, self.scope, self.decide)) != 1:
            msg = "give edits, scope or decide, one of them"
            raise ValueError(msg)
        return self


@dataclass(frozen=True, slots=True)
class Change:
    """A call's change: the ops of each line named (`by_line`) or of every line (`every`), but the `excluded`."""

    by_line: Mapping[str, dict[str, Any]]
    every: dict[str, Any] | None
    excluded: frozenset[str]

    def of(self, draft_id: str) -> dict[str, Any] | None:
        """The ops for a line, or None when the call does not reach it."""
        if draft_id in self.excluded:
            return None
        return self.every if self.every is not None else self.by_line.get(draft_id)

    def named(self) -> tuple[str, ...]:
        """Every line the call names, the excluded too, in its order."""
        return tuple(dict.fromkeys((*self.by_line, *sorted(self.excluded))))

    def accounts(self) -> tuple[str, ...]:
        """The accounts it gives the postings beside the lines' own, each once, in its order."""
        ops = [self.every] if self.every is not None else self.by_line.values()
        given = (a for o in ops for a in (o.get("account"), *(p.get("account") for p in stated_postings(o))))
        return tuple(dict.fromkeys(a for a in given if a is not None))


def stated_postings(ops: Mapping[str, Any]) -> list[dict[str, Any]]:
    """What a line's change states of the postings it changes and adds."""
    return [p.get("set") or p.get("add") or {} for p in ops.get("postings") or ()]


def change_of(inp: UpdateDrafts, by: Mapping[str, Any]) -> Change:
    """The call's change; `by`, the caller as the store writes one, is kept with a decision."""
    if inp.decide is not None:
        ops = {"decide": {"decision": inp.decide.decision, "by": dict(by)}}
        return Change({inp.decide.draft_id: ops}, None, frozenset())
    if inp.scope is None:
        return Change({e.draft_id: e.ops() for e in inp.edits or ()}, None, frozenset())
    ops = inp.scope.ops()
    excluded = frozenset(inp.scope.excluded or ())
    if inp.scope.draft_ids is None:
        return Change({}, ops, excluded)
    return Change(dict.fromkeys(inp.scope.draft_ids, ops), None, excluded)


class AddBlank(BaseModel, frozen=True, extra="forbid"):
    request_id: RequestId
    session_id: SessionId | None = Field(
        default=None, description="Your open import to add the line to; leave it out to start a new import."
    )
    expected_revision: StrictInt | None = Field(
        default=None,
        ge=1,
        le=10**15,
        description="With session_id: the import's session_revision as you last read it. Another one adds nothing.",
    )
    anchor_account: Account | None = Field(
        default=None, description="The line's own Assets or Liabilities account, not its category."
    )
    date: CivilDateInput | None = Field(default=None, description="YYYY-MM-DD. Left out, the line has none yet.")
    currency: Currency | None = Field(
        default=None,
        description="Such as EUR. Needed with an account whose open does not list exactly one currency.",
    )

    @model_validator(mode="after")
    def _one_place(self) -> Self:
        if (self.session_id is None) != (self.expected_revision is None):
            msg = "give session_id and expected_revision together"
            raise ValueError(msg)
        return self
