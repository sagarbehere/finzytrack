# S2004: Reconcile's From AI reads with the AI Assistant (records)

## Brief
- Goal: commit, on `lane/accounts`, the AI Assistant design's amendments that belong to this lane, as the AI Assistant design's joint read gives them (its Part 2, section "On `lane/accounts`", items 1-9; its Part 3 row for `lane/accounts`): Reconcile's From AI tab gets **Read with AI**, which fills the normal Reconcile screen for you to check, and you press Reconcile; the window saves. Owner, 2026-12-19, in session: "B", to the option "'Read with AI' fills the normal Reconcile screen, and you review and press Reconcile" (the AI Assistant design's Q3, "Reconcile From AI").
- Vertical design: `design/specs/verticals/A-accounts.md`: the "Jobs" intro, §3 From AI, "The AI path", B.4's stage table, UI4a, UI4e, the mock-up list's item 6, the reviews rows MR3-15 and UX-D23.
- Implements: the owner's Q3 answer; ADR-0076 (its amendment of 2026-12-19 is committed on `next`, not here).
- Capabilities: CAP-RECON-STATEMENT, CAP-RECON-MCP (unchanged rows); CAP-RECON-AI-READ is cited by the new §3 text and is added to `capabilities.toml` on `next` (the joint read's Part 2.1), reaching this lane at its next merge of `next`.
- Invariants touched: none (records only; INV-13's wording in "The AI path" is unchanged in meaning).
- Kind: records (design text and a backlog row); no code.
- Risk class / lane: Low / light (docs push mode).
- Acceptance tests: none (no behaviour); the record gates (check_invariants, check_capabilities, check_generated, check_deferrals, meta-tests).
- Expected doc impact: `A-accounts.md`, `backlog.md` (BL-2003), this journal.
- Neighbours: the same decision's other halves are committed elsewhere: ADR-0076's amendment, shared-layer §4.4, conventions §1/§4/§6, I-investments, capabilities rows and BL-1068/BL-1069 on `next`; nothing of theirs is written here (shared-layer §7.2).
- Open questions: none (the joint read's Part 4: none).

## What changed
- `design/specs/verticals/A-accounts.md`: the joint read's items 1-9 applied, each old text matched exactly once before replacing (a script asserted the count):
  1. "Jobs" intro: From AI names the AI Assistant filling this screen and another AI app reconciling in its own chat.
  2. §3 From AI: Ask AI Assistant (a hand-off to the chat) replaced by **Read with AI ⌘↵** over its drop area: a job with Cancel (`reconcile.statement.fill_from_ai`), the dates and closing to check with UX-D23's words, Compare, the normal main screen, Reconcile; Who: You; failures change nothing; disabled with conventions §1's line when no provider or AI is off.
  3. §3 From AI: UX-D24's sentence names another AI app (and the AI Assistant's chat, which asks "Looks right?" first); MR3-15's "Reconcile… again" sentence moved after "then tells you in its own app, with the Activity link."
  4. "The AI path": an AI tells you what it intends and asks "Looks right?" before applying (ADR-0076 amendment of 2026-12-19).
  5. B.4: the new row `reconcile.statement.fill_from_ai` (L-assistant AS6c; window only) after `reconcile.statement.stage`.
  6. UI4a: From AI keeps the drop area and the request to copy; Read with AI comes from L-assistant AS6d.
  7. UI4e: "another AI app finishes".
  8. Mock-up list item 6: Read with AI drawn by L-assistant's accepted board 12.
  9. Reviews: MR3-15 "Superseded for the AI Assistant"; UX-D23 "Revived" for Read with AI only.
- `design/backlog.md`: BL-2003 (Part 3's proposed text; 2003 was free on `next`, `lane/import` and `lane/accounts` at `git fetch` time), its Ref adding `S2004`.

## Decisions
- Every old text matched the file as it stands at 72dd8f3d; no wording was adapted. Two placements needed a choice (agent): (a) item 9's MR3-15 anchor `| §3 From AI; board 6 |` occurs twice (MR3-15 and MR4-24), so the replacement was anchored on MR3-15's own text before it; the inserted sentence lands at the end of MR3-15's last cell as the joint read says. (b) Item 9 says only "insert" for UX-D23, without a cell: it went into UX-D23's disposition cell, right after its "Superseded by [MR2-14]" sentence, so the revival sits beside what it revives.
- Left unchanged (agent): the older review rows MR19 and UX-D6 still say "Ask AI Assistant"; they record what was decided then, and the joint read amends only MR3-15 and UX-D23. The "Capabilities" Cited list keeps CAP-RECON-ASSISTANT and does not add CAP-RECON-AI-READ, since that row is written on `next` (J-L11) and is not on this branch yet.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed (records only).
- Self-mutation: not applicable (no check).
- Population: none claimed.

## Verifier

## Retro
