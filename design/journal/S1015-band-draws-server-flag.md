# S1015: The band and the bell draw what the server flags; Mark all's filters from the contract

## Brief
- **Goal:** the broad review's only High, R-1 (C-1, merged with C-15 and C-16), and R-4's window half (C-5's Mark
  all). (1) The notice band and the bell tell exactly the changes the server's `flagged` filter answers (`flagged_of`:
  a change that broke a reconciled balance, was saved or cannot be told (S0288, INV-22), not undone by a person
  (S0310, BL-0525), not reviewed); the window keeps no second rule. Today `alerts.ts` `flaggedAgentChanges` drops a
  change that cannot be told, one still saving and one an agent undid, so the band can say nothing of an AI app's
  change that broke a reconciled balance while Activity's "Breaks a reconciled balance / Not reviewed" lists it. (2)
  The band's read is the bell's Review target (`flagged: true, reviewed: false`, no `kind`), so the AI Assistant's
  flagged changes reach it too (C-16; shared-layer §3.2's S0317 note: "an agent or the assistant … stays in Activity
  and on the band"), and its count is the server's `total_changes`, not the one page's length (C-15). (3) Mark all's
  filters are the shared fields of the generated `changes.list` query and `MarkReviewed` body, held equal by the
  compiler and a contract test, so `key` is carried and a future filter cannot be dropped (C-5).
- **Vertical design:** `design/specs/verticals/S-U2-changes-activity.md`, Part A "The band and the bell" (board 1) and
  B.4/B.5's rows; no committed board exists for S-U2 (it predates IMP-0122's committed mock-ups), so the board check
  is the design text.
- **Implements:** ADR-0073 decision 3 and ADR-0076 decision 4 (the band and bell are the after-the-fact safety net),
  S0288 / BL-0447, S0310 / BL-0525 (owner, 2026-12-12: "Only a person's undo (Recommended)"), conventions §1 "AI
  names" (MR19: text that covers both an AI app and the AI Assistant says "an AI").
- **Capabilities:** CAP-ACT-REVIEWED, CAP-NOTIFY-PANEL (CAP-NOTIFY-SERVER's band).
- **Invariants touched:** INV-22 (a change that cannot be told is never treated as not saved: here, never left out
  of the band), INV-12 (the window draws; the rule is the server's), INV-09 (names as text, unchanged).
- **Kind:** product code (shipped): a read-only notice and the body of an existing mark (review markers, no ledger
  byte, no money). **Weight: Light** (verifier, one round; a fix round only for a High or a class (a) finding).
  Caveat stated for the orchestrator: the band is ADR-0076's safety net, and S0257 weighed Mark all Full as "a write
  outcome"; this slice adds no write path or outcome text and only makes Mark all carry one more filter (it narrows
  what is marked), so Light by the table, but I seed loosening mutants on both checks anyway (step 4), so the Full
  evidence exists if the orchestrator re-weighs it.
- **Risk class / lane:** Medium / light lane (new behaviour in one area; no ledger write, finance meaning or security
  surface). The finding it fixes is class (a) (an outcome the user is not told), so the must-not-pass tests below
  carry it.
- **The bytes it protects:** none written; the outcome it keeps truthful is "an AI's change broke a reconciled balance
  and no person has looked", told in the band and bell exactly when the server says so.
- **Which real setup needs this, and can a policy forbid the rest?** Every setup with "Allow AI agents" on (S0317):
  an AI app's save whose outcome is lost (`unknown`) or that the app undoes itself. No policy can forbid it (the
  owner chose apply-directly with after-the-fact review, ADR-0076).
- **Has this mechanism or its family needed two or more fix rounds before?** The band: S0257 (4 rounds, races),
  S0278 (test-only); the flagged rule: S0288, S0301, S0310 (one round each). This slice removes a rule rather than
  adding one; the race-prone parts (reads, invalidation) are unchanged.
- **Acceptance tests (tests first; must fail on 8d59d17b):**
  - `alerts.test.ts`: the band and bell tell every row of the server's flagged answer, including a change whose save
    cannot be told (`unknown`), one still saving (`pending`, `queued`), one an agent undid (`undone: true`), one
    that cannot tell whether undone, and an AI Assistant's change (must not pass: any of them left out); the count is
    the server's `total_changes` (must not pass: the page's length); the one-change line names a state that is not
    plainly "saved" in the Status column's words (must not pass: an undone or cannot-tell change told as if its
    balance is broken now with no word of it); the title covers both AIs ("An AI’s change …").
  - `activityAlerts.test.ts` (the shell over the invented server): the band's read asks `flagged: true, reviewed:
    false` and no `kind` (the bell's Review target); a change that cannot be told and one an agent undid stay in the
    band; a person's undo (the window's) clears it.
  - `review.test.ts`: Mark all carries `key` (must not pass on the base); every filter `changes.list` takes, less its
    paging, is a field of `MarkReviewed` and is carried by Mark all (read from `contracts/openapi.json`); the
    compile-time `satisfies` holds the filter list equal to the two generated types' shared keys.
  - The invented server (`app/gallery/activityServer.ts`) follows the server's rule: an agent's undo keeps the flag.
- **Expected doc impact:** S-U2 Part A "The band and the bell" and B.5's row, the "As built (S0257)" band sentence;
  shared-layer §3.2 S0317 note (already right); BL-0525 (its band half, this slice); capability rows' notes if they
  describe the band's rule; the e2e gallery test's band title. No user docs (the docs repo's v0.4 band text, if any,
  is checked).
- **Neighbours** (the band's view and Mark all's body):
  - after an internal error: a failed list read still empties the band (unchanged, `activityAlerts.test.ts` "a line
    from a failed read"); a failed record read leaves the one line's balances out (unchanged).
  - stale or racing: the band's query key changes (no `kind`), so the mark's invalidation (`readAgain`, by the
    operation's key prefix) still reaches it; the band's `refresh: 'first-page'` meta is unchanged. Covered by the
    existing "gone after a mark" tests.
  - keyboard only: no new control; Review (band) and the bell are unchanged.
  - what it shares: the bell's Review target `REVIEW_QUERY` (now the band's own filter, one constant); the Status
    column's words (`rows.ts` `markers`), reused for the one-change line's state; Mark all's toast (unchanged).
  - must stay silent: a window change (reviewed by rule, so never in `reviewed: false`), a reviewed change, an
    outside row, a newer Finzytrack's record (the server never flags them).
- **Open questions:** none for the owner. R-39 (one "undone" decider on the server) is in the review's i-1 group but
  not in this dispatch; left to the orchestrator.

## Decisions
- **D1. No `flagged` field on the row** (agent): the band reads the server's `flagged=true` filter, so every row it
  is answered is flagged by the server's one rule; a per-row field would only invite the window to filter on it
  again. One source of truth is the filter itself; the window keeps `change !== null` (a type narrowing: the filter
  never answers an outside row) and the order.
- **D2. The band's filter is the bell's Review target, no `kind`** (agent; C-16): a change not reviewed was not
  applied by the window (the window's saves are reviewed by rule, `reviewed_by_rule`), so `flagged, not reviewed`
  is exactly "an AI's change (an app's or the Assistant's) that still needs a look", and the band's count equals the
  list its Review opens. No new server filter (`kind: 'ai'`) is needed.
- **D3. The title covers both AIs** (agent; conventions §1 MR19, "text that covers both says 'an AI'"): "An AI’s
  change broke a reconciled balance." / "N AI changes broke reconciled balances."; the S-U2 text is amended. The
  "(agent)" after an app's name stays for BL-0522.
- **D4. The one-change line and each bell entry name a state that is not plainly saved** (agent; INV-22): the band
  now tells changes whose save cannot be told and ones an AI undid, whose broken balance the ledger may not show now;
  the line adds the Status column's own spoken words in brackets after the time ("(Undone)", "(Cannot tell whether
  it was saved)", "(Saving)", "(Cannot tell whether undone)"), one text shared with Activity. Cheap to reword if the
  owner prefers other words.
- **D5. Mark all's filter set is typed** (agent; C-5's canonical fix): `FILTERS` is an object `satisfies
  Record<Shared, true>`, where `Shared` is the generated `changes.list` query's keys that are `MarkReviewed` fields,
  less `cursor` and `limit`; a missing or extra key fails `vue-tsc`; the body type is `Pick<MarkReviewed, Shared>`
  with `through` and `skip_flagged`.
- **D6. The Status column's "Breaks balance" is left as it is** (agent): it says what the ledger holds now (an undone
  change no longer breaks it), not "needs a look"; on the "Breaks a reconciled balance" filter an AI-undone change
  shows "Undone" with no "Breaks balance", which the filter's own description explains. Not part of C-1.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - which changes the band and the bell tell (`alerts.ts` `flaggedChanges`: every change of the server's answer, no
    rule of the window's) → `alerts.test.ts` "must not pass: a change the server flags left out (cannot tell, saving,
    undone by an AI, the Assistant’s)"; `activityAlerts.test.ts` "S1015 (R-1, INV-22): must not pass: a flagged change
    whose save cannot be told left out of the band" and "S1015 (R-1, BL-0525): must not pass: a change an AI undid
    leaves the band; a person’s undo clears it".
  - what the band reads (`useActivityAlerts.ts` `BAND_FILTER`, the bell's Review target) → `activityAlerts.test.ts`
    "one agent change …" (the read's query is exactly `flagged, reviewed: false, limit`; must not pass: a `kind`).
  - the band's count (the server's `total_changes`) → `alerts.test.ts` "C-15: must not pass: the page’s length
    counted in place of the server’s total".
  - the line's state words → `alerts.test.ts` "S1015 (D4, INV-22): must not pass: a change not plainly saved told
    with no word of its state".
  - Mark all's filters (`review.ts` `FILTERS satisfies Record<Shared, true>`) → `review.test.ts` "must not pass: a
    filter of the list left out of Mark all’s body" and "the contract: every filter of the list is a field of the
    mark"; at compile time, `vue-tsc` fails on a missing or extra key.
  - the invented server's flag (`activityServer.ts` `flaggedOf`: an AI's undo keeps it) → the BL-0525 shell test.
- Self-mutation (`scripts/mutants.py`, plans in the session scratchpad, the frontend's `node_modules` linked into
  each copy; run through the heavy-run gate at load 3.9 and 2.3): vitest over `alerts.test.ts`,
  `activityAlerts.test.ts` and `review.test.ts`: 8 tried, 8 killed, 0 survived (the band asks `kind: 'agent'`; the
  window drops a change not `applied`, an undone one, the Assistant's; the count is the page's length; no state
  words; Mark all drops `key`; the invented server's any-undo-clears). `vue-tsc` over the tree: 2 tried, 2 killed
  (`FILTERS` missing `key`; `FILTERS` with an extra `cursor`).
- Population:
  - the list's filters Mark all must carry: inventory `contracts/openapi.json`'s `changes.list` query parameters
    (built from the contract, not by name): 12 in, 2 out as paging (`cursor`, `limit`), 10 carried; all 10 are
    `MarkReviewed` fields (the contract test holds it).
  - the window's judgements of "flagged" (every place in `frontend/src` that combines `breaks_reconciled` with a
    status or undone fact, found by grepping `breaks_reconciled`): 3 found; `alerts.ts` (removed: the band now
    draws the server's answer), `app/gallery/activityServer.ts` (the invented server, aligned with `flagged_of`),
    `rows.ts` `markers` (the Status column's "Breaks balance": a different meaning, kept; D6).

## Verifier
- Round 1, head 7d91b9a1: PASS WITH FINDINGS (V-1 Medium (a), V-2 Low (d), one question on bell history).
- Round 2, head 94060c79 (fix round 1): PASS; V-1 and V-2 closed, nothing new. The landing commit also brings S-U2's band example sentences in line ("after this change"; docs only).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Medium | a | The band now admitted changes not plainly saved but kept the present-tense gap: an AI-undone change read "your ledger would need +100.35 EUR". Fixed by the change page's rule: saved "broke" with the gap anchored "after this change" (`balanceWords.breakNeed`, one source with `breakRest`); unknown/saving titled "If an AI’s change was saved, it broke …"; undone or cannot-tell-undone name only the checks; plural "broke, or may have broken" unless certain. Tests: `alerts.test.ts` "S1015 fix round 1 (V-1, INV-22) …", "several, any not plainly saved …", the shell's BL-0525 test (no gap after an AI's undo); the verifier's repro passes. |
| V-1b (question) | — | d | Bell entries stay as history of what was told when: true only because every entry's words now hold whatever happens later; said in S-U2's Bell line, test "a bell entry first told as “(Saving)” stays true …". |
| V-2 | Low | d | `ActivityAlerts.vue`'s comment said the band leaves on any undo; now "a person's undo". |

- Fix round 1 self-mutation (changed lines only, IMP-0096; vitest over `alerts.test.ts` and `activityAlerts.test.ts`,
  load 3.4): 4 tried, 4 killed (the gap told for an undone change, the title ignoring the save, the plural's
  certainty ignoring the save, and ignoring the total).
- Decision (agent): the conditional title is in the past ("If an AI’s change was saved, it broke …") where the page
  says "it breaks": the past stays true after a later undo, which a bell entry (history) needs.

## Retro
- Build about 2 h of agent time, most of it waiting on the load rule (other lanes held the load at 20-120 for long
  stretches); fix 40 min; 2 verifier rounds; findings 0H/1M/1L. Cheaper gate: none needed; the verifier's V-1 was a
  copy consequence of admitting more states that the brief's D4 named but did not follow through to the gap sentence.
  Process checks: mutants 14 tried, 14 killed; heavy gate fired as designed (no false positive).
- For the owner: the band now also tells AI changes whose save cannot be told and ones an AI undid itself; their
  lines say "If an AI’s change was saved, …" or name the state, and never claim a gap the undo may have closed.
