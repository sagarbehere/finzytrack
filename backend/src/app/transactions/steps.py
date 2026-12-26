"""A Transactions draft's step (A-transactions B.2.3 "The model", B.2.2 "Staged and kept drafts"; TS8, S1012): what
the window or an agent stages with `transactions.drafts.stage` and what `transactions.propose_changes` (TS6) folds into
one `txn.batch` plan.

**A step** is a scope and one action, with the label the window shows ("Fill account · 12 txns") and whether it reached
rows off screen when it was made (B.1.10 fact 2):
- **The scope** names the rows: `targets`, each `{id, content_hash, key_digest}` (the content hash locates, the key
  digest is the entry as the caller read it, R2-T1), or `all` rows matching a filter (`TransactionFilters`), with the
  `excluded` targets and `at_step`, the ledger version and count the selection was made on (R2-T5). An `add` has no
  scope (it makes a new transaction); every other action has one.
- **The actions** this build knows, each the change TS6 folds: `set` a field (date, flag, payee (null: no payee),
  narration, tags, links), `append` text to the payee or narration, `tags` and `links` (add and remove names),
  `posting` (a written posting by its `source_index`: `set` its account, units, commodity, cost or price, `clear` the
  units, commodity, cost or price), `posting_add`, `posting_remove`, `replace_account` (from one account, or from any,
  to another), `meta` (set with its type, remove, rename the transaction's own metadata, or a posting's by its
  `source_index`), `delete`, `keep` (reverses a delete) and `add` (a new transaction as the engine's one builder takes
  it, `txn_build`). The shapes of costs, prices and metadata types follow the engine's grammar (`postings`,
  `txn_build`, `meta_values` docstrings), which is the authority: this model checks shape only.
- **Kinds added later** (`suggested`, TS35/TS36; `drop_mine` and `rebase`, TS20; `attach` and `detach`, TS29) and any
  change to a kind's shape are written in the draft family's next line format (`app.transactions.drafts.FORMAT`), so
  this build refuses such a line as newer, never as damaged (shared-layer §2.8).

**Null means "not given"** on every optional part (an optional part given as null is taken as left out), so a step
answered by `transactions.drafts.get` (which writes every field, nulls included) and sent back is the same step. A part
a posting is to leave out (its units for Beancount to fill in, its commodity, cost or price) is therefore named in the
action's `clear`, never sent as null. A required value may be null where Beancount has the meaning (`set payee` to
null: no payee).

**A step's id** is given by the stage call that added it: its `request_id` and its place in the call's `append`,
`<request_id>.<n>` (`step_id`). Ids are never chosen by the caller, so two steps never share one and a stage call stays
O(1) (B.2.8): nothing is looked up to keep ids apart.

**No caps within a step** (B.2.2, owner's rule Δ7): no count of targets, postings or names and no text length; the one
bound on a step is the 1 MiB request guard on the local API, so one step holds at most about 6,000 hand-picked targets;
larger selections are `all` scopes (a stated limit). **A draft as a whole** is bounded by bytes: 64 MiB of log, fixed
(`app.platform.staged.MAX_DRAFT_BYTES`; owner, 2026-12-18: "Fixed 64 MB cap is fine, go ahead."). Counts and places
are bounded by `MAX_INT` (a number's digits, S1012 RT-7).
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Final, Literal, Self

from pydantic import BaseModel, Field, TypeAdapter, ValidationError, field_validator, model_validator

from app.ops.fields import AmountInput, CivilDateInput
from app.transactions.operations import TransactionFilters

__all__ = [
    "STEP_ID",
    "Action",
    "AddAction",
    "AllScope",
    "HeldTarget",
    "NewTransaction",
    "Scope",
    "Step",
    "StepAnswer",
    "StepId",
    "StepInput",
    "TargetsScope",
    "answered",
    "step_id",
]

UUID: Final = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
STEP_ID: Final = re.compile(rf"{UUID}\.(?:0|[1-9][0-9]*)")
"""A step's id: its stage call's `request_id` and its place in that call's `append`."""
StepId = Annotated[str, Field(pattern=f"^{STEP_ID.pattern}$")]

MAX_INT: Final = 10**15
"""The largest count or place a step holds (a bound on the number's digits, not on any real ledger: S1012 RT-7)."""
Text = Annotated[str, Field(min_length=1)]
Name = Annotated[str, Field(min_length=1)]
MetaType = Literal["text", "date", "number", "bool", "account", "commodity", "amount"]
"""A metadata value's type, as the engine's `meta_values` writes it (ADR-0026: a value keeps its type)."""


def step_id(request_id: str, place: int) -> str:
    """The id of the step at `place` in the `append` of the stage call `request_id`."""
    return f"{request_id}.{place}"


def writable(value: object) -> bool:
    """Whether every text in `value` (a text, or a list of texts) is one UTF-8 can write. JSON's escape can carry a lone
    surrogate (`"\\ud800"`), which no answer can be written with (S1012 red team RT-1; as the trail's, S0297)."""
    texts: list[object] = list(value) if isinstance(value, list) else [value]  # pyright: ignore[reportUnknownArgumentType]
    for text in texts:
        if isinstance(text, str):
            try:
                text.encode("utf-8")
            except UnicodeEncodeError:
                return False
    return True


UNWRITABLE: Final = "a text UTF-8 cannot write (a lone surrogate)"


class _Part(BaseModel, frozen=True, extra="forbid"):
    """A part of a step: no field outside the model, every text one UTF-8 can write (refused at its field otherwise),
    and an optional field given as null taken as not given (the module's docstring), so what
    `transactions.drafts.get` answers (every field, nulls included) is the same step."""

    @field_validator("*", mode="after")
    @classmethod
    def _writable(cls, value: Any) -> Any:
        if not writable(value):
            raise ValueError(UNWRITABLE)
        return value

    @model_validator(mode="before")
    @classmethod
    def _null_is_not_given(cls, data: Any) -> Any:
        if isinstance(data, dict):
            optional = {name for name, info in cls.model_fields.items() if not info.is_required()}
            return {k: v for k, v in data.items() if not (v is None and k in optional)}  # pyright: ignore[reportUnknownVariableType]
        return data


class HeldTarget(_Part, frozen=True):
    """A transaction as the caller read it: `id` and `content_hash` locate it (BL-0059), `key_digest` is the entry it
    read (R2-T1: the save refuses `TARGET_CHANGED` when the entry is no longer that one)."""

    id: Text
    content_hash: Text
    key_digest: Text


class TargetsScope(_Part, frozen=True):
    kind: Literal["targets"]
    targets: list[HeldTarget] = Field(min_length=1)


class AtStep(_Part, frozen=True):
    """The ledger version and the count of the selection when the step was made (R2-T5)."""

    ledger_version: Text
    count: int = Field(ge=0, le=MAX_INT)


class AllScope(_Part, frozen=True):
    """Every transaction matching `filters` but the `excluded` ones (S.7, "Select all N matching")."""

    kind: Literal["all"]
    filters: TransactionFilters
    excluded: list[HeldTarget] = Field(default_factory=list[HeldTarget])
    at_step: AtStep


Scope = Annotated[TargetsScope | AllScope, Field(discriminator="kind")]


class SetField(_Part, frozen=True):
    """A field of the transaction set to `value`: `date` a civil date, `flag` one character, `payee` text or null (no
    payee; `""` is an empty payee, kept apart, as the engine's), `narration` text, `tags` and `links` lists of names
    (the whole set). One model, its value checked by the field (a nested discriminated union does not export to the
    OpenAPI contract)."""

    kind: Literal["set"]
    field: Literal["date", "flag", "payee", "narration", "tags", "links"]
    value: str | list[Name] | None

    @model_validator(mode="after")
    def _value_fits(self) -> Self:
        v = self.value
        match self.field:
            case "date":
                ok = isinstance(v, str) and _civil_date(v)
            case "flag":
                ok = isinstance(v, str) and len(v) == 1
            case "payee":
                ok = v is None or isinstance(v, str)
            case "narration":
                ok = isinstance(v, str)
            case "tags" | "links":
                ok = isinstance(v, list)
        if not ok:
            msg = f"set {self.field} takes another kind of value"
            raise ValueError(msg)
        return self


def _civil_date(text: str) -> bool:
    try:
        TypeAdapter(CivilDateInput).validate_python(text)
    except ValidationError:
        return False
    return True


class AppendText(_Part, frozen=True):
    kind: Literal["append"]
    field: Literal["payee", "narration"]
    text: Text


class _Names(_Part, frozen=True):
    add: list[Name] = Field(default_factory=list[Name])
    remove: list[Name] = Field(default_factory=list[Name])

    @model_validator(mode="after")
    def _a_change(self) -> Self:
        if not (self.add or self.remove):
            msg = "add or remove at least one name"
            raise ValueError(msg)
        if set(self.add) & set(self.remove):
            msg = "a name is either added or removed"
            raise ValueError(msg)
        return self


class TagsEdit(_Names, frozen=True):
    kind: Literal["tags"]


class LinksEdit(_Names, frozen=True):
    kind: Literal["links"]


class CostSpec(_Part, frozen=True):
    """The whole cost as it is to be written (`postings`' docstring): `{}` with a per-unit number, a total or both,
    `{{}}` with a total; a date, a label; an empty `{}` or a lot spec alone for a reduction."""

    form: Literal["{}", "{{}}"]
    per: AmountInput | None = None
    total: AmountInput | None = None
    currency: Name | None = None
    date: CivilDateInput | None = None
    label: str | None = None


class PriceSpec(_Part, frozen=True):
    form: Literal["@", "@@"]
    number: AmountInput
    currency: Name


class MetaValue(_Part, frozen=True):
    """One metadata value of a new transaction or posting, typed (ADR-0026)."""

    key: Name
    type: MetaType
    value: str


class PostingSpec(_Part, frozen=True):
    """A new posting: its account, and its units, commodity, cost and price as written (each left out when not
    given; Beancount fills in the units of at most one posting)."""

    account: Name
    units: AmountInput | None = None
    commodity: Name | None = None
    cost: CostSpec | None = None
    price: PriceSpec | None = None
    meta: list[MetaValue] = Field(default_factory=list[MetaValue])


class PostingSet(_Part, frozen=True):
    account: Name | None = None
    units: AmountInput | None = None
    commodity: Name | None = None
    cost: CostSpec | None = None
    price: PriceSpec | None = None


Clearable = Literal["units", "commodity", "cost", "price"]


class PostingEdit(_Part, frozen=True):
    """A written posting, by its place among the transaction's written postings (`source_index`), changed: the parts
    in `set`, and the parts in `clear` left out."""

    kind: Literal["posting"]
    source_index: int = Field(ge=0, le=MAX_INT)
    set: PostingSet = Field(default_factory=PostingSet)
    clear: list[Clearable] = Field(default_factory=list[Clearable])

    @model_validator(mode="after")
    def _a_change(self) -> Self:
        given = {k for k in PostingSet.model_fields if getattr(self.set, k) is not None}
        if not (given or self.clear):
            msg = "set or clear at least one part of the posting"
            raise ValueError(msg)
        if len(set(self.clear)) != len(self.clear) or given & set(self.clear):
            msg = "each part is set or cleared once"
            raise ValueError(msg)
        return self


class PostingAdd(_Part, frozen=True):
    kind: Literal["posting_add"]
    posting: PostingSpec


class PostingRemove(_Part, frozen=True):
    kind: Literal["posting_remove"]
    source_index: int = Field(ge=0, le=MAX_INT)


class ReplaceAccount(_Part, frozen=True):
    """The postings on `from_account` (or, without it, the one posting the window's action names) moved to
    `to_account`."""

    kind: Literal["replace_account"]
    from_account: Name | None = None
    to_account: Name


class MetaEdit(_Part, frozen=True):
    """The transaction's own metadata, or with `source_index` that of its written posting at that place: `set` a key to
    a typed value, `remove` it, `rename` it `to` another key."""

    kind: Literal["meta"]
    op: Literal["set", "remove", "rename"]
    source_index: int | None = Field(default=None, ge=0, le=MAX_INT)
    key: Name
    type: MetaType | None = None
    value: str | None = None
    to: Name | None = None

    @model_validator(mode="after")
    def _parts(self) -> Self:
        wanted = {"set": {"type", "value"}, "remove": set[str](), "rename": {"to"}}[self.op]
        given = {k for k in ("type", "value", "to") if getattr(self, k) is not None}
        if given != wanted:
            msg = f"meta {self.op} takes {', '.join(sorted(wanted)) or 'no value'}"
            raise ValueError(msg)
        return self


class DeleteAction(_Part, frozen=True):
    kind: Literal["delete"]


class KeepAction(_Part, frozen=True):
    """Reverses a delete of the same rows (Keep, R2-D15)."""

    kind: Literal["keep"]


class NewTransaction(_Part, frozen=True):
    """A new transaction as the engine's one builder takes it (`txn_build`): metadata, costs and prices included."""

    date: CivilDateInput
    flag: str = Field(default="*", min_length=1, max_length=1)
    payee: str | None = None
    narration: str
    tags: list[Name] = Field(default_factory=list[Name])
    links: list[Name] = Field(default_factory=list[Name])
    meta: list[MetaValue] = Field(default_factory=list[MetaValue])
    postings: list[PostingSpec] = Field(min_length=1)


class AddAction(_Part, frozen=True):
    kind: Literal["add"]
    transaction: NewTransaction


Action = Annotated[
    SetField
    | AppendText
    | TagsEdit
    | LinksEdit
    | PostingEdit
    | PostingAdd
    | PostingRemove
    | ReplaceAccount
    | MetaEdit
    | DeleteAction
    | KeepAction
    | AddAction,
    Field(discriminator="kind"),
]


class StepInput(_Part, frozen=True):
    """A step as a stage call adds it (the module's docstring)."""

    label: str = ""
    scope: Scope | None = None
    action: Action
    reached_off_screen: bool = False

    @model_validator(mode="after")
    def _scope_fits(self) -> Self:
        if (self.scope is None) != isinstance(self.action, AddAction):
            msg = "an add names no rows; every other action names its rows in scope"
            raise ValueError(msg)
        return self


class Step(StepInput, frozen=True):
    """A step in a draft: as it was added, with the id its stage call gave it."""

    id: StepId


# -- answers ---------------------------------------------------------------------------------------------------------
# An answer writes every field (the contract's rule, ADR-0038's amendment: no server-side defaults in a response, and
# one schema per model), so a step is answered as these twins of the parts above: the same fields, each required (null
# where it is not given). Sent back, an answered step is the same step (null is not given). They check nothing: a
# step is checked when it is staged, and answered as it was kept.


class _Answer(BaseModel, frozen=True):
    pass


class FiltersAnswer(_Answer, frozen=True):
    """The list's filters as a scope step answers them (`TransactionFilters`): every field written."""

    date_from: str | None
    date_to: str | None
    text: str | None
    payee_contains: str | None
    narration_contains: str | None
    tags_contain: str | None
    links_contain: str | None
    tag: str | None
    link: str | None
    flag: str | None
    account: str | None
    account_match: Literal["exact", "subtree"]
    account_contains: str | None
    account_kind: str | None
    currency: str | None
    amount_min: str | None
    amount_max: str | None
    docs: Literal["with", "without", "at_least", "at_most"] | None
    docs_count: int | None
    meta_key: str | None
    meta_value: str | None
    unbalanced: bool | None


class HeldTargetAnswer(_Answer, frozen=True):
    id: str
    content_hash: str
    key_digest: str


class TargetsScopeAnswer(_Answer, frozen=True):
    kind: Literal["targets"]
    targets: list[HeldTargetAnswer]


class AtStepAnswer(_Answer, frozen=True):
    ledger_version: str
    count: int


class AllScopeAnswer(_Answer, frozen=True):
    kind: Literal["all"]
    filters: FiltersAnswer
    excluded: list[HeldTargetAnswer]
    at_step: AtStepAnswer


ScopeAnswer = Annotated[TargetsScopeAnswer | AllScopeAnswer, Field(discriminator="kind")]


class SetFieldAnswer(_Answer, frozen=True):
    kind: Literal["set"]
    field: Literal["date", "flag", "payee", "narration", "tags", "links"]
    value: str | list[str] | None


class AppendTextAnswer(_Answer, frozen=True):
    kind: Literal["append"]
    field: Literal["payee", "narration"]
    text: str


class TagsEditAnswer(_Answer, frozen=True):
    kind: Literal["tags"]
    add: list[str]
    remove: list[str]


class LinksEditAnswer(_Answer, frozen=True):
    kind: Literal["links"]
    add: list[str]
    remove: list[str]


class CostSpecAnswer(_Answer, frozen=True):
    form: Literal["{}", "{{}}"]
    per: str | None
    total: str | None
    currency: str | None
    date: str | None
    label: str | None


class PriceSpecAnswer(_Answer, frozen=True):
    form: Literal["@", "@@"]
    number: str
    currency: str


class MetaValueAnswer(_Answer, frozen=True):
    key: str
    type: MetaType
    value: str


class PostingSpecAnswer(_Answer, frozen=True):
    account: str
    units: str | None
    commodity: str | None
    cost: CostSpecAnswer | None
    price: PriceSpecAnswer | None
    meta: list[MetaValueAnswer]


class PostingSetAnswer(_Answer, frozen=True):
    account: str | None
    units: str | None
    commodity: str | None
    cost: CostSpecAnswer | None
    price: PriceSpecAnswer | None


class PostingEditAnswer(_Answer, frozen=True):
    kind: Literal["posting"]
    source_index: int
    set: PostingSetAnswer
    clear: list[Clearable]


class PostingAddAnswer(_Answer, frozen=True):
    kind: Literal["posting_add"]
    posting: PostingSpecAnswer


class PostingRemoveAnswer(_Answer, frozen=True):
    kind: Literal["posting_remove"]
    source_index: int


class ReplaceAccountAnswer(_Answer, frozen=True):
    kind: Literal["replace_account"]
    from_account: str | None
    to_account: str


class MetaEditAnswer(_Answer, frozen=True):
    kind: Literal["meta"]
    op: Literal["set", "remove", "rename"]
    source_index: int | None
    key: str
    type: MetaType | None
    value: str | None
    to: str | None


class DeleteActionAnswer(_Answer, frozen=True):
    kind: Literal["delete"]


class KeepActionAnswer(_Answer, frozen=True):
    kind: Literal["keep"]


class NewTransactionAnswer(_Answer, frozen=True):
    date: str
    flag: str
    payee: str | None
    narration: str
    tags: list[str]
    links: list[str]
    meta: list[MetaValueAnswer]
    postings: list[PostingSpecAnswer]


class AddActionAnswer(_Answer, frozen=True):
    kind: Literal["add"]
    transaction: NewTransactionAnswer


ActionAnswer = Annotated[
    SetFieldAnswer
    | AppendTextAnswer
    | TagsEditAnswer
    | LinksEditAnswer
    | PostingEditAnswer
    | PostingAddAnswer
    | PostingRemoveAnswer
    | ReplaceAccountAnswer
    | MetaEditAnswer
    | DeleteActionAnswer
    | KeepActionAnswer
    | AddActionAnswer,
    Field(discriminator="kind"),
]


class StepAnswer(_Answer, frozen=True):
    """A step as `transactions.drafts.get` answers it: every field written."""

    id: str
    label: str
    scope: ScopeAnswer | None
    action: ActionAnswer
    reached_off_screen: bool


def answered(step: Step) -> StepAnswer:
    """`step` with every field written (its defaults and nulls), for an answer."""
    return StepAnswer.model_validate(step.model_dump(mode="json"))
