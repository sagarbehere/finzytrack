"""What `import.drafts.update` asks, checked at the edge, and the change it makes to each line (A-import B.2; S1516, I6
part P2). Pure: the operation (`app.importing.operations`) reads the import and stages the edits; how an edit applies to
a draft is the core's (`app.importing.core.session.fold_draft`).

- **`edits`**: one change per line, each line named once. **`scope`**: one change for `all` lines or for `draft_ids`,
  but the `excluded`.
- **A change** sets the category (`account`), payee, narration, flag, `tags` and `links` (the whole set); an edit of one
  line can add and remove tags and links by name instead. `clear: ["account"]` takes the category away. A field given as
  null is not given, so a caller that fills unused fields with null empties nothing.
- **What has no field cannot be asked**: a statement line's date, amount, currency and account, and a decision.
- **Bounds** (INV-10): the API's request guard and an account's `MAX_ACCOUNT` characters; a scope's text times its lines
  is bounded by the operation before any edit is made.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Final, Literal, Self, override

from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

from app.ops.fields import RequestId, SessionId

__all__ = ["MAX_ACCOUNT", "Change", "DraftEdit", "DraftScope", "DraftSet", "NameEdit", "UpdateDrafts", "change_of"]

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
Clear = Annotated[
    list[Literal["account"]],
    Field(min_length=1, max_length=1, description="Take the category away: the line needs one again."),
]


class DraftSet(BaseModel, frozen=True, extra="forbid"):
    """The fields to set; one left out or null stays as it is."""

    account: Annotated[str, Field(min_length=1, max_length=MAX_ACCOUNT), AfterValidator(_utf8)] | None = Field(
        default=None, description="The category: an account your ledger has."
    )
    payee: Text | None = None
    narration: Text | None = None
    flag: Literal["*", "!"] | None = None
    tags: Names | None = Field(default=None, description="The line's whole set of tags.")
    links: Names | None = Field(default=None, description="The line's whole set of links.")

    def given(self) -> dict[str, Any]:
        return self.model_dump(exclude_none=True)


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
    clear: Clear | None = None

    def ops(self) -> dict[str, Any]:
        """The change as `fold_draft` applies it: `set` the plain fields, `account` the category (null: none)."""
        fields = {} if self.set is None else self.set.given()
        out: dict[str, Any] = {}
        if self.clear is not None:
            out["account"] = None
        if "account" in fields:
            out["account"] = fields.pop("account")
        if fields:
            out["set"] = fields
        return out

    @model_validator(mode="after")
    def _a_change(self) -> Self:
        if self.clear is not None and self.set is not None and self.set.account is not None:
            msg = "the category is set or cleared, not both"
            raise ValueError(msg)
        if not self.ops():
            msg = "change at least one field"
            raise ValueError(msg)
        return self


class DraftEdit(_Fields, frozen=True, extra="forbid"):
    """One line's change."""

    draft_id: SessionId
    tags: NameEdit | None = Field(default=None, description="Tags to add and to remove, the others kept.")
    links: NameEdit | None = Field(default=None, description="Links to add and to remove, the others kept.")

    @override
    def ops(self) -> dict[str, Any]:
        out = super().ops()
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
        return self


class DraftScope(_Fields, frozen=True, extra="forbid"):
    """One change for many lines: every line (`all`) or the lines named, but the excluded."""

    all: Literal[True] | None = Field(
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


class UpdateDrafts(BaseModel, frozen=True, extra="forbid"):
    request_id: RequestId
    session_id: SessionId
    expected_revision: int = Field(
        ge=1, le=10**15, description="The import's session_revision as you last read it. Another one changes nothing."
    )
    edits: list[DraftEdit] | None = Field(
        default=None, min_length=1, description="A change per line, each line once. Give edits or scope."
    )
    scope: DraftScope | None = Field(
        default=None, description="The same change for many lines, whatever their number. Give edits or scope."
    )

    @field_validator("edits")
    @classmethod
    def _each_line_once(cls, edits: list[DraftEdit] | None) -> list[DraftEdit] | None:
        _once([e.draft_id for e in edits or ()])
        return edits

    @model_validator(mode="after")
    def _one_way(self) -> Self:
        if (self.edits is None) == (self.scope is None):
            msg = "give edits or scope, one of them"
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
        """The categories it sets, each once, in its order."""
        ops = [self.every] if self.every is not None else self.by_line.values()
        return tuple(dict.fromkeys(a for o in ops if (a := o.get("account")) is not None))


def change_of(inp: UpdateDrafts) -> Change:
    if inp.scope is None:
        return Change({e.draft_id: e.ops() for e in inp.edits or ()}, None, frozenset())
    ops = inp.scope.ops()
    excluded = frozenset(inp.scope.excluded or ())
    if inp.scope.draft_ids is None:
        return Change({}, ops, excluded)
    return Change(dict.fromkeys(inp.scope.draft_ids, ops), None, excluded)
