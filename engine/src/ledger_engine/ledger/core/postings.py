"""The `txn.batch` producer's posting edits (A-transactions B.2.9 TS3, B.2.4 the `txn.batch` row; S1010): each written
posting named by its place among the transaction's written postings (`source_posting_index`, from 0, as the mirror
shows it), its account, units, commodity, cost and price changed, a posting added, a posting removed. Pure over the
entry's text: Beancount's lexer and parser only (`entry_text`, `beancount_port`).

**The request** (an edit's `"postings"`, a list applied in order after the edit's other fields): each item one of
- `{"index": i, "account"?, "units"?, "commodity"?, "cost"?, "price"?}`, at least one of the five: the written posting
  at place `i` of the transaction as the caller read it (its base: places never shift when an earlier edit of the
  same transaction removes a posting);
  - `account`: an account under the ledger's root names;
  - `units`: the units' number as a plain number (`-12.500`: written as given, its scale and trailing zeros kept), or
    null: the number left out for Beancount to fill in (`Assets:Cash  USD`);
  - `commodity`: the units' commodity, or null: left out (`Assets:Cash  -10`, Beancount infers it); both null leave
    the amount out (`Assets:Cash`);
  - `cost`: the whole cost as it is to be written, or null for none: `{"form": "{}" | "{{}}", "per"?, "total"?,
    "currency"?, "date"?, "label"?}`, each part left out not written. `{}` takes a per-unit number, a total, or both
    (`{5 # 950 USD}`); `{{}}` a total only (Beancount ignores a per-unit number in it and says so). Every form
    Beancount reads is allowed: an empty `{}`, a date alone `{2024-01-10}`, a label alone `{"first"}` (a reduction's
    lot spec), `{{26140.00 USD, 2026-11-30, "valued at statement"}}`. Written `{per # total CUR, date, "label"}`;
  - `price`: `{"form": "@" | "@@", "number", "currency"}` or null for none. **Q4** (owner, 2026-12-10, "Keep the
    total (Recommended)"; Δ15, L3-03): a units edit never touches the price, so `-10 VTI @@ 2300.00 USD` with units
    `-5` keeps `@@ 2300.00 USD` (Beancount's parser then reads 460 per unit); a `@` price per unit stays per unit;
- `{"remove": i}`: the written posting at place `i`, with its own metadata lines (and any comment line between its
  first and last), never a comment line after it;
- `{"add": {"account", "units"?, "commodity"?, "cost"?, "price"?}}`: a new posting after the last posting's last
  line (its metadata included), indented as the first posting, `account  units commodity {cost} @ price`.
Several items on one place compose, a later value winning; an item on a removed place, a place out of range, a
place removed twice and every posting removed with none added (a delete: TS4) are refused `bad_request`; so,
after Beancount's read-back (`booking_refusal`, S1010 round 1), is no posting left with a written number (RF-1:
Beancount loads that with no posting and no error, so nothing could name it again: a delete). **Before the
read-back** (`shape_refusal`, S1079, BL-1195), on a posting the edit sets the units, cost or price of, or adds, each
with its own reason: a price below zero (`negative_price`), the units left out under a total price `@@` or a cost
(`units_left_out`; S1011 RT-1: Beancount mishandles them), zero units under `@@` or a cost's total (`# total`,
`{{}}`; `zero_under_total`, F6). A value
asked that is the posting's own (the same number with the same scale, the same written cost or price) changes
nothing, so an edit of only such values is "nothing to change".

**The splice** (ADR-0009's amendment: never re-printed): a posting line is read token by token (`entry_text`) as
Beancount's grammar writes it, `[flag] ACCOUNT [number-expression] [CURRENCY] [{cost} | {{cost}}] [@ | @@ price]`,
and only the asked part's characters change: the account token; the number's characters (an expression whole); the
currency token; the cost from its brace to its brace; the price from its `@` to its last token. A part added goes
after the part before it with one space (two after the account); a part removed goes with the spaces before it.
Every other character stays: the posting's flag, spacing, its comment, its metadata lines, the other postings.

**Beancount reads it back as asked** (INV-02; `reads_as`): the new text alone is parsed by Beancount with its own
record of how each posting was written (`beancount_port.recording_written`), and every posting must be the asked
one, in order: an untouched posting exactly as before (its parse and its written form); an edited or added one with
the asked account, number (digits and scale) and commodity, its own flag and metadata, and the asked cost and price
as Beancount's parser received them (the form, each number exactly, the currency, date and label); a part not asked
as it was. Beancount, never this module, divides a `@@` total by the units.

**Stated limits:** a posting line holding a token outside that grammar (a one-letter commodity Beancount's lexer
reads as `CAPITAL`) refuses a change of that posting (`target_not_editable`); a merge cost `{*}` is Beancount's
parser error, so its transaction is not one Finzytrack edits. Posting metadata is not edited here (passes through
byte for byte).
"""

from __future__ import annotations

import datetime
import enum
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final, cast

from ledger_engine.kernel import grammar, place
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import entry_text as et
from ledger_engine.ledger.core import meta_values as mv
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.core import text_rules as tr


class Keep(enum.Enum):
    """A part the request leaves as it is."""

    KEEP = 0


KEEP: Final = Keep.KEEP
FIELDS: Final = frozenset({"account", "units", "commodity", "cost", "price"})
COST_KEYS: Final = frozenset({"form", "per", "total", "currency", "date", "label"})
PRICE_KEYS: Final = frozenset({"form", "number", "currency"})
_FLAGS: Final = frozenset({"FLAG", "ASTERISK", "HASH", "CAPITAL"})  # a posting's flag (Beancount's `optflag`)
_NUMBER: Final = frozenset({"NUMBER", "PLUS", "MINUS", "ASTERISK", "SLASH", "LPAREN", "RPAREN"})  # `number_expr`
_CLOSE: Final = {"LCURL": "RCURL", "LCURLCURL": "RCURLCURL"}
POSTING_LINE: Final = "a posting line of another shape"
POSTINGS_READ: Final = "the postings do not read as written"


def _dec(text: str) -> Decimal:
    """A number of the request: its plain-number text, checked by `text_rules.amount_refusal`."""
    return Decimal(text)  # exact: the written text of a plain number


def _bad(detail: str) -> se.Refusal:
    return se.Refusal(se.Reason.BAD_REQUEST, None, detail)


# ---- the request ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Cost:
    """A cost as it is to be written (the module's docstring): `total_form` for `{{}}`; the numbers as given."""

    total_form: bool
    per: str | None
    total: str | None
    currency: str | None
    date: datetime.date | None
    label: str | None

    def text(self) -> str:
        amount: list[str] = []
        if self.total_form:
            amount += [] if self.total is None else [self.total]
        else:
            amount += [] if self.per is None else [self.per]
            amount += [] if self.total is None else ["#", self.total]
        if self.currency is not None:
            amount.append(self.currency)
        parts = [" ".join(amount)] if amount else []
        if self.date is not None:
            parts.append(self.date.isoformat())
        if self.label is not None:
            parts.append(tr.quoted(self.label))
        inner = ", ".join(parts)
        return "{{" + inner + "}}" if self.total_form else "{" + inner + "}"

    def facts(self) -> tuple[object, ...]:
        """As Beancount's parser receives it (`port.WrittenPosting`'s cost fields), numbers exactly."""
        return (
            "{{}}" if self.total_form else "{}",
            None if self.per is None else _dec(self.per).as_tuple(),
            None if self.total is None else _dec(self.total).as_tuple(),
            self.currency,
            self.date,
            self.label,
        )


@dataclass(frozen=True, slots=True)
class Price:
    total_form: bool
    number: str
    currency: str

    def text(self) -> str:
        return f"{'@@' if self.total_form else '@'} {self.number} {self.currency}"

    def facts(self) -> tuple[object, ...]:
        return ("@@" if self.total_form else "@", _dec(self.number).as_tuple())


@dataclass(frozen=True, slots=True)
class Change:
    """The parts asked of the written posting at `index` (`KEEP`: as it is)."""

    index: int
    account: str | Keep = KEEP
    units: str | Keep | None = KEEP
    commodity: str | Keep | None = KEEP
    cost: Cost | Keep | None = KEEP
    price: Price | Keep | None = KEEP

    def then(self, later: Change) -> Change:
        def pick[T](a: T | Keep, b: T | Keep) -> T | Keep:
            return a if b is KEEP else b

        return Change(
            self.index,
            pick(self.account, later.account),
            pick(self.units, later.units),
            pick(self.commodity, later.commodity),
            pick(self.cost, later.cost),
            pick(self.price, later.price),
        )


@dataclass(frozen=True, slots=True)
class Remove:
    index: int


@dataclass(frozen=True, slots=True)
class Add:
    """A new posting: `account  units commodity {cost} @ price`, then its own metadata lines (`meta`: each key with
    its value as written and as Beancount reads it; the transaction builder's, S1011; an edit's added posting has
    none)."""

    account: str
    units: str | None
    commodity: str | None
    cost: Cost | None
    price: Price | None
    meta: tuple[tuple[str, mv.Value], ...] = ()

    def text(self) -> str:
        out = self.account
        amount = " ".join(x for x in (self.units, self.commodity) if x is not None)
        if amount:
            out += "  " + amount
        if self.cost is not None:
            out += " " + self.cost.text()
        if self.price is not None:
            out += " " + self.price.text()
        return out

    def lines(self, indent: str) -> str:
        """The posting's line and its metadata lines (indented twice), each ending in `\n`."""
        return f"{indent}{self.text()}\n" + "".join(f"{indent}{indent}{k}: {v.text}\n" for k, v in self.meta)

    def meta_read(self) -> dict[str, object]:
        return {k: v.read for k, v in self.meta}


type Op = Change | Remove | Add


def _number(value: object, what: str) -> str | se.Refusal:
    if not isinstance(value, str):
        return _bad(f"{what} is a plain number as text")
    refused = tr.amount_refusal(value)
    return refused if refused is not None else value


def _commodity(value: object, what: str) -> str | se.Refusal:
    if isinstance(value, str) and not tr.name_safe(value):
        return _bad(tr.NAME_RULE.format(what=f"{what} is one commodity code"))
    if not isinstance(value, str) or isinstance(grammar.parse_currency(value), grammar.Invalid):
        return _bad(f"{what} is a commodity as Beancount reads one")  # EP-23: the currency grammar
    return value


def _account(value: object) -> str | se.Refusal:
    if not isinstance(value, str) or not value or not tr.name_safe(value):
        return _bad(tr.NAME_RULE.format(what="a posting's account must be one account name"))
    if any(c.isspace() or c in '";\\' for c in value):
        return _bad(tr.NAME_RULE.format(what="a posting's account must be one account name"))
    return value  # its roots: `txn_batch._accounts`, against the ledger's own root names


def _cost(value: object) -> Cost | se.Refusal | None:
    if value is None:
        return None
    if (
        not isinstance(value, dict)
        or "form" not in value
        or not frozenset(cast("dict[str, object]", value)) <= COST_KEYS
    ):
        return _bad("a cost is null or {form, per?, total?, currency?, date?, label?}")
    o = cast("dict[str, object]", value)
    if o["form"] not in ("{}", "{{}}"):
        return _bad("a cost's form is {} or {{}}")
    total_form = o["form"] == "{{}}"
    if total_form and "per" in o:
        return _bad("a total cost {{}} takes a total, never a per-unit number")
    per = _number(o["per"], "a cost's per-unit number") if "per" in o else None
    total = _number(o["total"], "a cost's total") if "total" in o else None
    currency = _commodity(o["currency"], "a cost's currency") if "currency" in o else None
    for part in (per, total, currency):
        if isinstance(part, se.Refusal):
            return part
    day: datetime.date | None = None
    if "date" in o:
        text = o["date"]
        if not isinstance(text, str) or len(text) != 10:
            return _bad("a cost's date is YYYY-MM-DD")
        try:
            day = datetime.date.fromisoformat(text)
        except ValueError:
            return _bad("a cost's date is a real date, YYYY-MM-DD")
    label = o.get("label")
    if "label" in o and not (isinstance(label, str) and tr.safe_text(label)):
        return _bad("a cost's label is text without invisible characters")
    return Cost(
        total_form,
        cast("str | None", per),
        cast("str | None", total),
        cast("str | None", currency),
        day,
        cast("str | None", label),
    )


def _price(value: object) -> Price | se.Refusal | None:
    if value is None:
        return None
    if not isinstance(value, dict) or frozenset(cast("dict[str, object]", value)) != PRICE_KEYS:
        return _bad("a price is null or {form, number, currency}")
    o = cast("dict[str, object]", value)
    if o["form"] not in ("@", "@@"):
        return _bad("a price's form is @ (per unit) or @@ (for the whole amount)")
    number = _number(o["number"], "a price's number")
    if isinstance(number, se.Refusal):
        return number
    currency = _commodity(o["currency"], "a price's currency")
    if isinstance(currency, se.Refusal):
        return currency
    return Price(o["form"] == "@@", number, currency)


def _index(value: object) -> int | se.Refusal:
    if type(value) is not int or value < 0:
        return _bad("a posting's index is its place among the written postings, from 0")
    return value


def parts_of(o: Mapping[str, object]) -> dict[str, object] | se.Refusal:
    """The asked parts of a change or an add, checked; absent parts are not in the result."""
    out: dict[str, object] = {}
    if "account" in o:
        out["account"] = _account(o["account"])
    if "units" in o:
        out["units"] = None if o["units"] is None else _number(o["units"], "units")
    if "commodity" in o:
        out["commodity"] = None if o["commodity"] is None else _commodity(o["commodity"], "a commodity")
    if "cost" in o:
        out["cost"] = _cost(o["cost"])
    if "price" in o:
        out["price"] = _price(o["price"])
    for v in out.values():
        if isinstance(v, se.Refusal):
            return v
    return out


def _op(i: int, value: object) -> Op | se.Refusal:
    if not isinstance(value, dict):
        return _bad(f"posting item {i} must be an object")
    o = cast("dict[str, object]", value)
    keys = frozenset(o)
    if keys == frozenset({"remove"}):
        index = _index(o["remove"])
        return index if isinstance(index, se.Refusal) else Remove(index)
    if keys == frozenset({"add"}):
        leg = o["add"]
        if not isinstance(leg, dict) or "account" not in leg or not frozenset(cast("dict[str, object]", leg)) <= FIELDS:
            return _bad(f"posting item {i}: an add is {{account, units?, commodity?, cost?, price?}}")
        parts = parts_of(cast("dict[str, object]", leg))
        if isinstance(parts, se.Refusal):
            return parts
        return Add(
            cast("str", parts["account"]),
            cast("str | None", parts.get("units")),
            cast("str | None", parts.get("commodity")),
            cast("Cost | None", parts.get("cost")),
            cast("Price | None", parts.get("price")),
        )
    if "index" not in keys or not keys - {"index"} or not keys - {"index"} <= FIELDS:
        return _bad(
            f"posting item {i} is {{index, and one or more of {', '.join(sorted(FIELDS))}}}, {{remove}} or {{add}}"
        )
    index = _index(o["index"])
    if isinstance(index, se.Refusal):
        return index
    parts = parts_of(o)
    if isinstance(parts, se.Refusal):
        return parts
    return Change(
        index,
        cast("str | Keep", parts.get("account", KEEP)),
        cast("str | Keep | None", parts.get("units", KEEP)),
        cast("str | Keep | None", parts.get("commodity", KEEP)),
        cast("Cost | Keep | None", parts.get("cost", KEEP)),
        cast("Price | Keep | None", parts.get("price", KEEP)),
    )


def ops_of(value: object) -> tuple[Op, ...] | se.Refusal:
    """An edit's `postings`, checked for its shape (the module's "The request")."""
    if not isinstance(value, list) or not value:
        return _bad("postings is a list of one or more posting edits")
    ops: list[Op] = []
    for i, item in enumerate(cast("list[object]", value)):
        op = _op(i, item)
        if isinstance(op, se.Refusal):
            return op
        ops.append(op)
    return tuple(ops)


def accounts_of(ops: Sequence[Op]) -> list[str]:
    """The account names the ops write (for the ledger's root check)."""
    out: list[str] = []
    for op in ops:
        account = op.account if isinstance(op, Add | Change) else None
        if isinstance(account, str):
            out.append(account)
    return out


# ---- what is wanted of one entry's postings --------------------------------------------------------------------------


@dataclass
class Wanted:
    """The postings as the edits leave them: changes by written place, the places removed, the postings added."""

    count: int
    changes: dict[int, Change] = field(default_factory=dict[int, Change])
    removed: set[int] = field(default_factory=set[int])
    added: list[Add] = field(default_factory=list[Add])

    def fold(self, ops: Sequence[Op]) -> se.Refusal | None:
        for op in ops:
            if isinstance(op, Add):
                self.added.append(op)
                continue
            if op.index >= self.count:
                return _bad(f"the transaction has {self.count} written postings; there is none at place {op.index}")
            if op.index in self.removed:
                return _bad(f"the posting at place {op.index} is removed")
            if isinstance(op, Remove):
                self.removed.add(op.index)
                self.changes.pop(op.index, None)
                continue
            held = self.changes.get(op.index)
            self.changes[op.index] = op if held is None else held.then(op)
        return None

    def touched(self) -> bool:
        return bool(self.changes or self.removed or self.added)

    def refusal(self) -> se.Refusal | None:
        """A whole-entry rule: a transaction keeps at least one posting (removing them all is a delete, TS4)."""
        if self.removed and len(self.removed) == self.count and not self.added:
            return _bad("every posting is removed: delete the transaction instead")
        return None


# ---- the posting lines -----------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Lines:
    """One written posting in the entry's text: its line, and where its last line (a metadata line) ends."""

    line: et.Line
    end: int


@dataclass(frozen=True, slots=True)
class Parts:
    """A posting line's parts (character ranges of the entry's text; None: not written)."""

    account: et.Tok
    number: tuple[int, int] | None
    currency: et.Tok | None
    cost: tuple[int, int] | None
    price: tuple[int, int] | None

    @property
    def amount_end(self) -> int:
        if self.currency is not None:
            return self.currency.end
        return self.number[1] if self.number is not None else self.account.end


def parts(line: et.Line) -> Parts:
    """The parts of a posting line (the module's "The splice"); another shape: `NotEditable`."""
    body = line.body
    i = 1 if body and body[0].kind in _FLAGS else 0
    if i >= len(body) or body[i].kind != "ACCOUNT":
        raise et.NotEditable(POSTING_LINE)
    account = body[i]
    j = i + 1
    while j < len(body) and body[j].kind in _NUMBER:
        j += 1
    number = (body[i + 1].start, body[j - 1].end) if j > i + 1 else None
    currency = None
    if j < len(body) and body[j].kind == "CURRENCY":
        currency = body[j]
        j += 1
    cost = None
    if j < len(body) and body[j].kind in _CLOSE:
        close = _CLOSE[body[j].kind]
        k = next((k for k in range(j + 1, len(body)) if body[k].kind == close), None)
        if k is None:
            raise et.NotEditable(POSTING_LINE)
        cost = (body[j].start, body[k].end)
        j = k + 1
    price = None
    if j < len(body) and body[j].kind in ("AT", "ATAT"):
        if not all(t.kind in _NUMBER or t.kind == "CURRENCY" for t in body[j + 1 :]):
            raise et.NotEditable(POSTING_LINE)
        price = (body[j].start, body[-1].end)
        j = len(body)
    if j != len(body):
        raise et.NotEditable(POSTING_LINE)
    return Parts(account, number, currency, cost, price)


# ---- the read-back --------------------------------------------------------------------------------------------------

type Forms = Mapping[int, port.WrittenPosting]
"""How each posting of one parsed transaction was written (`recording_written`), by its place among them."""


def parse_alone(text: str, path: str) -> tuple[port.Transaction, dict[int, port.WrittenPosting]] | None:
    """Beancount's parse of `text` as one transaction of the file `path`, with how each of its postings was written;
    None when it is not one transaction with no parser error."""
    into: dict[port.WrittenPlace, port.WrittenPosting] = {}
    with port.recording_written(into):
        entries, errors, _ = port.parse_string(text.encode(), path)
    if errors or len(entries) != 1 or not isinstance(entries[0], port.Transaction):
        return None
    t = entries[0]
    forms: dict[int, port.WrittenPosting] = {}
    for i, p in enumerate(t.postings):
        lineno = place.lineno(p.meta)
        form = None if lineno is None else into.get((path, lineno))
        if form is None:
            return None
        forms[i] = form
    return t, forms


def _exact(a: object, b: object) -> bool:
    """One number to Beancount, its scale included; None (left out) only as itself."""
    if isinstance(a, Decimal) and isinstance(b, Decimal):
        return a.as_tuple() == b.as_tuple()
    return a is None and b is None


def _num(value: object) -> object:
    return value.as_tuple() if isinstance(value, Decimal) else value


def _cost_facts(form: port.WrittenPosting) -> tuple[object, ...]:
    return (
        form.cost,
        _num(form.cost_per),
        _num(form.cost_total),
        form.cost_currency,
        form.cost_date,
        form.cost_label,
    )


def _price_facts(form: port.WrittenPosting) -> tuple[object, ...]:
    return (form.price, _num(form.price_number))


def _units(p: port.Posting) -> tuple[Decimal | None, str | None]:
    """The number and commodity of a parsed posting's units, each None when left out (Beancount's `MISSING`)."""
    units: object = p.units
    number = getattr(units, "number", None)
    currency = getattr(units, "currency", None)
    return (number if isinstance(number, Decimal) else None), (currency if isinstance(currency, str) else None)


def _without_location(p: port.Posting) -> port.Posting:
    return p._replace(meta={k: v for k, v in (p.meta or {}).items() if k not in entry_keys.LOCATION})


@dataclass(frozen=True, slots=True)
class Expect:
    """One posting of the new text, as asked: the old posting, its place among the written postings and its written
    form (None: added), and the change (None: untouched) or the addition."""

    old: port.Posting | None
    form: port.WrittenPosting | None
    change: Change | None
    add: Add | None
    index: int | None = None


def _same_units(asked: str | Keep | None, old: object) -> bool:
    if asked is KEEP:
        return True
    if asked is None:
        return old is None
    return isinstance(old, Decimal) and old.as_tuple() == _dec(asked).as_tuple()


def _reads_expect(p: port.Posting, form: port.WrittenPosting, e: Expect) -> bool:
    """`p` (written as `form`) is the posting `e` asks (the module's "Beancount reads it back as asked")."""
    if e.change is None and e.add is None:
        old, old_form = cast("port.Posting", e.old), cast("port.WrittenPosting", e.form)
        return repr(_without_location(p)) == repr(_without_location(old)) and _forms_equal(form, old_form)
    number, currency = _units(p)
    if e.add is not None:
        a = e.add
        account, units, commodity = a.account, a.units, a.commodity
        cost: Cost | Keep | None = a.cost
        price: Price | Keep | None = a.price
        flag: object = None
        meta: dict[str, object] = a.meta_read()
        old_number: Decimal | None = None
        old_currency: str | None = None
    else:
        c, old = cast("Change", e.change), cast("port.Posting", e.old)
        account = old.account if c.account is KEEP else c.account
        units, commodity, cost, price = c.units, c.commodity, c.cost, c.price
        flag = old.flag
        meta = dict(_without_location(old).meta or {})
        old_number, old_currency = _units(old)
    want_number = old_number if units is KEEP else None if units is None else _dec(units)
    want_currency = old_currency if commodity is KEEP else commodity
    if p.account != account or p.flag != flag or repr(dict(_without_location(p).meta or {})) != repr(meta):
        return False
    if not _exact(number, want_number) or currency != want_currency:
        return False
    if not _cost_reads(p, form, e, cost):
        return False
    return _price_reads(p, form, e, price, units)


def _cost_reads(p: port.Posting, form: port.WrittenPosting, e: Expect, cost: Cost | Keep | None) -> bool:
    if cost is KEEP:
        old, old_form = cast("port.Posting", e.old), cast("port.WrittenPosting", e.form)
        return repr(p.cost) == repr(old.cost) and _cost_facts(form) == _cost_facts(old_form)
    if cost is None:
        return p.cost is None and form.cost is None
    merge = getattr(p.cost, "merge", None)
    return p.cost is not None and merge is False and _cost_facts(form) == cost.facts()


def _price_reads(
    p: port.Posting, form: port.WrittenPosting, e: Expect, price: Price | Keep | None, units: str | Keep | None
) -> bool:
    got_currency = getattr(p.price, "currency", None)
    if price is KEEP:
        old, old_form = cast("port.Posting", e.old), cast("port.WrittenPosting", e.form)
        if _price_facts(form) != _price_facts(old_form) or got_currency != getattr(old.price, "currency", None):
            return False
        if old_form.price == "@@" and units is not KEEP:
            return True  # Q4: the total as written; Beancount divides it by the new units
        return repr(p.price) == repr(old.price)
    if price is None:
        return p.price is None and form.price is None
    # The form and the number as the parser received them; for `@` that number is the parsed price itself.
    return _price_facts(form) == price.facts() and got_currency == price.currency


def _forms_equal(a: port.WrittenPosting, b: port.WrittenPosting) -> bool:
    return _cost_facts(a) == _cost_facts(b) and _price_facts(a) == _price_facts(b) and a.auto == b.auto


NOTHING_BOOKED: Final = (
    "no posting left has a number written, so Beancount books no posting for it: delete the transaction instead"
)
NEGATIVE_PRICE: Final = "a price below zero: Beancount's parser refuses it"
UNITS_UNDER_COST: Final = (
    "write the units when a total price or a cost is given: Beancount's parser refuses units left out under a "
    "total price, and mishandles a cost whose units are left out (a lot with no date, or a load error under a total "
    "cost)"
)
ZERO_UNDER_TOTAL: Final = (
    "zero units under a total price or cost: Beancount cannot spread the total over them; write the units, or the "
    "price or cost per unit"
)


@dataclass(frozen=True, slots=True)
class _Asked:
    """A posting's units, price and cost as the edit leaves them (the asked part, else the posting's own written
    one): the units' number (None: left out), the price's form and number, whether it has a cost and a cost total."""

    units: Decimal | None
    price_form: str | None
    price_number: Decimal | None
    cost: bool
    cost_total: bool


def _asked(e: Expect) -> _Asked | None:
    """What `e` asks of its posting's units, price and cost; None when the edit sets none of them (an untouched
    posting, or one whose account or commodity alone changes: Beancount's reading of it is left as it was)."""
    if e.add is not None:
        a = e.add
        units: str | Keep | None = a.units
        price: Price | Keep | None = a.price
        cost: Cost | Keep | None = a.cost
        old_number: Decimal | None = None
        form: port.WrittenPosting | None = None
    else:
        c = e.change
        if c is None or all(x is KEEP for x in (c.units, c.cost, c.price)):
            return None
        units, price, cost = c.units, c.price, c.cost
        old_number, form = _units(cast("port.Posting", e.old))[0], e.form
    if price is KEEP:
        written = cast("port.WrittenPosting", form)
        price_form, price_number = written.price, written.price_number
    elif price is None:
        price_form, price_number = None, None
    else:
        price_form, price_number = ("@@" if price.total_form else "@"), _dec(price.number)
    if cost is KEEP:
        written = cast("port.WrittenPosting", form)
        has_cost, cost_total = written.cost is not None, written.cost_total is not None
    else:
        has_cost, cost_total = cost is not None, cost is not None and cost.total is not None
    number = old_number if units is KEEP else None if units is None else _dec(units)
    return _Asked(number, price_form, price_number, has_cost, cost_total)


def shape_refusal(expects: Sequence[Expect]) -> se.Refusal | None:
    """The posting shapes Beancount would not read as asked, each refused with its own reason **before** the
    read-back (S1079, BL-1195), on each posting whose units, cost or price the edit sets, or that it adds (an
    untouched posting was read by Beancount already; S1010 round 2, V2-3: a zero already written under a total is
    left to Beancount's error, so an edit of its account alone still plans). In this order, the first one met:
    - `negative_price`: a price below zero, `@` or `@@` (Beancount's parser error: "Negative prices are not
      allowed");
    - `units_left_out`: the units' number left out under a total price `@@` (Beancount's parser error: "Total price
      on a posting without units") or under any cost (S1011 RT-1, round 2 V2-1: Beancount mishandles such a cost: a
      lot with no date under a per-unit cost, which a later FIFO, LIFO or HIFO reduction makes its loader raise on;
      a load error at once under a total cost; refused for every cost form, refuse first);
    - `zero_under_total`: zero units under a total price `@@` or a cost with a total (`{{}}`, `{per # total}`)
      (S1010 round 1, F6: Beancount reads such a `@@` as a price of 0, and its load raises under a total cost).
    Each was refused before S1079 too, with one generic reason (the parser's error at the read-back) or after it
    (the same rules, then in `booking_refusal`); after a read-back that passes, the asked values are Beancount's
    reading (`reads_as`), so the set refused is the same. None when none of them."""
    asked = [a for a in map(_asked, expects) if a is not None]
    for a in asked:
        if a.price_number is not None and a.price_number < 0:
            return se.Refusal(se.Reason.NEGATIVE_PRICE, None, NEGATIVE_PRICE)
    for a in asked:
        if a.units is None and (a.price_form == "@@" or a.cost):
            return se.Refusal(se.Reason.UNITS_LEFT_OUT, None, UNITS_UNDER_COST)
    for a in asked:
        if a.units is not None and a.units.is_zero() and (a.price_form == "@@" or a.cost_total):
            return se.Refusal(se.Reason.ZERO_UNDER_TOTAL, None, ZERO_UNDER_TOTAL)
    return None


def booking_refusal(new: port.Transaction) -> str | None:
    """What Beancount's reading of the new postings would book, refused (S1010 fix round 1): no posting with a
    written number left (RF-1: Beancount loads such a transaction with no postings and no error, or drops it with a
    CategorizationError when two legs are left out, and nothing could name it again: a delete, TS4's). The shapes a
    posting edit sets are refused before the read-back (`shape_refusal`). None when it books one.

    **Stated limit (round 2, V2-1):** a number is still written but two or more legs are left out (an elided leg
    added beside one, or one of three left out while another is): Beancount drops the whole transaction from its
    entries with a CategorizationError ("more than one auto-posting per currency"). The contract lists that error,
    and a save made anyway keeps the entry in its file with no mirror row, so only `data.undo` of that save reaches
    it. The owner chose to show such a transaction rather than refuse the save (2026-12-17, "Show later only";
    ADR-0067 unchanged): BL-1013 keeps it in the mirror and Transactions, so it stays editable."""
    if not any(_units(p)[0] is not None for p in new.postings):
        return NOTHING_BOOKED
    return None


def reads_as(new: port.Transaction, forms: Forms, expects: Sequence[Expect]) -> bool:
    """Every posting of `new` (written as `forms` say) is the one `expects` asks, in order (the module's docstring)."""
    if len(new.postings) != len(expects):
        return False
    return all(_reads_expect(p, forms[i], e) for i, (p, e) in enumerate(zip(new.postings, expects, strict=True)))


# ---- the splice ----------------------------------------------------------------------------------------------------


def _changed(c: Change, old: port.Posting, form: port.WrittenPosting) -> Change:
    """`c` with every part that asks the posting's own value made `KEEP` (it changes nothing)."""
    number, currency = _units(old)
    account: str | Keep = KEEP if c.account == old.account else c.account
    units = KEEP if _same_units(c.units, number) else c.units
    commodity: str | Keep | None = c.commodity
    if commodity is not KEEP and commodity == currency:
        commodity = KEEP
    cost = c.cost
    if cost is not KEEP and (
        (cost is None and old.cost is None)
        or (
            cost is not None
            and old.cost is not None
            and getattr(old.cost, "merge", None) is False
            and _cost_facts(form) == cost.facts()
        )
    ):
        cost = KEEP
    price = c.price
    if price is not KEEP and (
        (price is None and old.price is None)
        or (
            price is not None
            and _price_facts(form) == price.facts()
            and getattr(old.price, "currency", None) == price.currency
        )
    ):
        price = KEEP
    return Change(c.index, account, units, commodity, cost, price)


def _pieces(text: str, at: Parts, c: Change) -> list[et.Piece]:
    """The characters to change in a posting line for the change `c` (each part asked differs from the old)."""
    out: list[et.Piece] = []
    if isinstance(c.account, str):
        out.append(et.Piece(at.account.start, at.account.end, c.account))
    number_text = None if at.number is None else text[at.number[0] : at.number[1]]
    currency_text = None if at.currency is None else text[at.currency.start : at.currency.end]
    new_number = number_text if c.units is KEEP else c.units
    new_currency = currency_text if c.commodity is KEEP else c.commodity
    if (new_number, new_currency) != (number_text, currency_text):
        amount = " ".join(x for x in (new_number, new_currency) if x is not None)
        if at.number is None and at.currency is None:
            out.append(et.Piece(at.account.end, at.account.end, "  " + amount))
        elif not amount:
            out.append(et.Piece(at.account.end, at.amount_end, ""))
        else:
            out += _amount_pieces(at, number_text, currency_text, new_number, new_currency)
    after_amount = at.amount_end
    if c.cost is not KEEP:
        if c.cost is None:
            cost_at = cast("tuple[int, int]", at.cost)  # not KEEP: the old posting has one
            out.append(et.Piece(after_amount, cost_at[1], ""))
        elif at.cost is not None:
            out.append(et.Piece(at.cost[0], at.cost[1], c.cost.text()))
        else:
            out.append(et.Piece(after_amount, after_amount, " " + c.cost.text()))
    after_cost = at.cost[1] if at.cost is not None else after_amount
    if c.price is not KEEP:
        if c.price is None:
            price_at = cast("tuple[int, int]", at.price)
            out.append(et.Piece(after_cost, price_at[1], ""))
        elif at.price is not None:
            out.append(et.Piece(at.price[0], at.price[1], c.price.text()))
        else:
            out.append(et.Piece(after_cost, after_cost, " " + c.price.text()))
    return out


def _amount_pieces(
    at: Parts, number_text: str | None, currency_text: str | None, new_number: str | None, new_currency: str | None
) -> list[et.Piece]:
    """The number and the currency each changed in place, added beside the other, or removed with the spaces
    between them (one of them stays written)."""
    out: list[et.Piece] = []
    if new_number != number_text:
        if at.number is not None and new_number is not None:
            out.append(et.Piece(at.number[0], at.number[1], new_number))
        elif at.number is not None:  # removed; the currency stays
            out.append(et.Piece(at.number[0], cast("et.Tok", at.currency).start, ""))
        else:  # added before the written currency
            out.append(et.Piece(cast("et.Tok", at.currency).start, cast("et.Tok", at.currency).start, f"{new_number} "))
    if new_currency != currency_text:
        if at.currency is not None and new_currency is not None:
            out.append(et.Piece(at.currency.start, at.currency.end, new_currency))
        elif at.currency is not None:  # removed; the number stays
            out.append(et.Piece(cast("tuple[int, int]", at.number)[1], at.currency.end, ""))
        else:  # added after the written number
            end = cast("tuple[int, int]", at.number)[1]
            out.append(et.Piece(end, end, f" {new_currency}"))
    return out


def splice(
    text: str,
    lines: Sequence[Lines],
    old: port.Transaction,
    forms: Forms,
    w: Wanted,
    indent: str,
) -> tuple[list[et.Piece], list[Expect]]:
    """The pieces of the entry's text the posting edits change, and the postings Beancount must read (in order)."""
    if len(lines) != len(old.postings):
        raise et.NotEditable(POSTINGS_READ)
    pieces: list[et.Piece] = []
    expects: list[Expect] = []
    for i, (where, p) in enumerate(zip(lines, old.postings, strict=True)):
        if i in w.removed:
            pieces.append(et.Piece(where.line.start, where.end, ""))
            continue
        asked = w.changes.get(i)
        change = None if asked is None else _changed(asked, p, forms[i])
        if change is not None and change == Change(i):
            change = None
        if change is not None:
            pieces += _pieces(text, parts(where.line), change)
        expects.append(Expect(p, forms[i], change, None, i))
    if w.added:
        at = lines[-1].end if lines else None
        if at is None:
            raise et.NotEditable(POSTINGS_READ)  # never: a transaction Beancount reads alone has a posting row
        pieces.append(et.Piece(at, at, "".join(a.lines(indent) for a in w.added)))
        expects += [Expect(None, None, None, a) for a in w.added]
    return pieces, expects


def file_postings(
    read: Sequence[port.Posting], file_entry: port.Transaction, expects: Sequence[Expect]
) -> list[port.Posting]:
    """The new postings as the file's own parse holds them, for the intended entry (the contract's step 2): each
    posting `read` from the new text alone (held to `expects` by `reads_as`), with the metadata of the posting it
    came from in the file's parse and, where the cost is not asked, its cost there: a string over two lines of a CRLF
    file holds `\r\n` in the file's parse and `\n` in the entry's own (as TS2's fields not asked; S0330). An
    untouched posting is the file's posting itself."""
    out: list[port.Posting] = []
    for p, e in zip(read, expects, strict=True):
        if e.index is None:
            out.append(p)
            continue
        f = file_entry.postings[e.index]
        if e.change is None:
            out.append(f)
            continue
        out.append(p._replace(meta=f.meta, cost=f.cost if e.change.cost is KEEP else p.cost))
    return out
