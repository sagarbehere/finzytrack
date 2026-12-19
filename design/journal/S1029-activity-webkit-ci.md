# S1029: Activity e2e red in WebKit on CI after S1027

## Brief
- Goal: CI on next 24a070dc (S1027's landing) is red in the `frontend` job, only `[gallery-webkit]` on the Linux runner: `activity.spec.ts:546` ("Tab did not reach "Mark all reviewed" within 30 presses") and `newRows.spec.ts:73` (`expect(received).not.toBeNull()`). Diagnose test or product; fix the product if it breaks INV-33, else fix the test without weakening what it proves.
- Vertical design: none new (S-U2's Activity page as S1027 built it; no screen changes, so no board check).
- Implements: S1027's UX-11 (Mark all's words) and BL-1067 (rows that arrive in front) as tested; no ADR changes.
- Capabilities: CAP-ACT-REVIEWED, CAP-ACT-PAGE (rows unchanged).
- Invariants touched: INV-33 (both flows are keyboard flows; the diagnosis checks the product stays keyboard-reachable).
- Kind: product code (shipped): a UI part (the Activity Status cell's words wrap, fix round 1) plus test fixes; Light, light lane.
- Risk class / lane: Low (fix round 1: Medium, a product UI change) / light.
- Acceptance tests: the two failing tests, and `table.spec.ts`'s `visibleBlocks` helper (same flaw, see Decisions).
- Expected doc impact: none (no behaviour change, no capability row change).
- Neighbours: the same `<thead>`-rect pattern in `table.spec.ts` (fixed); `activity.spec.ts:614` reads the thead's rect at scroll 0 only (correct there); no other `tabTo(page, (await …))` with words that change.
- Open questions: none.

## Diagnosis (root causes, with evidence)
CI ran with `retries: 0` and uploads no Playwright artifacts, so evidence is from local probes (both engines, macOS; probe kept at the session scratchpad `s1029/probe-anchors.spec.ts`, never committed). Neither failure reproduced locally as written (5 repeats each, both engines, at a31540c3).

1. **activity.spec.ts:546, a race in the test.** The button shows as soon as the list is read, with "Mark all reviewed" (no number: the count read of what it leaves is enabled only once the list holds data, and the gallery answers it 200 ms later), and its words become "Mark all reviewed (2)" when that read answers (S1027 UX-11, `review.ts` `markAllLabel`). The test read `textContent` at `toBeVisible()`, so it took the no-number words, then Tab looked for them; on a fast machine Tab arrives before the count answers, on CI's slower WebKit the words changed during the Tab presses and no element carried the old name. Probe: label read at visibility "Mark all reviewed", 400 ms later "Mark all reviewed (2)"; with a 400 ms pause before `tabTo` the old form fails in both Chromium and WebKit with exactly the CI error. The button is reachable by Tab in both engines (the fixed test reaches it): no product defect, INV-33 holds.
2. **newRows.spec.ts:73, a wrong anchor in the test.** The test meant to anchor on "the row at the top of the view" as the first row whose bottom is below `thead`'s rect. The header's cells are sticky; the `<thead>` box itself scrolls away with the rows, so at scrollTop 900 its rect is about 680 px above the region (probe: thead -683..-640, sticky `th` 217..260). The anchor was therefore the first *drawn* row, c0, the edge of the virtualizer's six blocks of overscan, 860 px above the view. Whether that edge row is still drawn after two rows arrive depends only on where the range edge falls, i.e. on row heights (fonts differ on the Linux runner). Probe over scroll offsets 880 to 1040 in 8 px steps: in both engines c0 is gone (`null`, the CI error) from offset 928 on, while the row truly at the top of the view (c5, c6 or outside-c6) stays put with a shift of 0.0 px at every offset. So locally the product keeps its place exactly, and the old test watched a row whose presence proves nothing. **Corrected by CI at f490000e:** with the fixed anchor, Linux WebKit reports the row at the top of the view moved by 270 px, about the height of the two rows that arrived. So the `null` on CI was not only the fragile anchor: on Linux WebKit the product does not keep the view in place when rows arrive in front (the line "2 new changes ↑" did appear). The fixed test now catches it; macOS WebKit and Chromium keep it to 0.0 px, so it cannot be reproduced here. Whether the virtualizer's correction is skipped there or applied twice (the engine's own scroll anchoring, which `overflow-anchor: none` turns off where it is supported) is not known yet: fix round 1 makes the failure message state the direction, `scrollTop` before and after, and whether the engine supports `overflow-anchor`, so the next CI run tells which. Not landed until it is fixed.
3. **activity.spec.ts:587 (UX-9, seen on CI at a31540c3), a product defect.** "Cannot tell whether undone" ran past the 140 px Status cell into When on Linux WebKit: each Status marker was `whitespace-nowrap`, so its width is the font's, and the Linux runner's font is wider than macOS's. A new test widens the table's letters (`letter-spacing: 0.08em`, standing in for a wider font on any runner) and requires every drawn element of every Status cell to stay inside it; on the base product it fails in both engines ("Breaks balance" six times), so the defect is the product's, not CI's. Fix: the markers and the newer-record words wrap inside the cell (`items-start`, the icon `mt-0.5`, as the outside row's words already did). The gallery gains `newer=1` so the test also holds "Recorded by a newer Finzytrack", which no gallery row showed before.

## Decisions
- Test 1: wait until the button has its counted words (`toHaveText('Mark all reviewed (2)')`) and Tab to those words. Stronger than before: the exact words are now pinned (before, any words were accepted). (agent, 2026-12-19)
- Test 2: anchor on the first row below the sticky header cell (`thead th`) as drawn, and assert that this anchor is inside the region's visible box, so a wrong anchor can never again pass silently. The 1 px position check, the `scrollTop > 900` check and the keyboard path are unchanged. (agent)
- `table.spec.ts`'s `visibleBlocks` had the same `<thead>` flaw: scrolled, it counted the overscan blocks above the view as visible, so P1's "drawn minus visible ≤ 14" was looser than it reads. Fixed the same way (a Low (c) gap fixed in the slice, not a row); P1 still passes in both engines. (agent)
- Status words wrap in their cell; the UX-9 test with wider letters fails on the base product (both engines) and passes with the fix. (agent, fix round 1)
- The Windows backend failure in the same CI run (`test_ofx_hostile.py[deep-nesting]`) is BL-0521's known timing flake (second sighting recorded on its row); this slice changes no backend code. (agent)
- Deviation from PROCESS.md §3 step 3 (changed tests fail on base): tests 1 and 2 are a test-only fix of timing- and geometry-dependent tests on an unchanged product, so the changed tests pass on base by design. The evidence instead is the probe above (old forms fail deterministically under a slower Tab or a shifted geometry, new forms pass) and the must-not-pass run below.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - newRows anchor in view (`anchor.inView`): must not pass with the old `thead` anchor; run with the selector put back to `thead` (the old anchor): fails in Chromium and WebKit at `expect(anchor?.inView).toBe(true)` (Expected true, Received false), 2 failed; the fixed file then restored and re-checked (`thead th` present).
  - Mark all's words: `toHaveText('Mark all reviewed (2)')` fails if the count never arrives or reads otherwise (the button's settled words in this specimen, as the probe read them: two changes listed, none that Mark all leaves).
  - Status words inside their cell with wider letters (fix round 1): on the base product (columns.ts at f490000e) it fails in Chromium and WebKit ("Breaks balance" ×6 and "Recorded by a newer Finzytrack" over the cell); with the fix, green. It also requires each of "Breaks balance", "Cannot tell whether undone" and "Recorded by a newer Finzytrack" to be seen, so it cannot pass on a list that lacks them.
- Self-mutation: not applicable (tests only; no check guarding ledger data, finance, privacy or security).
- Population: none claimed.

## Verifier
- Round 1, head f490000e: PASS WITH FINDINGS. One Low (c).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F-1 | Low | c | `table.spec.ts`'s new `visibleBlocks` counted only blocks below the sticky header, while P1's view is the region's box (the virtualizer's range takes in the strip under the header), so P1 sat exactly at its bound of 14 at about 45% of mid-list offsets. Fixed: visible blocks are counted against the region's box; the verifier's 120-offset sweep, pointed at the region box: worst 13 (one under the bound) in both engines (Chromium 119 of 120 offsets at 13, WebKit 117), `table.spec.ts` green. |

## Retro
