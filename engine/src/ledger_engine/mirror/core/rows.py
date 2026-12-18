"""The mirror's rows from one load result (spec design/specs/mirror/README.md and surface.toml; ADR-0015). Pure.

Each table's rows are a projection of what Beancount loaded (the booked, transformed and validated entries, their
errors and the options map); nothing here re-implements a Beancount rule (README "Traps"; ADR-0024): the balance
verdict and difference are the ones Beancount's balance check set on the entry, the pad pairing is read from the
padding transactions Beancount inserted, lots are Beancount's inventory. What the mirror computes itself is written
in the spec: the TransactionId and content hash (README "Ids"; ADR-0026, ADR-0055, INV-21), `source_account`
(ADR-0055), the metadata JSON (README "Metadata JSON"), and three aggregates in a 64-digit context that refuses to
round (README "Exact numbers": `account_balances.balance`, `lots.book_value`, `commodity_usage.total_volume`).
Every Decimal operation here that could round runs in that context, Beancount's inventory merge for `lots`
included; Python's default context (28 digits, rounding silently) is never used: magnitudes are `copy_abs()`, and
text conversion and comparison never round (`test_the_rows_do_no_arithmetic_in_the_default_context`).

`today` (the build date in the user's time zone) is the caller's (EP-10, INV-07): `account_balances` and `lots`
stop at it (ADR-0025 amendment). The stamp (`ledger_version`, `fingerprint`, `built_at`) is the caller's too: the
workspace format and the publish own them (BL-0113).
"""

from __future__ import annotations

import decimal
import hashlib
import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Final, cast

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger import grammar
from ledger_engine.mirror.core import iso4217, schema

type Value = str | int | None
type Row = tuple[Value, ...]

# README "Exact numbers": 64 significant digits; a result that would need rounding raises instead of rounding, also when
# only trailing zeros would go (`Rounded`: the value stays but the ledger's scale is cut; S1016, broad review A-9) or
# an exponent would be clamped (`Clamped`).
EXACT: Final = decimal.Context(
    prec=64,
    traps=[
        decimal.Inexact,
        decimal.Rounded,
        decimal.Clamped,
        decimal.InvalidOperation,
        decimal.Overflow,
        decimal.DivisionByZero,
    ],
)
ROUNDING: Final = (decimal.Inexact, decimal.Rounded, decimal.Clamped)
"""The signals `EXACT` raises for a result it would round (decimal raises `Inexact` when a nonzero digit would go,
`Rounded` alone when only zeros would, `Clamped` for a clamped exponent); each is the build's `InexactError`."""
SOURCE_PREFIXES: Final = ("Assets:", "Liabilities:")  # v0.2.2's literal text (README "Ids")
SOURCE_ROOTS: Final = ("Assets", "Liabilities")  # v0.2.2's `_compute_source_account` (README "`source_account`")
CATEGORY_KINDS: Final = ("Income", "Expenses")
HOLDING_KINDS: Final = ("Assets", "Liabilities")  # the account kinds that can hold a balance (`only_at_cost`)
CASH_CLASSES: Final = frozenset({"cash", "currency"})  # `asset-class` values that mean cash (README "`is_currency`")
KINDS: Final = ("Assets", "Liabilities", "Equity", "Income", "Expenses")


@dataclass(frozen=True, slots=True)
class Stamp:
    """The facts about this mirror that the caller owns (surface.toml `meta`; `design/specs/mirror/publish.md` §8):
    `ledger_version` (`<N>/<digest>`), `fingerprint` (`ledger_set.encode`), `built_at`, and `engine_build`, the build of
    the engine that wrote the rows (a change in the row logic with the same DDL rebuilds, BL-0125), and `published_by`,
    the job that published it (`open` or `rebuild`: only a generation an open published, stamped with exactly the
    bytes its load parsed, may let a later open skip its load; S0088 round 1, owner 2026-11-08)."""

    ledger_version: str
    fingerprint: str
    built_at: str
    engine_build: str
    published_by: str


class InexactError(Exception):
    """A sum or product the mirror computes would need rounding: the build fails (README "Exact numbers")."""

    def __init__(self, table: str, column: str) -> None:
        super().__init__(f"{table}.{column}")
        self.table = table
        self.column = column


# ---- conversions (README "Exact numbers", "Metadata JSON") ------------------------------------------------------


# @concept number-format
def number(value: Decimal | None) -> str | None:
    """Plain positional notation with the scale the number has (`format(d, "f")`, never `1E-8`)."""
    return None if value is None else format(value, "f")


def iso(value: date | None) -> str | None:
    """A date as ISO text. Typed optional: a plugin may hand over a lot without a date, which is written as NULL."""
    return None if value is None else value.isoformat()


def json_value(value: Any) -> Any:
    """README "Metadata JSON": a Decimal is a string, a date an ISO string, a tuple (an Amount, a Beancount entry)
    and a set arrays (a set's elements sorted by their JSON text, so the text is the same on every build: `{9, 10}`
    gives `[10, 9]`), anything else not native to JSON its Python text."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date | datetime):
        return value.isoformat()
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, dict):
        items = cast("dict[Any, Any]", value)  # metadata keys and values are any Beancount value
        return {k if isinstance(k, str) else str(k): json_value(v) for k, v in items.items()}
    if isinstance(value, set | frozenset):
        return sorted((json_value(v) for v in cast("Iterable[Any]", value)), key=json.dumps)
    if isinstance(value, list | tuple):
        return [json_value(v) for v in cast("Iterable[Any]", value)]
    return str(value)


def meta_json(meta: Mapping[str, Any] | None) -> str | None:
    """A directive's or posting's metadata as JSON; NULL when it has none (v0.2.2)."""
    return json.dumps(json_value(dict(meta))) if meta else None


def tag_list(items: frozenset[str] | None) -> str:
    """A transaction's tags or links: sorted, `[]` when there are none."""
    return json.dumps(sorted(items or ()))


def tag_list_or_null(items: frozenset[str] | None) -> str | None:
    """A note's or document's tags or links: sorted, NULL when there are none."""
    return json.dumps(sorted(items)) if items else None


def meta_text(value: Any) -> str:
    """A metadata value as the ids read it: its Python text."""
    return value if isinstance(value, str) else str(value)


# @concept account-kinds
def kinds(options: port.OptionsMap) -> dict[str, str]:
    """Root name as written -> canonical kind, through the ledger's `name_*` options (ADR-0024)."""
    roots = grammar.account_roots(options)
    names = (roots.assets, roots.liabilities, roots.equity, roots.income, roots.expenses)
    return dict(zip(names, KINDS, strict=True))


type Place = tuple[object, object]
"""Where an entry stands, as its metadata says: its `filename` and `lineno` values as Beancount (or a user's own
metadata line) set them."""


@dataclass(frozen=True, slots=True)
class Written:
    """One posting of a parsed transaction as written, in the form the mirror's as-written columns hold it (README
    "As-written columns"; S0318): its `place` (the file and line the parser gave it), `price` (`@`, `@@` or None) with
    `price_number` (the number as written, the total for `@@`), `cost` (`{}`, `{{}}` or None) with `cost_numbers`
    (JSON: `per`, `total`, `currency`, `date`, `label` as written), and `auto` (1 when the number was left out)."""

    place: Place
    price: str | None
    price_number: str | None
    cost: str | None
    cost_numbers: str | None
    auto: int


@dataclass(frozen=True, slots=True)
class Parsed:
    """What the mirror keeps of one parsed directive, by its kind and place: `digest`, the digest of its key as parsed
    (`entry_keys.parse_keys`), and, for a transaction, `postings`, its postings as written, in written order; None
    when the parse's record of them is incomplete (a posting the record missed), so no posting of it is named. Other
    kinds have no postings (`()`); for them `names` is what the line's reference names besides the digest, its
    account and date (`names()`; A-accounts B.2 "References"); None for a transaction."""

    digest: str
    postings: tuple[Written, ...] | None
    names: tuple[str, date] | None = None


KEYED: Final[tuple[type, ...]] = (
    port.Transaction,
    port.Open,
    port.Close,
    port.Balance,
    port.Pad,
    port.Note,
    port.Document,
)
"""The kinds of directive the mirror names by their key digest (README "Directive keys"): those a write targets.
Prices, events, commodities, custom and query directives are not keyed (nothing targets them; a ledger may hold many
prices)."""

type Spot = tuple[type, Place]
"""A parsed directive's kind (its Beancount class, one of `KEYED`) and its place. Kinds are kept apart: Beancount
puts a `pad`'s padding transaction at the pad's place, and it must not take the pad's digest."""

type ParseKeys = Mapping[Spot, Parsed | None]
"""Each kind and place a parsed directive of `KEYED` stands at -> what the mirror keeps of it (`Parsed`;
`entry_keys.parse_keys`); None when two parsed directives of that kind claim the place."""


def cost_numbers(form: port.WrittenPosting) -> str | None:
    """README "As-written columns": the cost's numbers, currency, date and label as written, as one JSON object."""
    if form.cost is None:
        return None
    return json.dumps(
        {
            "per": number(form.cost_per),
            "total": number(form.cost_total),
            "currency": form.cost_currency,
            "date": iso(form.cost_date),
            "label": form.cost_label,
        }
    )


def written(
    txn: port.Transaction, forms: Mapping[port.WrittenPlace, port.WrittenPosting]
) -> tuple[Written, ...] | None:
    """The parsed `txn`'s postings as written, from the parser's record `forms` (`port.recording_written`); None when
    a posting has no place or no record."""
    out: list[Written] = []
    for posting in txn.postings:
        at = place(posting.meta)
        form = None if at is None else forms.get(cast("port.WrittenPlace", at))
        if at is None or form is None:
            return None
        out.append(
            Written(
                at,
                form.price,
                number(form.price_number),
                form.cost,
                cost_numbers(form),
                int(form.auto),
            )
        )
    return tuple(out)


def place(meta: Mapping[str, Any] | None) -> Place | None:
    """The entry's place, or None when its metadata lacks one or holds a value that cannot name it (unhashable: only a
    plugin can put one there)."""
    if not meta or "filename" not in meta or "lineno" not in meta:
        return None
    at: Place = (meta["filename"], meta["lineno"])
    try:
        hash(at)
    except TypeError:
        return None
    return at


def location(meta: Mapping[str, Any] | None) -> tuple[str, int] | None:
    if not meta or meta.get("filename") is None:
        return None
    return str(meta["filename"]), int(meta.get("lineno") or 0)


# ---- TransactionId and content hash (README "Ids"; INV-21) -------------------------------------------------------


def hash_input(txn: port.Transaction) -> str:
    """v0.2.2's content-hash text: `date|payee|narration|amount|account`."""
    meta = txn.meta or {}
    if "source_account" in meta:
        chosen: Any = meta["source_account"]
    else:
        chosen = next((p.account for p in txn.postings if p.account.startswith(SOURCE_PREFIXES)), None)
    if not chosen:  # absent, empty text, or a value Python treats as false
        chosen = txn.postings[0].account if txn.postings else ""
    amount = "0"
    if isinstance(chosen, str):  # text against text
        for p in txn.postings:
            if p.account == chosen and p.units is not None:
                amount = f"{p.units.number} {p.units.currency}"  # str(Decimal), not the mirror's notation
                break
    return f"{txn.date.isoformat()}|{txn.payee or ''}|{txn.narration or ''}|{amount}|{meta_text(chosen).strip()}"


def content_hash(txn: port.Transaction) -> str:
    return hashlib.sha256(hash_input(txn).encode("utf-8")).hexdigest()


def first_import_key(txn: port.Transaction) -> str | None:
    """The first element of the first posting `import-key` that has one (a transaction-level key is no identity)."""
    for p in txn.postings:
        value = (p.meta or {}).get("import-key")
        if isinstance(value, str) and value.split():
            return value.split()[0]
    return None


def transaction_ids(txns: Sequence[port.Transaction], hashes: Sequence[str]) -> list[str]:
    """Rule order: legacy `id`, legacy `transaction_id`, `k:` + import key, content hash with a repeat ordinal."""
    seen: Counter[str] = Counter()
    out: list[str] = []
    for txn, digest in zip(txns, hashes, strict=True):
        meta = txn.meta or {}
        if "id" in meta:
            out.append(meta_text(meta["id"]))
        elif "transaction_id" in meta:
            out.append(meta_text(meta["transaction_id"]))
        elif (key := first_import_key(txn)) is not None:
            out.append(f"k:{key}")
        else:
            out.append(digest if seen[digest] == 0 else f"{digest}-{seen[digest]}")
            seen[digest] += 1
    return out


def source_account(txn: port.Transaction, posting: port.Posting) -> str | None:
    """README "`source_account`": the legacy key on every row; else the leg with an `import-key` on every row; else
    the other leg of two; else the first other `Assets`/`Liabilities` leg (literal roots, as v0.2.2); else NULL."""
    meta = txn.meta or {}
    if "source_account" in meta:
        return meta_text(meta["source_account"])
    keyed = next((p for p in txn.postings if p.meta and "import-key" in p.meta), None)
    if keyed is not None:
        return keyed.account
    others = [p for p in txn.postings if p is not posting]
    if len(txn.postings) == 2 and others:
        return others[0].account
    return next((p.account for p in others if grammar.account_root(p.account) in SOURCE_ROOTS), None)


# ---- tables -------------------------------------------------------------------------------------------------------


def names(entry: port.Directive) -> tuple[str, date] | None:
    """The account and date a directive's reference names besides its digest (`{kind, account, date, key_digest}`,
    A-accounts B.2 "References"); None for a transaction, and for an account that is no text (only a plugin can set
    one)."""
    account: object = getattr(entry, "account", None)
    return None if isinstance(entry, port.Transaction) or not isinstance(account, str) else (account, entry.date)


def parsed_at(kind: type, entry: port.Directive, keys: ParseKeys) -> Parsed | None:
    """The parsed directive of `kind` at this entry's place (its `digest` is the key digest of README "Transaction
    columns" and "Directive keys"); None when none, or more than one, stands there (a `pad`'s padding transaction, a
    document Beancount found in a documents folder, one a plugin made at a place of its own or another directive's),
    and, for a kind other than a transaction, when the entry names another account or date than the parsed line (a
    plugin's copy or change of a written directive that keeps its metadata)."""
    at = place(entry.meta)
    parsed = None if at is None else keys.get((kind, at))
    if parsed is None or parsed.names is None:
        return parsed
    return parsed if parsed.names == names(entry) else None


def loaded_keys(entries: Sequence[port.Directive], keys: ParseKeys) -> ParseKeys:
    """`keys` with each kind and place (other than a transaction's) that more than one loaded entry claims
    (`parsed_at`) mapped to None: a plugin's exact copy of a written directive cannot be told from it, so the line
    names neither (README "Directive keys"). `keys` itself when no place is claimed twice."""
    seen: set[Spot] = set()
    twice: dict[Spot, None] = {}
    for entry in entries:
        kind = type(entry)
        at = place(entry.meta)
        if kind is port.Transaction or kind not in KEYED or at is None or parsed_at(kind, entry, keys) is None:
            continue
        if (kind, at) in seen:
            twice[(kind, at)] = None
        seen.add((kind, at))
    return {**keys, **twice} if twice else keys


def key_digest(kind: type, entry: port.Directive | None, keys: ParseKeys) -> str | None:
    """`parsed_at`'s digest, or None (also for no entry)."""
    parsed = None if entry is None else parsed_at(kind, entry, keys)
    return None if parsed is None else parsed.digest


NOT_WRITTEN: Final[tuple[Value, ...]] = (None,) * 6
"""The as-written columns of a posting no written posting stands at."""


def written_columns(parsed: Parsed | None) -> Callable[[port.Posting], tuple[Value, ...]]:
    """README "As-written columns": for each booked posting of a transaction, the six columns of the written posting
    at its place (`source_posting_index` from 0, then the price, the cost and `amount_auto`), found by the place
    Beancount keeps on the posting through booking (a posting booking splits keeps it on each part) and through a
    plugin that keeps the posting's metadata; NOT_WRITTEN for a posting at no written place (one a plugin made, with
    no metadata or the transaction's own) and for every posting of a transaction with no parsed transaction (or an
    incomplete record) at its place."""
    index: dict[Place, int | None] = {}
    for i, w in enumerate(() if parsed is None or parsed.postings is None else parsed.postings):
        index[w.place] = None if w.place in index else i  # one line holds one posting; two claiming it name neither
    postings = () if parsed is None or parsed.postings is None else parsed.postings

    def columns(posting: port.Posting) -> tuple[Value, ...]:
        at = place(posting.meta)
        i = None if at is None else index.get(at)
        if i is None:
            return NOT_WRITTEN
        w = postings[i]
        return (i, w.price, w.price_number, w.cost, w.cost_numbers, w.auto)

    return columns


def unbalanced_marks(
    txns: Sequence[port.Transaction], errors: Sequence[port.BeancountError], options: port.OptionsMap
) -> list[str | None]:
    """README "Transaction columns": for each transaction, in order, the JSON list of the commodities it is off in,
    `[{commodity, residual, tolerance}]`, when Beancount reported it as not balancing (`port.unbalanced_entry`: its
    balance error names this very entry), else None. The numbers are Beancount's own check
    (`grammar.transaction_balance`), run in Beancount's decimal context; only the commodities beyond their tolerance
    are listed (`grammar.off_by`), so a mark can be an empty list when the check run here finds none (a plugin
    changed the context)."""
    reported = {id(entry) for error in errors if (entry := port.unbalanced_entry(error)) is not None}
    out: list[str | None] = []
    for txn in txns:
        if id(txn) not in reported:
            out.append(None)
            continue
        with port.beancount_context():
            check = grammar.transaction_balance(txn, options)
        off = [
            {"commodity": commodity, "residual": number(residual), "tolerance": number(tolerance)}
            for commodity, residual, tolerance in grammar.off_by(check)
        ]
        out.append(json.dumps(off))
    return out


def posting_rows(
    txns: Sequence[port.Transaction], kind_of: Mapping[str, str], keys: ParseKeys, marks: Sequence[str | None]
) -> list[Row]:
    """`keys`: the load's parse keys; `marks`: `unbalanced_marks` of `txns`. The ordinal is the transaction's position
    in `txns` (the load's order), counting from 1."""
    hashes = [content_hash(t) for t in txns]
    ids = transaction_ids(txns, hashes)
    out: list[Row] = []
    for ordinal, (txn, tid, digest, mark) in enumerate(zip(txns, ids, hashes, marks, strict=True), start=1):
        parsed = parsed_at(port.Transaction, txn, keys)
        key = None if parsed is None else parsed.digest
        as_written = written_columns(parsed)
        meta = txn.meta or {}
        shared = (
            tid,
            digest,
            txn.date.isoformat(),
            txn.flag,
            txn.payee,
            txn.narration or "",
            tag_list(txn.tags),
            tag_list(txn.links),
        )
        txn_json = meta_json(txn.meta)
        documents = sum(1 for k in meta if isinstance(k, str) and k.startswith("document"))  # pyright: ignore[reportUnnecessaryIsInstance]  # a plugin may add any key
        year, month = txn.date.year, txn.date.month
        for posting in txn.postings:
            units, price = posting.units, posting.price
            cost = posting.cost if isinstance(posting.cost, port.Cost) else None
            source = source_account(txn, posting)
            out.append(
                (
                    len(out) + 1,
                    *shared,
                    posting.account,
                    grammar.account_root(posting.account),
                    None if units is None else number(units.number),
                    None if units is None else units.currency,
                    None if cost is None else number(cost.number),
                    None if cost is None else cost.currency,
                    None if cost is None else iso(cost.date),
                    None if price is None else number(price.number),
                    None if price is None else price.currency,
                    source,
                    None if source is None else grammar.account_root(source),
                    txn_json,
                    meta_json(posting.meta),
                    documents,
                    year,
                    month,
                    (month - 1) // 3 + 1,
                    f"{year}-{month:02d}",
                    kind_of.get(grammar.account_root(posting.account)),
                    None if cost is None else cost.label,
                    ordinal,
                    key,
                    mark,
                    *as_written(posting),
                )
            )
    return out


def is_currency(code: str, asset_class: str | None, operating: frozenset[str], at_cost: frozenset[str]) -> int:
    """README "`is_currency`" (ADR-0025 and its amendments of 2026-10-25 and 2026-11-08), first rule that applies:
    1. an operating currency is cash (a reporting currency is never demoted);
    2. a declared `asset-class` (text, trimmed, not empty) decides: 1 for `cash` or `currency` in any case, else 0;
    3. a code the ledger only ever holds at cost (`only_at_cost`) is a holding: 0;
    4. a code that was ever a country's money in ISO 4217 (`iso4217.CASH`) is cash: 1;
    5. anything else is a holding: 0."""
    if code in operating:
        return 1
    declared = (asset_class or "").strip()
    if declared:
        return 1 if declared.lower() in CASH_CLASSES else 0
    if code in at_cost:
        return 0
    return 1 if code in iso4217.CASH else 0


def only_at_cost(entries: Iterable[port.Directive], kind_of: Mapping[str, str]) -> frozenset[str]:
    """The codes the ledger holds at cost and never plainly elsewhere (owner, 2026-11-08: "a posting without cost
    counts only in an account that never holds that code at cost"), over every transaction, future-dated and
    Beancount's padding transactions included.

    A posting holds its units currency at cost when it carries a cost after booking (`{...}` or `{}`, a purchase or
    a sale from a lot); an account holds a code at cost when any of its postings does. A posting without cost (`100
    USD`, `10 BEL @ 250 INR`: a price is not a cost) shows the code held plainly only when its account can hold a
    balance (kind `Assets` or `Liabilities`, by the ledger's `name_*` options; ADR-0024) and never holds that code at
    cost. So a sale or a split written without `{}` in the lot's own account, an RSU's income leg in shares, and a
    pad into a lot account (its `Equity` leg) leave the ticker a holding, while a forex lot `100 USD {83 INR}` beside
    a plain USD bank account, or a ticker moved without its cost into another asset account, leave the code cash.
    The currency a cost or price is stated in is not held by that posting."""
    with_cost: dict[str, set[str]] = {}  # code -> accounts that hold it at cost
    plain: list[tuple[str, str]] = []  # (code, account) of postings without cost in balance-sheet accounts
    for e in entries:
        if not isinstance(e, port.Transaction):
            continue
        for p in e.postings:
            if p.units is None:
                continue
            if p.cost is not None:
                with_cost.setdefault(p.units.currency, set()).add(p.account)
            elif kind_of.get(grammar.account_root(p.account)) in HOLDING_KINDS:
                plain.append((p.units.currency, p.account))
    held_plainly = {code for code, account in plain if account not in with_cost.get(code, ())}
    # A plugin may hand over a currency that is not text (None): it names no commodity.
    return frozenset(c for c in with_cost.keys() - held_plainly if isinstance(c, str))  # pyright: ignore[reportUnnecessaryIsInstance]


def used_codes(entries: Iterable[port.Directive]) -> set[str]:
    """Every code a posting uses as units, cost or price currency, a `price` directive names on either side, or a
    `balance` assertion counts in (surface.toml `commodities.row`)."""
    out: set[str] = set()
    for e in entries:
        match e:
            case port.Transaction():
                for p in e.postings:
                    cost = p.cost if isinstance(p.cost, port.Cost) else None
                    out.update(a.currency for a in (p.units, cost, p.price) if a is not None)
            case port.Price():
                out.update((e.currency, e.amount.currency))
            case port.Balance():
                out.add(e.amount.currency)
            case _:
                pass
    # A plugin may hand over an amount whose currency is not text (None): it names no commodity.
    return {code for code in out if isinstance(code, str)}  # pyright: ignore[reportUnnecessaryIsInstance]


def commodity_rows(entries: Sequence[port.Directive], options: port.OptionsMap) -> list[Row]:
    """One row per declared or used code, sorted by code. A code declared twice keeps the last declaration in entry
    order (Beancount reports the duplicate; its `getters.get_commodity_directives` and v0.2.2 keep the last too)."""
    declared = {e.currency: e for e in entries if isinstance(e, port.Commodity)}
    operating = frozenset(options.get("operating_currency") or ())
    at_cost = only_at_cost(entries, kinds(options))
    out: list[Row] = []
    for code in sorted(declared.keys() | used_codes(entries)):
        entry = declared.get(code)
        meta = (entry.meta or {}) if entry is not None else {}
        name, asset_class = (None if meta.get(k) is None else meta_text(meta[k]) for k in ("name", "asset-class"))
        out.append(
            (
                code,
                None if entry is None else entry.date.isoformat(),
                name,
                asset_class,
                is_currency(code, asset_class, operating, at_cost),
                None if entry is None else meta_json(entry.meta),
                display_precision(options, code),
            )
        )
    return out


def display_precision(options: port.OptionsMap, code: str) -> int | None:
    """README "Display precision" (L3-08): the fractional digits Beancount's display context finds most common for
    `code` over the numbers written in the ledger, or fixes by `option "display_precision"`; None when no number was
    written in it."""
    seen = port.display_precision(options, code)
    return None if seen is None else seen.most_common


def account_rows(entries: Sequence[port.Directive], kind_of: Mapping[str, str], keys: ParseKeys) -> list[Row]:
    """The earliest `open` of each account (the first in entry order on a tie); its latest `close` (the first in entry
    order on a tie), with each one's key digest (README "Directive keys") and the close's metadata."""
    opens: dict[str, tuple[int, port.Open]] = {}
    closes: dict[str, port.Close] = {}
    for index, entry in enumerate(entries):
        if isinstance(entry, port.Open):
            kept = opens.get(entry.account)
            if kept is None or entry.date < kept[1].date:
                opens[entry.account] = (index, entry)
        elif isinstance(entry, port.Close) and (entry.account not in closes or entry.date > closes[entry.account].date):
            closes[entry.account] = entry
    out: list[Row] = []
    for _, entry in sorted(opens.values(), key=lambda kept: kept[0]):
        close = closes.get(entry.account)
        out.append(
            (
                entry.account,
                entry.date.isoformat(),
                None if close is None else close.date.isoformat(),
                json.dumps(list(entry.currencies or [])),
                None if entry.booking is None else str(entry.booking.value),
                meta_json(entry.meta),
                kind_of.get(grammar.account_root(entry.account)),
                key_digest(port.Open, entry, keys),
                key_digest(port.Close, close, keys),
                None if close is None else meta_json(close.meta),
            )
        )
    return out


def account_parent_rows(declared: Sequence[str], kind_of: Mapping[str, str]) -> list[Row]:
    """Each parent of a declared account that is not declared itself, once, in the order first met, with its
    canonical kind (S0243, BL-0421): every root (Beancount refuses `open Expenses`) and a parent only its children
    open. The names are the account grammar's (`grammar.account_parents`, EP-23)."""
    opened = set(declared)
    out: dict[str, None] = {}
    for name in declared:
        out.update(dict.fromkeys(p for p in grammar.account_parents(name) if p not in opened))
    return [(name, kind_of.get(grammar.account_root(name))) for name in out]


def pad_pairing(entries: Sequence[port.Directive]) -> dict[tuple[str, int], port.Pad]:
    """README "Pad pairing": each padding transaction (flag `P`) carries its pad's location on the transaction and
    its assertion's location on its postings; assertion location -> pad."""
    pads = {loc: e for e in entries if isinstance(e, port.Pad) and (loc := location(e.meta)) is not None}
    paired: dict[tuple[str, int], port.Pad] = {}
    for entry in entries:
        if not isinstance(entry, port.Transaction) or entry.flag != "P" or not entry.postings:
            continue
        pad = pads.get(location(entry.meta) or ("", -1))
        assertion = location(entry.postings[0].meta)
        if pad is not None and assertion is not None:
            paired.setdefault(assertion, pad)
    return paired


def balance_rows(entries: Sequence[port.Directive], keys: ParseKeys) -> list[Row]:
    paired = pad_pairing(entries)
    out: list[Row] = []
    for entry in entries:
        if not isinstance(entry, port.Balance):
            continue
        diff = entry.diff_amount  # set by Beancount's balance check on a failing assertion, and only then
        pad = paired.get(location(entry.meta) or ("", -1))
        out.append(
            (
                len(out) + 1,
                entry.date.isoformat(),
                entry.account,
                number(entry.amount.number),
                entry.amount.currency,
                number(entry.tolerance),
                1 if diff is None else 0,
                None if diff is None else number(diff.number),
                None if diff is None else diff.currency,
                meta_json(entry.meta),
                None if pad is None else pad.date.isoformat(),
                None if pad is None else pad.source_account,
                key_digest(port.Balance, entry, keys),
            )
        )
    return out


FOLDER_LINE: Final = 0
"""The line Beancount's documents step gives a document it found in a documents folder (`find_documents`:
`new_metadata(<the root file>, 0)`); no parsed directive stands on line 0."""


def folder_document(entry: port.Document, options: port.OptionsMap) -> bool:
    """README "Document source": a document Beancount's documents step made from a file in an `option "documents"`
    folder, by the place it gives every such document: the root file, line 0."""
    return place(entry.meta) == (options.get("filename"), FOLDER_LINE)


def document_source(entry: port.Document, options: port.OptionsMap, keys: ParseKeys) -> tuple[str | None, str | None]:
    """The document's `source` and `key_digest`: `folder` with no digest for one the documents step found (never
    written, so never named); `ledger` with its digest for one a parsed `document` stands at; else NULL and NULL (a
    plugin's)."""
    if folder_document(entry, options):
        return "folder", None
    digest = key_digest(port.Document, entry, keys)
    return (None if digest is None else "ledger"), digest


def directive_rows(
    entries: Sequence[port.Directive], options: port.OptionsMap, keys: ParseKeys
) -> dict[str, list[Row]]:
    """The tables with one row per directive of a kind, numbered in entry order; the keyed kinds (`pad`, `note`,
    `document`) end with their key digest (README "Directive keys"), a document with its source before it."""
    names = ("pad_directives", "prices", "notes", "events", "documents", "custom_directives", "stored_queries")
    out: dict[str, list[Row]] = {name: [] for name in names}
    for e in entries:
        after: tuple[Value, ...] = ()
        match e:
            case port.Pad():
                table, row = "pad_directives", (e.account, e.source_account)
                after = (key_digest(port.Pad, e, keys),)
            case port.Price():
                table, row = "prices", (e.currency, number(e.amount.number), e.amount.currency)
            case port.Note():
                table, row = "notes", (e.account, e.comment, tag_list_or_null(e.tags), tag_list_or_null(e.links))
                after = (key_digest(port.Note, e, keys),)
            case port.Event():
                table, row = "events", (e.type, e.description)
            case port.Document():
                table, row = "documents", (e.account, e.filename, tag_list_or_null(e.tags), tag_list_or_null(e.links))
                after = document_source(e, options, keys)
            case port.Custom():
                table, row = "custom_directives", (e.type, json.dumps([json_value(v) for v in e.values]))
            case port.Query():
                table, row = "stored_queries", (e.name, e.query_string)
            case _:
                continue
        rows = out[table]
        rows.append((len(rows) + 1, e.date.isoformat(), *row, meta_json(e.meta), *after))
    return out


def option_rows(options: port.OptionsMap) -> list[Row]:
    return [(str(key), json.dumps(json_value(value))) for key, value in options.items()]


def multiplier(value: object) -> str | None:
    """README "Ledger profile" (T7): Beancount's `tolerance_multiplier` as plain decimal text. Beancount multiplies by
    it, so a Decimal or an int (a plugin may set one) is a multiplier; anything else (a bool, a float, a text, a
    number that is not finite) is None, never a guess."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return number(Decimal(value))  # exact: an int (a bool is refused above)
    if isinstance(value, Decimal) and value.is_finite():
        return number(value)
    return None


def profile_rows(options: port.OptionsMap) -> list[Row]:
    """The ledger profile's one row (README "Ledger profile"): the facts of the load's options that readers need
    typed."""
    return [(multiplier(options.get("tolerance_multiplier")),)]


def error_rows(errors: Sequence[port.BeancountError]) -> list[Row]:
    out: list[Row] = []
    for error in errors:
        source: Mapping[str, Any] | None = error.source
        filename = None if not source else source.get("filename")
        lineno = None if not source else source.get("lineno")
        entry = error.entry
        out.append(
            (
                len(out) + 1,
                None if filename is None else str(filename),
                None if lineno is None else int(lineno),
                str(error.message),
                None if entry is None else json.dumps(json_value(entry)),
                type(error).__name__,
            )
        )
    return out


def account_balance_rows(txns: Iterable[port.Transaction]) -> list[Row]:
    """Per (account, currency) with a non-zero sum: the sum of the units, the count of postings with units and the
    latest date. `txns` are the transactions up to the build date."""
    totals: dict[tuple[str, str], tuple[Decimal, int, date]] = {}
    for txn in txns:
        for p in txn.postings:
            if p.units is None or p.units.number is None:
                continue
            key = (p.account, p.units.currency)
            total, count, last = totals.get(key, (Decimal(0), 0, txn.date))
            try:
                total = EXACT.add(total, p.units.number)
            except ROUNDING as e:
                raise InexactError("account_balances", "balance") from e
            totals[key] = (total, count + 1, max(last, txn.date))
    return [
        (account, currency, number(total), count, last.isoformat())
        for (account, currency), (total, count, last) in sorted(totals.items())
        if total != 0
    ]


PENDING_FLAG: Final = "!"
"""Beancount's warning flag (`flags.FLAG_WARNING`), which a ledger uses for a line not yet cleared: "pending"."""


def pending(txn: port.Transaction) -> bool:
    """README "Running balances": a pending line is a posting of a transaction flagged `!`, the meaning of "! Pending",
    the marker's count and Reconcile's clearing. A posting's own flag (Beancount's "look at this leg") does not make
    it pending (S0319 fix round 1, finance F1; a per-line meaning is BL-0533)."""
    return txn.flag == PENDING_FLAG


def running_balance_rows(txns: Iterable[port.Transaction]) -> list[Row]:
    """README "Running balances" (S0319, A-transactions TS32): for each posting with units, in the load's order, one
    row per account at or above its account (`grammar.account_parents`, the root included), for the posting's
    commodity: the date, the posting's `posting_id` (the same count as `posting_rows`: every posting of `txns`, with
    units or not), the account's balance with all its sub-accounts in that commodity after the posting (`units`), and
    the same over the postings of transactions that are not pending (`cleared_units`). Units only, never cost
    (Beancount's balance check counts units). Every sum in the exact context; one that would round raises
    `InexactError`."""
    sums: dict[tuple[str, str], tuple[Decimal, Decimal]] = {}
    chains: dict[str, tuple[str, ...]] = {}
    out: list[Row] = []
    posting_id = 0
    for txn in txns:
        day = txn.date.isoformat()
        for posting in txn.postings:
            posting_id += 1
            units = posting.units
            if units is None or not isinstance(units.number, Decimal):  # booking left it without a number (MISSING)
                continue
            chain = chains.get(posting.account)
            if chain is None:
                chain = chains[posting.account] = (posting.account, *grammar.account_parents(posting.account))
            cleared = not pending(txn)
            for account in chain:
                key = (account, units.currency)
                total, total_cleared = sums.get(key, (Decimal(0), Decimal(0)))
                try:
                    total = EXACT.add(total, units.number)
                    if cleared:
                        total_cleared = EXACT.add(total_cleared, units.number)
                except ROUNDING as e:
                    raise InexactError("running_balances", "units") from e
                sums[key] = (total, total_cleared)
                text = number(total)
                same = total_cleared == total and total_cleared.as_tuple().exponent == total.as_tuple().exponent
                # One text object for both figures while nothing is pending (most rows): the build holds every row.
                out.append((account, units.currency, day, posting_id, text, text if same else number(total_cleared)))
    return out


def product(units: Decimal | None, cost: Decimal | None) -> Decimal | None:
    """`units x cost` in the exact context (typed optional: a plugin may hand over a lot without a number)."""
    return None if units is None or cost is None else EXACT.multiply(units, cost)


def lot_rows(txns: Iterable[port.Transaction]) -> list[Row]:
    """Beancount's booked positions held at cost, per account, ordered by account, commodity, date, cost and
    label. `txns` are the transactions up to the build date."""
    lots: list[tuple[str, port.Position, port.Cost]] = []
    try:
        with decimal.localcontext(EXACT):  # Beancount's merge and reduction of lots: exact or refused
            booked = port.booked_positions(txns)
    except ROUNDING as e:
        raise InexactError("lots", "units_number") from e
    for account, positions in booked.items():
        lots.extend((account, pos, pos.cost) for pos in positions if pos.cost is not None)

    def order(lot: tuple[str, port.Position, port.Cost]) -> tuple[Any, ...]:
        account, pos, cost = lot
        return (account, pos.units.currency, iso(cost.date) or "", cost.number, cost.currency, cost.label or "")

    out: list[Row] = []
    for account, pos, cost in sorted(lots, key=order):
        units = pos.units.number
        try:
            book = product(units, cost.number)
        except ROUNDING as e:
            raise InexactError("lots", "book_value") from e
        out.append(
            (
                len(out) + 1,
                account,
                number(units),
                pos.units.currency,
                number(cost.number),
                cost.currency,
                iso(cost.date),
                cost.label,
                number(book),
            )
        )
    return out


def usage_rows(txns: Iterable[port.Transaction]) -> list[Row]:
    """Per commodity used as posting units, over every transaction (future ones included)."""
    usage: dict[str, tuple[int, Decimal, date, date]] = {}
    for txn in txns:
        for p in txn.postings:
            if p.units is None:
                continue
            code = p.units.currency
            count, volume, first, last = usage.get(code, (0, Decimal(0), txn.date, txn.date))
            if p.units.number is not None:
                try:
                    volume = EXACT.add(volume, p.units.number.copy_abs())  # copy_abs: abs() rounds to 28 digits
                except ROUNDING as e:
                    raise InexactError("commodity_usage", "total_volume") from e
            usage[code] = (count + 1, volume, min(first, txn.date), max(last, txn.date))
    return [
        (code, count, number(volume), first.isoformat(), last.isoformat())
        for code, (count, volume, first, last) in sorted(usage.items())
    ]


def training_rows(txns: Iterable[port.Transaction], kind_of: Mapping[str, str]) -> list[Row]:
    """A transaction with a payee and an Income or Expenses posting: payee, memo (or the legacy `ofx_memo`) and
    narration, and that posting's account."""
    out: list[Row] = []
    for txn in txns:
        if not txn.payee:
            continue
        category = next(
            (p.account for p in txn.postings if kind_of.get(grammar.account_root(p.account)) in CATEGORY_KINDS), None
        )
        if category is None:
            continue
        meta = txn.meta or {}
        memo = meta.get("memo", "") or meta.get("ofx_memo", "")
        parts = [txn.payee, *([meta_text(memo)] if memo else []), *([txn.narration] if txn.narration else [])]
        out.append((len(out) + 1, " ".join(parts).strip(), category))
    return out


# Every table of the surface has its rows (the last, `commodities`, since BL-0120, S0086). A build that left a table
# out would set this False: it says so in its result (`Built.complete`) and in `meta.build_complete`, and the publish
# refuses it (BL-0113; publish.md §4 step 4).
COMPLETE: Final = True


def meta_rows(stamp: Stamp, today: date) -> list[Row]:
    """`as_of` is the build's today (the user's civil date, INV-07): `account_balances` and `lots` stop at it."""
    return [
        ("surface_version", str(schema.SURFACE_VERSION)),
        ("ledger_version", stamp.ledger_version),
        ("fingerprint", stamp.fingerprint),
        ("export_version", schema.EXPORT_VERSION),
        ("built_at", stamp.built_at),
        ("build_complete", "1" if COMPLETE else "0"),
        ("engine_build", stamp.engine_build),
        ("as_of", today.isoformat()),
        ("published_by", stamp.published_by),
    ]


def table_rows(
    entries: Sequence[port.Directive],
    errors: Sequence[port.BeancountError],
    options: port.OptionsMap,
    today: date,
    stamp: Stamp,
    keys: ParseKeys,
) -> dict[str, list[Row]]:
    """Every table's rows, keyed by the table's public name. Raises `InexactError` when an aggregate would round.
    `keys` are the load's parse keys (`overlay.Loaded.keys`)."""
    kind_of = kinds(options)
    keys = loaded_keys(entries, keys)
    txns = [e for e in entries if isinstance(e, port.Transaction)]
    up_to_today = [t for t in txns if t.date <= today]
    accounts = account_rows(entries, kind_of, keys)
    tables: dict[str, list[Row]] = {
        "postings": posting_rows(txns, kind_of, keys, unbalanced_marks(txns, errors, options)),
        "accounts": accounts,
        "account_parents": account_parent_rows([cast("str", row[0]) for row in accounts], kind_of),
        "commodities": commodity_rows(entries, options),
        "balance_assertions": balance_rows(entries, keys),
        **directive_rows(entries, options, keys),
        "ledger_options": option_rows(options),
        "ledger_profile": profile_rows(options),
        "account_balances": account_balance_rows(up_to_today),
        "lots": lot_rows(up_to_today),
        "commodity_usage": usage_rows(txns),
        "ledger_errors": error_rows(errors),
        "training_data": training_rows(txns, kind_of),
        "running_balances": running_balance_rows(txns),  # after the other aggregates: their refusals name themselves
        "meta": meta_rows(stamp, today),
    }
    # TODO(BL-0121): the price sidecar's prices after the ledger's (ADR-0030), when the sidecar is built.
    return {t.name: tables[t.name] for t in schema.TABLES}  # the schema's order (computed in the order above)
