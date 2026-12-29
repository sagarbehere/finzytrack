# Platform and shell: the accepted mock-up

`mockup.html` is mock-up 2 of the Platform and shell design (`design/specs/platform-shell.md`), the version the owner reviewed with draft 2 and answered on 2026-12-26 (all seven questions as recommended; quoted in the design's §0). Copied into the repo byte for byte by S1036, so the agents that build these screens can open it (IMP-0122, IMP-0127). Invented data only (the workspace "Household", the address `money.example.net`, example paths such as `~/books/household`); checked at the commit (the S1036 journal). One self-contained HTML page, no script and no outside file: open it in a browser.

**Where a board and the design text differ, the text wins** (PROCESS.md §3, the board check). The differences left:
- **Board 7's "Your window settings were reset."** belongs to the fallback only (the window loading from the sidecar with a stable port, if the origin spike fails). With the picked origin (Tauri's protocol) the page's settings never reset, so the line is not built.
- **Board 3's note "What survives"** and **board 4's subtitle** speak of "the recommended way to load it" and the app's own page: that way is now the decision (ADR-0040 amendment of 2026-12-26).
- **Board 8** is drawn "for the recommended answer" (a session cookie): that answer was picked.
- **Board 11** says "Proposed cut": the startup gate is cut (ADR-0019 amendment of 2026-12-26), so nothing is built for it.
- **Board 5 and board 7's notes** about "a frozen page found by itself" describe the option not picked: no automatic reload and no "was reloaded" notice (Q5 A).

| Board | What it shows | Slice |
|---|---|---|
| 1 | Starting: the window opens at once; "Starting Finzytrack…", then "Still starting…" with Copy diagnostics and Quit | SH1b-2 (BL-1112) |
| 2 | Finzytrack cannot start: a start refusal in the window (a folder of another user account), Try again, Show in Finder, Copy diagnostics, Quit; "still closing from last time" | SH1b-2 (BL-1112) |
| 3 | The background service restarts: the cause on the card, "A save was running…", what survives, one bell entry | SH3 (BL-1114) |
| 4 | The background service stopped: a next step per cause, Restart, Copy diagnostics, Report a problem…, Quit | SH3 (BL-1114), SH5 (BL-1117) |
| 5 | This window could not load its page: Reload window, Copy diagnostics, Quit; Reload window in the menu | SH3w (BL-1115) |
| 6 | Closing: "Finzytrack is closing.", no Quit now | SH2 (BL-1113) |
| 7 | Notices the shell adds to the band: "already running with another data folder"; the settings-reset line (fallback only) | SH4 (BL-1116), SH1b-1 (BL-1111) |
| 8 | Signing in to Finzytrack on a server, in a browser: the token field with Show/Hide, "Remember on this browser", its states (signing in, wrong token, token changed, no answer, plain HTTP) and the phone width | HL2 (BL-1119) |
| 9 | A workspace that cannot open: the built card with Forget (L-Workspaces) and Copy diagnostics | BT1 (BL-1122); Forget is L-Workspaces WS6 |
| 10 | Finzytrack on a server for AI apps: the command line's words (`--headless`, `status`, `agents`, a stop during a save) | HL1 (BL-1118) |
| 11 | Not drawn: v0.3's startup gate, cut | none |
