"""The `account.edit` mutator's edit producer: one account's `open` (and, for a close-date edit, its `close`) changed
in place (intent-table row `account.edit`; A-accounts AC2b, B.4; ADR-0009 and its amendment of 2026-11-28; ADR-0026;
S0326). Pure over the snapshot: Beancount's parser and lexer only, nothing read or written.

**The request** (`PreviewParams.request`, JSON the sidecar's `accounts.propose_edit` builds; a key left out changes
nothing): `{"account": name, "open": key digest, "close"?: key digest, "set_meta"?: [{"key", "spellings"?, "kind",
"value"}], "remove_meta"?: [spelling], "overwrite"?: bool, "add_bank_ids"?: [id], "remove_bank_ids"?: [id],
"currencies"?: [code], "booking"?: METHOD | null, "open_date"?: "YYYY-MM-DD", "close_date"?: "YYYY-MM-DD"}`.
Example, a savings account's maturity moved and a bank id remembered: `{"account": "Assets:Bank:Savings", "open":
"<the open's key_digest>", "set_meta": [{"key": "maturity-date", "spellings": ["maturity-date", "maturity_date"],
"kind": "date", "value": "2025-07-31"}], "overwrite": true, "add_bank_ids": ["AB12"]}`.

**The target** (A-accounts T32, B.2 "References"): the `open` of `account` whose key digest (`entry_keys.digest` of
`entry_keys.entry_key`, the mirror's `open_key_digest`) is `open`, found by Beancount's parse of every file of the
snapshot, never a plugin's entry; `close` the same for its `close`, given exactly when `close_date` is. None:
`target_changed` (the entry was edited since its digest was read, or never was the account's); more than one (one
text written twice): `target_ambiguous`. A file that cannot be parsed refuses (it could hide a second one). The entry
edited is the one found, at Beancount's own line number: an entry whose line a user's `lineno:` key overrides or claims
is refused `target_not_editable` (`find`).

**The rules**, each refused before anything is planned:
- **keys kept under the spelling found** (A-accounts T18; ADR-0026: only the consented cleanup renames keys): a set
  item names its key and every spelling of it (`spellings`, the key among them; default the key alone); the value
  changes under the spelling the entry already carries, a key it lacks is written under `key`, and an item that would
  leave two of its spellings is refused (`bad_request`) unless the request removes all but one ("Keep one"); removing
  the one spelling the entry carries and setting the key under another of its listed spellings is a rename, refused
  (`bad_request`; INV-21 (c): only the consented cleanup renames, BL-0232);
- **no overwrite unless `overwrite`** (A-accounts T34): a set key the entry carries with another value is refused
  (`meta_conflict`); the same value (as Beancount reads it, its type included; `4.5` and `4.50` are two values) is no
  change and its bytes stay;
- **identity keys never set or removed** (INV-21 (a): `IDENTITY_KEYS`, refused `identity_key`); Beancount's location
  keys (`filename`, `lineno`) and the bank-id key (only through its lists) are refused `bad_request`;
- **the bank-id set** (ADR-0026 amendment of 2026-12-11): `ofx-bank-id`'s ids are the elements of one string
  separated by whitespace; `add_bank_ids` appends the ids not held, after the written text as it is, `remove_bank_ids`
  removes exactly the listed ids (each must be held), the others kept in their order and joined by single spaces; the
  line goes with the last id. An id is 1 to 64 visible characters without whitespace, `"`, `\\` or `;`;
- a removed key must be on the entry; a key the edit touches written twice in the entry, a bank id written as other
  than text, and an entry whose line endings are mixed are refused `target_not_editable` (refuse first);
- **values are typed** (ADR-0026): `text` (a Beancount string, the invisible-character rule of `text_rules.safe_text`,
  at most `MAX_TEXT` characters), `date`, `number` (`text_rules.plain_number`, written as given; `-0`, which
  Beancount reads as `0`, fails the read-back below), `bool` (`TRUE` or `FALSE`), `account` (bare, an account under
  the ledger's own root names, `grammar.parse_account` with the root file's options) and `commodity` (bare, a currency,
  `grammar.parse_currency`); both `text_rules.name_safe`;
- **Beancount reads the new text back as exactly the request** (INV-02): one entry of the same kind and account, no
  parser error, the date, currencies (`[]`: any), booking method and every metadata value, by type, as asked, and
  every other key as before. A text Beancount reads otherwise (an unknown booking method, a currency its grammar
  refuses) is refused `bad_request`;
- an edit that changes nothing is refused `nothing_to_change` (the open and close dates are compared as Beancount
  reads them, so `2019/01/01` asked as 2019-01-01 is no change and keeps its bytes).

**The splice** (ADR-0009 amendment: never re-printed): the entry's own text is read token by token with Beancount's
lexer, each token placed in the text (only whitespace and comments between tokens; else `target_not_editable`); a
changed value replaces only its value's characters, a removed key its whole lines (a value that spans lines with it),
a new key is one line after the entry's last key, indented as its first key (else two spaces), in the file's line
ending; the open's own line changes only the date, the currency list (written `A,B`, or `A, B` when the list was
written so) or the booking string. Every other character of the entry stays, comments and spacing included. The
read-back parses the spliced `\\n` text and compares with that text's own reading of the old entry (in a CRLF file a
string over two lines holds `\\r\\n` as the file reads it); the intended change's new key is of the text in the file's
line ends, as `Replace` writes it, and a text Beancount does not read as one entry in those line ends is refused
`bad_request` (in a CRLF file a one-letter currency is not a token: `E` before `\\r`, though `E` before `\\n` is;
S0326 verifier r2 R2-4). The new text is a whole-entry `Replace` of the entry's span (`source_edit.locate`),
so the contract's steps 2 and 2b hold every other entry and byte. Which of the entry's own bytes may change is this
producer's rule, pinned by its tests (`engine/tests/ledger/test_account_edit.py`); the contract's step 2b does not
re-derive it (S0326, ADR-0009's amendment's open point).

**Stated limits:** the entry is read alone with Beancount's default root names, so an `open` under a renamed root is
refused (`span_not_whole_entry`, BL-0402), and so is an `account` value under a root the ledger renamed: it passes
the check under the ledger's roots, then the read-back of the entry alone refuses it (`bad_request`; S0326 verifier
r2 R2-2). A rename refusal (the rules above) sees only the spellings the request lists: a request that omits the
old spelling renames the key, so the caller sends every spelling of a registry key (AC3: `app.domain.account_keys`;
S0326 verifier r2 R2-3). A value of a kind not listed above (an amount) is not written, though such
a value already in the entry passes through. Accounting is not checked (ADR-0067): an open date after the account's
first posting, or a currency its postings use, is planned and the contract lists Beancount's errors. Whether an
account or bank id named in a value exists, or is another account's, is the operation's check against the mirror
(AC3).
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, cast

from ledger_engine.kernel import grammar, place
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.core import text_rules as tr

MUTATOR: Final = "account.edit"
REQUIRED: Final = frozenset({"account", "open"})
OPTIONAL: Final = frozenset(
    {
        "close",
        "set_meta",
        "remove_meta",
        "overwrite",
        "add_bank_ids",
        "remove_bank_ids",
        "currencies",
        "booking",
        "open_date",
        "close_date",
    }
)
SET_KEYS: Final = frozenset({"key", "kind", "value"})
KINDS: Final = frozenset({"text", "date", "number", "bool", "account", "commodity"})
IDENTITY_KEYS: Final = frozenset(
    {"id", "transaction_id", "import-key", "external_id", "external_id_type", "ofx_id", "source_account"}
)
"""INV-21 (a): the keys that carry a transaction's identity or an import's exact match; never set or removed here."""
BANK_IDS: Final = "ofx-bank-id"
MAX_ITEMS: Final = 100
MAX_TEXT: Final = 1000  # txn_add's old MAX_TEXT, kept at the merge of next; S1021 D3 (BL-2004)
_DIGEST: Final = re.compile(r"[0-9a-f]{64}")
_KEY: Final = re.compile(r"[a-z][a-zA-Z0-9\-_]{1,199}")  # Beancount's lexer's KEY: two characters or more
_NAME: Final = re.compile(r"[^\s\"\\;,]{1,200}")
_BANK_ID: Final = re.compile(r"[^\s\"\\;]{1,64}")
MAX_BOOKING: Final = 32
_DATE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_GAP: Final = re.compile(r"[ \t]*(?:;[^\n]*)?")  # what Beancount's lexer skips between two tokens on a line
_OPEN_HEAD: Final = re.compile(r"DATE OPEN ACCOUNT(?: CURRENCY(?: COMMA CURRENCY)*)?(?: STRING)?")
_CLOSE_HEAD: Final = re.compile(r"DATE CLOSE ACCOUNT")


@dataclass(frozen=True, slots=True)
class Value:
    text: str  # as written in the file
    read: object  # as Beancount reads it


@dataclass(frozen=True, slots=True)
class SetMeta:
    index: int
    key: str
    spellings: tuple[str, ...]
    kind: str
    value: Value


@dataclass(frozen=True, slots=True)
class Request:
    account: str
    open: str
    close: str | None
    sets: tuple[SetMeta, ...]
    removes: tuple[str, ...]
    overwrite: bool
    add_ids: tuple[str, ...]
    remove_ids: tuple[str, ...]
    currencies: tuple[str, ...] | None
    booking_given: bool
    booking: str | None
    open_date: datetime.date | None
    close_date: datetime.date | None


def _bad(detail: str) -> se.Refusal:
    return se.Refusal(se.Reason.BAD_REQUEST, None, detail)


def _date(value: object, what: str) -> datetime.date | se.Refusal:
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        return _bad(f"{what} must be YYYY-MM-DD")
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return _bad(f"{what} must be a real date")


def _name_ok(value: object) -> bool:
    return isinstance(value, str) and _NAME.fullmatch(value) is not None and tr.name_safe(value)


def _value(kind: object, value: object) -> Value | se.Refusal:
    if kind not in KINDS or not isinstance(value, str):
        return _bad(f"a value's kind is one of {', '.join(sorted(KINDS))}, and its value text")
    if kind == "text":
        if len(value) > MAX_TEXT or not tr.safe_text(value):
            return _bad(f"a text value is at most {MAX_TEXT} characters, without invisible characters")
        return Value(tr.quoted(value), value)
    if kind == "date":
        day = _date(value, "a date value")
        return day if isinstance(day, se.Refusal) else Value(value, day)
    if kind == "number":
        if not tr.plain_number(value) or sum(c.isdigit() for c in value) > tr.MAX_DIGITS:
            return _bad(tr.PLAIN)
        return Value(value, Decimal(value))  # exact: the written text, a plain number
    if kind == "bool":
        if value not in ("TRUE", "FALSE"):
            return _bad("a true/false value is TRUE or FALSE")
        return Value(value, value == "TRUE")
    if not _name_ok(value):
        return _bad(tr.NAME_RULE.format(what=f"an {kind} value must be one name"))
    if kind == "commodity" and isinstance(grammar.parse_currency(value), grammar.Invalid):
        return _bad("a commodity value is a currency as Beancount reads one")  # EP-23: the currency grammar
    return Value(value, value)  # an account: `_accounts` checks it under the ledger's roots


def _strings(value: object, what: str, pattern: re.Pattern[str]) -> tuple[str, ...] | se.Refusal:
    if not isinstance(value, list):
        return _bad(f"{what} must be a list")
    items = cast("list[object]", value)
    if len(items) > MAX_ITEMS or not all(isinstance(i, str) and pattern.fullmatch(i) for i in items):
        return _bad(f"{what}: at most {MAX_ITEMS} items, each of the allowed characters")
    texts = cast("list[str]", items)
    if len(set(texts)) != len(texts) or not all(tr.name_safe(t) for t in texts):
        return _bad(f"each of {what} once, without invisible characters")
    return tuple(texts)


def _key_refusal(key: str) -> se.Refusal | None:
    if key in IDENTITY_KEYS:
        return se.Refusal(se.Reason.IDENTITY_KEY, None, "an identity key is never set or removed (INV-21)")
    if key in entry_keys.LOCATION:
        return _bad("filename and lineno are Beancount's location, never metadata to edit")
    if key == BANK_IDS:
        return _bad("bank ids change only through add_bank_ids and remove_bank_ids")
    return None


def _set(index: int, value: object) -> SetMeta | se.Refusal:
    if not isinstance(value, dict):
        return _bad(f"set_meta item {index} must be an object")
    o = cast("dict[str, object]", value)
    if not SET_KEYS <= frozenset(o) <= SET_KEYS | {"spellings"}:
        return _bad(f"set_meta item {index} has key, kind, value and optionally spellings")
    key = o["key"]
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        return _bad(f"set_meta item {index}: a key is a Beancount metadata key")
    spellings = _strings(o.get("spellings", [key]), f"set_meta item {index}'s spellings", _KEY)
    if isinstance(spellings, se.Refusal):
        return spellings
    if key not in spellings:
        return _bad(f"set_meta item {index}: its spellings name its key")
    for s in spellings:
        if (refused := _key_refusal(s)) is not None:
            return refused
    v = _value(o["kind"], o["value"])
    if isinstance(v, se.Refusal):
        return v
    return SetMeta(index, key, spellings, cast("str", o["kind"]), v)


def _sets(value: object) -> tuple[SetMeta, ...] | se.Refusal:
    if not isinstance(value, list) or len(cast("list[object]", value)) > MAX_ITEMS:
        return _bad(f"set_meta must be a list of at most {MAX_ITEMS} items")
    out: list[SetMeta] = []
    for i, item in enumerate(cast("list[object]", value)):
        made = _set(i, item)
        if isinstance(made, se.Refusal):
            return made
        out.append(made)
    spelled = [s for m in out for s in m.spellings]
    if len(set(spelled)) != len(spelled):
        return _bad("two set_meta items share a spelling")
    return tuple(out)


def request_of(value: Mapping[str, object]) -> Request | se.Refusal:
    """The request, checked for its shape (the module's rules up to Beancount's reading)."""
    keys = frozenset(value)
    if not REQUIRED <= keys <= REQUIRED | OPTIONAL:
        return _bad("the request has account and open, and only the documented optional keys")
    account = value["account"]
    if not _name_ok(account):
        return _bad(tr.NAME_RULE.format(what="account must be one account name"))
    digests = [value["open"], *([value["close"]] if "close" in value else [])]
    if not all(isinstance(d, str) and _DIGEST.fullmatch(d) for d in digests):
        return _bad("open and close are key digests (64 lower-case hex digits)")
    if ("close" in value) != ("close_date" in value):
        return _bad("a close date is edited with its close's digest, and only then")
    sets = _sets(value.get("set_meta", []))
    if isinstance(sets, se.Refusal):
        return sets
    removes = _strings(value.get("remove_meta", []), "remove_meta", _KEY)
    if isinstance(removes, se.Refusal):
        return removes
    for r in removes:
        if (refused := _key_refusal(r)) is not None:
            return refused
    if {m.key for m in sets} & set(removes):
        return _bad("a key is set and removed in one request")
    overwrite = value.get("overwrite", False)
    if not isinstance(overwrite, bool):
        return _bad("overwrite is true or false")
    add_ids = _strings(value.get("add_bank_ids", []), "add_bank_ids", _BANK_ID)
    if isinstance(add_ids, se.Refusal):
        return add_ids
    remove_ids = _strings(value.get("remove_bank_ids", []), "remove_bank_ids", _BANK_ID)
    if isinstance(remove_ids, se.Refusal):
        return remove_ids
    if set(add_ids) & set(remove_ids):
        return _bad("an id is added and removed in one request")
    currencies: tuple[str, ...] | None = None
    if "currencies" in value:
        got = _strings(value["currencies"], "currencies", _NAME)
        if isinstance(got, se.Refusal):
            return got
        currencies = got
    booking = value.get("booking")
    if booking is not None and (
        not isinstance(booking, str) or not 1 <= len(booking) <= MAX_BOOKING or not tr.name_safe(booking)
    ):
        return _bad("booking is a Beancount booking method or null")  # Beancount's parser decides which (read-back)
    days: list[datetime.date | None] = []
    for name in ("open_date", "close_date"):
        day = _date(value[name], name) if name in value else None
        if isinstance(day, se.Refusal):
            return day
        days.append(day)
    return Request(
        cast("str", account),
        cast("str", value["open"]),
        cast("str | None", value.get("close")),
        sets,
        removes,
        overwrite,
        add_ids,
        remove_ids,
        currencies,
        "booking" in value,
        booking,
        days[0],
        days[1],
    )


# ---- the target ----------------------------------------------------------------------------------------------------


def find(
    snapshot: se.Snapshot, account: str, digest: str, keyword: se.Keyword
) -> tuple[se.Target, port.Directive] | se.Refusal:
    """The one `open` (or `close`) of `account` whose key digest is `digest`, and its target, in the snapshot's files
    as Beancount parses each (the module's "The target"). A file whose bytes do not hold the account's name cannot
    hold it. The target's line is Beancount's own `lineno` (an `int`), and the entry the file's parse keeps at that
    line is this one; a `lineno:` key the user wrote overrides Beancount's (a `Decimal`), and such an entry, or one
    whose line another entry's `lineno:` key claims, is refused `target_not_editable`: its edit would land on
    another entry (S0326 verifier r1 V3, red team M1)."""
    cls = port.Open if keyword == "open" else port.Close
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
                lineno = place.lineno(e.meta)  # Beancount's own line (`kernel.place`, S1019)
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


# ---- the entry's text, token by token ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Tok:
    kind: str
    start: int
    end: int
    value: object


@dataclass(frozen=True, slots=True)
class Item:
    """One metadata line of the entry: its key as written, where its first line starts, where its colon ends, where
    its value's tokens start and end (both the colon's end when it has none), and where its last line ends."""

    spelling: str
    line_start: int
    colon_end: int
    value_start: int
    value_end: int
    line_end: int


@dataclass(frozen=True, slots=True)
class Entry:
    head: tuple[Tok, ...]  # the entry's first line's tokens, its line end excluded
    head_end: int  # the end of the first line (after its line end)
    items: tuple[Item, ...]
    indent: str | None  # the first key's indent


class NotEditable(Exception):
    """The entry's text has a shape this producer does not splice (refused `target_not_editable`); its one argument
    names the shape (`SHAPES`)."""


UNPLACED: Final = "a token not placed in the text"
TRAILING: Final = "text after the last token"
FIRST_LINE: Final = "the first line"
LINE: Final = "a line that is not a metadata line"
VALUE: Final = "a metadata value"
TWICE: Final = "a key the edit touches is written twice"
BANK_TEXT: Final = "the bank-id key's value is not text"
OVERLAP: Final = "overlapping changes"
LINE_ENDS: Final = "mixed line endings"
UNREAD: Final = "a file the target was found in no longer reads"
ALONE: Final = "the entry's text does not read alone"
SHAPES: Final = (UNPLACED, TRAILING, FIRST_LINE, LINE, VALUE, TWICE, BANK_TEXT, OVERLAP, LINE_ENDS, UNREAD, ALONE)


def tokens(text: str) -> list[Tok]:
    """Beancount's lexer's tokens of `text` (whole `\\n` lines), each placed in the text: only whitespace and comments
    lie between two tokens, else `NotEditable`."""
    out: list[Tok] = []
    pos = 0
    for t in port.lex(text.encode()):
        token = t.text.decode()
        if t.kind != "INDENT":
            gap = _GAP.match(text, pos)
            pos = gap.end() if gap else pos
        if not token or not text.startswith(token, pos):
            raise NotEditable(UNPLACED)
        out.append(Tok(t.kind, pos, pos + len(token), t.value))
        pos += len(token)
    rest = _GAP.match(text, pos)
    if rest is None or rest.end() != len(text):
        raise NotEditable(TRAILING)
    return out


_NOT_VALUE: Final = frozenset({"EOL", "INDENT", "KEY", "COLON"})


def read_entry(text: str, head: re.Pattern[str]) -> Entry:
    """The entry's first line, whose token kinds (joined by spaces) `head` matches, and its metadata lines; any other
    line holds nothing but a comment (`NotEditable` otherwise)."""
    toks = tokens(text)
    first_eol = next((i for i, t in enumerate(toks) if t.kind == "EOL"), None)
    if first_eol is None or not head.fullmatch(" ".join(t.kind for t in toks[:first_eol])):
        raise NotEditable(FIRST_LINE)
    items: list[Item] = []
    indent: str | None = None
    i = first_eol + 1
    while i < len(toks):
        t = toks[i]
        if t.kind != "INDENT":
            raise NotEditable(LINE)
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if nxt is not None and nxt.kind == "EOL":  # a line holding only a comment
            i += 2
            continue
        if nxt is None or nxt.kind != "KEY" or i + 2 >= len(toks) or toks[i + 2].kind != "COLON":
            raise NotEditable(LINE)
        colon = toks[i + 2]
        j = i + 3
        while j < len(toks) and toks[j].kind not in _NOT_VALUE:
            j += 1
        if j >= len(toks) or toks[j].kind != "EOL":
            raise NotEditable(VALUE)
        values = toks[i + 3 : j]
        start = values[0].start if values else colon.end
        end = values[-1].end if values else colon.end
        items.append(Item(cast("str", nxt.value), t.start, colon.end, start, end, toks[j].end))
        indent = indent if indent is not None else text[t.start : t.end]
        i = j + 1
    return Entry(tuple(toks[:first_eol]), toks[first_eol].end, tuple(items), indent)


# ---- the edit ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Piece:
    start: int
    end: int
    new: str


def same(a: object, b: object) -> bool:
    """One value to Beancount, its type included (`True` is not `Decimal(1)`; `4.5` is not `4.50`)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, Decimal) and isinstance(b, Decimal):
        return a.as_tuple() == b.as_tuple()
    return a == b


def _only(entry: Entry, spelling: str) -> Item | None:
    found = [i for i in entry.items if i.spelling == spelling]
    if len(found) > 1:
        raise NotEditable(TWICE)
    return found[0] if found else None


def _value_piece(item: Item, written: str) -> Piece:
    if item.value_start == item.value_end:
        return Piece(item.colon_end, item.colon_end, " " + written)
    return Piece(item.value_start, item.value_end, written)


@dataclass
class _Plan:
    pieces: list[Piece]
    added: list[str]  # new metadata lines, without their indent and line end
    meta: dict[str, object]  # the entry's metadata as Beancount should read it after the edit


def _metadata(r: Request, entry: Entry, old: Mapping[str, object], plan: _Plan) -> se.Refusal | None:
    for spelling in r.removes:
        item = _only(entry, spelling)
        if item is None:
            return _bad("remove_meta names a key the entry does not have")
        plan.pieces.append(Piece(item.line_start, item.line_end, ""))
        plan.meta.pop(spelling, None)
    for m in r.sets:
        present = [s for s in m.spellings if s not in r.removes and _only(entry, s) is not None]
        if len(present) > 1:
            return _bad(f"set_meta item {m.index}: the entry has two spellings of the key; remove all but one")
        if not present and any(s in r.removes for s in m.spellings):
            # INV-21 (c): only the consented cleanup renames a key (BL-0232); "Keep one" leaves a spelling present
            return _bad(f"set_meta item {m.index}: removing the key's one spelling and setting another would rename it")
        if not present:
            plan.added.append(f"{m.key}: {m.value.text}")
            plan.meta[m.key] = m.value.read
            continue
        spelling = present[0]
        if same(old[spelling], m.value.read):
            continue
        if not r.overwrite:
            return se.Refusal(se.Reason.META_CONFLICT, None, f"set_meta item {m.index}: the entry holds another value")
        item = cast("Item", _only(entry, spelling))
        plan.pieces.append(_value_piece(item, m.value.text))
        plan.meta[spelling] = m.value.read
    return None


def _bank_ids(r: Request, entry: Entry, old: Mapping[str, object], plan: _Plan) -> se.Refusal | None:
    if not r.add_ids and not r.remove_ids:
        return None
    item = _only(entry, BANK_IDS)
    written = old.get(BANK_IDS) if item is not None else ""
    if not isinstance(written, str):
        raise NotEditable(BANK_TEXT)
    held = written.split()
    if any(i not in held for i in r.remove_ids):
        return _bad("remove_bank_ids names an id the account does not hold")
    new = [i for i in r.add_ids if i not in held]
    if r.remove_ids:
        kept = [i for i in held if i not in r.remove_ids] + new
        text = " ".join(kept)
    else:
        text = " ".join([written, *new]) if written else " ".join(new)
    if text == written:
        return None
    if item is None:
        plan.added.append(f"{BANK_IDS}: {tr.quoted(text)}")
    elif text:
        plan.pieces.append(_value_piece(item, tr.quoted(text)))
    else:
        plan.pieces.append(Piece(item.line_start, item.line_end, ""))
    if text:
        plan.meta[BANK_IDS] = text
    else:
        plan.meta.pop(BANK_IDS, None)
    return None


def _open_head(r: Request, entry: Entry, opened: datetime.date, text: str, plan: _Plan) -> None:
    """The open's own line: its date (`opened` as Beancount read it, so `2019/01/01` asked as 2019-01-01 stays as
    written), currency list and booking string, each changed only when asked."""
    head = entry.head
    date, account = head[0], head[2]
    currencies = [t for t in head[3:] if t.kind == "CURRENCY"]
    booking = next((t for t in head[3:] if t.kind == "STRING"), None)
    if r.open_date is not None and r.open_date != opened:
        plan.pieces.append(Piece(date.start, date.end, r.open_date.isoformat()))
    old_codes = [cast("str", t.value) for t in currencies]
    last = currencies[-1].end if currencies else account.end
    if r.currencies is not None and list(r.currencies) != old_codes:
        sep = ", " if currencies and ", " in text[currencies[0].start : last] else ","
        listed = sep.join(r.currencies)
        if not currencies:
            plan.pieces.append(Piece(account.end, account.end, " " + listed))
        elif not r.currencies:
            plan.pieces.append(Piece(account.end, last, ""))
        else:
            plan.pieces.append(Piece(currencies[0].start, last, listed))
    if not r.booking_given:
        return
    old = cast("str | None", booking.value) if booking is not None else None
    if r.booking == old:
        return
    if r.booking is None:
        if booking is not None:
            plan.pieces.append(Piece(last, booking.end, ""))
    elif booking is None:
        plan.pieces.append(Piece(last, last, " " + tr.quoted(r.booking)))
    else:
        plan.pieces.append(Piece(booking.start, booking.end, tr.quoted(r.booking)))


def spliced(text: str, pieces: Sequence[Piece]) -> str:
    out: list[str] = []
    pos = 0
    for p in sorted(pieces, key=lambda p: (p.start, p.end)):
        if p.start < pos:
            raise NotEditable(OVERLAP)  # never: each piece owns its own tokens or lines
        out.append(text[pos : p.start])
        out.append(p.new)
        pos = p.end
    out.append(text[pos:])
    return "".join(out)


def _without_location(meta: Mapping[str, object] | None) -> dict[str, object]:
    return {k: v for k, v in (meta or {}).items() if k not in entry_keys.LOCATION}


def _booking_name(entry: port.Directive) -> str | None:
    booking = getattr(entry, "booking", None)
    return None if booking is None else str(booking.name)


def _reads_back(new: str, path: str, expected: port.Directive, booking: str | None, meta: Mapping[str, object]) -> bool:
    """Beancount's parse of the new text is one entry, with no error, equal to `expected` field by field, with the
    booking method named `booking` (an `open`'s) and with exactly `meta` (by type) besides its location."""
    entries, errors, _ = port.parse_string(new.encode(), path)
    if errors or len(entries) != 1 or type(entries[0]) is not type(expected):
        return False
    got = entries[0]
    got_meta = _without_location(got.meta)
    if set(got_meta) != set(meta) or not all(same(got_meta[k], meta[k]) for k in meta):
        return False
    if _booking_name(got) != booking:
        return False
    plain = {"meta": None, **({"booking": None} if isinstance(got, port.Open) else {})}
    return got._replace(**plain) == expected._replace(**plain)


@dataclass(frozen=True, slots=True)
class SpanText:
    path: str
    old: str  # the span's text, `\n` line ends
    newline: str


def span_text(snapshot: se.Snapshot, span: se.Span) -> SpanText:
    """The span's text with `\\n` line ends (the `Replace` primitive writes the file's own); a final line end added
    when the file has none, as `apply_edits` removes it again. Mixed line ends: `NotEditable`."""
    whole = snapshot.text(span.target.path)
    if isinstance(whole, se.Refusal):  # never: `locate` read it
        raise NotEditable(UNREAD)
    raw = whole.text[span.start : span.end]
    norm = raw.replace("\r\n", "\n") if whole.newline == "\r\n" else raw
    if "\r" in norm or norm.replace("\n", whole.newline) != raw:
        raise NotEditable(LINE_ENDS)
    return SpanText(span.target.path, norm if norm.endswith("\n") else norm + "\n", whole.newline)


def _meta_of(t: SpanText) -> dict[str, object]:
    """The entry's metadata as Beancount reads the `\\n` text the edit splices and reads back (a string over two
    lines of a CRLF file holds `\\r\\n` in the file's reading, `\\n` in this one; S0326 red team L1)."""
    entries, errors, _ = port.parse_string(t.old.encode(), t.path)
    if errors or len(entries) != 1:  # never: `locate` parsed the span alone
        raise NotEditable(ALONE)
    return _without_location(entries[0].meta)


def _open_edit(snapshot: se.Snapshot, r: Request, span: se.Span, entry_old: port.Directive) -> str | se.Refusal:
    t = span_text(snapshot, span)
    entry = read_entry(t.old, _OPEN_HEAD)
    old_meta = _meta_of(t)
    plan = _Plan([], [], dict(old_meta))
    refused = _metadata(r, entry, old_meta, plan) or _bank_ids(r, entry, old_meta, plan)
    if refused is not None:
        return refused
    _open_head(r, entry, entry_old.date, t.old, plan)
    if plan.added:
        at = entry.items[-1].line_end if entry.items else entry.head_end
        indent = entry.indent or "  "
        plan.pieces.append(Piece(at, at, "".join(f"{indent}{line}\n" for line in plan.added)))
    new = spliced(t.old, plan.pieces)
    if new == t.old:
        return new
    opened = cast("port.Open", entry_old)
    currencies = opened.currencies if r.currencies is None else (list(r.currencies) or None)
    booking = r.booking if r.booking_given else _booking_name(opened)
    expected = opened._replace(date=r.open_date or opened.date, currencies=currencies)
    if not _reads_back(new, t.path, expected, booking, plan.meta):
        return _bad("Beancount does not read the text as the requested edit")
    return new


def _close_edit(snapshot: se.Snapshot, r: Request, span: se.Span, entry_old: port.Directive) -> str | se.Refusal:
    t = span_text(snapshot, span)
    entry = read_entry(t.old, _CLOSE_HEAD)
    if r.close_date is None or r.close_date == entry_old.date:
        return t.old
    date = entry.head[0]
    new = spliced(t.old, [Piece(date.start, date.end, r.close_date.isoformat())])
    expected = entry_old._replace(date=r.close_date)
    if not _reads_back(new, t.path, expected, None, _meta_of(t)):
        return _bad("Beancount does not read the text as the requested edit")
    return new


def _accounts(snapshot: se.Snapshot, r: Request, root: str) -> se.Refusal | None:
    """Each `account` value is an account under the ledger's own root names (`grammar.parse_account`, EP-23; the root
    file's options), so `EUR` or a root this ledger renamed is refused (S0326 verifier r1 V2)."""
    names = [m for m in r.sets if m.kind == "account"]
    if not names:
        return None
    parsed = snapshot.parsed(root)
    if isinstance(parsed, se.Refusal):
        return parsed
    roots = grammar.account_roots(parsed.options)
    for m in names:
        if isinstance(grammar.parse_account(m.value.text, roots), grammar.Invalid):
            return _bad(f"set_meta item {m.index}: an account value is an account name under the ledger's roots")
    return None


def produce(snapshot: se.Snapshot, request: Mapping[str, object], root: str) -> sd.Produced | se.Refusal:
    """The plan and the intended change of one account edit (the module's docstring)."""
    r = request_of(request)
    if isinstance(r, se.Refusal):
        return r
    if (refused := _accounts(snapshot, r, root)) is not None:
        return refused
    wanted: list[tuple[se.Keyword, str]] = [("open", r.open)]
    if r.close is not None:
        wanted.append(("close", r.close))
    edits: list[se.Replace] = []
    replaces: list[sd.Replacement] = []
    for keyword, digest in wanted:
        found = find(snapshot, r.account, digest, keyword)
        if isinstance(found, se.Refusal):
            return found
        target, old_entry = found
        span = se.locate(snapshot, target)
        if isinstance(span, se.Refusal):
            return span
        try:
            made = (_open_edit if keyword == "open" else _close_edit)(snapshot, r, span, old_entry)
            unchanged = span_text(snapshot, span)
        except NotEditable as e:
            return se.Refusal(se.Reason.NOT_EDITABLE, target.path, f"the {keyword}'s text: {e}")
        if isinstance(made, se.Refusal):
            return made
        if made == unchanged.old:
            continue
        # the key of the text as `Replace` writes it, in the file's line ends (a string over two lines holds them)
        new_key = entry_keys.key_of_text(made.replace("\n", unchanged.newline), target.path)
        if new_key is None:
            # `_reads_back` parsed the `\n` text; the lexer can still refuse it in a CRLF file's line ends (a one-letter
            # currency, `E` before `\r`, is not a token; S0326 verifier r2 R2-4)
            return _bad("Beancount does not read the text in the file's line endings as one entry")
        edits.append(se.Replace(span, made))
        replaces.append(sd.Replacement(target, entry_keys.entry_key(old_entry), new_key))
    if not edits:
        return se.Refusal(se.Reason.NOTHING_TO_CHANGE, None, "the entry already is as asked")
    plan = se.EditPlan.of(snapshot, {e.span.target.path for e in edits}, edits)
    return sd.Produced(plan, sd.IntendedChange(replaces=tuple(replaces)))
