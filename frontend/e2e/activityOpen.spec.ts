// [CAP-ACT-PAGE] Activity opens at its top, the newest change in view, in the built app against the real sidecar (S1023,
// the S-U1/S-U2 UX red team's UX-1; the gallery's twin is `e2e/gallery/activity.spec.ts`). Ten changes are saved
// through the operations as the window saves them (`transactions.add`, then `changes.apply`), some with two
// postings and some with three, so the rows measure taller than the table's estimate and not all alike; the list is
// then taller than its region. Before S1023 the virtualizer read the short estimate as "the view is at the end" and
// followed every measured row down, so the list opened scrolled to its oldest rows. This spec writes to the demo, so it
// runs in a worker of its own (`ownRun`).
import type { APIRequestContext, Page } from '@playwright/test'

import { expect, test } from './harness/fixtures'
import type { Run } from './harness/policy'
import { settled } from './keys'

test.use({ ownRun: true, viewport: { width: 1400, height: 900 } })

// the table's estimate of ten rows (one line each) is shorter than the region; the measured rows are far taller
const COUNT = 10

interface Envelope<T> {
  data: T
}

/** Saves one change adding a transaction dated `date` with two or three postings; its change id. */
async function save(request: APIRequestContext, run: Run, ws: string, date: string, i: number): Promise<string> {
  const postings = [
    { account: 'Expenses:Food:Groceries', amount: `${String(10 + i)}.25`, commodity: 'USD' },
    ...(i % 3 === 0 ? [{ account: 'Expenses:Food:Dining', amount: '4.75', commodity: 'USD' }] : []),
    { account: 'Assets:Bank:Checking' },
  ]
  // a preview writes nothing, so it is asked again while the workspace is still warming (its retryable 409)
  const propose = () =>
    request.post(`${run.backend}/api/w/${ws}/ops/transactions.add`, {
      data: { date, payee: 'Corner Grocer', narration: `Groceries ${String(i)}`, postings },
    })
  let proposed = await propose()
  await expect(async () => {
    if (proposed.status() === 409) proposed = await propose()
    expect(proposed.status(), await proposed.text()).toBe(200)
  }).toPass({ timeout: 30_000 })
  const plan = (
    (await proposed.json()) as Envelope<{ plan_id: string; preview_hash: string; new_errors: { key: string }[] }>
  ).data
  const applied = await request.post(`${run.backend}/api/w/${ws}/ops/changes.apply`, {
    data: {
      plan_id: plan.plan_id,
      preview_hash: plan.preview_hash,
      acknowledged_error_keys: plan.new_errors.map((e) => e.key),
    },
  })
  expect(applied.status(), await applied.text()).toBe(200)
  const answer = ((await applied.json()) as Envelope<{ change_id: string; status: string }>).data
  expect(answer.status).toBe('applied')
  return answer.change_id
}

/** The region's `scrollTop` sampled over `frames` animation frames: the most it reached. */
const mostScrolled = (page: Page, frames: number) =>
  page.evaluate(async (n) => {
    const region = document.querySelector('[role="region"][aria-label="Changes"]')
    if (region === null) return -1
    let most = region.scrollTop
    for (let i = 0; i < n; i++) {
      await new Promise((resolve) => requestAnimationFrame(resolve))
      most = Math.max(most, region.scrollTop)
    }
    return most
  }, frames)

test.describe('[CAP-ACT-PAGE] Activity opens at its top (S1023)', () => {
  test('ten saved changes: the region at its top, the newest change the first row and in view', async ({
    page,
    request,
    run,
  }) => {
    // ten saves through the real engine, each a preview and an apply
    test.slow()
    // the open workspace's key, from the address a v0.3 path is rehomed to
    await page.goto('/activity')
    await expect(page).toHaveURL(/\/w\/[0-9a-f]{16}\/activity$/)
    const ws = /\/w\/([0-9a-f]{16})\//.exec(page.url())?.[1] ?? ''
    const ids: string[] = []
    for (let i = 0; i < COUNT; i++) ids.push(await save(request, run, ws, run.today, i))
    const newest = ids.at(-1) ?? ''

    await page.reload()
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Activity')
    await expect(page.getByText(`Showing ${String(COUNT)} of ${String(COUNT)} changes`)).toBeVisible()
    const region = page.getByRole('region', { name: 'Changes' })
    const first = page.getByRole('grid', { name: 'Changes' }).locator('tbody[id]').first()
    await expect(first).toBeVisible()
    await settled(page)
    // the newest change is the first row (newest first)
    expect(await first.getAttribute('id')).toMatch(new RegExp(`${encodeURIComponent(newest)}$`))
    // the list is taller than its region, else nothing could scroll and this would prove nothing
    expect(await region.evaluate((e) => e.scrollHeight > e.clientHeight + 100)).toBe(true)
    expect(await mostScrolled(page, 30)).toBe(0)
    const seen = await first.evaluate((row) => {
      const r = row.getBoundingClientRect()
      const box = row.closest('[role="region"]')?.getBoundingClientRect()
      return box !== undefined && r.top >= box.top && r.top < box.bottom
    })
    expect(seen).toBe(true)
  })
})
