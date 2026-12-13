# Should an agent's undo of its own change clear "breaks a reconciled balance" for Mark all?
- Asked: 2026-12-12 by the orchestrator (S0301 verifier V1)
- blocks: nothing today; must be settled before U2-11 (agents may apply)
- Rubric item: 2 (a review rule the owner accepted, D2, read in a new direction)
- ADRs checked: ADR-0073 (operations first), the S-U2 design (D2 "Mark all skips changes that broke a reconciled balance … those need a look each"; the band leaves on undo; S0280's Status). None says who must make the undo for the flag to clear.

## Context (plain language, a concrete example first)
Claude Desktop changes a card transaction and the card's reconciled balance is now off by 60.00 EUR. A minute later Claude Desktop undoes its own change. Since S0301, an undone change no longer counts as "breaks a reconciled balance", so "Mark all reviewed" marks both the change and its undo, and nobody looked at either. The ledger holds neither change's effect, so no money is wrong; what is lost is the look D2 asked for. Before S0301 the change stayed for a look. Today nothing reaches this: agents cannot apply changes until U2-11. When a person makes the undo, the person looked at the change to undo it, so clearing the flag is right there.

## Options (cheapest first)
1. **Keep as built** (S0301): any undo clears the flag; Mark all marks both. **Cheapest** (no work); the agent's change and undo pass unseen.
2. **Only a person's undo clears the flag:** an undo made by an agent leaves the change flagged (and its row in "Not reviewed") until a person looks; Mark all skips it as before S0301. **Cleanest**: D2's "a look each" holds for every change a person has not seen. About half a day (the undone rule's answer carries who undid it; tests).
3. **Neither undo is marked by Mark all when an agent undid its own change**: both stay "Not reviewed". Like 2, but noisier (two rows for one non-event).

## Recommendation
Option 2: it keeps the owner's D2 rule exact (a person looks at every change that broke a reconciled balance unless a person undid it), at small cost, before agents can apply. Mechanism history: S0301 (one verifier round, no High; the loosening held under every other attack).

## Answer (owner, verbatim, with date)
"Only a person's undo (Recommended)" (owner, 2026-12-12, in session). Recorded as BL-0525, due before U2-11.
