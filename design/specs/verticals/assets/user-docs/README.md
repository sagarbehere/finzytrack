# User docs: the accepted mock-up of the site structure

`mockup.html` is mock-up 2 of the user-docs site structure (`design/specs/user-docs.md`), the version the owner reviewed with draft 2 and answered on 2026-12-26 ("As recommended for all, except I'm thinking of not having any What's New page…"; quoted in the design's §2). Copied into the repo byte for byte by S1036, so the agents that build the docs site's skeleton and pages can open it (IMP-0122). Invented content only; checked at the commit (the S1036 journal). One self-contained HTML page with one inline script (the board switcher, the sidebar list and the Mac / Windows · Linux key switch), no outside file: open it in a browser.

**Where a board and the design text differ, the text wins** (PROCESS.md §3, the board check). The differences left:
- **"What's new"**: board 2's sidebar (the list under Start here, and the script's sidebar data that boards 3-6 draw) still has a "What's new" page, and the notes of boards 2 and 4 send history and "where each thing went" to it. The owner dropped the page: release notes are on GitHub, and where Register, the Query page and the setup wizard went is on "Moving from an older version" (the design's §2 Q5, §5.1). Build Start here without it.
- **Slices**: the boards name no slice; the design's §5 and §12 do.

| Board | What it shows |
|---|---|
| 1 | The home page: three lines, three doors (New to Finzytrack, Moving from an older version, AI in Finzytrack), common tasks, "Docs for 0.2", the key switch |
| 2 | The whole sidebar, every group open (the site opens Start here and Everyday tasks only) |
| 3 | A task page: "Reconcile an account" |
| 4 | A reference page: the app page "Activity" (behaviour only; the Key column generated) |
| 5 | A concept page: "Balance checks, Pad and reconciling" |
| 6 | The keyboard page, written from the app's own list of keys |
