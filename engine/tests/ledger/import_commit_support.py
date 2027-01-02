"""Helpers of the `import.commit` tests (S1538)."""

from __future__ import annotations

from typing import Any

from ledger_engine.ledger.core import import_commit as ic

BANK = "Assets:Bank:Checking"
CARD = "Liabilities:Card"
FOOD = "Expenses:Food"
H1, H2, H3 = (f"v1:h:{c * 16}" for c in "123")


def draft(key: str | tuple[str, ...] = H1, account: str = BANK, amount: str = "-4.50", **over: Any) -> ic.Draft:
    """A finished draft: a coffee of 4.50 USD on `account`, its key `key`; `other` is its other posting's account."""
    other = over.pop("other", FOOD)
    back = amount[1:] if amount.startswith("-") else f"-{amount}"
    fields: dict[str, Any] = {
        "date": "2024-02-03",
        "txn_date": None,
        "flag": "*",
        "payee": "Cafe",
        "narration": "coffee",
        "memo": None,
        "tags": (),
        "links": (),
        "anchor": ic.Anchor(account, amount, "USD", (key,) if isinstance(key, str) else key),
        "others": (ic.Other(other, back, "USD"),),
    }
    return ic.Draft(**{**fields, **over})


def request(*drafts: ic.Draft) -> ic.Request:
    return ic.Request(drafts)


def wire(r: ic.Request) -> dict[str, Any]:
    """The request as the sidecar sends it."""
    return {
        "drafts": [
            {
                "date": d.date,
                "txn_date": d.txn_date,
                "flag": d.flag,
                "payee": d.payee,
                "narration": d.narration,
                "memo": d.memo,
                "tags": list(d.tags),
                "links": list(d.links),
                "anchor": {
                    "account": d.anchor.account,
                    "amount": d.anchor.amount,
                    "currency": d.anchor.currency,
                    "keys": list(d.anchor.keys),
                },
                "others": [{"account": o.account, "amount": o.amount, "currency": o.currency} for o in d.others],
            }
            for d in r.drafts
        ]
    }
