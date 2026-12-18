"""The Transactions draft family of the one session store (A-transactions B.2.2 "Staged and kept drafts", J-D2, R2-T22,
B-J12, B-J13; shared-layer §2.8; TS8, S1012): its folder, statechart and line format, and the fold of a draft's lines
into its steps. Pure: the store (`app.platform.sessions`) keeps the files, `app.transactions.draft_operations` serves
them.

**On disk** a draft is a session of this family, `local/<key>/transactions-drafts/<draft_id>/`, with the store's files
(`edits.jsonl` appended once per applied stage call, its answer files, `session.json` replaced after each call; the
store's docstring): no sources, so no drafts file and no fold. Each stage call's line has one edit, on `TARGET`, whose
ops are `{"f": FORMAT, "add"?: [step], "remove"?: [step_id]}`: the steps it added, each with the id derived from the
call's request id (`app.transactions.steps.step_id`), and the ids it removed.

**The states:** `new` (before the first call), `open`, and the end `discarded` (the folder is then removed). Events:
`staged` and `discarded`. A draft whose steps were sent with a plan is held by TS6 and TS18 (`DRAFT_HELD`), which add
their rows here.

**The fold** (`steps_of`): the lines in revision order; an added step goes to the end, a removed id leaves (one already
gone changes nothing). O(lines) per read (B.2.8: O(s) to read a draft back); a stage call stays O(1).

**A newer format** (shared-layer §2.8, the rule S1006's RT-3 set): a line whose `f` is above `FORMAT` was written by a
newer Finzytrack (a step kind or shape this build does not know); the draft is refused as newer (`DraftNewer`), never as
damaged, so the window never offers to remove it as damaged. A line of this format that does not read as this build
writes it is damage (`DraftDamaged`, INV-22).

**The bound** (`app.platform.staged.BOUNDS`): the window one draft per workspace, each AI app one. **Release:** the
window's draft only by its discard (J-D2: never by age); an AI app's also when it has had no call for the plan store's
TTL, at that app's next create (`FAMILY.idle`; B.2.2 "Release": an agent's draft goes "after the plan store's TTL when
no propose comes"; the release at the workspace's close is this one, since a closed workspace's draft has no call).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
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
    "line_ops",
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
        Row("open", "discarded", "discarded"),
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
    """The draft's steps after its lines (the module's docstring, "The fold"); `DraftNewer` or `DraftDamaged`."""
    held: dict[str, Step] = {}
    gone: set[str] = set()
    for _r, target, ops in edits:
        adds, removes = _read(target, ops)
        for raw in adds:
            try:
                step = Step.model_validate(raw)
            except ValidationError as e:
                raise DraftDamaged from e
            if step.id in held or step.id in gone:
                raise DraftDamaged  # an id is given once (derived from a request id the store applies once)
            held[step.id] = step
        for sid in removes:
            if held.pop(sid, None) is not None:
                gone.add(sid)
    return list(held.values())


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
