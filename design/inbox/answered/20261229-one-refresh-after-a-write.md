# How should the screens refresh after a write (BL-1043)?
- Asked: 2026-12-29 by the implementer of S1057 (BL-1043, Θ3 W3)
- blocks: S1057 (BL-1043); TS18 and TS19 wait on BL-1043 by the roadmap's order (U2)
- Rubric item: 8 (truly ambiguous, costly to reverse), with PROCESS.md §3.1: the family's refresh rules needed three fix rounds (S0257), two on your options notes, so the policy comes to you before any code. Option 3 also touches a user-facing absolute (a save over 1 s at demo size or 5 s at 54k entries), always yours.
- ADRs checked: ADR-0037 ("Invalidate once per own write", by `x-ft-writes`; that half never built, its 2026-12-02 amendment), ADR-0038 (`x-ft-writes: ledger | config | none`), ADR-0068 D1 (the save does no load of its own; a rebuild after the save updates the screens), ADR-0076. None says what happens when the declared scope and the moment the new data exists do not line up, which is what the facts below show.

## Context (plain language, a concrete example first)

You fix the amount of a grocery transaction on the Transactions page and press Save. Afterwards the list, the account balances and the Activity list must all show the new amount.

How the app does this today, by kind of write:
- **A save to the ledger** (Save, Undo): the save dialog, once it knows the save landed (or cannot tell), asks the server "what is the ledger's version now?". When the answer is newer, the app reads every ledger screen again. The Activity list waits 1 s first, so an AI saving 20 changes in a row causes one read.
- **Mark as reviewed** (Activity): writes only the change log, not the ledger, so the version does not move. It re-reads the Activity lists by its own rules (stop reads still running, re-read the band at once, keep your place after marking one change). These rules took three fix rounds (S0257), two of them on your notes ("Small fix round", "One last small fix").
- **Set aside damaged records** (Activity): also log-only; it re-reads only the list on screen. I found a gap here: the alert band reads the same log and is not re-read, so it stays as it was until the next ledger change.
- **Turning AI apps on or off, creating a key, opening a workspace**: the server's answer is the new state, and the screen shows it directly.

BL-1043 (filed from the broad review's R-18, "five ways to refresh after a write") asks for one automatic step after every write, driven by what each operation declares it changes, and for the save's answer to carry the ledger version. Checked in code, three facts change that plan:

1. **The save's answer cannot name the new version without slowing the save.** A save writes the files; the screens' data is rebuilt in the background afterwards (ADR-0068 D1). The answer already carries a version, the one from before the save. To carry the new one, every save would wait for a full Beancount load (seconds on a large ledger).
2. **An automatic step after every write call cannot tell whether a save wrote anything.** While a save whose outcome is unknown is being checked, the window sends the same request about once a second, and each call is a "write". Only the save's outcome rule ("Saved", "Not saved", "Cannot tell") knows. So *when* to refresh belongs to the flow that reads the outcome. *How* to refresh can live in one place.
3. **The log-only writes have no declared scope.** Mark and set-aside declare that they write nothing (`none`), and the Activity reads are filed under the ledger. So "refresh what this write changed" has nothing to match on until both sides declare the log.

## Options (cheapest first; PROCESS.md §5, IMP-0114)

1. **Write the rule down, add one shared function, keep the rest** (**Cheapest**). One function in the API layer, "the ledger changed in workspace X: ask the version", called by the save flow, the undo chain and later the assistant chat's "change" messages (BL-1139). Each other refresh stays where it is, and the rule per kind goes into ARCHITECTURE.md and frontend/CLAUDE.md. A lint stops new screens from refreshing by hand, except the two Activity files, named. Set-aside also re-reads the band. No contract change. About 0.5 day, Light review. Left behind: mark and set-aside still declare `none` though they write the log, and BL-1043's guard ("every write refreshes what it declares") is replaced by the written rule.
2. **One refresh function, driven by declarations, called at the known outcome** (**Cleanest** that holds up; **Recommended**). The contract states what each write changes, `x-ft-writes`: `ledger`, `config`, `none` and a new `trail` (the change log). Mark and set-aside declare `trail`, and the Activity reads declare that they read the log (a new `trail` read scope, still followed by the ledger version). One function, `afterWrite(workspace, scope)`, does each kind's refresh: `ledger` asks the version; `trail` re-reads every Activity read of the workspace, using the mark's current rules, moved and not changed; for `config` the answer is the new state and the caller shows it. Callers call `afterWrite` when they know the outcome. The mark keeps only its own screen detail (keep your place after one mark). A test checks that every write the contract declares has its refresh, and the lint from option 1 applies. About 1 to 1.5 days, Light review. It moves rules tuned over three fix rounds, and their existing tests must pass unchanged.
3. **BL-1043 as written**: an automatic step inside the API layer after every write call, by declaration alone, and the save's answer carrying the new version. Each save then waits for the background rebuild (fact 1), which puts the 1 s and 5 s save limits at risk. A held save being checked once a second asks for the version once a second (fact 2). The review would be Full, because it changes what a save answers and when. About 2 days plus the measurements. Not recommended.

## Recommendation

**Option 2.** It is the only option where the contract states truthfully what each write changes and one function does each kind's refresh. It avoids option 3's slower saves, and it costs about half a day more than option 1, whose untruthful declarations would stay and be met again at the chat and at TS18/TS19.

Review history of the mechanisms option 2 moves:
- The Activity marks' refresh: S0257, four verifier rounds and three fix rounds, the second and third on your options notes, with 0 High after round 1.
- The first-page rule of the Activity list: S0252 and S0255.
- The version ask after a save: S0280, found by a failing test and guarded by a mutant-killed test.

None of these changes behaviour in option 2; they move, and their tests stay.

A policy that removes the need: if you prefer option 1, BL-1043 closes with the rule written down and R-18 counted as settled by it.

## Answer (owner, verbatim, with date)
Owner, 2026-12-29, in the orchestrator's question dialog (the question put: "Refreshing screens after a save (BL-1043, which blocks TS18 and TS19) … Which approach?", with options 1-3 above), verbatim: **"Declared scope + afterWrite (Rec.)"**, the option described as: "Cleanest. Each write declares what it changes (ledger, config, or the new 'activity log'), and one shared afterWrite function refreshes exactly that. The screen calls it once it knows the save's outcome. Mark and set-aside declare the log. A test checks every write has its refresh, and a lint stops ad-hoc refreshes. Fixes the band bug. About 1-1.5 days, normal review. Recommended: it states the facts instead of guessing, and keeps saves fast." Not chosen: "Documented rule + helper" (option 1) and "As BL-1043 was written" (option 3). Relayed by the orchestrator; recorded by S1057.
