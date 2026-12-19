# S1029: Activity e2e red in WebKit on CI after S1027

## Brief
- Goal: CI on next 24a070dc (S1027's landing) is red in the `frontend` job, only `[gallery-webkit]` on the Linux runner: `activity.spec.ts:546` ("Tab did not reach "Mark all reviewed" within 30 presses") and `newRows.spec.ts:73` (`expect(received).not.toBeNull()`). Diagnose test or product; fix the product if it breaks INV-33, else fix the test without weakening what it proves.
- Vertical design: none new (S-U2's Activity page as S1027 built it; no screen changes, so no board check).
- Implements: S1027's UX-11 (Mark all's words) and BL-1067 (rows that arrive in front) as tested; no ADR changes.
- Capabilities: CAP-ACT-REVIEWED, CAP-ACT-PAGE (rows unchanged).
- Invariants touched: INV-33 (both flows are keyboard flows; the diagnosis checks the product stays keyboard-reachable).
- Kind: test fix only (shipped product unchanged), Light, light lane, Low class.
- Risk class / lane: Low / light.
- Acceptance tests: the two failing tests, and `table.spec.ts`'s `visibleBlocks` helper (same flaw, see Decisions).
- Expected doc impact: none (no behaviour change, no capability row change).
- Neighbours: the same `<thead>`-rect pattern in `table.spec.ts` (fixed); `activity.spec.ts:614` reads the thead's rect at scroll 0 only (correct there); no other `tabTo(page, (await …))` with words that change.
- Open questions: none.

## Diagnosis (root causes, with evidence)
CI ran with `retries: 0` and uploads no Playwright artifacts, so evidence is from local probes (both engines, macOS; probe kept at the session scratchpad `s1029/probe-anchors.spec.ts`, never committed). Neither failure reproduced locally as written (5 repeats each, both engines, at a31540c3).

1. **activity.spec.ts:546, a race in the test.** The button shows as soon as the list is read, with "Mark all reviewed" (no number: the count read of what it leaves is enabled only once the list holds data, and the gallery answers it 200 ms later), and its words become "Mark all reviewed (2)" when that read answers (S1027 UX-11, `review.ts` `markAllLabel`). The test read `textContent` at `toBeVisible()`, so it took the no-number words, then Tab looked for them; on a fast machine Tab arrives before the count answers, on CI's slower WebKit the words changed during the Tab presses and no element carried the old name. Probe: label read at visibility "Mark all reviewed", 400 ms later "Mark all reviewed (2)"; with a 400 ms pause before `tabTo` the old form fails in both Chromium and WebKit with exactly the CI error. The button is reachable by Tab in both engines (the fixed test reaches it): no product defect, INV-33 holds.
2. **newRows.spec.ts:73, a wrong anchor in the test.** The test meant to anchor on "the row at the top of the view" as the first row whose bottom is below `thead`'s rect. The header's cells are sticky; the `<thead>` box itself scrolls away with the rows, so at scrollTop 900 its rect is about 680 px above the region (probe: thead -683..-640, sticky `th` 217..260). The anchor was therefore the first *drawn* row, c0, the edge of the virtualizer's six blocks of overscan, 860 px above the view. Whether that edge row is still drawn after two rows arrive depends only on where the range edge falls, i.e. on row heights (fonts differ on the Linux runner). Probe over scroll offsets 880 to 1040 in 8 px steps: in both engines c0 is gone (`null`, the CI error) from offset 928 on, while the row truly at the top of the view (c5, c6 or outside-c6) stays put with a shift of 0.0 px at every offset. So the product keeps its place exactly; the test watched a row whose presence proves nothing.

## Decisions
- Test 1: wait until the button has its counted words (`toHaveText('Mark all reviewed (2)')`) and Tab to those words. Stronger than before: the exact words are now pinned (before, any words were accepted). (agent, 2026-12-19)
- Test 2: anchor on the first row below the sticky header cell (`thead th`) as drawn, and assert that this anchor is inside the region's visible box, so a wrong anchor can never again pass silently. The 1 px position check, the `scrollTop > 900` check and the keyboard path are unchanged. (agent)
- `table.spec.ts`'s `visibleBlocks` had the same `<thead>` flaw: scrolled, it counted the overscan blocks above the view as visible, so P1's "drawn minus visible ≤ 14" was looser than it reads. Fixed the same way (a Low (c) gap fixed in the slice, not a row); P1 still passes in both engines. (agent)
- Deviation from PROCESS.md §3 step 3 (changed tests fail on base): this is a test-only fix of timing- and geometry-dependent tests on an unchanged product, so the changed tests pass on base by design. The evidence instead is the probe above (old forms fail deterministically under a slower Tab or a shifted geometry, new forms pass) and the must-not-pass run below.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - newRows anchor in view (`anchor.inView`): must not pass with the old `thead` anchor; run with the selector put back to `thead` (the old anchor): fails in Chromium and WebKit at `expect(anchor?.inView).toBe(true)` (Expected true, Received false), 2 failed; the fixed file then restored and re-checked (`thead th` present).
  - Mark all's words: `toHaveText('Mark all reviewed (2)')` fails if the count never arrives or reads otherwise (the button's settled words in this specimen, as the probe read them: two changes listed, none that Mark all leaves).
- Self-mutation: not applicable (tests only; no check guarding ledger data, finance, privacy or security).
- Population: none claimed.

## Verifier

## Retro
