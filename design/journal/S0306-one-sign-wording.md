# S0306: one sign wording for every account kind in Activity

## Brief
- Goal: BL-0520 (owner, 2026-12-12: "One wording for all (Recommended)"). The built words for a broken reconciled balance (ChangeView's strip on a change's page, in ProposalReview and in the Undo preview; the Activity band and bell) stop reading a direction from the account's kind. One sentence for every kind, from the figures as stored, the gap said as the signed change the ledger needs (A-accounts v2, UX-D8, owner: "Signed "needs" (Recommended)"; MR14, owner: "never, ever assume that all numbers of a particular account have a particular sign. e.g. Income being always negative"). The net-effect pill key is cut to its first sentence.
  - Strip (after this change, so true before a save too, BL-0470): "Liabilities:Card at the end of 2026-11-30: the statement says −1,240.00 (your ledger agreed); after this change your ledger has −1,340.35: to agree, it would need +100.35 EUR." (neighbour-changes v2 §4 item 3, verbatim).
  - Band: "… Liabilities:Card at the end of 2026-11-30: to agree, your ledger would need +100.35 EUR" (same source).
  - Key: "+ means the balance goes up, − means it goes down."
  - The figure is statement minus ledger, the negation of the server's `off_by` (after − statement): a sign flip of the written decimal, no arithmetic (EP-23).
- Vertical design: `design/specs/verticals/S-U2-changes-activity.md` Part A "ChangeView" items 1 and 3, "The band", "Finance meaning" (their words change here); the wording source is the Accounts design v2 (UX-D8, MR14) and its neighbour change list §1 items 4b-7 and §4 item 3.
- Implements: conventions §3 amendment (A-J18, JA-1, JA-19 as amended by MR14 and UX-D8), only the parts these words use: the "needs" figure carries "+", the gap entry, the no-meaning-from-a-kind's-sign rule; the amount-field parsing and Effect-column parts come with the Accounts records pass.
- Capabilities: CAP-AI-PROPOSALS (the words), CAP-ACTIVITY rows that quote them (checked at docs time).
- Invariants touched: INV-18 (no colour-only signal; unchanged), INV-12 (pure words function), INV-23 (invented figures in tests).
- Kind: product code (shipped), UI words. Risk class / lane: Light / light (no ledger byte written, no money computed: the figure is the server's `off_by` with its sign turned).
- Mechanism questions: no mechanism added or hardened (words only), so "which real setup / can a policy forbid it" and "two fix rounds before" do not apply; the words family (S0263, S0300) had fix rounds on wording, which this slice removes rather than extends.
- Scope decision (agent): the server's `sense` field (`app.domain.accounts.sense_of`, on `changes.get`'s and the `Proposal`'s broken balances) exists only to pick the kind-based words. With those words gone it would be a dead field that tells an AI client "owed" for a Liabilities account, the very assumption MR14 forbids. It is removed end to end (backend models, `sense_of`, the generated API, the frontend type and gallery fixtures). `account_kind` on `changes.get` stays (a fact, not a sign meaning).
- Acceptance tests (written first, failing on the base): `tests/unit/components/change/balanceWords.test.ts` (one sentence for Assets, Liabilities, Income, Equity, with no kind: the same shape; "+" when the ledger is short, "−" when it has too much; must not pass: "owe", "in credit", "off by", "has less/more", a figure without its sign); `tests/unit/features/activity/alerts.test.ts` and `tests/unit/app/activityAlerts.test.ts` (the band); `tests/unit/features/activity/changeDetail.test.ts` (strip and key); `tests/unit/features/changes/proposalReview.test.ts` (strip before a save); `e2e/gallery/activity.spec.ts` (the band in the browser); backend: `changes.get` and the `Proposal` carry no `sense` (`tests/changes/test_apply_operation.py`, `tests/transactions/test_add_operation.py`).
- Expected doc impact: conventions §3; S-U2 Part A lines on the strip, the key, the band and Finance meaning, its As-built notes; the generated API; BL-0520's row. No user docs yet (light lane, milestone end). No ADR (the owner's picks are quoted in the conventions entry; the neighbour list says an ADR is optional).
- Neighbours (words only, no new mechanism): (2) the same text on other screens: ChangeView (Activity detail, ProposalReview, Undo preview: one component, `breakRest`), the band and the bell (`alerts.ts`, one function); the Accounts page's own "needs" words are not built yet. Each named test above covers one. (1) and (3): unchanged ways in; nothing new must stay silent.
- Keyboard-only flow: unchanged (no control added or moved).
- Dependencies added: none.
- Open questions: none (the owner answered both picks on 2026-12-12).

## Decisions
- "would need", not "needs", in S-U2's words (agent, following neighbour-changes v2 §4 item 3 verbatim): every S-U2 sentence is about "after this change" so that it is true before a save (BL-0470); the Accounts page's present-tense "needs" is about the ledger as it is.
- A zero difference (all digits zero; unreachable for a failing check, kept from S0300 r1 F5) is drawn with no sign, as `formatAmount` draws any zero (conventions §3).
- `sense` removed from the wire (Brief, "Scope decision").

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed. The slice changes words and removes a response field; the must-not-pass shapes of the words are pinned in `balanceWords.test.ts` (the server's `off_by` sign kept, a magnitude with no sign, any kind word: "owe", "in credit", "off by", "has less/more", "higher/lower", "earned"; "+0.00"), `alerts.test.ts` (the band, same shapes) and the backend's `test_no_broken_balance_says_a_sense_from_its_kind` and `test_s0306_a_broken_balance_says_no_sense_from_its_kind` (no `sense` on `changes.get` or the `Proposal`).
- Self-mutation: not applicable (no check guarding ledger data, finance results, privacy or security; the gap figure is the server's number with its sign turned, pinned by the tests above).
- Population: the built places that drew the per-kind words, found by behaviour (every caller of `balanceWords` and every reader of `sense`, `git grep` over `frontend/src` and `backend/src`): `ChangeView.vue` (`breakRest`, which ProposalReview and the Undo preview draw through), `alerts.ts` (band and bell), `NetEffectPills.vue` (key); servers: `changes.get` (`RecordedBreak`), the `Proposal` (`BrokenBalanceItem`). 5 in, 5 changed; 0 readers of `sense` left.
- Words before → after:
  - strip: "… the statement says you owe 1,240.00 (your ledger agreed); after this change your ledger says you owe 1,340.35: off by 100.35 EUR, your ledger says you owe more." → "… the statement says −1,240.00 (your ledger agreed); after this change your ledger has −1,340.35: to agree, it would need +100.35 EUR."
  - band: "Liabilities:Card at the end of 2026-11-30, off by 100.35 EUR, your ledger says you owe more" → "Liabilities:Card at the end of 2026-11-30: to agree, your ledger would need +100.35 EUR"; with no numbers ", no longer agrees with the statement" → ": your ledger no longer agrees with the statement".
  - key: "+ means the balance goes up, − means it goes down. On a card or a loan, − means you owe more. On income, − means you earned more." → "+ means the balance goes up, − means it goes down."

## Verifier
- Round 1, head 28d1ab6d: PASS WITH FINDINGS (Light, not raised). Attacks: the figure's sign recomputed from `off_by`'s definition, both signs, zero, null figures, the first calendar day, INR grouping; every reader of `sense`; the contract and generated types; the conventions and S-U2 text.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | c | No test pinned the Undo preview's strip, the one built path with the ledger above its statement. Added `undoHost.test.ts` "S0306: the strip says the change the ledger would need … (−100.35)" (fails on the base: the old words). |
| V2 | Low | d | Three comments still quoted the retired "off by" words (`activityServer.ts`, `ops/proposal.py`, `ops/guard.py`); reworded to the new sentence. |

## Golden changes

## Retro
- Build ~75 min, fix ~15 min, 1 verifier round, findings 0H/0M/2L. Cheaper gate: the brief's Neighbours (2) named the Undo preview as covered through ChangeView without naming its own test; a Neighbours entry should name a test per screen, not per component. Process checks: none fired.
- Owner batch: built Activity now says a broken balance as "to agree, it would need +100.35 EUR" for every account kind, and the server no longer sends the per-kind `sense`.
