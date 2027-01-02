"""The operation declaration and the registry's rules (S0228; `design/specs/shared-layer.md` §2.1, §2.2).

Spec: §2.1 (the frozen fields; the registry refuses a name whose MCP form collides with another, longer than 64
characters, or outside `^[a-z0-9_.]+$`; the kind is a closed set and `idempotent` follows from it; a flat GET input,
else `transport="post"`), §2.2 (one explicit tuple). `app.ops.registry`'s docstring adds the slice's own policies: only
`query` served before S-W1, one joined operation, with no input and of a workspace scope. Each refusal sits beside the
declaration that must pass (EP-29).
"""

from __future__ import annotations

from typing import Annotated, Any, Final, Literal

import pytest
from pydantic import BaseModel, ConfigDict, Field

from app.domain.errors import DomainError
from app.main import REGISTRY
from app.ops.fields import RequestId
from app.ops.op import WORKSPACE_ERRORS, NoInput, Op, propose, query, stage
from app.ops.registry import Registry, RegistryError, registry_problems
from app.platform.errors import ErrorCode


class Out(BaseModel, frozen=True):
    n: int


class Flat(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    limit: int = 1
    tags: list[str] = []
    mode: Literal["a", "b"] = "a"
    name: str | None = None


class Inner(BaseModel):
    x: int


class Nested(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    inner: Inner


class Matrix(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rows: list[list[int]]


def run(ctx: Any, inp: Any) -> Out:
    return Out(n=1)


def op(name: str = "area.verb", **kw: Any) -> Op[Any, Any]:
    fields: dict[str, Any] = {
        "name": name,
        "version": 1,
        "scope": "ledger",
        "summary": "s",
        "input": NoInput,
        "output": Out,
        "errors": (),
        "run": run,
    }
    fields.update(kw)
    return query(**fields)


def problems(*ops: Op[Any, Any]) -> str:
    with pytest.raises(RegistryError) as e:
        Registry(ops)
    return str(e.value)


# -- names ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["area.verb", "transactions.list", "import.rules.create", "query.sql", "a1.b_2", "x" * 30 + "." + "y" * 33]
)
def test_a_name_of_area_verb_words_up_to_64_characters_is_accepted(name: str) -> None:
    assert Registry((op(name),)).get(name).name == name


@pytest.mark.parametrize(
    "name",
    [
        "verb",
        "Area.verb",
        "area.Verb",
        "area-x.verb",
        "area.verb.",
        ".area.verb",
        "area..verb",
        "area.1verb",
        "a b.c",
        "area/verb",
        "area.vérb",
        "",
    ],
)
def test_a_name_outside_area_verb_is_refused(name: str) -> None:
    assert "area.verb[_object]" in problems(op(name))


def test_a_name_longer_than_64_characters_is_refused() -> None:
    name = "x" * 31 + "." + "y" * 33
    assert len(name) == 65
    assert "at most 64" in problems(op(name))


def test_two_names_with_the_same_mcp_form_are_refused() -> None:
    assert "has the MCP name of 'a.b_c'" in problems(op("a.b_c"), op("a.b.c"))
    assert "has the MCP name of 'a_b.c'" in problems(op("a_b.c"), op("a.b_c"))


def test_a_name_registered_twice_is_refused() -> None:
    assert "registered twice" in problems(op(), op())


def test_two_different_names_pass() -> None:
    assert [
        o.name
        for o in Registry(
            (
                op("a.b"),
                op("a.c"),
            )
        ).ops
    ] == ["a.b", "a.c"]


def test_an_unknown_name_is_not_found() -> None:
    """S0230 (the architecture read's overflow): a `DomainError` of the registry's code, so an MCP tool call naming no
    operation gets an answer, never a bare `LookupError`."""
    with pytest.raises(DomainError) as e:
        Registry((op(),)).get("area.other")
    assert e.value.code == ErrorCode.OPERATION_UNKNOWN
    assert Registry((op(),)).get("area.verb").name == "area.verb"


# -- version, kind, transport -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("version", [0, -1])
def test_a_version_below_one_is_refused(version: int) -> None:
    assert "a version is 1 or more" in problems(op(version=version))


class Staged(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: RequestId


def test_a_stage_is_served_as_a_post_that_writes_no_ledger() -> None:
    """S0240 round 3: its first operation, `changes.set_aside_damaged` (shared-layer §2.1: machine-local state)."""
    declared = Op("area.verb", 1, "stage", "ledger", "s", Staged, Out, (ErrorCode.REQUEST_ID_REUSED,), run)
    assert registry_problems((declared,)) == []
    assert (declared.method, declared.writes, declared.idempotent) == ("POST", "none", True)


@pytest.mark.parametrize("name", ["area.verb", "changes.apply_v2", "changes.applyx", "change.apply", "changes.get"])
def test_an_apply_other_than_changes_apply_is_refused(name: str) -> None:
    """S0238 (shared-layer §2.1: "`apply`: only `changes.apply`"): the one way a ledger is written."""
    declared = Op(name, 1, "apply", "ledger", "s", NoInput, Out, (), run)
    assert "only changes.apply is an apply" in problems(declared)


def test_changes_apply_is_served_as_the_one_apply() -> None:
    declared = Op("changes.apply", 1, "apply", "ledger", "s", NoInput, Out, (), run)
    assert registry_problems((declared,)) == []
    assert (declared.kind, declared.method, declared.writes, declared.idempotent) == ("apply", "POST", "ledger", True)


@pytest.mark.inv("INV-22")
@pytest.mark.parametrize("code", [ErrorCode.BUSY, ErrorCode.QUERY_REFUSED, ErrorCode.DRAFT_UNKNOWN])
def test_s1052_an_apply_declaring_a_code_without_an_outcome_is_refused(code: ErrorCode) -> None:
    """S1052 (BL-1041): every refusal of the one save states what it proves about the save (`ErrorSpec.outcome`);
    must not pass: a code the registry gives none."""
    declared = Op("changes.apply", 1, "apply", "ledger", "s", NoInput, Out, (code,), run)
    assert f"{code} has no outcome in the error registry" in problems(declared)


def test_s1052_a_query_may_declare_a_code_without_an_outcome() -> None:
    """The guard is the apply's: no other kind asks for a save."""
    assert registry_problems((op(errors=(ErrorCode.BUSY,)),)) == []


def test_the_products_registry_has_exactly_one_apply() -> None:
    from app.main import REGISTRY

    assert [o.name for o in REGISTRY.ops if o.kind == "apply"] == ["changes.apply"]


def test_a_propose_is_served_since_s0236() -> None:
    """S0236 (BL-0400): `transactions.add` is the first propose; its constructor declares no transport (always POST)."""
    declared = propose(
        name="area.verb", version=1, scope="ledger", summary="s", input=NoInput, output=Out, errors=(), run=run
    )
    assert declared.kind == "propose"
    assert registry_problems((declared,)) == []
    assert (declared.method, declared.writes, declared.idempotent) == ("POST", "none", False)


PREVIEWING_PROPOSES: Final = (
    "changes.propose_undo",
    "reconcile.propose_check",
    "reconcile.propose_check_delete",  # S2006
    "reconcile.propose_check_edit",  # S2006
    "transactions.add",
    "transactions.propose_changes",
    "transactions.propose_delete",
    "transactions.propose_edit",
)
"""S1060's inventory, by behaviour: the proposes whose run plans through the workspace's preview
(`WorkspaceContainer.preview` → `app.workspaces.writes.submit_preview`; read from each run's source: `add.py`,
`propose.py`'s `_plan`, `undo.py`, `checks.py`)."""


def test_s1060_every_propose_plans_through_the_preview_and_declares_its_size_refusal() -> None:
    """S1060 (BL-1137): the preview refuses a change too large for one activity-list record (`CHANGE_TOO_LARGE`), so
    every propose that plans through it declares the code (an undeclared code is answered `INTERNAL`). Must not pass:
    a propose added without being classified here (the inventory), or one that does not declare it."""
    from app.main import REGISTRY

    proposes = sorted(o.name for o in REGISTRY.ops if o.kind == "propose")
    assert proposes == sorted(PREVIEWING_PROPOSES)
    # round 1 (RT1-F3, V1): an undo's plan is refused with its own code, whose next step an undo can take
    code = {
        n: ErrorCode.UNDO_TOO_LARGE if n == "changes.propose_undo" else ErrorCode.CHANGE_TOO_LARGE for n in proposes
    }
    assert [n for n in proposes if code[n] not in REGISTRY.get(n).all_errors()] == []
    assert [
        n for n in proposes if n != "changes.propose_undo" and ErrorCode.UNDO_TOO_LARGE in REGISTRY.get(n).all_errors()
    ] == []


def test_a_post_transport_is_for_queries_only() -> None:
    declared = Op("area.verb", 1, "stage", "ledger", "s", NoInput, Out, (), run, transport="post")
    assert "only a query declares its transport" in problems(declared)


@pytest.mark.parametrize(
    ("kind", "idempotent", "method", "writes"),
    [
        ("query", True, "GET", "none"),
        ("propose", False, "POST", "none"),
        ("stage", True, "POST", "none"),
        ("apply", True, "POST", "ledger"),
    ],
)
def test_idempotent_method_and_writes_follow_from_the_kind(
    kind: Any, idempotent: bool, method: str, writes: str
) -> None:
    declared = Op("area.verb", 1, kind, "ledger", "s", NoInput, Out, (), run)
    assert (declared.idempotent, declared.method, declared.writes) == (idempotent, method, writes)


def test_a_post_query_is_served_as_post_and_writes_nothing() -> None:
    declared = op(transport="post", input=Nested)
    assert (declared.method, declared.writes) == ("POST", "none")
    Registry((declared,))


# -- GET inputs are flat ----------------------------------------------------------------------------------------------


class Addressed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    workspace: str


class Named(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    workspace_name: str


@pytest.mark.parametrize("transport", ["get", "post"])
def test_S0230_an_input_field_named_workspace_is_refused(transport: Any) -> None:
    """The MCP tool's input is the operation's input plus `workspace` (shared-layer §2.3): an input of its own named
    so would collide (the architecture read's overflow)."""
    assert "an input field may not be named workspace" in problems(op(input=Addressed, transport=transport))
    assert "workspace" in problems(op(input=Addressed, scope="app"))


class Aliased(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ws: str = Field(alias="workspace")


def test_S0230_a_field_whose_wire_name_is_workspace_is_refused() -> None:
    assert "an input field may not be named workspace" in problems(op(input=Aliased))


def test_S0230_a_field_that_only_starts_with_workspace_passes() -> None:
    Registry((op(input=Named),))


def test_a_flat_get_input_is_accepted() -> None:
    Registry((op(input=Flat),))


@pytest.mark.parametrize("model", [Nested, Matrix])
def test_a_get_input_that_is_not_flat_is_refused(model: type[BaseModel]) -> None:
    assert 'declare transport="post"' in problems(op(input=model))


# -- joined -----------------------------------------------------------------------------------------------------------


def test_one_joined_operation_without_input_on_a_workspace_is_accepted() -> None:
    Registry(
        (
            op(joined=True),
            op("area.other"),
        )
    )


def test_a_joined_operation_with_input_is_refused() -> None:
    assert "takes no input" in problems(op(joined=True, input=Flat))


def test_an_app_scope_joined_operation_is_refused() -> None:
    assert "is a workspace operation" in problems(op(joined=True, scope="app"))


def test_a_second_joined_operation_is_refused() -> None:
    assert "only one operation may be joined" in problems(op("a.b", joined=True), op("a.c", joined=True))


# -- the codes ---------------------------------------------------------------------------------------------------------


def test_every_operation_answers_its_scopes_implied_codes_and_its_own() -> None:
    declared = op(errors=(ErrorCode.QUERY_REFUSED,))
    assert declared.all_errors() == WORKSPACE_ERRORS | {ErrorCode.QUERY_REFUSED}
    assert ErrorCode.WORKSPACE_NOT_OPEN not in op(scope="app").all_errors()


def test_every_problem_is_listed_at_once() -> None:
    text = problems(op("Bad"), op(version=0))
    assert "area.verb[_object]" in text
    assert "a version is 1 or more" in text


# -- the product's registry -------------------------------------------------------------------------------------------


def test_the_products_registry_holds_the_shared_layers_first_operations() -> None:
    assert sorted(o.name for o in REGISTRY.ops) == [
        "accounts.balances",
        "accounts.get",
        "accounts.list",
        "agents.allow",  # S1038
        "agents.get",  # S1038
        "agents.keys.change",  # S1038
        "agents.keys.create",  # S1038
        "agents.keys.list",  # S1038
        "agents.keys.remove",  # S1038
        "agents.keys.revoke",  # S1038
        "ai.provider.get",  # S1508
        "ai.provider.header.clear",
        "ai.provider.header.set",
        "ai.provider.key.clear",
        "ai.provider.key.set",
        "ai.provider.models",
        "ai.provider.set",
        "ai.provider.test",
        "changes.apply",
        "changes.get",
        "changes.list",
        "changes.mark_reviewed",
        "changes.propose_undo",
        "changes.save_guard",  # S1073
        "changes.set_aside_damaged",
        "commodities.list",  # S1055
        "dashboard_themes.list",  # S2513
        "dashboards.catalog",  # S2502
        "dashboards.get",  # S2505
        "dashboards.list",  # S2505
        "dashboards.run",  # S2514
        "dashboards.validate",  # S2500
        "guide.get",  # S0333
        "import.add_blank",  # S1526
        "import.drafts.list",  # S1500
        "import.drafts.totals",  # S1517
        "import.drafts.update",  # S1516
        "import.parse_file",
        "import.rules.get",  # S1537
        "import.rules.list",  # S1537
        "import.rules.try",  # S1537
        "import.sessions.discard",
        "import.sessions.get",
        "import.sessions.list",
        "import.stage_rows",  # S1518
        "investments.get",  # S3001
        "investments.holdings",  # S3001
        "investments.layouts",  # S3003
        "ledger.errors",
        "metadata.vocabulary",
        "query.schema",
        "query.sql",
        "reconcile.propose_check",
        "reconcile.propose_check_delete",  # S2006
        "reconcile.propose_check_edit",  # S2006
        "reconcile.status",
        "secrets.clear",  # S1506
        "secrets.set",  # S1506
        "transactions.add",
        "transactions.drafts.discard",  # S1012
        "transactions.drafts.get",  # S1012
        "transactions.drafts.settle",  # S1066
        "transactions.drafts.stage",  # S1012
        "transactions.get",  # S1013
        "transactions.list",
        "transactions.of_targets",  # S1067
        "transactions.propose_changes",  # S1013
        "transactions.propose_delete",
        "transactions.propose_edit",
        "transactions.totals",
        "workspace.version",
        "workspaces.current",
    ]
    assert isinstance(REGISTRY.ops, tuple)  # immutable: nothing registers at run time (INV-11)


# -- a stage's request_id (shared-layer §2.8, B-J13; BL-0498 part 1; S0307) ------------------------------------------


class NoRequestId(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    session_id: str


class OptionalRequestId(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: RequestId | None = None


class DefaultedRequestId(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: RequestId = "00000000-0000-4000-8000-000000000000"


class AnyText(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: str


class UpperCaseUuid(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: Annotated[str, Field(pattern=r"^[0-9A-F-]{36}$")]


@pytest.mark.parametrize("model", [NoInput, NoRequestId, OptionalRequestId, DefaultedRequestId, AnyText, UpperCaseUuid])
def test_a_stage_without_a_required_request_id_of_the_kernels_form_is_refused(model: type[BaseModel]) -> None:
    declared = stage(
        name="area.verb", version=1, scope="ledger", summary="s", input=model, output=Out, errors=(), run=run
    )
    assert "a stage's input has a required request_id" in problems(declared)


def test_a_stage_with_the_kernels_request_id_passes() -> None:
    declared = stage(
        name="area.verb",
        version=1,
        scope="ledger",
        summary="s",
        input=Staged,
        output=Out,
        errors=(ErrorCode.REQUEST_ID_REUSED,),
        run=run,
    )
    assert registry_problems((declared,)) == []


def test_no_stage_is_exempt_and_every_stage_of_the_product_has_the_kernels_request_id() -> None:
    """F9 (owner, 2026-12-12: "Add request_id (Recommended)"): the two trail stages take one like every stage."""
    import app.ops.registry as registry

    assert not hasattr(registry, "REQUEST_ID_EXEMPT")
    stages = [op for op in REGISTRY.ops if op.kind == "stage"]
    assert {op.name for op in stages} >= {"changes.set_aside_damaged", "changes.mark_reviewed"}
    for op in stages:
        assert registry_problems((op,)) == [], op.name


def test_a_stage_whose_repeats_its_own_state_answers_is_declared_so() -> None:
    """A stage either keeps the answers its repeats get (the session store's answer files: `own_answers`) or has the
    kernel's answer book answer them; only a stage declares either."""
    declared = Op("area.verb", 1, "query", "ledger", "s", NoInput, Out, (), run, own_answers=True)
    assert "only a stage keeps its own answers" in problems(declared)


def test_queue_keys_are_for_a_stage_or_a_propose_from_staged_state_only() -> None:
    """S1013: a propose from a draft takes the draft's turn (A-transactions B.2.2); a query or an apply never does."""
    for kind in ("query", "apply"):
        declared = Op("area.verb", 1, kind, "ledger", "s", NoInput, Out, (), run, queues=lambda caller, inp: ("k",))
        assert "only a stage, or a propose from staged state, runs in a session's queue" in problems(declared), kind
    declared = Op("area.verb", 1, "propose", "ledger", "s", NoInput, Out, (), run, queues=lambda caller, inp: ("k",))
    assert not any("session's queue" in p for p in registry_problems((declared,)))


def test_every_stage_declares_that_a_reused_request_id_is_refused() -> None:
    """RT2-3: a request id sent again with another body is `REQUEST_ID_REUSED`, for every workspace stage in the
    answer book (an app stage has no book, S1038; `secrets.set` and `secrets.clear` are declared outside it, S1506:
    nothing raises it for them)."""
    declared = stage(
        name="area.verb", version=1, scope="ledger", summary="s", input=Staged, output=Out, errors=(), run=run
    )
    assert "a stage declares REQUEST_ID_REUSED" in problems(declared)
    for op in REGISTRY.ops:
        if op.kind == "stage" and op.scope != "app" and op.answer_book:
            assert ErrorCode.REQUEST_ID_REUSED in op.errors, op.name


# -- S0311 (BL-0395): an operation's own bound on agent calls --------------------------------------------------------


def test_s0311_an_operation_may_bound_its_agent_calls_from_one() -> None:
    Registry((op(agents_at_once=1),))
    Registry((op(agents_at_once=3),))


@pytest.mark.parametrize("n", [0, -1])
def test_s0311_a_bound_below_one_is_refused(n: int) -> None:
    """Must not pass: a bound of 0, which would answer `BUSY` to every agent call of it."""
    assert "agents_at_once is 1 or more" in problems(op(agents_at_once=n))


def test_s0311_a_bound_on_an_operation_not_offered_to_agents_is_refused() -> None:
    assert "only an operation offered to agents" in problems(op(agents_at_once=1, agents=False))


# -- S2520 (BL-0631): a named group of operations that share their agent slots -----------------------------------------


def test_s2520_operations_of_one_group_state_one_bound() -> None:
    """Must not pass: a group with two bounds (whose holds?), a group with none (its name would promise a limit nobody
    counts), or a name that could be an operation's own."""
    one = op("area.one", agents_at_once=1, agent_heap_group="sql")
    Registry((one, op("area.two", agents_at_once=1, agent_heap_group="sql")))
    Registry((one, op("area.two", agents_at_once=2, agent_heap_group="other")))
    assert "state different bounds" in problems(one, op("area.two", agents_at_once=2, agent_heap_group="sql"))
    assert "states agents_at_once" in problems(op(agent_heap_group="sql"))
    for name in ("", "area.one", "SQL"):
        assert "a group's name" in problems(op(agents_at_once=1, agent_heap_group=name)), name


def test_s2520_the_products_one_group_is_the_two_that_run_sql() -> None:
    grouped = {(one.name, one.agent_heap_group, one.agents_at_once) for one in REGISTRY.ops if one.agent_heap_group}
    assert grouped == {("query.sql", "sql", 1), ("dashboards.run", "sql", 1)}


def test_only_a_window_only_stage_of_its_own_is_kept_out_of_the_answer_book() -> None:
    """S1506 (shared-layer §2.8 "Named exemptions"; T23): `answer_book=False` is for a stage the window alone calls,
    with no answers and no queue of its own (`secrets.set`, `secrets.clear`); it need not declare `REQUEST_ID_REUSED`,
    which only the answer book raises. Anything else declaring it is refused."""
    rule = "only a window-only stage with no answers or queue of its own is kept out of the answer book (S1506)"
    fine = Op("area.verb", 1, "stage", "config", "s", Staged, Out, (), run, agents=False, answer_book=False)
    assert registry_problems((fine,)) == []
    for wrong in (
        Op("area.verb", 1, "query", "config", "s", NoInput, Out, (), run, agents=False, answer_book=False),
        Op("area.verb", 1, "stage", "config", "s", Staged, Out, (ErrorCode.REQUEST_ID_REUSED,), run, answer_book=False),
        Op(
            "area.verb",
            1,
            "stage",
            "config",
            "s",
            Staged,
            Out,
            (),
            run,
            agents=False,
            own_answers=True,
            answer_book=False,
        ),
        Op(
            "area.verb",
            1,
            "stage",
            "config",
            "s",
            Staged,
            Out,
            (),
            run,
            agents=False,
            queues=lambda c, i: ("k",),
            answer_book=False,
        ),
    ):
        assert rule in problems(wrong)


# -- S1038 (BL-1036, Θ2 P1; OQ-1 B): an operation declares a config write ----------------------------------------------


def config_stage(**kw: Any) -> Op[Any, Any]:
    fields: dict[str, Any] = {
        "name": "area.verb",
        "version": 1,
        "scope": "app",
        "summary": "s",
        "input": Staged,
        "output": Out,
        "errors": (),
        "run": run,
        "agents": False,
        "writes": "config",
    }
    fields.update(kw)
    return stage(**fields)


def test_s1038_a_window_only_stage_declares_a_config_write() -> None:
    """OQ-1 B: a window-only app-file write is a registry operation with no plan (an app-scope stage, as L-assistant's
    `settings.app.set` and L-workspaces' `workspaces.rename`); its route says `x-ft-writes: config`."""
    declared = config_stage()
    assert registry_problems((declared,)) == []
    assert (declared.kind, declared.method, declared.writes) == ("stage", "POST", "config")


def test_s1038_a_config_write_an_ai_may_call_is_refused_as_a_direct_write() -> None:
    """OQ-1 B (owner, 2026-12-18): an AI-allowed config write proposes and applies, with its trail entry and Undo;
    never a direct write an AI app or the assistant could call."""
    assert "a config write an AI may call goes through propose and changes.apply" in problems(config_stage(agents=True))


@pytest.mark.parametrize("kind", ["query", "propose", "apply"])
def test_s1038_only_a_stage_declares_a_config_write(kind: Any) -> None:
    name = "changes.apply" if kind == "apply" else "area.verb"
    declared = Op(name, 1, kind, "app", "s", NoInput, Out, (), run, agents=False, declared_writes="config")
    assert "only a stage declares a config write" in problems(declared)


def test_s1038_a_stage_that_declares_nothing_writes_nothing_and_apply_writes_the_ledger() -> None:
    plain = stage(name="area.verb", version=1, scope="app", summary="s", input=Staged, output=Out, errors=(), run=run)
    assert (plain.declared_writes, plain.writes) == ("none", "none")
    assert Op("changes.apply", 1, "apply", "ledger", "s", NoInput, Out, (), run).writes == "ledger"


def test_s1038_an_app_stage_has_no_answer_book_so_it_need_not_declare_request_id_reused() -> None:
    """The dispatcher's answer book is the open workspace's (`app.workspaces.answers`); an app-scope stage runs again on
    a repeat (L-workspaces WS1 builds the app's book), so `REQUEST_ID_REUSED` is a workspace stage's code."""
    assert registry_problems((config_stage(errors=()),)) == []
    assert "a stage declares REQUEST_ID_REUSED" in problems(config_stage(scope="ledger", errors=()))


def test_s1038_every_config_write_of_the_product_is_window_only() -> None:
    writers = [o for o in REGISTRY.ops if o.writes == "config"]
    assert {o.name for o in writers} >= {
        "agents.allow",
        "agents.keys.create",
        "agents.keys.change",
        "agents.keys.revoke",
        "agents.keys.remove",
        "ai.provider.set",  # S1513: lane/import's window-only writes meet S1038's rule at the merge
        "ai.provider.key.set",
        "ai.provider.key.clear",
        "ai.provider.header.set",
        "ai.provider.header.clear",
        "ai.provider.test",
        "secrets.set",
        "secrets.clear",
    }
    assert all(o.kind == "stage" and not o.agents for o in writers)


def test_s1038_a_config_scope_stage_declares_request_id_reused_too() -> None:
    """@regression-guard (S1038 fix round 1, the verifier's F3: mutant M9 read the exemption as "not a ledger stage";
    passes on 22a8e19c). A workspace stage of the `config` scope has the open workspace's answer book as a `ledger`
    one does, so it declares `REQUEST_ID_REUSED`; only an app stage is exempt."""
    plain: dict[str, Any] = {
        "name": "area.verb",
        "version": 1,
        "summary": "s",
        "input": Staged,
        "output": Out,
        "run": run,
    }
    assert "a stage declares REQUEST_ID_REUSED" in problems(stage(scope="config", errors=(), **plain))
    assert registry_problems((stage(scope="config", errors=(ErrorCode.REQUEST_ID_REUSED,), **plain),)) == []


# -- S2517: an operation that stops when its client leaves -------------------------------------------------------------


@pytest.mark.parametrize("kind", ["propose", "stage", "apply"])
def test_s2517_only_a_read_stops_when_its_client_leaves(kind: Any) -> None:
    """Must not pass: a write that ends because nobody waits for its answer."""
    declared = Op("area.verb", 1, kind, "ledger", "s", Staged, Out, (), run, stops_when_left=True)
    assert "only a query stops when its client leaves" in problems(declared)


def test_s2517_a_run_that_callers_share_does_not_stop_for_one_of_them() -> None:
    declared = op(input=NoInput, joined=True, stops_when_left=True)
    assert "a joined operation's run is every caller's" in problems(declared)
    Registry((op(stops_when_left=True),))


def test_s2517_the_products_operations_that_stop_when_their_client_leaves() -> None:
    assert {(one.name, one.kind) for one in REGISTRY.ops if one.stops_when_left} == {
        ("dashboards.run", "query"),
        ("import.rules.try", "query"),  # S1537
    }
    assert [one.name for one in REGISTRY.ops if one.newest_only] == ["import.rules.try"]
