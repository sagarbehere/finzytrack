"""The jobs an AI app does with Finzytrack's tools, and each tool's description rendered from them (S0333, BL-0625;
`design/specs/shared-layer.md` §4.6 item 1; `design/specs/conventions.md` §7).

A **job** is a user's intent in one plain sentence (lower-case first word, no final full stop, no tool name): "record a
new transaction", never "call transactions_add". Every agent-visible operation names the jobs it does
(`Op.use_for`) and the jobs a caller might mistake it for (`Op.not_for`); each job has exactly one owning tool, so a
`not_for` line can say which tool is right. **A planned job** (`PLANNED`, S0333 D2) is one whose tool is not built
yet: it has no owner, a `not_for` naming it says so, and the backlog row named beside it builds the tool and removes
the plan. `tests/mcp/test_tool_guidance.py` holds the whole catalogue to these rules.

`describe` renders a tool's description: its summary, then "Use for: …" and, when any, "Not for: … (use <tool>)", at
most `MAX_DESCRIPTION` characters (the test holds it), since `tools/list` goes to the model whole.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from app.ops.op import Op

__all__ = ["JOBS", "MAX_DESCRIPTION", "NO_TOOL_YET", "PLANNED", "GuideJob", "describe", "owner"]

MAX_DESCRIPTION: Final = 600
"""The longest rendered description (§4.6 item 1)."""

NO_TOOL_YET: Final = "no tool for this yet: ask the user to do it in Finzytrack"


@dataclass(frozen=True, slots=True)
class GuideJob:
    """One job: its key (`area.verb`) and the user's intent in one sentence."""

    key: str
    does: str


JOBS: Final = (
    GuideJob("workspace.which", "find out which workspace (set of books) is open, to name it in every other call"),
    GuideJob(
        "ledger.errors",
        "see the problems Beancount found in the ledger files, such as a transaction that does not balance",
    ),
    GuideJob(
        "ledger.outside_edits", "make sure Finzytrack has read edits just made to the ledger files in another program"
    ),
    GuideJob(
        "query.views", "learn which ledger views and columns a custom query can read, and how to read their values"
    ),
    GuideJob("query.custom", "answer a question no other tool answers, with one read-only SQL query"),
    GuideJob("accounts.names", "find an account's exact name, its type, and when it was opened or closed"),
    GuideJob("commodities.codes", "find the exact code of a currency or holding the ledger already uses"),
    GuideJob(
        "accounts.balance", "see what an account holds or owes on a date, or what it earned or spent over a period"
    ),
    GuideJob("accounts.detail", "see one account's settings, metadata, balance checks, notes and documents"),
    GuideJob(
        "metadata.keys",
        "learn which metadata keys an account, a commodity or a transaction may carry, the values they take, and the"
        " booking methods",
    ),
    GuideJob(
        "investments.holdings",
        "see what you hold at the end of a day, grouped by where each account is held or by kind, with exact units",
    ),
    GuideJob(
        "investments.holding",
        "see one holding in detail: which accounts hold it, its purchase lots with their cost, and its latest prices",
    ),
    GuideJob(
        "investments.layouts",
        "find out how the ledger keeps a broker's or fund house's accounts: one for everything, cash apart, or one per"
        " folio or holding",
    ),
    GuideJob("reconcile.status", "find out up to which day each account is reconciled, and which balance checks fail"),
    GuideJob("reconcile.check", "record a balance check: what a statement says an account held at the end of a day"),
    GuideJob("reconcile.check_edit", "change a balance check's day, amount or pad"),
    GuideJob("reconcile.check_delete", "delete a balance check, with or without its pad"),
    GuideJob(
        "txn.find", "find transactions by date, account, payee, text, tag, link or amount, with all their postings"
    ),
    GuideJob(
        "txn.totals", "total the transactions that match a filter, such as everything paid to one payee last year"
    ),
    GuideJob("txn.add", "record a new transaction"),
    GuideJob("txn.change", "change an existing transaction's date, payee, narration, tags, links or postings"),
    GuideJob("txn.read", "read one transaction whole: its postings as written, its metadata and its documents"),
    GuideJob("txn.delete", "delete existing transactions"),
    GuideJob(
        "txn.change_many",
        "change, delete and add many transactions as one change, such as a draft collected in parts",
    ),
    GuideJob(
        "txn.draft_stage",
        "collect many transaction changes in a draft, in parts, such as edits to thousands of transactions",
    ),
    GuideJob("txn.draft_read", "read back the changes collected in a draft"),
    GuideJob("txn.draft_discard", "throw away a draft of transaction changes"),
    GuideJob("change.save", "save a change that a propose tool planned"),
    GuideJob("change.status", "find out whether one change was saved, and what it changed"),
    GuideJob("change.history", "see what was changed in the ledger, when, by whom and why"),
    GuideJob("change.undo", "undo a change Finzytrack saved"),
    GuideJob("change.records_damaged", "move damaged change records aside so the activity list and saving work again"),
    GuideJob(
        "import.read_file",
        "read a bank or card statement file into an import, to see its lines and its balance check before saving",
    ),
    GuideJob("import.rows", "bring in the lines you read yourself from a PDF, a screenshot or pasted text"),
    GuideJob("import.lines", "see the lines of an import in progress, a page at a time"),
    GuideJob(
        "import.edit",
        "give an import's lines their categories, payees and tags, split one, complete or remove one added by hand",
    ),
    GuideJob("import.add_line", "add one line by hand to an import, such as a cash entry or a row that was not read"),
    GuideJob("import.decide", "keep or leave out one flagged line of an import"),
    GuideJob("import.totals", "see what each file of an import adds up to and how many lines are still to decide"),
    GuideJob("import.list", "see the imports in progress"),
    GuideJob("import.inspect", "look at one import in progress"),
    GuideJob("import.rules", "see which parsing rules there are for bank files, and which cannot be used and why"),
    GuideJob("import.rule", "read one parsing rule as it is written"),
    GuideJob("import.try_rule", "see what a parsing rule makes of a statement file, without importing it"),
    GuideJob("import.discard", "throw away an import in progress and the work in it"),
    GuideJob("guide.recipes", "learn the steps of a job that takes several tools"),
    GuideJob("dashboards.find", "find which dashboards exist and what each shows"),
    GuideJob("dashboards.read", "read a dashboard's recipe, or the shipped version of it"),
    GuideJob("dashboards.check", "check a dashboard recipe for mistakes before saving it"),
    GuideJob("dashboards.figures", "see the numbers a dashboard or one of its cards shows"),
    GuideJob("dashboards.themes", "see the dashboards' colour themes"),
    GuideJob(
        "dashboards.learn",
        "learn what a dashboard recipe can use: steps, functions, charts, formats and their settings",
    ),
)
"""Every job (§4.6 item 1). A slice that adds a tool adds its jobs here in the same slice."""

PLANNED: Final[tuple[tuple[str, str], ...]] = ()
"""Jobs whose tool is not built yet, each with the backlog row that builds it (S0333 D2; `txn.change` was BL-0627's,
built by S1013's `transactions.propose_edit`)."""


def owner(key: str, ops: Sequence[Op[Any, Any]]) -> Op[Any, Any] | None:
    """The agent-visible operation that does `key`, or None (the check holds that there is at most one)."""
    return next((op for op in ops if op.agents and key in op.use_for), None)


def describe(
    op: Op[Any, Any],
    ops: Sequence[Op[Any, Any]],
    *,
    jobs: Sequence[GuideJob] = JOBS,
    planned: Sequence[tuple[str, str]] = PLANNED,
) -> str:
    """The MCP tool's description of `op` among `ops` (the module's docstring); the summary alone when it names no
    job. A job or owner missing renders as its key or with no tool (the check refuses both in the product)."""
    does = {j.key: j.does for j in jobs}
    planned_jobs = {key for key, _ in planned}
    lines = [op.summary]
    if op.use_for:
        lines.append("Use for: " + "; ".join(does.get(key, key) for key in op.use_for) + ".")
    if op.not_for:
        parts: list[str] = []
        for key in op.not_for:
            right = owner(key, ops)
            if right is not None:
                parts.append(f"{does.get(key, key)} (use {right.mcp_name})")
            elif key in planned_jobs:
                parts.append(f"{does.get(key, key)} ({NO_TOOL_YET})")
            else:
                parts.append(does.get(key, key))
        lines.append("Not for: " + "; ".join(parts) + ".")
    return "\n".join(lines)
