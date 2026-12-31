# Phase S exit: the shared layer (2026-12-18)

The exit record of Phase S (roadmap §1, §3.2; ADR-0072, ADR-0073; `design/specs/shared-layer.md` §8). Phase S ran from 2026-12-03 (S0215, the re-plan's records) to 2026-12-18. Its nine slices S1-S9 all landed (S0216 to S0281 and the S-U2 slices; table in roadmap §1's history). From 2026-12-12 `next` also carried Transactions' foundations, S-K's keys and design passes beside Phase S's tail, and the lanes `lane/import` and `lane/accounts` ran beside it. Recorded by S1017.

## Decision

- Owner, 2026-12-18, in session, "Yes to all", answering "Do you pick A for TS6, B for the pause, and my recommendation on each of OQ-1 to OQ-6?". OQ-3 A as put: "Close Phase S at the next slice; move the 18 rows to Platform or their lane, each with a citation; rewrite the roadmap's current state; run the re-projection and the full manual CI run." (`G2-broad-review.md`).
- `FT_MILESTONE_EXIT=S python3 scripts/check_invariants.py`: **failed on the base 7423ad35** with 18 rows due by `S` (BL-0401, BL-0517, BL-0518, BL-0519, BL-0526, BL-0529, BL-0530, BL-0550, BL-0551, BL-0553, BL-0554, BL-1005, BL-1006, BL-1007, BL-1008, BL-1011, BL-1014, BL-1015); **passes at S1017's commits** after each row moved (below). No invariant is pending by `S`.
- Exit commit: S1017's landing commit (every later commit of this record is records only).

## The rows moved (each cites the owner's words on its row; `check_deferrals.py` checks the citation)

| Row | To | Why there |
|---|---|---|
| BL-0401 | L-A | its consumers: TS5 (the engine's `entries`) and Transactions' edits and deletes |
| BL-1007, BL-1011 | L-A | `lane/import`'s merge |
| BL-0518, BL-0526, BL-0529, BL-0550, BL-1006, BL-1008 | L-Settings | S-K's K3a and K3b (Settings → AI apps) |
| BL-0519 | Platform | headless mode |
| BL-0551, BL-0553, BL-0554, BL-1015 | Platform | security and edge hardening tied to no lane |
| BL-0530 | Platform | a downgrade case tied to no lane |
| BL-0517, BL-1005, BL-1014 | Platform | flakes, batched with next's flakes (IMP-0120) |

Capability rows on `S` (roadmap §3.2: the phase's release-blocking rows built or moved): CAP-DATA-UNDO is built; CAP-MCP-KEYS and CAP-MCP-UNDO-RECENT moved to L-Settings (K3a, K3b), CAP-ACT-SHOW-IN to L-A (⌥H and the menu item on the Transactions page), CAP-ACT-PAGE to Platform (what remains is its user doc; its note said "What remains: Undo (U2-10)", stale since S0280). The user doc had no row: BL-1061 (the docs-structure pass and the Activity, review, Undo and AI apps docs slice of IMP-0122).

## Roadmap §3.2's exit gates

| Gate | State at the exit |
|---|---|
| Every slice met the definition of done | Per each slice's journal and verifier record (S0215 on) |
| Release-blocking capability rows built or moved | Above |
| Generated artifacts current | `check_generated.py` green at S1017's commits |
| T1 and the full acceptance suite green in Chromium and WebKit; a green full manual CI run (`ci.yml` and `nightly.yml`, the packaged three-OS build included) with the `milestone_exit: S` input, the deep write-path profiles included (R-11) | **Not as recorded** (corrected 2026-12-31 by S1071, the broad review of 2026-12-30, BR-4): the one milestone-exit CI run (2026-12-18, `next` at `b9a10d74` (run-next-ci, dispatched from main), `gh run view 50375890308`) ran T1 and T2, green, without the deep write-path profiles, which no CI job has run since 2026-11-28. Both passed at `bf6fd30d` in a reviewer's probe on 2026-12-30 (`FT_PRODUCERS_PROPERTY=deep`, 6 tests; `FT_WRITE_MODEL=long`, 20 tests); they join `ci.yml` with BL-1024 |
| Area review by a fresh reviewer | The broad review of 2026-12-18 (`G2-broad-review.md`), five fresh reviewers in parallel |
| UX red team on every vertical with UI | **Not run** for S-U1 and S-U2 in Phase S (no journal records one). Open for the owner: run it now on Activity, review and Undo, or with the first lane exit that shows them again |
| Reflection with `IMPROVEMENTS.md` entries | The broad review's process findings became IMP-0134 to IMP-0138 (S1017). The measured reflection (cost against reward) waits for the retro tally, BL-1025 (OQ-4 B) |
| Journal entry with owner time and process metrics | This record. Owner time was not measured in Phase S; landings below |
| Architecture explainer refreshed | **Pending: the orchestrator** (link in `design/README.md`) |
| macOS green (ADR-0061): the T0 full gate at the exit commit, and the acceptance suite locally through the harness | The full gate runs on S1017's landing push (unmarked). The local acceptance run: **pending, the owner's** |
| Pace gate (ADR-0046 amendment of 2026-11-28) | Below; the owner's choice (continue, adjust, stop) is open |

## Pace gate: the data and a first-order projection

- **Landings on `next`, 2026-12-03 to 2026-12-18:** 128 slices landed (counted from the "lands" commit subjects: 82 in S02xx, 29 in S03xx, 17 in S10xx), 3 to 13 a day, about 8 on average. They include Phase S's nine planned slices (cut into parts), Transactions' foundations, S-K's keys, flake and gate fixes and the design passes. The lanes' landings since S1000 are on their branches only.
- **Against the estimate:** shared-layer §8 planned S1-S9 at 24.5-37 agent days (the sum of its rows); several were cut into parts as they ran (roadmap §1's history). Agent days per slice were not collected in Phase S, so the comparison in agent days needs the retro tally (BL-1025), which reads the journals' build and fix minutes.
- **What is designed and not yet built**, from the designs' own sums (before deducting what has landed): Transactions 52.25-70.5, Import 51-69, Accounts and Reconciliation 85.25-103, B-core 43.25-59.5, B-boards about 28.5-36.5, Investments 87-104 agent days: about 347-443; plus the broad review's follow-up, about 50 (42-61). Not yet designed: the Assistant, Settings, Workspaces and Platform's remaining work.
- **The projection to v0.4.0 in calendar time is not redone here:** it needs agent days per calendar day across the lanes, which only the retro tally can give. Recommended: re-project at the first weekly lane merge after BL-1025 lands, and the owner chooses then. Until then the plan is the pause option B (`G2-broad-review.md`).
