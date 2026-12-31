"""Whether an `import.drafts.update` fits each line it reaches, and the line after it (A-import B.2; S1516, S1526, I6
parts P2 and P6). Pure: the operation (`app.importing.operations`) gives the lines, asks the ledger about accounts and
currencies, and refuses the whole call for the first kind of fault found.

- A statement's line keeps its date, account, amount and currency, and is never removed (`read_only`).
- A category given alone goes to a line with one posting besides its own (`several`).
- Every posting named is there, and one stays besides the line's own.
- No posting besides the line's own is on the line's own account, which would put both sides on it.
- An amount the call gives, or gives a currency, has no more decimals than the currency has.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from app.domain.errors import Issue
from app.domain.minor_units import fits_minor_unit, minor_unit
from app.importing.core.session import fold_draft
from app.importing.edits import Change, UpdateDrafts

__all__ = ["Judge"]


class Judge:
    """The lines of one call, judged one at a time (the module's docstring); what does not fit is gathered."""

    def __init__(self, inp: UpdateDrafts, change: Change) -> None:
        self._change = change
        self._edits = {e.draft_id: (f"/edits/{i}", e) for i, e in enumerate(inp.edits or ())}
        self.read_only: list[tuple[str, str]] = []
        self.several: list[str] = []
        self.issues: list[Issue] = []

    def after(self, draft: dict[str, Any]) -> dict[str, Any] | None:
        """The line after the call, or None when the call does not reach it."""
        draft_id: str = draft["draft_id"]
        ops = self._change.of(draft_id)
        if ops is None:
            return None
        at, edit = self._edits.get(draft_id, ("/scope", None))
        if draft["source_id"] is not None and edit is not None and (field := edit.read_only()) is not None:
            self.read_only.append((draft_id, field))
        if "account" in ops and len(draft["other"]) != 1:
            self.several.append(draft_id)
        if not self._places(at, ops, len(draft["other"])):
            return draft
        after = fold_draft(draft, ops)
        if not after["other"]:
            self._issue(f"{at}/postings", "a line keeps one posting besides its own")
        self._sides(at, ops, after)
        self._decimals(at, ops, draft, after)
        return after

    def _issue(self, path: str, why: str) -> None:
        self.issues.append(Issue(path, why))

    def _places(self, at: str, ops: Mapping[str, Any], held: int) -> bool:
        """Whether every place the call names is one of the line's."""
        fits = True
        for j, p in enumerate(ops.get("postings") or ()):
            for name, last in (("index", held), ("remove", held), ("at", held + 1)):
                if p.get(name, 1) > last:
                    why = f"the line had {held} posting(s) besides its own when you read it"
                    self._issue(f"{at}/postings/{j}/{name}", why)
                    fits = False
        return fits

    def _sides(self, at: str, ops: Mapping[str, Any], after: Mapping[str, Any]) -> None:
        own: str | None = after["anchor"]["account"]
        if own is None:
            return
        before = len(self.issues)
        if ops.get("account") == own:
            why = "this is the statement account of line {}, so it cannot be the line's category"
            self._issue(f"{at}/set/account", why.format(after["draft_id"]))
        for j, p in enumerate(ops.get("postings") or ()):
            for name in ("set", "add"):
                if p.get(name, {}).get("account") == own:
                    why = "this is the line's own account, which would put both sides on it"
                    self._issue(f"{at}/postings/{j}/{name}/account", why)
        moved = "account" in ops.get("own", {})
        if moved and len(self.issues) == before and any(p["account"] == own for p in after["other"]):
            self._issue(f"{at}/set/anchor_account", "another posting of the line is on this account")

    def _decimals(self, at: str, ops: Mapping[str, Any], draft: Mapping[str, Any], after: Mapping[str, Any]) -> None:
        own = ops.get("own", {})
        self._fits(f"{at}/set", own, after["anchor"])
        for j, p in enumerate(ops.get("postings") or ()):
            if "add" in p:
                self._fits(f"{at}/postings/{j}/add", p["add"], p["add"])
            elif "index" in p:
                self._fits(f"{at}/postings/{j}/set", p["set"], {**draft["other"][p["index"] - 1], **p["set"]})

    def _fits(self, at: str, given: Mapping[str, Any], posting: Mapping[str, Any]) -> None:
        """Judged only when the call gives the amount or the currency: what a statement says is not the call's fault."""
        amount, currency = posting["amount"], posting["currency"]
        if amount is None or currency is None or not {"amount", "currency"} & given.keys():
            return
        if not fits_minor_unit(Decimal(amount), minor_unit(currency)):  # exact: the draft's amount text (`plain`)
            name = "amount" if given.get("amount") is not None else "currency"
            self._issue(f"{at}/{name}", "the amount has more decimals than its currency has")
