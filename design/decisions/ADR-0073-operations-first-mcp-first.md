# ADR-0073: Operations are the contract; MCP first; apply with a trail and undo

This record amends ADR-0033 (one AI assistant over shared capabilities) and rewords INV-13.

- **Status:** Accepted (owner, 2026-12-03, in session)
- **Date:** 2026-12-03
- **Deciders:** owner; written up by the orchestrator
- **Area:** architecture, AI, MCP, process

## Context

The re-plan (ADR-0072) asked how the AI assistant and outside agents (Claude Desktop, Hermes, others over MCP) should work.

The owner's goals: AI must be "highly capable"; what it does must also be doable by hand (AI is optional); and it must not need different handling per client. On approval the owner said "most users will just blindly click 'Okay' or 'Accept' and then if they later find something is off, they need to be able to figure out what, when, and why and how to prevent it from happening again". On the interface: "let's not tie the MCP content/architecture so tightly to the UI views that if the UI views change, the MCP needs to be changed". And: "when I built v0.3, my intention was: The backend provides all the durable operations. The frontend is just on possible UI that makes the backend's operations easy to use for a human being and later there could be other UIs."

## Decision

Owner, 2026-12-03, in session: "I agree with the recommendation about amending INV-13. Yes to 'MCP first', the approval model, and operations an the contract." Then, to the per-vertical order: "Yes, record it and start the shared-layer design".

1. **Domain operations are the contract.** Every durable action is a backend operation named by what it does in the domain (for example `accounts.create`, `transactions.add`, `import.parse_file`, `import.rules.create`, `reconcile.find_gaps`, `dashboards.validate`, `query.run`).
   - Operations are stable and versioned, and come at two levels: fine-grained, plus a few task-level ones that suit agents.
   - The UI screens, the MCP server and the built-in assistant are thin clients over them. A screen redesign changes no operation.
   - Operations are designed as a clean domain contract and tested directly; the MCP layer is generated from them.
2. **MCP first.** The MCP server comes before the built-in assistant. Outside agents get the chat UI, attachments and model choice for free.
   - Files are passed by path and parsed by Finzytrack, or uploaded first in headless mode.
   - Rich review (reconciliation, diffs of many lines, dashboards) is Finzytrack's own UI.
   - The built-in assistant comes later, as a thin client of the same operations.
3. **The approval model, the same in every client.**
   - Writes are two steps enforced by Finzytrack: a propose operation returns a plan with a plain-language summary and a diff, and `apply(plan)` commits it through the write-safety core. A client's own tool approval, where it exists, is the human check.
   - Every applied change set is recorded in an **activity trail**: who (which agent or client), when, why (the request and the stated reason), what (the diff) and from which files. Each has a one-click **Undo**.
   - A change that breaks a reconciled balance (a statement's balance assertion) is flagged in the trail and the app.
   - No proposals inbox by default.
4. **INV-13 reworded:** see `design/INVARIANTS.md`. An AI change is applied only by an explicit apply call naming the server's plan; every applied change is recorded in the trail and can be undone.
5. **The per-vertical order:**
   - (1) operations with tests;
   - (2) MCP exposure, so the owner uses the vertical through an agent at once;
   - (3) human UI: first the screens AI cannot replace (overviews, dashboards, review and diff tables, reconciliation, the activity trail with Undo), then the manual entry and edit forms and the rule editor, made pleasant.
   - **A vertical is done only when both the AI path and the manual path work;** the release needs every vertical done. The trail, Undo and the reconciled-balance guard exist before the first agent write.
6. **AI priorities** (owner, 2026-12-03):
   - (1) import, including natural-language entry and AI-written parsing rules for CSV/XLS/XLSX statements (the manual rule editor stays and improves); brokerage import waits for investments;
   - (2) dashboards: create and validate;
   - (3) reconciliation: "Here's a statement. Figure out why the Finzytrack balance for that account is wrong and do the needful", ending in a screen of the missing transactions;
   - (4) create, edit and delete accounts, currencies and the like.
   All of the earlier capability list stays (questions, find what is missing, import from anything, investments from statements, categorize, natural-language entry, dashboards, rules and cleanup, multi-step work).

## Unchanged from ADR-0033

- Figures come from tools.
- Untrusted content is marked.
- Approvals are bound to server state (plan id and preview hash).
- Bring-your-own provider and local models.
- AI is off until a provider is configured, with a per-workspace switch (ADR-0021).
- INV-15 as reworded on 2026-12-03: the AI and the categorizer may suggest a new account, marked new and beside the closest existing ones; it is created only when the user accepts or edits it; no silent creation and no invented defaults.

## Consequences

- The shared layer (ADR-0072) includes the operations contract, the MCP adapter, the activity trail, Undo and the reconciled-balance guard.
- BL-0013 (INV-13's enforcement) changes scope to the plan binding plus the trail and undo tests.
- Capability rows for the assistant and MCP are re-planned in the new plan.

## Amendment of 2026-12-03: the standard way of working
Owner, 2026-12-03, in session, verbatim: "By the way, the pattern of operations --> MCP --> Human UI seems useful to building most of the functionality for now and in the future. It should be our standard way of working (always preceded by and interleaved with whatever manual work and screens that need to anyway exist)".
So decision 5's order is the default for all functionality, not only the re-plan: operations with tests, then MCP exposure, then the human UI. Any manual work and screens that must exist anyway come before it or are interleaved with it. PROCESS.md §3 gets this line in the re-plan slice (ADR-0072).

## Amendment of 2026-12-03: INV-15 reworded
The owner, 2026-12-03, in session: "Why not let the AI propose account names where relevant, with the human accepting or rejecting or editing them? I feel saying \"never invents account names\" is unnecessarily strict and damages the UX". Then, to the proposed wording: "Yes, record that new wording for INV-15". INV-15 now forbids creating an account the user has not approved and filling in an invented default. A suggested new account is allowed: it is marked new, shown beside the closest existing accounts, follows the ledger's naming structure, and is created only on the user's acceptance or edit. The text is in `design/INVARIANTS.md`.

## Note of 2026-12-03: agents follow the direct-save rule
The owner, 2026-12-03, in session, on the window's direct save (ADR-0038 amendment of 2026-12-03): "Yes to the direct save with one comment. The same rule should also apply for an AI agent. I don't foresee myself reviewing every single edit proposed by an AI agent."
Decision 3's two steps and INV-13 do not change: an agent still proposes, then applies by naming the plan. What changes is the MCP server's instructions (`design/specs/shared-layer.md` §4.4): when the user asked for the change, the agent applies it directly and replies after with the summary and the change's Activity link; it asks the user first only when the proposal has warnings to acknowledge (a broken reconciled balance, a new ledger error). The band and bell show only agent changes that broke a reconciled balance; "Not reviewed" stays a filter of the Activity page (owner: "Yes, this is okay."; shared-layer §6).

## Amendment of 2026-12-07: Undo once, no redo
The owner, 2026-12-07, in session (S0261), asked: "How much undo should v0.4 have? Undo itself must stay: it's the safety net for AI agents writing your ledger (INV-13, ADR-0073). The design added extras on top: redo ('undo the undo') and undoing several changes as one. Most of the edge cases and review rounds come from those two extras. Remaining work at the current scope is roughly 4-5 days. Which scope?"; answered: "Undo once, no redo (Recommended)", offered as: "Cheapest and Cleanest. Each change can be undone once, one change at a time; an undo itself can't be undone (to get it back, re-apply or ask the agent again). 'Undo everything this agent did' becomes undoing them one by one, newest first. The 'undone' rule becomes trivial and most edge cases disappear; saves about 1-2 days plus likely fix rounds. Recommended because the extras are what's costly and they aren't needed for agent safety; redo and sets can return in a later version if you miss them."

Decision 3's "Each has a one-click **Undo**" and decision 4's "can be undone" now read: each applied change can be undone once, one change at a time; an undo itself has no Undo. INV-13's rule says so. Redo and multi-change undo are parked after v0.4 (BL-0455). It supersedes the owner's earlier answer of the same day in S0261 round 1 ("Limit redo by policy"). Where it went: shared-layer §3.3 "Scope", S-U2's design (Part A "Undo", B.2 item 7, Reviews), the `data.undo` intent row.

## Note of 2026-12-12: no exception for what an agent read (ADR-0076)
The owner, 2026-12-12, in session: "For AI changes, let's go with B." The direct-save rule of the note of 2026-12-03 now has no exception: an agent also applies an import of lines it read itself, a reconciliation it prepared and a file it attaches, and the review is after the fact in Activity ("Not reviewed", the band for a broken reconciled balance, Undo once). Decision 3's two steps and INV-13 are unchanged; "Untrusted content is marked" (above) stays. See ADR-0076.

## Note of 2026-12-26: config writes, window-only or AI-allowed (S1038; OQ-1 B)
The owner, 2026-12-18, in session, "Yes to all", answering the G2 broad review's OQ-1 (`design/journal/G2-broad-review.md`, R-14): **B**, "every durable action is a registry operation, marked window-only or AI-allowed; AI-allowed ones propose and apply with their trail entry and Undo". Decision 1 ("every durable action is a backend operation") now holds for config as built by S1038: a window-only app or workspace config write with no plan is a `stage` declared `writes="config"` and `agents=False` (the AI apps' switch and keys first, `agents.*`); a config write an AI may make proposes and `changes.apply` applies it, with its trail entry and Undo (BL-1134); no hand route declares a write (`route_scope_problems`; the switch, the switcher's list and the quit follow with BL-1133). A key or the switch has no Undo, as before: an Undo of a revoke would re-arm a key (OQ-1's option C, not taken). shared-layer §2.1 and S-K §8 are amended to agree.
