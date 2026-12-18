"""The ledger's domain values that the ledger and the mirror both use (S1018, BL-1033; moved from
`mirror/core/rows.py` unchanged): the exact context, a number's text, a place, the content hash and the account kinds.
Pure. Their rules are the mirror spec's (`design/specs/mirror/README.md` "Exact numbers", "Metadata JSON", "Ids";
INV-21) and the ledger's (ADR-0024: the account kinds through the `name_*` options).
"""

from __future__ import annotations

import decimal
import hashlib
import json
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Final, cast

from ledger_engine.kernel import grammar
from ledger_engine.ledger import beancount_port as port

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
KINDS: Final = ("Assets", "Liabilities", "Equity", "Income", "Expenses")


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


# ---- content hash (README "Ids"; INV-21) -----------------------------------------------------------------------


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
