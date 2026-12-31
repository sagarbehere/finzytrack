"""Helpers of the `balance.edit` and `balance.delete` tests and their property generators (S2006): references read from
Beancount's own parse of the ledger, as the mirror reads them (a test module never imports another, S1063)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ledger_engine.kernel import values
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger import contract
from ledger_engine.ledger.core import balance_edit, entry_keys
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger.contract_support import baseline
from tests.ledger.txn_add_support import beancount_sums

PAD = "Equity:Adjustments"
PADDED = (
    'option "operating_currency" "EUR"\n'
    "2024-01-01 open Assets:Bank EUR,USD\n"
    "2024-01-01 open Equity:Adjustments\n"
    "2024-01-01 open Equity:Old\n"
    "2024-01-01 open Income:Salary\n"
    "\n"
    '2024-01-05 * "Employer" "pay"\n'
    "  Assets:Bank  100.00 EUR\n"
    "  Income:Salary  -100.00 EUR\n"
    "\n"
    "2024-01-31 pad Assets:Bank Equity:Adjustments\n"
    '  memo: "from the statement"\n'
    "2024-02-01 balance Assets:Bank  130.00 EUR ; the bank says\n"
    '  statement: "2024-01"\n'
    "\n"
    "; the end\n"
)
"""A ledger whose check at the end of 2024-01-31 is filled by its own pad (+30.00 EUR from Equity:Adjustments)."""


def entries(current: Mapping[str, bytes]) -> list[port.Directive]:
    out: list[port.Directive] = []
    for path, data in current.items():
        out += port.parse_string(data, path)[0]
    return out


def check_ref(current: Mapping[str, bytes], date: str = "2024-02-01", commodity: str = "EUR") -> dict[str, Any]:
    """The reference of the one check of `Assets:Bank` on `date` in `commodity`, as the mirror would give it."""
    (b,) = [
        e
        for e in entries(current)
        if isinstance(e, port.Balance) and e.date.isoformat() == date and e.amount.currency == commodity
    ]
    return {
        "date": date,
        "key_digest": entry_keys.digest(entry_keys.entry_key(b)),
        "number": values.number(b.amount.number),
        "commodity": commodity,
    }


def pad_ref(current: Mapping[str, bytes], date: str = "2024-01-31") -> dict[str, Any]:
    (p,) = [e for e in entries(current) if isinstance(e, port.Pad) and e.date.isoformat() == date]
    return {"date": date, "key_digest": entry_keys.digest(entry_keys.entry_key(p)), "source": p.source_account}


def edit_req(current: Mapping[str, bytes], **over: Any) -> dict[str, Any]:
    """The PADDED check's edit, by default to 140.00 EUR with its pad kept as it is; a reference given in `over` is not
    read from the ledger."""
    base: dict[str, Any] = {
        "account": "Assets:Bank",
        "new": {"date": "2024-02-01", "number": "140.00"},
        "new_pad": {"date": "2024-01-31", "source": PAD},
    }
    if "check" not in over:
        base["check"] = check_ref(current)
    if "pad" not in over:
        base["pad"] = pad_ref(current)
    return {**base, **over}


def delete_req(current: Mapping[str, bytes], **over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"account": "Assets:Bank"}
    if "check" not in over:
        base["check"] = check_ref(current)
    if "pad" not in over:
        base["pad"] = pad_ref(current)
    return {**base, **over}


def prepare(
    root: str, current: Mapping[str, bytes], request: Mapping[str, Any], *, delete: bool = False
) -> contract.Prepared | contract.Refused:
    produce = balance_edit.produce_delete if delete else balance_edit.produce_edit
    made = produce(se.Snapshot(current), request, root)
    if isinstance(made, se.Refusal):
        return contract.Refused("plan", str(made.reason), made.path, made.detail)
    return contract.prepare(current, made, root, baseline(root), DESKTOP, baseline_sums=beancount_sums(root))
