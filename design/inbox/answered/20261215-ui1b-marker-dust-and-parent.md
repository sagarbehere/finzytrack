# Two edge cases of the reconciliation marker: dust left after a sale, and a parent account with bank ids
- Asked: 2026-12-15 by the implementer of S0337 (A-accounts UI1b, the reconciliation marker)
- blocks: nothing (S0337 builds the design as accepted; an answer that changes either point becomes a follow-up row)
- Rubric item: 2 (what ✓ and ○ mean to the user)
- ADRs checked: ADR-0024 (kinds), the A-accounts design's Finance meaning 7 and marker table (owner, 2026-12-14, "APply Beancount's own subtree rule"; option 3 of `answered/20261214-parent-reconciled-through-date.md`). None settles either point: the design leaves (1) to the owner (UI1b's row: "UI1b proposes to the owner … before coding it") and (2) to UI1b's brief, and (2) has a finance reading the brief should not settle alone.

## Context (plain language, a concrete example first)

**(1) Dust.** You sell all your VTI shares. Your broker's statement shows 0.00 USD cash left, but the rounding in your ledger leaves 0.0000001 USD on `Assets:Broker:Cash`. That account has a passing EUR check and no USD check. Today the marker counts any amount that is not exactly zero as "held", so the account shows ○ with "USD: no check", although nothing a person would call money is there. Beancount itself has no idea of "too small to count": a `balance … 0 USD` check would pass there (within its tolerance), so writing that check clears the ○.

**(2) A parent with bank ids.** Your bank gives one OFX account id for a whole relationship, so you put it on `Assets:Bank`, and keep your checks on `Assets:Bank:Checking` and `Assets:Bank:Savings`. Both pass. `Assets:Bank` holds no money of its own. By Beancount's subtree rule everything under `Assets:Bank` is checked, so the honest mark is ✓ with "Reconciled through <the older of the two dates> · on Assets:Bank:Savings". But the status read lists only accounts that have a check of their own, so `Assets:Bank` is not listed, and the marker table's ○ row ("Import knows this account (it has bank ids) but it has no balance check") gives it ○ with "Never reconciled", which is not true. This setup is uncommon (bank ids normally sit on the account a statement covers).

## Options (cheapest first)

**(1) Dust**
1. **Keep as built** (any non-zero amount is held; the ○ stays until a zero check is written). Beancount-faithful: its subtree rule has no such threshold either. **Cheapest. Cleanest** (one rule, the ledger's own).
2. "Held" means non-zero at the commodity's display precision (0.0000001 USD rounds to 0.00, so not held). A change to `reconcile.status` (a Full slice with the finance red team, about a day); the ✓ then also hides a real tiny amount the ledger has that a check could disagree with.

**(2) A parent with bank ids, no check of its own, its sub-accounts checked**
1. **○ as the marker table reads** (built now): "Never reconciled" on a parent whose sub-accounts are all checked. **Cheapest**; its words are not true for this case.
2. **Nothing on such a parent when some account under it has a check**, ○ otherwise. A small window rule; its sub-accounts keep their own markers. It loses the ○ when a sub-account with no bank ids is unchecked (that sub-account shows nothing either).
3. **`reconcile.status` lists every account with bank ids**, a check of its own or not, and the subtree rule gives it its state: ✓ with the covering date and account when every holder below is covered, ○ "no check" otherwise. The window then has no ○ rule of its own (the server serves every marker state, as it already serves ✓ and Check fails). **Cleanest.** A change to a money-computing read: a Full slice with the finance red team (about a day); the subtree rule itself is unchanged (S0334's four fix rounds were on the date rule, which this reuses).

## Recommendation
- **(1): option 1, keep as built.** It is both the cheapest and the cleanest: the ledger's own rule, and the fix is one zero check the user can write. Mechanism history: RC1 (S0328, two rounds) and S0334 (four fix rounds, on the date rule).
- **(2): option 3, list accounts with bank ids in `reconcile.status`**, as a follow-up Full slice in the Accounts lane. It removes the only marker state the window works out itself and gives a true ✓ with its date; the case is uncommon, so until it lands option 1's ○ stays (built in S0337). If a Full slice is not worth it for an uncommon setup, option 2 is the cheap honest middle.

## Answer (owner, verbatim, with date)
(1) "Keep as built (Recommended)" (owner, 2026-12-15, in session, question dialog; the other option offered: "Ignore below display"). (2) "Server serves it (Recommended)" (owner, 2026-12-15, in session, question dialog; the others offered: "Show nothing there", "Keep ○ as built"): `reconcile.status` lists every account with bank ids and the subtree rule gives it its state; a follow-up Full slice in the Accounts lane with the finance red team, BL-0642; the ○ built in S0337 stays until it lands.
