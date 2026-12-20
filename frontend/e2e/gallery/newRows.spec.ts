// [INV-33] [EP-31] [CAP-ACT-PAGE] [L9-15] Rows that arrive in front of a list (S1027, BL-1067; owner, 2026-12-19, in
// session: "C"), in real Chromium and WebKit over the invented Activity server (`app/gallery/activityServer.ts`'s
// `addChanges`, and the gallery's `__ledgerNews`, which brings the news of the new ledger version as a read's answer
// would): the shared DataTable at its very top (offset 0, no page left above) shows them, the newest change the first
// row in view; scrolled down, the view keeps its place and "N new changes ↑" appears, a button Tab reaches before the
// table, which goes to the top and focuses the first row (Enter). Must not pass: the view moved down at offset 0 (the
// base: the page anchoring kept the old first row in place, so the new change was above the view); the view moved
// when scrolled; no way back to the new rows by the keyboard.
import type { Page } from '@playwright/test'

import { expect, test } from '../harness/fixtures'
import { settled, tabTo } from '../keys'
import { quietDevClient } from './devClient'

const WS = '0123456789abcdef' // the gallery harness's invented workspace (HARNESS_WORKSPACE)

async function openActivity(page: Page, query: string): Promise<void> {
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await quietDevClient(page)
  await page.goto(`/dev/gallery/activity/w/${WS}/activity?${query}&theme=light`)
  await expect(page.getByRole('heading', { level: 1, name: 'Activity' })).toBeVisible()
}

/** `n` changes are saved in front of the list and the window hears of the new ledger version. */
async function arrive(page: Page, n: number): Promise<void> {
  await page.evaluate((count) => {
    const w = window as unknown as { __activityServer: { addChanges(n: number): void }; __ledgerNews(): void }
    w.__activityServer.addChanges(count)
    w.__ledgerNews()
  }, n)
}

const region = (page: Page) => page.getByRole('region', { name: 'Changes' })
const firstRow = (page: Page) => page.getByRole('grid', { name: 'Changes' }).locator('tbody[id]').first()

/** The region's `scrollTop` sampled over `frames` animation frames: the least and the most it reached. */
const scrollRange = (page: Page, frames: number) =>
  page.evaluate(async (n) => {
    const el = document.querySelector('[role="region"][aria-label="Changes"]')
    if (el === null) return { least: -1, most: -1 }
    let least = el.scrollTop
    let most = el.scrollTop
    for (let i = 0; i < n; i++) {
      await new Promise((resolve) => requestAnimationFrame(resolve))
      least = Math.min(least, el.scrollTop)
      most = Math.max(most, el.scrollTop)
    }
    return { least, most }
  }, frames)

test.describe('[CAP-ACT-PAGE] rows that arrive in front (S1027, BL-1067)', () => {
  test.use({ viewport: { width: 1400, height: 900 } })

  test('at the very top: the new change shows as the first row, the view stays at the top', async ({ page }) => {
    await openActivity(page, 'count=40&delay=20')
    await expect(firstRow(page)).toHaveAttribute('id', /-b-c0$/)
    await settled(page)
    expect(await region(page).evaluate((e) => e.scrollTop)).toBe(0)
    await arrive(page, 1)
    await expect(firstRow(page)).toHaveAttribute('id', /-b-n1$/)
    await settled(page)
    expect(await scrollRange(page, 30)).toEqual({ least: 0, most: 0 })
    const seen = await firstRow(page).evaluate((row) => {
      const r = row.getBoundingClientRect()
      const box = row.closest('[role="region"]')?.getBoundingClientRect()
      return box !== undefined && r.top >= box.top && r.bottom <= box.bottom
    })
    expect(seen).toBe(true)
    // nothing to go back to: no "new" line
    await expect(page.getByRole('button', { name: /new changes? ↑/ })).toHaveCount(0)
  })

  test('scrolled down: the view keeps its place, "2 new changes ↑" goes to the top by the keyboard', async ({
    page,
  }) => {
    await openActivity(page, 'count=40&delay=20')
    await expect(firstRow(page)).toHaveAttribute('id', /-b-c0$/)
    await settled(page)
    await region(page).evaluate((e) => {
      e.scrollTop = 900
    })
    await settled(page)
    // the row at the top of the view (the first one below the sticky header as drawn: its cells stick, the `<thead>`
    // box itself scrolls away, so its rect would name the first drawn row, six blocks of overscan above the view,
    // whose staying drawn proves nothing; S1029), and where it is
    const anchor = await page.evaluate(() => {
      const el = document.querySelector('[role="region"][aria-label="Changes"]')
      const head = el?.querySelector('thead th')?.getBoundingClientRect()
      if (!el || !head) return null
      const rows = [...el.querySelectorAll('tbody[id]')]
      const top = rows.find((r) => r.getBoundingClientRect().bottom > head.bottom)
      if (!top) return null
      const r = top.getBoundingClientRect()
      const box = el.getBoundingClientRect()
      return { id: top.id, top: r.top, inView: r.bottom > box.top && r.top < box.bottom }
    })
    expect(anchor).not.toBeNull()
    expect(anchor?.inView).toBe(true)
    const before = await region(page).evaluate((e) => e.scrollTop)
    await arrive(page, 2)
    const line = page.getByRole('button', { name: /^2 new changes ↑/ })
    await expect(line).toBeVisible()
    await settled(page)
    // the row that was at the top of the view is still where it was
    const now = await page.evaluate(
      (id) => document.getElementById(id)?.getBoundingClientRect().top ?? null,
      anchor?.id ?? '',
    )
    expect(now).not.toBeNull()
    // S1029: on CI's Linux WebKit the row moved by about two rows' height; the message says which way and whether the
    // engine honours `overflow-anchor` (its own scroll anchoring), to tell "not kept" from "kept twice"
    const after = await region(page).evaluate((e) => e.scrollTop)
    const engine = await page.evaluate(
      () => `${navigator.platform}, overflow-anchor ${String(CSS.supports('overflow-anchor: none'))}`,
    )
    expect(
      Math.abs((now ?? 0) - (anchor?.top ?? 0)),
      `the row at the top moved ${String(anchor?.top)} → ${String(now)}; scrollTop ${String(before)} → ${String(after)}; ${engine}`,
    ).toBeLessThanOrEqual(1)
    expect((await scrollRange(page, 10)).least).toBeGreaterThan(900)
    // by the keyboard: Tab from the page's heading reaches the line before the table; Enter goes to the top
    await page.getByRole('heading', { level: 1, name: 'Activity' }).focus()
    await tabTo(page, (await line.getAttribute('aria-label')) ?? '')
    await page.keyboard.press('Enter')
    await expect(firstRow(page)).toHaveAttribute('id', /-b-n2$/)
    await expect.poll(() => region(page).evaluate((e) => e.scrollTop)).toBe(0)
    await expect
      .poll(() => page.evaluate(() => document.activeElement?.closest('tbody[id]')?.id ?? null))
      .toMatch(/-b-n2$/)
    await expect(line).toHaveCount(0)
  })

  // S1029: CI's Linux WebKit ran its own scroll anchoring on top of the table's ("scrollTop 900 → 1277", the row at
  // the top moved 270 px) though the region computes `overflow-anchor: none`; the table's contents opt out too, so no
  // engine finds an anchor in them. Must not pass: any element in the region that a browser may anchor to (the base:
  // the table and its rows computed `auto`).
  test('the browser never anchors in the region: nothing in it may be a scroll anchor', async ({ page }) => {
    await openActivity(page, 'count=40&delay=20')
    await expect(firstRow(page)).toHaveAttribute('id', /-b-c0$/)
    const anchorable = await region(page).evaluate((el) =>
      [el, ...el.querySelectorAll('*')]
        .filter((e) => getComputedStyle(e).overflowAnchor !== 'none')
        .map((e) => e.tagName.toLowerCase()),
    )
    expect(anchorable).toEqual([])
  })

  test('scrolled down, then scrolled back to the top by hand: the line leaves', async ({ page }) => {
    await openActivity(page, 'count=40&delay=20')
    await settled(page)
    await region(page).evaluate((e) => {
      e.scrollTop = 900
    })
    await settled(page)
    await arrive(page, 1)
    const line = page.getByRole('button', { name: /^1 new change ↑/ })
    await expect(line).toBeVisible()
    await region(page).evaluate((e) => {
      e.scrollTop = 0
    })
    await expect(line).toHaveCount(0)
    await expect(firstRow(page)).toHaveAttribute('id', /-b-n1$/)
  })
})
