# S0215: the re-plan's records (ADR-0072, ADR-0073)

## Brief
Written at base fc73a7d8 before any edit (PROCESS.md §3 step 2), after `orient` on ADR-0072, ADR-0073, deferred, Query and adoption.

- **Goal:** apply the records ADR-0072's Consequences and ADR-0073's amendment ask for, in one docs slice: (1) defer, in one batch citing ADR-0072, the capability rows and open backlog rows beyond v0.3 parity, and cut the Query screen; (2) amend PROCESS.md (§3 review budget weighted by kind, the standard way of working, the design pass per vertical, §9's six-week rule freeze, §10's clearance), ADR-0014, ADR-0043, ADR-0071, and ADR-0017, ADR-0019, ADR-0020, ADR-0063 where they go beyond parity; one IMP entry per process change; roadmap §1 "Next actions" item 1 marked done.
- **Vertical design:** none (records only).
- **Implements:** ADR-0072 decisions 1-5 and its Consequences; ADR-0073's amendment "the standard way of working"; `design/specs/shared-layer.md` §10 C (a mutator is promoted for real ledgers when its full-rigour slice lands; the promotion of `txn.add` and `data.undo` themselves is S-W2's).
- **Capabilities:** every row of `design/capabilities.toml` read row by row (343); changed rows are in the table under Decisions.
- **Invariants touched:** none changed (ADR-0072: "Not changed: every invariant, and the data guards (INV-23, INV-24)"). The safety core of PROCESS.md §3 (INV-01, INV-22, INV-32, the data guards) is kept word for word in meaning.
- **Kind:** docs only (records and process text; no product code, no check script). **Review row:** "Docs only": one verifier round on facts and doc consistency, no fresh round.
- **Risk class / lane:** Low / light.
- **Acceptance tests:** the existing checks over the changed records: `scripts/check_capabilities.py` (cut and deferred rows cite an existing ADR; `capabilities.md` current), `scripts/check_generated.py`, `scripts/check_invariants.py` (backlog shape), `scripts/check_deferrals.py` through the push gate (each open row deferred cites ADR-0072 on its row, new since the base), `scripts/check_retired_terms.py`, the meta-tests. No new test: the slice adds no check (docs only).
- **Expected doc impact:** `design/capabilities.toml` and the generated `design/capabilities.md`; `design/backlog.md`; `design/process/PROCESS.md` §3, §4, §9, §10; `design/process/IMPROVEMENTS.md` (IMP-0104 onward); ADR-0014, ADR-0017, ADR-0019, ADR-0020, ADR-0043, ADR-0063, ADR-0071 (dated amendment sections; status lines); `design/decisions/README.md` index; `design/specs/roadmap.md` §1 and §3.1, §3.3. Found during the slice: `design/specs/write-path/intent-table.toml` and its generated `.md` (a deferred row needs no `[ledger_writers]` line). No user docs (nothing users see changes yet).
- **Neighbours:** none (no mechanism added or changed).
- **The bytes it protects:** none (records only).
- **Open questions:** none blocking. Two judgement calls are recorded below for the owner's daily batch (CAP-DESK-AUTOUPDATE deferred; CAP-SETUP-EXISTING kept with its in-place forms deferred).

## Decisions
The rule applied to each row (the slice's prompt, from ADR-0072 decisions 1-2): **defer** when the row is beyond v0.3's capabilities, fixes no review finding, and is not part of roadmap §1's plan (Phase S, lanes A and B, the later lanes' parity scope, platform work at v0.3's level). **Leave planned** the areas that wait for their own owner discussion or design pass (Investments, the built-in assistant, Settings) and what the shared layer or lanes A/B use. "Beyond v0.3" was read from `legacy_entry` (`—` means v0.3 had nothing there) and `v04`; "fixes a finding" from `backlog` (a review finding ID, or a BL row that carries one).

### Capability rows (agent, applying ADR-0072)

| ID | Old → new | Reason |
|---|---|---|
| CAP-WS-PALETTE | planned → deferred | v0.3 had none; no finding; ⌘O switcher covers switching. Overrides ADR-0043's "release-blocking despite deferral" (ADR-0043 amendment). |
| CAP-WS-ADOPT | planned → deferred | named by the owner ("adopting folders"); BL-0371 deferred with it. |
| CAP-WS-PORTABILITY-CHECK | planned → deferred | new, no finding; with adoption and external references deferred there is little to report. |
| CAP-WS-EXPORT | planned → deferred | already outside v0.4.0 (ADR-0043 item 1); status corrected. |
| CAP-WS-IMPORT | planned → deferred | same; L10-08 stays open on CAP-DATA-NEWER-REFUSE. |
| CAP-WS-BRING-IN | planned → deferred | serves external references (owner: "external ledgers"). |
| CAP-WS-SYNC-CONFLICT | planned → deferred | new, no finding, v0.3 had none. |
| CAP-WS-COPY-ITEM | planned → deferred → planned (fix round 1) | deferred at hand-off as new with no finding; brought back by the owner (F2 below). |
| CAP-WS-MULTI-ROOT | planned → deferred | its v0.4 form needs in-place adoption and external references; v0.3's behaviour is served by CAP-WS-MULTI-ROOT-COPY. |
| CAP-MIRROR-EXTERNAL | planned → deferred | an outside-tool feature v0.3 lacked; the S0087 stable path stays built; L5-20 stays on two planned rows. |
| CAP-SHELL-RECENTS | planned → deferred | v0.3 had none; no finding. |
| CAP-AI-FINZYTRACK | planned → deferred | a hosted future, already outside v0.4.0 (ADR-0043 item 4); status corrected. |
| CAP-DESK-AUTOUPDATE | planned → deferred | v0.3 had no updater; no finding; decision 2 (platforms at v0.3's level). ADR-0007 and ADR-0012 amended (fix round 1, F3). |
| CAP-SET-UPDATE-CHANNEL | planned → deferred (fix round 1, F3) | goes with the updater; v0.3 had no channel. |
| CAP-QUERY-SQL | planned → cut | the Query screen goes; this row is the screen only, so it is cut whole; the engine stays as CAP-ENGINE-SQLITE, CAP-QUERY-SURFACE and the shared layer's `query.sql`. |
| CAP-QUERY-BQL | planned → cut | the screen's BQL mode; BQL in recipes stays (CAP-ENGINE-BQL). |
| CAP-QUERY-NL | planned → cut | the screen's query builder; the assistant replaces it. |
| CAP-QUERY-RESULTS | planned → cut | the screen's table; its findings stay on other rows. |
| CAP-QUERY-CHART | planned → cut | the screen's chart. |
| CAP-QUERY-SURFACE | planned (note) | stays: the SQL engine under dashboards and the assistant. |
| CAP-UI-NAV | partial (note) | Query leaves the sidebar. |
| CAP-SETUP-EXISTING | planned (capability text and note) | v0.3 used it in place; v0.4.0 copies it in; in place deferred (F1 below). |
| CAP-WS-LEDGER-SWITCH, CAP-WS-MULTI-ROOT-COPY, CAP-WS-MULTI-ROOT, CAP-WS-SHARED-CONFIG, CAP-DATA-ENGINE-JOBS | planned/deferred (notes, fix round 1) | F1's answer cited; MULTI-ROOT-COPY's text no longer names the deferred in-place folder; SHARED-CONFIG points to the kept COPY-ITEM; ENGINE-JOBS drops the deferred BL-0197. |
| 12 new rows with no finding (F7): CAP-WS-ALLOW-AI, CAP-DASH-WIDGET-LIBRARY, CAP-DASH-SQL-OVER-STEPS, CAP-DASH-PARTIAL-RUN, CAP-VIZ-A11Y, CAP-INV-SIMPLE-RETURN, CAP-INV-HOLDINGS-VIEW, CAP-INV-COMPARE-BROKER, CAP-INV-POSITIONS-ADAPTERS, CAP-PRICE-AUTO, CAP-SET-BOOKING-DEFAULT, CAP-APP-OFFLINE | planned (note) | "Pending its lane's design pass (ADR-0072 decision 1)". |
| CAP-WS-REGISTRY | planned (note) | Locate deferred; pin, rename, reveal, forget stay. |
| CAP-WS-UNAVAILABLE | planned (note) | Locate deferred; Retry, Stay, Forget stay. |
| CAP-WS-SETTINGS | planned (note) | its deferred parts named; the rest waits for the Settings design pass. |
| CAP-SHELL-OPEN | partial (note) | file association and drag-and-drop deferred (they open ledgers from outside a workspace); instance lock, forward, CLI, headless port stay. |
| CAP-LEGACY-ADOPT | planned (note) | kept (see below). |

**CAP-LEGACY-ADOPT kept (agent):** ADR-0020 makes Copy adoption the only way a v0.2/v0.3 install comes in, and ADR-0043's gate item 4 (the upgrade matrix from v0.2.2) and INV-26 depend on it. It is how a v0.3 user, the owner included, reaches v0.4.0 with their ledgers, rules and dashboards, so it is parity, not new scope. Only BL-0101 (retire an install, then open its ledgers in place or by external reference) goes beyond parity and is deferred.

**Population (capabilities):** all 343 rows of `design/capabilities.toml` at base, read row by row; 306 planned or partial rows judged (the 7 built, 17 cut and 13 deferred rows unchanged). Out at hand-off: 13 deferred, 5 cut, 8 notes. After fix round 1: still 13 deferred (CAP-WS-COPY-ITEM back to planned, CAP-SET-UPDATE-CHANNEL deferred), 5 cut, and notes on 8 + 5 + 12 rows. Totals after: built 7, cut 22, deferred 26, partial 12, planned 276.

### Backlog rows (agent, applying ADR-0072)

| ID | Old → new | Reason |
|---|---|---|
| BL-0371 | open M2 → post-v0.4 | adoption of a plain folder (owner: "adopting folders"). |
| BL-0197 | open M2 → post-v0.4 | the external-ledger reference (owner: "external ledgers"). |
| BL-0101 | open M3 → post-v0.4 | retiring an install serves only in-place or external opening. |
| BL-0219 | open M11 → post-v0.4 | Windows part done (S0136); the rest is macOS share identity, extra platform depth (decision 2); the refusal stays. |
| BL-0293 | open M7 → post-v0.4 | CAP-MIRROR-EXTERNAL's Windows half. |
| BL-0338 | open M11 → post-v0.4 | belongs with the deferred updater; boot's recover-first covers a manual install. |
| BL-0102, BL-0333, BL-0342 | open (note) | their Locate part is deferred; the rest stays. |
| BL-0311 | open (note) | CAP-WS-BRING-IN's pending line dropped from the intent table. |

Each deferred row cites `ADR-0072` on its row, new since the base, so the deferral check passes (`scripts/check_deferrals.py`). The backlog's §1 Totals count review findings only; no finding row changed, so they are unchanged.

**Population (backlog):** every `open` or `in-progress` row at base, read row by row: 331 (330 open, 1 in-progress): 145 BL rows and 186 review-finding rows. Review findings were not deferred: by the rule, a row that is a finding is in scope (the hosted-only findings were already `post-v0.4`). Out: 6 BL rows `post-v0.4`; 4 BL rows annotated. Done rows untouched.

**Intent table:** `[ledger_writers]` lost the lines for CAP-DESK-AUTOUPDATE, CAP-WS-IMPORT and CAP-WS-BRING-IN, since a deferred row needs none (`scripts/tests/test_intent_table.py`, `LedgerWriters`); CAP-WS-SETTINGS's pending line no longer says it hosts Bring in. Regenerated `intent-table.md`.

### Left for the vertical's design pass (planned, not judged now)
- CAP-WS-CREATE "from settings of <workspace>": new, but it replaces v0.3's one shared `config/` (CAP-WS-SHARED-CONFIG); the workspaces lane decides.
- CAP-WS-TEST-COPY: needed while mutators are unpromoted (ADR-0014); the shared layer's test copies use it.
- CAP-WS-ALLOW-AI: the assistant and MCP design (ADR-0021, ADR-0073).
- CAP-WS-RESUME: fixes L8.M-10; its AI-thread half waits for the assistant design.
- CAP-DASH-WIDGET-LIBRARY, CAP-DASH-SQL-OVER-STEPS, CAP-DASH-PARTIAL-RUN: new, lane B's (ADR-0029); partial runs serve the agent's dashboard preview (ADR-0073 AI priority 2).
- CAP-RECON-ASSISTANT, CAP-AI-ATTACH-INTENT and every CAP-AI-* row: the assistant design.
- CAP-IMP-FX-PENDING (settling pending card alerts): lane A's design pass.
- Every CAP-INV-* and CAP-PRICE-* row, CAP-INV-POSITIONS-ADAPTERS (already outside v0.4.0 by ADR-0043 item 2) and CAP-SET-BOOKING-DEFAULT: the owner's investments discussion comes first.
- Every CAP-SET-* row except CAP-SET-UPDATE-CHANNEL (deferred with the updater in fix round 1): the Settings design pass.
- CAP-APP-OFFLINE: v0.3 already works offline; the row is the acceptance flow that proves it.
- BL-0102's "Open folder…" on a workspace folder, BL-0304 (share spellings) and BL-0198: the workspaces lane.
- BL-0362 (server-only Linux package): the owner's choice of 2026-12-01; platform work decides when.
- BL-0310 (cloud-only file text) and BL-0303 (false `wrong_drive` on exFAT): fixes to what exists, not new depth.

### ADRs with parts beyond parity
- ADR-0007 and ADR-0012 (fix round 1, F3): the updater and its install guard are deferred (decision 2).
- ADR-0017, ADR-0019, ADR-0063: amendment sections name the deferred parts (external references, Bring in, in-place adoption, the portability result; plain-folder adoption, the archive import, Locate; decision 3's rows and Locate/Open folder… as routes).
- ADR-0020: amendment says Copy adoption stays (parity) and only retiring an install (BL-0101) is deferred.

### Process (owner-approved, ADR-0072, ADR-0073; IMP-0104 to IMP-0108)
- PROCESS.md §3 review budget rewritten by weight (IMP-0104): the table gains a Weight column; the old row "Other product code: engine, API, reads, security" splits into Full (security surface) and Light (reads, screens, operations that write no ledger byte and compute no money); the tooling stop rule is kept as tooling's reading of "a false outcome" (the check passing what it promises to refuse, a false fact, a data guard), so step 7's reference to points (1)-(3) still holds. §4's "area review every 5-8 slices" and altitude (2) become "one architecture read per vertical" (it replaces them; the area review before parity stays). Step 4's mutant rule is unchanged: its checks are what Full rows add, and it stays optional on tooling.
- §3 standard way of working (IMP-0105); §3 step 2's mock-up line and ADR-0071 amendment, roadmap §3.3 (IMP-0106); §9 freeze until 2027-01-14 (IMP-0107; 2026-12-03 plus 42 days); §10 clearing writes, ADR-0014 and ADR-0043 amendments, roadmap §3.1 R2a (IMP-0108).
- ADR-0014 amendment (agent reading): with no counts, the per-milestone clearance page has nothing to sign, so it goes with the counts; promotion is the full-rigour slice's landing (shared-layer.md §10 C). Flagged below.

### Owner's answers in fix round 1 (2026-12-03, in session; quoted verbatim)
- **F1:** owner, 2026-12-03, in session, to "How should v0.4.0 open an existing ledger?": "Copy in, keep ADR-0072 (Recommended)", whose option read: "v0.4.0 copies your ledger into a new workspace folder; the original stays untouched. You'd make v0.4's copy your live ledger once you switch. Several root ledgers = one workspace each." v0.4.0 copies an existing ledger in; in-place use is deferred.
- **F2:** asked whether "Copy to workspace…" should stay deferred: "Bring it back", whose option read: "'Copy to workspace…' on a dashboard or rule stays planned for v0.4.0." CAP-WS-COPY-ITEM is planned again.
- **F4:** on who approves a promotion: "One line from you (Recommended)", whose option read: "When a write kind's full-rigour slice lands, I ask you in one line ("promote txn.add and data.undo?") and quote your yes in the journal. About one message per write kind; it's your real ledger. The rubric stays as is." ADR-0014's amendment, PROCESS.md §10, the glossary, roadmap §3.1 R2a and shared-layer.md §8 and §10 C say so; the rubric's "clearance sign-off per kind of edit" is that line.

### For the owner's daily batch
1. BL-0219 deferred: its Windows part is done (S0136); what is left is a share identity for macOS network shares with no drive ID, extra platform depth; such a share stays refused.

Answered 2026-12-03, in session (recorded in S0218): on BL-0219, "keep the network-share refusal."; on the two other calls of this slice, CAP-DESK-AUTOUPDATE and CAP-MIRROR-EXTERNAL deferred, "Okay to both."

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test: none added or changed (docs only).
- Self-mutation: not applicable (no check).
- Population: capabilities 343 rows in, 306 judged, 13 deferred, 5 cut, 8 annotated; backlog 331 open or in-progress rows in, 6 deferred, 4 annotated (tables above).
- Process slip: one small run of `scripts/tests/test_intent_table.py` (17 tests) was made before the load-rule wait, to confirm the intent-table fix; it is not reported as a gate.

## Verifier
- Round 1, head 844e517e: PASS WITH FINDINGS, no High (4 Medium, 3 Low). Repros: the orchestrator's scratch `s0215_repro.sh` (read-only). Fix round 1 at 06041d0d (docs only, no fresh round: review row "Docs only"; the orchestrator accepted it). Rows: the slice put no backlog row `in-progress`, so landing marks none done; roadmap §1 "Next actions" item 1 was marked done at hand-off.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | e | v0.3 used an existing ledger in place, so CAP-SETUP-EXISTING promised what v0.4.0 defers. Owner chose copy-in; row texts and notes reworded and the answer cited (above). |
| F2 | Medium | e | Deferring "Copy to workspace…" left v0.3's shared rules and dashboards with no way across workspaces. Owner: "Bring it back"; row planned again, ADR-0063 amendment corrected. |
| F3 | Medium | d | The updater was deferred but ADR-0007 and ADR-0012 still decided it, and CAP-SET-UPDATE-CHANNEL stayed planned. Both ADRs amended; the channel row deferred. |
| F4 | Medium | d | With the clearance page dropped, nothing said who approves a promotion. Owner: "One line from you (Recommended)"; ADR-0014 amendment, PROCESS.md §10, glossary, roadmap and shared-layer.md reworded. |
| F5 | Low | d | Stale references (glossary Clearance, "before each clearance", shared-layer §8/§10 C, CAP-DATA-ENGINE-JOBS's BL-0197, MULTI-ROOT-COPY wording). All fixed. |
| F6 | Low | d | Two additions beyond the ADRs: "a feature is done" (ADR-0073 says a vertical) and a brief citing the Reviews section. The first now quotes ADR-0073; the second is removed. |
| F7 | Low | d | New rows with no finding and no lane were left planned with no mark. Each gets "Pending its lane's design pass (ADR-0072 decision 1)"; the ADR-0043 amendment says so and no longer claims all four ADR-0043 deferrals are `deferred` rows. |

## Retro
- Build about 75 min, fix about 30 min, 1 verifier round, findings 0H/4M/3L. Cheaper gate: a row-by-row deferral would have caught F1 and F2 if its brief had read each v0.3 capability's `legacy_entry` code (in place vs copy, shared `config/`) before judging the v0.4 form. Process checks: deferrals 0 catch / 0 false positive; capabilities 0 / 0; generated 0 / 0; invariants 0 / 0; retired terms 0 / 0; push gate 0 / 0; meta-tests 0 / 0 on committed trees (the Stop hook's run of the intent table's `LedgerWriters`, which refused `[ledger_writers]` lines for deferred rows, was on an uncommitted tree and is not counted, IMP-0093; it was a real catch).
- Daily batch: S0215 landed: 13 rows deferred, the Query screen cut, review weight by kind, writes promoted on your one line; BL-0219 (macOS share identity) deferred.
