# A closed account with an open account under it: may it stay on screen while closed accounts are hidden?
- Asked: 2026-12-14 by the implementer of S0329 (A-accounts UI1a), from the verifier's round 2 (V2-1)
- blocks: nothing (S0329 lands with option 1; a later choice is a small change in `features/accounts/tree.ts`)
- Rubric item: 8 (truly ambiguous: the design's "no exception" never met this case)
- ADRs checked: none on the Accounts tree; the rule is the A-accounts design's MR2-6 ("hidden unless Show closed accounts, with no exception"; IC12 cut by the owner, 2026-12-12) and B.5's must-not-pass "a parent built by the window". MR2-6 was about a closed account **with money left**; neither it nor B.5 speaks of a closed account with an **open** account under it.

## Context (plain language, a concrete example first)

Beancount lets you close an account and keep an account under it open (a `close` closes only the account it names). Example:

```
2020-01-01 open  Assets:A
2020-01-01 open  Assets:A:B:C
2024-06-30 close Assets:A
```

`Assets:A` is closed; `Assets:A:B:C` is open and holds 100.00 EUR. "Show closed accounts" is off.

The page as built draws:

```
Assets                 100.00 EUR
  A   Closed 2024-06-30  100.00 EUR
    B                  100.00 EUR
      C                100.00 EUR
```

So a closed account stays on screen, marked "Closed 2024-06-30", while an open account is under it. Without that, the open account's 100.00 EUR would sit on no row: `Assets` would say 100.00 EUR and no row below it would show where.

The "Show closed accounts (N)" count still counts `A` (it is a closed account), though it is already on screen.

## Options (cheapest first; mark Cheapest and Cleanest; PROCESS.md §5, IMP-0114)
1. **Keep it as built**: the closed account stays drawn, marked "Closed <date>", while an open account is under it. **Cheapest and Cleanest.** No more work; the tree stays the ledger's own tree.
2. **Hide the closed account and draw the open one at the nearest drawn ancestor** (`C` directly under `Assets`). The window may not re-parent rows (B.5's must-not-pass "a parent built by the window"), so the server would have to answer a second parent for each account; more code, and `C` under `Assets` is not how the ledger names it.
3. **Hide both**: the open account and its money vanish from the list while `Assets`' total still counts them. Hides open money; not recommended.

## Recommendation
Option 1. The others either re-parent rows in the window (forbidden by B.5) or hide open money. It is a rare setup, and option 1 shows the ledger as it is. Built and verified in S0329 (fix round 1, V1; verifier round 2 PASS, no High).

## Answer (owner, verbatim, with date)
Owner, 2026-12-14, in session (relayed by the orchestrator; one answer to the five open questions of that day): "As recommended for all 5 open questions."
For this note: **option 1**, keep as built: a closed account stays drawn, marked "Closed <date>", while an open account sits under it. Recorded in `design/journal/S0329-accounts-page.md`, the CAP-ACCT-TREE note and A-accounts §1 (in S0328's records).
