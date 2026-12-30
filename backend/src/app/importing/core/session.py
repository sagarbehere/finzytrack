"""Import's stage family: its statechart and how an edit applies to a draft (A-import B.2 "The session", "Import's
statechart", JB-3, JB-20; S0307). Pure: the store (`app.platform.sessions`) keeps the files; the family over it is
declared in the slice's shell (`app.importing.session_family`; S1018: a core imports no store).

**The states** kept on disk: `created` (no line read yet), `reviewing`, `proposed` (a plan is held), `held` (an apply
named the plan and its outcome is not known), and the two ends, `committed` and `discarded`, whose session is then
removed. Reading a file and revalidating against a new ledger version are phases inside one call, never kept: such a
call is applied whole or not at all, so a crash never leaves a session "reading" (S0307 decision).

**The events:** `source_added` (a file read or rows staged: I4b, I6), `edited` (drafts.update, add_blank, a source
removed or read again, suggestions filled, a revalidation that changed something: I6, I9), `proposed`
(propose_commit, I8), `plan_gone` (the held plan is no longer in the plan store, `PLAN_UNKNOWN` or `PLAN_EXPIRED`:
back to reviewing with "Preview again", JB-20; constraint for I8, S1052: the session is marked `held` before the
apply is sent, since `PLAN_UNKNOWN` says `unknown` after a restart, so only a session never applied may go back to
reviewing; BL-1154), the plan's outcome as `changes.get` tells it (`applied`,
`not_applied`, `outcome_unknown`; I8) and `discarded`. A `held` session refuses a discard, the window's too (there is
no take-over: owner, 2026-12-12).

**A decision** (S1517, I6 part P3; BL-1542) is a line kept or left out, one line per edit: `decision: {decision, by,
match}` on the draft, `by` the caller who made it (for the save's record, I8) and `match` a digest of all the
candidates the line had then. It holds while the line has those candidates. Another status of the line, folded in when a
file is added, opens it again for good when its candidates are others, none, or not all read: its digest is dropped, so
only a decision takes the flag away, never a later file (fix round 1, V1; BL-1542 (4)).

**A line by hand** (S1526, I6 part P6) is a draft no source holds, made by one edit (`add`; `makes_draft`), its
`source_id` null. Its date, amount, account and currency are `own` edits, which a statement's line never takes, and each
is null until somebody states it; `remove` takes it out of every list for good (`listed`). `details` is what a line
needs while one of them, or a posting's amount or currency, is not stated: read from the line at each time, never
stored.

**A source's facts** (`Source.meta`) name its file as `SOURCE_NAME` (the file's name, never its path), shown in the
window's line about an AI's import (I4b writes it).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Final, Literal, cast

from app.domain.match import MatchKind, amount_text, kind_of
from app.platform.staged import Chart, Row

__all__ = [
    "CHART",
    "FOLDER",
    "SOURCE_NAME",
    "Filter",
    "canonical",
    "filters_of",
    "fold_draft",
    "kinds_known",
    "listed",
    "makes_draft",
    "match_digest",
    "postings_after",
    "set_fields",
    "shown_status",
]

Filter = Literal["review", "category", "details", "same_bank_id", "transfer_half", "possible_duplicate", "left_out"]
"""The filters of `import.drafts.list` (`needs`), and the chips' counts (`filters_of`)."""

FOLDER: Final = "import-sessions"
SOURCE_NAME: Final = "name"
"""The key of a source's file name in its facts (never a path: INV-23)."""

CHART: Final = Chart(
    first="created",
    rows=(
        Row("created", "source_added", "reviewing"),
        Row("created", "edited", "reviewing"),  # a hand line into a new import (add_blank, I6)
        Row("created", "discarded", "discarded"),
        Row("reviewing", "source_added", "reviewing"),
        Row("reviewing", "edited", "reviewing"),
        Row("reviewing", "proposed", "proposed"),
        Row("reviewing", "discarded", "discarded"),
        Row("proposed", "source_added", "reviewing"),  # T3: the plan is dropped, its preview no longer matches
        Row("proposed", "edited", "reviewing"),  # T3
        Row("proposed", "proposed", "proposed"),  # Preview again: a new plan replaces the old
        Row("proposed", "plan_gone", "reviewing"),  # JB-20
        Row("proposed", "applied", "committed"),
        Row("proposed", "not_applied", "reviewing"),
        Row("proposed", "outcome_unknown", "held"),
        Row("proposed", "discarded", "discarded"),
        Row("held", "applied", "committed"),
        Row("held", "not_applied", "reviewing"),
        Row("held", "outcome_unknown", "held"),
    ),
    ends=frozenset({"committed", "discarded"}),
    held=frozenset({"held"}),
)
"""Import's statechart: one row per transition, a test per row (`tests/importing/test_session_chart.py`)."""


def set_fields(fields: Mapping[str, Any]) -> dict[str, Any]:
    """The ops of an edit that sets a draft's fields."""
    return {"set": dict(fields)}


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def match_digest(match: Any) -> str:
    """A line's `status.match` as it is compared: the SHA-256 of its canonical JSON, without `kinds`. They follow from
    the candidates, which its `mark` stands for, so they say nothing more, and a build that keeps them opens no
    decision made without them (S1523). The other way round is a stated limit: S1522's build and those before it
    compare with them, so they read a decision made here on a line with a candidate as opened again. A candidate's
    amount is compared by its value: a line by hand's can be written another way, -3 or -3.00 (S1526 fix round 1)."""
    if isinstance(match, dict):
        match = {k: v for k, v in cast("dict[str, Any]", match).items() if k != "kinds"}
        match["candidates"] = [_by_value(c) for c in match.get("candidates") or ()]
    return hashlib.sha256(canonical(match).encode()).hexdigest()


def _by_value(candidate: dict[str, Any]) -> dict[str, Any]:
    if "amount" not in candidate:
        return candidate
    return {**candidate, "amount": amount_text(Decimal(candidate["amount"]))}  # exact: the amount as written (`plain`)


def kinds_known(match: Mapping[str, Any] | None) -> bool:
    """Whether every kind of match the line has is known: a build before S1523 kept none, and then a candidate past the
    five listed may be of a kind that no listed one is of."""
    return match is None or match.get("kinds") is not None


def makes_draft(ops: Any) -> bool:
    """Whether an edit adds a line by hand (`app.platform.sessions.Family.makes`)."""
    return isinstance(ops, dict) and "add" in ops


def listed(draft: Mapping[str, Any]) -> bool:
    """Whether a draft is a line of the import still: a line by hand that was removed is not."""
    return not draft.get("removed", False)


def _incomplete(draft: Mapping[str, Any]) -> bool:
    """Whether the line's date or any posting's amount or currency, or its own account, is not stated. A missing amount
    is never taken for the rest of the others (S1515, E13)."""
    own: Mapping[str, Any] = draft["anchor"]
    others: list[Mapping[str, Any]] = draft.get("other") or []
    amounts = any(p["amount"] is None or p["currency"] is None for p in (own, *others))
    return draft["date"] is None or own["account"] is None or amounts


def _kinds(match: Mapping[str, Any] | None) -> set[MatchKind]:
    """The kinds of match a line has: those kept, else those of the candidates it lists (`kinds_known`)."""
    if match is None:
        return set()
    kept: list[MatchKind] | None = match.get("kinds")
    return set(kept) if kept is not None else {kind_of(c["evidence"]) for c in match["candidates"]}


def shown_status(draft: Mapping[str, Any]) -> dict[str, Any]:
    """A draft's status as every answer and count reads it: its stored one, with the `decision` that holds (or null)
    and, once the line's candidates were others than those it was made about, `reopened`, what was decided then. A line
    kept needs no review, one left out needs nothing, and one opened again needs review. A flag a writer forgot is no
    clearance (S1521 fix round 1, RT-L3): a line with a candidate and no decision needs review, and one with a posting
    without an account needs a category, whatever its stored `needs` say; a stored flag stands beside them (a line
    flagged once whose candidates went away undecided; a category no longer open). `details` is never stored
    (`_incomplete`)."""
    status: Mapping[str, Any] = draft["status"]
    made: Mapping[str, Any] | None = draft.get("decision")
    holds = made is not None and made["match"] == match_digest(status["match"])
    decision = made["decision"] if made is not None and holds else None
    reopened = made["decision"] if made is not None and not holds else None
    held: list[str] = [*status["needs"]]
    others: list[Mapping[str, Any]] = draft.get("other") or []
    if "category" not in held and any(p.get("account") is None for p in others):
        held.insert(0, "category")
    if _incomplete(draft):
        held.insert(0, "details")
    needs = [n for n in held if n != "review"]
    if decision == "leave_out":
        needs = []
    elif decision is None and (reopened is not None or status["match"] is not None or "review" in held):
        needs.append("review")
    match: Mapping[str, Any] | None = status["match"]
    if match is not None and not kinds_known(match):
        status = {**status, "match": {**match, "kinds": None}}  # said, never left out of the answer
    return {**status, "needs": needs, "decision": decision, "reopened": reopened}


def filters_of(draft: Mapping[str, Any]) -> frozenset[Filter]:
    """The filters a line is under, over `shown_status`: `review` (flagged and not decided), `category` (a posting
    without an account), `details` (a date, amount, account or currency nobody stated), each kind of match it has,
    decided or not (`same_bank_id`, `transfer_half`, `possible_duplicate`; the owner, 2026-12-30: "every matching chip,
    keep decided lines"; S1523) and `left_out`. A line left out needs nothing, so it is under none of the first three.
    The one place that says so: the filter, the chips' counts and the footer's counts all read it, so no line is counted
    and not listed (S1521; the Save gate, I8, reads it too). **Of lines only:** a row of a file that could not be read
    is no line, is under no filter, and still blocks Save (A-import Part A item 1), so no line under `review` or
    `category` never means that an import can be saved."""
    status = shown_status(draft)
    under: set[Filter] = {*status["needs"], *_kinds(status["match"])}
    if status["decision"] == "leave_out":
        under.add("left_out")
    return frozenset(under)


def fold_draft(draft: dict[str, Any], ops: Any) -> dict[str, Any]:
    """One edit's ops applied to a draft (the fold keyed by edit target); a draft's own id is never changed:

    - `add` makes a line by hand, of the fields it states;
    - `own` sets a line by hand's date and its own posting's account, amount and currency (null: not stated), and
      `remove` takes it out (`listed`); neither changes a statement's line, and no other posting follows its amount;
    - `set` replaces the fields it names. The first one of a statement line's payee or narration keeps the two as read
      beside them (`as_read`), which matching reads (`app.importing.matching.earlier_line`; S1516, E15);
    - `account` is the category (null: none), on the one posting beside the statement's own; a draft with several
      keeps them (the operation refuses that edit). `needs` has `category` while a posting has no account;
    - `postings`: the postings beside the line's own, changed, added and removed (`postings_after`);
    - `tags`, `links`: names removed and added, the others kept in their order;
    - `decide` is a decision `{decision, by}`, kept with a digest of the candidates the line lists at this edit;
      `undecided` takes the one there is away. `needs` stays the matcher's: `shown_status` reads the two together."""
    if not isinstance(ops, dict):
        return draft
    given = cast("dict[str, Any]", ops)
    if "add" in given and "source_id" not in draft:
        return {**given["add"], "draft_id": draft.get("draft_id")}
    out = dict(draft)
    if draft.get("source_id") is None:
        own = dict(given.get("own") or {})
        if "date" in own:
            out["date"] = own.pop("date")
        if own:
            out["anchor"] = {**draft["anchor"], **own}
        if given.get("remove"):
            out["removed"] = True
    fields: Any = given.get("set")
    if isinstance(fields, dict):
        named = cast("dict[str, Any]", fields)
        if draft.get("source_id") and "as_read" not in draft and ("payee" in named or "narration" in named):
            out["as_read"] = {"payee": draft.get("payee"), "narration": draft.get("narration")}
        out.update({k: v for k, v in named.items() if k != "draft_id"})
        made: Any = out.get("decision")
        if made is not None and "status" in named:
            match = out["status"]["match"]
            if match_digest(match) != made["match"] or (match is not None and not match["total_exact"]):
                out["decision"] = {**made, "match": None}
    for key in ("tags", "links"):
        change: Any = given.get(key)
        if isinstance(change, dict):
            out[key] = _names(out.get(key) or [], cast("dict[str, list[str]]", change))
    others: Any = out.get("other")
    if "account" in given and isinstance(others, list) and len(cast("list[Any]", others)) == 1:
        _put_others(out, [{**others[0], "account": given["account"]}])
    if "postings" in given:
        _put_others(out, postings_after(cast("list[dict[str, Any]]", others), given["postings"]))
    decide: Any = given.get("decide")
    if isinstance(decide, dict):
        asked = cast("dict[str, Any]", decide)
        out.pop("decision", None)
        if asked["decision"] != "undecided":
            out["decision"] = {**asked, "match": match_digest(out["status"]["match"])}
    return out


def _put_others(out: dict[str, Any], others: list[dict[str, Any]]) -> None:
    """The postings beside the line's own, and whether one of them still needs a category."""
    status: dict[str, Any] = out.get("status") or {}
    needs = [n for n in status.get("needs") or () if n != "category"]
    lacks = any(p["account"] is None for p in others)
    out["other"] = others
    out["status"] = {**status, "needs": ["category", *needs] if lacks else needs}


def postings_after(others: list[dict[str, Any]], edits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The postings beside a line's own after `edits` (`{index, set}`, `{remove: index}`, `{add, at?}`). They are
    numbered from 1 (0 is the line's own), and every index and `at` is a place among `others` as they are given,
    whatever else the call changes (S1515, E12): a posting is added before the one at `at`, or last, those of one place
    in the call's order."""
    last = len(others) + 1
    changed = {e["index"]: e["set"] for e in edits if "index" in e}
    gone = {e["remove"] for e in edits if "remove" in e}
    out: list[dict[str, Any]] = []
    for place in range(1, last + 1):
        out.extend(e["add"] for e in edits if "add" in e and e.get("at", last) == place)
        if place < last and place not in gone:
            out.append({**others[place - 1], **changed.get(place, {})})
    return out


def _names(held: list[str], change: Mapping[str, list[str]]) -> list[str]:
    removed = set(change.get("remove") or ())
    return list(dict.fromkeys([*(n for n in held if n not in removed), *(change.get("add") or ())]))
