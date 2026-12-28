"""The checker's stage 6, its SQL and BQL part (B-core B.3 stage 6, B.5; [RR-F1]; S2504, BC5b).

Each step whose `kind` is `sql` has its `sql` prepared on the build's schema-only database under the QueryRunner's
confinement and never run (`app.mirror.schema_only`): a refused statement is `SQL_REFUSED`, a mistake SQLite finds
`SQL_ERROR`, and a statement that reads another step, or that could not be judged for lack of memory, is the note
`SQL_UNCHECKED` (the run checks it: BL-2507, option (a)). Each step whose `kind` is `bql` has its `bql` held to the
allowlist (`app.recipes.core.bql`, `BQL_REFUSED`). Only the key the step's own `kind` names is code, as the scan reads
it (S2503 R2-F3); a step of the wrong shape is stage 2's, and SQL holding a `{{` (stage 3's error: SQL takes `:name`)
is stage 3's, both passed over here, so one mistake is said once.

It runs on the parsed value whatever stages 2 to 4 found. The database is built only when the recipe has an `sql` step,
once for the whole check, and closed before the check returns; nothing reads a workspace or opens a mirror (F1). B.1's
count limits bound the steps (at most 10,200) and the runner's length limit each statement.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Final, cast

from app.mirror.query import UserSql
from app.mirror.schema_only import Mistake, Refused, SchemaOnly, Unchecked
from app.recipes.core.bql import allowed
from app.recipes.core.issues import Code, Issue, Parts, issue

__all__ = ["stage6"]

READS_STEP: Final = "it reads another step"
NO_MEMORY: Final = "there was not enough memory to check it now"


def stage6(doc: dict[str, object], add: Callable[[Issue], None]) -> None:
    """Stage 6's SQL and BQL checks over `doc`'s steps (the module's docstring); each issue goes to `add`."""
    steps = list(_steps(doc))
    if not any(kind == "sql" for _, kind, _ in steps):
        for at, _, step in steps:
            _bql(at, step, add)
        return
    with SchemaOnly() as db:
        for at, kind, step in steps:
            if kind == "bql":
                _bql(at, step, add)
                continue
            sql = step.get("sql")
            if not isinstance(sql, str) or "{{" in sql:  # a token in SQL is stage 3's one issue, never repeated here
                continue
            inputs = [i for i in _list(step.get("inputs")) if isinstance(i, str)]
            place: Parts = (*at, "sql")
            match db.prepare(UserSql(sql), inputs):
                case None:
                    pass
                case Refused(what=what):
                    add(issue(Code.SQL_REFUSED, place, what=what))
                case Mistake(reason=reason):
                    add(issue(Code.SQL_ERROR, place, reason=reason.removesuffix(".")))
                case Unchecked(why=why):
                    add(issue(Code.SQL_UNCHECKED, place, why=READS_STEP if why == "reads_step" else NO_MEMORY))


def _bql(at: Parts, step: dict[str, object], add: Callable[[Issue], None]) -> None:
    bql = step.get("bql")
    if isinstance(bql, str) and not allowed(bql):
        add(issue(Code.BQL_REFUSED, (*at, "bql")))


def _steps(doc: dict[str, object]) -> Iterator[tuple[Parts, str, dict[str, object]]]:
    """Each step of kind `sql` or `bql` with its place, in the document's order: shared steps, then each widget's."""
    lists: list[tuple[Parts, object]] = [(("steps",), doc.get("steps"))]
    for i, widget in enumerate(_list(doc.get("widgets"))):
        if isinstance(widget, dict):
            lists.append((("widgets", i, "steps"), cast("dict[str, object]", widget).get("steps")))
    for at, value in lists:
        for j, step in enumerate(_list(value)):
            if isinstance(step, dict):
                one = cast("dict[str, object]", step)
                kind = one.get("kind")
                if kind in ("sql", "bql"):
                    yield (*at, j), cast("str", kind), one


def _list(value: object) -> list[object]:
    return cast("list[object]", value) if isinstance(value, list) else []
