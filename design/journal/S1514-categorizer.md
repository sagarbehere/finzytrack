# S1514: the categorizer as its own package (A-import I9a, part 1)

## Brief
- Policy question (PROCESS.md §3.1):
  1. **Which setup needs it?** Every import and every uncategorised posting: a line has one side the statement gives and one side only the user knows. A policy cannot forbid it; the owner asked for all three kinds of suggestion (Q4, 2026-12-09: "Both: rules, last time, then classifier (Cleanest)"; D8, 2026-12-27: I9a whole before U3). The slice reports no write outcome: a suggestion is an answer a caller puts in a draft, never a save.
  2. **Two or more fix rounds before?** No earlier categorizer journal. The nearest family, Import's matcher (S1510), had seven, most of them on inferences ("the same line", "already in your ledger"); the owner's rule there, "Show, don't pair", is taken here as: say the evidence, never a conclusion.
  3. **What a rule here could infer that the data does not state, and what it acts on instead** (IMP-0148):

     | # | The inference | What is acted on |
     |---|---|---|
     | N1 | Two different payee texts are one merchant (v0.3 dropped words with digits, `com`, `aplpay`, punctuation) | The payee as written; only letter case and runs of white space are ignored. `SHOP 0142` and `SHOP 0187` are two payees. No likeness, no cleaning |
     | N2 | A line with no payee is from the merchant its narration names | No payee: "last time" does not answer |
     | N3 | Which posting of a past transaction is "the category" (v0.3: its first Income or Expenses posting) | Only transactions with exactly two postings, both written by the user, in one commodity with no cost or price, of opposite signs: the other side is then the only other posting. Everything else teaches nothing |
     | N4 | A refund goes where the purchase went | Money in and money out are remembered apart; the other direction does not answer (L4-08). ADR-0027's refund default is the caller's draft rule, not a suggestion of this package |
     | N5 | A transfer's other side is the same for each of your accounts | A past transaction between two Assets or Liabilities accounts teaches only lines on the same account of yours; one with an income, expense or equity side teaches the payee on any account |
     | N6 | The most recent, or the most frequent, choice is the one wanted (ADR-0027 rejects "last account wins") | One account every time: the slot is filled, with how many times. More than one: ranked choices offered, nothing filled, and no later tier asked |
     | N7 | Which account is "uncategorised" (v0.3: `Expenses:Unknown` built in) | Only the account the caller passes from Settings; none set, none assumed (INV-15, J-D5). It is never learned from and never suggested |
     | N8 | Which posting to fill when a transaction has several candidates | Exactly one posting is empty or on the uncategorised account; none or several is answered as such, untouched (R2-D24 (a); v0.3 the same) |
     | N9 | An account is usable because history or a rule names it | Declared, open on the line's date and taking its currency, by its `open` and `close`; and not the line's own account |
     | N10 | The classifier (part 2) is an inference by nature | Kept by the owner's Q4 answer, last in the order, always labelled with its confidence, only for lines the first two tiers leave without an answer. Whether an unsure guess may fill a slot is part 2's question (below) |

     No inference outside the owner's quoted answers is kept, so part 1 has no owner question.
- Goal: `app.categorizer`, one package both Import (I9) and Transactions (TS35) call: which posting to fill, the tiers in their fixed order, "last time" from the ledger's mirror, tier 1 behind the `CategoryRules` port with its empty adapter.
- **Split** (the row is 5-6 d; a slice is at most about two): part 1 is this slice. Part 2 (BL-1560): the classifier (scikit-learn, its training text with payee-less entries, L4.M2, direction and amount features), trained on a worker single-flight per workspace and ledger version (B-J6), the `state_registry` entry that holds it and the "last time" map (L4-13), and `/health` answering meanwhile. The cut is there because part 1 is pure over one mirror read and needs no dependency, thread or state; part 2 is all three. Both land before U3 (D8).
- Vertical design: `design/specs/verticals/A-import.md` on `lane/import`: B.7 I9a; B.2 Categorization and Tier 1; B-J4, B-J6, J-D3, J-D5, J-D9, Q4; A-transactions "Suggest categories" (Δ17, R2-D24), B.2.2 `transactions.suggest_categories`; L-assistant §A.3.1 Categories, CR3a.
- Implements: ADR-0027 (tiers; amendment of 2026-12-19: rules in order, the first match wins).
- Capabilities: CAP-IMP-AUTOCAT (part).
- Invariants touched: INV-15 (no account invented), INV-12 (layers), INV-10 (nothing held in part 1), INV-06 (amounts stay Decimal; only their sign is read).
- Kind and weight: product code, Light (no money computed, no ledger write).
- Write path: none.
- Dependencies added: none (scikit-learn 1.9.1 comes with part 2).
- Caps (one per input): no input enters the app here. The callers bring theirs: Import's session (64 MiB), Transactions' page, CR1's rules (500 rules of 500 characters). An offer lists at most 5 accounts and states how many there are.
- Boards: none (nothing visible).
- Acceptance tests: `backend/tests/categorizer/`: L4-01 and L4-08 at the package, N1-N9 each with its must-not-pass, the tiers' order, v0.3's one-target rule characterised, the mirror read, linear cost; the layer and purity contracts.
- Expected doc impact: ARCHITECTURE §2.2, §2.4 (the package and its layer), shared-layer's layer line, the capability row, the backlog; "As built" text for A-import below. No user docs (nothing visible).
- Neighbours: (1) ways in: Import I9 and Transactions TS35, later. (2) Shared: the mirror's read connection, one per call, on the caller's worker thread. (3) Silent: a mirror that cannot be read is `MirrorUnavailable`, never "no suggestion".
- Open questions: none for part 1. For part 2, before its code: **below what confidence does the classifier leave the slot open?** The capability row says "confidence floor"; no owner answer gives one.
