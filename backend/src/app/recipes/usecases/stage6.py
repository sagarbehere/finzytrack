"""The checker's stage 6, its SQL and BQL part (B-core B.3 stage 6, B.5; [RR-F1]; S2504, BC5b).

Each step whose `kind` is `sql` has its whole `sql` prepared on the build's schema-only database under the QueryRunner's
confinement and never run, in a process of its own bounded in time and memory (`app.mirror.prepare_apart`, on
`app.mirror.schema_only`): a refused statement is `SQL_REFUSED`, a mistake SQLite finds `SQL_ERROR`, and a statement
that is not judged here is the note `SQL_UNCHECKED`, which says why: it reads another step (the run checks it: BL-2507,
option (a)), checking it needs more memory or more time than a check may use, or the check stopped before it. Each step
whose `kind` is `bql` has its `bql` held to the allowlist (`app.recipes.core.bql`, `BQL_REFUSED`). Only the key the
step's own `kind` names is code, as the scan reads it (S2503 R2-F3); a step of the wrong shape is stage 2's, and SQL
holding a `{{` (stage 3's error: SQL takes `:name`) is stage 3's, both passed over here, so one mistake is said once.

It runs on the parsed value whatever stages 2 to 4 found. The statements of one check go to one child process, started
only when the recipe has an `sql` step, and every child has ended before the check returns; nothing reads a workspace
or opens a mirror (F1). B.1's count limits bound the steps (at most 10,200), the runner's length limit each statement,
and `PrepareBudget` their time and memory. A refusal's words end with why, so a long one is cut in its middle (I3).
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Final, cast

from app.mirror.apart import SqlChildren
from app.mirror.prepare_apart import Statement, prepare_apart
from app.mirror.query import UserSql
from app.mirror.schema_only import Mistake, Passed, Prepared, Refused, Unchecked, Why
from app.recipes.core.bql import allowed
from app.recipes.core.issues import Code, Each, Issue, Parts, cut_middle, issue, plainly

__all__ = ["LOAD_FREE", "gate_issue", "stage6"]

READS_STEP: Final = "it reads another step"
NO_STEPS_YET: Final = "it reads another step, which does not work yet in this version of Finzytrack"
NEEDS_MEMORY: Final = "it is too large, or checking it needs more memory than a check may use"
NEEDS_TIME: Final = "checking it took longer than a check may take"
NOT_CHECKED: Final = "the check stopped before it"
LOAD_FREE: Final = (READS_STEP, NEEDS_MEMORY)
"""Why a statement is left unchecked at every check, however busy the machine is."""


def stage6(
    doc: dict[str, object], add: Callable[[Issue], None], children: SqlChildren | None = None, each: Each = plainly
) -> dict[Parts, Prepared]:
    """Stage 6's SQL and BQL checks over `doc`'s steps (the module's docstring); each issue goes to `add`, in the
    document's order. Answers what the gate said of each `sql` step's statement, by the step's place (S2514): the run
    gives SQLite only a `Passed`. A shared step's statement is prepared first, then each widget's first, then each one's
    second, and so on: a widget of many costly ones uses up the check's time after the others' (S2524)."""
    steps = _steps(doc, each)
    statements: dict[Parts, Statement] = {}
    for at, kind, step in steps:
        if kind == "sql" and (sql := _sql(step)) is not None:
            statements[at] = (UserSql(sql), [i for i in _list(step.get("inputs")) if isinstance(i, str)])
    order = sorted(statements, key=lambda at: (len(at), at[-1]))
    answers = prepare_apart([statements[at] for at in order], children) if order else []
    gate = dict(zip(order, answers, strict=True))
    for at, kind, step in steps:
        if kind == "bql":
            _bql(at, step, add)
            continue
        judged = gate.get(at)
        if judged is None:
            continue
        if isinstance(judged, Unchecked):
            add(issue(Code.SQL_UNCHECKED, (*at, "sql"), why=_words(judged.why)))
        elif not isinstance(judged, Passed):
            add(gate_issue(judged, at))
    return gate


def gate_issue(judged: Refused | Mistake | Unchecked | None, at: Parts) -> Issue:
    """Why the statement of the step at `at` does not run, an error on what reads it: the check's own words for a
    refusal and a mistake (BL-2510), and why for a statement it left (BL-2511; None: the gate has no answer)."""
    place: Parts = (*at, "sql")
    match judged:
        case Refused(what=what):
            return issue(Code.SQL_REFUSED, place, what=cut_middle(what))
        case Mistake(reason=reason):
            return issue(Code.SQL_ERROR, place, reason=reason.removesuffix("."))
        case Unchecked(why="reads_step"):
            return issue(Code.SQL_REFUSED, place, what=NO_STEPS_YET)
        case Unchecked(why="needs_memory"):
            return issue(Code.SQL_REFUSED, place, what=NEEDS_MEMORY)
        case Unchecked(why="needs_time"):
            return issue(Code.SQL_REFUSED, place, what=f"{NEEDS_TIME}; try again")
        case _:
            return issue(Code.SQL_REFUSED, place, what=f"{NOT_CHECKED}; try again")


def _words(why: Why) -> str:
    match why:
        case "reads_step":
            return READS_STEP
        case "needs_memory":
            return NEEDS_MEMORY
        case "needs_time":
            return NEEDS_TIME
        case "not_checked":
            return NOT_CHECKED


def _sql(step: dict[str, object]) -> str | None:
    """The step's SQL to prepare: a text without a token (a token in SQL is stage 3's one issue, never repeated)."""
    sql = step.get("sql")
    return sql if isinstance(sql, str) and "{{" not in sql else None


def _bql(at: Parts, step: dict[str, object], add: Callable[[Issue], None]) -> None:
    bql = step.get("bql")
    if isinstance(bql, str) and not allowed(bql):
        add(issue(Code.BQL_REFUSED, (*at, "bql")))


type Step = tuple[Parts, str, dict[str, object]]


def _steps(doc: dict[str, object], each: Each) -> list[Step]:
    """Each step of kind `sql` or `bql` with its place, in the document's order: shared steps, then each widget's."""
    out: list[Step] = []

    def add(at: Parts, step: object) -> None:
        if isinstance(step, dict):
            one = cast("dict[str, object]", step)
            kind = one.get("kind")
            if kind in ("sql", "bql"):
                out.append((at, cast("str", kind), one))

    def widget(at: Parts, value: object) -> None:
        if isinstance(value, dict):
            for j, step in enumerate(_list(cast("dict[str, object]", value).get("steps"))):
                add((*at, "steps", j), step)

    for i, step in enumerate(_list(doc.get("steps"))):
        each(("steps", i), partial(add, ("steps", i), step))
    for i, value in enumerate(_list(doc.get("widgets"))):
        each(("widgets", i), partial(widget, ("widgets", i), value))
    return out


def _list(value: object) -> list[object]:
    return cast("list[object]", value) if isinstance(value, list) else []
