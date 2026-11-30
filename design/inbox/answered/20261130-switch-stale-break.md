# May an error from an old, already-ended switch mark the current switch broken?
- Asked: 2026-11-30 by the orchestrator, slice S0188-switch
- blocks: S0188-switch
- Rubric item: none of 1-8; the review budget's rule (PROCESS.md §3; ADR-0068 D6): a further fix round on one mechanism needs the owner's options note
- ADRs checked: ADR-0063 and its amendment of 2026-11-30 (fail-stop, `answered/20261130-switch-unexpected-error.md`); neither says what an error from an ended switch does.

## Context (plain language, a concrete example first)
Example: you start a switch from A to B, then press Stay; that switch ends "stayed" and nothing changed. You start a new switch to B; it opens B and says "opened". A moment later the first switch's leftover thread, still finishing its check, hits a bug and raises. Today the fail-stop marks whatever switch is current as broken, so the screen now says "The switch did not finish. Quit Finzytrack and open it again." about a switch that did finish. That is a false outcome (round 3 verifier, V3, class (a)). No byte is lost; it needs an internal bug plus a Stay plus a new switch within that narrow time.

The cause is a choice the implementer made beyond your option's words: "an error after a switch has ended still marks it broken".

## Options (cheapest first; PROCESS.md §5)
1. **Accept as a stated limit.** No work. The false "did not finish" stays possible in this narrow case.
2. **Mark only the switch that is still under way and owns the thread.** An error from an ended switch's thread is logged and changes nothing. A few lines (the catch-all checks the thread's switch number and that it has not ended), one test, then the fresh verifier round and the red team again. Your fail-stop rule is unchanged: the switch that hits the error stops and tells the truth.
3. **Keep marking, change the words.** The broken screen stops saying "did not finish" ("Something went wrong inside Finzytrack. Quit Finzytrack and open it again."). True in every case, but it tells you less about the switch you started.

## Recommendation
**Option 2.** It is what your fail-stop choice says ("the switch did not finish" stays true because only an unfinished switch is marked), it is the smallest change, and it removes the only false outcome round 3 found. Review history of the mechanism: S0188 round 1 (red team 3 High, verifier 1 Medium class a), round 2 (red team 1 High, verifier 1 Medium class a; owner chose fail-stop), round 3 on fail-stop (red team 0 High, 4 Low; verifier V3 Medium class a, 2 Low).

## Answer (owner, verbatim, with date)
"Mark only the live switch (Recommended)" (owner, 2026-11-30, answering the question in this session)
