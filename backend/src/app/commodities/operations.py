"""The commodities slice's operation (S1055; A-transactions TS15, B.2.2's `commodities.list` row).

- **`commodities.list`** (ledger, query): every commodity of the ledger, by code, a page at a time (`limit` up to
  1000: a picker reads every page), for the commodity pickers and an AI. The codes are the mirror's `commodities`
  table: one row per code that a `commodity` directive declares or that the ledger uses (a posting's units, cost or
  price currency, either side of a `price` directive, a `balance` check's amount); a code named only in an `open`'s
  currency list, in metadata or in a `custom` directive is not one (`design/specs/mirror/surface.toml`, stated limit).
  Each code is answered exactly as the ledger writes it, in SQLite's byte order: no case folding, no merging, and no
  split into currencies and securities (the mirror's `is_currency` mark is not answered: it is a reading of ISO lists,
  not a fact the ledger states). The pages go forward only (`next_cursor`; `prev_cursor` is always null); a cursor
  from another ledger version is `CURSOR_STALE` with its restart. `total` is not counted.
"""

from __future__ import annotations

from typing import Any, Final

from pydantic import BaseModel

from app.mirror.files import MirrorUnavailable
from app.ops.context import OpContext, unavailable
from app.ops.op import Op
from app.ops.paging import MAX_CURSOR_CHARS, Cursor, Page, PageInput, decode_cursor, encode_cursor, filters_digest
from app.platform.errors import ErrorCode, error

__all__ = ["LIST", "OPERATIONS", "CommodityItem", "ListCommodities"]

NAME: Final = "commodities.list"
_DIGEST: Final = filters_digest({})


class ListCommodities(PageInput, frozen=True, extra="forbid"):
    """The page (`cursor`, `limit`)."""


class CommodityItem(BaseModel, frozen=True):
    """One commodity: its code as the ledger writes it (`EUR`, `VTI`)."""

    code: str


def _cursor(code: str, row: int, generation: str) -> str:
    text = encode_cursor(Cursor(NAME, _DIGEST, generation, "next", (code,), row))
    if len(text) > MAX_CURSOR_CHARS:  # a code is at most 24 characters (Beancount's grammar): a bug of ours
        msg = f"a cursor of {len(text)} characters is over the cap"
        raise RuntimeError(msg)
    return text


def list_page(ctx: OpContext, inp: ListCommodities) -> Page[CommodityItem]:
    pinned = ctx.read()
    after = None
    if inp.cursor is not None:
        cursor = decode_cursor(inp.cursor, op=NAME, filters=_DIGEST, generation=pinned.generation)
        match cursor.keys:
            case (str() as code,) if isinstance(cursor.row_id, int) and cursor.direction == "next":
                after = (code, cursor.row_id)
            case _:
                raise error(ErrorCode.CURSOR_MISMATCH)
    read = pinned.reader.commodities_page(after, inp.limit)
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    rows, more = read
    return Page[CommodityItem](
        items=[CommodityItem(code=code) for code, _ in rows],
        next_cursor=_cursor(*rows[-1], pinned.generation) if rows and more else None,
        prev_cursor=None,
        total=None,
    )


LIST = Op(
    name=NAME,
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "List the ledger's commodities (currencies and holdings such as EUR or VTI) by code, a page at a time: every"
        " code a commodity directive declares or the ledger uses in a posting, a price or a balance check, exactly as"
        " written. Use these codes for a posting's currency; never invent one."
    ),
    input=ListCommodities,
    output=Page[CommodityItem],
    errors=(ErrorCode.CURSOR_STALE, ErrorCode.CURSOR_MISMATCH),
    run=list_page,
    use_for=("commodities.codes",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (LIST,)
