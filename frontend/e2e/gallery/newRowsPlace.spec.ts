// [EP-31] [CAP-ACT-PAGE] The view keeps its place when rows arrive in front of a list scrolled down (S1027, BL-1067;
// owner, 2026-12-19, in session: "C"), in real Chromium and WebKit over the invented Activity server: the row at the
// top of the view stays within a pixel, the view never moves up, and nothing in the table's scroll region may be a
// browser scroll anchor (the table keeps the place itself); also when the rows grew just before a script scrolled, as
// on CI's Linux WebKit (S1030, BL-1075), and when every size report reaches the page late (S1032, BL-1076). Apart from `newRows.spec.ts` (S1029; owner, 2026-12-20: "B now"), which keeps
// the keyboard proof. Must not pass: the view moved when scrolled, after rows grew just before a scroll, or when rows
// arrived; an element in the region a browser may anchor to.
import type { Page } from '@playwright/test'

import { expect, test } from '../harness/fixtures'
import { settled } from '../keys'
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

/** The row at the top of the view: the first one below the sticky header cell as drawn (its cells stick; the `<thead>`
 * box itself scrolls away, S1029), its top, and whether it is inside the region's visible box. */
const topOfView = (page: Page) =>
  page.evaluate(() => {
    const el = document.querySelector('[role="region"][aria-label="Changes"]')
    const head = el?.querySelector('thead th')?.getBoundingClientRect()
    if (!el || !head) return null
    const top = [...el.querySelectorAll('tbody[id]')].find((r) => r.getBoundingClientRect().bottom > head.bottom)
    if (!top) return null
    const r = top.getBoundingClientRect()
    const box = el.getBoundingClientRect()
    return { id: top.id, top: r.top, inView: r.bottom > box.top && r.top < box.bottom }
  })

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

test.describe('[CAP-ACT-PAGE] the view keeps its place when rows arrive in front (S1027, BL-1067)', () => {
  test.use({ viewport: { width: 1400, height: 900 } })

  test('scrolled down: the row at the top of the view stays where it was when two changes arrive', async ({ page }) => {
    await openActivity(page, 'count=40&delay=20')
    await expect(firstRow(page)).toHaveAttribute('id', /-b-c0$/)
    await settled(page)
    await region(page).evaluate((e) => {
      e.scrollTop = 900
    })
    await settled(page)
    const anchor = await topOfView(page)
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
  })

  // S1030 (BL-1075): on CI's Linux WebKit the web font arrived just before the script scrolled to 900: the rows grew
  // where the view was at the top (nothing moved), the virtualizer measured them a frame later with the view at 900, and
  // moved the view by their growth (900 → 1107, then 1277 with two new rows; the trace CI kept). Here the rows grow (wider
  // letters, as a font that arrives) in the frame just before the script scrolls, on every runner. Must not pass: the
  // view moved after the script put it at 900, or when rows arrived in front.
  test('rows that grew just before a scroll: the view stays where the script put it, and keeps it when rows arrive', async ({
    page,
  }) => {
    await openActivity(page, 'count=40&delay=20')
    await expect(firstRow(page)).toHaveAttribute('id', /-b-c0$/)
    await settled(page)
    // The race, made certain: the browser lays the wider rows out and reports their sizes; the virtualizer measures
    // them in its next animation frame, which is held back here until the script has scrolled to 900 and the virtualizer
    // has heard of that scroll. (A ResizeObserver of the test's own, on the first row: its first report is the row as
    // it is, its second the row grown.)
    const anchor = await page.evaluate(
      () =>
        new Promise<{ id: string; top: number } | null>((resolve) => {
          const el = document.querySelector('[role="region"][aria-label="Changes"]')
          const first = el?.querySelector('tbody[id]')
          if (!el || !first) {
            resolve(null)
            return
          }
          const nativeFrame = window.requestAnimationFrame.bind(window)
          const held: FrameRequestCallback[] = []
          let holding = false
          window.requestAnimationFrame = (callback) => {
            if (!holding) return nativeFrame(callback)
            held.push(callback)
            return 0
          }
          let reports = 0
          const observer = new ResizeObserver(() => {
            reports++
            if (reports === 1) {
              // after this report, so the growth comes in a report of its own (no ResizeObserver loop)
              setTimeout(() => {
                holding = true
                const style = document.createElement('style')
                style.textContent = '[role="grid"][aria-label="Changes"] tbody { letter-spacing: 0.08em }'
                document.head.append(style)
              }, 0)
              return
            }
            observer.disconnect()
            // the virtualizer listens first, so when this listener runs it has heard of the scroll
            el.addEventListener(
              'scroll',
              () => {
                setTimeout(() => {
                  holding = false
                  window.requestAnimationFrame = nativeFrame
                  const now = performance.now()
                  for (const callback of held.splice(0)) callback(now)
                  resolve(place)
                }, 0)
              },
              { once: true },
            )
            el.scrollTop = 900
            const head = el.querySelector('thead th')?.getBoundingClientRect()
            const top = [...el.querySelectorAll('tbody[id]')].find(
              (r) => head !== undefined && r.getBoundingClientRect().bottom > head.bottom,
            )
            const place = top ? { id: top.id, top: top.getBoundingClientRect().top } : null
          })
          observer.observe(first)
        }),
    )
    expect(anchor).not.toBeNull()
    await settled(page)
    const place = async () => {
      const now = await page.evaluate(
        (id) => document.getElementById(id)?.getBoundingClientRect().top ?? null,
        anchor?.id ?? '',
      )
      const top = await region(page).evaluate((e) => e.scrollTop)
      return {
        shift: Math.abs((now ?? Number.NaN) - (anchor?.top ?? 0)),
        message: `the row at the top moved ${String(anchor?.top)} → ${String(now)}; scrollTop 900 → ${String(top)}`,
      }
    }
    const grown = await place()
    expect(grown.shift, `after the scroll: ${grown.message}`).toBeLessThanOrEqual(1)
    await arrive(page, 2)
    await expect(page.getByRole('button', { name: /^2 new changes ↑/ })).toBeVisible()
    await settled(page)
    const arrived = await place()
    expect(arrived.shift, `rows arrived: ${arrived.message}`).toBeLessThanOrEqual(1)
  })

  // S1032 (BL-1076): the verifier's model of CI's Linux WebKit from S1030 (Diagnosis 4(a)): every ResizeObserver report
  // reaches its listener late (here 1.5 s and 300 ms), so the virtualizer learns the rows' sizes after the script has
  // scrolled. On the base the view moved by the rows' growth (900 → 1044 → 1235, as CI on 62ffeb8d). The table keeps its
  // place by what the page shows, whenever the reports come. Must not pass: the row at the top of the view moved after
  // the scroll, after the late reports landed, or when two rows arrived in front.
  for (const late of [1500, 300])
    test(`size reports ${String(late)} ms late: the row at the top of the view stays where it was`, async ({
      page,
    }) => {
      await page.addInitScript((delay) => {
        const Native = window.ResizeObserver
        window.ResizeObserver = class extends Native {
          constructor(callback: ResizeObserverCallback) {
            super((entries, observer) => {
              setTimeout(() => {
                callback(entries, observer)
              }, delay)
            })
          }
        }
      }, late)
      await openActivity(page, 'count=40&delay=20')
      await expect(firstRow(page)).toHaveAttribute('id', /-b-c0$/)
      // scrolled before the first reports reach the table
      await region(page).evaluate((e) => {
        e.scrollTop = 900
      })
      await settled(page)
      const anchor = await topOfView(page)
      expect(anchor?.inView).toBe(true)
      const place = async (when: string) => {
        const now = await page.evaluate(
          (id) => document.getElementById(id)?.getBoundingClientRect().top ?? null,
          anchor?.id ?? '',
        )
        const top = await region(page).evaluate((e) => e.scrollTop)
        expect(
          Math.abs((now ?? Number.NaN) - (anchor?.top ?? 0)),
          `${when}: the row at the top moved ${String(anchor?.top)} → ${String(now)}; scrollTop 900 → ${String(top)}`,
        ).toBeLessThanOrEqual(1)
      }
      // the late reports land (twice the delay: a report can bring a redraw whose own report is late again)
      await page.waitForTimeout(2 * late + 200)
      await settled(page)
      await place('after the late reports')
      await arrive(page, 2)
      await expect(page.getByRole('button', { name: /^2 new changes ↑/ })).toBeVisible()
      await page.waitForTimeout(2 * late + 200)
      await settled(page)
      await place('rows arrived')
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
})
