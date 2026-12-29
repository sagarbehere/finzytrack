# S1040: usable core first (the owner's decisions of 2026-12-27 in the records)

## Brief
- Goal: commit the owner's "usable core first" decisions of 2026-12-27 into `design/`: ADR-0072's amendment (and a dated note under ADR-0044's amendment of 2026-12-18), IMP-0146, the roadmap (§1 refreshed from git, §2's fixed point and a usable-points note, §4 M11's stale dogfood window, §5 rewritten with U1-U4 and the core's trail-format and engine-protocol orders), backlog rows for every new item, notes on the existing rows the plan reorders, and this journal's record of the queue, the decisions and the dependency review. PROCESS.md is not edited (D12): its text goes to P2 (BL-1022).
- Vertical design: none (a records slice; it cites A-transactions B.2.9, A-import B.7, A-email-import B.9 on `lane/import`, A-accounts B.10, B-core B.15, B-boards B.9, `platform-shell.md` §7).
- Implements: the owner's words and picks quoted in ADR-0072's amendment of 2026-12-27; the drafts reviewed and answered in the private planning archive (`2026-12-27-usable-core/`: amendments, queue, the cut sent for an independent dependency review, decisions D0-D12).
- Capabilities: none changed (the order changes, not the scope).
- Invariants touched: none. INV-19 (docs that cannot drift: the roadmap, ADRs and backlog agree), INV-23 (no home paths or private data in the records).
- Kind: docs and records, Light; one verifier round on facts and doc consistency (PROCESS.md §3 review budget, "Docs only").
- Risk class: Low.
- Acceptance tests: none new (records only); the gates: meta-tests, `check_invariants.py` (backlog and roadmap records), `check_capabilities.py`, `check_generated.py`, the retired-terms check.
- Expected doc impact: the files above; no user docs (no behaviour changes).
- Neighbours: none (no mechanism added or changed).
- Open questions: none. Each slice ID and state written in roadmap §1 was read from git on 2026-12-27 (`origin/next` `2c981de0`; `origin/lane/import` `3d310e6e`; `lane/dashboards` `ea855d6a`; `lane/investments` `fa86ad84`; `slice/s1039-drain-flake` `7e51ece0`).

## Decisions
- Owner, 2026-12-27, in session: "I wonder, is the expected remaining development time so high, because we are perfecting each bit as we build it? Is there any reasonable development path where the "happy path" is developed first (while having the overall design of the perfected path in place) so folks can start using the app early, and then the rest is iteratively refined? Like, you asked me questions about what happens when more than 100,000 lines are in an import.. It's good that you raised this and are building safeguards for this condition.. but that isn't the happy path. Or is that not a great approach and we should stick with the current one?"; on options A (stay the course), B (usable core first) and C (happy path everywhere, writes included): "yes, draft the usable-core-first amendments and queue."
- Owner, 2026-12-27, question dialog, verbatim picks: D0 "At U4 (Rec.)"; D1 "Keep until hardening (Rec.)"; D2 "Clear hand edits early (Rec.)"; D3 "Two implementers (Rec.)"; D4-D12 "Accept all (Rec.)" (D4 (b), D5 (a), D6 (a), D7 (b), D8 (b), D9 (a), D10 (b), D11 (a), D12 (b)). Each decision's meaning is in ADR-0072's amendment of 2026-12-27, item 6.
- Agent: the draft's U2 cell listed AC8 and AC8b on `lane/accounts`; with D1 (TS9, TS10 at hardening) and D6 (a) ("No list, say so" until AC8), and AC8's design dependency on TS9 and TS10 (A-accounts B.10, JB-2), they cannot be in U2 or U4: written as after TS9 and TS10, at hardening (roadmap §5, BL-1142, the queue below).
- Agent: roadmap §1 was refreshed from git, not copied from the draft: `lane/import` is 138 commits behind `next` (the draft said 130); its landed slices are S1500-S1509 and S1511; Θ1 is not whole (K3, BL-1035, is open), so the heading says "Θ1 K1-K2"; S1039 has landed in its side checkout (`7e51ece0`) and waits for its merge; S3001's hand-off has a gates commit (`fa86ad84`).
- Agent: old roadmap §1 and §5 moved into history subsections (§1.1, "As written on 2026-12-18"; §5.1) rather than deleted; the new §5 keeps the old "cannot run alongside" lines that still hold (Investments' M1 after BC11 and its atoms; Investments' reconcile after Import's matcher; the assistant's ledger proposals after their mutators are promoted).
- Agent: besides M11's dogfood line, four other roadmap mentions of the retired window were stale (§2's M11 row, M11's Built, the platform sessions line, M12's gate and its restart sentence): all corrected to ADR-0043's amendment of 2026-12-03.
- Agent: the notes for slices whose designs a lane owns (`lane/import`'s I8 in `A-import.md`, `lane/dashboards`' BC1 and BB1a) are backlog rows on `next` (BL-1146, BL-1147), not edits of `next`'s copies of those designs (BL-0643's rule; `A-import.md` and `B-dashboards-core.md` differ on the lanes). AC2a's `app.builders` note (T12) rides BL-2001 (AC4b) for the same reason.
- Agent: the 64 MiB Transactions draft cap gets no new cap row: the owner fixed it (2026-12-18: "Fixed 64 MB cap is fine, go ahead."); it is in BL-1145's list for the Transactions hardening run. BL-1528 (1,000 entries per bucket) is `lane/import`'s row, replaced by I4c in U4; BL-1143 names it.
- Owner, 2026-12-27, question dialog, on the review rule (the second half of option B, which D0-D12 did not cover; asked after the hand-off, on the verifier's F5): the text put was IMP-0146's four points, quoted verbatim in IMP-0146 and ADR-0072's amendment; the answer: "Approve (Rec.)". At the hand-off the rule's text in IMP-0146, ADR-0072 item 2, ADR-0044's note and "The PROCESS.md changes" below was the agent's draft (it said more than the approved text: a security red team still per new input, "High only as class (a)", a cap clause in the safety core); in the landing they say the four approved points.
- Agent: the dependency review counted "7 equality checks" of `kind == "agent"`; counted again at `2c981de0` (`==`, `!=`, `===`, `!==` in non-test `backend/src` and `frontend/src`): 11. BL-1138 says 11.

## The dependency review (2026-12-27; tech-reviewer, re-read mode, on `next` `2c981de0` and `lane/import` `3d310e6e`)
The question put: does any item of the cut fix an interface, data shape, version number or behaviour that a deferred item, as its design describes it, would have to change rather than extend? Findings, each applied:
- T1: promotion is checked by mutator alone (`promotion_refusal`), so promoting `txn.batch` early would admit parts never cleared (bulk "all matching", attach): the part gate, BL-1135.
- T2: three versioned records change during the core; the trail format's order is TS5 → I8 → BL-1134 with I12, each field's shape fixed when it lands (roadmap §5; BL-1134, BL-1146).
- T3: one config write path, BL-1134, with several files in one plan; Import's I12 on it, no second path.
- T4: pin TS9/TS10's read port now, and read the trail only through `app.changes` and `app.workspaces`: BL-1136.
- T5: the assistant chat's route and its stream's refresh: put to the owner as D9; BL-1139.
- T6: the 32 MiB record bound refuses only at apply, with a text that does not say "too large": the preview-time refusal, BL-1137.
- T7: LP1 before the first dialog with worked-out figures (UI2b's Pad): BL-0662 moves into `next`'s U2.
- T8: I8's Proposal carries counts independent of the entry list: BL-1146.
- T9: the engine protocol's order TS5 → I7 → BL-1013: roadmap §5; BL-1013, BL-1146.
- T10: BB1a's "All in <default currency> (converted)" hidden until BC12b: BL-1147.
- T11: one `is_ai_caller` helper: BL-1138.
- T12: `app.builders` created by AC2a or AC4b, whichever first: BL-2001.
- T13: recipe count limits as named constants: BL-1147.

## The PROCESS.md changes (for P2, BL-1022; D12)
The exact text from the usable-core amendments' section "(b) PROCESS.md (or the P2 rulebook's §3.5 and §4.3 if P2 lands first; rule-map rows P3.R5, P4.5)". In the rulebook they map to §3.1 (P3.2.8, refuse first), the §3.5 table (P3.B1) and §4.3 (P3.R5, P4.5) of `design/process/rewrite-2026-12.md`. Each "Current" text was checked against PROCESS.md at `2c981de0` (one match each). If P2 has not landed by 2027-01-03, a records slice applies them to PROCESS.md directly. **Amended at the landing (F5):** each replacement now says the owner's approved text of 2026-12-27 ("Approve (Rec.)"; IMP-0146's four points), not the draft's wording.

#### (b1) §3 step 2, "Refuse first": one sentence appended

Current (ends with): `… Accommodations already built stay.`

Replacement (appended after it):

```markdown
**One cap per input** (owner, 2026-12-27: "Approve (Rec.)"; ADR-0072 amendment of 2026-12-27; IMP-0146): every new input (a file the user picks, text from the window, a call from an AI app) gets one blunt cap in its first slice (a count, a size or a byte budget), refused before anything happens and stated as a limit; its resource bounds past that follow the review budget's Light row and §4.
```

#### (b2) §3 review budget table: the security row split in two

Current:

```markdown
| Full | A security surface: a new input, the network, authentication | verifier + the security red team per §4; mutants (step 4) | after any fix that changes product code | same |
```

Replacement:

```markdown
| Full | A security surface: the network, authentication, secrets, a reader of untrusted content (injection, escapes, paths, data leaving the machine) | verifier + the security red team per §4; mutants (step 4) | after any fix that changes product code | same |
| Light | The resource bounds of a local input (slow or memory-hungry shapes past or under its cap; owner, 2026-12-27: "Approve (Rec.)"; IMP-0146) | verifier, one round: it checks that the input's cap (step 2) holds | none | anything more becomes a stated limit and a row for that area's one security red team at hardening (§4); a High only if it could lose or corrupt data |
```

#### (b3) §3 review budget, the safety-core bullet: one clause added

Current:

```markdown
- The safety core is unchanged: the verifier on every slice, the red teams on Full rows, mutants on every check that guards ledger data, finance results, real-data privacy or product security (step 4), a fresh round after any product-code fix on Full rows, and the High data-safety exceptions of INV-01, INV-22 and INV-32.
```

Replacement:

```markdown
- The safety core is unchanged: the verifier on every slice, the red teams on Full rows, mutants on every check that guards ledger data, finance results, real-data privacy or product security (step 4), a fresh round after any product-code fix on Full rows, and the High data-safety exceptions of INV-01, INV-22 and INV-32. **No write path is built happy-path-first** (owner, 2026-12-27: "Approve (Rec.)"; IMP-0146): full rigour stays unchanged for anything that writes the ledger or computes money.
```

#### (b4) §4, red-team cadences

Current (in the Rules paragraph):

```markdown
the finance red team also once per area; the security red team once per area and for changes that add a new input;
```

Replacement:

```markdown
the finance red team also once per area; the security red team once per area and, per slice, only for changes that touch the network, authentication, secrets or a reader of untrusted content (injection, escapes, paths, data leaving the machine); the resource bounds of a local input get one run per area in the hardening stage (roadmap §5; IMP-0146);
```

## The queue (2026-12-27)
The order per lane that roadmap §5 points to, from the reviewed draft with the owner's picks applied (the draft's open points O-1..O-10 became decisions D10, D1, D2, D7, D8, D4, D6, D5, D3, D11). Dependencies are the designs' own cells; estimates are the designs' agent days of build before review rounds, *est.* where the design gives none; "split" marks a design slice built in two parts. "T<n>" cites the dependency review above. In the Investments table, D1-D3 and U1-U2 are I-investments' slice IDs, not decisions or usable points.

### `next` (integrator; side checkouts landed by `git merge --ff-only`)

| # | ID | What | Weight (new table) | Depends on (verified) | Est. d | Point | vs. last queue |
|---|---|---|---|---|---|---|---|
| 0 | S1039 (BL-1005) | landed in `next` (`7e51ece0`, verifier round 1 PASS) | tooling / Light | — | — | — | done |
| 0 | P2 (BL-1022) | the rulebook; carries IMP-0146 (D12), by 2027-01-03 | process / Light | — | per row | — | stays early, now carries the amendments |
| 0b | `is_ai_caller` (T11) | one helper `is_ai_caller(caller)` and an architecture test refusing a new `kind == "agent"` comparison (non-test `backend/src`, `frontend/src`: 11 equality checks and about 30 uses of the literal today) | backend + frontend / Light | — | ~0.25-0.5 *est.* | U2 | **new** |
| 1 | BL-1048 (Θ4 F3) | one way each: page keys through `usePageKeys`, … | frontend / Light | "F3 before TS11" (G2 broad review, themes table) | ~1.5 *est.* (Θ4 F1-F3 about 4.5, 4-5.5) | U1 | **new, earlier** |
| 2 | TS11 | the page, reading 1 | frontend + backend / Light | "built parts only" (A-transactions B.2.9) | 1.5-2 | U1 | **earlier** |
| 3 | TS12 | the page, reading 2 (Status, keys) | frontend / Light | TS11 | 1.5-2 | **U1** | **earlier** |
| 4 | SPK (BL-1110) | window-origin spike | spike / Light | before SH1b-1 (platform-shell §7 step 3) | 0.5 | U4 | stays, after U1 (D10) |
| 5 | BL-1046 (Θ4 F1) | `DataTable.vue` split into composables | frontend / Light | "F1 before TS15" (G2 themes) | ~1.5 *est.* | U2 | earlier |
| 6 | TS14 | DateField and MoneyInput (BL-0360) | frontend / Light | nothing | 1.5-2 | U2 | earlier |
| 7 | TS15 | cell editors | frontend / Light | TS12, TS14 | 1.5-2 | U2 | earlier |
| 8 | TS16 | the posting editor (cost and price as written) | frontend / **Full** (money display) | TS1 (built), TS15 | 1.5-2 | U2 | earlier (D7) |
| 9 | TS17 | the draft model | frontend / **Full** | TS8 (built) | 1.5-2 | U2 | earlier |
| 10 | BL-1041, BL-1043 (Θ3 W1, W3) | write outcome per error code on the server; one refresh after a write | backend + frontend / Light (W1 touches outcome texts: verifier checks class (a)) | "W1 and W3 before TS18; W3 before TS19" (G2 themes) | ~2-3 *est.* (Θ3 about 5.5, 5-7, five rows) | U2 | earlier |
| 11 | TS18 | saving (SaveBar, `useProposal`, kept draft) | frontend / **Full** | TS8, TS17 | 1.5-2 | U2 | earlier |
| 11b | LP1 (T7) | `useLivePreview`: a live preview's four rules, built once (I-investments B.6; conventions §6), before the first dialog that shows figures worked out from its fields (UI2b's balance check with a Pad) | frontend / **Full** (shared hardening; never batched) | TS18 (`useProposal` beside it) | 0.75-1 | U2 | **earlier** (was Investments' integrator queue) |
| 12 | BL-1050 (Θ5 T2) | the window's write flows against the real sidecar | tests / Light | "T2 before TS19" (G2 themes) | ~2-3 *est.* (Θ5 about 5, 4-6) | U2 | stays (was queued as Θ5, now just before TS19) |
| 13 | TS5 | the change list shows metadata, cost, price; **the trail's pending record (format 3, `trail.PENDING_FORMAT`) gains these fields, their shapes fixed now (T2: first in the core's trail order)**; an engine protocol bump (first in the core's protocol order, T9) | engine + backend **Full**; frontend Light | TS4 (built) | 1.5-2 | U2 | earlier |
| 14 | TS19 | draft acts: delete, add, posting removal, Show changes | frontend / **Full** | TS6 (built), TS15, TS18 | 1.5-2 | U2 | earlier |
| 15 | TS20 | changed elsewhere | frontend / **Full** | TS19 | 1.5-2 | U2 | earlier |
| 16 | BL-1013 | a transaction Beancount books no posting of, shown and editable | engine + backend / Full | before TS23 (its row; TS23's cell) | unsized; ~1.5-2 *est.* | U2 | earlier |
| 17 | BL-0621 | `txn.batch` field edits through the old-app oracle | tooling / Light | before TS23 (its row) | unsized; ~1-2 *est.* | U2 | earlier |
| 17b | trail read port, design pass (T4) | pins TS9/TS10's read port now: a record's head plus paged entries and files; rule for core code: read the trail only through `app.changes` operations or `app.workspaces` helpers, never `PendingRecord.entries`/`.files` | docs / Light | — | 0.5 | U2 | **new** |
| 17c | propose-time size refusal (T6) | `propose` refuses a plan whose measured record (without its list) passes `MAX_RECORD_BYTES` less the apply's room: "Too large to save as one change; save it in parts." (today the 32 MiB bound refuses only at apply, after review: `applies.py:891` → `TRAIL_UNAVAILABLE`, "…could not record this change in its activity list, so it did not save it.", `retryable=False`, so Preview again meets it again) | backend / Full (an outcome text) | — | 0.25 | U2 | **new** |
| 18 | TS23a **split** | promote `txn.batch` (window and AI apps alike: one mutator over HTTP and MCP) for whole-entry edits, posting edits, deletes and adds; **with the part gate (T1)**: a plan names its parts (`scope_all`, a create or attach part, `posting_meta`, `link_element`) and a real ledger accepts it only when the mutator and every part are in `PROMOTED` (today `promotion_refusal` checks `plan.mutator in PROMOTED` only: `backend/src/app/workspaces/writes.py:122`, `:286`); A-transactions B.2 "Promotion" (JB-8) generalised | backend / Full | TS5, TS20, BL-1013, BL-0621, T4's pass, T6's refusal; **not** TS10, TS22 | 0.5 + 0.5 (T1) | **U2** | earlier |
| 19 | TS37 | import-mode hooks (`DraftStore` port, the Status registry) | frontend / Light | TS15, TS17, TS18 | 1.5-2 | U3 | earlier |
| 20 | TS21 | the bulk bar on selected rows | frontend / Light | TS19 | 1.5-2 | U3 | earlier |
| 21 | BL-0638 A-1 | the exact balance functions move to `app/domain` | backend / Full (money) | "before dashboards' balance measures (BC6 on)" (its row, R-68) | unsized | U4 (lane B's BC12a) | **new, earlier** |
| 22 | BL-0631 | a named agent bound group on `Op` | backend / Light | "before BC6c lands" (its row) | unsized | U4 (BC6c) | **new, earlier** |
| 23 | SH1b-1 (BL-1111) | the supervisor's start (D form) | shell / Full (security) | SPK | 2-2.5 | U4 | stays, after U1 |
| 24 | SH1b-2 (BL-1112) | the shell page and the start's edges | shell / Full (security) | SH1b-1 | 1.5-2 | U4 | stays |
| 25 | BL-1133 (Θ2 P1 part 2) | switch, list and quit as the window's operations | backend + frontend / Light | before L-workspaces' first slice; "Platform's SH2 call them" (its row) | unsized | U4 | stays |
| 26 | SH2 (BL-1113) | quit and close | shell / Full (data) | SH1b-2, BL-1133 | 1.5-2 | U4 | stays |
| 27 | SH3 (BL-1114) + BL-0355 | crash, hang, restart; "Checking whether your change was saved" | shell + frontend / **Full + data-safety red team** | "after BL-0355, or bringing its check" (§7 step 4) | 2.5-3 (+BL-0355 unsized) | U4 | stays |
| 28 | SH3w (BL-1115) | Reload window | shell / Light | SH1b-1 | 0.5-1 | U4 | stays |
| 29 | BL-1134 (Θ2 P1 part 3), **the one config write path (T3)** | config writes propose and apply, with trail entry and Undo; **multi-file**: a plan over several files under `.finzytrack/`, each may be absent before or after (create, delete), bytes checked per file at apply (B-core B.10's id rename writes `<new id>.json` and removes the old file in one change; L-assistant ST2b, CR1); `target: config` in the trail (T2) | backend / Full | "before lane/import's rules (I12)" (its row) | unsized; grows by the multi-file part | U4 | stays; now the path's only owner |
| 30 | BL-1042 (Θ3 W2) | the gap's sign and the check's day from the server | backend + frontend / Light | "W2 before TS34 and lane/accounts' reconcile UI" (G2 themes) | ~1 *est.* | U4 | stays |
| 31 | TS33 | Opening, In, Out, Closing | backend / **Full** (money) | TS32 (built) | 1-1.5 | U4 | earlier (D4) |
| 32 | TS34 | one account in the window: the Balance column | frontend / Light | TS32, TS33, RC1 (built) | 1.5-2 | **U4** | earlier (D4) |

**Moves later (breadth or hardening):** Θ5 T1 (BL-1049; "before TS7-TS10's backend tests", which move to breadth); TS7, TS9, TS10, TS22, TS23b (bulk "all matching", trail records of any size; D1, D2); TS13 (P6, BL-0422) to hardening; TS24-TS31 (details, receipts, attach); TS35, TS36; TS38 to hardening; HL1 (BL-1118; owner's Hermes ask, not on the usable path; D10); the chat AS0, AS1a-AS3c; P1, P2, EP1 (Investments' integrator slices; LP1 moved into U2, T7); BL-1124 (docs skeleton: side work, any time; the owner reviews the drafted site before a vertical's docs slice, his note of 2026-12-26 added to the row); SH4, SH5, LG1a/b, HL2, BT1 (BT1 Light, may ride a Light batch any time).

`next`'s sum to U2: about 22.75-30.75 d after U1 (TS rows 12.5-16.5 incl. TS23a; T1's gate 0.5, LP1 0.75-1, T4's pass 0.5, T6 0.25, T11 ~0.25-0.5; themes ~5.5-7.5 *est.*; BL-1013, BL-0621 ~2.5-4 *est.*); TS37 and TS21 3-4 more for U3; U4's rows about 12-15.5 plus the unsized BL-1133, BL-1134, BL-0355, BL-0638 A-1, BL-0631.

---

### `lane/import`

| # | ID | What | Weight (new table) | Depends on (verified: A-import B.7, A-email-import B.9) | Est. d | Point | vs. last queue |
|---|---|---|---|---|---|---|---|
| 0 | S1510 (I5) | the matcher: finish fix round 2 under current rules | backend / Full | I4b (built) | in flight | U3 | stays |
| 1 | merge `next` | BL-1130's fix (S1037), Θ2 P1 part 1 (S1038), lane/accounts' AC1c `last_line` | — | weekly merge (IMP-0135) | — | — | stays |
| 2 | I6 + BL-1503 | `drafts.update`, `add_blank`, `stage_rows`, `drafts.totals`; the `needs` filter | backend / Light; `stage_rows` Full | I4b; BL-0498's staged-state rules (row `open`, parts 1-2 built in S0307: I6's brief confirms what it still needs) | 3-4 | U3 | stays (I4b's rest: BL-1503 here) |
| 3 | I7 | engine `import.commit` on the one builder; **an engine protocol bump** (T9: after TS5's, the integrator confirming the order against shared-layer §7.2) | engine / Full | TS4 (built on `next`) | 3-4 | U3 | stays |
| 4 | I8 | `import.propose_commit`; **its Proposal carries counts `{added, skipped}` independent of the entry list** (T8: never "Saved 0 transactions"); its trail record gains `review_reasons` (T2: second in the core's trail order) | backend / Full | I5, I7, **TS9, TS10** (B-J2) → with the 32 MiB record cap kept (D1), not TS9/TS10; T6's propose-time refusal | 2.25-3.25 | U3 | stays |
| 5 | I9a | the categorizer package | backend / Light | none | 5-6 (D8) | U3 | earlier (was not in the near queue) |
| 6 | I9 | `fill_suggestions` | backend / Light | I4b, I9a | 0.5 | U3 | earlier |
| 7 | I11 | rules list, get, try; seed rules; "Copy rules from 0.3…" | backend / Light | I1 (built; the read half built in S1509) | 1.5-2.5 | U3 | earlier |
| 8 | I10 | the Import page | frontend / Light | "I4-I9, A-transactions TS15, TS17, TS18 and TS37" | 5-7 | U3 | earlier |
| 9 | I10b | Save on the import | frontend / **Full** | I8, I10, **TS9, TS10** → as I8 under D1 | 2-3 | **U3** | earlier |
| 10 | promotion line | `import.commit` promoted (R2a) | — | I10b | — | U3 | new |
| 11 | I12 (T3) | **Import's rules on BL-1134's path** (no second config write path): the rule files' plans and their Undo | backend / Full | BL-1134 landed on `next` and merged | 3-5 (likely less: the path is BL-1134's) | U4 | earlier |
| 12 | I13 (backend half) **split** | `rules.propose_save/delete` (EM6 needs only this half) | backend / Full | I11, I12 | ~2 *est.* (I13 3.5-4.5) | U4 | earlier |
| 13 | I4c | append segments and the row file (replaces BL-1528's cap) | backend / Full (session store) | I4, I6 | 3-4 | U4 | earlier |
| 14 | EM1 | read email (MIME) | backend / Full (new input; its bounds: one cap) | none | 3.25-4.25 | U4 | earlier |
| 15 | EM2 | email rules | backend / Full (money from text) | EM1; I1 | 4-5 | U4 | earlier |
| 16 | EM3 | fetch (IMAP) | backend / Full (network, credentials) | EM0 (built, S1506) | 4.25-5.25 | U4 | earlier |
| 17 | EM4 | `import.email.sources.stage`, messages, the matcher's email tier | backend / Full (amounts from outside) | EM2, EM3, I4c; I4b, I5, I6 | 4.25-5.75 | U4 | earlier |
| 18 | EM6 | email rule writes (the sign answer, ignore entries) | backend / Full (config write) | I12, I13's backend half | 1.75-2.25 | U4 | earlier |
| 19 | AI0b | Settings → AI Assistant | frontend / Light | AI0a2 (built); Θ2 P1 (platform-shell §7 note; landed in S1038) | 1-1.5 | U4 | **later** (was next after Θ2 P1; it serves EM12 and the chat, not U3) |
| 20 | EM9 | the Email tab | frontend / Light | EM4, EM6; I10, I10b | 5.5-7 | U4 | earlier |
| 21 | EM12 | Read with AI for email | backend Full + UI Light | EM11 (= AI0a1, AI0a2 built, AI0b), EM4, EM9 | 4.5-5.5 | **U4** | earlier |

**Moves later:** BL-1501, BL-1502 (I4b's rest: polish, after U4); BL-1504 (several OFX statements: stays refused, a stated limit); EM5 (needs RC4b, D5); EM10, EM7, EM8a/b, EM15, EM16; I13's frontend half, I13c, I13e, I14; AS6a-AS7b (AI on Import); I17 to hardening; BL-1505 stays `post-v0.4`.

Sum: U3 about 22.25-30.25 d after S1510 (I6 3-4, I7 3-4, I8 2.25-3.25, I9a 5-6, I9 0.5, I11 1.5-2.5, I10 5-7, I10b 2-3, plus merges); U4's email part about 36.5-47.5 d (I12 3-5, I13 half ~2, I4c 3-4, EM1-EM4 15.75-20.25, EM6 1.75-2.25, AI0b 1-1.5, EM9 5.5-7, EM12 4.5-5.5). One writer: **about 59-78 d serial, the critical path to U4** (D3).

---

### `lane/accounts` (from `next`)

| # | ID | What | Weight (new table) | Depends on (verified: A-accounts B.10) | Est. d | Point | vs. last queue |
|---|---|---|---|---|---|---|---|
| 1 | AC4b | `balance.edit`, `balance.delete` with the paired pad; **creates `app.builders` with its import-linter contract** if AC2a has not (T12) | engine + backend / Full | AC4 (S2000) | 1.25-1.5 | U2 | new in queue |
| 2 | UI1c | the details panel (read) | frontend / Light | UI1a, AC1c, AC1d, **TS12** (`next`) | 2-2.25 | U2 | new |
| 3 | UI2b **split** (check part) | the balance-check dialog (⌥L) only | frontend / Light | UI1c, AC4, AC4b; **not** AC7a, AC7b (notes, documents: the rest of UI2b) | ~2 *est.* (UI2b 3.25-3.5) | U2 | new |
| 4 | UI2c **split** (check part) | saving a balance check on the Accounts page | frontend / **Full** (outcome texts) | UI2b's check part; the review's "No list, say so" (owner, 2026-12-08; A-transactions TR2) until AC8 (D6 (a)) | ~1.5-2 *est.* (UI2c 2.75-3.25) | **U2** | new |
| 5 | AC2a | engine `account.create` (with the opening transaction), close, reopen; `app.builders` and its contract if AC4b has not (T12) | engine / Full | AC1a, TS4 (built) | 2-2.5 | U4 | new |
| 6 | AC3 | `accounts.propose_open/_edit/_close/_reopen` | backend / Full | AC2a, AC2b (built), AC1d (built) | 2.75 | U4 | new |
| 7 | AC8, AC8b | non-transaction entries in the engine list and the trail; ChangeView's words | engine + backend Full; frontend Light | AC2a, TS5, **TS9, TS10** (JB-2: the trail format order, shared-layer §7.2) | 1.5-2 + 1-1.5 | after TS9, TS10 at hardening (D1, D6 (a); BL-1142) | new |
| 8 | UI2a, UI2d | New and Edit forms; metadata fields | frontend / Light | UI1c, AC3; UI2a, AC1d | 2.25-2.75 + 1.5-2 | U4 | new |
| 9 | UI2b (rest) | Close and Reopen | frontend / Light | UI1c, AC4, AC4b, AC7a, AC7b → close/reopen part needs only AC3 *(split; verify at the brief)* | rest of 3.25-3.5 | **U4** | new |

**Moves later (breadth):** AC5a-AC6b, UI3a, UI3b (rename, merge, delete; meanwhile by editing the ledger's text); AC7a, AC7b (notes, documents); the Reconcile chain RC2a-RC4c, UI4a-UI4e, MC1 (D4); SC1 to hardening.

---

### `lane/dashboards`

B-boards Part 1 (Year and Month), in B-core B.15's order (B-boards B.8 item 8; owner "Reorder (Recommended)", "BC6b+BC6c first (Recommended)"). All **stay**; the lane's whole Part 1 is U4's dashboards.

| # | ID | Weight | Depends on (verified) | Est. d |
|---|---|---|---|---|
| 0 | S2500 (BC1) | backend / Light, raised to Security | landed at `bc5a1136` (verifier round 4 PASS WITH FINDINGS, no High) on fix round 3 (`249fb0b1`, `ea855d6a`); the count limits are named constants in `app.recipes.core.limits`; **T13 (Low): BC3b's generator and the schema read them (BL-1147)** | 1.5-2 |
| 1 | BC2 | Light | BC1 | 1.25-2 (+0.75) |
| 2 | BC5 | Security (INV-09; a real security check, not a bound) | BC2 | 1.5-2 |
| 3 | BC4, BC6a, BC18, BC6d | Light (batch) | BC2, BC5; BC6a: BC2, BC4 (and a default-currency resolver, per the session-10 handover; not checked in the design) | 1.5-2, 1.5-2, 1, 0.5 |
| 4 | BC12a | Full (money) | BC6a, **BL-0638 A-1** (`next` #21) | 1.5-2 |
| 5 | BC12c | Full (mirror surface) | BC12a, its §7.2 slot | 0.5-0.75 |
| 6 | BC8 | Full (money) | BC6a, BC12a | 1.5-2 |
| 7 | BC6b, BC6c | Light (not batched); Security | BC6a; BC6b, **BL-0631** (`next` #22) | 1-1.5, 1-1.5 |
| 8 | BB0, BB0b | Full | BC8, BC12a, BC12c; BC8 | 1.5-2, 0.5-0.75 |
| 9 | BB1a, BB1b, BB2a, BB3a, BB3b | Light, one batch; **BB1a hides "All in <default currency> (converted)" until BC12b (T10)** | BC4, BC6a, BC6d, BC6b, BC5 (BB1a) … (B-boards B.9) | 1.5-2, 0.75-1, 1.5-2, 1.25-1.5, 1-1.25 |
| 10 | BB2b | Light, verified alone | BB1b, BB0 | 1.75-2 |
| 11 | BB2c, BB4a, BB4b | Light, one batch | BB2b; BB2a, BB2c, BB3a, BB0, BB0b, BC12a; BB4a, BB3b | 0.75-1.25, 1.25-1.5, 1-1.25 |

Part 1: about 27-35.75 d in all (B-boards B.9), about 25.5-34 left; it ends before `lane/import`'s U4 chain, so the switch waits for neither. **Later:** Part 2 (BB5-BB13 as re-planned by B-dashboards-part2 B.6), the rest of B-core, Budgets; BC21 to hardening.

---

### `lane/investments`

| # | ID | Weight | Depends on (verified) | Est. d | vs. last queue |
|---|---|---|---|---|---|
| 0 | S3001 (D2, first part; D2b is BL-3002) | Light | D1 (S3000); BL-3001's wait on AC1c, AC1d, UI1b, S0334 is met since `lane/accounts` is in `next` | in flight (verifier round) | stays |
| 1 | D3 | Light | I-investments Order: "right after R0 … none needs another lane" | 1.25-1.5 | stays |
| 2 | U1 (Holdings, read-only) | Light | D2, D3; BL-3001 | 1.5-2 | stays |

Not in the usable core (the owner's daily loop does not write investments; v0.3's investment data is "almost always out of date", ADR-0072 amendment of 2026-12-03). **Later:** U2 (needs LP1, which now lands in `next`'s U2, W1, AC2a), every write and the integrator's P1, P2, EP1. The lane may continue its Light read slices meanwhile.

---

### Blunt caps: existing findings and limits that become (or stay) caps under IMP-0146

Each is a release-blocking row in the `Platform` hardening batch (platform-shell §7 step 9) unless it is already `post-v0.4`.

| Cap or limit | Where | Its row / decision | Under the new rule |
|---|---|---|---|
| Recipe count limits (200 widgets, 200 shared steps, 50 steps per widget, …) | S2500 fix round 3, B-core B.1 | owner, 2026-12-26: "Count limits (Rec.)" | stays the cap; the further bound questions go to the dashboards area's hardening run (new row) instead of later per-slice red teams |
| 1,000 entries listed per bucket, exact counts | S1509 | BL-1528 ("Cap now, page later (Rec.)") | stays; I4c (in U4) replaces it as planned |
| 64 MiB per import session (drafts and edit log) | S1510 fix round 2, SR-H2 | owner: "Same 64 MiB cap (Rec.)" | stays; revisit row |
| 64 MiB per Transactions draft | S1012, `app.platform.staged.MAX_DRAFT_BYTES` | owner, 2026-12-18: "Fixed 64 MB cap is fine, go ahead." | stays (already fixed by the owner) |
| **32 MiB per trail record** | `app.platform.trail.MAX_RECORD_BYTES`; `write_pending` (`applies.py:891`) refuses with `TRAIL_UNAVAILABLE` before the save (`data_safe=True`) | A-transactions B.2.8 (Q3: owner "Remove all four (Recommended)": removed by TS9, TS10) | **kept through U4** (D1: "Keep until hardening (Rec.)"), TS9/TS10 before release (BL-1142; the owner's Q3 timing, not its end state). **Four caveats (T6):** (1) today it refuses only at apply, after the review; (2) "Preview again" proposes the same plan and meets the same refusal; (3) its text, "Finzytrack could not record this change in its activity list, so it did not save it.", does not say the change is too large; (4) it bounds the whole record (listed entries and files), so no line count predicts it. Fixed for the core by `next` #17c's propose-time refusal; (2)-(4) then apply only to a plan that grew between preview and apply |
| `all` scope refused | `app.transactions.fold` (S1013) | A-transactions TS7 | stays refused until TS7/TS22 (breadth) |
| Account-edit text caps borrowed from `txn.add` (1,000 characters) | `lane/accounts` `account_edit` | BL-2004 (owner policy question pending; Q3 "I'd rather not keep any such limits") | kept as a stated cap through U4; the row stays release-blocking (no question now) |
| Several OFX statements in one file refused | S1500 | BL-1504 | stays refused (stated limit) |
| OFX reader not streamed | S1500 RS-1 | BL-1505 `post-v0.4` | unchanged |
| 256 MiB engine line; agent's `changes.get` page | `engine_protocol.MAX_LINE_BYTES`; `AGENT_MAX_ENTRIES` | BL-0497 | unchanged (stated) |
| 1 MiB per request (API and MCP line) | `MAX_BODY_BYTES`, bridge `MAX_LINE` | owner Q3, T6: "Keep the API guard (Recommended)" | unchanged |
| Huge integers, non-UTF-8 bodies → 500 | API edge | BL-1015, BL-2502 | not a bound but a wrong refusal: Light fix, Platform, any time |
| P6 scroll budget (16 ms) fails today | TS13 | BL-0422 | to hardening (EP-25) |
| Scale tests | TS38, I17, SC1, BC21 | their designs | to hardening |

Still per-slice findings (not caps): BL-2501 (an unknown MCP argument's name comes back unwrapped: untrusted text), every injection, path, secret and egress finding, every crash.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed (records only).
- Self-mutation: not applicable (no check).
- Population: the queue's rows come from the reviewed draft; the roadmap §1 slice lists were checked against `git log` of each branch named in the Brief (landed slices S1017-S1038 on `next`; S1500-S1509, S1511 on `lane/import`; S2000-S2005 in `next` through `274f6fe0`; S3000 on `lane/investments`).

## Verifier
Round 1 (verifier, at `aae5ed7e`, docs only): PASS WITH FINDINGS, no High. Repro script in the session scratchpad (`s1040-verify/repro.sh`).

| ID | Sev., class | Finding | Disposition |
|---|---|---|---|
| F5 | Medium, (e) | The review rule (IMP-0146; ADR-0072 amendment item 2) bound without the owner's approval of its text | Resolved by the owner: approved 2026-12-27, "Approve (Rec.)"; the question and answer quoted verbatim in IMP-0146's "Owner approval" and ADR-0072's amendment; the rule text in IMP-0146, ADR-0072 item 2 (item 3 now only D1's and D2's consequences, T6 and T1), ADR-0044's note, BL-1022, roadmap §1 and §2, and "The PROCESS.md changes" (b1-b4) rewritten to say exactly the four approved points |
| F1 | Medium, (d) | `next`-owned specs still state the old orders | Fixed: dated "Amended 2026-12-27 (ADR-0072 amendment, S1040; D1, D2, T2, T9)" notes, original text kept: shared-layer §7.2 (trail format and engine protocol orders), A-transactions B.2.4 "Promotion", B.2.9's re-split sentence, TS9's row and TS23's row |
| F2 | Low, (d) | Roadmap §1's `next` row, Next actions item 1 and the queue's row 0 stale (S1039 landed; S2500 landed) | Fixed from git at the time of writing: `next` at `7e51ece0`; `lane/import` 140 behind; S2500 landed on `lane/dashboards` at `bc5a1136` (§1 row, the queue's row 0, BL-1147 item 1: its limits are named constants in `app.recipes.core.limits`) |
| F3 | Low, (d) | Queue row 0b says 7 equality checks; BL-1138 says 11 | Fixed: 11 |
| F4 | Low, (d) | "the format-2 record" for TS5's change; the pending record is format 3 (`trail.PENDING_FORMAT = 3`) | Fixed in roadmap §5, the queue's row 13 and shared-layer's new note |

## Landing
- Landed on the verifier's round 1 (PASS WITH FINDINGS, no High) at `aae5ed7e`, with its findings fixed in docs only (no further round: Docs only, PROCESS.md §3 review budget).
- Branch heads read from git when writing: local `next` `7e51ece0`, `origin/next` `2c981de0`; `origin/lane/import` `3d310e6e` (140 behind `next`, 91 ahead); `lane/dashboards` `bc5a1136`; `lane/investments` `f61321f3` (S3001's hand-off).
- Rows filed by this slice stay `open` (each is future work); no row was `in-progress`.

## Retro
- One line: the review rule went into the records as the agent's draft before the owner had approved its text; a records slice that writes a new rule quotes the owner's approval of that exact text, or asks for it before the hand-off.
