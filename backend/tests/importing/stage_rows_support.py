"""A statement sent in batches with `import.stage_rows`: shared by the test modules beside it, since a test module
never imports another (`scripts/tests/test_test_module_imports.py`; S1063)."""

from __future__ import annotations

from typing import Any

from tests.api.support import body
from tests.importing.session_support import SessionRig, uid

STAGE = "import.stage_rows"
CARD = "Liabilities:Card"


def row(day: str, amount: str, payee: str = "SHOP", **more: Any) -> dict[str, Any]:
    return {"date": day, "amount": amount, "payee": payee, **more}


def balance(amount: str, says: str | None = None) -> dict[str, Any]:
    return {"amount": amount} if says is None else {"amount": amount, "statement_says": says}


def owe(amount: str) -> dict[str, Any]:
    return balance(amount, "you_owe")


def have(amount: str) -> dict[str, Any]:
    return balance(amount, "you_have")


class Rows:
    """One statement sent in batches, its import's revision followed."""

    def __init__(self, rig: SessionRig, account: str = CARD, sign: str = "flip", **facts: Any) -> None:
        self.rig = rig
        self.facts = {
            "anchor_account": account,
            "currency": "EUR",
            "date_order": "year_month_day",
            "sign": sign,
            **facts,
        }
        self.at: dict[str, Any] = {}

    def payload(self, rows: list[Any], **more: Any) -> dict[str, Any]:
        return {"request_id": uid(), **self.facts, **self.at, "rows": rows, **more}

    def ok(self, rows: list[Any], **more: Any) -> Any:
        data = self.rig.ok(STAGE, self.payload(rows, **more))
        self.at = {
            "session_id": data["session_id"],
            "source_id": data["source"]["source_id"],
            "expected_revision": data["session_revision"],
        }
        return data

    def refused(self, rows: list[Any], **more: Any) -> tuple[str, Any]:
        """The refusal's code and details; no byte of any import changed."""
        before = self.rig.files()
        r = self.rig.post(STAGE, self.payload(rows, **more))
        assert r.status_code >= 400, r.text
        assert self.rig.files() == before
        err = body(r)["error"]
        return err["code"], err["details"]

    def lines(self) -> list[dict[str, Any]]:
        return self.rig.get("import.drafts.list", session_id=self.at["session_id"], limit=200)["data"]["items"]
