"""`guide.get`: the recipes for jobs that take several tools (S0333, BL-0625; `design/specs/shared-layer.md` §4.6 item
3; `design/specs/conventions.md` §7).

A **recipe** is a job of two or more tools: its steps, each naming its tool and what to pass on to the next, and the
pitfalls it guards against. A job of one tool is that tool's description, never a recipe. Recipes are data here, one
place, written by the vertical that adds the last tool of the job (in the same slice); `GuideInput.topic` lists their
keys, so the tool's `inputSchema` names every topic (`tests/mcp/test_guide.py` holds the two equal). The operation
reads nothing of the user's: it answers these constants, in our own words (none of it is untrusted text).

Served to AI apps as `guide_get` (scope `app`: no workspace) and, as every operation, as a window route. A keyless app
sees it listed and gets `AGENT_NO_KEY` from it, as from every tool (S0331).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from pydantic import BaseModel

from app.ops.context import OpContext
from app.ops.op import Op

__all__ = ["GUIDE", "OPERATIONS", "RECIPES", "Recipe", "RecipeStep"]


@dataclass(frozen=True, slots=True)
class RecipeStep:
    """One step: the tool to call and what to do with it (what to send, what to pass on)."""

    tool: str
    does: str


@dataclass(frozen=True, slots=True)
class Recipe:
    """One job of several tools: its topic key, the job in one line, its steps in order, and its pitfalls."""

    topic: str
    job: str
    steps: tuple[RecipeStep, ...]
    pitfalls: tuple[str, ...]


RECIPES: Final = (
    Recipe(
        "add_transaction",
        "Record a new transaction.",
        (
            RecipeStep("workspaces_current", "Get the open workspace's key; pass it as workspace to every later step."),
            RecipeStep(
                "accounts_list",
                "Find the exact name of each account the transaction uses. Use only accounts with declared true.",
            ),
            RecipeStep(
                "transactions_list",
                "Look for the same transaction (its date, account and amount) so you do not add it twice.",
            ),
            RecipeStep(
                "transactions_add",
                "Propose it with those account names and a reason (the user's request). Pass on plan_id and "
                "preview_hash. Then tell the user in one short message what you intend (its summary, net effect and "
                'warnings, ack_required included) and ask "Looks right?".',
            ),
            RecipeStep(
                "changes_apply",
                "Only when the user agrees: save the plan by naming plan_id and preview_hash (and the acknowledged "
                "error keys, only if the user agreed to them in that question). Pass on change_id, then tell the user "
                "the summary, net effect and the change's Activity link.",
            ),
            RecipeStep(
                "changes_get", "Only when the status is queued or pending: ask again with change_id until it settles."
            ),
        ),
        (
            "Never invent an account name: on ACCOUNT_UNKNOWN, pick a listed account or ask the user.",
            "Amounts are exact decimal texts: write them as the user or the statement gives them.",
            "Never propose the same transaction again while its change is queued or pending.",
            'Ask "Looks right?" once per plan, never per transaction; if the user wants it different, propose '
            "again and ask again.",
            "To add a transaction like one transactions_list answered, copy it without its id, content_hash and "
            "key_digest: those name the listed one, and transactions_add refuses them.",
        ),
    ),
    Recipe(
        "change_transaction",
        "Find a transaction and change it.",
        (
            RecipeStep("workspaces_current", "Get the open workspace's key; pass it as workspace to every later step."),
            RecipeStep(
                "transactions_list",
                "Find the transaction by its date, account, payee, text or amount. Pass on its id, content_hash and "
                "key_digest, and each posting's source_index.",
            ),
            RecipeStep(
                "transactions_propose_edit",
                "Propose the change with that target and a reason (the user's request); to delete it, "
                "transactions_propose_delete. Pass on plan_id and preview_hash. Then tell the user in one short "
                'message what you intend (its summary, net effect and warnings, ack_required included) and ask "Looks '
                'right?".',
            ),
            RecipeStep(
                "changes_apply",
                "Only when the user agrees: save the plan by naming plan_id and preview_hash (and the acknowledged "
                "error keys, only if the user agreed to them in that question). Pass on change_id, then tell the user "
                "the summary, net effect and the change's Activity link.",
            ),
        ),
        (
            "Never add a corrected copy with transactions_add: the ledger would then hold both.",
            "On TARGET_CHANGED the transaction changed since you read it: read it again and propose on what it holds "
            "now.",
            "A posting is named by its source_index; a cost you send keeps the lot's date and label unless you give "
            "them.",
            "If the change to correct was just saved by Finzytrack, the user may prefer to undo it (see undo_change).",
            'Ask "Looks right?" once per plan, never per transaction; if the user wants it different, propose '
            "again and ask again.",
        ),
    ),
    Recipe(
        "undo_change",
        "Undo a change that Finzytrack saved, such as an AI app's last changes.",
        (
            RecipeStep("workspaces_current", "Get the open workspace's key; pass it as workspace to every later step."),
            RecipeStep(
                "changes_list",
                "Find the change (newest first; kind agent or client narrow it to AI apps). Pass on its change_id.",
            ),
            RecipeStep(
                "changes_propose_undo",
                "Propose the undo with that change_id and a reason. Pass on plan_id and preview_hash. Then tell the "
                'user in one short message what it removes, that an undo is final, and ask "Looks right?".',
            ),
            RecipeStep("changes_apply", "Only when the user agrees: save the undo by naming plan_id and preview_hash."),
        ),
        (
            "On CHANGE_TOUCHED_LATER, undo the later changes it names first, newest first.",
            "To undo several changes, undo them one at a time, newest first.",
            'An undo is final: it cannot be undone. Ask "Looks right?" once per plan, even when the user asked for '
            "exactly this undo.",
        ),
    ),
    Recipe(
        "check_balance",
        "Check an account's balance against a statement.",
        (
            RecipeStep("workspaces_current", "Get the open workspace's key; pass it as workspace to every later step."),
            RecipeStep("accounts_list", "Find the account's exact name."),
            RecipeStep(
                "accounts_balances",
                "Read its balance with as_of set to the statement's closing date, and compare it with the statement's "
                "closing balance in the same commodity.",
            ),
            RecipeStep(
                "transactions_list",
                "Only when they differ: list the account's transactions in the statement's period (account, "
                "date_from, date_to) and compare them line by line with the statement.",
            ),
            RecipeStep(
                "reconcile_propose_check",
                "Only when they agree and the user asks to record it: propose the balance check (day_end the "
                "statement's closing date, its closing amount), then save it with changes_apply.",
            ),
        ),
        (
            "Compare the amounts as the tools give them, sign included. If the statement writes the sign the other "
            "way, say so; never change a number to make them agree.",
            "A balance is at the end of as_of: a transaction dated on the closing date is included.",
            "Report what differs and let the user decide what to add or change.",
        ),
    ),
)
"""The recipes (§4.6 item 3). The first four (BL-0625); each vertical adds its own with its tools."""


class GuideInput(BaseModel, frozen=True, extra="forbid"):
    """No topic: the list of recipes. A topic: that recipe too. The topics are `RECIPES`' keys in their order, written
    inline so the query parameter's schema lists them (held equal by `tests/mcp/test_guide.py`)."""

    topic: Literal["add_transaction", "change_transaction", "undo_change", "check_balance"] | None = None


class RecipeLine(BaseModel, frozen=True):
    topic: str
    job: str


class GuideStep(BaseModel, frozen=True):
    tool: str
    does: str


class GuideRecipe(BaseModel, frozen=True):
    topic: str
    job: str
    steps: list[GuideStep]
    pitfalls: list[str]


class Guide(BaseModel, frozen=True):
    """Every recipe's topic and job, and the asked recipe in full (null when no topic was asked)."""

    recipes: list[RecipeLine]
    recipe: GuideRecipe | None


def get(ctx: OpContext, inp: GuideInput) -> Guide:
    asked = next((r for r in RECIPES if r.topic == inp.topic), None)
    return Guide(
        recipes=[RecipeLine(topic=r.topic, job=r.job) for r in RECIPES],
        recipe=None
        if asked is None
        else GuideRecipe(
            topic=asked.topic,
            job=asked.job,
            steps=[GuideStep(tool=s.tool, does=s.does) for s in asked.steps],
            pitfalls=list(asked.pitfalls),
        ),
    )


GUIDE = Op(
    name="guide.get",
    version=1,
    kind="query",
    scope="app",
    summary="The recipes for jobs that take several tools: with no topic, their list; with a topic, its steps (each a "
    "tool and what to pass on) and its pitfalls. Reads nothing of the user's.",
    input=GuideInput,
    output=Guide,
    errors=(),
    run=get,
    use_for=("guide.recipes",),
)

OPERATIONS: Final = (GUIDE,)
