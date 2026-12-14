"""Tool guidance for AI apps, checked without a model (S0333, BL-0625; `design/specs/shared-layer.md` §4.6,
`design/specs/conventions.md` §7).

Spec: §4.6 item 4 ("every agent-visible tool has at least one `use_for` job; every job of `JOBS` has exactly one owner
(no two tools claim one job; a job no tool owns is an error); every `not_for` names a job another tool owns; every
rendered description is within the bound; every error code an agent tool declares has a `next_step`, and every `see`
names an agent-visible tool; every guide recipe names only agent-visible tools, and every tool named in
`INSTRUCTIONS` exists. A failure names the tool and the rule."), item 2 (a wrong-tool refusal's registry entry carries
`see`, the right tool, and its `next_step` names it), item 3 (recipes are about multi-step jobs only), conventions §7
(a job is a user's intent in one sentence, with no tool names). As built (S0333 D2): a job whose tool is planned
(`app.mcp.jobs.PLANNED`, with the backlog row that builds it) is the one job no tool owns; it is stale once a tool
owns it.

The check is `guidance_problems`, run on the product's catalogue (it must answer nothing) and, rule by rule, on a
planted catalogue that breaks exactly that rule (EP-29: each rule beside the case that must not pass).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from app.main import REGISTRY
from app.mcp.guide import RECIPES, Recipe, RecipeStep
from app.mcp.jobs import JOBS, MAX_DESCRIPTION, PLANNED, GuideJob, describe
from app.mcp.server import INSTRUCTIONS, KEYLESS_INSTRUCTIONS
from app.ops.op import NoInput, Op, WrongTool, query
from app.platform.errors import ErrorCode, ErrorSpec, spec_for, specs

pytestmark = pytest.mark.cap("CAP-MCP-SERVER")

REPO = Path(__file__).resolve().parents[3]
BACKLOG_ROW = re.compile(r"^\| (BL-\d{4}) \|", re.MULTILINE)
SNAKE = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")

NO_JOB = "an agent-visible tool names no use_for job"
UNKNOWN_JOB = "names a job that is not in JOBS"
TWO_OWNERS = "a job is claimed by two tools"
NO_OWNER = "a job no tool owns (and no tool is planned for)"
PLANNED_OWNED = "a planned job that a tool owns (remove it from PLANNED)"
PLANNED_NO_ROW = "a planned job whose backlog row does not exist"
NOT_FOR_OWN = "a not_for names the tool's own job"
NOT_FOR_NOBODY = "a not_for names a job no other tool owns"
TOO_LONG = f"the rendered description is over {MAX_DESCRIPTION} characters"
NO_NEXT_STEP = "a declared error code has no next_step"
UNKNOWN_CODE = "a declared error code is not in the registry"
SEE_NO_TOOL = "a see names no agent-visible tool"
WRONG_NOT_DECLARED = "a wrong-tool code is not among the tool's errors"
WRONG_SEE = "a wrong-tool code's see is not its job's owner"
WRONG_STEP = "a wrong-tool code's next_step does not name its see"
RECIPE_TOOL = "a recipe step names no agent-visible tool"
RECIPE_ONE_TOOL = "a recipe takes fewer than two tools"
RECIPE_TWICE = "a recipe topic is listed twice"
INSTRUCTIONS_TOOL = "the instructions name a tool that does not exist"
JOB_NAMES_TOOL = "a job's sentence names a tool"
JOB_NOT_A_SENTENCE = "a job is one plain sentence: lower-case first word, no final full stop, no backticks"
JOB_TWICE = "a job key is listed twice"


def backlog_ids() -> frozenset[str]:
    return frozenset(BACKLOG_ROW.findall((REPO / "design" / "backlog.md").read_text("utf-8")))


def guidance_problems(
    ops: Sequence[Op[Any, Any]],
    *,
    jobs: Sequence[GuideJob] = JOBS,
    planned: Sequence[tuple[str, str]] = PLANNED,
    registry: Sequence[ErrorSpec] | None = None,
    recipes: Sequence[Recipe] = RECIPES,
    instructions: Sequence[str] = (INSTRUCTIONS, KEYLESS_INSTRUCTIONS),
    rows: frozenset[str] | None = None,
) -> list[str]:
    """Every way the catalogue breaks §4.6 item 4, each as `<tool or job>: <rule>`; empty when it holds."""
    specs_by_code = {s.code: s for s in (specs() if registry is None else registry)}
    rows = backlog_ids() if rows is None else rows
    agent_ops = [op for op in ops if op.agents]
    tools = {op.mcp_name for op in agent_ops}
    areas = {op.mcp_name.split("_")[0] for op in ops}
    job_keys = [j.key for j in jobs]
    planned_jobs = dict(planned)
    out: list[str] = []

    for key in {k for k in job_keys if job_keys.count(k) > 1}:
        out.append(f"{key}: {JOB_TWICE}")
    for j in jobs:
        if any(word.split("_")[0] in areas for word in SNAKE.findall(j.does)):
            out.append(f"{j.key}: {JOB_NAMES_TOOL}")
        if not j.does or j.does[0] != j.does[0].lower() or j.does.rstrip().endswith(".") or "`" in j.does:
            out.append(f"{j.key}: {JOB_NOT_A_SENTENCE}")

    owners: dict[str, list[str]] = {}
    for op in agent_ops:
        if not op.use_for:
            out.append(f"{op.mcp_name}: {NO_JOB}")
        for key in op.use_for:
            if key not in job_keys:
                out.append(f"{op.mcp_name}: {UNKNOWN_JOB} ({key})")
            owners.setdefault(key, []).append(op.mcp_name)
    for key, claimed in owners.items():
        if len(claimed) > 1:
            out.append(f"{key}: {TWO_OWNERS} ({', '.join(claimed)})")
    for key in job_keys:
        if key not in owners and key not in planned_jobs:
            out.append(f"{key}: {NO_OWNER}")
    for key, row in planned_jobs.items():
        if key not in job_keys:
            out.append(f"{key}: {UNKNOWN_JOB}")
        if key in owners:
            out.append(f"{key}: {PLANNED_OWNED}")
        if row not in rows:
            out.append(f"{key}: {PLANNED_NO_ROW} ({row})")

    for op in agent_ops:
        for key in op.not_for:
            if key not in job_keys:
                out.append(f"{op.mcp_name}: {UNKNOWN_JOB} ({key})")
            elif key in op.use_for:
                out.append(f"{op.mcp_name}: {NOT_FOR_OWN} ({key})")
            elif key not in owners and key not in planned_jobs:
                out.append(f"{op.mcp_name}: {NOT_FOR_NOBODY} ({key})")
        if len(describe(op, ops, jobs=jobs, planned=planned)) > MAX_DESCRIPTION:
            out.append(f"{op.mcp_name}: {TOO_LONG}")
        for code in sorted(op.all_errors()):
            spec = specs_by_code.get(code)
            if spec is None:
                out.append(f"{op.mcp_name}: {UNKNOWN_CODE} ({code})")
            elif not spec.next_step.strip():
                out.append(f"{op.mcp_name}: {NO_NEXT_STEP} ({code})")
        for wrong in op.wrong_tool:
            if wrong.code not in op.all_errors():
                out.append(f"{op.mcp_name}: {WRONG_NOT_DECLARED} ({wrong.code})")
            if wrong.job not in job_keys:
                out.append(f"{op.mcp_name}: {UNKNOWN_JOB} ({wrong.job})")
            spec = specs_by_code.get(wrong.code)
            if spec is None:
                continue
            owner = owners.get(wrong.job, [None])[0]
            if spec.see != owner:
                out.append(f"{op.mcp_name}: {WRONG_SEE} ({wrong.code})")
            if spec.see is not None and spec.see not in spec.next_step:
                out.append(f"{op.mcp_name}: {WRONG_STEP} ({wrong.code})")

    for spec in specs_by_code.values():
        if spec.see is not None and spec.see not in tools:
            out.append(f"{spec.code}: {SEE_NO_TOOL} ({spec.see})")

    topics = [r.topic for r in recipes]
    for topic in {t for t in topics if topics.count(t) > 1}:
        out.append(f"{topic}: {RECIPE_TWICE}")
    for recipe in recipes:
        for step in recipe.steps:
            if step.tool not in tools:
                out.append(f"{recipe.topic}: {RECIPE_TOOL} ({step.tool})")
        if len({step.tool for step in recipe.steps}) < 2:
            out.append(f"{recipe.topic}: {RECIPE_ONE_TOOL}")

    for text in instructions:
        for word in sorted(set(SNAKE.findall(text))):
            if word.split("_")[0] in areas and word not in tools:
                out.append(f"{word}: {INSTRUCTIONS_TOOL}")
    return out


# -- the product's catalogue -------------------------------------------------------------------------------------------


def test_the_products_catalogue_holds_every_rule() -> None:
    assert guidance_problems(REGISTRY.ops) == []


def test_the_population_every_agent_visible_operation_of_the_registry() -> None:
    """The inventory (§4.6 item 1: "every existing agent-visible operation given its jobs"): the registry's operations
    offered to agents, by behaviour (`Op.agents`), each with a job; counted so a change in the set is seen here."""
    offered = [op for op in REGISTRY.ops if op.agents]
    assert len(offered) == 19  # S0333: 18 tools before, and guide_get
    assert all(op.use_for for op in offered)
    hidden = [op.mcp_name for op in REGISTRY.ops if not op.agents]
    assert hidden == ["changes_mark_reviewed"]


def test_a_tools_description_is_its_summary_then_its_jobs_then_what_it_is_not_for() -> None:
    totals = REGISTRY.get("transactions.totals")
    text = describe(totals, REGISTRY.ops)
    summary, use, never = text.split("\n")
    assert summary == totals.summary
    assert use.startswith("Use for: total the transactions")
    assert use.endswith(".")
    assert never.startswith("Not for: ")
    assert "(use accounts_balances)" in never
    assert "(use transactions_list)" in never
    assert never.endswith(".")


def test_a_not_for_on_a_planned_job_says_there_is_no_tool_yet() -> None:
    text = describe(REGISTRY.get("transactions.add"), REGISTRY.ops)
    assert "Not for: change an existing transaction" in text
    assert "(no tool for this yet: ask the user to do it in Finzytrack)" in text


def test_a_tool_with_no_jobs_is_described_by_its_summary_alone() -> None:
    bare = op("test.bare")
    assert describe(bare, (bare,)) == "s"


def test_the_one_planned_job_is_changing_a_transaction_until_its_tool_lands() -> None:
    """S0333 D2: `transactions.propose_edit` (A-transactions TS6) takes `txn.change`; BL-0627 removes the plan then."""
    assert PLANNED == (("txn.change", "BL-0627"),)


# -- each rule beside the planted catalogue that must not pass ---------------------------------------------------------


class Out(BaseModel):
    pass


def _run(ctx: object, inp: NoInput) -> Out:
    return Out()


def op(
    name: str,
    *,
    use_for: tuple[str, ...] = (),
    not_for: tuple[str, ...] = (),
    agents: bool = True,
    summary: str = "s",
    errors: tuple[ErrorCode, ...] = (),
    wrong_tool: tuple[WrongTool, ...] = (),
) -> Op[Any, Any]:
    made: Op[Any, Any] = query(
        name=name,
        version=1,
        scope="app",
        summary=summary,
        input=NoInput,
        output=Out,
        errors=errors,
        run=_run,
        agents=agents,
        use_for=use_for,
        not_for=not_for,
        wrong_tool=wrong_tool,
    )
    return made


JOB_A = GuideJob("test.a", "do the first thing")
JOB_B = GuideJob("test.b", "do the second thing")
TWO_JOBS = (JOB_A, JOB_B)
GOOD = (op("test.one", use_for=("test.a",)), op("test.two", use_for=("test.b",), not_for=("test.a",)))
GOOD_RECIPE = Recipe("both", "do both things", (RecipeStep("test_one", "first"), RecipeStep("test_two", "then")), ())


def unseen() -> tuple[ErrorSpec, ...]:
    """The registry with no `see` (the product's name the product's tools, which a planted catalogue does not have)."""
    return tuple(replace(s, see=None) for s in specs())


def _seeing(see: str | None, next_step: str) -> tuple[ErrorSpec, ...]:
    return tuple(replace(s, see=see, next_step=next_step) if s.code == ErrorCode.BUSY else s for s in unseen())


def planted(ops: Iterable[Op[Any, Any]] = GOOD, **kw: Any) -> list[str]:
    kw.setdefault("jobs", TWO_JOBS)
    kw.setdefault("planned", ())
    kw.setdefault("recipes", (GOOD_RECIPE,))
    kw.setdefault("instructions", ("Call test_one, then test_two.",))
    kw.setdefault("rows", frozenset({"BL-0001"}))
    kw.setdefault("registry", unseen())
    return guidance_problems(tuple(ops), **kw)


def test_the_planted_catalogue_holds_every_rule() -> None:
    assert planted() == []


@pytest.mark.parametrize(
    ("ops", "kw", "found"),
    [
        pytest.param(
            (op("test.one", use_for=("test.a",)), op("test.two"), op("test.three", use_for=("test.b",))),
            {},
            f"test_two: {NO_JOB}",
            id="a tool with no job",
        ),
        pytest.param(
            (*GOOD, op("test.three", use_for=("test.c",))), {}, f"test_three: {UNKNOWN_JOB} (test.c)", id="unknown job"
        ),
        pytest.param(
            (*GOOD, op("test.three", use_for=("test.a",))),
            {},
            f"test.a: {TWO_OWNERS} (test_one, test_three)",
            id="two owners",
        ),
        pytest.param(
            (op("test.one", use_for=("test.a",)), op("test.two", use_for=("test.a",), agents=False)),
            {"recipes": ()},
            f"test.b: {NO_OWNER}",
            id="a job only a hidden tool claims",
        ),
        pytest.param(GOOD[:1], {"recipes": ()}, f"test.b: {NO_OWNER}", id="a job no tool owns"),
        pytest.param(
            GOOD, {"planned": (("test.b", "BL-0001"),)}, f"test.b: {PLANNED_OWNED}", id="a planned job a tool owns"
        ),
        pytest.param(
            (*GOOD, op("test.three", use_for=("test.c",))),
            {"jobs": (*TWO_JOBS, GuideJob("test.c", "do it")), "planned": (("test.d", "BL-0001"),)},
            f"test.d: {UNKNOWN_JOB}",
            id="a planned job not in JOBS",
        ),
        pytest.param(
            GOOD[:1],
            {"planned": (("test.b", "BL-9999"),), "recipes": ()},
            f"test.b: {PLANNED_NO_ROW} (BL-9999)",
            id="a planned job with no backlog row",
        ),
        pytest.param(
            (op("test.one", use_for=("test.a",), not_for=("test.a",)), GOOD[1]),
            {},
            f"test_one: {NOT_FOR_OWN} (test.a)",
            id="not_for its own job",
        ),
        pytest.param(
            (op("test.one", use_for=("test.a",), not_for=("test.x",)), GOOD[1]),
            {},
            f"test_one: {UNKNOWN_JOB} (test.x)",
            id="not_for an unknown job",
        ),
        pytest.param(
            (op("test.one", use_for=("test.a",), not_for=("test.c",)), GOOD[1]),
            {"jobs": (*TWO_JOBS, GuideJob("test.c", "do a third thing")), "planned": (("test.c", "BL-0001"),)},
            None,
            id="not_for a planned job passes",
        ),
        pytest.param(
            (
                op("test.one", use_for=("test.a",), not_for=("test.c",)),
                GOOD[1],
                op("test.three", use_for=("test.c",), agents=False),
            ),
            {"jobs": (*TWO_JOBS, GuideJob("test.c", "do a third thing"))},
            f"test_one: {NOT_FOR_NOBODY} (test.c)",
            id="not_for a job only a hidden tool claims",
        ),
        pytest.param(
            (op("test.one", use_for=("test.a",), summary="x" * (MAX_DESCRIPTION - 20)), GOOD[1]),
            {},
            f"test_one: {TOO_LONG}",
            id="a description over the bound with its jobs",
        ),
        pytest.param(
            (op("test.one", use_for=("test.a",), errors=(ErrorCode.QUERY_REFUSED,)), GOOD[1]),
            {"registry": tuple(s for s in unseen() if s.code != ErrorCode.QUERY_REFUSED)},
            f"test_one: {UNKNOWN_CODE} (QUERY_REFUSED)",
            id="a declared code not in the registry",
        ),
        pytest.param(
            (op("test.one", use_for=("test.a",), errors=(ErrorCode.QUERY_REFUSED,)), GOOD[1]),
            {
                "registry": tuple(
                    replace(s, next_step=" ") if s.code == ErrorCode.QUERY_REFUSED else s for s in unseen()
                )
            },
            f"test_one: {NO_NEXT_STEP} (QUERY_REFUSED)",
            id="a declared code with no next step",
        ),
        pytest.param(
            GOOD,
            {"registry": tuple(replace(s, see="test_nine") if s.code == ErrorCode.BUSY else s for s in unseen())},
            f"BUSY: {SEE_NO_TOOL} (test_nine)",
            id="a see naming no tool",
        ),
        pytest.param(
            (*GOOD, op("test.hidden", agents=False)),
            {"registry": tuple(replace(s, see="test_hidden") if s.code == ErrorCode.BUSY else s for s in unseen())},
            f"BUSY: {SEE_NO_TOOL} (test_hidden)",
            id="a see naming a tool not offered to agents",
        ),
        pytest.param(
            (
                op(
                    "test.one",
                    use_for=("test.a",),
                    wrong_tool=(WrongTool(frozenset({"id"}), ErrorCode.BUSY, "test.b"),),
                ),
                GOOD[1],
            ),
            {"registry": _seeing("test_two", "Use test_two.")},
            f"test_one: {WRONG_NOT_DECLARED} (BUSY)",
            id="a wrong-tool code not declared",
        ),
        pytest.param(
            (
                op(
                    "test.one",
                    use_for=("test.a",),
                    errors=(ErrorCode.BUSY,),
                    wrong_tool=(WrongTool(frozenset({"id"}), ErrorCode.BUSY, "test.b"),),
                ),
                GOOD[1],
            ),
            {"registry": _seeing(None, "Try again.")},
            f"test_one: {WRONG_SEE} (BUSY)",
            id="a wrong-tool code with no see when a tool owns its job",
        ),
        pytest.param(
            (
                op(
                    "test.one",
                    use_for=("test.a",),
                    errors=(ErrorCode.BUSY,),
                    wrong_tool=(WrongTool(frozenset({"id"}), ErrorCode.BUSY, "test.b"),),
                ),
                GOOD[1],
            ),
            {"registry": _seeing("test_one", "Use test_one.")},
            f"test_one: {WRONG_SEE} (BUSY)",
            id="a wrong-tool code whose see is another tool than its job's owner",
        ),
        pytest.param(
            (
                op(
                    "test.one",
                    use_for=("test.a",),
                    errors=(ErrorCode.BUSY,),
                    wrong_tool=(WrongTool(frozenset({"id"}), ErrorCode.BUSY, "test.b"),),
                ),
                GOOD[1],
            ),
            {"registry": _seeing("test_two", "Try again.")},
            f"test_one: {WRONG_STEP} (BUSY)",
            id="a wrong-tool code whose next step does not name its see",
        ),
        pytest.param(
            (
                op(
                    "test.one",
                    use_for=("test.a",),
                    errors=(ErrorCode.BUSY,),
                    wrong_tool=(WrongTool(frozenset({"id"}), ErrorCode.BUSY, "test.c"),),
                ),
                GOOD[1],
            ),
            {"jobs": (*TWO_JOBS, GuideJob("test.c", "do a third thing")), "planned": (("test.c", "BL-0001"),)},
            None,
            id="a wrong-tool code with no see for a planned job passes",
        ),
        pytest.param(
            (
                op(
                    "test.one",
                    use_for=("test.a",),
                    errors=(ErrorCode.BUSY,),
                    wrong_tool=(WrongTool(frozenset({"id"}), ErrorCode.BUSY, "test.z"),),
                ),
                GOOD[1],
            ),
            {},
            f"test_one: {UNKNOWN_JOB} (test.z)",
            id="a wrong-tool job not in JOBS",
        ),
        pytest.param(
            GOOD,
            {"recipes": (Recipe("r", "x", (RecipeStep("test_one", "a"), RecipeStep("test_nine", "b")), ()),)},
            f"r: {RECIPE_TOOL} (test_nine)",
            id="a recipe naming an unknown tool",
        ),
        pytest.param(
            (*GOOD, op("test.hidden", agents=False)),
            {"recipes": (Recipe("r", "x", (RecipeStep("test_one", "a"), RecipeStep("test_hidden", "b")), ()),)},
            f"r: {RECIPE_TOOL} (test_hidden)",
            id="a recipe naming a hidden tool",
        ),
        pytest.param(
            GOOD,
            {"recipes": (Recipe("r", "x", (RecipeStep("test_one", "a"), RecipeStep("test_one", "b")), ()),)},
            f"r: {RECIPE_ONE_TOOL}",
            id="a recipe of one tool",
        ),
        pytest.param(GOOD, {"recipes": (GOOD_RECIPE, GOOD_RECIPE)}, f"both: {RECIPE_TWICE}", id="a recipe twice"),
        pytest.param(
            GOOD,
            {"instructions": ("Call test_one, then test_frobnicate.",)},
            f"test_frobnicate: {INSTRUCTIONS_TOOL}",
            id="the instructions name no tool",
        ),
        pytest.param(
            GOOD,
            {"instructions": ("Call test_one.", "Then test_gone.")},
            f"test_gone: {INSTRUCTIONS_TOOL}",
            id="the keyless instructions name no tool",
        ),
        pytest.param(
            (*GOOD, op("test.hidden", agents=False)),
            {"instructions": ("Call test_hidden.",)},
            f"test_hidden: {INSTRUCTIONS_TOOL}",
            id="the instructions name a hidden tool",
        ),
        pytest.param(
            GOOD,
            {"jobs": (GuideJob("test.a", "call test_two first"), JOB_B)},
            f"test.a: {JOB_NAMES_TOOL}",
            id="a job naming a tool",
        ),
        pytest.param(
            GOOD,
            {"jobs": (GuideJob("test.a", "do it."), JOB_B)},
            f"test.a: {JOB_NOT_A_SENTENCE}",
            id="a final full stop",
        ),
        pytest.param(
            GOOD,
            {"jobs": (GuideJob("test.a", "Do it"), JOB_B)},
            f"test.a: {JOB_NOT_A_SENTENCE}",
            id="an upper-case start",
        ),
        pytest.param(
            GOOD, {"jobs": (GuideJob("test.a", "do `it`"), JOB_B)}, f"test.a: {JOB_NOT_A_SENTENCE}", id="backticks"
        ),
        pytest.param(GOOD, {"jobs": (GuideJob("test.a", ""), JOB_B)}, f"test.a: {JOB_NOT_A_SENTENCE}", id="empty"),
        pytest.param(GOOD, {"jobs": (*TWO_JOBS, JOB_A)}, f"test.a: {JOB_TWICE}", id="a job twice"),
    ],
)
def test_each_rule_refuses_its_planted_case_and_names_the_tool(
    ops: tuple[Op[Any, Any], ...], kw: dict[str, Any], found: str | None
) -> None:
    problems = planted(ops, **kw)
    if found is None:
        assert problems == []
    else:
        assert found in problems, problems


def test_the_registrys_sees_are_set_only_where_one_tool_is_the_plain_remedy() -> None:
    """S0333 D5: the codes that name their tool today (an agent's error carries `see`; the window's does not)."""
    seen = {str(s.code): s.see for s in specs() if s.see is not None}
    assert seen == {
        "WORKSPACE_NOT_OPEN": "workspaces_current",
        "WORKSPACE_UNKNOWN": "workspaces_current",
        "ACCOUNT_UNKNOWN": "accounts_list",
        "CHANGE_NOT_SETTLED": "changes_get",
        "CHANGE_TOUCHED_LATER": "changes_propose_undo",
    }
    edit = spec_for(ErrorCode.EDIT_SENT_TO_ADD)
    assert edit is not None
    assert edit.see is None  # BL-0627: transactions_propose_edit once A-transactions TS6 lands
