# May the main sidecar say "agrees" for a check that is not in the ledger yet, with its own copy of Beancount's comparison?
- Asked: 2027-01-01 by the implementer of S2009 (`reconcile.check_draft`, the read behind Add balance check; A-accounts UI2b)
- blocks: the `agrees` field of S2009's read, and through it S2010's live "agrees" / "to agree, your ledger needs …" word (BL-2010). Later, RC2b's balance line and the agreement series (BL-0602 names the same choice). The rest of S2009 goes on: the ledger's figure, the number as it will be written, the needs figure, the previous check, the pending lines, whether Pad is offered.
- Rubric item: 4 (an ADR amendment and INV-02's "Enforced by" line)
- ADRs checked: ADR-0024 with its amendment of 2026-12-14 (it moved the **tolerance** rule into the sidecar and says: "The comparison 'within the tolerance' (Beancount's `abs(difference) > tolerance`) is the `balance-check` concept, not part of this amendment: its home for statement comparisons is decided with RC2b (BL-0602)"); ADR-0054 (the sidecar never imports Beancount; it asks the engine); INV-02 ("Finzytrack never reimplements them"); A-accounts T7 ("one pure function … used by every 'agrees' here (the check dialog, …)"). None settles where the comparison runs.

## Context (plain language, a concrete example first)

You open Add balance check on Checking for the end of 2026-11-30. Your ledger holds 6,855.004 EUR at that moment. You type the bank's figure, 6,855.00. Before you press Save, the dialog should say **"agrees"** or **"to agree, your ledger needs +60.00 EUR"** (the accepted design, UX-D8).

Beancount decides "agrees" in two steps. The first is the **tolerance**: `6855.00` has two decimals, so it allows 0.01. You already allowed the sidecar its own copy of this rule (2026-12-14). The second is the **comparison**: the check fails when the difference is bigger than the tolerance, `abs(6855.004 − 6855.00) = 0.004`, which is not bigger than 0.01, so it agrees. This is one line in Beancount's balance check (`if abs(diff) > tolerance: error`).

That one line is the `balance-check` concept. The concept counter gives it one home, in the engine, and refuses a copy anywhere else. The 2026-12-14 amendment moved the tolerance and kept the comparison out, on purpose. So writing `abs(diff) > tolerance` in the sidecar needs your word.

A check that **is** in the ledger never needs this. Its verdict is Beancount's own, read from the mirror. Only a figure that is not a check yet needs the comparison: the dialog's typed amount, a statement's closing, the agreement series.

## Options (cheapest first; PROCESS.md §5, IMP-0114)

1. **No "agrees" before Save.** (**Cheapest**.) The dialog shows "Your ledger: 6,855.004 · Use it" and the figure the ledger needs ("to agree, your ledger needs +0.004 EUR"). Beancount's verdict arrives only at Save: a failing check opens the review with "Save anyway" (built). **Cost:** it cuts UX-D8's live "agrees" (a capability change: CAP-ACCT-ASSERTIONS' note). It also says "needs +0.004" where Beancount will pass the check: the must-not-pass case of T7. RC2b then faces the same choice again.
2. **Amend ADR-0024 again: a second pinned port of the comparison in the sidecar** (**Recommended**). A function `agrees(ledger, check, tolerance)` in the sidecar's domain kernel, Beancount's `abs(ledger − check) > tolerance` in Beancount's own 28-digit context. It becomes the sidecar's home of `balance-check` in the concept counter, as `app.domain.tolerance` is for the tolerance. It is pinned the same way:
   - a real-engine oracle test: the read's verdict equals Beancount's own on the same checks, written into a copy and loaded (both outcomes, the 0.01 edge, `291.5` CHF, units), already written for S2009;
   - a generated grid against Beancount's `ops.balance` in the oracle's environment, so a Beancount change fails the build.

   It answers "not told" (no verdict) when Beancount's sum could differ from the exact one (more than 28 significant digits) or the multiplier is no number. **Cost:** about a quarter day in S2009; INV-02's "Enforced by" line names the second home.
3. **Ask the engine: a new engine query that runs Beancount's own check function on the figures** (**Cleanest**: one implementation, Beancount's). The sidecar sends the ledger figure, the written check and the multiplier; the engine answers each verdict. **Cost:** a protocol version bump, and an engine job on every pause in typing. That job shares the engine's queue with saves, so a save can wait behind the reads (EP-33: correct, but slower). About 1 more day, plus a data-safety look at the queue.

## Recommendation

**Option 2.** The comparison is one line. It is pinned by the same discipline you accepted for the tolerance port, and by a real-engine oracle that compares both outcomes, so it fails the build the day it drifts. Option 3 buys the same verdict with a protocol bump and engine-queue traffic on every keystroke pause. Option 1 drops a designed word and states a false "needs +0.004".

Review history: the tolerance port (S0328, A-accounts RC1) landed with its vectors and grid. It needed no fix round for the port itself. S0328's rounds were about the marks and their dates (S0328 journal). S2009's read has had no review yet.

If you pick option 2, S2009 records it as an ADR-0024 amendment quoting your words, names the home in `scripts/concept_counters.py` and INV-02's "Enforced by" line, adds the grid test, and closes BL-0602 for every statement comparison (RC2b then reuses the function).

## Answer (owner, verbatim, with date)
1 (owner, 2027-01-02, in session, relayed by orchestrator A: "1: No verdict before Save")
