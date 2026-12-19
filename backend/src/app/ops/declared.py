"""INV-15's one check for every propose (S0236's rule in `transactions.add`, made shared in S1013 for the Transactions
proposes; broad review E-1): every account a planned change posts to must be one the ledger declares in the generation
the call pinned (an `open`, or one a plugin such as `auto_accounts` opens: the mirror's `m_accounts`), compared exactly
as written (`listing.known_accounts`: no case folding, no normalizing), else `ACCOUNT_UNKNOWN {accounts}` and nothing
is planned. Finzytrack never creates an account by a change that only posts to it (INV-15). Whether the account is
open on the transaction's date is accounting, Beancount's error, listed with the plan (ADR-0067).

A plan that opens an account itself (I-investments' `opens_account`, shared-layer §2.4 item 3) passes the accounts it
opens in `opened`; no operation built today does.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.mirror.files import MirrorUnavailable
from app.mirror.reader import Reader
from app.ops.context import unavailable
from app.platform.errors import AccountUnknownDetails, ErrorCode, error

__all__ = ["require_declared"]


def require_declared(reader: Reader, names: Iterable[str], opened: Iterable[str] = ()) -> None:
    """Raise `ACCOUNT_UNKNOWN` naming each account of `names` (once, in their order) that the pinned generation
    `reader` reads does not declare and `opened` does not name; `MIRROR_UNAVAILABLE` when it cannot be read."""
    wanted = list(dict.fromkeys(names))
    if not wanted:
        return
    known = reader.known_accounts(wanted)
    if isinstance(known, MirrorUnavailable):
        raise unavailable(known)
    opens = frozenset(opened)
    unknown = tuple(n for n in wanted if n not in known and n not in opens)
    if unknown:
        raise error(ErrorCode.ACCOUNT_UNKNOWN, AccountUnknownDetails(unknown))
