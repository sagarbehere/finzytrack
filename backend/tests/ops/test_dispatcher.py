"""The dispatcher's own order, with test operations and the product's workspace container (S0228;
`design/specs/shared-layer.md` §2.1, §2.3; `app.ops.dispatcher`).

Spec: §2.3 ("gate → container → worker thread (EP-25) → run → re-ask the gate → envelope with the pinned
`ledger_version` → bytes"), §2.1 (`errors` declared: "Tests and dev builds assert that every raised code is declared.
Production answers an undeclared code as `INTERNAL`"; `run` receives an `OpContext`), S0204 V1 and ADR-0063 decision 1
step 3 (a run that ended after its open ended is the gate's refusal; another open of the same key is "try again"),
S0205 V4 (an operation's `WORKSPACE_NOT_OPEN` while the gate serves this very open again is "try again"), S0205 V1 (a
joined operation's concurrent calls share one run), INV-23 (the undeclared-code line names the operation and the
code only). The product's operations are run through the dispatcher in `test_operations_real_engine.py` and their own
route tests. Each refusal sits beside the call that must pass (EP-29).
"""

from __future__ import annotations

import asyncio
import dataclasses
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from anyio import to_thread
from pydantic import BaseModel, ConfigDict, Field

from app.domain.errors import DomainError
from app.ops.context import LeftNotDeclared, OpContext, ReadUnavailable
from app.ops.dispatcher import (
    Dispatcher,
    MissingLedgerVersion,
    NoWorkspaceContainer,
    UndeclaredErrorCode,
    http_json,
    level_allows,
)
from app.ops.op import NoInput, Op, query
from app.ops.registry import Registry
from app.platform.callers import Caller
from app.platform.errors import (
    AgentReadOnlyDetails,
    ErrorCode,
    MirrorUnavailableDetails,
    WorkspaceNotOpenDetails,
    error,
)
from app.platform.observability.events import MIRROR_READ_UNAVAILABLE, OP_NO_LEDGER_VERSION, OP_UNDECLARED_ERROR
from app.workspaces.access import Access, NotOpen, Open, Unknown, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from tests.api.support import AGENT_KEY_ID, FakeContainer
from tests.mirror.support import META, make_mirror, publish
from tests.ops.dispatcher_support import Everyone

K = WorkspaceKey("000000000000000a")
KB = WorkspaceKey("000000000000000b")
TEST = Caller("window")
APP = Caller("agent", "Tests", key=AGENT_KEY_ID)  # S1006: an AI app the fake key list admits
V1 = "1/sha256:" + "1" * 64


class Out(BaseModel, frozen=True):
    n: int


class Limit(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    limit: int = Field(default=1, ge=1, le=10)


class Gate:
    def __init__(self, outcome: Access) -> None:
        self.outcome = outcome
        self.asked: list[str] = []

    def access(self, key: str) -> Access:
        self.asked.append(key)
        return self.outcome


class Rig:
    def __init__(self, tmp: Path) -> None:
        self.gate = Gate(Open(K))
        self.host = FakeContainer(self.gate)  # pyright: ignore[reportArgumentType] (the gate's port)
        self.host.agents = True  # agents allowed: the caller-policy tests turn it off (S0232)
        self.floors = GenerationFloors(Everyone())
        self.folder = str(tmp)
        self.host.containers[K] = WorkspaceContainer(K, self.folder, self.floors)
        self.ran: list[str] = []
        self.side: Callable[[], None] = lambda: None
        self.raise_this: BaseException | None = None

    def run(self, ctx: OpContext, inp: Limit) -> Out:
        self.ran.append(threading.current_thread().name)
        self.side()
        if self.raise_this is not None:
            raise self.raise_this
        ctx.answered(V1)
        return Out(n=inp.limit)

    def registry(self, **kw: Any) -> Registry:
        fields: dict[str, Any] = {
            "name": "test.read",
            "version": 1,
            "scope": "ledger",
            "summary": "s",
            "input": Limit,
            "output": Out,
            "errors": (ErrorCode.LEDGER_CHANGING,),
            "run": self.run,
        }
        fields.update(kw)
        return Registry((query(**fields),))

    def call(
        self,
        payload: Any = None,
        *,
        ws: str | None = K,
        strict: bool = True,
        registry: Registry | None = None,
        caller: Caller = TEST,
        name: str = "test.read",
        **kw: Any,
    ) -> Any:
        d = Dispatcher(registry or self.registry(), self.host, to_thread.run_sync, strict=strict)
        return asyncio.run(d.call(name, ws, payload if payload is not None else {}, caller, **kw))


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def code_of(rig: Rig, **kw: Any) -> str:
    with pytest.raises(DomainError) as e:
        rig.call(**kw)
    return e.value.code


# -- the answer --------------------------------------------------------------------------------------------------------


def test_the_answer_is_the_envelope_of_the_output_with_the_runs_version_and_its_bytes(rig: Rig) -> None:
    answered = rig.call({"limit": 3})
    assert answered.envelope.data == Out(n=3)
    meta = answered.envelope.meta
    assert (meta.workspace_id, meta.ledger_version, meta.config_version) == (K, V1, None)
    assert meta.request_id == "req-1"  # from the host's ids when the caller gives none
    assert answered.body == answered.envelope.model_dump_json().encode()


def test_the_run_and_the_encoding_run_off_the_callers_thread(rig: Rig) -> None:
    caller = threading.current_thread().name
    rig.call()
    assert rig.ran
    assert rig.ran[0] != caller


@pytest.mark.parametrize("payload", [{"limit": 0}, {"limit": 11}, {"limit": "x"}, {"other": 1}])
def test_an_input_its_model_refuses_is_validation_failed_and_nothing_runs(rig: Rig, payload: dict[str, Any]) -> None:
    with pytest.raises(DomainError) as e:
        rig.call(payload)
    assert e.value.code == ErrorCode.VALIDATION_FAILED
    assert e.value.issues
    assert all(i.path.startswith("/") for i in e.value.issues)
    assert rig.ran == []
    assert rig.gate.asked == []  # refused before the gate


def test_the_input_model_itself_is_accepted(rig: Rig) -> None:
    assert rig.call(Limit(limit=2)).envelope.data == Out(n=2)


def workspace_issue(rig: Rig, **kw: Any) -> tuple[str, tuple[str, ...]]:
    with pytest.raises(DomainError) as e:
        rig.call(**kw)
    return e.value.code, tuple(i.path for i in e.value.issues)


def test_an_app_operation_takes_no_workspace_and_a_workspace_operation_needs_one(rig: Rig) -> None:
    """S0230 (the architecture read's overflow): a caller's own mistake is `VALIDATION_FAILED` at `/workspace` (an MCP
    tool's argument), never a raised `TypeError`; nothing runs and no gate is asked."""
    assert workspace_issue(rig, ws=None) == (ErrorCode.VALIDATION_FAILED, ("/workspace",))
    app_registry = rig.registry(scope="app")
    assert workspace_issue(rig, ws=K, registry=app_registry) == (ErrorCode.VALIDATION_FAILED, ("/workspace",))
    assert rig.ran == []
    assert rig.gate.asked == []
    answered = rig.call(ws=None, registry=app_registry)
    assert answered.envelope.meta.workspace_id is None
    assert rig.gate.asked == []  # an app operation passes no gate


def test_an_output_of_another_type_is_a_bug_not_an_answer(rig: Rig) -> None:
    def wrong(ctx: OpContext, inp: Limit) -> Any:
        return Limit()

    with pytest.raises(TypeError, match="not its output Out"):
        rig.call(registry=rig.registry(run=wrong))


# -- the gate, before and after the run --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("outcome", "code"),
    [(Unknown(), "WORKSPACE_UNKNOWN"), (NotOpen(KB, switching=False), "WORKSPACE_NOT_OPEN")],
)
def test_a_workspace_the_gate_does_not_serve_runs_nothing(rig: Rig, outcome: Access, code: str) -> None:
    rig.gate.outcome = outcome
    assert code_of(rig) == code
    assert rig.ran == []


def test_an_admitted_workspace_without_a_container_is_a_wiring_bug(rig: Rig) -> None:
    rig.host.containers.clear()
    with pytest.raises(NoWorkspaceContainer):
        rig.call()
    assert rig.ran == []


@pytest.mark.parametrize("now", [Unknown(), NotOpen(None, switching=True), NotOpen(KB, switching=False)])
def test_a_run_that_ends_after_its_open_ended_is_the_gates_refusal(rig: Rig, now: Access) -> None:
    def switch() -> None:
        rig.gate.outcome = now

    rig.side = switch
    assert code_of(rig) in ("WORKSPACE_UNKNOWN", "WORKSPACE_NOT_OPEN")
    assert rig.gate.asked == [K, K]  # before and after the run


def test_the_gates_refusal_wins_over_the_runs_own_error(rig: Rig) -> None:
    def switch() -> None:
        rig.gate.outcome = Unknown()

    rig.side = switch
    rig.raise_this = error(ErrorCode.LEDGER_CHANGING)
    assert code_of(rig) == "WORKSPACE_UNKNOWN"


def test_a_run_of_an_earlier_open_of_the_same_key_is_try_again(rig: Rig) -> None:
    def reopen() -> None:
        rig.host.containers[K] = WorkspaceContainer(K, rig.folder, rig.floors)

    rig.side = reopen
    with pytest.raises(DomainError) as e:
        rig.call()
    assert e.value.code == ErrorCode.MIRROR_UNAVAILABLE
    assert e.value.details == MirrorUnavailableDetails("busy")


def test_V4_not_open_from_the_run_while_the_gate_serves_this_open_is_try_again(rig: Rig) -> None:
    rig.raise_this = error(ErrorCode.WORKSPACE_NOT_OPEN, WorkspaceNotOpenDetails(None, True))
    with pytest.raises(DomainError) as e:
        rig.call()
    assert e.value.code == ErrorCode.MIRROR_UNAVAILABLE


def test_not_open_from_the_run_while_the_gate_refuses_is_the_gates_refusal(rig: Rig) -> None:
    def switch() -> None:
        rig.gate.outcome = NotOpen(None, switching=True)

    rig.side = switch
    rig.raise_this = error(ErrorCode.WORKSPACE_NOT_OPEN, WorkspaceNotOpenDetails(None, True))
    with pytest.raises(DomainError) as e:
        rig.call()
    assert e.value.code == ErrorCode.WORKSPACE_NOT_OPEN
    assert e.value.details == WorkspaceNotOpenDetails(None, True)


# -- what the run raises -----------------------------------------------------------------------------------------------


def test_a_declared_code_passes_as_raised(rig: Rig) -> None:
    rig.raise_this = error(ErrorCode.LEDGER_CHANGING)
    assert code_of(rig) == "LEDGER_CHANGING"


@pytest.mark.parametrize(("reason", "answer"), [("out_of_memory", "busy"), ("not_published", "gone")])
def test_a_read_that_got_nothing_is_mirror_unavailable_and_logged_by_its_reason_only(
    rig: Rig, reason: str, answer: str
) -> None:
    rig.raise_this = ReadUnavailable(reason, answer)  # pyright: ignore[reportArgumentType]
    with pytest.raises(DomainError) as e:
        rig.call()
    assert e.value.code == ErrorCode.MIRROR_UNAVAILABLE
    assert e.value.details == MirrorUnavailableDetails(answer)  # pyright: ignore[reportArgumentType]
    assert rig.host.log.lines == [(MIRROR_READ_UNAVAILABLE, {"reason": reason})]


def test_an_undeclared_code_raises_in_a_strict_dispatcher(rig: Rig) -> None:
    rig.raise_this = error(ErrorCode.CURSOR_MISMATCH)
    with pytest.raises(UndeclaredErrorCode) as e:
        rig.call()
    assert (e.value.op, e.value.code) == ("test.read", "CURSOR_MISMATCH")


def test_an_undeclared_code_is_internal_in_production_and_logged_by_op_and_code_only(rig: Rig) -> None:
    rig.raise_this = error(ErrorCode.CURSOR_MISMATCH)
    assert code_of(rig, strict=False) == ErrorCode.INTERNAL
    assert rig.host.log.lines == [(OP_UNDECLARED_ERROR, {"op": "test.read", "code": "CURSOR_MISMATCH"})]


def test_an_implied_code_of_the_scope_counts_as_declared(rig: Rig) -> None:
    rig.raise_this = error(ErrorCode.VALIDATION_FAILED)
    assert code_of(rig) == "VALIDATION_FAILED"


def test_any_other_exception_is_a_bug_and_leaves_the_dispatcher(rig: Rig) -> None:
    rig.raise_this = KeyError("x")
    with pytest.raises(KeyError):
        rig.call()


# -- a joined operation ------------------------------------------------------------------------------------------------


def test_a_joined_operations_concurrent_calls_share_one_run_until_it_starts(rig: Rig) -> None:
    release = threading.Event()
    entered = threading.Event()
    runs: list[int] = []

    def held(ctx: OpContext, inp: NoInput) -> Out:
        runs.append(1)
        entered.set()
        assert release.wait(10)
        ctx.started()
        ctx.answered(V1)
        return Out(n=len(runs))

    registry = Registry(
        (
            query(
                name="test.check",
                version=1,
                scope="ledger",
                summary="s",
                input=NoInput,
                output=Out,
                errors=(),
                run=held,
                joined=True,
            ),
        )
    )
    d = Dispatcher(registry, rig.host, to_thread.run_sync, strict=True)

    async def three() -> list[Any]:
        calls = [asyncio.ensure_future(d.call("test.check", K, {}, TEST)) for _ in range(3)]
        await asyncio.to_thread(entered.wait, 10)
        release.set()
        return list(await asyncio.gather(*calls))

    answers = asyncio.run(three())
    assert runs == [1]  # one run for all three
    assert [a.envelope.data for a in answers] == [Out(n=1)] * 3
    assert len({a.envelope.meta.request_id for a in answers}) == 3  # each its own envelope


# -- the after-run rule follows the kind (S0228's architecture read, T1) -----------------------------------------------


@dataclass(frozen=True, slots=True)
class UncheckedRegistry(Registry):
    """A test-only seam: a registry that skips the rules, so an `apply` is dispatched before S-W1 serves the kind."""

    def __post_init__(self) -> None:
        object.__setattr__(self, "ops", tuple(self.ops))


@pytest.mark.parametrize("kind", ["stage", "apply"])
def test_T1_a_stage_or_apply_outcome_stands_when_the_open_ends_during_its_run(rig: Rig, kind: Any) -> None:
    """A change that happened is never answered `WORKSPACE_NOT_OPEN` or "try again": its outcome stands."""

    def switch() -> None:
        rig.gate.outcome = NotOpen(None, switching=True)

    rig.side = switch
    applied = Op("test.read", 1, kind, "ledger", "s", Limit, Out, (), rig.run)
    answered = rig.call(registry=UncheckedRegistry((applied,)))
    assert answered.envelope.data == Out(n=1)
    rig.gate.outcome = Open(K)

    def reopen() -> None:
        rig.host.containers[K] = WorkspaceContainer(K, rig.folder, rig.floors)

    rig.side = reopen
    assert rig.call(registry=UncheckedRegistry((applied,))).envelope.data == Out(n=1)


def test_T1_a_query_of_the_same_run_is_refused(rig: Rig) -> None:
    """Beside it, the must-not-pass: the same switch during a query's run is the gate's refusal."""

    def switch() -> None:
        rig.gate.outcome = NotOpen(None, switching=True)

    rig.side = switch
    assert code_of(rig) == ErrorCode.WORKSPACE_NOT_OPEN


def test_F2_a_propose_answer_is_refused_when_its_open_ends_during_the_run(rig: Rig) -> None:
    """S0228 round 2, F2: `propose` is gated after its run like a query (its plan just expires)."""

    def switch() -> None:
        rig.gate.outcome = NotOpen(None, switching=True)

    rig.side = switch
    proposed = Op("test.read", 1, "propose", "ledger", "s", Limit, Out, (), rig.run)
    with pytest.raises(DomainError) as e:
        rig.call(registry=UncheckedRegistry((proposed,)))
    assert e.value.code == ErrorCode.WORKSPACE_NOT_OPEN


# -- the encoder (S0230; the architecture read's T3) -------------------------------------------------------------------


def test_T3_the_answer_is_encoded_by_the_callers_encoder_off_its_thread(rig: Rig) -> None:
    """The MCP adapter (S-M) passes its own encoder; it runs where the default does, on the worker thread."""
    caller = threading.current_thread().name
    seen: list[str] = []

    def encode(envelope: Any) -> bytes:
        seen.append(threading.current_thread().name)
        return b"mine:" + http_json(envelope)

    answered = rig.call({"limit": 2}, encode=encode)
    assert answered.body == b"mine:" + answered.envelope.model_dump_json().encode()
    assert seen
    assert seen[0] != caller


def test_T3_the_default_encoder_is_the_envelopes_json() -> None:
    from app.ops.envelope import Envelope, Meta

    envelope = Envelope[Out](
        data=Out(n=1), meta=Meta(request_id="r", workspace_id=None, ledger_version=None, config_version=None)
    )
    assert http_json(envelope) == envelope.model_dump_json().encode()


# -- caller policy and unknown names (S0230; the architecture read's T7 and overflow) ----------------------------------


@pytest.mark.error_code("OPERATION_UNKNOWN")
def test_a_name_the_registry_does_not_hold_is_operation_unknown(rig: Rig) -> None:
    """Through the dispatcher, the operations' in-process API (shared-layer §2.6; the MCP adapter's path): over HTTP a
    route exists only for a registered operation."""
    with pytest.raises(DomainError) as e:
        rig.call(name="test.nothing")
    assert e.value.code == ErrorCode.OPERATION_UNKNOWN
    assert rig.ran == []


@pytest.mark.parametrize("kind", ["agent", "assistant"])
def test_T7_an_operation_not_offered_to_agents_is_unknown_to_an_agent_and_nothing_runs(rig: Rig, kind: Any) -> None:
    caller = APP if kind == "agent" else Caller(kind, client="c")
    with pytest.raises(DomainError) as e:
        rig.call({"limit": 99}, registry=rig.registry(agents=False), caller=caller)
    assert e.value.code == ErrorCode.OPERATION_UNKNOWN  # before the input: an invalid one tells nothing either
    assert rig.ran == []
    assert rig.gate.asked == []


def test_T7_the_window_is_served_an_operation_not_offered_to_agents(rig: Rig) -> None:
    assert rig.call({"limit": 2}, registry=rig.registry(agents=False)).envelope.data == Out(n=2)


@pytest.mark.parametrize("kind", ["agent", "assistant"])
def test_T7_an_operation_offered_to_agents_is_served_to_them(rig: Rig, kind: Any) -> None:
    assert rig.call({"limit": 2}, caller=APP if kind == "agent" else Caller(kind)).envelope.data == Out(n=2)


# -- agent access and agent applies (S0232; shared-layer §2.4, §4.2; the architecture read's T7; T2) -------------------


@pytest.mark.parametrize("payload", [{"limit": 2}, {"limit": 99}, {"nope": 1}])
@pytest.mark.parametrize("name", ["test.read", "test.nothing"])
def test_S0232_an_agent_is_refused_while_access_is_off_before_anything_else(
    rig: Rig, payload: dict[str, Any], name: str
) -> None:
    """Before the name, the address, the input and the gate: an agent learns nothing while access is off."""
    rig.host.agents = False
    with pytest.raises(DomainError) as e:
        rig.call(payload, caller=APP, name=name, ws=None)
    assert e.value.code == ErrorCode.AGENT_ACCESS_OFF
    assert rig.ran == []
    assert rig.gate.asked == []


def test_S0232_the_window_and_the_assistant_are_served_while_agent_access_is_off(rig: Rig) -> None:
    """The switch is about outside agents (§4.2); the built-in assistant has its own switch (ADR-0021, waits)."""
    rig.host.agents = False
    assert rig.call({"limit": 2}).envelope.data == Out(n=2)
    assert rig.call({"limit": 3}, caller=Caller("assistant")).envelope.data == Out(n=3)


def test_S0232_an_agent_is_served_once_access_is_on(rig: Rig) -> None:
    rig.host.agents = True
    assert rig.call({"limit": 4}, caller=APP).envelope.data == Out(n=4)


# -- the key, checked again at dispatch (S1006, BL-0552; design S-K §12 K1c: S0331's red team RT-1) ---------------


@pytest.mark.parametrize(
    "caller",
    [
        pytest.param(Caller("agent"), id="no key"),
        pytest.param(Caller("agent", "Tests"), id="the key's name without its id"),
        pytest.param(Caller("agent", "Tests", key="unknownkey1"), id="an id the list does not hold"),
    ],
)
@pytest.mark.parametrize("name", ["test.read", "test.nothing"])
def test_S1006_an_agent_without_a_key_the_list_admits_now_is_refused_before_anything_else(
    rig: Rig, caller: Caller, name: str
) -> None:
    """Must not pass: an agent served without a key the list admits at the dispatch. Told after the switch (a
    switched-off app hears that first) and before the name, the address, the input and the gate."""
    with pytest.raises(DomainError) as e:
        rig.call({"limit": 2}, caller=caller, name=name, ws=None)
    assert e.value.code == ErrorCode.AGENT_NO_KEY
    rig.host.agents = False
    with pytest.raises(DomainError) as off:
        rig.call({"limit": 2}, caller=caller, name=name, ws=None)
    assert off.value.code == ErrorCode.AGENT_ACCESS_OFF
    assert rig.ran == []
    assert rig.gate.asked == []


@pytest.mark.parametrize("how", ["revoked", "blocked", "removed"])
def test_S1006_a_key_revoked_after_the_routes_check_stops_the_call_at_the_dispatch(rig: Rig, how: str) -> None:
    """BL-0552: the route admitted the key; before the dispatch it was revoked, blocked by a failed write, or removed.
    The dispatch asks the list again (in memory) and refuses: nothing runs."""
    assert rig.call({"limit": 1}, caller=APP).envelope.data == Out(n=1)  # must pass: admitted now
    rig.host.keys.gone = how
    with pytest.raises(DomainError) as e:
        rig.call({"limit": 1}, caller=APP)
    assert e.value.code == ErrorCode.AGENT_NO_KEY
    assert len(rig.ran) == 1


def test_S1006_the_window_and_the_assistant_need_no_key(rig: Rig) -> None:
    rig.host.keys.gone = "revoked"
    assert rig.call({"limit": 2}).envelope.data == Out(n=2)
    assert rig.call({"limit": 3}, caller=Caller("assistant", None, "t1")).envelope.data == Out(n=3)


class Staged(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: str
    limit: int = 1


def stage_registry(rig: Rig) -> Registry:
    """A stage whose state keeps no answers (`own_answers` False): its repeats come from the kernel's answer book."""

    def run(ctx: OpContext, inp: Staged) -> Out:
        rig.ran.append(threading.current_thread().name)
        ctx.answered(V1)
        return Out(n=len(rig.ran))

    op = Op(
        name="test.stage",
        version=1,
        kind="stage",
        scope="ledger",
        summary="s",
        input=Staged,
        output=Out,
        errors=(),
        run=run,
    )
    registry = object.__new__(Registry)
    object.__setattr__(registry, "ops", (op,))
    return registry


def test_S1006_the_answer_book_knows_an_app_by_its_key_not_its_name(rig: Rig) -> None:
    """T4's rename test for the answer book (`dispatcher._once`): the same key renamed between a call and its repeat
    gets the first answer, nothing run again; another key that claims the same name is its own caller (its request
    runs). Must not pass: a book keyed by the name (the renamed repeat runs again, or the other key gets the first
    one's answer)."""
    registry = stage_registry(rig)
    rig.host.keys.extra = "otherkey002"
    first = rig.call({"request_id": "r1"}, caller=APP, registry=registry, name="test.stage")
    renamed = Caller("agent", "Renamed", key=AGENT_KEY_ID)
    again = rig.call({"request_id": "r1"}, caller=renamed, registry=registry, name="test.stage")
    assert (first.envelope.data, again.envelope.data) == (Out(n=1), Out(n=1))
    assert len(rig.ran) == 1
    other = Caller("agent", "Tests", key="otherkey002")
    theirs = rig.call({"request_id": "r1"}, caller=other, registry=registry, name="test.stage")
    assert theirs.envelope.data == Out(n=2)
    assert len(rig.ran) == 2


def test_S1035_the_answer_book_keys_a_caller_by_its_identity_an_empty_conversation_and_none_apart(rig: Rig) -> None:
    """S1035 (D11; verifier round 1, F1): the answer book's key is `Caller.identity()`, so it agrees with `same`: a
    conversation of `""` and none are two callers, each with its own answer to one request id. Must not pass: the
    book keyed by `conversation or ""` (the second caller handed the first one's answer, its request never run)."""
    registry = stage_registry(rig)
    none = Caller("agent", "Tests", None, AGENT_KEY_ID)
    empty = Caller("agent", "Tests", "", AGENT_KEY_ID)
    assert not none.same(empty)
    first = rig.call({"request_id": "r1"}, caller=none, registry=registry, name="test.stage")
    second = rig.call({"request_id": "r1"}, caller=empty, registry=registry, name="test.stage")
    assert (first.envelope.data, second.envelope.data) == (Out(n=1), Out(n=2))
    assert len(rig.ran) == 2


def apply_registry(rig: Rig) -> Registry:
    """A registry holding an `apply` operation named `test.apply` (the product's registry refuses any apply but
    `changes.apply`; built around its check, as the dispatcher sees any registry: the policy must hold whatever the
    registry lets through)."""
    op = Op(
        name="test.apply",
        version=1,
        kind="apply",
        scope="ledger",
        summary="s",
        input=Limit,
        output=Out,
        errors=(),
        run=rig.run,
    )
    registry = object.__new__(Registry)
    object.__setattr__(registry, "ops", (op,))
    return registry


@pytest.mark.parametrize("kind", ["agent", "assistant"])
def test_S0317_an_ai_caller_reaches_an_apply_and_it_runs(rig: Rig, kind: Any) -> None:
    """S-U2 U2-11 (ADR-0076, owner 2026-12-12: "For AI changes, let's go with B."): an AI caller's apply is no longer
    refused at step 1; it is served as the window's is, and the operation's own rules decide (S0286: only its own
    plan). Before S0317 it was `AGENT_APPLY_NOT_YET` with nothing run."""
    caller = APP if kind == "agent" else Caller(kind)
    answered = rig.call({"limit": 2}, caller=caller, registry=apply_registry(rig), name="test.apply")
    assert answered.envelope.data == Out(n=2)
    assert len(rig.ran) == 1
    assert rig.gate.asked == [K]


def test_S0232_the_window_reaches_an_apply(rig: Rig) -> None:
    answered = rig.call({"limit": 2}, registry=apply_registry(rig), name="test.apply")
    assert answered.envelope.data == Out(n=2)


def test_S0232_an_agent_whose_access_is_off_is_refused_an_apply_before_anything_runs(rig: Rig) -> None:
    rig.host.agents = False
    with pytest.raises(DomainError) as e:
        rig.call({"limit": 2}, caller=APP, registry=apply_registry(rig), name="test.apply")
    assert e.value.code == ErrorCode.AGENT_ACCESS_OFF
    assert rig.ran == []
    assert rig.gate.asked == []


def test_S0317_an_apply_not_offered_to_agents_stays_unknown_to_every_ai_caller(rig: Rig) -> None:
    """Step 1 keeps the offer rule for every kind, an apply included: an operation declared `agents=False` is unknown
    to an agent and the assistant (as `changes.mark_reviewed` is, INV-13), and nothing runs."""
    registry = apply_registry(rig)
    hidden = dataclasses.replace(registry.ops[0], agents=False)
    object.__setattr__(registry, "ops", (hidden,))
    for kind in ("agent", "assistant"):
        caller = APP if kind == "agent" else Caller(kind)
        with pytest.raises(DomainError) as e:
            rig.call({"limit": 2}, caller=caller, registry=registry, name="test.apply")
        assert e.value.code == ErrorCode.OPERATION_UNKNOWN
    assert rig.ran == []


# -- a ledger answer without its version (S0230; the architecture read's T10) ------------------------------------------


def unversioned(ctx: OpContext, inp: Limit) -> Out:
    return Out(n=inp.limit)  # never calls `ctx.answered`


def test_T10_a_ledger_answer_without_its_version_raises_in_a_strict_dispatcher(rig: Rig) -> None:
    with pytest.raises(MissingLedgerVersion) as e:
        rig.call(registry=rig.registry(run=unversioned))
    assert e.value.op == "test.read"


def test_T10_a_ledger_answer_without_its_version_is_internal_and_logged_by_op_only(rig: Rig) -> None:
    assert code_of(rig, strict=False, registry=rig.registry(run=unversioned)) == ErrorCode.INTERNAL
    assert rig.host.log.lines == [(OP_NO_LEDGER_VERSION, {"op": "test.read"})]


def test_s1057_a_trail_answer_without_its_version_raises_in_a_strict_dispatcher(rig: Rig) -> None:
    """A read of the change log pins a ledger read too (S1057): its answer carries the ledger version, which the
    window's version tracker follows, so one without it is a bug, as for a ledger read."""
    with pytest.raises(MissingLedgerVersion):
        rig.call(registry=rig.registry(run=unversioned, scope="trail"))


def test_T10_an_app_answer_needs_no_version(rig: Rig) -> None:
    answered = rig.call(ws=None, registry=rig.registry(run=unversioned, scope="app"))
    assert answered.envelope.meta.ledger_version is None


# -- one pinned read per call (S0230; the architecture read's T8) ------------------------------------------------------

GEN1 = "gen-1-" + "a" * 16 + ".db"
GEN2 = "gen-2-" + "b" * 16 + ".db"
V2 = "2/sha256:" + "2" * 64


def published(rig: Rig) -> Path:
    from app.mirror.files import mirror_dir

    folder = Path(mirror_dir(Path(rig.folder) / "cache", K))
    folder.mkdir(parents=True)
    for name, version in ((GEN1, V1), (GEN2, V2)):
        make_mirror(folder / name, meta=[(k, version if k == "ledger_version" else v) for k, v in META])
    publish(folder, GEN1)
    rig.host.containers[K] = WorkspaceContainer(K, str(folder), rig.floors)
    return folder


def test_T8_every_read_of_one_call_is_of_the_one_generation_it_pinned_first(rig: Rig) -> None:
    """A publish between two reads of one run changes nothing the answer says: one generation per answer (SQ7)."""
    folder = published(rig)
    seen: list[tuple[str, str]] = []

    def twice(ctx: OpContext, inp: Limit) -> Out:
        first = ctx.read()
        publish(folder, GEN2)
        second = ctx.read()
        seen.extend([(first.generation, first.info.ledger_version), (second.generation, second.info.ledger_version)])
        return Out(n=1)

    answered = rig.call(registry=rig.registry(run=twice))
    assert seen == [("gen-1-" + "a" * 16, V1)] * 2
    assert answered.envelope.meta.ledger_version == V1  # `read` names the answer's version
    assert rig.floors.floor(K) == 1  # raised once, by the generation read
    assert rig.call(registry=rig.registry(run=twice)).envelope.meta.ledger_version == V2  # the next call pins again


def test_T8_a_read_that_finds_no_mirror_is_mirror_unavailable(rig: Rig) -> None:
    def reads(ctx: OpContext, inp: Limit) -> Out:
        ctx.read()
        return Out(n=1)

    with pytest.raises(DomainError) as e:
        rig.call(registry=rig.registry(run=reads))  # the rig's folder publishes nothing
    assert (e.value.code, e.value.details) == (ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("gone"))
    assert rig.floors.floor(K) == 0


# -- a joined operation's threads (S0230; the architecture read's question 2) ------------------------------------------


def test_a_burst_of_joined_calls_waits_on_at_most_two_threads(rig: Rig) -> None:
    """S0205 V1's claim, restated (S0230): at most two worker threads **wait** (the run whose job has started, and
    the one queued behind it, which every later call joins); each caller's finish (the gate asked again, the
    encoding) then takes a thread briefly, with no wait in it. The engine's queue is a lock here: a run marks itself
    started once it holds it, as a rebuild job does once the queue starts it. Pins the existing behaviour (it passes
    on the base commit; the claim was asked to be tested or restated)."""
    queue = threading.Lock()
    release = threading.Event()
    in_run = 0
    most = 0
    count = threading.Lock()

    def held(ctx: OpContext, inp: NoInput) -> Out:
        nonlocal in_run, most
        with count:
            in_run += 1
            most = max(most, in_run)
        with queue:
            ctx.started()
            assert release.wait(10)
        with count:
            in_run -= 1
        ctx.answered(V1)
        return Out(n=1)

    registry = Registry(
        (
            query(
                name="test.check",
                version=1,
                scope="ledger",
                summary="s",
                input=NoInput,
                output=Out,
                errors=(),
                run=held,
                joined=True,
            ),
        )
    )
    d = Dispatcher(registry, rig.host, to_thread.run_sync, strict=True)

    async def burst() -> list[Any]:
        first = asyncio.ensure_future(d.call("test.check", K, {}, TEST))
        while not queue.locked():
            await asyncio.sleep(0.01)
        rest = [asyncio.ensure_future(d.call("test.check", K, {}, TEST)) for _ in range(12)]
        await asyncio.sleep(0.3)
        waiting = in_run
        release.set()
        answers = list(await asyncio.gather(first, *rest))
        assert waiting == 2
        return answers

    answers = asyncio.run(burst())
    assert len(answers) == 13
    assert most == 2


# -- the key's level (S1008, BL-0518 K2; design S-K §5) ------------------------------------------------------------


def kind_registry(rig: Rig, kind: str) -> Registry:
    """A registry holding one operation of `kind` named `test.<kind>` (built around the registry's own checks, as
    `apply_registry` is: the level rule must hold whatever kind the registry lets through)."""

    def run(ctx: OpContext, inp: NoInput) -> Out:
        rig.ran.append(kind)
        ctx.answered(V1)
        return Out(n=1)

    op = Op(name=f"test.{kind}", version=1, kind=kind, scope="ledger", summary="s", input=NoInput, output=Out,  # pyright: ignore[reportArgumentType]
            errors=(), run=run)  # fmt: skip
    registry = object.__new__(Registry)
    object.__setattr__(registry, "ops", (op,))
    return registry


@pytest.mark.parametrize("kind", ["propose", "stage", "apply"])
def test_S1008_a_read_only_key_is_refused_every_kind_but_query_before_anything_runs(rig: Rig, kind: str) -> None:
    """Must not pass: a "Read only" key's propose, stage or apply runs (or is even validated or gated). Refused with
    `AGENT_READ_ONLY`, the key's name and level as details; the same key's query runs, and a "Read and change" key runs
    the same operation."""
    registry = kind_registry(rig, kind)
    rig.host.keys.level = "read"
    with pytest.raises(DomainError) as e:
        rig.call({}, caller=APP, registry=registry, name=f"test.{kind}")
    assert e.value.code == ErrorCode.AGENT_READ_ONLY
    assert e.value.details == AgentReadOnlyDetails(name="Tests", may="read")
    assert rig.ran == []
    assert rig.gate.asked == []
    assert rig.call({"limit": 2}, caller=APP).envelope.data == Out(n=2)  # its query runs
    rig.host.keys.level = "change"
    assert rig.call({}, caller=APP, registry=registry, name=f"test.{kind}").envelope.data == Out(n=1)
    assert rig.ran[-1] == kind


def test_S1008_a_level_lowered_after_the_routes_check_stops_a_write_not_yet_dispatched(rig: Rig) -> None:
    """The route admitted a "Read and change" key; the user set it to "Read only" before the dispatch. The dispatch
    reads the level in force now (in memory) and refuses: nothing runs."""
    registry = kind_registry(rig, "stage")
    assert rig.call({}, caller=APP, registry=registry, name="test.stage").envelope.data == Out(n=1)
    rig.host.keys.level = "read"
    with pytest.raises(DomainError) as e:
        rig.call({}, caller=APP, registry=registry, name="test.stage")
    assert e.value.code == ErrorCode.AGENT_READ_ONLY
    assert rig.ran == ["stage"]


@pytest.mark.parametrize("kind", ["propose", "stage", "apply"])
def test_S1008_the_window_and_the_assistant_have_no_level(rig: Rig, kind: str) -> None:
    rig.host.keys.level = "read"
    registry = kind_registry(rig, kind)
    rig.call({}, registry=registry, name=f"test.{kind}")
    rig.call({}, caller=Caller("assistant", None, "t1"), registry=registry, name=f"test.{kind}")
    assert rig.ran == [kind, kind]


def test_S1008_an_operation_offered_to_no_app_stays_unknown_to_a_read_only_key(rig: Rig) -> None:
    """A window-only operation is unknown to every app (T7): a "Read only" key learns nothing more of it."""
    rig.host.keys.level = "read"
    registry = kind_registry(rig, "stage")
    hidden = dataclasses.replace(registry.ops[0], agents=False)
    object.__setattr__(registry, "ops", (hidden,))
    with pytest.raises(DomainError) as e:
        rig.call({}, caller=APP, registry=registry, name="test.stage")
    assert e.value.code == ErrorCode.OPERATION_UNKNOWN


@pytest.mark.parametrize(
    ("may", "kind", "allowed"),
    [
        ("read", "query", True),
        ("read", "propose", False),
        ("read", "stage", False),
        ("read", "apply", False),
        ("change", "query", True),
        ("change", "propose", True),
        ("change", "stage", True),
        ("change", "apply", True),
        ("other", "query", False),  # fail closed: a level not ours allows nothing
        ("other", "apply", False),
    ],
)
def test_S1008_the_level_rule(may: str, kind: str, allowed: bool) -> None:
    """Design §5: `query` needs `read`, every other kind `change`."""
    assert level_allows(may, kind) is allowed  # pyright: ignore[reportArgumentType]


# -- S2517: whether the client left ------------------------------------------------------------------------------------


def test_S2517_a_read_that_declares_it_may_ask_whether_its_client_left(rig: Rig) -> None:
    said: list[bool] = []

    def run(ctx: OpContext, inp: Limit) -> Out:
        said.append(ctx.left())
        ctx.answered(V1)
        return Out(n=1)

    registry = rig.registry(run=run, stops_when_left=True)
    rig.call(registry=registry, left=lambda: True)
    rig.call(registry=registry)  # a caller whose edge cannot say (MCP): it has not left
    assert said == [True, False]


@pytest.mark.parametrize("kind", ["query", "stage", "apply"])
def test_S2517_an_operation_that_does_not_declare_it_cannot_ask(rig: Rig, kind: Any) -> None:
    """Must not pass: a write that asks, and stops half way. A declaration on a write does not help it: the registry
    refuses it, and past the registry (built around its check) the dispatcher still hands it nothing."""

    def run(ctx: OpContext, inp: Staged) -> Out:
        ctx.left()
        raise AssertionError

    for declared in (False, True) if kind != "query" else (False,):
        op = Op("test.asks", 1, kind, "ledger", "s", Staged, Out, (), run, stops_when_left=declared)
        registry = object.__new__(Registry)
        object.__setattr__(registry, "ops", (op,))
        with pytest.raises(LeftNotDeclared):
            rig.call({"request_id": f"r{declared}"}, registry=registry, name="test.asks", left=lambda: True)
