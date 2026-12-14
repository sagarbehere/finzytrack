# May an AI agent undo a change it did not save (yours, or another agent's)?
- Asked: 2026-12-13 by the implementer of S0317 (S-U2 U2-11, "Agents may apply")
- blocks: S0317's hand-off (the rest of U2-11 is built and its tests pass; only this rule is open)
- Rubric item: 5 (adds or cuts what an agent can do) and 8 (two accepted rules read together give two answers)
- ADRs checked: ADR-0076 (decision 4: "Every agent change is one entry in Activity marked 'Not reviewed', with one Undo"), ADR-0073 and its amendment of 2026-12-07 ("Undo once, no redo": an undo itself cannot be undone; "to get it back, re-apply or ask the agent again"), S0286's journal D3 ("Which changes an agent may *undo* (one the window made?) is the propose's rule and U2-11's question"), the S-U2 design (D8, the chain is the window's), `design/inbox/answered/20261212-agent-self-undo-and-mark-all.md` (only about an agent undoing its *own* change). None says whether an agent may undo a change someone else saved.

## Context (plain language, a concrete example first)
On Monday you add a 1,200.00 EUR rent payment in the Finzytrack window. On Tuesday you ask Claude Desktop to tidy up last week, or a note in an imported file tricks it, and it undoes your rent payment. Today's code lets it: `changes_propose_undo` has no rule about whose change it undoes, and once U2-11 lands the agent can apply that undo. Activity then shows the agent's undo as "Not reviewed", but it has **no Undo button**: an undo is never undone (your "Undo once, no redo" of 2026-12-07). Getting the rent payment back means typing it in again from the change's page, or asking an agent to add it again. So for this one kind of agent change, ADR-0076's safety net ("Not reviewed, with one Undo") does not hold.

An agent undoing **its own** change has no such problem: the ledger just goes back to how it was before the agent acted.

## Options (cheapest first)
1. **Allow it, as built.** An agent may undo any change it is asked to, yours included; the undo is listed "Not reviewed" without Undo, and the stated limit is "re-enter it from the change's page". **Cheapest** (no work). Leaves one agent write that removes your data with no one-key way back.
2. **Agents undo only changes they saved themselves.** `changes_propose_undo` refuses an agent's undo of a change saved by you or by another agent, with a plain refusal ("This change was saved by someone else. An AI agent can undo only changes it saved itself." / "Ask the user to undo it in Finzytrack's Activity."); the window's Undo is unchanged and can undo anything. "Saved by" is the change's recorded saver, compared as the plan rule compares callers (S0286). From a phone you could not ask an agent to undo a change you made at the desktop; you would undo it in the window. **Cleanest**: every agent change keeps ADR-0076's "with one Undo", and the rule matches S0286's "an agent applies only its own plan". About 1-2 hours in S0317 (one check before planning, one code, tests, the instructions' line on `CHANGE_TOUCHED_LATER`).
3. **Allow it, and let an agent's undo be undone.** Restores the safety net for option 1, but reverses "Undo once, no redo" for agent undos, which you chose to cut a day or two of edge cases; a slice of its own (the "undone" rule, the chain, the window's words).

## Recommendation
Option 2: it keeps the after-the-fact safety net whole at small cost, and it refuses first (IMP-0075) what nobody has asked for yet; if you later want agents to undo your changes from the phone, option 3 can be added then. Mechanism history: it is one more refusal before planning in `changes.propose_undo` (S0267: three verifier rounds and a data-safety red team, no High) and mirrors the proposer rule (S0286: one verifier round, no High, 10 of 10 loosening mutants killed).

## Answer (owner, verbatim, with date)
"Any change" (owner, 2026-12-13, in session; offered as Cheapest, against the Recommended "Only its own changes"): an AI may undo any change, the user's included; that undo is final under "undo once, no redo". Recorded as a stated limit in S0317.
