# Investments: the accepted mock-up

`mockup.html` is mock-up v10 of the Investments design (`design/specs/verticals/I-investments.md`), the version the owner read on 2026-12-14: "I reviewed the Investments mock-up v10. They look good now." Copied into the repo by S0339 (2026-12-15) with the design, so the agents that build these screens can open it (IMP-0122, IMP-0127). Invented data only (institutions "Harbor", "Juniper", "Teak Investing", "Saffron", "Lotus Mutual Fund", "Cedar Mutual Fund", "Kaveri", "Mango Securities"; the AI app "Tallyfox"); checked by eye at the commit (the S0339 journal). One self-contained HTML page, no script and no outside file: open it in a browser. Its `<title>` still says "version 8"; its heading and content are v10.

**Where a board and the design text differ, the text wins** (PROCESS.md §3, the board check). The boards were drawn before drafts 13-16 of the design, so these differences are known and the build follows the text:
- **A save's summary**: the boards show one sentence of numbers above the button; the text asks for labelled counts, one per line, with details behind "Show them" (conventions §6; I-investments [V10-1]).
- **Keys**: the boards show ⌥S for Set institution… and ⌥E for a holding's details and for Edit details; the text has ⌥W for Set institution… and no ⌥E on Investments (Enter opens the details panel; Edit details is reached by Tab) (I-investments [JR2-Q4], [R15-Q3]).
- **Statement state**: the boards say "Agrees with the statement of 2026-11-30" and "Never checked"; the text uses Accounts' marker words (✕ Check fails, ◐ Reconciling, ✓ Reconciled through <date>, ○), with "agrees with the statement of <date>" only for a check written from a statement (I-investments [JR2-Q1]).
- **Labels**: "How sales pick lots" / "Sales pick lots" reads **"Booking method"** with the help "how sales pick lots" ([JR2-Q3]); "Institution" as a field or column reads **"Held at"** ([JR2-J30]); "Interest goes to" on Accounts reads "Interest income account" ([JR2-J22]).
- **Record…**: every form also has **Payee** ([JR2-J11]); "What happened?" also lists **"I moved money in or out"** ([JR2-J32]).
- **Reconcile holdings, Manual tab**: shows your ledger's units and cash beside each field ([JR2-Q2]).
- **The toast's success icon** is the text colour, not green ([JR2-J31]).

| Board | What it shows |
|---|---|
| 1 | Investments: your holdings, by institution (one account per holding under each broker); the first-time card "Where are your accounts held?" |
| 2 | The same page, with accounts organised another way (a tree by kind); Set institution… |
| 3 | Group by Kind |
| 4 | Bring in holdings: a CAS, with every transaction (and Show them: the bank lines it pairs) |
| 5 | Bring in holdings: a new broker, positions only ("Keep <institution>'s accounts as") |
| 6 | Record: I bought (and a new I Bond; a new institution) |
| 7 | Record: I sold · I redeemed an I Bond |
| 8 | Record: a dividend · interest · a reinvested dividend |
| 9 | Record: a deposit matured · renewed · opened (Show ledger text drawn open) |
| 10 | Record: a split, bonus units or a merger · a move to another institution |
| 11 | Reconcile holdings: Harbor's statement, read by an AI (From AI, Manual) |
| 12 | Reconcile holdings: a CAS for two fund houses |
| 13 | Reconcile holdings: the positions (units and cash; values for information, with the Total row) |
| 14 | Reconcile holdings: one holding that differs, then Reconcile |
| 15 | An AI's work, in Activity ("opens a new account") |
| 16 | A holding's details, and changing them (Correct cost…, Bought on) |
| 17 | What needs you (Needs you, Link…) |
| 18 | Prices, and where they are kept (Edit details, price history, I Bond rates) |
| 19 | Update prices, the first time (the consent question) |
| 20 | Keys, and on a phone |
| 21 | Bring in holdings: a fund's lines, year by year (Show lines, Read as…) |
| 22 | Bring in holdings: a demat statement (NSDL or CDSL) |
| 23 | Find by fund name |
| 24 | Add history from a CAS (a fund brought in as positions only) |
