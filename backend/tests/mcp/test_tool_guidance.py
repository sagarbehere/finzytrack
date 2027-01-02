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
owns it. Round 1 (verifier V2-V4) added: a planned job some `not_for` or wrong-tool refusal names, whose row is still
open; a wrong-tool key that is never a field of the tool's own input, and a wrong-tool code whose `next_step` names
every key it refuses (so a caller that meant the tool's own job knows what to drop, V1); a recipe's text checked too.

**A tool-like word** (`tool_like`) is a snake_case word whose first part is an area of some tool or whose last part is
the last part of some tool (`transaction_add`, `accounts_lst`): the instructions, recipes and jobs may name only real
tools (and recipe topics) that way; field names (`plan_id`, `as_of`, `content_hash`) are neither. Stated limit: a word
misspelt in both parts (`accout_lst`) is not seen.

The check is `guidance_problems`, run on the product's catalogue (it must answer nothing) and, rule by rule, on a
planted catalogue that breaks exactly that rule (EP-29: each rule beside the case that must not pass).

**"Looks right?" before an apply** (S1025, BL-1068; ADR-0076 amendment of 2026-12-19; owner: "This is what I'm
intending to do. Looks right?"): every recipe that reaches `changes_apply` has the user asked `ask "Looks right?"` in
the step just before it, its apply step begins "Only when the user agrees", and a pitfall says to ask once per plan;
every instructions text that names `changes_apply` says to ask "Looks right?", to apply only when they agree, and to
ask once per plan, never per transaction. Guidance only: Finzytrack cannot see an AI app's chat.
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
from app.mcp.server import INSTRUCTIONS, KEYLESS_INSTRUCTIONS, READ_INSTRUCTIONS
from app.ops.op import NoInput, Op, WrongTool, query
from app.platform.errors import ErrorCode, ErrorSpec, specs

pytestmark = pytest.mark.cap("CAP-MCP-SERVER")

REPO = Path(__file__).resolve().parents[3]
OPEN_ROW = re.compile(r"^\| (BL-\d{4}) \|.*\| (?:open|in-progress) \|", re.MULTILINE)
SNAKE = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")

NO_JOB = "an agent-visible tool names no use_for job"
UNKNOWN_JOB = "names a job that is not in JOBS"
TWO_OWNERS = "a job is claimed by two tools"
NO_OWNER = "a job no tool owns (and no tool is planned for)"
PLANNED_OWNED = "a planned job that a tool owns (remove it from PLANNED)"
PLANNED_NO_ROW = "a planned job whose backlog row is not open"
PLANNED_UNREFERENCED = "a planned job no not_for and no wrong-tool refusal names"
NOT_FOR_OWN = "a not_for names the tool's own job"
NOT_FOR_NOBODY = "a not_for names a job no other tool owns"
TOO_LONG = f"the rendered description is over {MAX_DESCRIPTION} characters"
NO_NEXT_STEP = "a declared error code has no next_step"
UNKNOWN_CODE = "a declared error code is not in the registry"
SEE_NO_TOOL = "a see names no agent-visible tool"
WRONG_NOT_DECLARED = "a wrong-tool code is not among the tool's errors"
WRONG_SEE = "a wrong-tool code's see is not its job's owner"
WRONG_STEP = "a wrong-tool code's next_step does not name its see"
WRONG_KEY_IS_INPUT = "a wrong-tool key is a field of the tool's own input"
WRONG_KEYS_UNNAMED = "a wrong-tool code's next_step does not name every key it refuses"
RECIPE_TOOL = "a recipe step names no agent-visible tool"
RECIPE_ONE_TOOL = "a recipe takes fewer than two tools"
RECIPE_TWICE = "a recipe topic is listed twice"
RECIPE_TEXT_TOOL = "a recipe's text names a tool that does not exist"
INSTRUCTIONS_TOOL = "the instructions name a tool that does not exist"
JOB_NAMES_TOOL = "a job's sentence names a tool"
JOB_NOT_A_SENTENCE = "a job is one plain sentence: lower-case first word, no final full stop, no backticks"
JOB_TWICE = "a job key is listed twice"
RECIPE_NO_ASK = 'a recipe applies without asking "Looks right?" in the step before'
RECIPE_APPLY_UNAGREED = 'a recipe\'s apply step does not begin "Only when the user agrees"'
RECIPE_NOT_ONCE = "a recipe that applies does not say to ask once per plan"
INSTRUCTIONS_NO_ASK = 'instructions that name the apply tool do not say to ask "Looks right?" before it'
INSTRUCTIONS_ASK_AFTER = 'instructions that ask "Looks right?" only after the apply they gate'
SAYS_NOT_TO_ASK = "a text says to apply without asking, or not to ask"

APPLY_TOOL = "changes_apply"
ASK = 'ask "Looks right?"'
AGREED = "Only when the user agrees"
ONCE = "once per plan"
AGREES = "apply only when they agree"
INSTRUCTIONS_ASK = (ASK, AGREES, "once per plan, never per transaction")
NOT_ASKING = re.compile(r"\bat once\b|\bwithout asking\b|\b(?:never|not|don't|no need to) ask\b", re.IGNORECASE)
"""Words that take the question back (verifier F-3): "apply it at once", "never ask", "do not ask", "without asking".
"""


def open_rows() -> frozenset[str]:
    """The backlog rows still `open` or `in-progress`."""
    return frozenset(OPEN_ROW.findall((REPO / "design" / "backlog.md").read_text("utf-8")))


def tool_like(word: str, ops: Sequence[Op[Any, Any]]) -> bool:
    """A snake_case word shaped as a tool name: its first part an area, or its last part a tool's last part."""
    names = [op.mcp_name.split("_") for op in ops]
    return word.split("_")[0] in {n[0] for n in names} or word.split("_")[-1] in {n[-1] for n in names}


def input_keys(op: Op[Any, Any]) -> set[str]:
    """The top-level keys the tool's own input takes (its fields and their aliases), and the MCP-added `workspace`."""
    fields = op.input.model_fields
    return {*fields, *(f.alias for f in fields.values() if f.alias), "workspace"}


def guidance_problems(
    ops: Sequence[Op[Any, Any]],
    *,
    jobs: Sequence[GuideJob] = JOBS,
    planned: Sequence[tuple[str, str]] = PLANNED,
    registry: Sequence[ErrorSpec] | None = None,
    recipes: Sequence[Recipe] = RECIPES,
    instructions: Sequence[str] = (INSTRUCTIONS, READ_INSTRUCTIONS, KEYLESS_INSTRUCTIONS),
    rows: frozenset[str] | None = None,
    applies: str = APPLY_TOOL,
) -> list[str]:
    """Every way the catalogue breaks §4.6 item 4, each as `<tool or job>: <rule>`; empty when it holds."""
    specs_by_code = {s.code: s for s in (specs() if registry is None else registry)}
    rows = open_rows() if rows is None else rows
    agent_ops = [op for op in ops if op.agents]
    tools = {op.mcp_name for op in agent_ops}
    job_keys = [j.key for j in jobs]
    planned_jobs = dict(planned)
    out: list[str] = []

    for key in {k for k in job_keys if job_keys.count(k) > 1}:
        out.append(f"{key}: {JOB_TWICE}")
    for j in jobs:
        if any(tool_like(word, ops) for word in SNAKE.findall(j.does)):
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
    mistaken = {key for op in agent_ops for key in (*op.not_for, *(w.job for w in op.wrong_tool))}
    for key, row in planned_jobs.items():
        if key not in job_keys:
            out.append(f"{key}: {UNKNOWN_JOB}")
        if key in owners:
            out.append(f"{key}: {PLANNED_OWNED}")
        if row not in rows:
            out.append(f"{key}: {PLANNED_NO_ROW} ({row})")
        if key not in mistaken:
            out.append(f"{key}: {PLANNED_UNREFERENCED}")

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
            for key in sorted(wrong.keys & input_keys(op)):
                out.append(f"{op.mcp_name}: {WRONG_KEY_IS_INPUT} ({key})")
            spec = specs_by_code.get(wrong.code)
            if spec is None:
                continue
            if any(not re.search(rf"\b{re.escape(key)}\b", spec.next_step) for key in wrong.keys):
                out.append(f"{op.mcp_name}: {WRONG_KEYS_UNNAMED} ({wrong.code})")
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
        for word in sorted(
            _unknown_tools((recipe.job, *(s.does for s in recipe.steps), *recipe.pitfalls), ops, topics)
        ):
            out.append(f"{recipe.topic}: {RECIPE_TEXT_TOOL} ({word})")
        out.extend(f"{recipe.topic}: {rule}" for rule in _unasked(recipe, applies))

    for word in sorted(_unknown_tools(instructions, ops, topics)):
        out.append(f"{word}: {INSTRUCTIONS_TOOL}")
    for text in instructions:
        flat = " ".join(text.split())
        if applies not in flat:
            continue
        out.extend(f"{phrase}: {INSTRUCTIONS_NO_ASK}" for phrase in INSTRUCTIONS_ASK if phrase not in flat)
        if ASK in flat and AGREES in flat and flat.index(ASK) > flat.index(AGREES):
            out.append(f"{ASK}: {INSTRUCTIONS_ASK_AFTER}")
        out.extend(f"{m.group(0)}: {SAYS_NOT_TO_ASK}" for m in NOT_ASKING.finditer(flat))
    return out


def _unasked(recipe: Recipe, applies: str) -> list[str]:
    """The "Looks right?" rules a recipe breaks (S1025): each apply step follows a step that asks, and waits for the
    user's agreement; a pitfall says once per plan. A recipe that never applies needs none of it."""
    out: list[str] = []
    for i, step in enumerate(recipe.steps):
        if step.tool != applies:
            continue
        if i == 0 or ASK not in recipe.steps[i - 1].does:
            out.append(RECIPE_NO_ASK)
        if not step.does.startswith(AGREED):
            out.append(RECIPE_APPLY_UNAGREED)
    if any(step.tool == applies for step in recipe.steps):
        if not any(ONCE in p for p in recipe.pitfalls):
            out.append(RECIPE_NOT_ONCE)
        texts = (recipe.job, *(s.does for s in recipe.steps), *recipe.pitfalls)
        out.extend(f"{SAYS_NOT_TO_ASK} ({m.group(0)})" for t in texts for m in NOT_ASKING.finditer(t))
    return out


def _unknown_tools(texts: Iterable[str], ops: Sequence[Op[Any, Any]], topics: Iterable[str]) -> set[str]:
    """The tool-like words of `texts` that are neither an agent-visible tool nor a recipe topic."""
    known = {op.mcp_name for op in ops if op.agents} | set(topics)
    return {w for text in texts for w in SNAKE.findall(text) if tool_like(w, ops) and w not in known}


# -- the product's catalogue -------------------------------------------------------------------------------------------


def test_the_products_catalogue_holds_every_rule() -> None:
    assert guidance_problems(REGISTRY.ops) == []


def test_the_population_every_agent_visible_operation_of_the_registry() -> None:
    """The inventory (§4.6 item 1: "every existing agent-visible operation given its jobs"): the registry's operations
    offered to agents, by behaviour (`Op.agents`), each with a job; counted so a change in the set is seen here."""
    offered = [op for op in REGISTRY.ops if op.agents]
    # S0333: 18 tools before, and guide_get; lane/accounts' accounts_get, metadata_vocabulary and reconcile_status
    # (S0325, S0327, S0328; their jobs added at the merge of next); S2000's reconcile_propose_check; S1500:
    # import_parse_file, _drafts_list; S1012: the three drafts tools; S1013: four; S1055: commodities_list;
    # S2500: dashboards_validate; S2502: dashboards_catalog; S2505: dashboards_list, dashboards_get;
    # S2513: dashboard_themes_list; S1516: import_drafts_update;
    # S1517: import_drafts_totals; S1518: import_stage_rows; S2006: reconcile_propose_check_edit, _delete;
    # S1526: import_add_blank; S2520: dashboards_run; S3001: investments_holdings, investments_get;
    # S3003: investments_layouts; S1537: import_rules_list, _get, _try
    assert len(offered) == 51
    assert all(op.use_for for op in offered)
    hidden = [op.mcp_name for op in REGISTRY.ops if not op.agents]
    # S1506, S1508: the window's alone; S1038: the AI apps' switch and keys too
    assert hidden == [
        "transactions_of_targets",  # S1067: the window's draft rows (R2-D8); an AI app reads transactions_list
        "transactions_drafts_settle",  # S1066: an AI app's draft is never proposed
        "changes_mark_reviewed",
        "changes_save_guard",  # S1073: the window's promotion line (R2-D11); an AI app's apply names a refused writer
        "secrets_set",
        "secrets_clear",
        "ai_provider_get",
        "ai_provider_set",
        "ai_provider_key_set",
        "ai_provider_key_clear",
        "ai_provider_header_set",
        "ai_provider_header_clear",
        "ai_provider_test",
        "ai_provider_models",
        "agents_get",
        "agents_allow",
        "agents_keys_list",
        "agents_keys_create",
        "agents_keys_change",
        "agents_keys_revoke",
        "agents_keys_remove",
    ]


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
    one = op("test.one", use_for=("test.a",), not_for=("test.b",))
    text = describe(one, (one,), jobs=TWO_JOBS, planned=(("test.b", "BL-0001"),))
    assert "(no tool for this yet: ask the user to do it in Finzytrack)" in text


def test_the_add_tool_names_the_edit_tool_for_changing_a_transaction() -> None:
    """S1013 (BL-0627): `transactions_add`'s Not for names the tool that now does it."""
    text = describe(REGISTRY.get("transactions.add"), REGISTRY.ops)
    assert "Not for: change an existing transaction" in text
    assert "(use transactions_propose_edit)" in text


def test_a_not_for_on_a_job_only_a_hidden_tool_claims_names_no_tool() -> None:
    """Round 1 (verifier V4): `jobs.owner` is the agent-visible owner; a hidden tool is never named as the right one."""
    one = op("test.one", use_for=("test.a",), not_for=("test.b",))
    hidden = op("test.hidden", use_for=("test.b",), agents=False)
    text = describe(one, (one, hidden), jobs=TWO_JOBS, planned=())
    assert "test_hidden" not in text
    assert text.endswith("Not for: do the second thing.")


def test_only_open_and_in_progress_backlog_rows_can_hold_a_plan() -> None:
    """Round 1 (verifier V3): a planned job's row must still be open; a done, removed or deferred row is not."""
    rows = "\n".join(
        f"| BL-000{n} | x | WS-AI | L-A | {status} | - |"
        for n, status in enumerate(("open", "in-progress", "done", "removed", "post-v0.4", "parked"), start=1)
    )
    assert OPEN_ROW.findall(rows) == ["BL-0001", "BL-0002"]


def test_a_tool_with_no_jobs_is_described_by_its_summary_alone() -> None:
    bare = op("test.bare")
    assert describe(bare, (bare,)) == "s"


def test_no_job_is_planned_once_the_edit_tool_owns_changing_a_transaction() -> None:
    """S0333 D2, S1013 (BL-0627): `transactions.propose_edit` owns `txn.change`, so no job waits for a tool."""
    assert PLANNED == ()
    assert REGISTRY.get("transactions.propose_edit").use_for == ("txn.change",)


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


class Tagged(BaseModel, frozen=True, extra="forbid"):
    tags: tuple[str, ...] = ()


def _run_tagged(ctx: object, inp: Tagged) -> Out:
    return Out()


def tagged(wrong: WrongTool) -> Op[Any, Any]:
    """`test.one` with an input field (`tags`) and one wrong-tool refusal."""
    made: Op[Any, Any] = query(
        name="test.one",
        version=1,
        scope="app",
        summary="s",
        input=Tagged,
        output=Out,
        errors=(ErrorCode.BUSY,),
        run=_run_tagged,
        use_for=("test.a",),
        wrong_tool=(wrong,),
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


# -- "Looks right?" before an apply (S1025, BL-1068) -------------------------------------------------------------------

ASKS = 'Show the user the plan and ask "Looks right?".'
APPLYING = Recipe(
    "apply_it",
    "do the first thing, then save it",
    (RecipeStep("test_one", ASKS), RecipeStep("test_two", "Only when the user agrees: save it.")),
    ('Ask "Looks right?" once per plan, never per transaction.',),
)
APPLYING_TEXT = (
    'Propose with test_one, ask "Looks right?" and apply only when they agree (test_two): once per plan, never per '
    "transaction."
)


def test_every_applying_recipe_and_the_change_instructions_ask_looks_right_before_the_apply() -> None:
    """The product's text (fails on the base 0348c8ae: item 5 said "apply it at once", and the three applying recipes
    asked nothing). The inventory, by behaviour: the recipes whose steps reach `changes_apply`."""
    applying = [r.topic for r in RECIPES if any(s.tool == APPLY_TOOL for s in r.steps)]
    assert applying == ["add_transaction", "change_transaction", "undo_change"]  # 3 of the 4 recipes
    for r in RECIPES:
        assert _unasked(r, APPLY_TOOL) == [], r.topic
    flat = " ".join(INSTRUCTIONS.split())
    for needed in INSTRUCTIONS_ASK:
        assert needed in flat, needed
    assert "apply it at once" not in flat


def test_the_read_and_keyless_instructions_and_a_recipe_that_applies_nothing_say_nothing_of_it() -> None:
    """What must stay silent: a read key applies nothing, a keyless app reads nothing; `check_balance` saves nothing."""
    for text in (READ_INSTRUCTIONS, KEYLESS_INSTRUCTIONS):
        assert "Looks right" not in text
        assert APPLY_TOOL not in text
    check = next(r for r in RECIPES if r.topic == "check_balance")
    assert "Looks right" not in " ".join((check.job, *(s.does for s in check.steps), *check.pitfalls))


def test_the_planted_applying_catalogue_holds_the_rule() -> None:
    """Must pass: a recipe that asks, waits and says once per plan; a recipe with no apply needs none of it; text that
    names no apply tool needs no question."""
    assert planted(recipes=(APPLYING,), instructions=(APPLYING_TEXT,), applies="test_two") == []
    assert planted(recipes=(GOOD_RECIPE,), instructions=("Call test_one, then test_two.",), applies="test_three") == []


@pytest.mark.parametrize(
    ("kw", "found"),
    [
        pytest.param(
            {"recipes": (replace(APPLYING, steps=(RecipeStep("test_one", "Show the plan."), APPLYING.steps[1])),)},
            f"apply_it: {RECIPE_NO_ASK}",
            id="the step before the apply does not ask",
        ),
        pytest.param(
            {"recipes": (replace(APPLYING, steps=(APPLYING.steps[1], RecipeStep("test_one", ASKS))),)},
            f"apply_it: {RECIPE_NO_ASK}",
            id="the apply comes first: it asks after saving",
        ),
        pytest.param(
            {"recipes": (replace(APPLYING, steps=(APPLYING.steps[0], RecipeStep("test_two", "Save it."))),)},
            f"apply_it: {RECIPE_APPLY_UNAGREED}",
            id="the apply does not wait for agreement",
        ),
        pytest.param(
            {"recipes": (replace(APPLYING, pitfalls=("Ask each time.",)),)},
            f"apply_it: {RECIPE_NOT_ONCE}",
            id="no once per plan",
        ),
        pytest.param(
            {"instructions": ("Propose with test_one, then apply it at once with test_two.",)},
            f"{ASK}: {INSTRUCTIONS_NO_ASK}",
            id="instructions that apply at once",
        ),
        pytest.param(  # verifier F-3's first probe
            {
                "instructions": (
                    'Propose with test_one, then apply it at once with test_two. Afterwards ask "Looks right?" '
                    "(apply only when they agree is for next time): once per plan, never per transaction.",
                )
            },
            f"at once: {SAYS_NOT_TO_ASK}",
            id="instructions that apply first and ask afterwards",
        ),
        pytest.param(
            {
                "instructions": (
                    "Propose with test_one; apply only when they agree, with test_two. Then ask "
                    '"Looks right?": once per plan, never per transaction.',
                )
            },
            f"{ASK}: {INSTRUCTIONS_ASK_AFTER}",
            id="instructions whose question comes after the apply",
        ),
        pytest.param(  # verifier F-3's second probe
            {
                "instructions": (
                    'Propose with test_one and apply with test_two at once; never ask "Looks right?"; '
                    "do not apply only when they agree; once per plan, never per transaction.",
                )
            },
            f"never ask: {SAYS_NOT_TO_ASK}",
            id="instructions that say never ask",
        ),
        pytest.param(
            {"recipes": (replace(APPLYING, pitfalls=(*APPLYING.pitfalls, 'Do not ask "Looks right?" for an undo.')),)},
            f"apply_it: {SAYS_NOT_TO_ASK} (not ask)",
            id="a recipe pitfall that says not to ask",
        ),
        pytest.param(
            {
                "instructions": (
                    'Propose with test_one, ask "Looks right?", then test_two: once per plan, never per transaction.',
                )
            },
            f"apply only when they agree: {INSTRUCTIONS_NO_ASK}",
            id="instructions that ask but do not wait",
        ),
        pytest.param(
            {"instructions": ('Propose with test_one, ask "Looks right?" and apply only when they agree (test_two).',)},
            f"once per plan, never per transaction: {INSTRUCTIONS_NO_ASK}",
            id="instructions that may ask per transaction",
        ),
    ],
)
def test_a_planted_apply_without_looks_right_is_found(kw: dict[str, Any], found: str) -> None:
    kw.setdefault("recipes", (APPLYING,))
    kw.setdefault("instructions", (APPLYING_TEXT,))
    problems = planted(applies="test_two", **kw)
    assert found in problems
    assert planted(applies="test_two", recipes=(APPLYING,), instructions=(APPLYING_TEXT,)) == []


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
            {
                "jobs": (*TWO_JOBS, GuideJob("test.c", "do a third thing")),
                "planned": (("test.c", "BL-0001"),),
                "registry": _seeing(None, "Send it again without id."),
            },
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
            {"jobs": (*TWO_JOBS, GuideJob("test.c", "do a third thing")), "planned": (("test.c", "BL-0001"),)},
            f"test.c: {PLANNED_UNREFERENCED}",
            id="a planned job nothing is mistaken for",
        ),
        pytest.param(
            (tagged(WrongTool(frozenset({"tags", "id"}), ErrorCode.BUSY, "test.b")), GOOD[1]),
            {"registry": _seeing("test_two", "Use test_two without tags or id.")},
            f"test_one: {WRONG_KEY_IS_INPUT} (tags)",
            id="a wrong-tool key the tool's input takes",
        ),
        pytest.param(
            (tagged(WrongTool(frozenset({"workspace"}), ErrorCode.BUSY, "test.b")), GOOD[1]),
            {"registry": _seeing("test_two", "Use test_two without workspace.")},
            f"test_one: {WRONG_KEY_IS_INPUT} (workspace)",
            id="a wrong-tool key the MCP layer adds",
        ),
        pytest.param(
            (tagged(WrongTool(frozenset({"id"}), ErrorCode.BUSY, "test.b")), GOOD[1]),
            {"registry": _seeing("test_two", "Send it without id, or use test_two.")},
            None,
            id="a wrong-tool key the input does not take passes",
        ),
        pytest.param(
            (tagged(WrongTool(frozenset({"id", "target"}), ErrorCode.BUSY, "test.b")), GOOD[1]),
            {"registry": _seeing("test_two", "Send it without id, or use test_two.")},
            f"test_one: {WRONG_KEYS_UNNAMED} (BUSY)",
            id="a wrong-tool next step that leaves a refused key unnamed",
        ),
        pytest.param(
            (tagged(WrongTool(frozenset({"id"}), ErrorCode.BUSY, "test.b")), GOOD[1]),
            {"registry": _seeing("test_two", "Send it without identifier, or use test_two.")},
            f"test_one: {WRONG_KEYS_UNNAMED} (BUSY)",
            id="a wrong-tool key named only inside a longer word",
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
            {
                "recipes": (
                    replace(GOOD_RECIPE, steps=(RecipeStep("test_one", "then call test_gone"), GOOD_RECIPE.steps[1])),
                )
            },
            f"both: {RECIPE_TEXT_TOOL} (test_gone)",
            id="a recipe step's text naming no tool",
        ),
        pytest.param(
            GOOD,
            {"recipes": (replace(GOOD_RECIPE, pitfalls=("Never call test_frobnicate.",)),)},
            f"both: {RECIPE_TEXT_TOOL} (test_frobnicate)",
            id="a recipe pitfall naming no tool",
        ),
        pytest.param(
            GOOD,
            {"recipes": (replace(GOOD_RECIPE, job="do it with tset_two"),)},
            f"both: {RECIPE_TEXT_TOOL} (tset_two)",
            id="a recipe's job line naming a misspelt tool",
        ),
        pytest.param(
            GOOD,
            {
                "recipes": (
                    replace(GOOD_RECIPE, pitfalls=("Pass plan_id on; to go back, see undo_it.",)),
                    replace(GOOD_RECIPE, topic="undo_it"),
                )
            },
            None,
            id="a recipe's text naming a field and a recipe topic passes",
        ),
        pytest.param(
            GOOD,
            {"instructions": ("Call test_one, then tset_two.",)},
            f"tset_two: {INSTRUCTIONS_TOOL}",
            id="the instructions name a tool with a misspelt area",
        ),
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
            {"jobs": (GuideJob("test.a", "call tset_two first"), JOB_B)},
            f"test.a: {JOB_NAMES_TOOL}",
            id="a job naming a misspelt tool",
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
        "SESSION_STALE": "import_drafts_list",  # S1516: read the import again
        "IMPORT_LINE_UNKNOWN": "import_drafts_list",
        "ACCOUNT_UNKNOWN": "accounts_list",
        "ANCHOR_NEEDED": "accounts_list",  # S1500: the statement's account is the remedy
        "ANCHOR_WRONG_KIND": "accounts_list",
        "ANCHOR_NOT_OPEN": "accounts_list",
        "ANCHOR_WRONG_CURRENCY": "accounts_list",
        "CURRENCY_UNKNOWN": "commodities_list",  # S1520: the codes the ledger has
        "RULE_UNKNOWN": "import_rules_list",  # S1537
        "CHANGE_NOT_SETTLED": "changes_get",
        "CHANGE_TOUCHED_LATER": "changes_propose_undo",
        "EDIT_SENT_TO_ADD": "transactions_propose_edit",  # S1013 (BL-0627)
        "DRAFT_HELD": "changes_get",  # S1013: the last save's outcome
        "DRAFT_SAVED": "transactions_drafts_discard",  # S1013 round 1: its saved changes are in the ledger
        "DRAFT_UNSETTLED": "changes_list",  # S1013 round 2: look for the save in Activity
        "TARGET_CHANGED": "transactions_get",  # S1013: read the transaction again
        "RECIPE_INVALID": "dashboards_validate",  # S2520: check it until it has no mistake
    }
