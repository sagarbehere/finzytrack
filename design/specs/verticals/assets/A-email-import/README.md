# Email import (A-email-import): the accepted mock-up

`mockup.html` is mock-up v3 of the email import design (`design/specs/verticals/A-email-import.md`: the Import page's Email tab, the emails that could not be read, Fix rule, Read with AI, a rule's settings, All accounts in one Fetch, and the routine after an import), drawn with draft 4 and accepted by the owner on 2026-12-17: "Done, accept it". Copied into the repo by S1502 (2026-12-17), so the agents that build these screens can open it (IMP-0122, IMP-0127). Invented data only (Kaveri Bank, `kaveribank.example`, `imap.mailhost.example`; today is 2026-12-15), every explanation in yellow margin notes outside the drawn UI. One self-contained HTML page, no script and no outside file: open it in a browser. The page is the accepted file byte for byte except twelve `<!-- privacy-scan: allow account-number … -->` comments at the ends of lines whose invented dates, times and payment references the privacy scan reads as account numbers (as on `assets/A-accounts/mockup.html`).

**Where a board and the design text differ, the text wins** (PROCESS.md §3, the board check). The design changed after mock-up v3 was drawn (the technical review, the owner's Q15-Q19 and the joint read with A-import and A-accounts); build the text:
- **Boards 3 and 5 (the row's words):** "Put back" is **Keep ⌥K** and "Add by hand" is **New transaction ⌥N**, in the ⋯ menu, the "Left out" line and the USD row (owner, Q18: "Keep / New transaction (Recommended)").
- **Board 3 (a v0.3 type with no sign):** the row "Type 'UPI debit' does not say if its money goes in or out." carries two buttons, **Money in** · **Money out**, not drawn on any board (Flow 2 step 1; technical review T15).
- **Every board:** emails that could not be read never disable Save (Flow 2 step 4); "Already in your ledger" rows are set aside and brought in with Keep ⌥K (Flow 1 step 4); the AI line uses the conventions' words, "The AI Assistant sends each email's subject and text to its AI service to read it." (conventions §1).

| Board | What it shows |
|---|---|
| 1 | The Email tab before a fetch: v0.3's controls in one row (Account, From, To, Currency, Read with, Test connection, Settings…, Fetch), the Account list with "All accounts with an email rule" first, a rule that cannot be used, the Save bar with Save disabled; other states (no email rule yet, password needed on this computer, no AI provider) |
| 2 | Fetching: the source card with one progress bar, "Fetching 7 of 13 emails", and Stop; the collapsed Email card with Change… |
| 3 | After the fetch: the source card as one summary line with ▸ and its counts, the emails that could not be read as rows (date, sender, whole subject, why) with Show email, Fix rule…, Read with AI and ⋯, Ignore emails like this…, the import's table with "Already in your ledger" and "Possible duplicate"; other states, the daily case among them |
| 4 | Fix rule, with the email as the test case: the rule text, the email numbered by line with the failing line marked, the live result, the fetch's other emails re-run, Suggest a fix with the AI Assistant |
| 5 | Read with AI from a row: the shared-text line, the transaction read by the AI Assistant in Needs review, the suggested rule fix |
| 6 | A rule's settings and Test connection: the mail connection, the password kept on this computer and shared by sign-in, Only emails that mention, Read with by default, Edit rule text… |
| 7 | All accounts with an email rule in one Fetch: one source card per account, one table, one Save |
| 8 | The routine: import daily, check the balance about monthly on Accounts, Reconcile only on a mismatch (Accounts' screens) |
