# ADR-0076: AI changes apply directly; review moves after the fact

This record decides that an AI agent finishes the work it was asked to do, and the user reviews it afterwards in Activity. It supersedes ADR-0033's trust-level line, and its "Proposals are never auto-applied" as far as that line means waiting for the window. INV-13 is unchanged.

- **Status:** Accepted (owner, 2026-12-12, in session)
- **Date:** 2026-12-12
- **Deciders:** owner; written up by the orchestrator
- **Area:** AI, MCP

## Context

ADR-0033's trust levels said: "A session that has read untrusted content cannot auto-apply anything." The designs turned that into a set of review reasons that refuse an agent's apply, so the change waits for the user's review in the window: `agent_read` (an import of lines the agent read itself: a PDF, a screenshot, pasted text; joint review J-D7, owner 2026-12-10: "Keep ADR-0033 (Recommended)"), `agent_reconcile` (every reconciliation an agent prepares; Accounts Q5, "Waits for you (Recommended)"), and `attach_by_agent` (any file an agent attaches; A-transactions R2-T4, JB-8). BL-0499 was to build that subset; shared-layer §2.4 item 3 and §4.4 declared it.

The owner, 2026-12-12, in session, on why that stalls: "it'll require the user to be at their desktop with Finzytrack app open, in order to review and verify the ai agent's work. So if I'm talking to Hermes on my phone … the flow will stall".

ADR-0073 had already set the direction for everything else (its note of 2026-12-03: "I don't foresee myself reviewing every single edit proposed by an AI agent."): agents apply directly, and the trail, "Not reviewed" and Undo are the safety net.

## Decision

The options were put as: A, keep the window review for AI-read files, AI reconciliation and AI attachments (Cheapest; stalls phone flows); B, agents finish and the user reviews afterwards (Cleanest and Recommended); C, B plus a per-workspace "Hold AI changes for my review" setting. B was put as: "Agents finish; you review afterwards. Integrity checks still block. Accounting problems come back to the AI as advice in Finzytrack's own words, for it to relay. Every change is a 'Not reviewed' entry in Activity with one Undo."

The owner, 2026-12-12, in session, verbatim: "For AI changes, let's go with B."

1. **No review reason refuses an agent's apply.** The declared refusal subset (`agent_read`, `agent_reconcile`, `attach_by_agent`) is dropped. An agent applies a plan it proposed (S0286's proposer rule stays) as soon as the user asked for the change, whatever it read to build it. The reasons stay as flags: bound by the preview hash, recorded with the change, shown in Activity and on the change's page, and they still open the review when the window saves the same kind of plan.
2. **Integrity checks still block** (ADR-0067): a plan that fails the write-safety contract is refused to every caller, as today.
3. **Accounting problems are advice the agent relays.** A broken reconciled balance or a new ledger error comes back in the Proposal (`ack_required`, `warnings`, `breaks_reconciled`) in Finzytrack's own words (the registry's texts, ledger text wrapped as untrusted, ADR-0033); the agent relays them. When to ask the user before acknowledging stays shared-layer §4.4's rule, which happens in the conversation and needs no window.
4. **Every agent change is one entry in Activity** marked "Not reviewed", with one Undo (ADR-0073, its 2026-12-07 amendment). The band and bell show agent changes that broke a reconciled balance (S-U2 D2, D10); "Mark all reviewed" skips those.
5. **An agent's reconciliation marks the account reconciled only when the statement's balance agrees.** The agent may save fixes, but the balance check is written only under `check: when_agrees` (or none); `check: anyway` (a failing check, ADR-0067's "Save anyway") is window only.
6. **INV-13 stands as worded:** an AI change is applied only by an explicit apply call naming the server's plan, recorded in the trail and undoable once.

## Alternatives considered and rejected

- **A: keep the window review for AI-read files, AI reconciliation and AI attachments.** Rejected: the user must be at the desktop with Finzytrack open, so a conversation with an agent on the phone stalls.
- **C: B plus a per-workspace "Hold AI changes for my review" setting.** Rejected for now: a second path through every agent flow (the refusal, the take-over, the waiting reply) for a choice the owner does not want; B leaves it addable later as a setting over the same flags.

## Consequences

- **The safety net is after the fact**, so it must hold: the trail and Undo (INV-13), "Not reviewed" on every agent change (an agent is never offered `changes.mark_reviewed`), the band and bell for broken reconciled balances, and the reasons recorded as flags. The owner's question whether an agent's undo of its own change clears the flag for Mark all (`design/inbox/answered/20261212-agent-self-undo-and-mark-all.md`) is answered (owner, 2026-12-12: "Only a person's undo (Recommended)") and built by S0310 (BL-0525): only an undo the window applied clears it.
- **BL-0499 is closed** without its refusal: the reasons are flags only. U2-11 (S-U2, "Agents may apply") has no exception list.
- **Taking over an agent's staged state** (J-D1's one-way take-over of an import or reconciliation session) stays, but only as the user's choice to finish work an agent left unfinished; it is no longer the path every agent-read import or agent reconciliation goes through. An agent's own change reads as the agent's in Activity.
- **An agent's attach** (`attach_by_agent`) applies directly; the change's page lists each source path, red when it lies outside Downloads, Desktop, Documents and the folders named in Settings (R2-T4's guard 2 becomes a flag, BL-0495). **Stated limit:** Undo of an attach keeps the copied file (R2-T17.3), so a file an agent copied in stays in the documents folder after Undo until removed from Settings' unused-documents list. `documents.read` stays window only.
- **A reconciliation by an agent** can save fixes and a write-off line, all on the change's page in Activity, but never a failing balance check (decision 5).
- The designs and records that held the rule change with this record: shared-layer §2.4 items 3 and 5 and §4.4; conventions §6; A-transactions (R2-T4, J-D7); A-accounts (the AI path, `propose_attach`, `propose_fix`, Q5); S-U2 (U2-11); capabilities CAP-AI-PROPOSALS, CAP-RECON-MCP, CAP-DOC-TXN; backlog BL-0499; A-import on `lane/import` (jobs 12 and 14, the AI path, I6, I8, I10b) when that lane next writes.

## Amendment (2026-12-12): no take-over; the user may discard an agent's staged state

Owner, 2026-12-12, on the Accounts design's mock-up v2 and its redraw (`design/specs/verticals/A-accounts.md`, Reviews, MR2-14 and MR3-14), verbatim: "One rule, no take-over (Recommended)" and "There should be a way for the user to discard any in-progress reconcile.. especially that an AI is doing. Can we build it that way? So even if the AI is actually working (and not just stuck), a user can trash that session from the Finzytrack app and the AI's next action will fail and it'll have to tell the user to restart the reconcile/import.."; the design and mock-up accepted, owner, 2026-12-12: "Yes, the boards look rigt to me now. Go ahead with the commits." (S0309).
- **Taking over an agent's staged state is removed**, for imports and reconciliations alike; the Consequences line above that kept it as the user's choice is superseded. Instead the user may discard any staged state from the app, even while the agent works; the agent's next call fails (`SESSION_UNKNOWN`) and it tells the user to start again.
- The window shows nothing of an agent's work in progress beyond one plain line with "Discard it…" where the user would run into it (Reconcile on that account; the Import page). There is no time lapse.
- Records changed with it: shared-layer §2.8 ("Owned by its caller", "The reconcile family"); conventions §1 and §6; S-U2 (JA-22's "saved by You" credit); CAP-RECON-MCP; on `lane/import`, A-import (J-D1's take-over, its live read-only view and `import.sessions.take_over`, which S0307 removes) and the CAP-IMP-* rows that name the take-over.

## Note (2026-12-13): an AI may undo any change
The owner, 2026-12-13, in session, asked by S0317 (U2-11) whether an agent may undo a change it did not save, since such an undo has no Undo of its own ("Undo once, no redo", ADR-0073 amendment of 2026-12-07), verbatim: "Any change". So an AI may undo any change, the user's or another app's. Stated limit beside decision 4: that one kind of AI change, an undo, is listed "Not reviewed" with no Undo; a change it took out comes back only by entering it again. Recorded in shared-layer §3.3 and `design/inbox/answered/20261213-agent-undo-of-others-changes.md`.

## Note (2026-12-18): decision 5 as built for a plain balance check (S2003)

The broad review found (E-2, E-18) that on `lane/accounts` an AI app could acknowledge Beancount's `BalanceError` and save a failing check on the real ledger once S2001 promoted `balance.add`; S2003 confirmed it with a test on a copy. Since S2003, `reconcile.propose_check` refuses an AI caller's (`agent` or `assistant`) plan whose new errors include a `BalanceError` on the check it adds: `CHECK_DOES_NOT_AGREE`, no plan kept (`app.accounts.checks.when_agrees`, in the preview's guard). The window's propose is unchanged: the error is listed and "Save anyway" saves it. A check that a pad makes agree is not refused (the pad is the write-off the user asked for). `reconcile.propose_fix` (`check: when_agrees`, not built) is to use the same rule. No change to the decision.

## Amendment (2026-12-19): "Looks right?" before an AI saves; Reconcile's Read with AI is the window's save
Owner, 2026-12-19, in session, verbatim: "I think even for outside AI assistants, it might be nice if it says, "This is what I'm intending to do. Looks right?" and the user says okay and then still has the possibility to review and undo afterwards. IS that an easy fix? If yes, we should do it. IF not, skip." And on the AI Assistant design's Q3 (Reconcile from a statement with the AI), verbatim: "B".
- **The built-in AI Assistant asks before every save, once per plan.** Finzytrack writes the question from the plan (its summary, net effect, new errors and broken reconciled balances, in the registry's words), titled "Looks right?", with the fixed choices Save (Save anyway when it carries a warning) and Don't save. The assistant's `changes.apply` is refused (`NOT_CONFIRMED`; `ACK_NOT_GIVEN` when an acknowledgement was not pressed) unless the conversation holds that structured Save, bound to the plan's `plan_id` and `preview_hash`; a plan whose preview changed needs a new question. Stage calls on its own staged state (its import, reconcile and draft sessions) need none; `changes.set_aside_damaged`, though a stage, is not one of them.
- **Outside AI apps are guided, not enforced**: the MCP instructions (item 5) and the guide recipes tell them to propose, show the summary and net effect, ask "Looks right?", and apply only on agreement, once per plan. Finzytrack does not see their chat, so it cannot hold them to it (the owner's "IF not, skip" for the enforcement).
- **The review afterwards is unchanged**: Save on the question does not mark the change reviewed; it is "Not reviewed" in Activity with one Undo, as decision 4 says.
- **Reconcile's From AI tab** (A-accounts §3) reads the statement with the AI Assistant and fills the normal Reconcile screen; the person checks it and presses Reconcile, so the window saves (Who: You), and the statement's source `ai` with `read_by` is recorded with the change. Decision 5 ("an agent's reconciliation marks the account reconciled only when the statement's balance agrees") applies to AI callers (an AI app, or the chat when asked there), not to this save.
- Records changed with it: landed with it on `next` (S1025): shared-layer §4.4 (instructions item 5). Following with L-assistant's design commit on `next`: conventions §6; I-investments §5, §5b; `verticals/L-assistant.md` §A.3.2, §A.3.3b, §B.3 items 6-7. On lane/accounts: A-accounts (§3 From AI, "The AI path", UI4a, UI4e; landed in S2004). Built by BL-1068 (the guidance) and L-assistant AS1c (the enforcement), AS6c-AS6d (Reconcile).

## References

ADR-0033 (superseded in part), ADR-0067, ADR-0073 and its note and amendment; INV-13; shared-layer §2.4, §4.4, §6; S-U2 D2, D10, U2-11; BL-0476, BL-0495, BL-0498, BL-0499; CAP-AI-PROPOSALS, CAP-AI-LEDGER-WRITES, CAP-RECON-MCP, CAP-DOC-TXN, CAP-DOC-ACCOUNT.
