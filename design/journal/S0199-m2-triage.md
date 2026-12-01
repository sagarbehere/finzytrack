# S0199: M2 triage (moves, splits, one close, the post-triage plan)

## Brief
- Goal: carry out the read-only triage of M2's open rows (orchestrator's scratchpad `m2-triage.md`, taken on `next` at ce85f5fe) in the design docs: the moves by rule (PROCESS.md §5, IMP-0070), the splits, the owner's two answers of 2026-12-01, a row for the LAN guard, the failure-mode rows and ADR texts that batch 5's preparation found stale, and roadmap §1's plan for the rest of M2. No product code.
- Implements: PROCESS.md §5 (milestone moves by rule), ADR-0017 and ADR-0063 (CAP-WS-MULTI-ROOT), ADR-0040 (headless LAN mode), ADR-0037 and ADR-0039 (dated amendments), spec `design/specs/failure-modes.md`.
- Capabilities: CAP-WS-MULTI-ROOT (narrowed), CAP-WS-MULTI-ROOT-COPY (new, M3), CAP-DESK-HEADLESS (gains its backlog row).
- Invariants touched: none changed. INV-19 (docs agree). INV-31's enforcement line is read, not edited (D9).
- Kind: docs only (backlog, capabilities, roadmap, failure modes, two ADR amendments, the intent table's `[ledger_writers]` key and its generated view), plus one test-marker edit: L1-04's fixme `due` moves to M3 with its row. Review row "Docs only": the verifier checks facts and doc consistency; one round.
- Risk class / lane: Low / light. The bytes it protects: none (no mechanism).
- Acceptance tests: none new (no behaviour). The gates that read these files: the deferral check (every move), `check_invariants.py` (fixme `due` = row milestone), `check_capabilities.py` with the intent table's `[ledger_writers]` test, `check_generated.py`, `check_failure_modes.py`, the meta-tests.
- Expected doc impact: as Kind; no user docs.
- Open questions: none for the inbox. The owner answered the two triage questions this session (below).

## Owner decisions quoted
- 2026-12-01, in session: "Yes, run that triage of M2".
- BL-0236, 2026-12-01, in session: "Close, better message (Recommended)". The option as put: close without code, keep the engine-death path, word the open's `ENGINE_STOPPED` to say Beancount itself cannot read an expression in the ledger, report it upstream.
- CAP-WS-MULTI-ROOT, 2026-12-01, in session: "Narrow in M2 (Recommended)". The option as put: M2 keeps the external-reference (read-only) variant; the copy part moves with BL-0312 to M3.
- BL-0097, 2026-11-30, in session (recorded now; it binds batch 4): "Say what was lost (Recommended)". No drafts are kept, only a flag holding no edit content; after a crash or a reload the notice says unsaved edits were lost.

## Counts (population: the M2 exit run)
Inventory: `FT_MILESTONE_EXIT=M2 python3 scripts/check_invariants.py`. The triage read 91 rows at ce85f5fe. At this slice's base (7a45f5e1) the count is again 91: S0198 closed L8.M-15 and L9-13 and filed BL-0353 and BL-0354.

| Triage decision | Rows | Outcome here |
|---|---|---|
| KEEP-BATCH | 30 (2 since done in S0198) | stay; planned in batches 3-7 and tooling |
| KEEP-OTHER | 49 | stay; planned in slices 4-19 |
| MOVE | 10 | 9 moved; BL-0107 kept in M2 (D1) |
| OWNER | 1 (BL-0236) | closed without code on the owner's words |
| ALREADY-DONE? | 1 (I6) | stays open; one line on its row (D8) |
| New since the triage | BL-0353, BL-0354 | stay; slices 15 and 14 |

Open M2 rows in the exit run: **91 before, 82 after** (91 − 9 moved − 1 closed + 1 new, BL-0359). Every one of the 82 is named in roadmap §1's plan (checked by a script over the exit run's list). The exit run still fails, as expected: 82 rows, 8 pending invariants, 3 fixme tests (L1-04's left M2).

## Moves (PROCESS.md §5, IMP-0070)
Each consumer was checked `open` on the target milestone in `backlog.md` before writing; the deferral check (`scripts/check_deferrals.problems`, base 7a45f5e1 vs the working tree) reports nothing, and refuses a broken citation when one is planted (checked by hand).

| Row | M2 → | Citation on the row | First consumer |
|---|---|---|---|
| L1-04 | M3 | `moves with L10-05 (IMP-0070)` | content packs replace the seeding entry points; its fixme plans `app.boot.demo.seed_demo` (M3). Fixme `due` changed to M3 in `backend/tests/integrity/test_workspace_open.py` |
| L2.M-3.2 | M7 | `moves with L2.M-3.3 (IMP-0070)` | the dashboard store that loads recipes |
| L2.M-3.4 | M9 | `moves with L1-11 (IMP-0070)` | the assistant's saves |
| L3-10 | M4 | `moves with L3-06 (IMP-0070)` | the first UI default date (account close, M4) |
| BL-0211 | M4 | `moves with L8-27 (IMP-0070)` | the Accounts view reading the mirror after a save |
| BL-0226 | M4 | `moves with L3-08 (IMP-0070)` | the first route that returns an amount |
| BL-0229 | M3 | `moves with L10-15 (IMP-0070)` | versioned config, the app's settings |
| BL-0276 | M4 | `moves with I1 (IMP-0070)` | account delete's all-time preview |
| BL-0311 | M3 | `moves with BL-0312 (IMP-0070)` | the file and option primitives its mutators need |

## Splits (precedent: S0197's BL-0349)
| New row | Split off | Milestone | Citation |
|---|---|---|---|
| BL-0355 | BL-0092's write-outcome half (edit-buffer machine, "Checking whether your change was saved", save texts and the L2-F3 decision, job phase with Cancel, the preview screen, a mutation's Retry) | M4 | `moves with I1 (IMP-0070)` |
| BL-0356 | BL-0347's two save frames (Reopen after an unfinished save; warming: a save pressed now) | M4 | `moves with I1 (IMP-0070)` |
| BL-0357 | BL-0093's `<money>` for `Amount` and `Money` | M4 | `moves with L3-08 (IMP-0070)` |
| BL-0358 | BL-0093's AI diagnostics | M6 | `moves with L6-14 (IMP-0070)` |

The originals stay open on M2 with a line naming what left. New rows are not checked by the deferral check (no base row); they carry the citation by the precedent so the consumer is on record.

## Other changes
- BL-0236 `done` with the owner's words; the better `ENGINE_STOPPED` text is a line on BL-0237 (slice 6); reporting upstream is a follow-up for the owner or an agent, not a row.
- CAP-WS-MULTI-ROOT narrowed (M2, `writes = "config"`, backlog BL-0197) and CAP-WS-MULTI-ROOT-COPY added (M3, `writes = "ledger"`, release-blocking, backlog BL-0311, BL-0312); the intent table's `[ledger_writers]` line moved to the new row (a `config` row may not carry one); `capabilities.md` and `intent-table.md` regenerated.
- BL-0359 (new, M2, WS-LIFECYCLE): headless mode and the LAN guard; CAP-DESK-HEADLESS cites it and BL-0095.
- failure-modes: W6 re-pointed from BL-0092 to BL-0095 (a page that cannot start cannot draw its own screen); W1 and BL-0097's row record the owner's decision; M3's "Try again after a request's time limit" corrected (no request has a limit since S0057), and the same stale clause in M2 ("the window's requests hit their time limit").
- ADR-0037 and ADR-0039: dated amendments (2026-12-01): error toasts stay until dismissed (D4b, S0198); the decisions' text is left as written (append-only).
- I6: one line, the fixme is repointed in the composition-root slice; nothing else changes.
- Roadmap §1: the stale "Next: G1…" lead and S0198's "Next: the M2 triage commit…" replaced by the post-triage plan; batch 5's list updated; M2's "Built" line notes the `Money` brand's move.

## Decisions
- D1 (agent): **BL-0107 stays in M2.** The triage's caveat holds: the first read route (BL-0126, slice 4) fills `meta.ledger_version`, and ARCHITECTURE.md §4.1 lists `LedgerVersion` among the `x-ft-type` brands (ADR-0038's list names `WorkspaceKey`, not `LedgerVersion`; corrected in round 1, F2); M2's routes already send `meta.workspace_id`. Unsure whether M2 brands them, so kept, as the orchestrator asked; slice 4 decides.
- D2 (agent): **BL-0092's create texts stay on BL-0092.** No M3 row names the create-workspace screen, and M2 has its own create: BL-0197 (create with an external ledger, slice 7) is a `create` job, the first screen that can show `create_text.cancelled_text` or a create's `CHANGE_OUTCOME_UNKNOWN`.
- D3 (agent): **the LAN guard is its own slice (12), security lane,** rather than inside supervisor B (full lane), so each slice keeps one lane (IMP-0072). The row notes that headless token delivery goes to the owner first if it changes ADR-0040's security model.
- D4 (agent): **a capability sweep before the exit-gate slice** (plan slice 17): the triage found 33 M2 capability rows not `built`, several without a backlog row and some stale after S0196/S0198. Not done here: it needs each row read against the code.
- D5 (**decided by the owner**, 2026-12-01, relayed by the orchestrator after the landing: "Accept in-run check (Recommended)"; the option as put: "M2 builds it as an in-run comparison (memory must not grow across the 20 switches beyond a set margin). A stored cross-version baseline can still come with BL-0020 in M11."): **INV-31's ×20 memory check is an in-run comparison** in M2 (BL-0031's row), reading INV-31's "against the baseline (flat RSS)" as the run's own baseline; `INVARIANTS.md` is not edited. Recorded in a follow-up docs commit after 766d6941.
- D6 (agent, from S0198, listed for the owner's daily batch): **warnings stay until dismissed,** an extension of the owner's D4b (which named errors and toasts with an action); the ADR amendments say so.
- D7 (agent): **CAP-WS-MULTI-ROOT is split into two rows** rather than narrowed in place: a row has one milestone, one status and one `writes`, and the two variants differ in all three. The original ID keeps the M2 variant so its references stay right.
- D8 (agent, as the orchestrator directed): I6 is not repointed or closed here; the repoint belongs to the composition-root slice (L1-07), where `UserContainer` will exist or the test moves onto `SidecarContainer`.
- D9 (agent): BL-0236's status is `done` (closed by this slice on the owner's words), following BL-0313's precedent (S0167).
- D10 (agent): BL-0353 and BL-0354 (filed after the triage) are planned in tooling (slice 15) and frontend hygiene (slice 14).
- D12 (agent, round 1's question): **L11.M-9 stays in M2.** CAP-DATA-LOGS (M2) cites it and BL-0093's diagnostics write in M2; the AI diagnostics file is BL-0358's (M6); no env file is read in M2. BL-0358 added to CAP-AI-DIAGNOSTICS's backlog list.
- D11 (agent): the test module's docstring (`test_workspace_open.py`) notes L1-04 is M3 since S0199, beside the marker change.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed. The gates exercised by this content: the deferral check over the nine moves (and, by hand, a planted bad citation and a wrong consumer each refused: L1-04 without `(IMP-0070)`, BL-0276 citing I6, an M2 row), the intent table's `[ledger_writers]` rule (a `config` row with a line is refused, so the line moved), `check_failure_modes.py` (W6's cited row must be open on M2).
- Self-mutation: not applicable (no check guarding data changed).
- Population: the M2 exit run's list, 91 rows before and 82 after; every row of the 82 named in roadmap §1's plan (script over the exit run's output: 0 missing). Mentions of the moved IDs outside the backlog (`git grep`): code TODOs and comments cite IDs only (rebuild.py BL-0211, test_caches.py and queryClient.ts BL-0229), not milestones, so none changed; capabilities rows list L1-04 and L3-10 by ID only.
- Gates run: listed in the hand-off report.

## Verifier
- Round 1, head af60a207: PASS WITH FINDINGS. No High, nothing in class (a) or (b). Confirmed: the moves and their consumers, the deferral check, the counts, the capability split, the ADR amendments. Docs only: fixed in the landing commit, no further round (PROCESS.md §3, IMP-0075).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | d | Fixed. failure-modes gave BL-0092 the write half: E1 ("Checking whether your change was saved"), E2, E3, E4, M1, M2 and the Orientation lines 10 and 18 now cite BL-0355 for a write (and BL-0356 for Reopen), BL-0092 for a read. The Test cells were unchanged (`check_failure_modes` green). |
| F2 | Low | d | Fixed. INVARIANTS.md INV-10 "BL-0229, M3 since S0199" (status text only); BL-0092 "a network error (no request has a time limit since S0057)"; BL-0311 names CAP-WS-MULTI-ROOT-COPY; roadmap §1's batches line records BL-0097's decision; BL-0095's scope adds W6; BL-0107 cites ARCHITECTURE §4.1 for `LedgerVersion`, not ADR-0038. |
| F3 | Low | e | Fixed. L2-F3 for the read-side texts (`recovery_text`, `unavailable_text`, a job's `text`) stays on BL-0092 (M2), saying batch 5 must not re-derive `unavailable_text` by `details.reason` in TypeScript; BL-0355 keeps it for `save_text`, and takes E4's write half. |
| F4 | Low | d | Fixed. Roadmap §1 says which step closes BL-0031 (16), L1-12 (15), BL-0333 (9) and BL-0324 (10), and what the other step does. |
| Q (L11.M-9) | — | — | Kept in M2 (D12); BL-0358 added to CAP-AI-DIAGNOSTICS. |
| BL-0031 reading | — | — | Taken to the owner by the orchestrator; decided 2026-12-01 (D5), recorded in a follow-up docs commit. |

## Retro
- Build about 60 min, fix about 20 min, 1 verifier round, findings 0H/0M/4L (+1 question). Cheaper gate: a script that lists every prose mention of a split row's ID in `design/specs/` would have caught F1 and most of F2 before hand-off. Process checks: the deferral check 0 catch / 0 false positive (it passed the nine moves and refused the two planted bad citations); `check_failure_modes` 0 / 0 (it reads only Test cells, so F1's prose was out of its reach).
