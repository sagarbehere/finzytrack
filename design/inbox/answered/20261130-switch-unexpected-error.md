# What should a workspace switch do when Finzytrack's own code fails in the middle of it?
- Asked: 2026-11-30 by the orchestrator, slice S0188-switch
- blocks: S0188-switch (and so slices 7, 8 and 10 of S0179's cut, which build on the switch)
- Rubric item: none of 1-8; the review budget's rule (PROCESS.md §3; ADR-0068 D6): a second fix round on one mechanism needs the owner's options note
- ADRs checked: ADR-0063 (the switch's order; says nothing about an internal error mid-switch), ADR-0068 D6 (this note), ADR-0019 (the boot's open, reused by the switch). None decides how much the switch must repair itself after a bug in its own code.

## Context (plain language, a concrete example first)
Example: you have workspace A ("Home Books") open and choose workspace B. The switch finishes A's work, closes A, undoes any interrupted save, then opens B. Now suppose a bug in Finzytrack's own code raises an unexpected error in one of those steps, say just after A closed. What should you see?

Round 1 (S0188's first reviews) found that the switch then told you something false: "Stayed in A" while A was actually closed, or "B did not open" while B was open, or it dropped the "Finzytrack undid an interrupted save" notice. Fix round 1 taught the switch to repair itself: after an error it checks what is really open, puts things back in order and reports that. Every round-1 case now passes.

Round 2 still found false reports in narrower cases:
- **R2-F1 (High):** the error happens just as you press Stay. Your Stay is taken first, the repair is skipped, and you see "Stayed" while A is closed. The app then refuses every switch until you restart it. Reproduced 10 times in 10.
- **R2-F2 (Medium):** two errors in a row can attach the wrong "undid a save" notice, or drop the right one.
- **R2-F3 (Medium):** an error inside the job scheduler can let an undo run unreported. One of the limits written in the code also describes this case wrongly.

**How likely this is:** each case needs an unexpected exception from Finzytrack's own code: a programming bug, not a full disk, a disk error or quitting. The reviewers found no realistic trigger. **No ledger byte is lost in any case.** At worst a save waits until you quit, and is then answered truthfully.

## Options (cheapest first; PROCESS.md §5)
1. **Land as it is; record the remaining cases as stated limits.** No more work. The false "Stayed", the stuck app and a possibly lost notice remain possible after an internal bug plus unlucky timing.
2. **Policy: after an internal error, the switch stops and tells the truth (fail-stop).** On any unexpected error in the switch, it marks itself broken at once. It refuses Stay, Cancel and new switches from that instant, and shows "Something went wrong inside Finzytrack. The switch did not finish. Quit Finzytrack and open it again." It no longer tries to repair and guess the outcome, so most of fix round 1's repair code goes. Opening Finzytrack again runs the normal boot: it undoes any interrupted save, then opens your last workspace. Stated limits: until you restart, the app does nothing else, and a save waiting on A is answered when you quit. A notice for an undo the broken switch already did is shown if that undo had finished; otherwise it is lost, a case written down as a limit. One fix round that removes more code than it adds, then the fresh verifier round and the data-safety red team again.
3. **A second fix round that keeps the self-repair:** refuse Stay and Cancel while a repair is pending, take notices from the run's own result, correct the limit's wording. A smaller change than option 2, but it keeps the repair code. The reviews have now found false outcomes in it twice, so a third round is possible.

## Recommendation
**Option 2 (fail-stop).** It is the simpler mechanism (EP-30), and it never claims an outcome it cannot know: after a bug, "the switch did not finish" is always true, while a repaired guess has now been wrong twice. A bug inside the switch is rare enough that asking for a restart is a fair price, and the restart runs the same well-tested boot path (S0184). Option 1 leaves false outcomes reachable; option 3 keeps a mechanism with this review history.

Review history of the self-repair (the mechanism options 1 and 3 keep): S0188 round 1, verifier 1 Medium (class a) and 3 Low, data-safety red team 3 High and 1 Medium; fix round 1 (105780cf); round 2, verifier 1 Medium (class a) and 2 Low, red team 1 High, 2 Medium and 2 Low. Its family: the queue (S0053, 2 rounds; S0187, 1 round), the boot (S0173, 3 rounds; S0184, 2 rounds). Option 2's fail-stop has no history yet; it is the boot's own pattern (a boot that fails ends on a screen that says "open Finzytrack again", S0173, S0184).

## Answer (owner, verbatim, with date)
"Fail-stop (Recommended)" (owner, 2026-11-30, answering the question in this session)
