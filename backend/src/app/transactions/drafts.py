"""The Transactions draft family of the one session store (A-transactions B.2.2 "Staged and kept drafts", J-D2, R2-T22,
B-J12, B-J13; shared-layer §2.8; TS8, S1012): its folder, statechart and line format, and the fold of a draft's lines
into its steps. Pure: the store (`app.platform.sessions`) keeps the files, `app.transactions.draft_operations` serves
them.

**On disk** a draft is a session of this family, `local/<key>/transactions-drafts/<draft_id>/`, with the store's files
(`edits.jsonl` appended once per applied stage call, its answer files, `session.json` replaced after each call; the
store's docstring): no sources, so no drafts file and no fold. Each stage call's line has one edit, on `TARGET`, whose
ops are `{"f": FORMAT, "add"?: [step], "remove"?: [step_id]}`: the steps it added, each with the id derived from the
call's request id (`app.transactions.steps.step_id`), and the ids it removed.

**The states:** `new` (before the first call), `open`, `proposed` (S1013, TS6: the window proposed the draft, and the
store holds that plan's id, B.2.3 "The lifetime rule"), and the end `discarded` (the folder is then removed). Events:
`staged`, `proposed`, `discarded`, and the settle's `reopened` and `settled` (S1066, TS18). **A proposed draft takes
no stage until this run proves what its plan did** (owner's policy A, 2026-12-18, as amended 2026-12-30: "Settle from
this run's proof (Rec.)"): a stage is `NotNow` (`DRAFT_PROPOSED`); a new propose of it, its discard and its settle are
decided by what this run knows of its plan's save (`app.transactions.draft_operations.proposed_save`): the settle
opens it again (`reopened`) only when the plan never saved, ends it (`discarded`) when the save landed, and changes
nothing on an open draft (`settled`). An AI app's draft is never proposed: its
propose drops it (B.2.2 "Release").

**The fold** (`steps_of`, the whole draft; `page_of`, one page): the lines in revision order; an added step goes to the
end, a removed id leaves (one already gone changes nothing). O(lines) per read (B.2.8: O(s) to read a draft back); a
page holds in memory its steps and the draft's ids, never the whole draft (S1012 RT-3/F2); a stage call stays O(1).

**The byte bound** (`app.platform.staged.MAX_DRAFT_BYTES`, 64 MiB; owner, 2026-12-18: "Fixed 64 MB cap is fine, go
ahead."): a stage whose line would take the draft's log past it is refused before anything is written
(`DRAFT_TOO_LARGE`), unless it only removes steps. A larger change is one "all matching" step, not each transaction
listed.

**A newer line format** (shared-layer §2.8, the rule S1006's RT-3 set): a line whose `f` is above `FORMAT` was written
by a newer Finzytrack (a step kind or shape this build does not know); the draft is refused as newer (`DraftNewer`),
never as damaged, so the window never offers to remove it as damaged; and a stage is refused when the draft's last
line is newer (checked in O(1); a newer line followed by a line of this format is not seen by a stage, only by a
read). A line of this format that does not read as this build writes it is damage (`DraftDamaged`, INV-22); a stage
after such a last line is refused too, while damage in an earlier line is found by a read only (a stage stays O(1)),
so such a stage is applied into a draft that `get` and a propose then refuse whole and the window's discard removes.
This covers the line format only: the store's own snapshot format (`session.json`'s `format`) above this build's
reads as damaged, the store's stated limit (shared-layer §2.8, S1006 RT-3), until the store's next shape change gives
it a newer refusal.

**The bound** (`app.platform.staged.BOUNDS`): the window one draft per workspace, each AI app one. **Release:** the
window's draft only by its discard (J-D2: never by age); an AI app's also when it has had no call for the plan store's
TTL, at any next create (`FAMILY.idle`; B.2.2 "Release": an agent's draft goes "after the plan store's TTL when no
propose comes"; the release at the workspace's close is this one, since a closed workspace's draft has no call; any
create, so a draft of a key the user deleted goes too, RT-5/F6).
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from typing import Any, Final

from pydantic import ValidationError

from app.platform.plans import PlanPolicy
from app.platform.sessions import Family
from app.platform.staged import Chart, Row
from app.transactions.steps import STEP_ID, Step, StepInput, step_id

__all__ = [
    "CHART",
    "FAMILY",
    "FOLDER",
    "FORMAT",
    "NAME",
    "TARGET",
    "DraftDamaged",
    "DraftNewer",
    "check_line",
    "line_ops",
    "page_of",
    "steps_of",
]

NAME: Final = "transactions-draft"
FOLDER: Final = "transactions-drafts"
TARGET: Final = "steps"
"""The one edit target of a draft's lines (the store's targets are free text; `d:`, `l:`, `p:` are Import's)."""
FORMAT: Final = 1
"""The line format this build writes and reads (the module's docstring, "A newer format")."""

CHART: Final = Chart(
    first="new",
    rows=(
        Row("new", "staged", "open"),
        Row("open", "staged", "open"),
        Row("open", "proposed", "proposed"),
        Row("open", "discarded", "discarded"),
        Row("proposed", "proposed", "proposed"),
        Row("proposed", "discarded", "discarded"),
        Row("proposed", "reopened", "open"),
        Row("open", "settled", "open"),
    ),
    ends=frozenset({"discarded"}),
    held=frozenset(),
)
"""The draft's statechart: one row per transition, a test per row (`tests/transactions/test_draft_family.py`)."""


def _no_fold(record: dict[str, Any], _ops: Any) -> dict[str, Any]:
    return record  # a draft has no sources: the store never folds it


FAMILY: Final = Family(name=NAME, folder=FOLDER, chart=CHART, fold=_no_fold, idle=PlanPolicy().ttl)


class DraftNewer(Exception):
    """A line of the draft was written by a newer Finzytrack (its format is above `FORMAT`)."""


class DraftDamaged(Exception):
    """A line of the draft does not read as this build writes it (INV-22)."""


def line_ops(request_id: str, append: Sequence[StepInput], remove: Sequence[str]) -> tuple[dict[str, Any], list[Step]]:
    """One stage call's edit ops and the steps it adds, each with its derived id."""
    added = [
        Step.model_validate({**s.model_dump(exclude_unset=True), "id": step_id(request_id, i)})
        for i, s in enumerate(append)
    ]
    ops: dict[str, Any] = {"f": FORMAT}
    if added:
        ops["add"] = [s.model_dump(mode="json", exclude_unset=True) | {"id": s.id} for s in added]
    if remove:
        ops["remove"] = list(remove)
    return ops, added


def steps_of(edits: Iterable[tuple[int, str, Any]]) -> list[Step]:
    """The draft's steps after its lines (the module's docstring, "The fold"); `DraftNewer` or `DraftDamaged`, as
    `page_of` answers them (a newer line is told before damage in any line: verifier r2, I-1)."""
    lines = list(edits)
    return page_of(lambda: iter(lines), 0, sys.maxsize)[0]


def page_of(log: Callable[[], Iterator[tuple[int, str, Any]]], start: int, count: int) -> tuple[list[Step], int]:
    """Steps `start` to `start + count` of the draft whose log `log` streams, and how many it holds, in two passes
    (S1012 RT-3/F2): the first reads every line's ids (the added and the removed), the second checks every step and
    keeps the page's. Memory: the ids and the page, never the whole draft; time: O(log). Every line is read and every
    step checked, so a draft is refused whole when any of it does not read (`DraftNewer`, `DraftDamaged`; INV-22), as
    `steps_of`."""
    added: set[str] = set()
    removed: set[str] = set()
    for _r, target, ops in log():
        adds, removes = _read(target, ops)
        for raw in adds:
            sid = raw.get("id") if isinstance(raw, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if not (isinstance(sid, str) and STEP_ID.fullmatch(sid)) or sid in added:
                raise DraftDamaged  # an id is given once (derived from a request id the store applies once)
            added.add(sid)
        removed.update(x for x in removes if x in added)
    page: list[Step] = []
    held = 0
    for _r, target, ops in log():
        for raw in _read(target, ops)[0]:
            step = _step(raw)
            if step.id in removed:
                continue
            if start <= held < start + count:
                page.append(step)
            held += 1
    return page, held


def check_line(edits: Iterable[tuple[str, Any]]) -> None:
    """One line's edits read and its steps checked (`DraftNewer`, `DraftDamaged`): a stage first reads the draft's last
    line this way, in O(1) (S1012 RT-4/F7, F8)."""
    for target, ops in edits:
        for raw in _read(target, ops)[0]:
            _step(raw)


def _step(raw: Any) -> Step:
    try:
        return Step.model_validate(raw)
    except ValidationError as e:
        raise DraftDamaged from e


def _read(target: str, ops: Any) -> tuple[list[Any], list[str]]:
    if target != TARGET or not isinstance(ops, dict):
        raise DraftDamaged
    line: dict[str, Any] = ops  # pyright: ignore[reportUnknownVariableType]
    f = line.get("f")
    if not isinstance(f, int) or isinstance(f, bool):
        raise DraftDamaged
    if f > FORMAT:
        raise DraftNewer
    if f != FORMAT or set(line) - {"f", "add", "remove"}:
        raise DraftDamaged
    adds = line.get("add", [])
    removes = line.get("remove", [])
    if not (isinstance(adds, list) and isinstance(removes, list)):
        raise DraftDamaged
    ids: list[Any] = removes  # pyright: ignore[reportUnknownVariableType]
    if not all(isinstance(x, str) and STEP_ID.fullmatch(x) for x in ids):
        raise DraftDamaged
    return adds, ids  # pyright: ignore[reportUnknownVariableType]
