"""The `txn.batch` mutator's edit producer: edits of existing transactions' own fields (part 1: A-transactions B.2.4
the `txn.batch` row, TS2; S0330) and of their postings (part 2: TS3; S1010; `ledger.core.postings`), deletes and
adds (part 3: TS4; S1011; adds by the engine's one transaction builder, `ledger.core.txn_build`); intent-table row
`txn.batch`; ADR-0009 with its amendment of 2026-11-28 and S0326's implementation note; ADR-0026. Pure over the
snapshot and the generation's rows (`targets.Lookup`): Beancount's parser and lexer only, nothing read or written.

**The request** (`PreviewParams.request`, JSON the sidecar's `transactions.propose_changes` builds, TS6): `{"edits"?:
[edit, ...], "deletes"?: [target, ...], "adds"?: [transaction, ...]}`, at least one item in all, folded into one plan
(S1011): every edit, delete and add a whole-entry `Replace`, `Delete` or `Insert`, and one intended change.
- **`deletes`**: each `{"id", "content_hash", "base"}` (an edit's `target`), found as an edit's target is; its
  entry's whole span is removed (`Delete`), listed as a `Removal`. A transaction both edited and deleted, or deleted
  twice, in one request is refused `bad_request` (`BOTH`, `TWICE`: the operation folds a draft's steps so that a
  deleted row sends only its delete). Deleting a transaction takes its identity keys with it (I-investments
  [R11-TQ]).
- **`adds`**: each a transaction as `txn_build`'s docstring states (metadata, cost, price, a reduction's `{}` or lot
  spec, `{{total}}`, one leg left out), built and read back by Beancount there, with no identity key (`allowed`
  empty, B-J19), placed by Fava's `insert-entry` options else at the root's end (`source_edit.route_insert`), listed
  as an `Insertion`; its accounts are held to the ledger's roots as an edit's are.
- **`edits`**: applied in order; each edit `{"target": {"id", "content_hash", "base"}, "date"?, "flag"?, "payee"?,
"narration"?, "tags"?, "links"?, "meta"?, "postings"?}`, a key left out changing nothing:
- `target`: the transaction's TransactionId and content hash as the mirror shows them, and `base`, the key digest of
  the transaction the caller read (`transactions.list`'s `key_digest`; R2-T1), null when that row had none (a pad's or
  a plugin's transaction: refused `target_not_editable`, as the row's state is);
- `date` `"YYYY-MM-DD"`; `flag` one character Beancount reads as a transaction's flag (`*`, `!`, `&`, `#`, `?`, `%`
  or a capital letter); `payee` text or null (no payee; `""` is an empty payee, kept apart); `narration` text;
- `tags`, `links`: `{"add": [name], "remove": [name]}` or `{"set": [name]}` (each a Beancount tag name, once);
  adding a name the entry has, or removing one it lacks, changes nothing;
- `meta`: the transaction's own metadata, a list of `{"set": key, "kind", "value"}` or `{"remove": key}`, applied in
  order; `kind` is `text`, `date`, `number` (a plain number, written as given), `bool` (`TRUE` or `FALSE`), `account`
  (under the ledger's own root names), `commodity` or `amount` (`"<plain number> <commodity>"`); a set overwrites
  the value the entry holds (the `base` check makes sure the caller saw it); removing a key the entry lacks changes
  nothing;
- `postings`: posting edits by `source_posting_index` (account, units, commodity, cost, price, add, remove; Q4's
  `@@` rule; the written scale kept), applied after the fields above: `ledger.core.postings`' docstring, which states
  their splice and their read-back. Posting metadata is not edited here (it passes through byte for byte).
Several edits of one entry (by the place its reference resolves to) compose in order into one `Replace`; their
`base`s must agree, else `target_changed` (one of them was made on an older reading).

Example: `{"edits": [{"target": {"id": "<id>", "content_hash": "<hash>", "base": "<digest>"}, "narration": "lunch
with Ana", "tags": {"add": ["work"], "remove": ["food"]}, "meta": [{"set": "memo", "kind": "text", "value": "y"}]}]}`
turns `2024-01-05 * "Shop" "lunch" #food ; paid cash` and `  memo: "x"` into `2024-01-05 * "Shop" "lunch with Ana"
#work ; paid cash` and `  memo: "y"`; the postings and every other byte stay.

**The target** (`targets.resolve`, BL-0059): found in the published generation the preview pins, held to `base`,
located in the snapshot's text (`target_changed`, `target_ambiguous`, `target_not_editable`, `targets_unread`);
refused `target_not_editable` (why: plugin) when any loaded transaction at the entry's place shows another date,
flag, payee or narration (a plugin's occurrence or rewrite: every transaction at the place, the first occurrence of
a series included; S0330 round 2, V2-1).

**The rules**, each refused before anything is planned:
- the shape above (`bad_request`); an edit that names no field; a key both set and removed in one edit, a name both
  added and removed;
- **identity keys never set or removed** (INV-21 (a) and (c); B-J19: only Import's, Reconcile's and Investments'
  event producers write `import-key`): `IDENTITY_KEYS` (`meta_values`), refused `identity_key`, in an edit's
  metadata, in an add's (the transaction's or a posting's), and **a written posting removed while it carries one**
  (an imported line's anchor posting: the transaction would stay without its key; S1011, `_identity_removed`);
  Beancount's location keys (`filename`, `lineno`) are refused `bad_request`, and so is a `document*` key
  (`DOCUMENT_RULE`: an attach or a detach, `doc.txn-attach`'s, TS29);
- **texts** follow the invisible-character rule (`text_rules.safe_text`; no length counted, Q3, S1021), names
  its names' rule (`name_safe`);
- **Beancount reads the new text back as exactly the asked change** (INV-02): the entry's text parsed alone after
  the splice is the entry parsed alone before it with exactly the asked fields changed (date, flag, payee, narration,
  tags, links, the metadata by type and scale, every posting unchanged), with no parser error; a value Beancount reads
  otherwise is refused `bad_request`; before it, a posting shape Beancount would not read as asked is refused with
  its own reason (`postings.shape_refusal`, S1079, BL-1195: `negative_price`, `units_left_out`, `zero_under_total`);
- an edit that changes nothing in any entry is refused `nothing_to_change` (a date written `2024/01/05` asked as
  2024-01-05 is no change, nor a flag `txn` asked as `*`).

**The splice** (ADR-0009 amendment and S0326's note: never re-printed; `entry_text`): the entry's own text is read
token by token with Beancount's lexer; the first line must read `DATE FLAG STRING{0,2} (TAG|LINK)*`, each further line
is a metadata line, a line of tags and links, a posting (with its own metadata after it) or a comment. Changed: the
date and the flag tokens; the payee and narration strings (a new payee is written before the narration, a removed
one goes with the space after it); a removed tag or link with the space before it; new tags then links, sorted, after
the first line's last token (before its comment); a metadata value in place (its key's spelling and the line's other
characters kept), a removed key's whole lines (a value over two lines included), a new key as one line after the
transaction's last metadata line (else after the first line), indented as its first metadata line, else as its first
posting, else two spaces. Every other character of the entry stays: comments, spacing, the postings with their
amounts, costs, prices and metadata, except the posting parts a `postings` edit asks. The new text is a whole-entry
`Replace` of the entry's span (`source_edit.locate`).

**Whole-entry edits only** (R2-T15; BL-0471 (2); ADR-0074: the undo's tie rule relies on every recorded splice being
its producer's whole edit range): every plan is held, before it is returned, to `whole_entry_only`: each edit a
`Replace` or `Delete` whose span is exactly its entry's span as `locate` finds it now, or an `Insert`; never a token
edit, an undo's `Restore`, a narrowed span, or one that joins two entries.

**Refused first** (`target_not_editable`, IMP-0075): a tag or link to remove written on a line of its own, or only
given by `pushtag`; a metadata key to remove only given by `pushmeta`; a tag or key to remove that is written on the
entry and also pushed (it would stay: S0330 round 1, V4); a change of a tag, link or key whose loaded state differs
from the written one (a plugin gives, takes or changes it: `Given`, F1; a request that leaves it as the user sees it
changes nothing of it); a posting edit of a transaction whose loaded postings are not its written ones as booked
(`targets.postings_as_written`: a plugin adds, drops or changes a posting; `POSTINGS_GIVEN`; S1010); a first line of
another shape; mixed line endings in the entry. (A key written twice on one
entry is Beancount's parser error, refused by `locate`.)

**The intended change:** per edited entry, the replacement of its key (as Beancount parses its file: `pushtag` and
`pushmeta` included) by the key of the same parse with the asked fields changed; per deleted entry, the removal of
its key; per added transaction, the insertion of its text's key in the file it lands in; the contract's steps 2 and
2b then hold every other entry and byte. Accounting is not checked (ADR-0067): a sale Beancount cannot book is
planned and its error listed, even when Beancount then books no posting of it (the owner, 2026-12-17, "Show later
only"; BL-1013 keeps such a transaction in Transactions).

**Stated limits:** the entry is read alone with Beancount's default root names, so an entry with a posting under a
renamed root is refused (`span_not_whole_entry`, BL-0402), and so is an `account` value under a root the ledger
renamed (`bad_request`, as `account.edit`'s, S0326 R2-2). A transaction whose narration (or payee) continues on a
line that starts at column 0 cannot be edited: Fava's span ends at that line, so `locate` refuses the entry
(`span_not_whole_entry`, BL-0471 (1)). Two identical transactions in two files differ to Beancount only by place:
when another program reorders them between the window's read and the preview, their ids swap and a reference names
the other one (BL-0622). Accounting is not checked (ADR-0067): a date that breaks a `balance` assertion is planned
and the contract lists Beancount's error.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final, cast

from ledger_engine.kernel import booked as bk
from ledger_engine.kernel import grammar
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys, targets, txn_build
from ledger_engine.ledger.core import entry_text as et
from ledger_engine.ledger.core import meta_values as mv
from ledger_engine.ledger.core import postings as pe
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.core import text_rules as tr

MUTATOR: Final = "txn.batch"
FIELDS: Final = frozenset({"date", "flag", "payee", "narration", "tags", "links", "meta", "postings"})
TARGET_KEYS: Final = frozenset({"id", "content_hash", "base"})
FLAGS: Final = tr.TXN_FLAGS
"""What Beancount's lexer reads as a transaction's flag (`txn` in its grammar: `ASTERISK`, `FLAG` `[!&#?%]`, `HASH`,
`CAPITAL`); the read-back holds each to Beancount's reading."""
KINDS: Final = mv.KINDS
IDENTITY_KEYS: Final = mv.IDENTITY_KEYS
"""INV-21 (a): the keys that carry a transaction's identity or an import's exact match; never set or removed here
(`meta_values`, their one home)."""
_DIGEST: Final = re.compile(r"[0-9a-f]{64}")
_HEAD: Final = re.compile(r"DATE (?:TXN|FLAG|ASTERISK|HASH|CAPITAL)(?: STRING){0,2}(?: (?:TAG|LINK))*")

FIRST_LINE: Final = "the first line"
META_LINE: Final = "a metadata line"
NAME_LINE: Final = "a tag or link to remove is written on a line of its own"
PUSHED: Final = "a tag, link or key to remove is given by pushtag or pushmeta, not written on the entry"
PUSHED_TOO: Final = "a tag or key to remove is also given by pushtag or pushmeta, so it would stay"
GIVEN: Final = "a tag, link or key the edit changes is given or changed by a plugin, not as written on the entry"
DOCUMENT_RULE: Final = mv.DOCUMENT_RULE
ALONE: Final = "the entry's text does not read alone"
POSTINGS_GIVEN: Final = "a plugin adds, removes or changes this transaction's postings (why: plugin)"
"""S1010 (B.2.4 "As built (S0330)": TS3 adds the postings to the plugin rule): a posting edit is refused when a
loaded transaction at the entry's place shows other postings than the written ones as booking leaves them
(`targets.postings_as_written`); an edit of the transaction's own fields still plans. Stated limit (S1010 RF-2,
F7): the comparison sees each posting's account, commodity and number, never its cost or price, so a plugin that sets
or changes those is not seen (Beancount's balance error usually shows the gap)."""


# ---- the request ---------------------------------------------------------------------------------------------------


Value = mv.Value


@dataclass(frozen=True, slots=True)
class MetaOp:
    key: str
    value: Value | None  # None: remove
    kind: str | None


@dataclass(frozen=True, slots=True)
class Names:
    """A tags or links change: `replace` (the whole set) or `add` and `remove`."""

    replace: frozenset[str] | None
    add: frozenset[str]
    remove: frozenset[str]

    def applied(self, held: set[str], keep: frozenset[str] = frozenset()) -> set[str]:
        """The names after the change; a name in `keep` stays as `held` has it (a plugin's: `Given`)."""
        if self.replace is not None:
            return (set(self.replace) - keep) | (held & keep)
        return (held | (self.add - keep)) - (self.remove - keep)


@dataclass(frozen=True, slots=True)
class Edit:
    ref: bk.Ref
    base: str | None  # None: the row the caller read had no key digest (a pad's, a plugin's): refused not editable
    date: datetime.date | None
    flag: str | None
    payee_given: bool
    payee: str | None
    narration: str | None
    tags: Names | None
    links: Names | None
    meta: tuple[MetaOp, ...]
    postings: tuple[pe.Op, ...] = ()


def _bad(detail: str) -> se.Refusal:
    return se.Refusal(se.Reason.BAD_REQUEST, None, detail)


def _text_ok(value: object) -> bool:
    return isinstance(value, str) and tr.safe_text(value)


def _names(value: object, what: str) -> Names | se.Refusal:
    if not isinstance(value, dict):
        return _bad(f"{what} is an object with add and remove, or set")
    o = cast("dict[str, object]", value)
    keys = frozenset(o)
    if not keys or not (keys <= frozenset({"add", "remove"}) or keys == frozenset({"set"})):
        return _bad(f"{what} is an object with add and remove, or set")
    lists: dict[str, frozenset[str]] = {}
    for k, items in o.items():
        if not isinstance(items, list):
            return _bad(f"{what}.{k} must be a list")
        names = cast("list[object]", items)
        if not all(isinstance(t, str) and tr.TAG.fullmatch(t) for t in names) or len(set(names)) != len(names):
            return _bad(f"each of {what}.{k} must be a name of letters, digits and - _ / ., once")
        lists[k] = frozenset(cast("list[str]", names))
    if "set" in lists:
        return Names(lists["set"], frozenset(), frozenset())
    add, remove = lists.get("add", frozenset()), lists.get("remove", frozenset())
    if add & remove:
        return _bad(f"a name is added and removed in one change of {what}")
    return Names(None, add, remove)


def _meta_ops(value: object) -> tuple[MetaOp, ...] | se.Refusal:
    if not isinstance(value, list):
        return _bad("meta must be a list")
    ops: list[MetaOp] = []
    for i, item in enumerate(cast("list[object]", value)):
        if not isinstance(item, dict):
            return _bad(f"meta item {i} must be an object")
        o = cast("dict[str, object]", item)
        keys = frozenset(o)
        if keys not in (frozenset({"set", "kind", "value"}), frozenset({"remove"})):
            return _bad(f"meta item {i} is {{set, kind, value}} or {{remove}}")
        key = o.get("set", o.get("remove"))
        if not isinstance(key, str) or not mv.KEY.fullmatch(key):
            return _bad(f"meta item {i}: a key is a Beancount metadata key")
        if (refused := mv.key_refusal(key)) is not None:
            return refused
        if "remove" in o:
            ops.append(MetaOp(key, None, None))
            continue
        v = mv.value_of(o["kind"], o["value"])
        if isinstance(v, se.Refusal):
            return v
        ops.append(MetaOp(key, v, cast("str", o["kind"])))
    keys_set = {op.key for op in ops if op.value is not None}
    keys_removed = {op.key for op in ops if op.value is None}
    if keys_set & keys_removed:
        return _bad("a key is set and removed in one edit")
    return tuple(ops)


def _target(value: object) -> tuple[bk.Ref, str | None] | se.Refusal:
    if not isinstance(value, dict) or frozenset(cast("dict[str, object]", value)) != TARGET_KEYS:
        return _bad("a target is {id, content_hash, base}")
    o = cast("dict[str, object]", value)
    tid, chash, base = o["id"], o["content_hash"], o["base"]
    if not isinstance(tid, str):
        return _bad("a target's id is text")
    if not isinstance(chash, str) or not _DIGEST.fullmatch(chash):
        return _bad("a target's content_hash is 64 lower-case hex digits")
    if base is not None and not (isinstance(base, str) and _DIGEST.fullmatch(base)):
        return _bad("a target's base is 64 lower-case hex digits, or null (the row had no key digest)")
    return bk.Ref(tid, chash), base


def _edit(i: int, value: object) -> Edit | se.Refusal:
    if not isinstance(value, dict):
        return _bad(f"edit {i} must be an object")
    o = cast("dict[str, object]", value)
    keys = frozenset(o)
    if "target" not in keys or not keys - {"target"} or not keys - {"target"} <= FIELDS:
        return _bad(f"edit {i} has a target and at least one of {', '.join(sorted(FIELDS))}")
    target = _target(o["target"])
    if isinstance(target, se.Refusal):
        return target
    day: datetime.date | None = None
    if "date" in o:
        date = o["date"]
        if not isinstance(date, str) or not tr.DATE.fullmatch(date):
            return _bad("date must be YYYY-MM-DD")
        try:
            day = datetime.date.fromisoformat(date)
        except ValueError:
            return _bad("date must be a real date")
    flag = o.get("flag")
    if "flag" in o and flag not in FLAGS:
        return _bad("flag must be one character Beancount reads as a transaction's flag")
    payee = o.get("payee")
    if "payee" in o and not (payee is None or _text_ok(payee)):
        return _bad("payee is null or text without invisible characters")
    narration = o.get("narration")
    if "narration" in o and not _text_ok(narration):
        return _bad("narration is text without invisible characters")
    tags = _names(o["tags"], "tags") if "tags" in o else None
    if isinstance(tags, se.Refusal):
        return tags
    links = _names(o["links"], "links") if "links" in o else None
    if isinstance(links, se.Refusal):
        return links
    meta = _meta_ops(o["meta"]) if "meta" in o else ()
    if isinstance(meta, se.Refusal):
        return meta
    ops = pe.ops_of(o["postings"]) if "postings" in o else ()
    if isinstance(ops, se.Refusal):
        return ops
    return Edit(
        target[0],
        target[1],
        day,
        cast("str | None", flag),
        "payee" in o,
        cast("str | None", payee),
        cast("str | None", narration),
        tags,
        links,
        meta,
        ops,
    )


@dataclass(frozen=True, slots=True)
class Delete:
    ref: bk.Ref
    base: str | None


@dataclass(frozen=True, slots=True)
class Added:
    """A transaction to add: the checked request and its text, read back by Beancount (`txn_build.build`)."""

    txn: txn_build.Txn
    text: str


@dataclass(frozen=True, slots=True)
class Request:
    edits: tuple[Edit, ...] = ()
    deletes: tuple[Delete, ...] = ()
    adds: tuple[Added, ...] = ()


REQUEST_KEYS: Final = frozenset({"edits", "deletes", "adds"})


def _list(value: Mapping[str, object], key: str) -> list[object] | se.Refusal:
    items = value.get(key, [])
    if not isinstance(items, list):
        return _bad(f"{key} must be a list")
    return cast("list[object]", items)


def request_of(value: Mapping[str, object], root: str) -> Request | se.Refusal:
    """The request, checked for its shape (the module's rules up to Beancount's reading of each entry); each add is
    built and read back as the file `root` (`txn_build.build`; where it lands is `route_insert`'s)."""
    if not value or not frozenset(value) <= REQUEST_KEYS:
        return _bad("the request is {edits?, deletes?, adds?}, at least one item in all")
    lists = {k: _list(value, k) for k in REQUEST_KEYS}
    for items in lists.values():
        if isinstance(items, se.Refusal):
            return items
    got = cast("dict[str, list[object]]", lists)
    if not any(got.values()):
        return _bad("the request is {edits?, deletes?, adds?}, at least one item in all")
    edits: list[Edit] = []
    for i, item in enumerate(got["edits"]):
        made = _edit(i, item)
        if isinstance(made, se.Refusal):
            return made
        edits.append(made)
    deletes: list[Delete] = []
    for item in got["deletes"]:
        target = _target(item)
        if isinstance(target, se.Refusal):
            return target
        deletes.append(Delete(*target))
    adds: list[Added] = []
    for item in got["adds"]:
        built = txn_build.build(item, root)
        if isinstance(built, se.Refusal):
            return built
        adds.append(Added(*built))
    return Request(tuple(edits), tuple(deletes), tuple(adds))


# ---- what is wanted of one entry -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Plugged:
    """Tags or links whose loaded state differs from the written entry's (`differ`: a plugin added or took them), with
    the ones of those every loaded transaction shows (`every`) and the ones none shows (`none`)."""

    differ: frozenset[str]
    every: frozenset[str]
    none: frozenset[str]

    @classmethod
    def of(cls, written: frozenset[str], views: Sequence[frozenset[str]]) -> Plugged:
        differ: frozenset[str] = frozenset[str]().union(*(v ^ written for v in views))
        return cls(
            differ,
            frozenset(n for n in differ if all(n in v for v in views)),
            frozenset(n for n in differ if not any(n in v for v in views)),
        )

    def allows(self, change: Names | None) -> bool:
        """Whether `change` leaves every such name as the user sees it (adding one shown, removing one not shown, a
        whole set that keeps each as shown): then it changes nothing of them, and they stay as written."""
        if change is None:
            return True
        if change.replace is not None:
            return all(
                (n in change.replace and n in self.every) or (n not in change.replace and n in self.none)
                for n in self.differ
            )
        return (change.add & self.differ) <= self.every and (change.remove & self.differ) <= self.none


@dataclass(frozen=True, slots=True)
class Given:
    """What a plugin gives the loaded transaction(s) beyond the written entry (S0330 round 1, F1): the user sees the
    loaded transaction, the producer edits the written one, so a change of a name or key whose loaded state differs
    from the written one would be answered falsely ("already as asked") or undone by the plugin. Such a change is
    refused `target_not_editable` (`GIVEN`), the same rule as a name only `pushtag` gives; a request that leaves it as
    the user sees it (adding a tag the plugin shows, removing a key no loaded transaction shows) changes nothing of
    it. A key's states are compared as the mirror shows them (`BookedTxn.meta`, `targets.meta_shown`)."""

    tags: Plugged
    links: Plugged
    keys: frozenset[str]  # metadata keys whose loaded value differs from the written one
    shown_keys: frozenset[str]  # of those, the ones a loaded transaction shows
    postings_written: bool  # every loaded transaction's postings are the written ones as booked (S1010)

    @classmethod
    def of(cls, entry: port.Transaction, views: Sequence[bk.BookedTxn]) -> Given:
        meta = targets.meta_shown(entry)
        names = set(meta).union(*(v.meta for v in views)) - entry_keys.LOCATION
        missing = object()
        keys = frozenset(k for k in names if any(v.meta.get(k, missing) != meta.get(k, missing) for v in views))
        return cls(
            Plugged.of(frozenset(entry.tags or ()), [frozenset(v.tags) for v in views]),
            Plugged.of(frozenset(entry.links or ()), [frozenset(v.links) for v in views]),
            keys,
            frozenset(k for k in keys if any(k in v.meta for v in views)),
            all(targets.postings_as_written(entry, v.postings) for v in views),
        )

    def allows(self, edit: Edit) -> bool:
        if not (self.tags.allows(edit.tags) and self.links.allows(edit.links)):
            return False
        return all(op.key not in self.keys or (op.value is None and op.key not in self.shown_keys) for op in edit.meta)


@dataclass
class Wanted:
    """The entry as the edits leave it, as Beancount would read its file (`pushtag` and `pushmeta` included)."""

    date: datetime.date
    flag: str
    payee: str | None
    narration: str
    tags: set[str]
    links: set[str]
    meta: dict[str, object]  # without its location; the order Beancount gives (new keys last)
    given: Given
    postings: pe.Wanted
    kinds: dict[str, str] = field(default_factory=dict[str, str])

    @classmethod
    def of(cls, located: targets.Located) -> Wanted:
        e = located.entry
        meta = {k: v for k, v in (e.meta or {}).items() if k not in entry_keys.LOCATION}
        given = Given.of(e, located.shown)
        legs = pe.Wanted(len(e.postings))
        return cls(e.date, str(e.flag), e.payee, str(e.narration), set(e.tags), set(e.links), meta, given, legs)

    def fold(self, edit: Edit) -> se.Refusal | None:
        """The edit applied after the ones before it; an edit of a name or key a plugin gives refuses (`Given`), and
        so does a posting edit of a transaction whose postings a plugin changes (`POSTINGS_GIVEN`)."""
        if edit.postings and not self.given.postings_written:
            return se.Refusal(se.Reason.NOT_EDITABLE, None, POSTINGS_GIVEN)
        if (refused := self.postings.fold(edit.postings)) is not None:
            return refused
        if not self.given.allows(edit):
            return se.Refusal(se.Reason.NOT_EDITABLE, None, GIVEN)
        if edit.date is not None:
            self.date = edit.date
        if edit.flag is not None:
            self.flag = edit.flag
        if edit.payee_given:
            self.payee = edit.payee
        if edit.narration is not None:
            self.narration = edit.narration
        if edit.tags is not None:
            self.tags = edit.tags.applied(self.tags, self.given.tags.differ)
        if edit.links is not None:
            self.links = edit.links.applied(self.links, self.given.links.differ)
        for op in edit.meta:
            if op.key in self.given.keys:
                continue  # `allows`: removing a key no loaded transaction shows changes nothing
            if op.value is None:
                self.meta.pop(op.key, None)
            elif op.key not in self.meta or not et.same(self.meta[op.key], op.value.read):
                self.meta[op.key] = op.value.read
                self.kinds[op.key] = op.value.text
        return None


def _expected(
    e: port.Transaction, asked: Mapping[str, object], removed: set[str], added: Mapping[str, object]
) -> port.Transaction:
    """`e` with the `asked` fields (those the edits change); its metadata as Beancount's builder orders it (location,
    pushed, then written keys: a changed key keeps its place, a new key comes last), `removed` keys gone and `added`
    ones set."""
    meta = dict(e.meta or {})
    for k in removed:
        meta.pop(k, None)
    for k, v in added.items():
        meta[k] = v
    return e._replace(meta=meta, **asked)


# ---- the entry's text ----------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Item:
    """One metadata line of the transaction (before its first posting): its key as written, where its lines start and
    end, where its colon ends, and where its value's tokens start and end (both the colon's end when it has none)."""

    spelling: str
    line_start: int
    colon_end: int
    value_start: int
    value_end: int
    line_end: int
    indent: str


@dataclass(frozen=True, slots=True)
class Text:
    head: et.Line
    items: tuple[Item, ...]  # the transaction's own metadata lines
    name_lines: tuple[et.Line, ...]  # lines holding only tags and links
    posting_indent: str | None
    postings: tuple[pe.Lines, ...] = ()  # each posting's line, to the end of its last metadata line


def read_text(text: str) -> Text:
    """The entry's lines (the module's "The splice"); a shape this producer does not splice: `NotEditable`."""
    ls = et.lines(text)
    head = ls[0]
    if not _HEAD.fullmatch(" ".join(t.kind for t in head.body)):
        raise et.NotEditable(FIRST_LINE)
    items: list[Item] = []
    names: list[et.Line] = []
    legs: list[pe.Lines] = []
    posting_indent: str | None = None
    for line in ls[1:]:
        body = line.body
        if not body:
            continue  # a comment, or only whitespace
        if all(t.kind in ("TAG", "LINK") for t in body):
            names.append(line)
            continue
        if body[0].kind == "KEY":
            if len(body) < 2 or body[1].kind != "COLON":
                raise et.NotEditable(META_LINE)
            if posting_indent is None:
                values = body[2:]
                start = values[0].start if values else body[1].end
                end = values[-1].end if values else body[1].end
                items.append(
                    Item(cast("str", body[0].value), line.start, body[1].end, start, end, line.end, line.indent)
                )
            else:  # a posting's own metadata: the posting's lines reach to its end
                legs[-1] = pe.Lines(legs[-1].line, line.end)
            continue
        if posting_indent is None:
            posting_indent = line.indent
        legs.append(pe.Lines(line, line.end))
    return Text(head, tuple(items), tuple(names), posting_indent, tuple(legs))


def _only(text: Text, key: str) -> Item | None:
    """The transaction's metadata line of `key` (Beancount refuses a key written twice on one entry: a parser error,
    so `locate` refuses such an entry before this reads it)."""
    return next((i for i in text.items if i.spelling == key), None)


@dataclass
class _Plan:
    pieces: list[et.Piece] = field(default_factory=list[et.Piece])
    added: list[str] = field(default_factory=list[str])  # new metadata lines, without their indent and line end


def _strings(text: Text, old: port.Transaction, w: Wanted, plan: _Plan) -> None:
    """The payee and narration strings: each kept as written unless asked otherwise (the module's "The splice")."""
    head = text.head.body
    strings = [t for t in head if t.kind == "STRING"]
    payee_tok = strings[0] if len(strings) == 2 else None
    narration_tok = strings[-1] if strings else None
    if w.payee == old.payee and w.narration == old.narration:
        return
    if narration_tok is None:  # no string written: both go after the flag
        texts = ([tr.quoted(w.payee)] if w.payee is not None else []) + [tr.quoted(w.narration)]
        plan.pieces.append(et.Piece(head[1].end, head[1].end, " " + " ".join(texts)))
        return
    if w.payee != old.payee:
        if payee_tok is not None and w.payee is None:
            plan.pieces.append(et.Piece(payee_tok.start, narration_tok.start, ""))
        elif payee_tok is not None:
            plan.pieces.append(et.Piece(payee_tok.start, payee_tok.end, tr.quoted(cast("str", w.payee))))
        else:
            quoted = tr.quoted(cast("str", w.payee))
            plan.pieces.append(et.Piece(narration_tok.start, narration_tok.start, quoted + " "))
    if w.narration != old.narration:
        plan.pieces.append(et.Piece(narration_tok.start, narration_tok.end, tr.quoted(w.narration)))


def _names_change(
    text: Text,
    kind: str,
    file_held: set[str],
    written: set[str],
    wanted: set[str],
    plan: _Plan,
    pushed: Callable[[], frozenset[str]],
) -> tuple[set[str], set[str]]:
    """The tags (`kind` TAG) or links (LINK) the edit removes from the first line and the ones it adds there; a name
    to remove that is not written on the first line, or that a push gives too, refuses (`NotEditable`)."""
    remove = file_held - wanted
    add = wanted - file_held
    for name in remove:
        if name not in written:
            raise et.NotEditable(PUSHED)
        if name in pushed():
            raise et.NotEditable(PUSHED_TOO)
        if any(t.kind == kind and t.value == name for line in text.name_lines for t in line.body):
            raise et.NotEditable(NAME_LINE)
    head = text.head.body
    for i, t in enumerate(head):
        if t.kind == kind and t.value in remove:
            plan.pieces.append(et.Piece(head[i - 1].end, t.end, ""))
    return remove, add


def _value_piece(item: Item, written: str) -> et.Piece:
    if item.value_start == item.value_end:
        return et.Piece(item.colon_end, item.colon_end, " " + written)
    return et.Piece(item.value_start, item.value_end, written)


def _metadata(
    text: Text, file_meta: Mapping[str, object], w: Wanted, plan: _Plan, pushed: Callable[[], frozenset[str]]
) -> tuple[set[str], dict[str, object]]:
    """The transaction's metadata lines: removed keys' lines go, changed values are spliced, new keys are added (the
    module's "The splice"); a key to remove that is not written on the entry, or that `pushmeta` gives too, refuses
    (`NotEditable`)."""
    removed = {k for k in file_meta if k not in w.meta}
    for k in sorted(removed):
        item = _only(text, k)
        if item is None:  # the file's parse holds it, the entry's text does not: `pushmeta` gives it
            raise et.NotEditable(PUSHED)
        if k in pushed():
            raise et.NotEditable(PUSHED_TOO)
        plan.pieces.append(et.Piece(item.line_start, item.line_end, ""))
    added: dict[str, object] = {}
    for k, v in w.meta.items():
        if k in file_meta and et.same(file_meta[k], v):
            continue
        item = _only(text, k)
        if item is not None:
            plan.pieces.append(_value_piece(item, w.kinds[k]))
        else:
            plan.added.append(f"{k}: {w.kinds[k]}")
        added[k] = v
    return removed, added


@dataclass(frozen=True, slots=True)
class Spliced:
    new: str  # the entry's new text, `\n` line ends
    alone: port.Transaction  # the old text's own reading, as the new text must read with the edit applied
    expected_alone: port.Transaction
    expected_file: port.Transaction
    expects: tuple[pe.Expect, ...] | None = None  # the postings as asked (None: no posting edit, all as they were)


def _alone(t: et.SpanText) -> tuple[port.Transaction, dict[int, port.WrittenPosting]]:
    read = pe.parse_alone(t.old, t.path)
    if read is None:  # never: `locate` read it alone
        raise et.NotEditable(ALONE)
    return read


def _no_push() -> tuple[frozenset[str], frozenset[str]]:
    return frozenset(), frozenset()


def pushes(
    snapshot: se.Snapshot, target: se.Target, among: Collection[int] = ()
) -> Callable[[], tuple[frozenset[str], frozenset[str]]]:
    """The tags and keys a push gives the target (`source_edit.pushed`), read only when asked (none when its file
    holds no `pushtag` or `pushmeta` word). `among`: the lines of the plan's other targets in the file, probed in the
    same parse and kept on the snapshot, so a bulk removal parses each file once (V2-2)."""

    def get() -> tuple[frozenset[str], frozenset[str]]:
        got = se.pushed(snapshot, target.path, target.lineno, among)
        if isinstance(got, se.Refusal):
            raise et.NotEditable(got.detail)
        return got

    return get


def splice(
    t: et.SpanText,
    file_entry: port.Transaction,
    w: Wanted,
    pushed: Callable[[], tuple[frozenset[str], frozenset[str]]] = _no_push,
) -> Spliced:
    """The entry's text with the wanted fields spliced in (the module's "The splice"), and what Beancount must read;
    `pushed`: the tags and keys a push gives the entry (`pushes`)."""
    text = read_text(t.old)
    alone, forms = _alone(t)
    plan = _Plan()
    head = text.head.body
    if w.date != file_entry.date:
        plan.pieces.append(et.Piece(head[0].start, head[0].end, w.date.isoformat()))
    if w.flag != file_entry.flag:
        plan.pieces.append(et.Piece(head[1].start, head[1].end, w.flag))
    _strings(text, file_entry, w, plan)
    tags_out, tags_in = _names_change(
        text, "TAG", set(file_entry.tags), set(alone.tags), w.tags, plan, lambda: pushed()[0]
    )
    links_out, links_in = _names_change(text, "LINK", set(file_entry.links), set(alone.links), w.links, plan, frozenset)
    new_names = [f"#{t}" for t in sorted(tags_in)] + [f"^{link}" for link in sorted(links_in)]
    if new_names:
        plan.pieces.append(et.Piece(text.head.last, text.head.last, " " + " ".join(new_names)))
    file_meta = {k: v for k, v in (file_entry.meta or {}).items() if k not in entry_keys.LOCATION}
    removed, added = _metadata(text, file_meta, w, plan, lambda: pushed()[1])
    if plan.added:
        at = text.items[-1].line_end if text.items else text.head.end
        indent = text.items[0].indent if text.items else (text.posting_indent or "  ")
        plan.pieces.append(et.Piece(at, at, "".join(f"{indent}{line}\n" for line in plan.added)))
    expects: list[pe.Expect] | None = None
    if w.postings.touched():
        indent = text.posting_indent or (text.items[0].indent if text.items else "  ")
        legs, expects = pe.splice(t.old, text.postings, alone, forms, w.postings, indent)
        plan.pieces += legs
    new = et.spliced(t.old, plan.pieces)
    asked = {
        name: value
        for name, value, before in (
            ("date", w.date, file_entry.date),
            ("flag", w.flag, file_entry.flag),
            ("payee", w.payee, file_entry.payee),
            ("narration", w.narration, file_entry.narration),
        )
        if value != before
    }  # a field not asked keeps its own reading (a string over two lines of a CRLF file holds `\r\n` in the file's)
    expected_alone = _expected(alone, asked, removed, added)._replace(
        tags=frozenset((set(alone.tags) - tags_out) | tags_in),
        links=frozenset((set(alone.links) - links_out) | links_in),
    )
    expected_file = _expected(file_entry, asked, removed, added)._replace(
        tags=frozenset(w.tags), links=frozenset(w.links)
    )
    return Spliced(new, alone, expected_alone, expected_file, None if expects is None else tuple(expects))


def reads_back(new: str, path: str, made: Spliced) -> tuple[port.Transaction, pe.Forms] | None:
    """Beancount's parse of the new text alone (with how its postings were written), when it is one transaction,
    with no error, whose key is the expected one's; with a posting edit, its fields' key is the expected one's and its
    postings are the asked ones as Beancount's parser received them (`postings.reads_as`). None otherwise."""
    read = pe.parse_alone(new, path)
    if read is None:
        return None
    got, forms = read
    if made.expects is None:
        return read if entry_keys.entry_key(got) == entry_keys.entry_key(made.expected_alone) else None
    head = entry_keys.entry_key(got._replace(postings=[]))
    if head != entry_keys.entry_key(made.expected_alone._replace(postings=[])):
        return None
    return read if pe.reads_as(got, forms, made.expects) else None


# ---- whole-entry edits only ----------------------------------------------------------------------------------------


def whole_entry_only(snapshot: se.Snapshot, plan: se.EditPlan) -> se.Refusal | None:
    """R2-T15, BL-0471 (2): every edit of `plan` is an `Insert`, or a `Replace` or `Delete` whose span is exactly its
    entry's span as `locate` finds it in `snapshot` (never a token edit, a `Restore`, a narrowed span or one that
    joins two entries); else refused `span_not_whole_entry`."""
    for edit in plan.edits:
        if isinstance(edit, se.Insert):
            continue
        if not isinstance(edit, se.Replace | se.Delete):
            return se.Refusal(se.Reason.NOT_WHOLE, se.edit_path(edit), "txn.batch edits only whole entries")
        if se.locate(snapshot, edit.span.target) != edit.span:
            return se.Refusal(se.Reason.NOT_WHOLE, edit.span.target.path, "an edit's span is not its whole entry")
    return None


# ---- the producer --------------------------------------------------------------------------------------------------


def _accounts(snapshot: se.Snapshot, r: Request, root: str) -> se.Refusal | None:
    """Each `account` value is an account under the ledger's own root names (`grammar.parse_account`, EP-23)."""
    names = [op.value.text for e in r.edits for op in e.meta if op.kind == "account" and op.value is not None]
    names += [name for e in r.edits for name in pe.accounts_of(e.postings)]
    names += [p.account for add in r.adds for p in add.txn.postings]
    names += [name for add in r.adds for name in add.txn.meta_accounts]  # S1011 F4: as an edit's
    if not names:
        return None
    parsed = snapshot.parsed(root)
    if isinstance(parsed, se.Refusal):
        return parsed
    roots = grammar.account_roots(parsed.options)
    for name in names:
        if isinstance(grammar.parse_account(name, roots), grammar.Invalid):
            return _bad("an account value is an account name under the ledger's roots")
    return None


def _identity_removed(found: targets.Located, wanted: Wanted) -> se.Refusal | None:
    """B-J19, INV-21 (c): a written posting removed while it carries an identity key (an imported line's anchor
    posting carries `import-key`, ADR-0026) would leave the transaction in the ledger without its key: refused
    `identity_key`. Deleting the whole transaction takes its keys with it and is not refused."""
    for i in sorted(wanted.postings.removed):
        meta = found.entry.postings[i].meta or {}
        if any(k in IDENTITY_KEYS for k in meta):
            return se.Refusal(se.Reason.IDENTITY_KEY, None, "a posting carrying an identity key is never removed")
    return None


BOTH: Final = "a transaction is both edited and deleted in one request: send its delete alone"
TWICE: Final = "a transaction is deleted twice in one request"


def produce(
    snapshot: se.Snapshot, request: Mapping[str, object], root: str, lookup: bk.Lookup
) -> sd.Produced | se.Refusal:
    """The plan and the intended change of the edits, deletes and adds (the module's docstring)."""
    r = request_of(request, root)
    if isinstance(r, se.Refusal):
        return r
    if (refused := _accounts(snapshot, r, root)) is not None:
        return refused
    refs = {e.ref for e in r.edits} | {d.ref for d in r.deletes}
    rows: Mapping[bk.Ref, tuple[bk.BookedTxn, ...]] | None = lookup(refs) if refs else {}
    if rows is None:
        return se.Refusal(se.Reason.TARGETS_UNREAD, None, "the published mirror's transactions could not be read")
    located: dict[se.Target, tuple[targets.Located, str | None, Wanted]] = {}
    for e in r.edits:
        found = targets.resolve(snapshot, e.base, rows.get(e.ref, ()))
        if isinstance(found, se.Refusal):
            return found
        held = located.get(found.target)
        if held is None:
            held = located[found.target] = (found, e.base, Wanted.of(found))
        elif held[1] != e.base:  # never by `resolve`: both are its digest; kept as the rule's own check
            return se.Refusal(se.Reason.TARGET_CHANGED, found.target.path, "two edits of one entry read it apart")
        if (refused := held[2].fold(e)) is not None:
            return se.Refusal(refused.reason, found.target.path, refused.detail)
    deleted: dict[se.Target, targets.Located] = {}
    for d in r.deletes:
        found = targets.resolve(snapshot, d.base, rows.get(d.ref, ()))
        if isinstance(found, se.Refusal):
            return found
        if found.target in located:
            return se.Refusal(se.Reason.BAD_REQUEST, found.target.path, BOTH)
        if found.target in deleted:
            return se.Refusal(se.Reason.BAD_REQUEST, found.target.path, TWICE)
        deleted[found.target] = found
    edits: list[se.Edit] = []
    intents: list[sd.Replacement] = []
    lines: dict[str, list[int]] = {}
    for target in located:
        lines.setdefault(target.path, []).append(target.lineno)
    for target, (found, _, wanted) in located.items():
        if (refused := wanted.postings.refusal()) is not None:
            return se.Refusal(refused.reason, target.path, refused.detail)
        if (refused := _identity_removed(found, wanted)) is not None:
            return se.Refusal(refused.reason, target.path, refused.detail)
        span = se.locate(snapshot, target)
        if isinstance(span, se.Refusal):
            return span
        try:
            t = et.span_text(snapshot, span)
            made = splice(t, found.entry, wanted, pushes(snapshot, target, lines[target.path]))
        except et.NotEditable as e:
            return se.Refusal(se.Reason.NOT_EDITABLE, target.path, f"the transaction's text: {e}")
        if made.new == t.old:
            continue
        if made.expects is not None and (shape := pe.shape_refusal(made.expects)) is not None:
            return se.Refusal(shape.reason, target.path, shape.detail)  # S1079: its reason, before the read-back
        reading = reads_back(made.new, t.path, made)
        if reading is None:
            return _bad("Beancount does not read the text as the requested edit")
        read = reading[0]
        if made.expects is not None and (why := pe.booking_refusal(read)) is not None:
            return se.Refusal(se.Reason.BAD_REQUEST, target.path, why)
        expected_file = made.expected_file
        if made.expects is not None:  # the postings as Beancount read them, each held to the asked one above
            expected_file = expected_file._replace(postings=pe.file_postings(read.postings, found.entry, made.expects))
        if entry_keys.key_of_text(made.new.replace("\n", t.newline), target.path) is None:
            return _bad("Beancount does not read the text in the file's line endings as one entry")
        edits.append(se.Replace(span, made.new))
        intents.append(sd.Replacement(target, entry_keys.entry_key(found.entry), entry_keys.entry_key(expected_file)))
    removals: list[sd.Removal] = []
    for target, found in deleted.items():
        span = se.locate(snapshot, target)
        if isinstance(span, se.Refusal):
            return span
        edits.append(se.Delete(span))
        removals.append(sd.Removal(target, entry_keys.entry_key(found.entry)))
    inserts: list[sd.Insertion] = []
    for add in r.adds:
        insert = se.route_insert(snapshot, add.text, root)
        if isinstance(insert, se.Refusal):
            return insert
        key = entry_keys.key_of_text(add.text, insert.path)
        if key is None:  # never: the text was read back alone as one transaction
            return _bad("the text does not parse as one entry in its file")
        edits.append(insert)
        inserts.append(sd.Insertion(insert.path, key))
    if not edits:
        return se.Refusal(se.Reason.NOTHING_TO_CHANGE, None, "the transactions already are as asked")
    plan = se.EditPlan.of(snapshot, {se.edit_path(x) for x in edits}, edits)
    if (refused := whole_entry_only(snapshot, plan)) is not None:
        return refused
    intent = sd.IntendedChange(inserts=tuple(inserts), replaces=tuple(intents), removes=tuple(removals))
    return sd.Produced(plan, intent)
