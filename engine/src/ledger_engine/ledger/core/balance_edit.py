"""The `balance.edit` and `balance.delete` mutators' edit producers: one `balance` check changed in place or removed,
with its own `pad` kept, rewritten, added or removed as asked (intent-table rows `balance.edit`, `balance.delete`;
A-accounts AC4b, B.4, MR5-2, MR5-5; ADR-0009 and its amendment of 2026-11-28; ADR-0028; S2006). Pure over the
snapshot: Beancount's parser and lexer only, nothing read or written.

**The requests** (`PreviewParams.request`, JSON the sidecar's `reconcile.propose_check_edit` and `_delete` build;
every key present, no other key):
- `balance.edit`: `{"account": name, "check": {"date", "key_digest", "number", "commodity"}, "new": {"date",
  "number"}, "pad": {"date", "key_digest", "source"} | null, "new_pad": {"date", "source"} | null}`;
- `balance.delete`: `{"account": name, "check": {…}, "pad": {…} | null}`.
`check` names the target: the `balance` of `account` whose key digest (`entry_keys.digest` of the entry as parsed, the
mirror's `balance_assertions.key_digest`) is `key_digest`, with the reconciled-balance guard's tuple (its date, its
number as written and its commodity; A-accounts [T15]). `pad` names the check's own pad as the sidecar read it from
Beancount's pairing (a `pad` of `account`, its digest, date and source), or null when it has none. `new` is the check's
date and number after the edit (the date already the day after the end it states, ADR-0028; the number already at the
commodity's scale: the producer writes what it is sent), `new_pad` the pad after it (null: none).

**The target** (A-accounts B.2 "References"): found by Beancount's parse of every file of the snapshot; none, or one
whose date, number (digits and scale) or commodity is not the request's: `target_changed`; two (one text written
twice): `target_ambiguous`. An entry whose line a user's `lineno:` key overrides or claims is refused
`target_not_editable` (`account_edit.find`'s rule). The pad likewise, its date and source checked.

**The edit** (`balance.edit`), each part refused before anything is planned:
- **the check, in place**: only the date token and, when the number changes, the amount's tokens (an optional minus
  sign and one number) are spliced; its tolerance (`~`), metadata, comments and spacing stay. An amount written as an
  expression (`(1 + 2) EUR`) keeps it unless the number changes, which is refused `target_not_editable`; a number
  equal to the written one (digits and scale) is no change and keeps its bytes;
- **its pad**: unchanged when `new_pad` is the pad as read; rewritten in place (its date and source tokens) when it
  differs; removed whole when `new_pad` is null; added where `balance.add` puts a pad (Fava's `insert-entry` rule,
  else the root file's end) when the check has none. A pad the edit writes is dated the day before the check
  (`new_pad.date` is `new.date` minus one day, Add's shape): a pad kept as it is keeps its own date;
- the names and numbers by `balance_add`'s rules (`text_rules`); **Beancount reads each new text back as exactly the
  old entry with the asked change** (INV-02): the check's date and number, its tolerance and metadata as before; the
  pad's date and source;
- an edit that changes nothing is refused `nothing_to_change`.

**The delete** (`balance.delete`): the check's whole entry (Fava's span: its lines and its metadata) removed, and the
pad's when given.

**Watched pads** (`sd.Produced.watch`, the preview's `pads`): the account and every account above it, the only
accounts whose pads' walk the check is in (`beancount.ops.pad`); the sidecar compares their fills with the
generation's own (S2006's M4, `app.accounts.check_edits`). Accounting is not checked here (ADR-0067): a check that
fails, a pad left unused, a later check a kept pad now fills are Beancount's to say, listed by the preview.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, cast

from ledger_engine.kernel import place
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import account_edit as ae
from ledger_engine.ledger.core import balance_add, entry_keys
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.core import text_rules as tr

EDIT: Final = "balance.edit"
DELETE: Final = "balance.delete"
EDIT_KEYS: Final = frozenset({"account", "check", "new", "pad", "new_pad"})
DELETE_KEYS: Final = frozenset({"account", "check", "pad"})
CHECK_KEYS: Final = frozenset({"date", "key_digest", "number", "commodity"})
NEW_KEYS: Final = frozenset({"date", "number"})
PAD_KEYS: Final = frozenset({"date", "key_digest", "source"})
NEW_PAD_KEYS: Final = frozenset({"date", "source"})
_DATE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_DIGEST: Final = re.compile(r"[0-9a-f]{64}")
_WRITTEN: Final = re.compile(r"-?[0-9]{1,64}(?:\.[0-9]{1,64})?")
"""A number as the mirror writes it (`values.number`: plain notation; a negative zero a ledger holds included)."""
_HEAD: Final = re.compile(r"DATE BALANCE ACCOUNT(?: [A-Z]+)+")
_PLAIN_AMOUNT: Final = re.compile(r"DATE BALANCE ACCOUNT (?:MINUS )?NUMBER(?: TILDE (?:MINUS )?NUMBER)? CURRENCY")
_PAD_HEAD: Final = re.compile(r"DATE PAD ACCOUNT ACCOUNT")
EXPRESSION: Final = "an amount that is not one plain number"
"""`target_not_editable`'s shape for a number change of an amount written otherwise (an expression)."""


@dataclass(frozen=True, slots=True)
class CheckRef:
    date: datetime.date
    key_digest: str
    number: Decimal
    commodity: str


@dataclass(frozen=True, slots=True)
class PadRef:
    date: datetime.date
    key_digest: str
    source: str


@dataclass(frozen=True, slots=True)
class NewPad:
    date: datetime.date
    source: str


@dataclass(frozen=True, slots=True)
class Edit:
    account: str
    check: CheckRef
    date: datetime.date
    number: str
    pad: PadRef | None
    new_pad: NewPad | None


@dataclass(frozen=True, slots=True)
class Delete:
    account: str
    check: CheckRef
    pad: PadRef | None


def _bad(detail: str) -> se.Refusal:
    return se.Refusal(se.Reason.BAD_REQUEST, None, detail)


def _object(value: object, keys: frozenset[str], what: str) -> dict[str, object] | se.Refusal:
    if not isinstance(value, dict) or frozenset(cast("dict[str, object]", value)) != keys:
        return _bad(f"{what} has exactly {', '.join(sorted(keys))}")
    return cast("dict[str, object]", value)


def _name(value: object, what: str) -> str | se.Refusal:
    if not isinstance(value, str) or balance_add.NAME.fullmatch(value) is None or not tr.name_safe(value):
        return _bad(tr.NAME_RULE.format(what=what))
    return value


def _date(value: object, what: str) -> datetime.date | se.Refusal:
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        return _bad(f"{what} must be YYYY-MM-DD")
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return _bad(f"{what} must be a real date")


def _digest(value: object, what: str) -> str | se.Refusal:
    if not isinstance(value, str) or not _DIGEST.fullmatch(value):
        return _bad(f"{what}'s key_digest is 64 lower-case hex digits")
    return value


def _check(value: object) -> CheckRef | se.Refusal:
    o = _object(value, CHECK_KEYS, "check")
    if isinstance(o, se.Refusal):
        return o
    date = _date(o["date"], "the check's date")
    digest = _digest(o["key_digest"], "the check")
    commodity = _name(o["commodity"], "the check's commodity must be one commodity code")
    number = o["number"]
    for part in (date, digest, commodity):
        if isinstance(part, se.Refusal):
            return part
    if not isinstance(number, str) or not _WRITTEN.fullmatch(number):
        return _bad("the check's number is a plain number")
    return CheckRef(
        cast("datetime.date", date),
        cast("str", digest),
        Decimal(number),  # exact: plain decimal text (`_WRITTEN`)
        cast("str", commodity),
    )


def _pad(value: object) -> PadRef | se.Refusal | None:
    if value is None:
        return None
    o = _object(value, PAD_KEYS, "pad")
    if isinstance(o, se.Refusal):
        return o
    date = _date(o["date"], "the pad's date")
    digest = _digest(o["key_digest"], "the pad")
    source = _name(o["source"], "the pad's source must be one account name")
    for part in (date, digest, source):
        if isinstance(part, se.Refusal):
            return part
    return PadRef(cast("datetime.date", date), cast("str", digest), cast("str", source))


def _new_pad(value: object, check_date: datetime.date, pad: PadRef | None) -> NewPad | se.Refusal | None:
    if value is None:
        return None
    o = _object(value, NEW_PAD_KEYS, "new_pad")
    if isinstance(o, se.Refusal):
        return o
    date = _date(o["date"], "the new pad's date")
    if isinstance(date, se.Refusal):
        return date
    source = _name(o["source"], "the new pad's source must be one account name")
    if isinstance(source, se.Refusal):
        return source
    out = NewPad(date, source)
    if pad is not None and (pad.date, pad.source) == (out.date, out.source):
        return out  # the pad kept as it is: its own date
    if check_date == datetime.date.min or date != check_date - datetime.timedelta(days=1):
        return _bad("a pad the edit writes is dated the day before its check")
    return out


def _common(value: Mapping[str, object], keys: frozenset[str]) -> tuple[str, CheckRef, PadRef | None] | se.Refusal:
    if frozenset(value) != keys:
        return _bad(f"the request has exactly {', '.join(sorted(keys))}")
    account = _name(value["account"], "the account must be one account name")
    if isinstance(account, se.Refusal):
        return account
    check = _check(value["check"])
    if isinstance(check, se.Refusal):
        return check
    pad = _pad(value["pad"])
    if isinstance(pad, se.Refusal):
        return pad
    return account, check, pad


def edit_of(value: Mapping[str, object]) -> Edit | se.Refusal:
    """`balance.edit`'s request, checked for its shape (the module's "The requests")."""
    common = _common(value, EDIT_KEYS)
    if isinstance(common, se.Refusal):
        return common
    account, check, pad = common
    new = _object(value["new"], NEW_KEYS, "new")
    if isinstance(new, se.Refusal):
        return new
    date = _date(new["date"], "the new date")
    if isinstance(date, se.Refusal):
        return date
    number = new["number"]
    if not isinstance(number, str):
        return _bad(tr.PLAIN)
    refused = tr.amount_refusal(number)
    if refused is not None:
        return refused
    new_pad = _new_pad(value["new_pad"], date, pad)
    if isinstance(new_pad, se.Refusal):
        return new_pad
    if new_pad is not None and new_pad.source == account:
        return _bad("a pad comes from another account than the one it pads")
    return Edit(account, check, date, number, pad, new_pad)


def delete_of(value: Mapping[str, object]) -> Delete | se.Refusal:
    """`balance.delete`'s request, checked for its shape."""
    common = _common(value, DELETE_KEYS)
    if isinstance(common, se.Refusal):
        return common
    return Delete(*common)


def watched(account: str) -> frozenset[str]:
    """The account and every account above it (`Assets:Bank:Checking` → also `Assets:Bank`, `Assets`): the accounts
    whose pads walk the account's checks (`beancount.ops.pad` pads an account's whole subtree)."""
    parts = account.split(":")
    return frozenset(":".join(parts[:n]) for n in range(1, len(parts) + 1))


# ---- the targets ----------------------------------------------------------------------------------------------------


def _find(
    snapshot: se.Snapshot, account: str, digest: str, keyword: se.Keyword
) -> tuple[se.Target, port.Directive] | se.Refusal:
    """The one `balance` (or `pad`) of `account` whose key digest is `digest` (the module's "The target"): as
    `account_edit.find`, for these two kinds."""
    cls = port.Balance if keyword == "balance" else port.Pad
    name = account.encode()
    found: list[tuple[str, port.Directive, bool]] = []
    for path, data in snapshot.files.items():
        if name not in data:
            continue
        parsed = snapshot.parsed(path)
        if isinstance(parsed, se.Refusal):
            return parsed
        for e in parsed.order:
            if isinstance(e, cls) and e.account == account and entry_keys.digest(entry_keys.entry_key(e)) == digest:
                lineno = place.lineno(e.meta)  # Beancount's own line (`kernel.place`)
                placed = lineno is not None and parsed.entries.get(lineno) is e
                found.append((path, e, placed))
    if not found:
        return se.Refusal(se.Reason.TARGET_CHANGED, None, f"no {keyword} of the account has that key")
    if len(found) > 1:
        return se.Refusal(se.Reason.TARGET_AMBIGUOUS, None, f"{len(found)} {keyword} entries of the account have it")
    path, entry, placed = found[0]
    if not placed:
        return se.Refusal(se.Reason.NOT_EDITABLE, path, f"the {keyword}'s line is not its own: a lineno key claims it")
    return se.Target(path, cast("int", place.lineno(entry.meta)), entry.date, keyword), entry


def _same_number(a: Decimal | None, b: Decimal) -> bool:
    return a is not None and a.as_tuple() == b.as_tuple()


def _find_check(snapshot: se.Snapshot, account: str, ref: CheckRef) -> tuple[se.Span, port.Balance] | se.Refusal:
    found = _find(snapshot, account, ref.key_digest, "balance")
    if isinstance(found, se.Refusal):
        return found
    target, entry = found
    check = cast("port.Balance", entry)
    number = check.amount.number
    if (
        check.date != ref.date
        or not isinstance(number, Decimal)
        or not _same_number(number, ref.number)
        or check.amount.currency != ref.commodity
    ):
        return se.Refusal(se.Reason.TARGET_CHANGED, None, "the check is not the one read (date, amount or commodity)")
    span = se.locate(snapshot, target)
    return span if isinstance(span, se.Refusal) else (span, check)


def _find_pad(snapshot: se.Snapshot, account: str, ref: PadRef) -> tuple[se.Span, port.Pad] | se.Refusal:
    found = _find(snapshot, account, ref.key_digest, "pad")
    if isinstance(found, se.Refusal):
        return found
    target, entry = found
    pad = cast("port.Pad", entry)
    if pad.date != ref.date or pad.source_account != ref.source:
        return se.Refusal(se.Reason.TARGET_CHANGED, None, "the pad is not the one read (date or source)")
    span = se.locate(snapshot, target)
    return span if isinstance(span, se.Refusal) else (span, pad)


# ---- the splices ----------------------------------------------------------------------------------------------------


def reads_back(new: str, path: str, expected: port.Directive, meta: Mapping[str, object]) -> bool:
    """Beancount's parse of `new` is one entry, with no error, equal to `expected` field by field (a number by its
    digits and scale), with exactly `meta` besides its location."""
    entries, errors, _ = port.parse_string(new.encode(), path)
    if errors or len(entries) != 1 or type(entries[0]) is not type(expected):
        return False
    got = entries[0]
    got_meta = {k: v for k, v in (got.meta or {}).items() if k not in entry_keys.LOCATION}
    if set(got_meta) != set(meta) or not all(ae.same(got_meta[k], meta[k]) for k in meta):
        return False
    if isinstance(got, port.Balance) and isinstance(expected, port.Balance):
        if not _same_number(got.amount.number, cast("Decimal", expected.amount.number)):
            return False
        if (got.tolerance is None) != (expected.tolerance is None) or (
            got.tolerance is not None and not _same_number(got.tolerance, cast("Decimal", expected.tolerance))
        ):
            return False
    return got._replace(meta=None) == expected._replace(meta=None)


def _old_meta(t: ae.SpanText) -> dict[str, object]:
    entries, errors, _ = port.parse_string(t.old.encode(), t.path)
    if errors or len(entries) != 1:  # never: `locate` parsed the span alone
        raise ae.NotEditable(ae.ALONE)
    return {k: v for k, v in (entries[0].meta or {}).items() if k not in entry_keys.LOCATION}


def _check_text(snapshot: se.Snapshot, span: se.Span, old: port.Balance, r: Edit) -> str | se.Refusal:
    """The check's new text (the module's "The edit"), its `\\n` line ends; the old text when nothing changes."""
    t = ae.span_text(snapshot, span)
    entry = ae.read_entry(t.old, _HEAD)
    number_changes = not _same_number(old.amount.number, Decimal(r.number))  # exact: `amount_refusal` passed it
    pieces: list[ae.Piece] = []
    if r.date != old.date:
        date = entry.head[0]
        pieces.append(ae.Piece(date.start, date.end, r.date.isoformat()))
    if number_changes:
        kinds = " ".join(tok.kind for tok in entry.head)
        if not _PLAIN_AMOUNT.fullmatch(kinds):
            raise ae.NotEditable(EXPRESSION)
        first = entry.head[3]
        number = entry.head[4] if first.kind == "MINUS" else first
        pieces.append(ae.Piece(first.start, number.end, r.number))
    if not pieces:
        return t.old
    new = ae.spliced(t.old, pieces)
    amount = old.amount._replace(number=Decimal(r.number)) if number_changes else old.amount  # exact: plain text
    expected = old._replace(date=r.date, amount=amount, diff_amount=None)
    if not reads_back(new, t.path, expected, _old_meta(t)):
        return _bad("Beancount does not read the text as the requested edit")
    return new


def _pad_text(snapshot: se.Snapshot, span: se.Span, old: port.Pad, new_pad: NewPad) -> str | se.Refusal:
    t = ae.span_text(snapshot, span)
    entry = ae.read_entry(t.old, _PAD_HEAD)
    date, source = entry.head[0], entry.head[3]
    pieces: list[ae.Piece] = []
    if new_pad.date != old.date:
        pieces.append(ae.Piece(date.start, date.end, new_pad.date.isoformat()))
    if new_pad.source != old.source_account:
        pieces.append(ae.Piece(source.start, source.end, new_pad.source))
    if not pieces:
        return t.old
    new = ae.spliced(t.old, pieces)
    expected = old._replace(date=new_pad.date, source_account=new_pad.source)
    if not reads_back(new, t.path, expected, _old_meta(t)):
        return _bad("Beancount does not read the text as the requested pad")
    return new


def _replace(
    span: se.Span, old_entry: port.Directive, made: str, unchanged: ae.SpanText
) -> tuple[se.Replace, sd.Replacement] | se.Refusal:
    new_key = entry_keys.key_of_text(made.replace("\n", unchanged.newline), span.target.path)
    if new_key is None:  # the lexer can refuse a text in a CRLF file's line ends (`account_edit`, S0326 R2-4)
        return _bad("Beancount does not read the text in the file's line endings as one entry")
    return se.Replace(span, made), sd.Replacement(span.target, entry_keys.entry_key(old_entry), new_key)


def _added_pad(
    snapshot: se.Snapshot, r: Edit, new_pad: NewPad, root: str
) -> tuple[se.Insert, sd.Insertion] | se.Refusal:
    text = f"{new_pad.date.isoformat()} pad {r.account} {new_pad.source}\n"
    entries, errors, _ = port.parse_string(text.encode())
    if errors or len(entries) != 1 or set(entries[0].meta or {}) - entry_keys.LOCATION:
        return _bad("Beancount does not read the text as the requested pad")
    (pad,) = entries
    if not (
        isinstance(pad, port.Pad)
        and (pad.date, pad.account, pad.source_account) == (new_pad.date, r.account, new_pad.source)
    ):
        return _bad("Beancount does not read the text as the requested pad")
    insert = se.route_insert(snapshot, text, root)
    if isinstance(insert, se.Refusal):
        return insert
    key = entry_keys.key_of_text(text, insert.path)
    if key is None:  # never: the text parsed alone as one entry above
        return _bad("the text does not parse as one entry in its file")
    return insert, sd.Insertion(insert.path, key)


def _edit(snapshot: se.Snapshot, r: Edit, root: str) -> sd.Produced | se.Refusal:
    check = _find_check(snapshot, r.account, r.check)
    if isinstance(check, se.Refusal):
        return check
    pad = None if r.pad is None else _find_pad(snapshot, r.account, r.pad)
    if isinstance(pad, se.Refusal):
        return pad
    edits: list[se.Edit] = []
    replaces: list[sd.Replacement] = []
    removes: list[sd.Removal] = []
    inserts: list[sd.Insertion] = []
    span, old = check
    try:
        made = _check_text(snapshot, span, old, r)
        unchanged = ae.span_text(snapshot, span)
    except ae.NotEditable as e:
        return se.Refusal(se.Reason.NOT_EDITABLE, span.target.path, f"the check's text: {e}")
    if isinstance(made, se.Refusal):
        return made
    if made != unchanged.old:
        one = _replace(span, old, made, unchanged)
        if isinstance(one, se.Refusal):
            return one
        edits.append(one[0])
        replaces.append(one[1])
    if pad is not None:
        pad_span, old_pad = pad
        if r.new_pad is None:
            edits.append(se.Delete(pad_span))
            removes.append(sd.Removal(pad_span.target, entry_keys.entry_key(old_pad)))
        else:
            try:
                made = _pad_text(snapshot, pad_span, old_pad, r.new_pad)
                unchanged = ae.span_text(snapshot, pad_span)
            except ae.NotEditable as e:
                return se.Refusal(se.Reason.NOT_EDITABLE, pad_span.target.path, f"the pad's text: {e}")
            if isinstance(made, se.Refusal):
                return made
            if made != unchanged.old:
                one = _replace(pad_span, old_pad, made, unchanged)
                if isinstance(one, se.Refusal):
                    return one
                edits.append(one[0])
                replaces.append(one[1])
    elif r.new_pad is not None:
        added = _added_pad(snapshot, r, r.new_pad, root)
        if isinstance(added, se.Refusal):
            return added
        edits.append(added[0])
        inserts.append(added[1])
    if not edits:
        return se.Refusal(se.Reason.NOTHING_TO_CHANGE, None, "the check and its pad already are as asked")
    plan = se.EditPlan.of(snapshot, {se.edit_path(e) for e in edits}, edits)
    intent = sd.IntendedChange(inserts=tuple(inserts), replaces=tuple(replaces), removes=tuple(removes))
    return sd.Produced(plan, intent, watched(r.account))


def produce_edit(snapshot: se.Snapshot, request: Mapping[str, object], root: str) -> sd.Produced | se.Refusal:
    """The plan and the intended change of one check's edit (the module's docstring); `root` is the ledger's root file,
    the default file of a pad the edit adds."""
    r = edit_of(request)
    return r if isinstance(r, se.Refusal) else _edit(snapshot, r, root)


def produce_delete(snapshot: se.Snapshot, request: Mapping[str, object], root: str) -> sd.Produced | se.Refusal:
    """The plan and the intended change of one check's delete, with its pad when given (the module's docstring)."""
    del root  # a delete inserts nothing
    r = delete_of(request)
    if isinstance(r, se.Refusal):
        return r
    check = _find_check(snapshot, r.account, r.check)
    if isinstance(check, se.Refusal):
        return check
    found: list[tuple[se.Span, port.Directive]] = [check]
    if r.pad is not None:
        pad = _find_pad(snapshot, r.account, r.pad)
        if isinstance(pad, se.Refusal):
            return pad
        found.append(pad)
    edits = [se.Delete(span) for span, _ in found]
    removes = tuple(sd.Removal(span.target, entry_keys.entry_key(e)) for span, e in found)
    plan = se.EditPlan.of(snapshot, {se.edit_path(e) for e in edits}, edits)
    return sd.Produced(plan, sd.IntendedChange(removes=removes), watched(r.account))
