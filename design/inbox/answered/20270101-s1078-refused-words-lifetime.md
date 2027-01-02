# How long do a refused save's words and "Show it" stay in the bar? (replacing the press hold, BL-1201)
- Asked: 2027-01-01 by the implementer of S1078
- blocks: the BL-1201 part of S1078 only (BL-1199 and BL-1202 go on)
- Rubric item: 8 (and a change of the owner's accepted spec text, A-transactions As built (S1074): "while the draft is unchanged")
- ADRs checked: ADR-0035 (the bar's controls), ADR-0076; none says how long a refusal's words last. The sentence is spec text the owner accepted in S1074 (fix rounds 2 and 5, the owner's "2"). EP-33 (owner, 2027-01-01) rules out the hold that protects it now.

## Context (plain language, a concrete example first)
You press Save. Finzytrack refuses it because one transaction, "2026-12-28 Market Hall", would not read. The bar says: "Not saved. 2026-12-28 Market Hall: Beancount would not read this transaction as the change asked for. Change it and save again. **Show it**". "Show it" moves the grid to that row.

Today the words and "Show it" go as soon as the draft changes in any way, because the refusal was about the draft as it was. One case breaks this: you are still typing in another row's cell (say, a payee in row 12) and you click "Show it". The click first keeps your payee (clicking outside a cell keeps its edit), which changes the draft, so the words and "Show it" vanish before the click lands, and the click hits nothing.

S1074 fixed that by **holding** the bar's line still from the moment the mouse button goes down on "Show it" until it comes up. That is a timing design: it depends on a "button up" event always arriving. The verifier found it does not always arrive (a right-click, a Ctrl-click, or the window losing focus mid-press), and the old "Not saved … Show it" line then stays on screen after the page has moved on (for example while "Saving…"). Nothing is lost and nothing is falsely called saved, but the bar shows a stale line. EP-33 says we replace such designs, not patch them.

## Options (cheapest first; PROCESS.md §5, IMP-0114)
1. **Remove the hold; accept the rare missed click (simplify). Cheapest.** The words go with any change of the draft, as the spec says now. In the one case above, the click keeps your payee, the words go, and the focus goes to Save (today's rule when the bar's action vanishes under the focus). You press Save again; if the row is still wrong, the same refusal and "Show it" come back. End state in code: `SaveBar.vue` loses `held`, `onPress`, `release` and their listeners (about 40 lines); the "action gone → focus to Save" watch stays; spec: the RT6-3 sentence becomes a stated limit. No timing left. Cost: one extra Save press in a rare path.
2. **The words and "Show it" stay until the refused transaction itself changes. Cleanest. Recommended.** The refusal is about one transaction; an edit to another row does not make it untrue. The words stay while the steps that touch the refused transaction (its own steps and any "all matching" step) are the same as at the refusal; they go when one of those steps is added or undone, on the next save's answer, or on Discard. In the case above, typing a payee in row 12 leaves the words and "Show it" in place, so the click lands and the grid moves to Market Hall. End state in code: `useDraftSave.refusedNow` compares those step ids (from `draft.ts`'s `handStepsOn` and `scopeSteps`, which exist) instead of the whole draft's identity; the hold in `SaveBar.vue` is removed as in option 1. If the open cell is on the refused row itself, the click changes that row, the words go, and the focus goes to Save, which is right: that row changed, so the old refusal may no longer hold. Spec change: "while the draft is unchanged" becomes "while the refused transaction's steps are unchanged". No timing left.
3. **Keep the words until the next Save or Discard, whatever changes.** Simple and no timing, but after you fix Market Hall the bar still says it would not read until you press Save: a line that may be untrue. Not recommended.
4. **The verifier's patch: hold only on a left-button press, and also release on window blur and right-click menu.** Smallest diff, but it keeps a timing design (it still waits for some release event), which EP-33 rules out; the next unusual press path would be the next finding. Not recommended.

## Recommendation
Option 2. It removes the timing design and keeps the words exactly as long as they are true for the transaction they name, so the rare click from another row's open cell works without any hold. It costs one small, state-only check (a comparison of step ids) and one spec sentence. Option 1 is the fallback if you prefer no spec change: it is equally timing-free and only costs an extra Save press in a rare case.

Review history of the mechanism being replaced: the hold came from S1074 fix round 6 (RT6-3, V6-F3); S1074 took 6 fix rounds and 7 verifier rounds, 0 High on this mechanism; its one finding (V7-F1, Low, class a: a stale "not saved" line) is BL-1201.

## Answer (owner, verbatim, with date)
2 (owner, 2027-01-01, in session, relayed by orchestrator A: option 2, "The words and Show it stay until the refused transaction itself changes")
