"""The decision log's two lines (`app.platform.engine_jobs.decision_log`; S0192; engine-jobs §12; ADR-0064, ADR-0068 D7;
INV-23).

`sched.input` before each step of the scheduler's table (the event) and `sched.decision` after it (its effects, in
order); an engine decision a reply carries is a `sched.input` line with its table `engine.<name>`. Every value goes
through the default-deny redactor (ARCHITECTURE.md §6A.3): what the lines may hold is decided by the registry's
declared fields, never by the encoder. The expectations come from §12 ("the event: job id and kind, waited-for or
background, the workspace's id (never its path), outcome names, counts ...; never a path, file name, amount or hash
value"), not from the code.

The population claim, "every queue event and effect is encoded", is checked against the table's own union types
(`queue.Event`, `queue.Effect`, read with `typing.get_args`), so a new member without its declaration fails here.
"""

from __future__ import annotations

import dataclasses
import json
import threading
import types
import typing
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal, get_args, get_origin, get_type_hints, override

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.platform.clock import FrozenClock
from app.platform.engine import Decision, EngineEvent, EngineFailure, EngineRefusal
from app.platform.engine_jobs import decision_log
from app.platform.engine_jobs import queue as q
from app.platform.engine_jobs.queue import (
    TABLE_VERSION,
    Boot,
    EndEngine,
    Job,
    JobSpec,
    QueuePolicy,
    QueueState,
    QuitAnyway,
    QuitFacts,
    Refused,
    Start,
    Submit,
    transition,
)
from app.platform.engine_jobs.scheduler import Done, EngineJobs, JobContext, JobTicket, WorkResult
from app.platform.observability import EventLog, Field, Kind, LogContext, Roots
from app.platform.observability.events import (
    JOB_INTERNAL_ERROR,
    SCHED_DECISION,
    SCHED_ENGINE_INPUTS,
    SCHED_INPUT,
    Event,
)
from tests.platform.engine_queue_support import events_for
from tests.platform.fake_job_engine import FakeEngine

AT = datetime(2026, 11, 30, 9, 0, 0, tzinfo=UTC)
W1 = "0123456789abcdef"  # a registry key's shape: 16 lower-case hex digits
POLICY = QueuePolicy(max_queued=4)
DEADLINE = 20.0
MARKERS = ("<text", "<untrusted", "<money", "<secret", "<path", "<number", "<value", "<bytes")

# What must never reach the file (INV-23): none fits a kind the two lines declare.
PATH = "/srv/finance/main.beancount"
FILE = "main.beancount"
ACCOUNT = "Assets:Bank:Checking"
PAYEE = "ACME Groceries Ltd"
AMOUNT = "1234.56"
HASH = "ab12" * 16  # a hash value's shape: 64 hex digits, starting with a letter
CURRENCY = "INR"
DATE = "2019-03-14"  # not the frozen clock's date, which every line's `ts` holds
LEAKS = (PATH, "/srv/finance", FILE, "beancount", ACCOUNT, "Assets", PAYEE, "ACME", AMOUNT, HASH, CURRENCY, DATE)


class Logs:
    """A real `EventLog` in a temp app folder, and the lines it wrote."""

    def __init__(self, root: Path) -> None:
        app, cache = root / "local", root / "cache"
        (app / "logs").mkdir(parents=True)
        cache.mkdir()
        self.path = app / "logs" / "finzytrack.jsonl"
        self.log = EventLog(
            self.path,
            context=LogContext(session_id="test-session-0001", app_version="0.4.0.dev0"),
            clock=FrozenClock(AT),
            roots=Roots(app, cache),
        )

    def text(self) -> str:
        return self.path.read_text(encoding="utf-8") if self.path.exists() else ""

    def lines(self) -> list[dict[str, object]]:
        return [json.loads(line) for line in self.text().splitlines()]


@pytest.fixture
def logs(tmp_path: Path) -> Iterator[Logs]:
    out = Logs(tmp_path)
    yield out
    out.log.close()


def assert_no_leak(text: str) -> None:
    for leak in LEAKS:
        assert leak not in text, f"{leak!r} reached the log: {text}"


# -- The population: every member of the table's unions has its declaration ---------------------------------------


def members(union: object) -> tuple[type, ...]:
    """The members of a `type X = A | B | ...` alias: the inventory, read from the table's own types."""
    value = typing.cast("typing.TypeAliasType", union).__value__
    return tuple(typing.cast("type", m) for m in get_args(value))


def _resolve(annotation: object) -> object:
    while isinstance(annotation, typing.TypeAliasType):
        annotation = annotation.__value__
    return annotation


def attributes(cls: type) -> dict[str, object]:
    """The fields a member writes, as the encoder flattens them: nested dataclasses followed, its renames applied."""
    out: dict[str, object] = {}
    for name, annotation in get_type_hints(cls).items():
        resolved = _resolve(annotation)
        if isinstance(resolved, type) and dataclasses.is_dataclass(resolved):
            out.update(attributes(resolved))
        else:
            out[decision_log.renamed(name)] = resolved
    return out


def kind_fits(annotation: object, field: Field) -> bool:
    """Whether every value of `annotation` is written as itself under `field`'s kind (the redactor's rules)."""
    annotation = _resolve(annotation)
    origin = get_origin(annotation)
    if origin in (types.UnionType, typing.Union):
        return all(arg is type(None) or kind_fits(arg, field) for arg in get_args(annotation))
    if origin is Literal:
        return field.kind is Kind.ENUM and set(get_args(annotation)) <= field.values
    if annotation is bool:
        return field.kind is Kind.ENUM and field.values == frozenset({"yes", "no"})
    if annotation is int:
        return field.kind in (Kind.COUNT, Kind.ID)
    if annotation is str:
        return field.kind is Kind.ID
    return False


def _declared(event: Event) -> dict[str, Field]:
    return {f.name: f for f in event.fields}


@pytest.mark.inv("INV-23")
@pytest.mark.parametrize(
    ("union", "line", "name_field"),
    [(q.Event, SCHED_INPUT, "input"), (q.Effect, SCHED_DECISION, "effect")],
    ids=["events", "effects"],
)
def test_every_member_of_the_tables_unions_is_declared_with_fitting_kinds(
    union: object, line: Event, name_field: str
) -> None:
    """Built by behaviour: the members are the union's, not a list kept here. A member whose name is not a value of
    the line's name field, or a field it writes that is not declared with a kind its type fits, fails."""
    declared = _declared(line)
    found = members(union)
    assert len(found) == len(set(found)) > 0
    assert {m.__name__ for m in found} <= declared[name_field].values, "a member's name is not declared"
    reserved = {"table", "version", "seq", name_field, "effects", "at"}
    for member in found:
        for name, annotation in attributes(member).items():
            assert name not in reserved, f"{member.__name__}.{name} would overwrite a field of the line"
            assert name in declared, f"{member.__name__}.{name} is not a declared field of {line.name}"
            assert kind_fits(annotation, declared[name]), f"{member.__name__}.{name}: {annotation} vs {declared[name]}"


def test_the_inventory_counts() -> None:
    """The counts the hand-off records (S0192): 24 events and 20 effects at table version 12."""
    assert TABLE_VERSION == 12
    assert len(members(q.Event)) == 24
    assert len(members(q.Effect)) == 20
    assert set(members(q.Event)) == set(q.EVENTS)


def test_a_member_added_without_its_declaration_is_caught() -> None:
    """The check above is not vacuous: a made-up member with an undeclared name and an undeclared field fails it."""

    @dataclasses.dataclass(frozen=True)
    class Teleported:
        job_id: int
        destination: str

    declared = _declared(SCHED_INPUT)
    assert Teleported.__name__ not in declared["input"].values
    assert "destination" not in declared
    assert attributes(Teleported) == {"job": int, "destination": str}


def test_the_engines_inputs_are_declared_and_never_share_a_name_with_the_tables_fields() -> None:
    """An engine decision writes its declared inputs only; none may be named like a field a queue event writes, or the
    engine could pass its input for the table's own fact."""
    declared = _declared(SCHED_INPUT)
    assert declared.keys() >= SCHED_ENGINE_INPUTS
    queue_names = {n for m in members(q.Event) for n in attributes(m)} | {"table", "version", "seq", "input", "output"}
    assert not SCHED_ENGINE_INPUTS & queue_names
    assert {f.name for f in SCHED_INPUT.fields} == queue_names | SCHED_ENGINE_INPUTS  # nothing declared unused


def test_the_queue_literals_and_the_lines_enums_are_held_equal() -> None:
    sin, sdec = _declared(SCHED_INPUT), _declared(SCHED_DECISION)
    kinds = frozenset(get_args(q.JobKind.__value__))
    owners = frozenset(get_args(q.Owner.__value__))
    assert sin["kind"].values == sdec["kind"].values == kinds
    assert sin["owner"].values == sdec["owner"].values == owners
    assert sdec["reason"].values == frozenset(get_args(q.EndReason.__value__))
    assert sdec["code"].values == frozenset(get_args(q.RefusalCode.__value__))
    assert sdec["why"].values == frozenset(get_args(q.NoEngineWhy.__value__))
    assert sin["input"].values == {m.__name__ for m in members(q.Event)} | {"Decision"}
    assert sdec["effect"].values == {m.__name__ for m in members(q.Effect)}
    written = {n for m in members(q.Effect) for n in attributes(m)}
    assert set(sdec) == written | {"table", "version", "seq", "effects", "at", "effect"}  # nothing declared unused


# -- The encoder ----------------------------------------------------------------------------------------------------


def test_an_events_fields_are_flat_with_its_nested_spec_and_booleans_as_yes_or_no() -> None:
    spec = JobSpec(kind="save", workspace=W1, waited_for=True, confirmed=True, owner="user")
    assert decision_log.fields_of(Submit(spec)) == {
        "kind": "save",
        "workspace": W1,
        "waited_for": "yes",
        "confirmed": "yes",
        "owner": "user",
    }
    facts = QuitFacts(saving=True, waiting=2, recovering=False, making=1)
    assert decision_log.fields_of(QuitAnyway(facts)) == {"saving": "yes", "waiting": 2, "recovering": "no", "making": 1}
    assert decision_log.fields_of(Boot()) == {}


def test_an_effects_job_is_flattened_and_its_id_named_job() -> None:
    job = Job(7, "preview", W1, True, False, "user", False)
    assert decision_log.fields_of(Start(job, reuse=True, engine=3)) == {
        "job": 7,
        "kind": "preview",
        "workspace": W1,
        "waited_for": "yes",
        "confirmed": "no",
        "owner": "user",
        "requester_present": "no",
        "reuse": "yes",
        "engine": 3,
    }
    assert decision_log.fields_of(Refused("WORKSPACE_NOT_OPEN", switching=True)) == {
        "code": "WORKSPACE_NOT_OPEN",
        "switching": "yes",
    }
    assert decision_log.fields_of(EndEngine("quit_anyway")) == {"reason": "quit_anyway"}


def test_a_step_writes_its_input_then_one_line_per_effect(logs: Logs) -> None:
    spec = JobSpec(kind="preview", workspace=W1, waited_for=True, confirmed=False, owner="user")
    state = QueueState(open_workspace=W1, engine_lock="free")
    event = Submit(spec)
    step = transition(POLICY, state, event)
    decision_log.log_input(logs.log, 5, event)
    decision_log.log_decision(logs.log, 5, step.effects)
    lines = logs.lines()
    assert [ln["event"] for ln in lines] == ["sched.input"] + ["sched.decision"] * len(step.effects)
    head = lines[0]
    assert head["level"] == "debug"
    assert (head["table"], head["version"], head["seq"]) == ("queue", TABLE_VERSION, 5)
    assert (head["input"], head["kind"], head["owner"], head["waited_for"]) == ("Submit", "preview", "user", "yes")
    assert head["workspace"] == W1
    assert [ln["effect"] for ln in lines[1:]] == [type(e).__name__ for e in step.effects]
    assert [ln["at"] for ln in lines[1:]] == list(range(len(step.effects)))
    assert {ln["effects"] for ln in lines[1:]} == {len(step.effects)}
    assert all(ln["seq"] == 5 for ln in lines)
    assert lines[1]["effect"] == "Queued"
    queued = step.effects[0]
    assert isinstance(queued, q.Queued)
    assert lines[1]["job"] == queued.job.id


def test_a_step_with_no_effects_writes_one_decision_line_saying_so(logs: Logs) -> None:
    decision_log.log_decision(logs.log, 9, ())
    (line,) = logs.lines()
    assert line["event"] == "sched.decision"
    assert line["effects"] == 0
    assert "effect" not in line


@settings(max_examples=60, deadline=None)
@given(st.data())
def test_every_real_step_of_a_walk_is_written_whole_and_as_itself(
    tmp_path_factory: pytest.TempPathFactory, data: st.DataObject
) -> None:
    """Real table steps (the queue tests' walk): each step one input line and max(1, n) decision lines; every value
    fits its declared kind (no redaction marker, no undeclared field), so nothing the table decides is lost."""
    logs = Logs(tmp_path_factory.mktemp("walk"))
    try:
        state = QueueState(open_workspace="ws-1")
        expected = 0
        for seq in range(1, 26):
            event = data.draw(events_for(state)) if seq > 1 else Boot()
            decision_log.log_input(logs.log, seq, event)
            step = transition(POLICY, state, event)
            decision_log.log_decision(logs.log, seq, step.effects)
            expected += 1 + max(1, len(step.effects))
            state = step.state
        lines = logs.lines()
        assert len(lines) == expected
        for line in lines:
            assert "undeclared_fields" not in line, line
            for key, value in line.items():
                assert not (isinstance(value, str) and value.startswith(MARKERS)), (key, line)
    finally:
        logs.log.close()


# -- Engine decisions ------------------------------------------------------------------------------------------------


SAVE = Decision(
    "engine.save",
    4,
    {"reason": None, "unchanged": False, "trimmed": 3, "trim_left": 12, "trim_skipped": 0},
    "saved",
)


def test_an_engine_decision_is_an_input_line_with_its_table_and_the_trim_counts(logs: Logs) -> None:
    decision_log.log_engine(logs.log, 11, "save", SAVE)
    (line,) = logs.lines()
    assert (line["event"], line["input"]) == ("sched.input", "Decision")
    assert (line["table"], line["version"], line["output"]) == ("engine.save", 4, "saved")
    assert (line["job"], line["kind"]) == (11, "save")
    assert (line["trimmed"], line["trim_left"], line["trim_skipped"]) == (3, 12, 0)
    assert line["unchanged"] == "no"
    assert line["reason"] is None
    assert "undeclared_fields" not in line


@pytest.mark.parametrize(
    "decision",
    [
        Decision(
            "engine.open",
            6,
            {"errors": 2, "publish": "published", "removed": 1, "remove_failed": 0, "refusal": None},
            "loaded",
        ),
        Decision(
            "engine.rebuild",
            7,
            {"errors": 0, "publish": "fresh", "removed": 0, "remove_failed": 0, "refusal": None},
            "loaded",
        ),
        Decision(
            "engine.preview",
            3,
            {"files": 2, "new_errors": 0, "errors": 1, "step": None, "reason": None, "stale": None},
            "prepared",
        ),
        Decision("engine.save", 4, {"record": "closed", "unchanged": None}, "facts"),
        Decision("engine.create", 1, {"reason": "not_empty", "left": None}, "not_created"),
        Decision("engine.copy", 1, {"manifest": "ours", "left": 2}, "facts"),
        Decision("engine.recovery", 3, {"cause": "wrong_drive"}, "failed"),
    ],
    ids=lambda d: d.table,
)
def test_each_engine_tables_decision_is_written_as_itself(logs: Logs, decision: Decision) -> None:
    decision_log.log_engine(logs.log, 4, "open", decision)
    (line,) = logs.lines()
    assert "undeclared_fields" not in line, line
    for key, value in decision.inputs.items():
        assert line[key] == value, key
    assert line["table"] == decision.table
    assert line["output"] == decision.output


def test_an_undeclared_engine_input_is_counted_never_written(logs: Logs) -> None:
    decision_log.log_engine(logs.log, 4, "save", Decision("engine.save", 4, {"surprise": "x", "trimmed": 1}, "saved"))
    (line,) = logs.lines()
    assert "surprise" not in line
    assert line["undeclared_fields"] == 1
    assert line["trimmed"] == 1


def test_an_engine_input_cannot_overwrite_the_lines_own_fields(logs: Logs) -> None:
    hostile = {"job": 999, "table": "engine.other", "kind": "bql", "output": "nothing", "version": 77}
    decision_log.log_engine(logs.log, 4, "save", Decision("engine.save", 4, hostile, "saved"))
    (line,) = logs.lines()
    assert (line["job"], line["table"], line["kind"], line["output"], line["version"]) == (
        4,
        "engine.save",
        "save",
        "saved",
        4,
    )


# -- Must not leak (INV-23) ------------------------------------------------------------------------------------------


ID_SHAPED = (FILE, AMOUNT, HASH, CURRENCY, DATE)
"""Texts that fit the `id` kind's shape: written as themselves in an `id` field (ARCHITECTURE.md §6A.3's stated limit;
the lines' two `id` fields, `job` and `workspace`, take only the table's job ids and the registry's keys)."""


@pytest.mark.inv("INV-23")
@pytest.mark.parametrize("text", [PATH, FILE, ACCOUNT, PAYEE, AMOUNT, HASH, CURRENCY, DATE])
def test_hostile_values_in_every_encoded_slot_never_reach_the_file(logs: Logs, text: str) -> None:
    """A job kind, owner, refusal code, engine table, output and every declared engine input holding a path, a file
    name, an amount, a payee, a hash value, an account, a date or a currency; the workspace too, unless the text fits
    the `id` shape (the stated limit above): none of them is written (each is redacted by type)."""
    ws = W1 if text in ID_SHAPED else text
    spec = JobSpec(kind=text, workspace=ws, waited_for=True, confirmed=False, owner=text)  # pyright: ignore[reportArgumentType]
    decision_log.log_input(logs.log, 1, Submit(spec))
    decision_log.log_input(logs.log, 2, q.WorkspaceOpened(ws))
    job = Job(1, text, ws, True, False, text, True)  # pyright: ignore[reportArgumentType]
    decision_log.log_decision(logs.log, 3, (Start(job, reuse=False, engine=1), Refused(text)))  # pyright: ignore[reportArgumentType]
    inputs: dict[str, object] = dict.fromkeys((f.name for f in SCHED_INPUT.fields), text)
    decision_log.log_engine(logs.log, 4, "save", Decision(text, 4, inputs, text))  # pyright: ignore[reportArgumentType]
    decision_log.log_engine(logs.log, 4, "save", Decision("engine.save", 4, {"trimmed": Decimal(AMOUNT)}, "saved"))  # pyright: ignore[reportArgumentType]
    assert len(logs.lines()) == 6  # two inputs, two effects, two engine lines
    assert_no_leak(logs.text())


def test_an_engine_input_named_like_a_queue_field_is_counted_never_written(logs: Logs) -> None:
    """An engine decision writes only the engine's own fields: an input named like a queue field (`seq`, `workspace`,
    `engine`, `waited_for`) would pass for the table's own fact, so it is counted, never written."""
    inputs: dict[str, object] = {"seq": 5, "workspace": W1, "engine": 2, "waited_for": True, "trimmed": 1}
    decision_log.log_engine(logs.log, 4, "save", Decision("engine.save", 4, inputs, "saved"))  # pyright: ignore[reportArgumentType]
    (line,) = logs.lines()
    assert not {"seq", "workspace", "engine", "waited_for"} & set(line)
    assert line["undeclared_fields"] == 4
    assert line["trimmed"] == 1


@pytest.mark.inv("INV-23")
@pytest.mark.parametrize(
    "value", [PATH, FILE, ACCOUNT, PAYEE, AMOUNT, HASH, CURRENCY, DATE, "Saved", "not saved", "x" * 65, ""]
)
def test_a_name_field_writes_only_a_lower_case_word_name(logs: Logs, value: str) -> None:
    decision_log.log_engine(logs.log, 4, "save", Decision("engine.save", 4, {"reason": value}, "saved"))
    (line,) = logs.lines()
    assert line["reason"] == f"<text len={len(value)}>"


# -- In the scheduler -------------------------------------------------------------------------------------------------


class Recorder:
    def __init__(self) -> None:
        self.lines: list[tuple[Event, dict[str, object]]] = []
        self._lock = threading.Lock()

    def __call__(self, event: Event, /, **fields: object) -> None:
        with self._lock:
            self.lines.append((event, fields))

    def snapshot(self) -> list[tuple[Event, dict[str, object]]]:
        with self._lock:
            return list(self.lines)


class DecidingEngine(FakeEngine):
    """The fake engine, whose op `decided` answers like `ok` after a reply's decision (the client gives it to
    `on_event` before it returns the reply)."""

    @override
    def call(
        self,
        op: str,
        params: Mapping[str, object],
        *,
        on_event: Callable[[EngineEvent], None] | None = None,
        spawn: bool = True,
        counted: bool = True,
    ) -> Mapping[str, object] | EngineRefusal | EngineFailure:
        if op != "decided":
            return super().call(op, params, on_event=on_event, spawn=spawn, counted=counted)
        out = super().call("ok", params, on_event=on_event, spawn=spawn, counted=counted)
        if on_event is not None and not isinstance(out, EngineFailure):
            on_event(SAVE)
        return out


def scheduler(log: Callable[..., None]) -> tuple[EngineJobs, DecidingEngine]:
    engine = DecidingEngine()
    jobs = EngineJobs(engine, wait_engine_lock=lambda: None, policy=POLICY, log=log)
    engine.spawned = jobs.engine_spawned
    engine.ended = jobs.engine_ended
    return jobs, engine


def boot(jobs: EngineJobs) -> None:
    ticket = jobs.start()
    assert isinstance(ticket, JobTicket)
    assert ticket.wait(DEADLINE) == Done(None)
    jobs.workspace_opened(W1)


def preview(seen: list[object]) -> Callable[[JobContext], WorkResult]:
    def work(ctx: JobContext) -> WorkResult:
        def on_event(event: EngineEvent) -> None:
            seen.append(("event", event))

        out = ctx.call("decided", {}, on_event=on_event)
        seen.append(("reply", out))
        return WorkResult(out, ran_user_code=False)

    return work


def test_the_scheduler_writes_each_steps_input_before_its_decision_and_the_engines_before_the_reply() -> None:
    log = Recorder()
    jobs, _ = scheduler(log)
    try:
        boot(jobs)
        seen: list[object] = []
        spec = JobSpec(kind="preview", workspace=W1, waited_for=True, confirmed=False, owner="user")
        ticket = jobs.submit(spec, preview(seen))
        assert isinstance(ticket, JobTicket)
        assert ticket.wait(DEADLINE) == Done({"op": "ok"})
    finally:
        jobs.close()
    lines = log.snapshot()
    sched = [(e, f) for e, f in lines if e in (SCHED_INPUT, SCHED_DECISION)]
    queue_lines = [(e, f) for e, f in sched if f.get("table") == "queue"]
    # each step: its input, then its decision lines, all with its seq; seqs count up from 1 without a gap
    seqs: list[int] = []
    for event, fields in queue_lines:
        seq = fields["seq"]
        assert isinstance(seq, int)
        if event is SCHED_INPUT:
            seqs.append(seq)
        else:
            assert seq == seqs[-1], "a decision line before its input line, or for another step"
    assert seqs == list(range(1, len(seqs) + 1))
    names = [f["input"] for e, f in queue_lines if e is SCHED_INPUT]
    assert names[:2] == ["Boot", "Submit"]
    assert "Submit" in names[2:]  # the preview's
    assert "JobDone" in names
    # the engine's decision: one input line, written before the job's own on_event saw it
    engine_lines = [f for _, f in sched if f.get("table") == "engine.save"]
    assert len(engine_lines) == 1
    assert engine_lines[0]["output"] == "saved"
    assert engine_lines[0]["trimmed"] == 3
    assert seen[0] == ("event", SAVE)


def test_an_encoder_that_raises_loses_its_lines_never_a_step_or_a_job(monkeypatch: pytest.MonkeyPatch) -> None:
    """The internal-error question (S0192's brief): a raise in encoding is logged `jobs.internal_error` and the step,
    its effects and the job go on; the engine decision's raise loses its line, the job still gets its reply."""

    def broken(*_args: object, **_kwargs: object) -> None:
        msg = "the encoder broke"
        raise RuntimeError(msg)

    monkeypatch.setattr(decision_log, "fields_of", broken)
    monkeypatch.setattr(decision_log, "log_engine", broken)
    log = Recorder()
    jobs, _ = scheduler(log)
    try:
        boot(jobs)
        seen: list[object] = []
        spec = JobSpec(kind="preview", workspace=W1, waited_for=True, confirmed=False, owner="user")
        ticket = jobs.submit(spec, preview(seen))
        assert isinstance(ticket, JobTicket)
        assert ticket.wait(DEADLINE) == Done({"op": "ok"})
        assert ("event", SAVE) in seen
    finally:
        jobs.close()
    lines = log.snapshot()
    assert not [f for e, f in lines if e is SCHED_INPUT and f.get("table") == "engine.save"]
    errors = [f for e, f in lines if e is JOB_INTERNAL_ERROR]
    assert errors
    assert all(f["exception_type"] == "RuntimeError" for f in errors)


def test_a_sink_that_raises_on_the_decision_lines_loses_them_never_a_job() -> None:
    def sink(event: Event, /, **fields: object) -> None:
        if event in (SCHED_INPUT, SCHED_DECISION, JOB_INTERNAL_ERROR):
            msg = "the disk is full"
            raise OSError(msg)

    jobs, _ = scheduler(sink)
    try:
        boot(jobs)
        seen: list[object] = []
        spec = JobSpec(kind="preview", workspace=W1, waited_for=True, confirmed=False, owner="user")
        ticket = jobs.submit(spec, preview(seen))
        assert isinstance(ticket, JobTicket)
        assert ticket.wait(DEADLINE) == Done({"op": "ok"})
    finally:
        jobs.close()


# -- S0192 round 1 ----------------------------------------------------------------------------------------------------

DIGIT_NAMES: frozenset[str] = frozenset({"name_not_utf8"})
"""The engine's names with a digit, which the `name` kind refuses (engine-jobs §12 "Limit (decision log)")."""


def _engine_names() -> list[tuple[str, str, str]]:
    """Every name the engine's decisions carry that the sidecar's codec knows, as (table, input, value): the codec's
    and the jobs' own value sets (the engine holds the same names: `engine/tests/test_decision_names.py`)."""
    from app.platform import engine_protocol as ep
    from app.platform.engine_jobs import create, save

    sets: list[tuple[str, str, frozenset[str]]] = [
        ("engine.open", "refusal", ep.OPEN_REFUSALS),
        ("engine.rebuild", "refusal", ep.REBUILD_REFUSALS),
        ("engine.open", "publish", ep.PUBLISH),
        ("engine.open", "output", ep.OPEN_OUTCOMES),
        ("engine.rebuild", "output", ep.REBUILD_OUTCOMES),
        ("engine.preview", "step", ep.PREVIEW_STEPS),
        ("engine.preview", "stale", ep.PREVIEW_STALE),
        ("engine.preview", "output", ep.PREVIEW_OUTCOMES),
        ("engine.save", "reason", save.WRITER_REASONS | save.OUTSIDE),
        ("engine.create", "reason", create.REASONS),
    ]
    return [(table, key, value) for table, key, values in sets for value in sorted(values)]


@pytest.mark.parametrize(("table", "key", "value"), _engine_names())
def test_real_engine_names_are_written_as_themselves(logs: Logs, table: str, key: str, value: str) -> None:
    """F1 (verifier round 1): an engine name is written as itself, never as its length; the engine sends its
    refusals by their protocol names (`cache_on_share`), never the kernel's hyphenated ones."""
    inputs: dict[str, str | int | bool | None] = {} if key == "output" else {key: value}
    output = value if key == "output" else "refused"
    decision_log.log_engine(logs.log, 1, "open", Decision(table, 1, inputs, output))
    (line,) = logs.lines()
    expected = f"<text len={len(value)}>" if value in DIGIT_NAMES else value
    assert line[key] == expected


def test_the_digit_names_are_still_the_engines() -> None:
    assert {v for _, _, v in _engine_names()} >= DIGIT_NAMES


def test_engine_decision_line_precedes_the_jobs_on_event() -> None:
    """F2 (verifier round 1): the engine decision's line is written before the job's own `on_event` sees it (§12)."""
    order: list[str] = []
    lock = threading.Lock()

    def sink(event: Event, /, **fields: object) -> None:
        if event is SCHED_INPUT and fields.get("table") == "engine.save":
            with lock:
                order.append("log")

    jobs, _ = scheduler(sink)
    try:
        boot(jobs)

        def work(ctx: JobContext) -> WorkResult:
            def on_event(e: EngineEvent) -> None:
                if isinstance(e, Decision):
                    with lock:
                        order.append("job")

            return WorkResult(ctx.call("decided", {}, on_event=on_event), ran_user_code=False)

        t = jobs.submit(JobSpec(kind="preview", workspace=W1, waited_for=True, confirmed=False, owner="user"), work)
        assert isinstance(t, JobTicket)
        assert t.wait(DEADLINE) == Done({"op": "ok"})
    finally:
        jobs.close()
    assert order == ["log", "job"]


def test_a_steps_input_line_is_written_even_when_the_step_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """F3 (verifier round 1): the input line is written before the step, so a table that raises on an event still
    leaves that event in the file (a field bug is read from it)."""
    from app.platform.engine_jobs import scheduler as scheduler_module

    real = scheduler_module.transition
    broken = threading.Event()

    def raising(policy: QueuePolicy, state: QueueState, event: q.Event) -> object:
        if broken.is_set() and isinstance(event, Submit):
            msg = "the table broke"
            raise RuntimeError(msg)
        return real(policy, state, event)

    monkeypatch.setattr(scheduler_module, "transition", raising)
    log = Recorder()
    jobs, _ = scheduler(log)
    try:
        boot(jobs)
        broken.set()
        spec = JobSpec(kind="preview", workspace=W1, waited_for=True, confirmed=False, owner="user")
        jobs.submit(spec, preview([]))  # its answer is the call's fallback: the step raised
        broken.clear()
    finally:
        jobs.close()
    lines = log.snapshot()
    inputs = [f for e, f in lines if e is SCHED_INPUT and f.get("table") == "queue"]
    decided = {f["seq"] for e, f in lines if e is SCHED_DECISION}
    raised = [f for f in inputs if f["input"] == "Submit" and f["seq"] not in decided]
    assert len(raised) == 1, inputs
    assert raised[0]["kind"] == "preview"
    assert any(e is JOB_INTERNAL_ERROR and f["exception_type"] == "RuntimeError" for e, f in lines)
