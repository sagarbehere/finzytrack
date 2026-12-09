# S0277: the Import vertical's design draft (lane A)

## Brief
- Goal: step 1 of the owner's per-vertical routine (2026-12-09; quoted in the design's "Reviews and process"): the Import vertical's functionality, UX, v0.3 screenshots and inventory, improvement candidates, implementation approach, a rendered mock-up, and the discussion points the orchestrator takes to the owner before the persona reviews.
- Vertical design: `design/specs/verticals/A-import.md` (new), with `A-import-v03-inventory.md` and `assets/A-import/` (the mock-up and twelve v0.3 screenshots).
- Implements: PROCESS.md §3 "Vertical design review" (IMP-0102), ADR-0071, ADR-0072 decision 4, ADR-0073 decision 5; describes ADR-0027, ADR-0026, ADR-0028 without deciding anything they do not.
- Capabilities: the CAP-IMP-* rows listed in the design's header (no status changes).
- Invariants touched: none changed; the design relies on INV-13, INV-14, INV-15, INV-16, INV-23, INV-33.
- Kind: docs only (no product code); the review row "Docs only" (PROCESS.md §3); the vertical design review replaces a verifier round.
- Risk class / lane: Low / light.
- Acceptance tests: none (docs); the gates from the committed head.
- Expected doc impact: the design file, its inventory and assets; one pointer in roadmap §1 (Lane A).
- Neighbours: none (no mechanism added).
- Open questions: the nine discussion points at the end of the design (Q1-Q9), for the orchestrator to bring to the owner; none goes to the inbox (the owner is in session).

## Decisions
- v0.3 screenshots were taken, not described from code: the oracle launcher (`scripts/oracle/launch_legacy.py` with `harness.generate_demo`, `seed_template` and `copies.stage_root`) ran the legacy worktree's code on a fresh copy of the synthetic demo ledger in the session scratchpad, port 18977, offline, with an invented eight-line CSV, an invented OFX file and an invented rule file added to the copy's config; Playwright (the frontend's dev dependency) took the screenshots; the app was stopped by closing its stdin. Nothing was written in the legacy worktree; the owner's data folder and port 8001 were not touched. (agent, 2026-12-09)
- Two inventory claims were corrected against the code before writing: v0.3's Register drops tags and links (the router never passes them on, V 9.6), and the register dialog's focus was not checked, so no claim is made about it. (agent)
- The OFX library pinned in ARCHITECTURE §10, `ofxtools` 1.0.1, is `GPL-3.0-only` by its wheel's metadata, which the sidecar's licence allowlist does not list; the design recommends a small stdlib reader (risk IR7) instead of the allowlist change. (agent)
- The design's add-by-hand key is ⌥B, since ⌥A is the grid's "add a posting" and ⌥N in import mode is "next needing review" (A-transactions). (agent)
- Board 2b (owner's discussion, 2026-12-09, quoted in the design's Reviews): each file is a row of v0.3's four choices (Format, Rule, Account, Currency), pre-filled with where each came from, "Choose…" when not detected, and one status sentence at normal size; IC1 and IC2 reworded to "pre-filled and always visible; manual selection is the fallback". No other decision changed. (orchestrator's proposal, drawn by the agent)
- Three details the proposal left open, filled in on board 2b for the owner and the persona reviews to check: (1) a dropdown change re-reads at once, but asks first when edited lines would read differently, so IC11's "asks first" still holds; (2) the banner lists only problems in the files (a file not read, a line not read, a statement that does not add up), each cleared by fixing it or by one explicit "Leave it out"; empty categories keep Register's own refusal (Q2 A) and an undecided possible duplicate stays a review warning (Q3 A), so no Q answer moves; (3) the Rule dropdown reads "Not needed for OFX" and is skipped by Tab. (agent)
- The mock-up now scrolls sideways at narrow widths (boards 1-7 are desktop layouts and were clipped at 400 px); board 2b itself reflows to one column. Checked by a headless render with the network blocked, at 1440 and 400 px. (agent)
- A file's details (board 3) stay closed when the file is green and open by themselves under its row, problem first, when a line cannot be read or the statement check is off (owner, 2026-12-09: "Open by itself on a problem (Recommended)"); board 2b state (d) and board 3 redrawn to match. (owner)

## Hand-off
- Checks that accept, tag or refuse: none (docs only).
- Self-mutation: not applicable.
- Population: the inventory is by behaviour, read from `frontend/src/views/ImportView.vue`, `components/import/*.vue`, the import composables, `components/settings/RulesTab.vue`, `components/common/TransactionStatusIndicator.vue`, `backend/app/api/routers/importer/transaction.py`, `services/duplicate_detector.py`, `core/ledger_manager.py`, the rule schemas and templates: 116 items in sections 1-10 and five notes from the run.
