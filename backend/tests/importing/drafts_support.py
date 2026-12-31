"""An import followed through its edits and decisions: shared by the test modules beside it, since a test module
never imports another (`scripts/tests/test_test_module_imports.py`; S1063)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.platform.sessions import Answered, draft_target
from tests.api.support import body
from tests.importing.parse_file_support import LINES, ofx, write
from tests.importing.session_support import WINDOW, SessionRig, echo, uid
from tests.platform.steps import Step

UPDATE = "import.drafts.update"
BLANK = "import.add_blank"
TOTALS = "import.drafts.totals"
CHECKING = "Assets:Bank:Checking"
FOOD = "Expenses:Food"


class Import:
    """An import of the window's, of `lines`, with its revision followed."""

    def __init__(self, rig: SessionRig, tmp: Path, *lines: str) -> None:
        self.rig, self.tmp = rig, tmp
        data = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp, ofx(*(lines or LINES)))}})
        self.id: str = data["session_id"]
        self.revision: int = data["session_revision"]
        self.ids: list[str] = [d["draft_id"] for d in data["drafts_page"]["items"]]

    def send(self, **change: Any) -> Any:
        payload = {"request_id": uid(), "session_id": self.id, "expected_revision": self.revision, **change}
        return self.rig.post(UPDATE, payload)

    def ok(self, **change: Any) -> Any:
        r = self.send(**change)
        assert r.status_code == 200, r.text
        data = body(r)["data"]
        assert data["session_revision"] == self.revision + 1
        self.revision += 1
        return data

    def refused(self, **change: Any) -> tuple[str, Any]:
        """The refusal's code and details; nothing in the import's files changed."""
        before = self.rig.files()
        r = self.send(**change)
        assert r.status_code >= 400, r.text
        assert self.rig.files() == before
        err = body(r)["error"]
        return err["code"], err["details"]

    def lines(self) -> list[dict[str, Any]]:
        return self.rig.get("import.drafts.list", session_id=self.id)["data"]["items"]

    def plant(self, *edits: tuple[str, Any]) -> None:
        out = self.rig.store.stage(
            WINDOW, self.id, uid(), Step("edited", echo, edits=tuple((draft_target(d), ops) for d, ops in edits))
        )
        assert isinstance(out, Answered)
        self.revision += 1


class ByHand(Import):
    """An import followed from its first line by hand on (`file`: from a file's lines on)."""

    def __init__(self, rig: SessionRig, tmp: Path, file: Import | None = None) -> None:
        self.rig, self.tmp = rig, tmp
        self.id = "" if file is None else file.id
        self.revision = 0 if file is None else file.revision
        self.ids = [] if file is None else file.ids

    def ask(self, **facts: Any) -> Any:
        at = {"session_id": self.id, "expected_revision": self.revision} if self.id else {}
        return self.rig.post(BLANK, {"request_id": uid(), **at, **facts})

    def blank(self, **facts: Any) -> dict[str, Any]:
        """A line by hand, as the answer gives it."""
        r = self.ask(**facts)
        assert r.status_code == 200, r.text
        data = body(r)["data"]
        assert data["session_revision"] == self.revision + 1
        self.id, self.revision = data["session_id"], data["session_revision"]
        self.ids = [*self.ids, data["draft"]["draft_id"]]
        return data["draft"]

    def cash(self, day: str, amount: str, payee: str = "", account: str = CHECKING, **more: Any) -> str:
        """A whole line by hand but its category: its id."""
        line = self.blank(anchor_account=account, currency="EUR", date=day)["draft_id"]
        other = {"index": 1, "set": {"amount": turned(amount), "currency": "EUR"}}
        self.ok(edits=[{"draft_id": line, "set": {"amount": amount, "payee": payee}, "postings": [other], **more}])
        return line

    def edit(self, line: str, **change: Any) -> Any:
        return self.ok(edits=[{"draft_id": line, **change}])

    def line(self, draft_id: str) -> dict[str, Any]:
        return next(x for x in self.lines() if x["draft_id"] == draft_id)

    def totals(self) -> Any:
        return self.rig.get(TOTALS, session_id=self.id)["data"]


def bare(account: str | None, status: Any) -> dict[str, Any]:
    """A statement's line as the store holds it, of what its status is read from: its postings and its date."""
    return {
        "draft_id": "d",
        "source_id": "s",
        "date": "2026-03-04",
        "anchor": {"account": CHECKING, "amount": "-1.00", "currency": "EUR"},
        "other": [{"account": account, "amount": "1.00", "currency": "EUR"}],
        "status": status,
    }


def turned(amount: str) -> str:
    return amount.removeprefix("-") if amount.startswith("-") else f"-{amount}"


def add(imp: Import, name: str, data: bytes) -> None:
    """Another file read into the import."""
    path = write(imp.tmp, data, name)
    imp.rig.ok("import.parse_file", {"request_id": uid(), "session_id": imp.id, "file": {"path": path}})
    imp.revision += 1


def decide(imp: Import, line: int, decision: str) -> Any:
    return imp.ok(decide={"draft_id": imp.ids[line], "decision": decision})
