// [BL-0413] P5-P7, D5's client share, on the production-built perf specimen (A-transactions.md B.1.13, T6; S0242):
// `perf.html` built by `vite build --mode perf` and served by `vite preview --mode perf` with the app's CSP (on the
// run's own port, S0305). The DataTable over `useCursorPages` with the app's page bound (10 pages of 100), the real API layer, decoder and
// QueryClient, and the invented list server (`src/app/gallery/listServer.ts`; INV-23) as the API layer's fetch.
// Run by the integrator only, on a quiet machine (`pnpm perf`; never in `pnpm e2e` or the push gate,
// tests/unit/app/perfBuild.test.ts): one worker, Chromium.
// - P5: from the first list answer's arrival to after the frame that draws block 1; the median of 5 loads ≤ 100 ms.
// - P6 (restated by the orchestrator, 2026-12-05): ↓ from block 1, 200 presses with 1,000 blocks held; the press's own
//   main-thread work (its listeners, Vue's update and the next frame's render, without the wait for that frame)
//   p95 ≤ 16 ms. Printed beside it, never failing: Chromium's Event Timing p95 (the press to the next presented frame,
//   8 ms steps, only presses of 16 ms or more reported) and the in-page press-to-after-frame times.
// - P7: wheel steps to block 10,000 and back to block 1, pages leaving at either end and returning; no `longtask`
//   entry (each is over 50 ms) in that window, in a run that read past the bound and read backwards.
// Each test prints its values, the baseline's (`baseline.json`; a value more than 20% worse is a note, never a
// failure) and the 1-minute load at its start and end ("under load: rerun" from 4). The controls make the page slow on
// purpose (`burnData`, `burnKey`) and must be seen as slow, so no measurement is blind.
import { readFileSync } from 'node:fs'
import { loadavg } from 'node:os'

import type { Page, TestInfo } from '@playwright/test'

import { expect, test } from '../harness/fixtures'
import {
  baselineNote,
  EVENT_THRESHOLD_MS,
  median,
  nearestRank,
  oneDecimal,
  P5_LIMIT_MS,
  P6_LIMIT_MS,
  P7_LIMIT_MS,
  p5Passes,
  p6Passes,
  p7Passes,
  QUIET_LOAD,
  reportedP95,
} from './stats'

/** What the specimen records (`src/app/perf/record.ts`'s `PerfRecord`, as JSON). */
interface Recorded {
  answers: { at: number; cursor: string | null }[]
  firstPaintMs: number | null
  longTasks: { start: number; duration: number }[]
  keyEvents: { start: number; duration: number }[]
  keyFrames: number[]
  keyWork: number[]
  violations: string[]
}

const CSP = (
  JSON.parse(readFileSync(new URL('../../../shell/src-tauri/tauri.conf.json', import.meta.url), 'utf8')) as {
    app: { security: { csp: string } }
  }
).app.security.csp

/** The baseline's numbers by name (`baseline.json`'s `values`), or none when the file is absent. */
function baseline(): Readonly<Record<string, number>> {
  try {
    const file = JSON.parse(readFileSync(new URL('./baseline.json', import.meta.url), 'utf8')) as {
      values?: Record<string, number>
    }
    return file.values ?? {}
  } catch {
    return {}
  }
}
const BASE = baseline()
/** P5's read time: under the loading look's delay (`components/app/timing.ts` LOADING_DELAY_MS, 300 ms), as D5's
 * 300 ms leaves the server about 200 ms. A read that ends after the loading look appeared keeps the look for its
 * minimum (LOADING_MIN_MS, 500 ms) by design, and P5 would measure that wait, not the drawing. */
const FIRST_READ_MS = 150
/** The app's page bound (`DESKTOP_CACHE_BOUNDS.maxListPages`). */
const HELD_PAGES = 10
const loadNow = () => loadavg()[0] ?? Number.NaN

async function open(page: Page, query: Record<string, number>): Promise<void> {
  const q = new URLSearchParams(Object.entries(query).map(([k, v]) => [k, String(v)]))
  const response = await page.goto(`/perf.html?${q.toString()}`)
  expect(response?.headers()['content-security-policy']).toBe(CSP)
  await expect(page.getByRole('heading', { name: 'Performance specimen' })).toBeVisible()
}

const recorded = (page: Page): Promise<Recorded> =>
  page.evaluate(() => {
    const host = window as unknown as { __ftPerf?: unknown }
    return JSON.parse(JSON.stringify(host.__ftPerf ?? null)) as Recorded
  })

/** Waits for `n` frames to pass in the page. */
const frames = (page: Page, n = 2) =>
  page.evaluate(
    (count) =>
      new Promise<void>((done) => {
        let left = count
        const step = () => {
          left -= 1
          if (left <= 0) done()
          else requestAnimationFrame(step)
        }
        requestAnimationFrame(step)
      }),
    n,
  )

/** The `#` of every drawn block (the first cell of each body that holds a row). */
const drawn = (page: Page) =>
  page.evaluate(() =>
    [...document.querySelectorAll('[role="grid"] tbody')]
      .map((b) => Number(b.querySelector('tr td')?.textContent.trim() ?? ''))
      .filter((n) => Number.isInteger(n) && n > 0),
  )

/** The `#` of the block holding focus, or null. */
const focusedNumber = (page: Page) =>
  page.evaluate(() => document.activeElement?.closest('tbody')?.querySelector('tr td')?.textContent.trim() ?? null)

let loadAtStart = Number.NaN
test.beforeEach(() => {
  loadAtStart = loadNow()
})

test.afterEach(async ({ page }) => {
  const r = await recorded(page)
  expect(r.violations, 'CSP violations').toEqual([])
})

/** Prints the values with the load and the baseline's notes, and attaches them to the run. */
async function report(testInfo: TestInfo, id: string, values: Record<string, number | string | null>) {
  const end = loadNow()
  const underLoad = loadAtStart >= QUIET_LOAD || end >= QUIET_LOAD
  const notes = Object.entries(values).flatMap(([name, v]) => {
    const note = typeof v === 'number' ? baselineNote(name, v, BASE[name]) : null
    return note === null ? [] : [note]
  })
  const load = `load ${oneDecimal(loadAtStart)} → ${oneDecimal(end)}${underLoad ? ' (under load: rerun)' : ''}`
  console.log(`[perf] ${id} ${JSON.stringify(values)} ${load}`)
  for (const note of notes) {
    console.log(`[perf]   regression note: ${note}`)
    testInfo.annotations.push({ type: 'regression', description: note })
  }
  if (underLoad) testInfo.annotations.push({ type: 'under load', description: load })
  await testInfo.attach(`${id}.json`, {
    body: JSON.stringify({ values, loadAtStart, loadAtEnd: end, notes }, null, 2),
    contentType: 'application/json',
  })
}

test.describe('[BL-0413] the perf specimen', () => {
  test('is served with the app CSP header and runs under it with no violation', async ({ page }) => {
    await open(page, { blocks: 1000, delay: 0 })
    await expect(page.getByText('Showing 100 of 1,000')).toBeVisible()
    const r = await recorded(page)
    expect(r.answers.length).toBeGreaterThan(0)
  })

  test("measures with the browser's own timers (the harness's fixed clock fakes neither)", async ({ page }) => {
    await open(page, { blocks: 100, delay: 0 })
    const native = await page.evaluate(() => [
      performance.now.toString(),
      requestAnimationFrame.toString(),
      MessageChannel.toString(),
    ])
    for (const source of native) expect(source).toContain('[native code]')
    const [a, b] = await page.evaluate(
      () =>
        new Promise<[number, number]>((done) => {
          const start = performance.now()
          setTimeout(() => {
            done([start, performance.now()])
          }, 50)
        }),
    )
    expect(b - a).toBeGreaterThanOrEqual(45)
  })
})

/** Opens the page and returns P5's value of that load. */
async function oneLoad(page: Page, query: Record<string, number>): Promise<number> {
  await open(page, query)
  await expect.poll(async () => (await recorded(page)).firstPaintMs).not.toBeNull()
  await expect(page.getByText(`Showing 100 of ${(query['blocks'] ?? 0).toLocaleString('en-US')}`)).toBeVisible()
  return (await recorded(page)).firstPaintMs ?? Number.NaN
}

/** Focuses the grid's one Tab stop and loads every page of a 1,000-block list (End until the end), then Home. */
async function loadAll(page: Page): Promise<void> {
  await page.locator('[role="grid"] [tabindex="0"]').first().focus()
  for (let i = 0; i < 4 * HELD_PAGES; i += 1) {
    if (await page.getByText('Showing 1,000 of 1,000').isVisible()) break
    await page.keyboard.press('End')
    await expect(page.getByRole('status').filter({ hasText: 'Loading more…' })).toBeHidden()
    await frames(page)
  }
  await expect(page.getByText('Showing 1,000 of 1,000')).toBeVisible()
  await page.keyboard.press('Home')
  await expect.poll(() => focusedNumber(page)).toBe('1')
  await frames(page, 4)
}

/** The wait before press `i`, in ms, in [0, 17): a fixed spread over one frame (a press sent right after a frame
 * always waits a whole frame for the next; a user's press lands anywhere in a frame). */
const phase = (i: number) => (i * 7) % 17

/** Presses ↓ `n` times, two frames and a spread wait apart; returns the Event Timing durations (≥ 16 ms) and the
 * in-page times. */
async function pressDown(page: Page, n: number): Promise<{ reported: number[]; inPage: number[]; work: number[] }> {
  const since = await page.evaluate(() => {
    const r = (window as unknown as { __ftPerf: Recorded }).__ftPerf
    r.keyFrames.length = 0
    r.keyWork.length = 0
    return performance.now()
  })
  for (let i = 0; i < n; i += 1) {
    await frames(page)
    await page.evaluate(
      (ms) =>
        new Promise<void>((done) => {
          setTimeout(done, ms)
        }),
      phase(i),
    )
    await page.keyboard.press('ArrowDown')
  }
  await expect.poll(async () => (await recorded(page)).keyFrames.length).toBe(n)
  // Event Timing entries arrive after their frame; let a few more frames pass
  await frames(page, 6)
  const r = await recorded(page)
  return {
    reported: r.keyEvents.filter((e) => e.start >= since).map((e) => e.duration),
    inPage: r.keyFrames,
    work: r.keyWork,
  }
}

test.describe('[BL-0413] P5-P7 on the production build', () => {
  test('P5: 100 blocks painted within 100 ms of the data arriving (median of 5 loads)', async ({ page }, info) => {
    const loads: number[] = []
    for (let i = 0; i < 5; i += 1) loads.push(await oneLoad(page, { blocks: 10_000, delay: FIRST_READ_MS }))
    await report(info, 'P5', {
      'P5 median': median(loads),
      'P5 max': Math.max(...loads),
      loads: loads.map(oneDecimal).join(' '),
    })
    expect(p5Passes(loads), `P5: median ${oneDecimal(median(loads))} ms > ${String(P5_LIMIT_MS)} ms`).toBe(true)
  })

  test("P6: ↓, the press's own work p95 ≤ 16 ms over 200 presses with 1,000 blocks", async ({ page }, info) => {
    await open(page, { blocks: 1000, delay: 0 })
    await expect(page.getByText('Showing 100 of 1,000')).toBeVisible()
    await loadAll(page)
    const { reported, inPage, work } = await pressDown(page, 200)
    expect(await focusedNumber(page)).toBe('201')
    // Event Timing's press-to-presented-frame p95: printed against the baseline, never a failure (B.1.13)
    const p95 = reportedP95(reported, 200, EVENT_THRESHOLD_MS)
    await report(info, 'P6', {
      'P6 p95 (Event Timing)': p95 === null ? 'under 16' : p95,
      'P6 presses of 16 ms or more': reported.length,
      'P6 in-page p50': nearestRank(inPage, 0.5),
      'P6 in-page p95': nearestRank(inPage, 0.95),
      'P6 in-page max': Math.max(...inPage),
      'P6 work p50': nearestRank(work, 0.5),
      'P6 work p95': nearestRank(work, 0.95),
      'P6 work max': Math.max(...work),
    })
    expect(
      p6Passes(work),
      `P6: the presses' work p95 ${oneDecimal(nearestRank(work, 0.95))} ms > ${String(P6_LIMIT_MS)} ms`,
    ).toBe(true)
  })

  test('P7: no long task scrolling 10,000 blocks, pages leaving and returning', async ({ page }, info) => {
    await open(page, { blocks: 10_000, delay: 20 })
    await expect(page.getByText('Showing 100 of 10,000')).toBeVisible()
    const box = await page.getByRole('grid', { name: 'Transactions' }).boundingBox()
    const view = page.viewportSize()
    if (box === null || view === null) throw new Error('the grid is not drawn')
    await page.mouse.move(box.x + box.width / 2, Math.min(box.y + 200, view.height - 40))
    await frames(page, 4)
    const since = await page.evaluate(() => performance.now())
    // a step cap ends a run that makes no progress (a hang), never a time limit
    const CAP = 20_000
    let steps = 0
    for (; steps < CAP; steps += 1) {
      await page.mouse.wheel(0, 800)
      await frames(page, 1)
      if ((await drawn(page)).includes(10_000)) break
    }
    for (; steps < 2 * CAP; steps += 1) {
      await page.mouse.wheel(0, -800)
      await frames(page, 1)
      if ((await drawn(page)).includes(1)) break
    }
    expect(steps, 'the scroll reached both ends').toBeLessThan(2 * CAP)
    const until = await page.evaluate(() => performance.now())
    const r = await recorded(page)
    const inWindow = (t: number) => t >= since && t <= until
    const longTasks = r.longTasks.filter((e) => inWindow(e.start)).map((e) => e.duration)
    const reads = r.answers.filter((a) => inWindow(a.at))
    const forwardReads = reads.filter((a) => a.cursor?.includes('.next.') === true).length
    const backwardReads = reads.filter((a) => a.cursor?.includes('.prev.') === true).length
    await report(info, 'P7', {
      'P7 long tasks': longTasks.length,
      'P7 longest task': longTasks.length === 0 ? 0 : Math.max(...longTasks),
      'P7 pages read forwards': forwardReads,
      'P7 pages read backwards': backwardReads,
      'P7 wheel steps': steps,
      'P7 scroll ms': until - since,
    })
    expect(
      p7Passes({ longTasks, forwardReads, backwardReads, heldBound: HELD_PAGES }),
      `P7: long tasks over ${String(P7_LIMIT_MS)} ms: ${String(longTasks)}`,
    ).toBe(true)
  })
})

test.describe('[BL-0413] the controls: a page made slow on purpose is measured as slow', () => {
  test('P5 sees a 150 ms wait after the data', async ({ page }) => {
    const ms = await oneLoad(page, { blocks: 10_000, delay: FIRST_READ_MS, burnData: 150 })
    expect(ms).toBeGreaterThanOrEqual(150)
    expect(p5Passes([ms])).toBe(false)
  })

  test('P6 sees a 40 ms wait in each press', async ({ page }) => {
    await open(page, { blocks: 1000, delay: 0, burnKey: 40 })
    await expect(page.getByText('Showing 100 of 1,000')).toBeVisible()
    await page.locator('[role="grid"] [tabindex="0"]').first().focus()
    const { reported, inPage, work } = await pressDown(page, 20)
    expect(Math.min(...inPage)).toBeGreaterThanOrEqual(40)
    expect(Math.min(...work)).toBeGreaterThanOrEqual(40)
    expect(p6Passes(work)).toBe(false)
    // the report sees it too
    expect(reportedP95(reported, 20, EVENT_THRESHOLD_MS)).toBeGreaterThan(16)
  })

  test("P6 sees a 40 ms wait in the frame's scroll steps (the table's scroll handler runs there)", async ({ page }) => {
    await open(page, { blocks: 1000, delay: 0, burnScroll: 40 })
    await expect(page.getByText('Showing 100 of 1,000')).toBeVisible()
    await page.locator('[role="grid"] [tabindex="0"]').first().focus()
    // 60 presses from block 1: the view scrolls on most of them once the active row reaches its bottom
    const { work } = await pressDown(page, 60)
    expect(nearestRank(work, 0.95)).toBeGreaterThanOrEqual(40)
    expect(p6Passes(work)).toBe(false)
  })

  test('P6 sees a 40 ms wait in a window key listener added after the recorder (as the shell adds its own)', async ({
    page,
  }) => {
    await open(page, { blocks: 1000, delay: 0, burnLate: 40 })
    await expect(page.getByText('Showing 100 of 1,000')).toBeVisible()
    await page.locator('[role="grid"] [tabindex="0"]').first().focus()
    const { work } = await pressDown(page, 20)
    expect(Math.min(...work)).toBeGreaterThanOrEqual(40)
    expect(p6Passes(work)).toBe(false)
  })

  test('P7 sees an 80 ms task after each list answer', async ({ page }) => {
    await open(page, { blocks: 1000, delay: 0, burnData: 80 })
    await expect(page.getByText('Showing 100 of 1,000')).toBeVisible()
    await expect
      .poll(async () => {
        const r = await recorded(page)
        const first = r.answers[0]?.at ?? Number.POSITIVE_INFINITY
        return r.longTasks.filter((t) => t.start + t.duration >= first && t.duration >= 80).length
      })
      .toBeGreaterThan(0)
  })
})
