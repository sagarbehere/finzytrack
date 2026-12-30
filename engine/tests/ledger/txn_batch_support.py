"""Helpers other test modules use, moved out of `tests.ledger.test_txn_batch` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ledger_engine.kernel import booked as bk
from ledger_engine.ledger import contract
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.core import txn_batch
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger.contract_support import (
    baseline,
    forget_plugins,
)
from tests.ledger.lookup import Mirror, mirror_of

HEAD = (
    'option "operating_currency" "USD"\n'
    "2024-01-01 open Assets:Cash USD\n"
    "2024-01-01 open Expenses:Food USD\n"
    "2024-01-01 open Liabilities:Card USD\n"
    "2024-01-01 open Assets:Broker\n"
    "\n"
)


LUNCH = (
    '2024-01-05 * "Shop"   "lunch" #food ^r1 ; paid cash\n'
    '  memo: "x"\n'
    "  ; a comment line\n"
    "  Expenses:Food    10.50 USD ; inline\n"
    "    pm: 2024-01-01\n"
    "  Assets:Cash  -10.50 USD\n"
)


DINNER = '2024-01-06 * "dinner"\n  Expenses:Food  20 USD\n  Liabilities:Card\n'


BUY = '2024-01-07 * "buy"\n  Assets:Broker  10 HOO {{100.50 USD, 2024-01-02, "lot"}} @@ 101 USD\n  Assets:Cash\n'


MAIN = HEAD + LUNCH + "\n" + DINNER + "\n" + BUY


@dataclasses.dataclass
class Ledger:
    folder: Path
    root: str
    files: dict[str, bytes]

    @classmethod
    def make(cls, tmp_path: Path, texts: Mapping[str, str | bytes] | None = None) -> Ledger:
        folder = tmp_path / "L"
        folder.mkdir()
        given = dict(texts or {"main.beancount": MAIN})
        for name, text in given.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(text if isinstance(text, bytes) else text.encode())
        root = str(folder / "main.beancount")
        files = {str(folder / n): (folder / n).read_bytes() for n in given}
        return cls(folder, root, {root: files.pop(root), **files})

    def path(self, name: str = "main.beancount") -> str:
        return str(self.folder / name)

    def mirror(self) -> Mirror:
        m = mirror_of(self.root, self.files)
        forget_plugins(self.folder)
        return m

    def target(self, narration: str, nth: int = 0) -> dict[str, str]:
        return self.mirror().target(narration, nth)

    def produce(self, *edits: dict[str, Any], lookup: bk.Lookup | None = None) -> sd.Produced | se.Refusal:
        found = lookup or self.mirror().lookup
        return txn_batch.produce(se.Snapshot(self.files), {"edits": list(edits)}, self.root, found)

    def prepare(self, *edits: dict[str, Any]) -> contract.Prepared:
        made = self.produce(*edits)
        assert isinstance(made, sd.Produced), made
        out = contract.prepare(self.files, made, self.root, baseline(self.root), DESKTOP)
        forget_plugins(self.folder)
        assert isinstance(out, contract.Prepared), out
        return out

    def after(self, *edits: dict[str, Any], name: str = "main.beancount") -> str:
        out = self.prepare(*edits)
        texts = {f.path: f.text for f in out.files}
        return texts.get(self.path(name), self.files[self.path(name)].decode())


def edit(lg: Ledger, who: str = "lunch", nth: int = 0, **fields: Any) -> dict[str, Any]:
    """An edit of the `nth` transaction whose narration is `who`."""
    return {"target": lg.target(who, nth), **fields}


def refusal(made: sd.Produced | se.Refusal, reason: se.Reason) -> se.Refusal:
    assert isinstance(made, se.Refusal), made
    assert made.reason == reason, made
    return made


PLUGIN_COPY = """from beancount.core import data
__plugins__ = ["copy"]
def copy(entries, options):
    t = next(e for e in entries if isinstance(e, data.Transaction))
    return entries + [t], []
"""


PLUGIN_RECUR = """from beancount.core import data
import datetime
__plugins__ = ["recur"]
def recur(entries, options):
    out = list(entries)
    t = next(e for e in entries if isinstance(e, data.Transaction))
    for k in (1, 2):
        out.append(t._replace(date=t.date + datetime.timedelta(days=31 * k), narration=f"lunch month {k}"))
    return out, []
"""
"""The verifier's V1 repro: a recurrence or forecast plugin's occurrences keep the source entry's `filename` and
`lineno`, so their rows name the written lunch's place and digest."""
