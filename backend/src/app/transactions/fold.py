"""The fold of a Transactions draft's steps into one `txn.batch` request (A-transactions B.2.2, B.2.3 "The model";
TS6, S1013). Pure: it reads only the steps and each target's transaction as the pinned generation holds it
(`app.mirror.listing.TransactionRow`, found by `app.transactions.propose`'s target check), and builds the request the
engine's producer takes (`ledger_engine.ledger.core.txn_batch`'s docstring: `{edits?, deletes?, adds?}`).

**The steps, in order** (each a scope and an action, `app.transactions.steps`), on each target the scope names:
- `set` a field: `date`, `flag`, `narration`, `payee` (null: no payee) as the edit's field; `tags` and `links` as the
  whole set the transaction is to have.
- `append` text to the payee or narration as it is then (the ledger's, or an earlier step's): "Lunch" with " (work)"
  is "Lunch (work)"; a payee that is none takes the text alone.
- `tags`, `links`: names added and removed from the set as it is then.
- `posting` (a written posting by its `source_index`): an engine posting item with the parts set and the parts
  cleared (`clear`: null, "leave out"). **A cost is the whole cost to the engine, so the parts a step does not give
  are kept** (S1010's note on TS6): its date, its label and its currency as the posting has them then (written, or an
  earlier step's), and its numbers when the step gives neither a per-unit number nor a total and keeps the form.
  Example: `{10.00 USD, 2024-01-05}` with `{form: "{}", per: "12.00"}` is sent as `{12.00 USD, 2024-01-05}`. A cost
  cleared by an earlier step keeps nothing (clear it, then set it, to write a cost with no date). A step that gives
  only one number of a compound cost `{per # total}` is refused (S1013 round 1, RT-4): the other would be dropped.
- `posting_add`: a new posting after the others; `posting_remove`: the written posting at that place (an edit or a
  second remove of a removed place is refused).
- `replace_account {from_account, to_account}`: every written posting whose account is then `from_account` moves to
  `to_account`; a target with none is left as it is (a bulk step that does not apply to it).
- `meta` on the transaction: `set` with its type, `remove`.
- `delete` marks the target deleted and `keep` takes the mark back; a deleted target sends only its delete (the
  engine refuses a target both edited and deleted, TS4).
- `add`: a new transaction for the engine's one builder (`txn_build`).
Several steps on one target compose in order into one edit; a target is sent once, in the order it was first named.
A target whose steps leave it as it is sends nothing; a fold that sends nothing at all is `NOTHING_TO_CHANGE`.

**Tags and links** go to the engine as the names to add and to remove against the transaction's set as the ledger
shows it, so a name a plugin or `pushtag` gives is touched only when the steps change it (the engine refuses that
then, S0330).

**Refused** (`VALIDATION_FAILED` at the step's field, nothing planned; refuse first, IMP-0075, each with its row):
a step on "all matching" transactions (`all` scope: TS7); a posting's metadata (`meta` with `source_index`: the
engine does not edit it yet, BL-1017); a metadata `rename` (BL-1017: the old value's type is not read yet); a
`replace_account` with no `from_account` (the step names no posting); an added posting with metadata in an edit
(BL-1017); one number of a compound cost (`{per # total}`) alone; a `posting` or `posting_remove` on a place the
transaction has no written posting at, or one an earlier step removed. Two steps that read one target at two key
digests are `TARGET_CHANGED {targets}` (one was made on an older reading, R2-T1).

**Import keys** (S1011 RT-2): `import_keys_deleted` counts the deleted targets that carry `import-key`,
`external_id` or `ofx_id` on the transaction or a posting: deleting them takes the key, so importing that statement
again may bring the line in again (the review reason `drops_import_key`).

**Accounts** (INV-15): `accounts` names every account the request posts to (a posting's new account, a moved
posting's, an added posting's, an added transaction's), each once, for the one declared-account check
(`app.ops.declared`).

Cost: O(steps times the targets each names, plus the postings of the targets).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Final, cast

from app.domain.errors import Issue
from app.domain.text import UntrustedText
from app.mirror.listing import IDENTITY_KEYS, TransactionRow
from app.platform.errors import ErrorCode, TargetRef, TargetsDetails, error
from app.transactions.steps import (
    AddAction,
    AllScope,
    AppendText,
    CostSpec,
    DeleteAction,
    HeldTarget,
    KeepAction,
    LinksEdit,
    MetaEdit,
    NewTransaction,
    PostingAdd,
    PostingEdit,
    PostingRemove,
    PostingSpec,
    PriceSpec,
    ReplaceAccount,
    SetField,
    StepInput,
    TagsEdit,
)

__all__ = ["IMPORT_KEYS", "Folded", "TargetKey", "carries_import_key", "fold", "merged_cost"]

type TargetKey = tuple[str, str]
"""A target's reference, `(id, content_hash)`."""

IMPORT_KEYS: Final = IDENTITY_KEYS
"""The metadata keys an import matches a statement's line by (INV-21 (a); the engine's `meta_values.IDENTITY_KEYS`
less the legacy ids and the content hash's `source_account`, which no import reads): `app.mirror.listing`'s
`IDENTITY_KEYS`, the set the search never reads (S1045, B-J31)."""

ALL_LATER: Final = "a step on all matching transactions is not supported yet; name the transactions"
POSTING_META: Final = "a posting's metadata cannot be changed yet"
RENAME: Final = "a metadata key cannot be renamed yet; remove it and set the new key"
NO_FROM: Final = "name the account to replace (from_account)"
ADD_META: Final = "a posting added to a transaction cannot carry metadata yet"
NO_PLACE: Final = "the transaction has no written posting at this place"
REMOVED: Final = "an earlier step removed the posting at this place"
COMPOUND: Final = "this cost is written with a per-unit number and a total; give both, or the whole cost"


@dataclass(frozen=True, slots=True)
class Folded:
    """The engine's request and what the propose tells of it."""

    request: dict[str, Any]
    targets: tuple[tuple[TargetKey, str], ...]
    """Every target the steps name, once, with the key digest they read it at, in the order first named."""
    edited: tuple[TargetKey, ...]
    deleted: tuple[TargetKey, ...]
    added: int
    import_keys_deleted: int
    accounts: tuple[str, ...]


@dataclass
class _Target:
    key: TargetKey
    base: str
    row: TransactionRow
    deleted: bool = False
    fields: dict[str, Any] = field(default_factory=dict[str, Any])
    tags: set[str] | None = None
    links: set[str] | None = None
    meta: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    postings: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    removed: set[int] = field(default_factory=set[int])
    accounts: dict[int, str] = field(default_factory=dict[int, str])
    costs: dict[int, dict[str, Any] | None] = field(default_factory=dict[int, dict[str, Any] | None])


def _names(text: str) -> set[str]:
    value: object = json.loads(text, parse_float=Decimal)
    items: list[object] = cast("list[object]", value) if isinstance(value, list) else []
    return {str(v) for v in items}


def _written(row: TransactionRow) -> dict[int, tuple[str, dict[str, Any] | None]]:
    """Each written posting's account and cost as written, by place (the first booked row at a place: a sale booked
    from two lots shares its written posting's place, account and cost)."""
    out: dict[int, tuple[str, dict[str, Any] | None]] = {}
    for p in row.postings:
        w = p.written
        if w is None or w.source_index in out:
            continue
        cost: dict[str, Any] | None = None
        if w.cost is not None:
            parts = w.cost_parts
            cost = {"form": w.cost}
            if parts is not None:
                given = {
                    "per": parts.per,
                    "total": parts.total,
                    "currency": parts.currency,
                    "date": parts.date,
                    "label": None if parts.label is None else parts.label.text,
                }
                cost |= {k: v for k, v in given.items() if v is not None}
        out[w.source_index] = (p.account.text, cost)
    return out


def merged_cost(asked: CostSpec, base: Mapping[str, Any] | None) -> dict[str, Any]:
    """The whole cost to write for `asked` on a posting whose cost is now `base` (the module's docstring)."""
    b: Mapping[str, Any] = base or {}
    out: dict[str, Any] = {"form": asked.form}
    if asked.per is not None or asked.total is not None:
        numbers = {"per": asked.per, "total": asked.total}
    elif b.get("form") == asked.form:
        numbers = {"per": b.get("per"), "total": b.get("total")}
    else:
        numbers = {}
    out |= {k: v for k, v in numbers.items() if v is not None}
    for part in ("currency", "date", "label"):
        value = getattr(asked, part)
        value = b.get(part) if value is None else value
        if value is not None:
            out[part] = value
    return out


def _half_of_compound(asked: CostSpec, base: Mapping[str, Any] | None) -> bool:
    """Whether `asked` gives one of the two numbers of a compound cost `{per # total}` and keeps its form (S1013
    round 1, RT-4): the other number would be dropped, a change of the basis the step did not ask; refused first."""
    if base is None or base.get("form") != asked.form or base.get("per") is None or base.get("total") is None:
        return False
    return (asked.per is None) != (asked.total is None)


def _price(p: PriceSpec) -> dict[str, Any]:
    return {"form": p.form, "number": p.number, "currency": p.currency}


def _posting(p: PostingSpec) -> dict[str, Any]:
    out: dict[str, Any] = {"account": p.account}
    if p.units is not None:
        out["units"] = p.units
    if p.commodity is not None:
        out["commodity"] = p.commodity
    if p.cost is not None:
        out["cost"] = merged_cost(p.cost, None)
    if p.price is not None:
        out["price"] = _price(p.price)
    if p.meta:
        out["meta"] = [{"key": m.key, "kind": m.type, "value": m.value} for m in p.meta]
    return out


def _new_transaction(t: NewTransaction) -> dict[str, Any]:
    out: dict[str, Any] = {
        "date": t.date,
        "flag": t.flag,
        "narration": t.narration,
        "postings": [_posting(p) for p in t.postings],
    }
    if t.payee is not None:
        out["payee"] = t.payee
    if t.tags:
        out["tags"] = list(t.tags)
    if t.links:
        out["links"] = list(t.links)
    if t.meta:
        out["meta"] = [{"key": m.key, "kind": m.type, "value": m.value} for m in t.meta]
    return out


class _Refused(Exception):
    def __init__(self, path: str, why: str) -> None:
        super().__init__(path)
        self.path = path
        self.why = why


def _place(t: _Target, written: Mapping[int, tuple[str, dict[str, Any] | None]], index: int, path: str) -> None:
    if index not in written:
        raise _Refused(path, NO_PLACE)
    if index in t.removed:
        raise _Refused(path, REMOVED)


def _apply(t: _Target, action: Any, at: str) -> None:
    written = _written(t.row)
    match action:
        case SetField(field="tags", value=value):
            t.tags = set(value) if isinstance(value, list) else set()
        case SetField(field="links", value=value):
            t.links = set(value) if isinstance(value, list) else set()
        case SetField(field=name, value=value):
            t.fields[name] = value
        case AppendText(field=name, text=text):
            if name in t.fields:
                now = t.fields[name]
            else:
                held = t.row.payee if name == "payee" else t.row.narration
                now = None if held is None else held.text
            t.fields[name] = text if now is None else f"{now}{text}"
        case TagsEdit(add=add, remove=remove):
            now = t.tags if t.tags is not None else _names(t.row.tags_json.text)
            t.tags = (now | set(add)) - set(remove)
        case LinksEdit(add=add, remove=remove):
            now = t.links if t.links is not None else _names(t.row.links_json.text)
            t.links = (now | set(add)) - set(remove)
        case PostingEdit(source_index=index, set=given, clear=clear):
            _place(t, written, index, f"{at}/source_index")
            item: dict[str, Any] = {"index": index}
            if given.account is not None:
                item["account"] = given.account
                t.accounts[index] = given.account
            if given.units is not None:
                item["units"] = given.units
            if given.commodity is not None:
                item["commodity"] = given.commodity
            if given.cost is not None:
                base = t.costs[index] if index in t.costs else written[index][1]
                if _half_of_compound(given.cost, base):
                    raise _Refused(f"{at}/set/cost", COMPOUND)
                item["cost"] = merged_cost(given.cost, base)
                t.costs[index] = item["cost"]
            if given.price is not None:
                item["price"] = _price(given.price)
            for part in clear:
                item[part] = None
                if part == "cost":
                    t.costs[index] = None
            t.postings.append(item)
        case PostingAdd(posting=posting):
            if posting.meta:
                raise _Refused(f"{at}/posting/meta", ADD_META)
            t.postings.append({"add": _posting(posting)})
        case PostingRemove(source_index=index):
            _place(t, written, index, f"{at}/source_index")
            t.removed.add(index)
            t.postings.append({"remove": index})
        case ReplaceAccount(from_account=source, to_account=to):
            if source is None:
                raise _Refused(f"{at}/from_account", NO_FROM)
            for index in sorted(written):
                if index not in t.removed and t.accounts.get(index, written[index][0]) == source:
                    t.postings.append({"index": index, "account": to})
                    t.accounts[index] = to
        case MetaEdit(source_index=place) if place is not None:
            raise _Refused(f"{at}/source_index", POSTING_META)
        case MetaEdit(op="rename"):
            raise _Refused(f"{at}/op", RENAME)
        case MetaEdit(op="set", key=key, type=kind, value=value):
            t.meta.append({"set": key, "kind": kind, "value": value})
        case MetaEdit(key=key):
            t.meta.append({"remove": key})
        case DeleteAction():
            t.deleted = True
        case KeepAction():
            t.deleted = False
        case _:  # pragma: no cover (every action kind of a step with a scope is a case above)
            raise _Refused(at, "an action this build does not know")


def _edit(t: _Target) -> dict[str, Any] | None:
    edit: dict[str, Any] = dict(t.fields)
    for name, now in (("tags", t.tags), ("links", t.links)):
        if now is None:
            continue
        held = _names((t.row.tags_json if name == "tags" else t.row.links_json).text)
        add, remove = sorted(now - held), sorted(held - now)
        if add or remove:
            edit[name] = {"add": add, "remove": remove}
    if t.meta:
        edit["meta"] = list(t.meta)
    if t.postings:
        edit["postings"] = list(t.postings)
    if not edit:
        return None
    return {"target": _ref(t), **edit}


def _ref(t: _Target) -> dict[str, Any]:
    return {"id": t.key[0], "content_hash": t.key[1], "base": t.base}


def _keys(text: UntrustedText | None) -> set[str]:
    if text is None:
        return set()
    value: object = json.loads(text.text, parse_float=Decimal)
    return set(value) if isinstance(value, dict) else set()  # pyright: ignore[reportUnknownArgumentType]


def carries_import_key(row: TransactionRow) -> bool:
    """Whether the transaction or one of its postings carries a key an import matches it by (`IMPORT_KEYS`)."""
    return bool(IMPORT_KEYS & _keys(row.metadata_json)) or any(
        IMPORT_KEYS & _keys(p.metadata_json) for p in row.postings
    )


def _accounts(request: Mapping[str, Any]) -> tuple[str, ...]:
    names: list[str] = []
    for edit in request.get("edits", ()):
        for item in edit.get("postings", ()):
            if "account" in item:
                names.append(item["account"])
            if "add" in item:
                names.append(item["add"]["account"])
    for add in request.get("adds", ()):
        names.extend(p["account"] for p in add["postings"])
    return tuple(dict.fromkeys(names))


def _named(step: StepInput, at: str) -> list[HeldTarget]:
    scope = step.scope
    if isinstance(scope, AllScope) or scope is None:
        raise _Refused(f"{at}/scope", ALL_LATER)
    return scope.targets


def fold(steps: Sequence[tuple[str, StepInput]], rows: Mapping[TargetKey, TransactionRow]) -> Folded:
    """The request for `steps` (each with its path in the caller's input, for a refusal's issue) over the targets'
    transactions `rows` (every target the steps name: the caller's check found each). Raises the module's refusals."""
    targets: dict[TargetKey, _Target] = {}
    adds: list[dict[str, Any]] = []
    stale: list[TargetKey] = []
    try:
        for at, step in steps:
            if isinstance(step.action, AddAction):
                adds.append(_new_transaction(step.action.transaction))
                continue
            for held in _named(step, at):
                key = (held.id, held.content_hash)
                t = targets.get(key)
                if t is None:
                    t = targets[key] = _Target(key, held.key_digest, rows[key])
                elif t.base != held.key_digest and key not in stale:
                    stale.append(key)
                _apply(t, step.action, f"{at}/action")
    except _Refused as r:
        raise error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path=r.path, message=r.why),)) from None
    if stale:
        raise error(ErrorCode.TARGET_CHANGED, TargetsDetails(tuple(TargetRef(i, h) for i, h in stale)))
    edits: list[dict[str, Any]] = []
    edited: list[TargetKey] = []
    deleted = [t for t in targets.values() if t.deleted]
    for t in targets.values():
        if t.deleted:
            continue
        edit = _edit(t)
        if edit is not None:
            edits.append(edit)
            edited.append(t.key)
    request: dict[str, Any] = {}
    if edits:
        request["edits"] = edits
    if deleted:
        request["deletes"] = [_ref(t) for t in deleted]
    if adds:
        request["adds"] = adds
    if not request:
        raise error(ErrorCode.NOTHING_TO_CHANGE)
    return Folded(
        request=request,
        targets=tuple((t.key, t.base) for t in targets.values()),
        edited=tuple(edited),
        deleted=tuple(t.key for t in deleted),
        added=len(adds),
        import_keys_deleted=sum(1 for t in deleted if carries_import_key(t.row)),
        accounts=_accounts(request),
    )
