# Transactions: the accepted mock-up

A copy of the claude.ai artifact https://claude.ai/artifact/FfacXVjYGpTHWnptRi85Ei, version 13, the mock-up the owner approved on 2026-12-03 ("Yes, you have my go-ahead on the table design."). It is also the visual language's reference for the transaction grid (`design/specs/visual-language.md`). Copied into the repo by S0336 (2026-12-14) so the agents that build these screens can open it (owner, 2026-12-14: "make sure that the UI implementing agents can see the mock ups"; IMP-0122, IMP-0127). Demo data only.

**Where a board and the design text differ, the text wins.** `design/specs/verticals/A-transactions.md` lists the boards that are out of date since the approval ("The mock-up: boards out of date") and marks every later change in place ([Δn], [R2-…], [J-…]).

Each board is one self-contained HTML page: open it in a browser (1440 px wide). The artifact's runtime script `support.js` is not copied; the boards are static and render without it. Fonts come from Google Fonts when online, else the system font. `canvas.json` is the artifact's canvas: board positions, titles and the notes beside each board, which list the v0.3 inventory items (`A-transactions-v03-inventory.md`) each board covers.

| Board | File | What it shows |
|---|---|---|
| 1 | `Main.dc.html` | Browse, comfortable |
| 2 | `Compact.dc.html` | Compact, column menu, sorting |
| 3 | `Editing.dc.html` | Editing a cell, posting editor, new transaction |
| 4 | `Bulk.dc.html` | Bulk edit and the draft |
| 5 | `Saving.dc.html` | Saving: direct save, or review when needed |
| 6 | `Account.dc.html` | One account: running balance and assertions |
| 7 | `Details.dc.html` | Docked details panel, documents |
| 8 | `Import.dc.html` | Import review mode |
| 9 | `States.dc.html` | States and the key map |
| 10 | `Gridlines.dc.html` | Gridlines: four variants (with #, Narration and Currency columns); the owner picked variant B |
