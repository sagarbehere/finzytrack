# S0218: the owner's decisions of 2026-12-03 into design/ (docs only)

## Brief
Written at base 1fa4d163 before any edit (PROCESS.md §3 step 2), after `orient` on CAP-TXN-DELETE, CAP-DOC-TXN, ADR-0038, the transaction table and direct save; ADR-0038, ADR-0072 decision 4, ADR-0073, shared-layer.md (all of it), visual-language.md §5-§10, roadmap §1, the verticals README, the S0215 and S0217 journals and the lane-worktree inbox note were read.

- **Goal:** record in `design/` what the owner decided on 2026-12-03 in session and is not yet there: the Transactions vertical's design (Part A, the v0.3 inventory of 249 items, the ten fixes S.1-S.10, proposals D1-D19 as the owner amended them, the approved mock-up), direct save for the window and for agents, the totals rule, the band and bell rule, one table component with two modes, Query leaving the sidebar in S4, activity clearing, the Settings lane's accepted improvements, the answers on CAP-DESK-AUTOUPDATE, CAP-MIRROR-EXTERNAL and BL-0219, the lane-worktree answer ("option 2") with the correction of shared-layer §7.3, and the Beancount crash dialog as a stated limit. Source: the orchestrator's list of the owner's words (session scratchpad, not committed); every quote below is copied from it.
- **Vertical design:** this slice writes it: `design/specs/verticals/A-transactions.md` (Part A and the Reviews; Part B is left for S4's brief and lane A's first UI slice) and its appendix `A-transactions-v03-inventory.md`.
- **Implements:** ADR-0072 decision 4 (the vertical's one design pass, now closed); ADR-0073 decision 3 (amended by a note); ADR-0038 (amended); shared-layer.md §4.4, §5, §6, §7.3, §8, §9, §10.
- **Capabilities:** new CAP-SET-ACTIVITY-CLEAR; amended CAP-TXN-DELETE, CAP-DOC-TXN; the owner's answer quoted on CAP-DESK-AUTOUPDATE and CAP-MIRROR-EXTERNAL; pointers to the design on the Transactions rows whose text the design changes (CAP-TXN-GRID, -SAVE, -QUICKFIND, -SUMMARY, -STATUS, -KEYBOARD); the Settings lane's improvements on CAP-SET-TABS.
- **Invariants touched:** none changed. INV-13 is unchanged (agents still apply by an explicit `changes.apply` naming the plan); INV-23 (no private data: the inventory cites legacy code lines only; the mock-up's figures are invented); INV-19 (docs in step).
- **Kind:** docs only. **Review row:** Light, "Docs only": one verifier round on facts and doc consistency, started by the orchestrator. **Risk class / lane:** Low / light.
- **The bytes it protects:** none (no code).
- **Mechanism questions (IMP-0065):** not applicable: no mechanism is added or hardened. The lane-worktree guard change the owner chose is S0217's code, not this slice's.
- **Neighbours (IMP-0100):** not applicable (no mechanism).
- **Dependencies added:** none.
- **Acceptance tests:** none (docs only). The gates: meta-tests, `check_invariants.py`, `check_capabilities.py`, `check_generated.py` (capabilities.md regenerated), the retired-terms check through the meta-tests and the push gate.
- **Expected doc impact:** the files above, plus PROCESS.md §11 (one stated-limit line), `design/specs/visual-language.md` §5, §7 and §10, roadmap §1, backlog BL-0219, the inbox note moved to `answered/`, the S0217 journal's pointer to it, the S0215 journal's daily-batch answers. No IMPROVEMENTS entry: no process statement changes (PROCESS.md §11's line states a limit; ADR-0038's amendment is product).
- **Open questions:** none blocking; see Decisions.

## Decisions
- **The design file is `design/specs/verticals/A-transactions.md`** (agent): the README's `<milestone>-<slug>` with the lane's letter, since the re-plan orders work by lanes; the README says so in one clause. The 249-item inventory is a sibling file, converted from the inventory page's HTML with its numbering (sections 1-10, 249 items, and section S, the ten fixes); the counts are asserted by the conversion script (session scratchpad).
- **The reviewer's report** was read from the design reviewer's own hand-off in the orchestrator's session (19 proposals, D1-D19); its one-line summaries and costs are in the design's Reviews. The owner's v0.3 screenshots it saw are not described.
- **What the owner's answers amend in D1-D19**, each from the owner's words: D1's "Review and save" becomes direct save; D2 keeps "#", gives Narration and Currency their own columns, takes grid variant B and replaces its ⋯ column by the ⋯ on the row; D10 keeps v0.3's preview dialog and drops the ‹ › viewer; D18 waits. The mock-up board 1 still has a visually hidden "Actions" header; the owner's "Yes to the ⋯ menu." is recorded as the rule.
- **Two facts read from the approved mock-up, put in Part A's open items for Part B** (agent): board 1's footer groups totals by top-level account without an account filter, which `transactions.totals` (shared-layer §5, `[{commodity, total}]`) does not yet return; how the window's direct save calls preview and confirm is not designed. Neither is decided here.
- **Direct save in ADR-0038** (agent wording of the owner's answer): the window may combine preview and confirm when there is nothing to acknowledge and every changed row is on screen, deletes included (board 5's "Saved 42 transactions. 2 removed. Undo"). Agents keep two calls (INV-13 unchanged); the owner's "same rule" is the MCP instructions in shared-layer §4.4.
- **The band and bell** show only agent changes that broke a reconciled balance (the owner's "Yes, this is okay."); shared-layer §3.4's line and §6's Activity row say so. A window save that would break one opens the review first, so it never needs the band.
- **CAP-SET-ACTIVITY-CLEAR** (agent): M10 like the other Settings rows, `writes = "config"` like the other machine-local state rows (CAP-SET-NOTICES), `release_blocking = "no"`: it is beyond v0.3 and the trail is already bounded by its retention; the owner's words did not make it release-blocking. Flagged for the verifier.
- **Pointers on six Transactions rows** (agent, beyond the two rows the request named): CAP-TXN-GRID, -SAVE, -QUICKFIND, -SUMMARY, -STATUS and -KEYBOARD said things the approved design changes (the Balance column dropped, "acts only on visible rows", Alt+←/→); each gets one sentence pointing to the design, so the capability map does not contradict it (INV-19). CAP-TXN-DELETE's capability text now names both v0.3's and v0.4's behaviour.
- **The Settings lane's improvements** are on CAP-SET-TABS (the lane's first row) with the owner's words, and roadmap §1's "Later lanes" points there.
- **Lane worktrees:** the inbox note is answered and moved; shared-layer §1.7 and §7.3 now state what the guards refuse and that nothing confines an agent to its checkout; §10's overflow row is corrected; the owner's setup commands are quoted as run. No guard code (S0217's).
- **The copy model** of 2026-12-03 ("v0.3 stays daily; disposable copies; at the switch the v0.4 workspace becomes the live ledger and INV-24 extends to it, with the owner's approval then") had no record; roadmap §1 gets one line. Its INV-24 part was done in S0216.
- **PROCESS.md §11** gets one stated limit for the Beancount crash dialog; it adds no rule, so no IMPROVEMENTS entry (PROCESS.md §9 "Records"). No other process statement changed.
- **Not changed:** shared-layer §9 Q6 ("Looks right" key) stays open, for the S4/S9 mock-up; INV-13 and every invariant.

- **Fix round 1 (agent):** board 1's Metro Transit row (49.00, no posting of 50.00 or more) does not meet its own "Amount ≥ 50.00 (either sign)" chip under per-transaction filtering either, so it is not evidence for that rule, contrary to the round's note; Part A says the board's sample rows are illustrative and the rule is the text (v0.3's 7.18 is the evidence). F2 also gained CAP-TXN-DELETE's "confirm with Cancel focused" replaced (the verifier's question (a)).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed (docs only).
- Loosening mutants: not applicable (no check).
- Population: the inventory claims to cover v0.3's transaction table: 249 items in 10 sections (24, 25, 25, 41, 31, 23, 33, 14, 20, 13) plus 10 in section S, from the inventory page built from about 45 files at `legacy-final` (the mobile card list left out); the conversion asserts each section's count equals its stated count and the total is 249. The proposals: 19 in, 19 in the Reviews table.

## Verifier
- Round 1, head 042d6844: PASS WITH FINDINGS, no High (1 Medium, 5 Low). Fix round 1 (docs only, no fresh round: review row "Docs only").

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | b | `transactions.totals` left undefined against board 1's footer (repro: the orchestrator's `s0218_totals_repro.py`). **Orchestrator's decision:** filters select transactions (v0.3 7.18); the result is `{by_root, account \| null}`; `account` only with an account filter (the drill-down headline); Decimal, Beancount as oracle; S-Q builds it at Full before S4. shared-layer §5 and §8's S-Q row, A-transactions Part A's footer and finance meaning. |
| F2 | Low | d | Five more Transactions and Import rows lacked the design pointer: added on CAP-TXN-QUERY, -DEEPLINK, -SELECT, -METADATA and CAP-IMP-DEDUPE. |
| F3 | Low | d | Two labels for the review button: now "Save with N warnings ⌘↵" in shared-layer §2.4 item 5 and §6 and in Part A; `changes.apply` stays the operation's name. |
| F4 | Low | d | A wrong `guards.py` line cited, and §7.3 silent on whose hooks run: the symbol is cited; §7.3 says the session's project folder's hooks run (`$CLAUDE_PROJECT_DIR`), and that the chosen route is agents from the main session in lane folders added with `/add-dir` (the owner's, 2026-12-03), one session per worktree the alternative. |
| F5 | Low | d | The UX review's head: `next` at 243e18d2, from the commit time (13:58) and the review's run (14:00-14:05, same day), recorded after the fact. |
| F6 | Low | e | `n` meant both "new transaction" and Import's "next to review": the key map states Import's override (a new transaction there is the Manual tab's or `⇧N`). |

- The verifier's questions, answered in Part A as constraints for Part B: (a) INV-16: a delete only marks rows in the draft, so no confirm at the delete; Discard and the review dialog keep safe focus; CAP-TXN-DELETE amended. (b) "Not on screen" = rows the draft changes outside the loaded pages; a loaded row scrolled out of view counts as seen.

## Retro
- Build about 70 min, fix about 25 min, 1 verifier round (head 042d6844; fix round 2c74fe00, the landing's parent), findings 0H/1M/5L. Cheaper gate: F1 would have been caught if the brief had checked every number on the approved boards against the operation that feeds it (board 1's footer against §5's output shape). Process checks: capabilities 0 catch / 0 false positive; generated 0 / 0; invariants 0 / 0; retired terms 0 / 0; push gate 0 / 0; meta-tests 0 / 0. No backlog rows were put in progress, so none are marked done.
- Daily batch: S0218 landed: the Transactions design (Part A, 249-item inventory) and direct save are in design/; `transactions.totals` is defined (whole-transaction filters, per-root totals plus the account headline); shared-layer §7.3 now says nothing confines agents to their worktree.
