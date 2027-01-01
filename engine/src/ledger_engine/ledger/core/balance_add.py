"""The `balance.add` mutator's edit producer: one `balance` check per listed commodity and, when asked, one `pad` the
day before (intent-table row `balance.add`; A-accounts AC4, B.4; ADR-0009; ADR-0028; S2000). Pure over the snapshot:
Beancount's parser and lexer only, nothing read or written.

**The request** (`PreviewParams.request`, JSON the sidecar's `reconcile.propose_check` builds; every key present, no
other key): `{"account": name, "date": "YYYY-MM-DD", "amounts": [{"number": decimal text, "commodity": code}],
"pad_from": name | null}`. `date` is the check's own date, the day **after** the day whose end it states (ADR-0028:
a `balance` states the balance at the start of its day; the operation does the plus one, the user never does), and
each number is already at the scale the operation chose (A-accounts Finance meaning 8): the producer writes what it
is sent. Example, the end of 2026-11-30 with a pad from Equity:Adjustments: `{"account": "Assets:Bank:Checking",
"date": "2026-12-01", "amounts": [{"number": "6992.50", "commodity": "EUR"}], "pad_from": "Equity:Adjustments"}`,
written as

    2026-11-30 pad Assets:Bank:Checking Equity:Adjustments
    2026-12-01 balance Assets:Bank:Checking  6992.50 EUR

**The rules**, each refused `bad_request` (`source_edit.Reason.BAD_REQUEST`, the preview's step `plan`), nothing
planned:
- the shape above: a real ISO date (with a pad, not the first day there is: the pad has a day before it); 1 to
  `MAX_AMOUNTS` amounts, each commodity once (two checks of one commodity on one day would contradict each other or
  repeat); each number a plain number of at most 64 digits and never a negative zero (`text_rules`' `plain_number`
  and `amount_refusal`, reused); the account, each commodity and the pad's source a name by `text_rules`' names'
  rule (`name_safe`: no invisible or look-alike code point, in NFC);
- **Beancount reads each text back as exactly the request** (`reads_as`): the pad one `Pad` of the account from the
  source on the day before; each check one `Balance` of the account on the date, its number exactly the written one
  (digits and scale, `beancount_port.written_numbers`: one number its lexer reads alone, never an expression), the
  commodity, no tolerance and no metadata. Beancount is the oracle of the text (INV-02): an account or commodity its
  grammar refuses is refused here.

Accounting is not checked (ADR-0067): a check that does not agree, a pad that is unused, an account not open on the
date or a pad from the account itself are planned, and the contract's load lists Beancount's error to acknowledge.
Whether each account is one the ledger declares (INV-15) is the operation's check against the mirror, and whether a
pad may be offered on the account at all (`PAD_NOT_OFFERED`, an account that holds or allows a security) is the
operation's too (BL-0645): this producer writes only the names it is given and never an `open`.

**Where it goes:** each entry where Fava's `insert-entry` options route it (a check by its account; a pad by its
account, then its source: Fava's `get_entry_accounts`), else at the end of the root file (`root`); several entries at
one point are ordered by date and kind (`source_edit.insert_key`), so the pad comes before its checks.
**Stated limits:** as `txn_add`'s: the texts are parsed alone with Beancount's default root names, so an account under
a root the ledger renamed is refused (BL-0402).
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, cast

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.core import text_rules as tr

MUTATOR: Final = "balance.add"
MAX_AMOUNTS: Final = 100  # txn_add's old MAX_POSTINGS, kept at the merge of next; S1021 D3 (BL-2004)
NAME: Final = re.compile(r"[^\s\"\\;]{1,200}")  # txn_add's old NAME, kept at the merge of next (BL-2004)
KEYS: Final = frozenset({"account", "date", "amounts", "pad_from"})
AMOUNT_KEYS: Final = frozenset({"number", "commodity"})
_DATE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


@dataclass(frozen=True, slots=True)
class Checked:
    """One commodity's figure: the number as written, and the commodity."""

    number: str
    commodity: str


@dataclass(frozen=True, slots=True)
class Request:
    account: str
    date: datetime.date
    amounts: tuple[Checked, ...]
    pad_from: str | None


def _bad(detail: str) -> se.Refusal:
    return se.Refusal(se.Reason.BAD_REQUEST, None, detail)


def _name(value: object, what: str) -> str | se.Refusal:
    if not isinstance(value, str) or NAME.fullmatch(value) is None or not tr.name_safe(value):
        return _bad(tr.NAME_RULE.format(what=what))
    return value


def _amount(value: object) -> Checked | se.Refusal:
    if not isinstance(value, dict):
        return _bad("an amount must be an object")
    o = cast("dict[str, object]", value)
    if frozenset(o) != AMOUNT_KEYS:
        return _bad("an amount has exactly number and commodity")
    number = o["number"]
    if not isinstance(number, str):
        return _bad(tr.PLAIN)
    refused = tr.amount_refusal(number)
    if refused is not None:
        return refused
    commodity = _name(o["commodity"], "a commodity must be one commodity code")
    if isinstance(commodity, se.Refusal):
        return commodity
    return Checked(number, commodity)


def request_of(value: Mapping[str, object]) -> Request | se.Refusal:
    """The request, checked for its shape (the module's first rule); Beancount's reading is `reads_as`'."""
    if frozenset(value) != KEYS:
        return _bad("the request has exactly account, date, amounts and pad_from")
    account = _name(value["account"], "the account must be one account name")
    if isinstance(account, se.Refusal):
        return account
    date = value["date"]
    if not isinstance(date, str) or not _DATE.fullmatch(date):
        return _bad("date must be YYYY-MM-DD")
    try:
        day = datetime.date.fromisoformat(date)
    except ValueError:
        return _bad("date must be a real date")
    pad_from: str | None = None
    if value["pad_from"] is not None:
        source = _name(value["pad_from"], "the pad's source must be one account name")
        if isinstance(source, se.Refusal):
            return source
        if day == datetime.date.min:
            return _bad("a pad is dated the day before its check, and this check is on the first day there is")
        pad_from = source
    amounts = value["amounts"]
    if not isinstance(amounts, list) or not 1 <= len(cast("list[object]", amounts)) <= MAX_AMOUNTS:
        return _bad(f"a check has 1 to {MAX_AMOUNTS} amounts")
    checked: list[Checked] = []
    for item in cast("list[object]", amounts):
        one = _amount(item)
        if isinstance(one, se.Refusal):
            return one
        checked.append(one)
    if len({c.commodity for c in checked}) != len(checked):
        return _bad("each commodity is checked once")
    return Request(account, day, tuple(checked), pad_from)


def pad_day(r: Request) -> datetime.date:
    """The pad's day: the day before the check's (the end the check states)."""
    return r.date - datetime.timedelta(days=1)


def texts_of(r: Request) -> tuple[str, ...]:
    """The entries' texts: the pad when asked (`<day before> pad <account> <source>`), then one check per amount in the
    request's order (`<date> balance <account>  <number> <commodity>`, two spaces before the number as Beancount's
    printer aligns an amount)."""
    out: list[str] = []
    if r.pad_from is not None:
        out.append(f"{pad_day(r).isoformat()} pad {r.account} {r.pad_from}\n")
    out += [f"{r.date.isoformat()} balance {r.account}  {a.number} {a.commodity}\n" for a in r.amounts]
    return tuple(out)


def _only_location(meta: Mapping[str, object] | None) -> bool:
    return meta is None or set(meta) <= entry_keys.LOCATION


def reads_as(text: str, r: Request, checked: Checked | None) -> bool:
    """Beancount's parse of `text` is exactly the pad of `r` (`checked` None) or its check of `checked` (the module's
    second rule)."""
    entries, errors, _ = port.parse_string(text.encode("utf-8"))
    if errors or len(entries) != 1 or not _only_location(entries[0].meta):
        return False
    entry = entries[0]
    if checked is None:
        return (
            isinstance(entry, port.Pad)
            and entry.date == pad_day(r)
            and entry.account == r.account
            and entry.source_account == r.pad_from
        )
    if not isinstance(entry, port.Balance) or entry.date != r.date or entry.account != r.account:
        return False
    if entry.tolerance is not None or entry.diff_amount is not None:
        return False
    numbers = list(port.written_numbers(text.encode("utf-8")))
    if len(numbers) != 1:
        return False
    (written,) = numbers
    number = entry.amount.number
    return (
        written.text == checked.number
        and written.used is not None
        and isinstance(number, Decimal)
        and number.as_tuple() == written.value.as_tuple()
        and entry.amount.currency == checked.commodity
    )


def _plan(snapshot: se.Snapshot, texts: Sequence[str], root: str) -> sd.Produced | se.Refusal:
    inserts: list[se.Insert] = []
    keys: list[sd.Insertion] = []
    for text in texts:
        insert = se.route_insert(snapshot, text, root)
        if isinstance(insert, se.Refusal):
            return insert
        key = entry_keys.key_of_text(text, insert.path)
        if key is None:  # never: the text parsed alone as one entry in `reads_as`
            return _bad("the text does not parse as one entry in its file")
        inserts.append(insert)
        keys.append(sd.Insertion(insert.path, key))
    plan = se.EditPlan.of(snapshot, {i.path for i in inserts}, inserts)
    return sd.Produced(plan, sd.IntendedChange(inserts=tuple(keys)), frozenset())  # its fills (S1070)


def produce(snapshot: se.Snapshot, request: Mapping[str, object], root: str) -> sd.Produced | se.Refusal:
    """The plan and the intended change of one check (the module's docstring); `root` is the ledger's root file, the
    default file of the inserts."""
    r = request_of(request)
    if isinstance(r, se.Refusal):
        return r
    texts = texts_of(r)
    whose: list[Checked | None] = [None] * (r.pad_from is not None) + list(r.amounts)
    if not all(reads_as(t, r, c) for t, c in zip(texts, whose, strict=True)):
        return _bad("Beancount does not read the text as the requested check")
    return _plan(snapshot, texts, root)
