"""The accounts slice's operations (`design/specs/shared-layer.md` §5; S0231).

- **`accounts.list`** (ledger, query): every declared account (one with an `open` directive), `declared: true`, and
  every parent of one that no `open` names (every root, since Beancount refuses `open Expenses`, and e.g.
  `Expenses:Food` when only its children are opened), `declared: false` (S0243, BL-0421; owner, 2026-12-05: "Parents
  in the list (Recommended)"), in one name order, a page at a time (`limit` up to 1000: a picker reads every page),
  each with its canonical kind (`account_kind`, ADR-0024: `Assets`, `Liabilities`, `Equity`, `Income` or `Expenses`,
  also under custom root names). A declared account has the date of its `open` and of its `close` (null while open);
  an account opened twice keeps its earliest `open` (the mirror's `accounts` table). A parent has neither date: it is
  never open or closed. A parent is for filters (`account_match: subtree`), never a posting's account:
  `transactions.add` refuses it (INV-15). The parents come from the mirror (the engine's account grammar, EP-23). The
  name is ledger text (INV-09). `total` is not counted.

The order is the name's first `NAME_KEY_CHARS` characters, then the row (`app.mirror.listing`), so the cursor stays
bounded however long a name is.
"""

from __future__ import annotations

from typing import Any, Final

from pydantic import BaseModel

from app.mirror.files import MirrorUnavailable
from app.mirror.listing import AccountRow, Step
from app.ops.context import OpContext, unavailable
from app.ops.fields import CivilDate, Untrusted
from app.ops.op import Op
from app.ops.paging import MAX_CURSOR_CHARS, Cursor, Page, PageInput, decode_cursor, encode_cursor, filters_digest
from app.platform.errors import ErrorCode, error

__all__ = ["LIST", "OPERATIONS", "AccountItem", "ListAccounts"]

NAME: Final = "accounts.list"


class ListAccounts(PageInput, frozen=True, extra="forbid"):
    """The page (`cursor`, `limit`); no filter yet."""


class AccountItem(BaseModel, frozen=True):
    """One account. `declared` false: a parent that no `open` names, with no dates; use it only in filters, never as a
    posting's account."""

    name: Untrusted
    account_kind: str | None
    declared: bool
    open_date: CivilDate | None
    close_date: CivilDate | None


def _cursor(row: AccountRow, *, digest: str, generation: str, forward: bool) -> str:
    text = encode_cursor(Cursor(NAME, digest, generation, "next" if forward else "prev", (row.key,), row.row))
    if len(text) > MAX_CURSOR_CHARS:  # the key is bounded (`app.mirror.listing`), so this is a bug of ours
        msg = f"a cursor of {len(text)} characters is over the cap"
        raise RuntimeError(msg)
    return text


def list_page(ctx: OpContext, inp: ListAccounts) -> Page[AccountItem]:
    pinned = ctx.read()
    digest = filters_digest({})
    step = None
    if inp.cursor is not None:
        cursor = decode_cursor(inp.cursor, op=NAME, filters=digest, generation=pinned.generation)
        match cursor.keys:
            case (str() as key,) if isinstance(cursor.row_id, int):
                step = Step(key, cursor.row_id, forward=cursor.direction == "next")
            case _:
                raise error(ErrorCode.CURSOR_MISMATCH)
    read = pinned.reader.list_accounts(step, inp.limit)
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    rows, before, after = read
    return Page[AccountItem](
        items=[
            AccountItem(
                name=r.name.text,
                account_kind=r.account_kind,
                declared=r.declared,
                open_date=r.open_date,
                close_date=r.close_date,
            )
            for r in rows
        ],
        next_cursor=_cursor(rows[-1], digest=digest, generation=pinned.generation, forward=True)
        if rows and after
        else None,
        prev_cursor=_cursor(rows[0], digest=digest, generation=pinned.generation, forward=False)
        if rows and before
        else None,
        total=None,
    )


LIST = Op(
    name=NAME,
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "List the ledger's accounts by name, a page at a time, with their type and open and close dates; parents no"
        " open names are listed too, marked declared false, for filters only: never use one as a posting's account."
    ),
    input=ListAccounts,
    output=Page[AccountItem],
    errors=(ErrorCode.CURSOR_STALE, ErrorCode.CURSOR_MISMATCH),
    run=list_page,
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (LIST,)
