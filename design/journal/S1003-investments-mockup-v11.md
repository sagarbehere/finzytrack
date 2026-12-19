# S1003: the Investments mock-up v11 in the repo

## Brief
- Goal: commit mock-up v11 of the Investments design, which the owner accepted (owner, 2026-12-16: "It's fine. No more changes suggested"), so the agents that build these screens open the accepted boards (IMP-0122, IMP-0127). Copy the private archive's v11 `mockup.html` over the committed v10 in `design/specs/verticals/assets/I-investments/`; rewrite that folder's README (v11 is the accepted mock-up; v10's list of differences from the text goes; any difference still left is stated); update the design's Status line, quoting the owner; and correct the design's example toasts whose "changed" count is stale ("changed 41" for Bring in's 41 paired bank transactions, of which the save edits 11; the same shape in Add history's "changed 38"), to the count and words v11 draws (conventions §6: counts come from the plan, in its words: added, changed, deleted, "balance check written").
- Vertical design: `design/specs/verticals/I-investments.md` (Status; §5b Bring in's toast; §6c Add history's toast; B.4's `inv.events` row; the S-U2 amendment list) and `S-U2-changes-activity.md` (the "What" row's Investments summaries).
- Implements: IMP-0127 (accepted mock-ups in the repo), ADR-0071 (the mock-up pick, recorded in the design).
- Capabilities: none changed.
- Invariants touched: INV-23 (the mock-up is invented data only; no home path, no real name), INV-24 (the archive is read only; nothing written outside the checkout), INV-19 (docs agree with each other).
- Kind: docs only.
- Risk class / lane: Low / light (PROCESS.md §3 review table, "Docs only": verifier on facts and doc consistency, no fix round).
- Acceptance checks (fail on the base 5bce7b3b, pass after):
  - `grep -rn "changed 41\|changed 38" design/specs` finds nothing (base 5bce7b3b: 8 hits in two files);
  - the committed `mockup.html` is byte-equal to the archive's v11 (`cmp`), its heading says version 11;
  - `python3 scripts/privacy_scan.py design/specs/verticals/assets/I-investments/mockup.html` is clean, and a grep for home paths, outside URLs and scripts in it finds nothing;
  - the README names v11 and the owner's words of 2026-12-16, and keeps no v10 difference list.
- Expected doc impact: the design and S-U2 text above; the asset README; the v10 mentions in `specs/verticals/README.md` (row I) and `specs/roadmap.md` (Investments). No user docs, no ADR (the toast wording follows conventions §6 and the accepted boards; no new decision).
- Neighbours: none (no mechanism).
- Open questions: none.

## Decisions
- No PNGs are committed: v10's commit (S0339) put only `mockup.html` in the folder, and the board check opens the page in a browser; the PNGs are the archive's renders of the same page. (agent)
- The Bring in toast takes board 4's text verbatim, "Brought in 4 funds: 412 transactions added · 11 bank transactions and 1 open date changed · 4 balance checks written · 4 prices kept" (landing: "4 prices added", verifier F1): it is the design's own example (4 funds, 412 transactions, 41 paired bank transactions), and board 4's Show them list puts 30 of the 41 under "already on the transfer account, nothing changes", so the plan changes 11 bank transactions and moves 1 open date (the summary's "Moves 1 open date"). The orchestrator's "changed 11" is that count; the board also names what was changed, in the plan's count words (conventions §6), which the bare "changed 11" did not. Source: the archive's `mockup-v11-applied.md`, "Choices made" and UX check D4, checked against the v11 page's text. (agent)
- Add history's toast takes board 24's form with the design's own example numbers (Lotus Flexi Cap Fund: 61 transactions, 38 paired, 2 open dates, 1 starting lot, 2 sales): "61 transactions added · 38 bank transactions and 2 open dates changed · 1 starting lot deleted · 2 sales' gains changed", this slice adding, as a new example fact, that none of its 38 was already on the transfer account (one that was is only matched and not counted), so 38 is the plan's changed count; the base gave no split of the 38 (verifier F2). "from your CAS" goes, as on boards 4 and 24. (agent)
- Other toast and Activity summaries whose punctuation differs from v11's count-word form (Correct cost…'s ". 1 sale's gain changed", Reconcile's ", " and closing full stop, "Updated 14 prices") are left as the text has them and listed in the README as differences, the text winning: the brief is the stale count, and a repo-wide toast form is a conventions §6 change for the owner's batch, not a copy slice. Reported to the orchestrator. (agent)

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Base 5bce7b3b. Checks that accept, tag or refuse: none added or changed (docs only). The acceptance checks above, run on the base: 8 stale-count hits, `cmp` differs, the v10 heading; after: 0 hits, `cmp` equal, heading "version 11", privacy scan 0 findings, no home path, outside URL or script in the page; the proper nouns v11 adds over v10 are all UI words (no person or institution).
- Self-mutation: not applicable (no check).
- Population: every "changed N" toast example in `design/specs` (grep `changed [0-9]`, `from your CAS: [0-9]`): I-investments lines of §5b, §6c, B.4 and the S-U2 amendment list (6 strings), S-U2's "What" row (2). Every place that named v10 as the current mock-up (grep "mock-up v10" outside journals and the design's history): the verticals README row, the roadmap's Investments line, the design's Status; `conventions.md` §6 and the design's history name v10 as the board the owner read then, and stay.

## Verifier
- Round 1, head cc8463bc: PASS WITH FINDINGS. Attacks: 7 (byte equality, stale counts on base and head, every toast figure recomputed, §6 count words, README differences board by board, doc consistency, privacy).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | d | "4 prices kept" (board 4's word) breaks conventions §6: the save adds the prices, and "kept" means left unwritten. Fixed to "4 prices added" in I-investments (3) and S-U2 (1); the README lists board 4's "kept" and board 12's "Keeps 5 prices" as board-only wording. |
| F2 | Low | d | The journal said the base stated Add history's 38 split; this slice added it. Decision reworded. |
| F3 | Low | d | The text's "Agree 3 of 4 holdings" counted the cash as a holding; corrected to board 13's "Agree 2 of 3 holdings · the cash", with the reason. |

## Retro
- Build 40 min, fix 10 min, 1 verifier round, findings 0H/1M/2L. Cheaper gate: a board's word copied verbatim must still pass conventions §6's count words; check each copied toast against §6 before the hand-off. Process checks: verifier doc check 3 catch / 0 false positive.
