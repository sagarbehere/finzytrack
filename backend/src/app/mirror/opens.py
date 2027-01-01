"""What an account's `open` holds as the mirror keeps it, read one way by every read of the mirror (BL-1550, BR-43;
S1532): its currencies (`m_accounts.currencies_json`) and the ids of a set written in one metadata text
(`ofx-bank-id`, ADR-0026).

**Currencies**: the mirror writes a JSON list of codes, `[]` when the `open` lists none. Anything else is no mirror's
(`NotAMirrorError`), never "any currency": an import into such an account would take a currency its `open` forbids.

**A set of ids**: the elements are parted by white space. The app writes single spaces; a ledger written by hand may
hold a tab or a line break, which the engine's edit of the set parts too (`ledger_engine.ledger.core.account_edit`).
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import cast

from app.mirror.files import NotAMirrorError

__all__ = ["ids_of_set", "open_currencies"]


def open_currencies(value: object) -> tuple[str, ...] | None:
    """The `open`'s currencies in written order; None: it lists none, so it takes any."""
    if not isinstance(value, str):
        raise _bad(value)
    try:
        items: object = json.loads(value, parse_float=Decimal)
    except ValueError as e:
        raise _bad(value) from e
    if not isinstance(items, list):
        raise _bad(items)
    codes: list[str] = []
    for code in cast("list[object]", items):
        if not isinstance(code, str):
            raise _bad(code)
        codes.append(code)
    return tuple(codes) or None


def ids_of_set(text: str) -> tuple[str, ...]:
    """The ids of a set written in one text, in written order."""
    return tuple(text.split())


def _bad(value: object) -> NotAMirrorError:
    return NotAMirrorError(f"an open's currencies are not a list of codes ({type(value).__name__})")
