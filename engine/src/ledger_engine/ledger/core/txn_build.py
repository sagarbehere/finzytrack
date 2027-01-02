"""The engine's one transaction builder (A-transactions B.2.4 B-J16, TS4; I-investments [JR-M12]; S1011): the text of
one new transaction from its request, held to Beancount's reading of it. `txn.batch`'s adds use it; Import's
`import.commit` (A-import I7) reuses it with its key policy (`allowed`: the identity keys it writes); `txn.add` is a
request adapter over it (S1021, BL-0493, broad review R-19: `txn_add` maps its postings' `amount` to `units`). Pure:
Beancount's parser only.

**The request** (one item of `txn.batch`'s `adds`): `{"date": "YYYY-MM-DD", "flag", "narration", "postings": [...],
"payee"?, "tags"?, "links"?, "meta"?}`:
- `flag`: one character Beancount reads as a transaction's flag (`text_rules.TXN_FLAGS`); `payee` text or null (left
  out: none); `narration` text; `tags`, `links`: lists of Beancount tag names, each once;
- `meta`: the transaction's metadata, a list of `{"key", "kind", "value"}` (`meta_values`: typed, each key once);
- `postings`: one or more `{"account", "units"?, "commodity"?, "cost"?, "price"?, "meta"?}`, each part as a posting
  edit's (`postings`' docstring: `units` a plain number written as given, null or left out to leave the number out
  for Beancount to fill in; `commodity` null or left out for none; `cost` every form Beancount reads, `{}` with a
  per-unit number, a total or both, `{{total}}`, a date and a label, an empty `{}` or a lot spec alone for a
  reduction; `price` `@` or `@@`); `meta` as the transaction's.
Example, a sale whose lot Beancount picks by the account's booking method:

    {"date": "2024-03-01", "flag": "*", "payee": "Broker", "narration": "sell", "postings": [
      {"account": "Assets:Broker", "units": "-5", "commodity": "VTI", "cost": {"form": "{}"},
       "price": {"form": "@", "number": "120.00", "currency": "USD"}},
      {"account": "Assets:Cash", "units": "600.00", "commodity": "USD"}, {"account": "Income:Gains"}]}

is written

    2024-03-01 * "Broker" "sell"
      Assets:Broker  -5 VTI {} @ 120.00 USD
      Assets:Cash  600.00 USD
      Income:Gains

**The text** (`text_of`, the one writer of a new transaction's text: `concept_counters`' `transaction-text`): the
first line (date, flag, the payee when given, the narration, tags then links, sorted), the transaction's metadata
lines indented two spaces, then each posting indented two spaces (`postings.Add.lines`: the amount two spaces after
the account, its metadata indented four).

**The rules**, each refused before anything is planned:
- the shape (`bad_request`); the texts follow the invisible-character rule (`text_rules.safe_text`) and names the
  names' rule, with no count of postings and no length of any text (the owner's Q3, 2026-12-10: "Remove all four");
- **at most one posting with no number** (Beancount fills one in; two are its `CategorizationError`, which drops the
  transaction) and, after the read-back, **at least one with a number** (none: Beancount books nothing;
  `postings.booking_refusal`);
- an identity key (`meta_values.IDENTITY_KEYS`) not in `allowed` is refused `identity_key` (INV-21 (c), B-J19); a
  location key or a `document*` key `bad_request`;
- **Beancount reads the text back as exactly the request** (INV-02, `reads`): one transaction, no parser error, the
  date, flag, payee (absent and empty told apart), narration, tags, links and metadata (by type and scale, in order),
  and each posting as asked with its written cost and price as Beancount's parser received them
  (`postings.reads_as`, its record `recording_written`), and **each posting's units written exactly as asked**: the
  first number Beancount's lexer reads on the posting's line, read alone, has the request's characters
  (`beancount_port.written_numbers`; `txn_add`'s rule since S0235, the one builder's since S1021 D2: `+45.00`,
  `045.00` or `(45.00)` book as `45.00` and are still not the text asked);
- **before that read-back**, as a posting edit's (`postings.shape_refusal`, S1079, BL-1195), each with its own
  reason: a price below zero (`negative_price`), units left out under a total price `@@` or a cost
  (`units_left_out`), zero units under `@@` or a cost's total (`zero_under_total`).

Accounting is not checked (ADR-0067; the owner, 2026-12-17: "Show later only"): a sale Beancount cannot book (no lot
matches, an ambiguous `{}` under STRICT, `{}` under NONE, any sale under AVERAGE), an unbalanced transaction, an
account not open: planned, and the contract lists Beancount's error. Beancount books no posting of such a sale, so
the mirror shows it nowhere until BL-1013 (before TS23) keeps such transactions in Transactions.
**Stated limits:** the text is read alone with Beancount's default root names (a renamed root is the caller's check,
`txn_batch._accounts`, BL-0402).
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Final, cast

from ledger_engine.kernel import place
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import meta_values as mv
from ledger_engine.ledger.core import postings as pe
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.core import text_rules as tr

FLAGS: Final = tr.TXN_FLAGS
REQUIRED: Final = frozenset({"date", "flag", "narration", "postings"})
OPTIONAL: Final = frozenset({"payee", "tags", "links", "meta"})
META_KEYS: Final = frozenset({"key", "kind", "value"})
POSTING_KEYS: Final = frozenset({*pe.FIELDS, "meta"})
TWO_LEFT_OUT: Final = "at most one posting may leave its number out (Beancount fills in one)"
INDENT: Final = "  "

type Meta = tuple[tuple[str, mv.Value], ...]


@dataclass(frozen=True, slots=True)
class Txn:
    """One new transaction as asked (the module's docstring)."""

    date: datetime.date
    flag: str
    payee: str | None
    narration: str
    tags: tuple[str, ...]
    links: tuple[str, ...]
    meta: Meta
    postings: tuple[pe.Add, ...]
    meta_accounts: tuple[str, ...] = ()  # the `account`-kind metadata values, for the caller's root check (F4)


def _bad(detail: str) -> se.Refusal:
    return se.Refusal(se.Reason.BAD_REQUEST, None, detail)


def _text_ok(value: object) -> bool:
    return isinstance(value, str) and tr.safe_text(value)


def _names(value: object, what: str) -> tuple[str, ...] | se.Refusal:
    if not isinstance(value, list):
        return _bad(f"{what} must be a list")
    items = cast("list[object]", value)
    if not all(isinstance(t, str) and tr.TAG.fullmatch(t) for t in items) or len(set(items)) != len(items):
        return _bad(f"each of {what} must be a name of letters, digits and - _ / ., once")
    return tuple(sorted(cast("list[str]", items)))


def meta_of(value: object, allowed: frozenset[str]) -> Meta | se.Refusal:
    """A list of `{key, kind, value}` (`meta_values`' rules); a key given twice is Beancount's parser error, refused
    by the read-back."""
    if not isinstance(value, list):
        return _bad("meta must be a list")
    out: list[tuple[str, mv.Value]] = []
    for i, item in enumerate(cast("list[object]", value)):
        if not isinstance(item, dict) or frozenset(cast("dict[str, object]", item)) != META_KEYS:
            return _bad(f"meta item {i} is {{key, kind, value}}")
        o = cast("dict[str, object]", item)
        key = o["key"]
        if not isinstance(key, str) or not mv.KEY.fullmatch(key):
            return _bad(f"meta item {i}: a key is a Beancount metadata key")
        if (refused := mv.key_refusal(key, allowed)) is not None:
            return refused
        v = mv.value_of(o["kind"], o["value"])
        if isinstance(v, se.Refusal):
            return v
        out.append((key, v))
    return tuple(out)


def _posting(i: int, value: object, allowed: frozenset[str]) -> pe.Add | se.Refusal:
    if not isinstance(value, dict):
        return _bad(f"posting {i} must be an object")
    o = cast("dict[str, object]", value)
    if "account" not in o or not frozenset(o) <= POSTING_KEYS:
        return _bad(f"posting {i} is {{account, units?, commodity?, cost?, price?, meta?}}")
    meta = meta_of(o["meta"], allowed) if "meta" in o else ()
    if isinstance(meta, se.Refusal):
        return meta
    parts = pe.parts_of(o)
    if isinstance(parts, se.Refusal):
        return parts
    return pe.Add(
        cast("str", parts["account"]),
        cast("str | None", parts.get("units")),
        cast("str | None", parts.get("commodity")),
        cast("pe.Cost | None", parts.get("cost")),
        cast("pe.Price | None", parts.get("price")),
        meta,
    )


def spec_of(value: object, allowed: frozenset[str] = frozenset()) -> Txn | se.Refusal:
    """One transaction's request, checked for its shape (the module's rules up to Beancount's reading)."""
    if not isinstance(value, dict):
        return _bad("a transaction to add is an object")
    o = cast("dict[str, object]", value)
    keys = frozenset(o)
    if not keys >= REQUIRED or not keys <= REQUIRED | OPTIONAL:
        return _bad("a transaction to add has date, flag, narration and postings, and payee, tags, links, meta or none")
    date = o["date"]
    if not isinstance(date, str) or not tr.DATE.fullmatch(date):
        return _bad("date must be YYYY-MM-DD")
    try:
        day = datetime.date.fromisoformat(date)
    except ValueError:
        return _bad("date must be a real date")
    flag = o["flag"]
    if not isinstance(flag, str) or flag not in FLAGS:
        return _bad("flag must be one character Beancount reads as a transaction's flag")
    payee = o.get("payee")
    if not (payee is None or _text_ok(payee)) or not _text_ok(o["narration"]):
        return _bad("payee and narration are text without control characters or invisible format characters")
    tags = _names(o.get("tags", []), "tags")
    if isinstance(tags, se.Refusal):
        return tags
    links = _names(o.get("links", []), "links")
    if isinstance(links, se.Refusal):
        return links
    meta = meta_of(o.get("meta", []), allowed)
    if isinstance(meta, se.Refusal):
        return meta
    items = o["postings"]
    if not isinstance(items, list) or not items:
        return _bad("postings is a list of one or more postings")
    checked = cast("list[object]", items)
    legs: list[pe.Add] = []
    for i, item in enumerate(checked):
        leg = _posting(i, item, allowed)
        if isinstance(leg, se.Refusal):
            return leg
        legs.append(leg)
    left_out = sum(1 for leg in legs if leg.units is None)
    if left_out > 1:
        return _bad(TWO_LEFT_OUT)
    return Txn(
        day,
        flag,
        cast("str | None", payee),
        cast("str", o["narration"]),
        tags,
        links,
        meta,
        tuple(legs),
        _account_values([o.get("meta", []), *(cast("dict[str, object]", p).get("meta", []) for p in checked)]),
    )


def _account_values(lists: list[object]) -> tuple[str, ...]:
    """The values of `account`-kind metadata items in already checked lists (`meta_of`)."""
    out: list[str] = []
    for items in lists:
        for item in cast("list[dict[str, object]]", items):
            if item["kind"] == "account":
                out.append(cast("str", item["value"]))
    return tuple(out)


# @concept transaction-text
def text_of(t: Txn) -> str:
    """The transaction's text (the module's "The text")."""
    head = [t.date.isoformat(), t.flag]
    if t.payee is not None:
        head.append(tr.quoted(t.payee))
    head.append(tr.quoted(t.narration))
    head += [f"#{x}" for x in t.tags] + [f"^{x}" for x in t.links]
    out = " ".join(head) + "\n"
    out += "".join(f"{INDENT}{k}: {v.text}\n" for k, v in t.meta)
    out += "".join(p.lines(INDENT) for p in t.postings)
    return out


def _head_reads(got: port.Transaction, t: Txn) -> bool:
    meta = {k: v for k, v in (got.meta or {}).items() if k not in entry_keys.LOCATION}
    return (
        got.date == t.date
        and got.flag == t.flag
        and got.payee == t.payee
        and got.narration == t.narration
        and got.tags == frozenset(t.tags)
        and got.links == frozenset(t.links)
        and repr(meta) == repr({k: v.read for k, v in t.meta})  # by type and scale, in order
    )


def _units_as_written(text: str, got: port.Transaction, t: Txn) -> bool:
    """Each posting with units asked: the first number Beancount's lexer reads on its line is read alone, with
    exactly the request's characters (the module's rules; S1021 D2)."""
    first: dict[int, port.WrittenNumber] = {}
    for n in port.written_numbers(text.encode("utf-8")):
        first.setdefault(n.lineno, n)
    for p, asked in zip(got.postings, t.postings, strict=True):
        if asked.units is None:
            continue
        n = first.get(place.lineno(p.meta) or 0)
        if n is None or n.used is None or n.text != asked.units:
            return False
    return True


def reads(text: str, path: str, t: Txn) -> se.Refusal | None:
    """Beancount's reading of `text` (as the file `path`) is exactly `t` (the module's rules); None when it is."""
    expects = [pe.Expect(None, None, None, a) for a in t.postings]
    if (shape := pe.shape_refusal(expects)) is not None:
        return shape  # S1079 (BL-1195): its reason, before the read-back
    read = pe.parse_alone(text, path)
    if read is None:
        return _bad("Beancount does not read the text as one transaction")
    got, forms = read
    if not _head_reads(got, t) or not pe.reads_as(got, forms, expects) or not _units_as_written(text, got, t):
        return _bad("Beancount does not read the text as the requested transaction")
    if (why := pe.booking_refusal(got)) is not None:
        return _bad(why)
    return None


def build(value: object, path: str, allowed: frozenset[str] = frozenset()) -> tuple[Txn, str] | se.Refusal:
    """The checked request and its text, read back by Beancount as the file `path` (the module's docstring)."""
    t = spec_of(value, allowed)
    if isinstance(t, se.Refusal):
        return t
    text = text_of(t)
    refused = reads(text, path, t)
    return refused if refused is not None else (t, text)
