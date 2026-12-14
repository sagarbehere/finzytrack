# Which "Reconciled through" date does a parent show for a currency or security checked only on its sub-accounts?
- Asked: 2026-12-14 by the implementer of S0334 (BL-0603, lane A-accounts)
- blocks: S0334 (BL-0603); UI1b's ✓ detail for such a parent
- Rubric item: 2 (finance semantics a user sees: what the ✓'s date and its "transactions since" mean on a parent)
- ADRs checked: ADR-0028 (a check is the durable "reconciled through" record, per account and currency; silent on parents), ADR-0024 (verdicts are Beancount's; silent on dates). A-accounts Finance meaning 7 says today: "The parent's 'Reconciled through' date and 'transactions since' are its own checks'; a commodity checked only below it has the dates on the sub-account's own marker." BL-0603 (S0328 verifier r2, V2-3) asks to change that, so the date gets a meaning the owner has not picked.

## Context (plain language, a concrete example first)
Since S0328, a parent's ✓ follows Beancount's subtree rule (your answer of 2026-12-14): a parent is ✓ in VTI when every account below it that holds VTI is covered by a passing VTI check on itself or on an account above it. But when the parent has no VTI check of its own, its ✓ has **no date**. So `Assets:Stale` can show ✓ on VTI whose only check was on 2020-12-31, with 12 buys since. The design's rule RF-7 is "never a ✓ without its date and its count of transactions since", so the ✓ needs a date: the **oldest** of the checks that cover it (the weakest link), the account that check is on, and the transactions since it. Two details decide which check that is.

**Question 1: an account covered by two checks.** Tree, VTI only, no check on `Broker`:
- `Broker:Joint`: check 2026-12-01 says 10 VTI (passes)
  - `Broker:Joint:Alice`: holds 6 VTI; her own check 2021-01-01 says 6 VTI (passes); 7 buys and sells since
  - `Broker:Joint:Bob`: holds 4 VTI; no check

Alice is covered by her own old check **and** by Joint's new one.
- (a) **Nearest check**: Alice is dated by her own check. `Broker` reads "✓ Reconciled through 2020-12-31 · on Joint:Alice · 7 transactions since".
- (b) **Newest covering check**: Alice is dated by Joint's check, the newer of the two. `Broker` reads "✓ Reconciled through 2026-11-30 · on Joint · 0 transactions since".

(b) is what the total means: Joint's check confirms the 10 VTI that make up all of `Broker`'s VTI today; a mix-up between Alice and Bob would not change `Broker`'s total. Alice's own row still shows her own old date.

**Question 2: an account that holds none now but has a check.** No check on `Broker`:
- `Broker:A`: holds 10 VTI; check 2026-12-01 (passes)
- `Broker:Old`: sold its 5 VTI in 2022; last check 2021-01-01 said 5 VTI (passes); holds 0 now

- (c) **Only accounts that hold it count**: `Broker` reads "✓ through 2026-11-30 · on A · 0 since". `Old` is ignored, as your subtree rule ignores an account that holds none. But if *no* account holds VTI any more (only `Old`), the ✓ has nothing to date, and RF-7 is not met there.
- (d) **Accounts that hold it or have a check in it count** (the same accounts that make VTI appear on the parent at all): `Broker` reads "✓ through 2020-12-31 · on Old · 1 transaction since" (the 2022 sale, which no check has confirmed). One zero check on `Old` (or a check on `Broker`) brings it to 2026-11-30. `Old`'s own row already shows the same old date.

## Options (cheapest first)
1. **Serve no date** (**Cheapest**): no code. UI1b shows "VTI: checked on its sub-accounts" with no date and the user opens the sub-account. RF-7 is not met: `Assets:Stale`'s ✓ does not look old.
2. **(a) + (c), only when the parent has no check of its own**: the nearest check of each holder, the oldest of those. Its own rule beside the parent's own-check rule; still no date when nothing is held.
3. **(b) + (d), one rule for every account** (**Cleanest**, **Recommended**): "reconciled through" = the oldest, over the accounts (the account itself or below it) that hold the commodity or have a check in it, of the newest passing check on that account or on an account above it (up to the listed account). For any account with a passing check of its own this gives exactly today's date and count, proved and pinned by test (its own check covers everything below it, so nothing is older), so nothing served today changes; it only fills today's empty dates. The answer also names the account the check is on (`through_account`), so the window can say "on Joint".

## Recommendation
Option 3: one rule, already true of every date served today, and the date always means "the parent's total in this currency is confirmed by checks up to this day; these transactions came after". The cost: an account fully sold out with an old check keeps its parent's date old until a zero check is added there (its own row is old too). Work: about half a day in `reconcile.status` (`app/accounts/reconcile.py`, `app/mirror/listing.py`); no mirror change. Mechanism history: S0328's subtree rule took one fix round (the Medium was the subtree policy question itself, settled by your answer); no High.

## Answer (owner, verbatim, with date)
Owner, 2026-12-14, in session, to the orchestrator, who put options 1-3 above (1 no date, Cheapest; 2 nearest check, holders only, only when the parent has no check; 3 one rule for every account, "as reconciled as its least recently checked part", Cleanest, Recommended) among ten questions, each with a recommendation: "I am tending to accept all ten as recommended", then "Yes, A." (confirming all ten recommendations). For this question: **option 3**, (b) the newest covering check of each account and (d) the accounts that hold the commodity or have a check in it, one rule for every account, with `through_account` naming the account the check is on.
