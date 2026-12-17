"""Typed metadata values as the producers write them (one home, EP-23; moved out of `txn_batch` by S1011, where S0330
built them, so the transaction builder `txn_build` and the posting edits share them). Pure: Beancount's parser only.

- **Keys** (`KEY`): Beancount's lexer's metadata key, two characters or more. `key_refusal` refuses the keys no step
  may set or remove: the identity keys (`IDENTITY_KEYS`, INV-21 (a) and (c); B-J19: only Import's, Reconcile's and
  Investments' event producers write `import-key`, each passing the keys it may write as `allowed`), Beancount's
  location keys (`filename`, `lineno`) and a `document*` key (`DOCUMENT_RULE`: an attach or a detach, TS29).
- **Values** (`value_of`): `kind` is `text`, `date`, `number` (a plain number, written as given), `bool` (`TRUE` or
  `FALSE`), `account` (one name; its roots are the caller's check), `commodity` or `amount` (`"<plain number>
  <commodity>"`); the value is written as Beancount's grammar writes it and **Beancount's reading of the written text
  must be the asked value of the asked kind** (`reads_as`, INV-02), its scale included, else `bad_request`.
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger import grammar
from ledger_engine.ledger.core import entry_keys, txn_add
from ledger_engine.ledger.core import source_edit as se

KINDS: Final = frozenset({"text", "date", "number", "bool", "account", "commodity", "amount"})
IDENTITY_KEYS: Final = frozenset(
    {"id", "transaction_id", "import-key", "external_id", "external_id_type", "ofx_id", "source_account"}
)
"""INV-21 (a): the keys that carry a transaction's identity or an import's exact match; never set or removed by a
step (INV-21 (c))."""
KEY: Final = re.compile(r"[a-z][a-zA-Z0-9\-_]{1,199}")  # Beancount's lexer's KEY: two characters or more
DOCUMENT: Final = "document"
DOCUMENT_RULE: Final = "a document key is attached or detached through the attach action, not edited here"
"""Q1 (S0330 round 1): a `document*` key links a file (Fava's `link_documents`, the mirror's document count); setting
or removing one is an attach or a detach, which `doc.txn-attach` (TS29) owns with its own gate (B.2.4 "Promotion")."""
IDENTITY: Final = "an identity key is never set or removed (INV-21)"
_DATE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_PROBE: Final = "2000-01-01 open Assets:Probe\n  kk: {}\n"


@dataclass(frozen=True, slots=True)
class Value:
    text: str  # as written in the file
    read: object  # as Beancount reads it


def _bad(detail: str) -> se.Refusal:
    return se.Refusal(se.Reason.BAD_REQUEST, None, detail)


def key_refusal(key: str, allowed: frozenset[str] = frozenset()) -> se.Refusal | None:
    """Why a step may not set or remove `key` (the module's docstring); None when it may. `allowed`: the identity keys
    the caller's producer writes (Import's key policy), never a location or `document*` key."""
    if key in IDENTITY_KEYS and key not in allowed:
        return se.Refusal(se.Reason.IDENTITY_KEY, None, IDENTITY)
    if key in entry_keys.LOCATION:
        return _bad("filename and lineno are Beancount's location, never metadata to edit")
    if key.startswith(DOCUMENT):
        return _bad(DOCUMENT_RULE)
    return None


def _text_ok(value: object) -> bool:
    return isinstance(value, str) and len(value) <= txn_add.MAX_TEXT and txn_add.safe_text(value)


def read(text: str) -> object:
    """Beancount's reading of `text` as a metadata value; a parser error or another reading: None."""
    entries, errors, _ = port.parse_string(_PROBE.format(text).encode())
    if errors or len(entries) != 1 or not entries[0].meta or "kk" not in entries[0].meta:
        return None
    return entries[0].meta["kk"]


def value_of(kind: object, value: object) -> Value | se.Refusal:
    """The value as written and as Beancount reads it (the module's docstring), or `bad_request`."""
    if kind not in KINDS or not isinstance(value, str):
        return _bad(f"a value's kind is one of {', '.join(sorted(KINDS))}, and its value text")
    if kind == "text":
        if not _text_ok(value):
            return _bad(f"a text value is at most {txn_add.MAX_TEXT} characters, without invisible characters")
        written = txn_add.quoted(value)
    elif kind == "date":
        if not _DATE.fullmatch(value):
            return _bad("a date value is YYYY-MM-DD")
        written = value
    elif kind == "number":
        if not txn_add.plain_number(value) or sum(c.isdigit() for c in value) > txn_add.MAX_DIGITS:
            return _bad(txn_add.PLAIN)
        written = value
    elif kind == "bool":
        if value not in ("TRUE", "FALSE"):
            return _bad("a true/false value is TRUE or FALSE")
        written = value
    elif kind == "amount":
        number, _, commodity = value.partition(" ")
        if not txn_add.plain_number(number) or sum(c.isdigit() for c in number) > txn_add.MAX_DIGITS:
            return _bad("an amount value is a plain number, one space and a commodity")
        if not txn_add.name_safe(commodity) or isinstance(grammar.parse_currency(commodity), grammar.Invalid):
            return _bad("an amount value is a plain number, one space and a commodity")
        written = value
    else:  # account or commodity: one name
        if not txn_add.name_safe(value) or not value or any(c.isspace() or c in '";\\' for c in value):
            return _bad(txn_add.NAME_RULE.format(what=f"an {kind} value must be one name"))
        if kind == "commodity" and isinstance(grammar.parse_currency(value), grammar.Invalid):
            return _bad("a commodity value is a currency as Beancount reads one")  # EP-23: the currency grammar
        written = value
    got = read(written)
    if not reads_as(str(kind), value, got):
        return _bad(f"Beancount does not read the value as a {kind}")
    return Value(written, got)


def reads_as(kind: str, given: str, read: object) -> bool:
    """Beancount's reading of a written value is the asked value of the asked kind (INV-02)."""
    match kind:
        case "text" | "account" | "commodity":
            return isinstance(read, str) and read == given
        case "date":
            return type(read) is datetime.date and read.isoformat() == given
        case "number":
            return isinstance(read, Decimal) and read.as_tuple() == Decimal(given).as_tuple()  # exact: the written text
        case "bool":
            return type(read) is bool and read == (given == "TRUE")
        case _:  # amount
            number, _, commodity = given.partition(" ")
            got = getattr(read, "number", None)
            return (
                isinstance(got, Decimal)
                and got.as_tuple() == Decimal(number).as_tuple()  # exact: the written text
                and getattr(read, "currency", None) == commodity
            )
