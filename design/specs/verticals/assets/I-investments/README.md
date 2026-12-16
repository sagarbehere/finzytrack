# Investments: the accepted mock-up

`mockup.html` is mock-up v11 of the Investments design (`design/specs/verticals/I-investments.md`), the version the owner accepted on 2026-12-16: "It's fine. No more changes suggested". v11 redrew every board of v10 (which the owner read on 2026-12-14: "They look good now") to the design as committed (draft 16): a save's summary as labelled counts, one per line (conventions §6), "Updating…" in a live preview, the keys of conventions §5 (⌥W for Set institution…, no ⌥E), Accounts' statement-state words, the labels "Held at", "Booking method" and "Interest income account", Payee on every Record form and "I moved money in or out", the Manual tab's ledger figures, and toasts in the plan's count words. Copied into the repo by S1003 (2026-12-16), so the agents that build these screens can open it (IMP-0122, IMP-0127). Invented data only (institutions "Harbor", "Juniper", "Teak Investing", "Saffron", "Lotus Mutual Fund", "Cedar Mutual Fund", "Kaveri", "Mango Securities"; the AI app "Tallyfox"); checked at the commit (the S1003 journal). One self-contained HTML page, no script and no outside file: open it in a browser.

**Where a board and the design text differ, the text wins** (PROCESS.md §3, the board check). The differences left:
- **Toast and Activity wording outside Bring in and Add history**: the boards write every toast in the plan's count words with "·" between counts ("Corrected the cost and date of 140.221 FXAIX · 1 sale's gain changed"; "Reconciled Harbor's holdings through 2026-11-30: 1 transaction added · 4 balance checks written"; "Updated prices: 12 prices added · 2 prices changed · 230 month-end prices added"); the text still has some of these with a full stop or a comma, and "Updated 14 prices" for the Prices run. The counts are the same; build the text's words until the design changes them.
- **Statement prices in a save**: board 4's toast says "4 prices kept" and board 12's summary "Keeps 5 prices from your statement"; the text says "4 prices added" (the save writes them to the price file; "kept" means a price left unwritten, as on the Prices tab, conventions §6).
- **The Prices tab's last-run result**: the board draws it as one line per outcome (Updated, Kept, Skipped); the text gives the same content as a sentence (§3).
- **Not drawn**: the booking dialog (reached from the details panel's Booking method pencil) and Accounts' side of the shared rules (its Edit's "Held at", its ⌥B refusal). The text describes them.
- **Example data**: some boards use other examples than the text (board 24 adds the history of Cedar Balanced Advantage Fund, the text's §6c that of Lotus Flexi Cap Fund). The rules are the same.

| Board | What it shows |
|---|---|
| 1 | Investments: your holdings, by institution (one account per holding under each broker); the first-time card "Where are your accounts held?" |
| 2 | The same page, with accounts organised another way (a tree by kind); Set institution… |
| 3 | Group by Kind |
| 4 | Bring in holdings: a CAS, with every transaction (and Show them: the bank transactions it pairs) |
| 5 | Bring in holdings: a new broker, positions only ("Keep <institution>'s accounts as") |
| 6 | Record: I bought (and a new I Bond; a new institution; I moved money in or out; "Updating…") |
| 7 | Record: I sold · I redeemed an I Bond |
| 8 | Record: a dividend · interest · a reinvested dividend |
| 9 | Record: a deposit matured · renewed · opened (Show ledger text drawn open) |
| 10 | Record: a split, bonus units or a merger · a move to another institution |
| 11 | Reconcile holdings: Harbor's statement, read by an AI (From AI, Manual with your ledger's figures) |
| 12 | Reconcile holdings: a CAS for two fund houses |
| 13 | Reconcile holdings: the positions (units and cash; values for information, with the Total row) |
| 14 | Reconcile holdings: one holding that differs, then Reconcile |
| 15 | An AI's work, in Activity ("opens a new account") |
| 16 | A holding's details, and changing them (Correct cost…, Bought on, Booking method) |
| 17 | What needs you (Needs you, Link…) |
| 18 | Prices, and where they are kept (Edit details, price history, I Bond rates) |
| 19 | Update prices, the first time (the consent question) |
| 20 | Keys, and on a phone |
| 21 | Bring in holdings: a fund's lines, year by year (Show lines, Read as…) |
| 22 | Bring in holdings: a demat statement (NSDL or CDSL) |
| 23 | Find by fund name |
| 24 | Add history from a CAS (a fund brought in as positions only; "Updating…") |
