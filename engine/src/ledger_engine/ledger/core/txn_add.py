"""The `txn.add` mutator's edit producer: one new transaction (intent-table row `txn.add`; ADR-0009: every mutator is
an edit producer; shared-layer §2.7; S0235). Pure over the snapshot: Beancount's parser only, nothing read or written.

**The request** (`PreviewParams.request`, JSON the sidecar's operation builds; every key present, no other key):
`{"date": "YYYY-MM-DD", "flag": "*" | "!", "payee": text | null, "narration": text, "tags": [name], "links": [name],
"postings": [{"account": name, "amount": decimal text | null, "commodity": code | null}]}`. Example, a 45.00 USD dinner
paid by card: `{"date": "2026-12-03", "flag": "*", "payee": "Corner Bistro", "narration": "Dinner", "tags": [],
"links": [], "postings": [{"account": "Expenses:Food", "amount": "45.00", "commodity": "USD"}, {"account":
"Liabilities:Card", "amount": null, "commodity": null}]}`, written as

    2026-12-03 * "Corner Bistro" "Dinner"
      Expenses:Food  45.00 USD
      Liabilities:Card

**The rules**, each refused `bad_request` (`source_edit.Reason.BAD_REQUEST`, the preview's step `plan`), nothing
planned:
- the shape above: a real ISO date; the flag `*` or `!`; payee and narration without a control character or a line or
  paragraph separator (a line end inside a string would end Fava's span inside the entry, `source_edit` rule 1), at
  most `MAX_TEXT` characters; tags and links each a Beancount tag name (`[A-Za-z0-9-_/.]`), each once; 2 to
  `MAX_POSTINGS` postings; an amount with its commodity, or neither; at most one posting without an amount
  (Beancount fills it in). The amount is text, written exactly as given and never re-formatted (INV-06); the
  operation sends the wire's plain notation (`app.ops.fields.Money`);
- **Beancount reads the text back as exactly the request** (`matches`): one transaction, no parser error, the date,
  flag, payee (absent and empty told apart), narration, tags, links, and each posting's account, number and
  commodity, with no cost, price, flag or metadata; each amount is one number Beancount's lexer reads alone, with the
  text given (`beancount_port.written_numbers`: no expression, no exponent), and the parsed number has its digits and
  scale. Beancount is the oracle of the text (INV-02):
  quoting and escaping are checked, never assumed, and an account or commodity its grammar refuses is refused here.

Accounting is not checked (ADR-0067): a transaction that does not balance, or names an account not open on its date,
is planned, and the contract's load lists Beancount's error as a new error. Whether each account is one the ledger
knows (INV-15: never an invented account) is the operation's check against the mirror (BL-0400); this producer writes
only the names it is given and never an `open`.

**Where it goes:** where Fava's `insert-entry` options route it, else at the end of the root file
(`source_edit.route_insert` with the snapshot's first file as the default: the preview puts the root first).
**Stated limits:** a ledger whose root names are not Beancount's defaults is refused, since the text is parsed alone
with Beancount's default options (the splicing primitives' own parse, `source_edit._entry_of`, does the same: refuse
first, BL-0402); no metadata, cost or price is written (a later row when a flow needs them).
"""

from __future__ import annotations

import datetime
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, cast

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se

MUTATOR: Final = "txn.add"
MAX_TEXT: Final = 1000
MAX_POSTINGS: Final = 100
KEYS: Final = frozenset({"date", "flag", "payee", "narration", "tags", "links", "postings"})
POSTING_KEYS: Final = frozenset({"account", "amount", "commodity"})
FLAGS: Final = frozenset({"*", "!"})
_DATE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TAG: Final = re.compile(r"[A-Za-z0-9\-_/.]+")
_NAME: Final = re.compile(r"[^\s\"\\;]{1,200}")  # an account or commodity before Beancount's grammar reads it
_UNSAFE: Final = frozenset({"Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn"})  # controls, format, separators, unassigned
LOCATION: Final = frozenset({"filename", "lineno"})


@dataclass(frozen=True, slots=True)
class Leg:
    """One posting of the request: the account, and the amount as written with its commodity (None: left out)."""

    account: str
    amount: str | None
    commodity: str | None


@dataclass(frozen=True, slots=True)
class Request:
    date: datetime.date
    flag: Literal["*", "!"]
    payee: str | None
    narration: str
    tags: tuple[str, ...]
    links: tuple[str, ...]
    legs: tuple[Leg, ...]


def _bad(detail: str) -> se.Refusal:
    return se.Refusal(se.Reason.BAD_REQUEST, None, detail)


def _text_ok(value: object) -> bool:
    return (
        isinstance(value, str) and len(value) <= MAX_TEXT and not any(unicodedata.category(c) in _UNSAFE for c in value)
    )


def _names(value: object, what: str) -> tuple[str, ...] | se.Refusal:
    if not isinstance(value, list):
        return _bad(f"{what} must be a list")
    items = cast("list[object]", value)
    if not all(isinstance(t, str) and _TAG.fullmatch(t) for t in items) or len(set(items)) != len(items):
        return _bad(f"each of {what} must be a name of letters, digits and - _ / ., once")
    return tuple(sorted(cast("list[str]", items)))


def _leg(value: object) -> Leg | se.Refusal:
    if not isinstance(value, dict):
        return _bad("a posting must be an object")
    o = cast("dict[str, object]", value)
    if frozenset(o) != POSTING_KEYS:
        return _bad("a posting has exactly account, amount and commodity")
    account, amount, commodity = o["account"], o["amount"], o["commodity"]
    if not isinstance(account, str) or not _NAME.fullmatch(account):
        return _bad("a posting's account must be one account name")
    if (amount is None) != (commodity is None):
        return _bad("a posting has an amount with its commodity, or neither")
    if amount is not None and (not isinstance(amount, str) or not _NAME.fullmatch(amount)):
        return _bad("an amount must be one number as written")
    if commodity is not None and (not isinstance(commodity, str) or not _NAME.fullmatch(commodity)):
        return _bad("a commodity must be one commodity code")
    return Leg(account, amount, commodity)


def request_of(value: Mapping[str, object]) -> Request | se.Refusal:
    """The request, checked for its shape (the module's first rule); Beancount's reading is `matches`'."""
    if frozenset(value) != KEYS:
        return _bad("the request has exactly date, flag, payee, narration, tags, links and postings")
    date, flag, payee, narration = value["date"], value["flag"], value["payee"], value["narration"]
    if not isinstance(date, str) or not _DATE.fullmatch(date):
        return _bad("date must be YYYY-MM-DD")
    try:
        day = datetime.date.fromisoformat(date)
    except ValueError:
        return _bad("date must be a real date")
    if flag not in FLAGS:
        return _bad("flag must be * or !")
    if not (payee is None or _text_ok(payee)) or not _text_ok(narration):
        return _bad(f"payee and narration are text of at most {MAX_TEXT} characters, without control characters")
    tags = _names(value["tags"], "tags")
    if isinstance(tags, se.Refusal):
        return tags
    links = _names(value["links"], "links")
    if isinstance(links, se.Refusal):
        return links
    postings = value["postings"]
    if not isinstance(postings, list) or not 2 <= len(cast("list[object]", postings)) <= MAX_POSTINGS:
        return _bad(f"a transaction has 2 to {MAX_POSTINGS} postings")
    legs: list[Leg] = []
    for item in cast("list[object]", postings):
        leg = _leg(item)
        if isinstance(leg, se.Refusal):
            return leg
        legs.append(leg)
    if sum(1 for leg in legs if leg.amount is None) > 1:
        return _bad("at most one posting may leave its amount out")
    return Request(
        day,
        cast("Literal['*', '!']", flag),
        cast("str | None", payee),
        cast("str", narration),
        tags,
        links,
        tuple(legs),
    )


def _quoted(text: str) -> str:
    """A Beancount string: a backslash and a double quote escaped (the lexer reads `\\\\` and `\\"` back)."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def text_of(r: Request) -> str:
    """The transaction's text: the first line (date, flag, payee if given, narration, tags, links, sorted), then each
    posting on its own line, indented two spaces, the amount two spaces after the account, as written."""
    head = [r.date.isoformat(), r.flag]
    if r.payee is not None:
        head.append(_quoted(r.payee))
    head.append(_quoted(r.narration))
    head += [f"#{t}" for t in r.tags] + [f"^{link}" for link in r.links]
    lines = [" ".join(head)]
    for leg in r.legs:
        lines.append(f"  {leg.account}" if leg.amount is None else f"  {leg.account}  {leg.amount} {leg.commodity}")
    return "\n".join(lines) + "\n"


def _only_location(meta: Mapping[str, object] | None) -> bool:
    return meta is None or set(meta) <= LOCATION


def _posting_is(p: port.Posting, leg: Leg, written: port.WrittenNumber | None) -> bool:
    """The parsed posting is the leg: its account, no cost, price, flag or metadata, and either no number (the leg
    leaves its amount out) or the number Beancount's lexer read alone where the leg's amount was written, with its
    digits and scale, and the leg's commodity."""
    if p.account != leg.account or p.cost is not None or p.price is not None or p.flag is not None:
        return False
    if not _only_location(p.meta):
        return False
    number = getattr(p.units, "number", None)
    if leg.amount is None:
        return written is None and not isinstance(number, Decimal)
    return (
        written is not None
        and written.text == leg.amount
        and written.used is not None
        and isinstance(number, Decimal)
        and number.as_tuple() == written.used.as_tuple()
        and getattr(p.units, "currency", None) == leg.commodity
    )


def matches(entries: Sequence[port.Directive], errors: Sequence[port.BeancountError], text: str, r: Request) -> bool:
    """Beancount's parse of `text` is exactly the request (the module's second rule): the numbers its lexer reads in
    the text are the legs' amounts, one each, in order, each alone (no expression)."""
    if errors or len(entries) != 1 or not isinstance(entries[0], port.Transaction):
        return False
    t = entries[0]
    numbers = list(port.written_numbers(text.encode("utf-8")))
    amounts = [leg for leg in r.legs if leg.amount is not None]
    if len(numbers) != len(amounts):
        return False
    by_leg = dict(zip((id(leg) for leg in amounts), numbers, strict=True))
    return (
        t.date == r.date
        and t.flag == r.flag
        and t.payee == r.payee
        and t.narration == r.narration
        and t.tags == frozenset(r.tags)
        and t.links == frozenset(r.links)
        and _only_location(t.meta)
        and len(t.postings) == len(r.legs)
        and all(_posting_is(p, leg, by_leg.get(id(leg))) for p, leg in zip(t.postings, r.legs, strict=True))
    )


def produce(snapshot: se.Snapshot, request: Mapping[str, object]) -> sd.Produced | se.Refusal:
    """The plan and the intended change of one new transaction (the module's docstring)."""
    r = request_of(request)
    if isinstance(r, se.Refusal):
        return r
    if not snapshot.files:
        return se.Refusal(se.Reason.MISSING_FILE, None, "the snapshot holds no file")
    root = next(iter(snapshot.files))
    text = text_of(r)
    entries, errors, _ = port.parse_string(text.encode("utf-8"), root)
    if not matches(entries, errors, text, r):
        return _bad("Beancount does not read the text as the requested transaction")
    insert = se.route_insert(snapshot, text, root)
    if isinstance(insert, se.Refusal):
        return insert
    key = entry_keys.key_of_text(text, insert.path)
    if key is None:  # never: the text parsed alone as one transaction just above
        return _bad("the text does not parse as one entry in its file")
    plan = se.EditPlan.of(snapshot, {insert.path}, (insert,))
    return sd.Produced(plan, sd.IntendedChange(inserts=(sd.Insertion(insert.path, key),)))
