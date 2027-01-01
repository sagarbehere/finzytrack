"""The canonical account kinds, in the balance sheet's order (ADR-0024).

An account's kind is the mirror's `account_kind` (computed from the ledger's root options in the engine, under custom
root names too); nothing here derives a kind from a name. This module holds only the five kinds' names and their one
display order, shared by the totals (`app.transactions.totals`, S0231) and the Activity list's net effect
(`app.changes.activity`, S0251), which of them the Accounts tree totals over a period (`PERIOD_KINDS`, S0324), which
an import's statement account may be (`STATEMENT_KINDS`, S1500), and which of them a statement reconciles
(`RECONCILED_KINDS`, S0337: the rows that take the reconciliation marker).
No kind carries a sign meaning (S0306, BL-0520; MR14, owner 2026-12-12: "never, ever assume that all numbers of a
particular account have a particular sign"): S0263's `Sense` is gone.
"""

from __future__ import annotations

from typing import Final, Literal

__all__ = ["ASSETS", "INCOME", "KINDS", "PERIOD_KINDS", "RECONCILED_KINDS", "STATEMENT_KINDS", "AccountKind"]

type AccountKind = Literal["Assets", "Liabilities", "Equity", "Income", "Expenses"]
KINDS: Final[tuple[AccountKind, ...]] = ("Assets", "Liabilities", "Equity", "Income", "Expenses")
"""The five kinds in the balance sheet's order: the order the totals and a change's net effect list them in."""
PERIOD_KINDS: Final[tuple[AccountKind, ...]] = ("Income", "Expenses")
"""The kinds whose figure on the Accounts tree is a total over a period, not a balance at a date (A-accounts Finance
meaning 2, `app.domain.balances`, S0324): what was earned or spent from one day to another."""
STATEMENT_KINDS: Final[tuple[AccountKind, ...]] = ("Assets", "Liabilities")
"""The kinds a bank or card statement's own account has (A-import F8, CAP-IMP-ANCHOR-CHECK, S1500): an import's anchor
is one of these, by the mirror's kind, never by the account's name."""
RECONCILED_KINDS: Final[tuple[AccountKind, ...]] = STATEMENT_KINDS
"""The same kinds, which a bank or card statement reconciles (one fact, stated above; BL-1550): the Accounts page shows
the reconciliation marker on their rows only (A-accounts MR6, the owner's pick (a): "a status marker on
Assets/Liabilities"; `accounts.list`'s `reconciled_kind`, S0337). Which account of them gets a marker is its checks' and
bank ids' (never its name)."""
ASSETS: Final[AccountKind] = KINDS[0]
INCOME: Final[AccountKind] = KINDS[3]
"""The kinds the recognised account keys belong to (`app.domain.account_keys`, S0325): the account keys to an Assets
account holding only currencies, the income keys to an Income account."""
