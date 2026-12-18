"""What a prepared plan does to the books, read from the contract's own load of the candidate (protocol v3;
shared-layer §2.4 item 1; S0235). Pure: it reads only what it is given.

- **`net_effect`**: per account and commodity, how much the balance changes if the plan is saved: the sum of the
  posting units over **every** transaction of the candidate's load, minus the same sum over the baseline generation's
  postings (the published mirror's `m_postings`, `mirror.store.SqliteStore.sums`), zero changes left out, ordered
  by account then commodity. The whole ledger is summed, not only the planned entries, so what Beancount itself
  changes as a result is counted too. Example: adding a 45.00 USD dinner paid by card gives `Expenses:Food +45.00
  USD` and `Liabilities:Card -45.00 USD`; if the dinner is dated before a `pad` and the `balance` it pads to, the pad's
  own transaction changes by 45.00 USD as well, and its two accounts are listed (shared-layer §3.4). Every sum is in
  the mirror's exact context (`rows.EXACT`: 64 digits, a result that would round raises), so the numbers are exact or
  there are none (the contract's step refuses, INV-06, INV-22). A posting without units, or with a number that is not
  a `Decimal`, counts on neither side, as the mirror stores no amount for it.
- **`entries`** (protocol v6, S0268; BL-0401's engine half): every transaction the plan adds, removes or changes, with
  a changed entry's values before. Exactly the plan's intended change (`semantic_diff.IntendedChange`), which step 2
  has already held the text to: each `Removal` is one `removed` entry, each `Replacement` one `changed` entry, each
  `Insertion` one `added` entry; nothing Beancount derives from them (a `pad`'s amount, a lot a later sale books
  against), which shows in `net_effect` only (S0235). An undo's plan holds removals and insertions only, so its edit
  of a transaction is a removed and an added row (owner, 2026-12-08: "Removed + Added rows").
  - *Old values* (a removed entry, a changed entry's before): the parsed entry at the target's line of the text before
    (step 1's parse), shown as the baseline generation booked it: the one loaded transaction whose `postings` rows
    carry the digest of the target's key and whose metadata names the target's file and line (`Booked`, read from the
    published generation the preview pinned, `mirror.store.SqliteStore.booked`), with its `content_hash`. None or
    several there (a plugin dropped or copied it; a `lineno:` metadata line, `entry_keys`' stated limit; a transaction
    without postings, which has no rows): the parsed fields and postings, the hash None. Each side is a `Seen`: as
    written, and as the books hold it when they hold exactly one.
  - *New values* (an added entry, a changed entry's after): the entries of the candidate whose content a splice's new
    text touches (`source_edit.touches`, the rule `undo` uses for its insertions), each shown as the candidate's load
    booked it at its place (`rows.place`) with its `content_hash`, or parsed with no hash when no single loaded
    transaction stands there. A replacement's new entry is the one entry its own edits' splices touch; the rest are
    the insertions. Found entries that are not the intent's (by key) raise `ValueError` (the contract's step refuses).
  - *Changed:* the fields `FIELDS` compared exactly, **like for like** (`like_for_like`; S0268 round 1, RT-1): booked
    with booked when both sides have one, else both as written, so a plugin that copies or drops the entry on one side
    never shows a change the text did not make (an amount Beancount filled in against one left out). `Old.changed`
    names those that differ, in that order, and only they hold their value before; the entry is shown as the side
    compared (written: no hash).
  - **Exact or absent** (owner, 2026-12-08, policies 1 and 4): None, never a cut list, when the plan touches an entry
    that is not a transaction; when a changed entry differs in no field of `FIELDS` (a price, a cost or metadata
    only); when a removed and an added entry show the same in every field of `FIELDS`, compared like for like
    (`shows_the_same`; round 1, F1: the undo of such an edit, or of a move, whose two rows would look alike); or when
    the plan removes or replaces and the baseline's rows were not read (`booked` None). How large a list may be is the
    protocol's and the sidecar's (policy 3, round 1 F5: by its bytes, `protocol.preview.MAX_LIST_BYTES`, and the
    change's record, the sidecar's `app.workspaces.records`), never a number of entries.
  - *Order:* by file path, then line (a removed entry by its line before; an added or changed one by its line after).

**Stated limits** (S0235 round 1, the verifier's questions): `net_effect` is the whole ledger's difference, so a plugin
whose output depends on something other than the entries (the date it runs, as a forecast plugin's) can show changes
the plan did not cause; and each delta keeps the scale its sum has, so two legs of one transaction can show different
scales (`45.00` and `-45` when the other leg was written `-45`).
"""

from __future__ import annotations

import datetime
import json
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, cast

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.mirror.core import rows

type Sums = dict[tuple[str, str], Decimal]
type Change = Literal["added", "changed", "removed"]

FIELDS: Final[tuple[str, ...]] = ("date", "flag", "payee", "narration", "tags", "links", "postings")
"""The fields of an entry the list shows and compares, in the order `Old.changed` names them (the trail's
`OLD_FIELDS`, S0256)."""


@dataclass(frozen=True, slots=True)
class Delta:
    """One account's change in one commodity, in the mirror's plain notation (`rows.number`)."""

    account: str
    commodity: str
    delta: str


@dataclass(frozen=True, slots=True)
class Leg:
    """One posting of an added transaction: its account, and its units' number (`rows.number`) and commodity, None
    when it has none."""

    account: str
    amount: str | None
    commodity: str | None


@dataclass(frozen=True, slots=True)
class Old:
    """A changed entry's values before: `changed` names the fields of `FIELDS` that differ (never none), in that
    order; only those hold a value (a payee that was none is `changed` with "payee" and `payee` None)."""

    changed: tuple[str, ...]
    date: datetime.date | None = None
    flag: str | None = None
    payee: str | None = None
    narration: str | None = None
    tags: tuple[str, ...] | None = None
    links: tuple[str, ...] | None = None
    postings: tuple[Leg, ...] | None = None


@dataclass(frozen=True, slots=True)
class Entry:
    """A transaction the plan adds, removes or changes (the module's docstring): a removed entry's fields are its
    values before and its `key_digest` the digest of its key before; an added or changed entry's are its values after.
    `old` is a changed entry's values before, None otherwise."""

    change: Change
    key_digest: str
    content_hash: str | None
    date: datetime.date
    flag: str
    payee: str | None
    narration: str
    tags: tuple[str, ...]
    links: tuple[str, ...]
    postings: tuple[Leg, ...]
    old: Old | None = None


@dataclass(frozen=True, slots=True)
class Booked:
    """A loaded transaction as the baseline generation holds it (its `postings` rows): the `filename` and `lineno` its
    metadata names, its content hash and its fields as the mirror shows them."""

    filename: object
    lineno: object
    content_hash: str
    date: datetime.date
    flag: str
    payee: str | None
    narration: str
    tags: tuple[str, ...]
    links: tuple[str, ...]
    postings: tuple[Leg, ...]


type Baseline = Mapping[str, Sequence[Booked]]
"""The baseline's booked transactions by the digest of their parsed key (the mirror's `transaction_key_digest`)."""


@dataclass(frozen=True, slots=True)
class Shown:
    """An entry's fields the list shows and compares (`FIELDS`)."""

    date: datetime.date
    flag: str
    payee: str | None
    narration: str
    tags: tuple[str, ...]
    links: tuple[str, ...]
    postings: tuple[Leg, ...]


@dataclass(frozen=True, slots=True)
class Seen:
    """One side of a listed entry: the digest of its key, its fields as written (`parsed`), and as the books hold it
    (`booked`: the baseline's booked transaction before, the candidate's loaded one after) when exactly one stands at
    its place, with that one's content hash (None otherwise)."""

    digest: str
    parsed: Shown
    booked: Shown | None = None
    content_hash: str | None = None

    @property
    def shown(self) -> Shown:
        """As the list shows the side alone: booked when the books hold one, else as written."""
        return self.parsed if self.booked is None else self.booked


def like_for_like(a: Seen, b: Seen) -> tuple[Shown, Shown]:
    """Two sides to compare from the same source (S0268 round 1, RT-1): booked with booked when both have one, else
    both as written."""
    if a.booked is not None and b.booked is not None:
        return a.booked, b.booked
    return a.parsed, b.parsed


def shows_the_same(removed: Sequence[Seen], added: Sequence[Seen]) -> bool:
    """Whether some removed entry and some added entry are equal in every field of `FIELDS`, compared like for like
    (S0268 round 1, F1; owner, 2026-12-08, policy 4: no list when only what the table does not show changes). Example:
    the undo of an edit that only added a `memo:` line removes the transaction with the memo and adds it back without:
    two rows that would look alike. A pair that differs in any one field never counts."""
    booked_added = {a.booked for a in added if a.booked is not None}
    every_parsed = {a.parsed for a in added}
    unbooked_parsed = {a.parsed for a in added if a.booked is None}
    for r in removed:
        if r.booked is None:
            if r.parsed in every_parsed:
                return True
        elif r.booked in booked_added or r.parsed in unbooked_parsed:
            return True
    return False


def _units(p: port.Posting) -> tuple[str, Decimal] | None:
    """The posting's commodity and number when it has a `Decimal` number (what the mirror stores as its amount)."""
    number = getattr(p.units, "number", None)
    currency = getattr(p.units, "currency", None)
    if not isinstance(number, Decimal) or not isinstance(currency, str):
        return None
    return currency, number


def add_to(into: Sums, account: str, currency: str, number: Decimal) -> None:
    """`into[(account, currency)] += number` in the exact context (raises one of `rows.ROUNDING` rather than round,
    a cut of trailing zeros included: S1016)."""
    key = (account, currency)
    into[key] = rows.EXACT.add(into.get(key, Decimal(0)), number)


def sums_of_rows(found: Iterable[tuple[object, object, object]]) -> Sums:
    """The baseline's sums from the mirror's `(account, currency, amount)` rows; a row without an amount counts
    nothing. A value that is not text raises `TypeError`, an amount that is not a number `decimal.InvalidOperation`."""
    out: Sums = {}
    for account, currency, amount in found:
        if amount is None:
            continue
        if not isinstance(account, str) or not isinstance(currency, str) or not isinstance(amount, str):
            msg = "a postings row that is not text"
            raise TypeError(msg)
        add_to(out, account, currency, rows.EXACT.create_decimal(amount))  # exact: `amount` is text (checked above)
    return out


def sums_of_entries(entries: Iterable[port.Directive]) -> Sums:
    """The candidate's sums: every posting of every loaded transaction, as `sums_of_rows` counts the mirror's."""
    out: Sums = {}
    for entry in entries:
        if not isinstance(entry, port.Transaction):
            continue
        for p in entry.postings:
            units = _units(p)
            if units is not None:
                add_to(out, p.account, units[0], units[1])
    return out


def net_effect(
    baseline: Mapping[tuple[str, str], Decimal], candidate: Mapping[tuple[str, str], Decimal]
) -> tuple[Delta, ...]:
    """Candidate minus baseline per account and commodity, the changed ones only, by account then commodity."""
    out: list[Delta] = []
    for account, currency in sorted(set(baseline) | set(candidate)):
        change = rows.EXACT.subtract(
            candidate.get((account, currency), Decimal(0)), baseline.get((account, currency), Decimal(0))
        )
        if not change.is_zero():
            out.append(Delta(account, currency, str(rows.number(change))))
    return tuple(out)


def _legs(t: port.Transaction) -> tuple[Leg, ...]:
    out: list[Leg] = []
    for p in t.postings:
        units = _units(p)
        out.append(Leg(p.account, None, None) if units is None else Leg(p.account, rows.number(units[1]), units[0]))
    return tuple(out)


def _shown(t: port.Transaction | Booked) -> Shown:
    if isinstance(t, Booked):
        return Shown(t.date, t.flag, t.payee, t.narration, t.tags, t.links, t.postings)
    return Shown(
        t.date,
        str(t.flag),
        t.payee,
        t.narration or "",
        tuple(sorted(t.tags or ())),
        tuple(sorted(t.links or ())),
        _legs(t),
    )


def _entry(change: Change, key: str, content_hash: str | None, shown: Shown, old: Old | None = None) -> Entry:
    s = shown
    return Entry(change, key, content_hash, s.date, s.flag, s.payee, s.narration, s.tags, s.links, s.postings, old)


def _listed(change: Change, side: Seen) -> Entry:
    """A removed or an added entry: one side, shown alone."""
    return _entry(change, side.digest, side.content_hash, side.shown)


def _changed(before: Seen, after: Seen) -> Entry | None:
    """A changed entry: its sides compared like for like, shown as the side after that was compared (with its hash
    only when booked); None when no field differs (policy 4)."""
    then, now = like_for_like(before, after)
    old = _old(then, now)
    if old is None:
        return None
    both = before.booked is not None and after.booked is not None
    return _entry("changed", after.digest, after.content_hash if both else None, now, old)


def _old(before: Shown, after: Shown) -> Old | None:
    """The fields that differ with their values before; None when none does (policy 4)."""
    changed = tuple(f for f in FIELDS if getattr(before, f) != getattr(after, f))
    return Old(changed, **{f: getattr(before, f) for f in changed}) if changed else None


def _text_list(value: object) -> tuple[str, ...]:
    items: object = json.loads(value, parse_float=Decimal) if isinstance(value, str) else None
    if not isinstance(items, list):
        msg = "a tags or links value that is not a list"
        raise TypeError(msg)
    texts = tuple(cast("list[object]", items))
    if not all(isinstance(x, str) for x in texts):
        msg = "a tags or links value that is not a list of text"
        raise TypeError(msg)
    return cast("tuple[str, ...]", texts)


def _place(meta: object) -> dict[str, object]:
    found: object = json.loads(meta, parse_float=Decimal) if isinstance(meta, str) else None
    return cast("dict[str, object]", found) if isinstance(found, dict) else {}


def booked_of_rows(found: Iterable[Sequence[object]]) -> dict[str, tuple[Booked, ...]]:
    """The baseline's booked transactions from the mirror's `postings` rows, in posting order: `(transaction_ordinal,
    transaction_key_digest, transaction_metadata_json, transaction_content_hash, transaction_date, transaction_flag,
    transaction_payee, transaction_narration, transaction_tags, transaction_links, account, amount, currency)`. A
    value of another shape raises `TypeError` or `ValueError` (the read then gives none)."""
    by_ordinal: dict[object, list[Sequence[object]]] = {}
    for row in found:
        by_ordinal.setdefault(row[0], []).append(row)
    out: dict[str, list[Booked]] = {}
    for group in by_ordinal.values():
        _, key, meta, content_hash, day, flag, payee, narration, tags, links = group[0][:10]
        if not all(isinstance(v, str) for v in (key, content_hash, day, flag, narration)) or not (
            payee is None or isinstance(payee, str)
        ):
            msg = "a postings row that is not text"
            raise TypeError(msg)
        place = _place(meta)
        legs: list[Leg] = []
        for row in group:
            if tuple(row[1:10]) != (key, meta, content_hash, day, flag, payee, narration, tags, links):
                msg = "the postings rows of one transaction disagree"
                raise ValueError(msg)
            account, amount, currency = row[10:13]
            if not isinstance(account, str) or not all(v is None or isinstance(v, str) for v in (amount, currency)):
                msg = "a posting that is not text"
                raise TypeError(msg)
            legs.append(Leg(account, cast("str | None", amount), cast("str | None", currency)))
        out.setdefault(str(key), []).append(
            Booked(
                place.get("filename"),
                place.get("lineno"),
                str(content_hash),
                datetime.date.fromisoformat(str(day)),
                str(flag),
                payee,
                str(narration),
                _text_list(tags),
                _text_list(links),
                tuple(legs),
            )
        )
    return {k: tuple(v) for k, v in out.items()}


def wanted(intent: sd.IntendedChange) -> frozenset[str]:
    """The digests of the entries the plan removes or replaces, whose booked values the list reads from the
    baseline."""
    return frozenset(entry_keys.digest(r.old) for r in [*intent.replaces, *intent.removes])


def _owners(plan: se.EditPlan, path: str) -> dict[tuple[int, int], int]:
    """The old range of each edit a replacement owns in `path` (a whole-entry replace or a token edit), by the line
    of the entry it replaces: the splice `apply_edits` made for an edit has that range."""
    out: dict[tuple[int, int], int] = {}
    for e in plan.edits:
        if isinstance(e, se.Replace) and e.span.target.path == path:
            out[(e.span.start, e.span.end)] = e.span.target.lineno
        elif isinstance(e, se.ReplaceToken) and e.span.target.path == path:
            out[(e.start, e.end)] = e.span.target.lineno
    return out


def _new_side(
    intent: sd.IntendedChange, plan: se.EditPlan, path: str, applied: se.Applied, parsed: Sequence[port.Directive]
) -> tuple[dict[int, int], list[int], dict[int, port.Directive]]:
    """Per file: the new line of each replacement's entry (by its old line), the new lines of the inserted entries,
    and the candidate's parsed entries by line. Raises `ValueError` when they are not the intent's."""
    by_line = {int(e.meta["lineno"]): e for e in parsed}
    made = [s for s in applied.splices.get(path, ()) if s.new]
    found = se.touched_lines(path, applied.files[path], sorted(by_line), [(s.at, s.at + len(s.new)) for s in made])
    if isinstance(found, se.Refusal):
        raise ValueError(found.detail)  # noqa: TRY004 (the contract's step refuses: a fault of ours)
    owners = _owners(plan, path)
    claimed: dict[int, set[int]] = {}
    inserted: set[int] = set()
    for s, hit in zip(made, found, strict=True):
        owner = owners.get((s.start, s.end))
        if owner is None:
            inserted |= hit
        else:
            claimed.setdefault(owner, set()).update(hit)
    replaced: dict[int, int] = {}
    for r in intent.replaces:
        if r.target.path != path:
            continue
        new = claimed.get(r.target.lineno, set())
        if len(new) != 1 or new & inserted or entry_keys.entry_key(by_line[next(iter(new))]) != r.new:
            msg = "the changed entry found is not the intended one"
            raise ValueError(msg)
        replaced[r.target.lineno] = next(iter(new))
    if len(set(replaced.values())) != len(replaced):
        msg = "two changed entries found are one"
        raise ValueError(msg)
    want = Counter(i.key for i in intent.inserts if i.path == path)
    if Counter(entry_keys.entry_key(by_line[n]) for n in inserted) != want:
        msg = "the inserted entries found are not the intended ones"
        raise ValueError(msg)
    return replaced, sorted(inserted), by_line


def entries(
    intent: sd.IntendedChange,
    plan: se.EditPlan,
    parses: sd.Parses,
    applied: se.Applied,
    loaded: Sequence[port.Directive],
    booked: Baseline | None,
) -> tuple[Entry, ...] | None:
    """The transactions the plan adds, removes or changes (the module's docstring), or None. `parses` are step 1's
    parses of each edited file before and after, `applied` the candidate's bytes and splices, `loaded` the candidate's
    load, `booked` the baseline's booked transactions of `wanted`'s digests (None: not read). Raises `ValueError`
    when the entries found are not the intended ones (the contract's step then refuses)."""
    if (intent.replaces or intent.removes) and booked is None:
        return None
    before: dict[tuple[str, int], Seen] = {}
    old_at: dict[str, dict[int, port.Directive]] = {}
    for r in [*intent.removes, *intent.replaces]:
        path, line = r.target.path, r.target.lineno
        if path not in old_at:
            old_at[path] = {int(e.meta["lineno"]): e for e in parses.old[path].entries}
        entry = old_at[path].get(line)
        if not isinstance(entry, port.Transaction):
            return None
        digest = entry_keys.digest(r.old)
        there = [b for b in (booked or {}).get(digest, ()) if b.filename == path and b.lineno == line]
        one = there[0] if len(there) == 1 else None
        before[(path, line)] = Seen(
            digest, _shown(entry), None if one is None else _shown(one), None if one is None else one.content_hash
        )
    at_place: dict[rows.Place, list[port.Transaction]] = {}
    for e in loaded:
        place = rows.place(e.meta) if isinstance(e, port.Transaction) else None
        if place is not None:
            at_place.setdefault(place, []).append(e)  # pyright: ignore[reportArgumentType] (a Transaction)
    out: list[tuple[tuple[str, int, int], Entry]] = []
    added: list[Seen] = []

    def after(path: str, line: int, parsed: port.Directive) -> Seen | None:
        if not isinstance(parsed, port.Transaction):
            return None
        there = at_place.get((path, line), [])
        one = there[0] if len(there) == 1 else None
        return Seen(
            entry_keys.digest(entry_keys.entry_key(parsed)),
            _shown(parsed),
            None if one is None else _shown(one),
            None if one is None else rows.content_hash(one),
        )

    for path in sorted({i.path for i in intent.inserts} | {r.target.path for r in intent.replaces}):
        replaced, inserted, by_line = _new_side(intent, plan, path, applied, parses.new[path].entries)
        for old_line, line in replaced.items():
            new = after(path, line, by_line[line])
            if new is None:
                return None
            changed = _changed(before[(path, old_line)], new)
            if changed is None:
                return None
            out.append(((path, line, 1), changed))
        for line in inserted:
            new = after(path, line, by_line[line])
            if new is None:
                return None
            added.append(new)
            out.append(((path, line, 1), _listed("added", new)))
    removed = [before[(r.target.path, r.target.lineno)] for r in intent.removes]
    if shows_the_same(removed, added):
        return None
    for r, side in zip(intent.removes, removed, strict=True):
        out.append(((r.target.path, r.target.lineno, 0), _listed("removed", side)))
    return tuple(e for _, e in sorted(out, key=lambda x: x[0]))
