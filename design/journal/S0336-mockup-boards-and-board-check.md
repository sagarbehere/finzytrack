# S0336: accepted mock-ups in the repo (Transactions' boards) and the board check for UI slices

## Brief
- Goal: the agents that build screens can see, and are checked against, the mock-ups the owner reviewed. Owner, 2026-12-14, in session: "Given that I have spent so much time reviewing the mock ups, make sure that the UI implementing agents can see the mock ups.. it'd be a pity of they end up creating UIs that look different from the mock ups I spent time reviewing." Clarified the same day: "Okay, note that the screenshots of the implementation need not be exactly the same as the mock ups. I know the mock ups have some limitations because they don't use the exact same UI widgets and data etc."
  1. Transactions' accepted mock-up (claude.ai artifact FfacXVjYGpTHWnptRi85Ei, version 13; also the visual language's grid reference) copied to `design/specs/verticals/assets/A-transactions/` (ten boards, `canvas.json`, a README); the design and the visual language point at the copy, the artifact kept as the origin. Closes BL-0527.
  2. The board check: PROCESS.md §3, `.claude/agents/implementer.md`, `.claude/agents/verifier.md`, IMP-0127.
  3. BL-0633: UI1a's Accounts screen compared with its boards by UI1b's verifier after `lane/accounts` merges `next`.
- Vertical design: `design/specs/verticals/A-transactions.md` (its Mock-up line only).
- Implements: IMP-0122 (the accepted mock-up committed beside its design); the owner's request above.
- Capabilities: none.
- Invariants touched: INV-23 (the boards are public; demo data only; privacy scan still runs on them), INV-19 (docs and pointers in step).
- Kind: records (docs, the staged-file guard's exemption list, agent instructions); no product code. Review row: docs only, plus a two-path loosening of a privacy guard; landed by the orchestrator's instruction as a records commit, as the Accounts mock-up's exemption was (98ec4414), with no verifier round.
- Risk class / lane: Low / light.
- Acceptance tests: `scripts/tests/test_check_staged.py` `test_the_exempt_paths_are_exactly_the_approved_ones` (pins the list; red at 871314ac with the new list, green after); `check_staged.py --paths` on the eleven files (refused two before the exemption, passes after); `privacy_scan.py` on them (0 findings).
- Expected doc impact: PROCESS.md §3, IMPROVEMENTS.md (IMP-0127), the two agent files, A-transactions.md, visual-language.md, verticals/README.md, backlog (BL-0527 done, BL-0633 new). No user docs.
- Mechanism questions: not a mechanism; the exemption is two exact paths, no new rule.
- Open questions: none (see Decisions on the class wording and on the loosening).

## Decisions
- Slice ID S0336: S0332-S0335 are taken (`git log --all`). IMP-0127, not 0126: `lane/import` already holds an IMP-0126 (INV-06's binary double); it arrives with that lane's merge. BL-0633 is the next free row on every branch. (agent)
- Only the two files the statement sniff refused are exempted: `Account.dc.html` (board 6's invented register rows: Acme Ltd, Corner Bakery, Landlord, ...) and `canvas.json` (a false positive: the canvas notes' inventory ranges such as "1.11-1.15" read as dated amounts). The other eight boards pass the sniff and stay fully checked. OFX markers, the name and binary rules and the privacy scan still apply to all eleven. The owner's quote above is the approval the orchestrator relayed with its plan; the loosening has no inbox note of its own, unlike the Accounts one (agent, on the orchestrator's plan; flagged in the report).
- The boards load the artifact's runtime `./support.js`, which is not copied: the boards are static (no template bindings; the one `{}` in board 3 is literal text), and a headless render of boards 1 and 6 without it shows the full board. Fonts fall back to the system font offline. Recorded in the assets README. (agent)
- PROCESS.md's "mockup.html, the self-contained HTML only" now also names the canvas form (one page per board, `canvas.json`, a README), since Transactions' artifact is one. (agent)
- Finding classes in the board check: the orchestrator's plan said "class d unless it drops information or a control, then class e or higher". Classes are kinds, not a severity scale ((e) is "other"), so the rule reads: (d) for labels and wording, (e) for the other differences, at least Medium when information or a control is dropped, and (a) or (b) when a difference misstates an outcome or a number. (agent; flagged in the report)
- The comparison is of what the screen offers and how it is organised, not pixels, worded from the owner's clarification as the orchestrator relayed it: findings are a missing or extra information element, control, value or state; a different arrangement of regions or order of the common path; different labels or wording; a different keyboard path. Not findings: the real widget library, real or demo data, fonts, exact spacing, sizes or colours within the visual language, and deliberate differences in the design text (the text wins). (owner, 2026-12-14, quoted above)

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: `STATEMENT_SNIFF_EXEMPT` gains two exact paths → `test_the_exempt_paths_are_exactly_the_approved_ones` (any added or changed path fails); the existing exemption tests (OFX markers, other rules, privacy scan, case and neighbour paths still refused) are unchanged and cover the new entries by the same code.
- Self-mutation (privacy guard): plan in the session scratchpad; 2 tried, 2 killed (a third board exempted; a lower-case twin path).
- Population: the eleven files of the artifact's export (ten boards in `canvas.json`'s `order`, plus `canvas.json`); all copied, two exempted.

## Retro
- Build 35 min, no verifier round (records), findings 0. Cheaper gate: none. Process checks: check_staged 1 catch (Account board, invented rows) / 1 false positive (canvas.json inventory ranges).
