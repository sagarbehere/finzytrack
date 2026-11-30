"""The decision log's two lines (S0192; `design/specs/engine-jobs.md` §12; ADR-0064, ADR-0068 D7; INV-23).

`sched.input` before each step of the scheduler's table (`app.platform.engine_jobs.queue.transition`): the event's
type and its fields; `sched.decision` after it: one line per effect, in order (`effects` how many, `at` its place),
or one line with `effects: 0` when the step has none. Both carry the table, its version and the scheduler's step
number (`seq`), so a step's lines are read together. An engine decision a reply carries (`app.platform.engine.Decision`)
is a `sched.input` line with its own table (`engine.<name>`), version, output and inputs, written before the job acts
on the reply.

The encoder is generic (`fields_of`): a queue event or effect is a frozen dataclass of scalars, flattened with its
nested dataclasses (a `Submit`'s spec, a `Start`'s job, a `QuitAnyway`'s facts); `id` and `job_id` are written as
`job`, `key` as `workspace`; a `bool` as `yes` or `no` (the redactor writes no bool). What is written is decided by the
registry (`app.platform.observability.events.SCHED_INPUT`, `SCHED_DECISION`) and the default-deny redactor
(`app.platform.observability.redaction`): a field the registry does not declare is counted, never written; a value
that does not fit its field's kind is redacted by its type. The encoder never decides what is safe.

The callers (`app.platform.engine_jobs.scheduler`) catch what these raise: a lost line never stops a step, its effects
or a job.
"""

from __future__ import annotations

import dataclasses
from typing import Final

from app.platform.engine import Decision
from app.platform.engine_jobs.queue import TABLE_VERSION, Effect, Event, JobKind
from app.platform.observability import EventSink
from app.platform.observability.events import SCHED_DECISION, SCHED_ENGINE_INPUTS, SCHED_INPUT

TABLE: Final = "queue"
RENAMES: Final = (("id", "job"), ("job_id", "job"), ("key", "workspace"))
"""A field's name in the lines where it differs from the dataclass's."""


def fields_of(value: object) -> dict[str, object]:
    """The flat fields of a queue event or effect (nested dataclasses followed, renames applied, booleans as words)."""
    out: dict[str, object] = {}
    for f in dataclasses.fields(value):  # pyright: ignore[reportArgumentType] (a table member is a dataclass)
        v = getattr(value, f.name)
        if dataclasses.is_dataclass(v) and not isinstance(v, type):
            out.update(fields_of(v))
        else:
            out[renamed(f.name)] = _scalar(v)
    return out


def renamed(name: str) -> str:
    """A dataclass field's name in the lines."""
    for old, new in RENAMES:
        if name == old:
            return new
    return name


def _scalar(value: object) -> object:
    if isinstance(value, bool):
        return "yes" if value else "no"
    return value


def log_input(log: EventSink, seq: int, event: Event) -> None:
    """The step's input line, written before the step."""
    log(
        SCHED_INPUT, **{**fields_of(event), "table": TABLE, "version": TABLE_VERSION, "seq": seq, "input": _name(event)}
    )


def log_decision(log: EventSink, seq: int, effects: tuple[Effect, ...]) -> None:
    """The step's decision lines, written after the step and before its effects are carried out."""
    step = {"table": TABLE, "version": TABLE_VERSION, "seq": seq, "effects": len(effects)}
    if not effects:
        log(SCHED_DECISION, **step)
        return
    for at, effect in enumerate(effects):
        log(SCHED_DECISION, **{**fields_of(effect), **step, "at": at, "effect": _name(effect)})


def log_engine(log: EventSink, job: int, kind: JobKind, decision: Decision) -> None:
    """An engine decision's input line, written when the reply arrives, before the job sees it. Only the engine's own
    input fields (`SCHED_ENGINE_INPUTS`) keep their names: any other input, one named like a field of the table's own
    (`seq`, `workspace`, ...) included, is put under a name no event declares, so it is counted, never written."""
    inputs = {_engine_name(str(k)): _scalar(v) for k, v in decision.inputs.items()}
    own = {
        "table": decision.table,
        "version": decision.version,
        "input": "Decision",
        "job": job,
        "kind": kind,
        "output": decision.output,
    }
    log(SCHED_INPUT, **{**inputs, **own})


def _engine_name(key: str) -> str:
    return key if key in SCHED_ENGINE_INPUTS else f"engine.{key}"


def _name(value: object) -> str:
    return type(value).__name__
