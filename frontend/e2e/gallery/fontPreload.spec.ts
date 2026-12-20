// [CAP-ACT-PAGE] The web font's file is asked for at the app's start (S1030, BL-1075; owner, 2026-12-20, question
// dialog: "Preload the font (Rec.)"; `src/app/fontPreload.ts`), and fetched once, in Chromium and WebKit alike, and the
// face is loaded. Must not pass: the file fetched twice (a `<link rel="preload">` in the CORS mode of one engine: WebKit
// fetches a same-origin font in no-cors mode, Chromium in cors mode, measured in S1030); the face not loaded.
// Stated limit: whether the fetch starts before the app's first drawing is not asserted: on this dev server it does
// with or without the call (the face's CSS comes with main.ts either way), so it would not tell the two apart.
import { expect, test } from '../harness/fixtures'
import { quietDevClient } from './devClient'

const WS = '0123456789abcdef' // the gallery harness's invented workspace (HARNESS_WORKSPACE)

test('the Latin Inter file is fetched once and its face loads', async ({ page }) => {
  const requested: string[] = []
  page.on('request', (r) => {
    if (r.url().includes('inter-latin-wght-normal')) requested.push(r.url())
  })
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await quietDevClient(page)
  await page.goto(`/dev/gallery/activity/w/${WS}/activity?count=12&theme=light`)
  await expect(page.getByRole('grid', { name: 'Changes' }).locator('tbody[id]').first()).toBeVisible()
  const loaded = await page.evaluate(async () => {
    await document.fonts.ready
    return document.fonts.check('1em "Inter Variable"', 'A')
  })
  expect(loaded).toBe(true)
  expect(requested).toHaveLength(1)
})
