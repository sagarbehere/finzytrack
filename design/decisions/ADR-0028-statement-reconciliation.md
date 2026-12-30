# ADR-0028: Statement reconciliation is a first-class use of the matcher

This record decides the "why doesn't my balance match?" capability and how a reconciled state is recorded.

- **Status:** Accepted
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** import, reconciliation

## Context

The owner logs transactions during the month (for example from nightly email alerts). At month end the balance sometimes differs from the bank's, and finding the missing transactions by hand is painful. v0.3 reconciled nothing against statement balances.

## Decision

(owner, 2026-10-24)
- **Reconcile mode of the import pipeline.** Input: statement lines for one anchor account plus the closing balance and date (PDF, CSV/XLS, OFX, a pasted list or a screenshot; the user types the closing balance when the source has none). When the source carries opening and closing balances, opening + Σ lines = closing also validates the parse.
- **Scope:** lines after the last `balance` assertion on that account (the "reconciled up to" boundary).
- **Matching** against existing postings on the anchor account, whatever created them, on amount, a date window and extracted references, with one-to-one assignment.
- **The report always accounts for the full difference:** matched (optionally stamping `import-key`); on the statement but missing in the ledger (proposed drafts); in the ledger but not on the statement; matched but the amount differs (proposed fix); and the arithmetic, with any unexplained **residual shown, never hidden**.
- **Proceed** applies the chosen additions and fixes through the write contract, then inserts a `balance` assertion dated **closing + 1** (Beancount semantics).
- **Assertion traps handled:** an OFX `DTASOF` is often the download time, so the last fully closed day is used; pending `!` entries count in a balance check, so no assertion is proposed while unsettled pending entries fall on or before the as-of date.
- **Auto-accept** of a matched assertion is on by default only when the internal check passed, the as-of day is fully closed, and no unsettled pending entry falls on or before it; otherwise off, with the reason shown.
- **The `balance` assertion is the durable record** of "reconciled through date X", kept in the ledger. A per-account "reconciled through" indicator is derived from assertions, per account and currency.
- The assistant may explain residuals or parse a pasted statement, but it calls the same matcher.

## Alternatives considered and rejected

- **A separate reconciliation store.** Rejected: state placement keeps facts in the ledger.
- **Re-examining all history on every reconcile.** Rejected: the last assertion is the boundary unless the user asks.
- **First-match pairing.** Rejected: two identical payments on nearby dates would both match one entry.

## Consequences

- Holdings reconciliation for investments uses the same report shape (ADR-0032).

## Amendment (2026-12-09, owner, in session): a balance recorded from an import is off by default (S0277)

Owner, on the Import design's Q8 (recording the statement's closing balance when the import is registered), verbatim: "Is this something we can make a checkbox for? If it is ticked, the closing balance is recorded. Default off. I actually have doubts about the ability of Finzytrack to read the closing balance accurately."

- **For a balance read from an imported statement, the offered assertion is off by default**: a checkbox in Register that only the user ticks, even when the internal check passed, the day is fully closed and nothing pending is unsettled. Reason: the owner doubts that Finzytrack can read every source's closing balance accurately (a CSV or XLS file may carry it only in a running balance column, in a summary line, or not at all). This replaces "on by default" in the auto-accept bullet above for that case; the bullet's other conditions stay, as the conditions for offering the checkbox at all.
- **Deferred:** the checkbox is not built with the Import vertical; it is BL-0486 (`post-v0.4`, possibly v0.4.1), to be offered for a rule's Balance column, OFX's balance (as of the last fully closed day) and a summary line found by the rule. The Import vertical keeps the internal check only (opening + lines = closing, nothing written; `design/specs/verticals/A-import.md`, job 3).
- **Not changed here:** the reconcile flow's own assertion, where the user types or confirms the closing balance, keeps the bullet above until Reconciliation's design decides it; that design states whether the same default applies there.

## References

review:12 §2, §3 Q4, §4; review:14 L5-16..22 (reconciled-through indicator); ADR-0027, ADR-0032; INV-14; CAP-RECON-STATEMENT, CAP-RECON-AUTO-ACCEPT, CAP-RECON-THROUGH; BL-0486; `design/specs/verticals/A-import.md` (Q8).

## Amendment (2026-12-10): where reconciliation starts
The owner, in session (verbatim): "Regarding how the Reconciliation UI is reached: Finzytrack has an Accounts view. I was thinking that's where the Reconciliation user flow would start from. Pick an account, select a reconciliation action, which brings up a reconciliation UI and proceed. Reconciliation does not happen via Transactions or Import views. What do you think? We'll of course need to have a whole design discussion around the Accounts view, and we will, but this is where is generally see reconciliation fitting it." The orchestrator agreed. Reconciliation is reached from the Accounts view (an account → Reconcile…); the Transactions and Import pages have no reconciliation action (Transactions' "Find what is missing" removed, owner: "Remove it"). The reconciliation view still takes a statement file (through Import's readers and rules) or a typed closing balance, as decided above. The Accounts and Reconciliation designs start from this; whether Import offers a hand-off link after Register is left to the reconciliation design.


## Amendment (2026-12-11): the reconcile operations live in Import's slice; nothing is stored while a line waits
Owner picks on the Accounts and Reconciliation design (`design/specs/verticals/A-accounts.md`, Reviews, "Persona reviews (2026-12-11)"), verbatim as relayed:
- **Code home:** "Inside Import (Recommended)": "keep ADR-0028: reconcile.* ops in importing/; no statements/ package." The `reconcile.*` operations and their pure cores live in the `importing/` slice and share Import's readers, rules, matcher and session store (a second session family). There is no `statements/` package, and no Import file moves (`shared-layer.md` §7.1).
- **FR1 is superseded.** FR1 asked where a reconciliation that waits for a pending line keeps its statement balance; the owner had picked "On this computer (Recommended)". After the reviews the owner revisited Q2: "Save, no waiting (Recommended)": "saving with a kept line saves the fixes, marks it !, ends the reconciliation with 'Not marked reconciled: 1 line is still pending. Your next statement will settle it.' No waiting state, no chooser, no two-at-once. Supersedes R1 and R2 (no waiting state to store)." (FR1 and FR2 in the repo's copy of the design are R1 and R2 there.) So nothing about a reconciliation is kept after its save: the `balance` check stays the only durable record, as decided above ("A separate reconciliation store" rejected). A reconciliation still open (before Save or Discard) is a staged session on this computer (ADR-0017), like an import session.

## Amendment (2026-12-15): brokerage reconciliation lives in Investments (S0339)
Owner, 2026-12-13, on the Investments design's joint review: "Investments owns it (Recommended)". Recorded from the Investments design (`design/specs/verticals/I-investments.md`, "Neighbour and record changes"; committed by S0339):
- Brokerage reconciliation (an institution's cash and each security's units) lives in Investments' slice as `reconcile.holdings.*`, one session per **institution group** (the accounts the `institution` fact names, ADR-0026's amendment of 2026-12-15, which need not share a parent; not a subtree), using the reconcile family's pure cores and Import's matcher as a library and the shared session store. Its sessions share the reconcile family's (account, commodity) key space and `shared-layer.md` §2.8's contract.
- An institution's cash account (an Assets account holding only currency whose institution also holds securities, with no bank id and no `account-type` checking or savings) is reconciled by it, not by Accounts' Reconcile; Accounts' ⌥B there reads "Reconcile holdings…".
- Where the pure cores live: the 2026-12-11 amendment put them in `importing/`; ADR-0077 and BL-0639 (A-8, owner, 2026-12-15: "Domain module (Recommended)") move them to `app/domain`, which Investments then calls without a slice edge.

## Amendment (2026-12-28): `matched` needs a bank-given id (S1510 fix round 7)
The verifier's round 5 on S1510 (V5-3) found that `pair` called a shared `h:` key (Finzytrack's content key: the date, amount, payee and an ordinal) or any unknown kind `matched`, and did not check whether the bank repeats the id. The owner's "Bank IDs only (Rec.)" (2026-12-27, ADR-0027's amendment) was asked about Import's identical evidence; its reason holds for Reconcile's exact tier too: two look-alike purchases carry one content key, and a bank that reuses an id gives it to two purchases. So a pair is `matched` only on a shared plain element of a bank-given kind (`match.BANK_KINDS`: `ofx`, `email`, `upi`, `imps`, `neft`, `rrn`, a legacy key read as one of them) that the bank does not repeat (as Import's `find` reads it: a `~dup<n>`, two postings, two statement lines), with the same amount and date, or on a transfer leg as before. A pair sharing another id is at most `probable` (the same amount within the window, payees alike), else `pair_to_check`. The tiers, the one-to-one rank-maximal assignment and the outcomes are unchanged.

## Amendment (2026-12-30): which cash account Reconcile holdings owns (S3003, BL-3003)
"An institution's cash account" (the amendment of 2026-12-15) is an Assets account holding only money that the user marked as cash for investments (`cash-position` on its `open`, ADR-0026's amendment of the same day), no longer any money account of an institution that holds securities with no bank id and no `account-type` checking or savings. Owner: "Only if you mark it as cash for investments (recommended): everyday money never shows up among your holdings by mistake, but you'd have to mark real brokerage cash accounts once". A cash account that is not marked stays with Accounts' Reconcile.

**The same day, fix round 2** (ADR-0026's second amendment of 2026-12-30): the cash Reconcile holdings compares is, per account of the institution, the commodities that account's `cash-position` names, in an account that holds securities too; money not named there is not compared, and is named to the user but for accounts typed checking or savings.
