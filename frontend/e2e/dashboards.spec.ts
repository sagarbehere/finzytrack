// [INV-33] [EP-31] [CAP-DASH-TABS] [CAP-DASH-PICKER] [CAP-DASH-URL] [CAP-DASH-PARAMS] The dashboards page's frame in the
// built app against the real sidecar and the demo ledger (S2538, BB1a; B-boards boards 1, 2 and 6): no dashboard ships
// yet, so the spec puts three files in the demo's folder (`ownRun`), as a person would, and reads them with ⌘R. By the
// keyboard alone: a dashboard from ⌘K, its year stepped and chosen, the tabs moved between, moved and closed, the
// picker. By the pointer: a tab dragged and closed. In a real browser: a run no longer wanted closes its request, and a
// narrow window scrolls the tabs, never the page.
import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import path from 'node:path'

import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from './harness/fixtures'
import { shortcutKeys, tabTo } from './keys'

test.use({ ownRun: true })

const YEAR = { name: 'year', label: 'Year', type: 'select', optionsFrom: 'years', default: { $gen: 'currentYear' } }
const MONTH = {
  name: 'month',
  label: 'Month',
  type: 'select',
  options: { $gen: 'monthOptions' },
  default: { $gen: 'currentMonth' },
}
const CURRENCY = {
  name: 'currency',
  label: 'Currency',
  type: 'select',
  optionsFrom: 'currencies',
  default: { $gen: 'defaultCurrency' },
}
const card = (id: string, title: string, sql: string, more: object = {}) => ({
  id,
  title,
  area: '1 / 1 / 2 / 3',
  steps: [{ id: 's', kind: 'sql', sql }],
  visualization: { type: 'table', columns: [{ key: 'n', label: 'N' }] },
  ...more,
})
const SPENT = "SELECT count(*) AS n FROM postings WHERE account_type = 'Expenses' AND year = :year"
const dashboard = (id: string, title: string, more: object) => ({
  schemaVersion: 3,
  id,
  title,
  description: `${title}, for the tests.`,
  layout: { columns: 12 },
  ...more,
})
const FILES = [
  dashboard('year-summary', 'Year Summary', {
    params: [YEAR, CURRENCY],
    period: { year: 'year' },
    widgets: [
      card('count', 'Entries', SPENT),
      card('own', 'In one currency', `${SPENT} AND currency = :currency`, {
        params: [{ ...CURRENCY, inherits: true }],
      }),
    ],
  }),
  dashboard('month-summary', 'Month Summary', {
    params: [YEAR, MONTH],
    period: { year: 'year', month: 'month' },
    widgets: [card('count', 'Entries', `${SPENT} AND month = :month`)],
  }),
  { ...dashboard('travel', 'Travel', { widgets: [] }), widgets: 'none' },
]

const folder = (workspace: string) => path.join(workspace, '.finzytrack/dashboards')
test.beforeEach(({ run }) => {
  mkdirSync(folder(run.workspace), { recursive: true })
  for (const f of FILES) writeFileSync(path.join(folder(run.workspace), `${f.id}.json`), JSON.stringify(f))
})

const tab = (page: Page, name: string) => page.getByRole('tab', { name, exact: true })
const entries = (page: Page) => page.getByRole('region', { name: 'Entries' })
async function open(page: Page): Promise<void> {
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto('/dashboard')
  await expect(tab(page, 'Year Summary')).toHaveAttribute('aria-selected', 'true')
  await expect(entries(page)).toContainText('Ready.')
}
const query = (page: Page) => Object.fromEntries(new URL(page.url()).searchParams)

test('a workspace with no dashboards says so; a file put in its folder is found by ⌘R', async ({ page, run }) => {
  rmSync(folder(run.workspace), { recursive: true })
  await page.goto('/')
  await expect(page.getByText('This workspace has no dashboards yet.')).toBeVisible()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dashboards')
  await checkA11y(page)
  mkdirSync(folder(run.workspace))
  writeFileSync(path.join(folder(run.workspace), 'year-summary.json'), JSON.stringify(FILES[0]))
  const { mod } = await shortcutKeys(page)
  await page.keyboard.press(`${mod}+r`)
  await expect(tab(page, 'Year Summary')).toBeVisible()
})

test('[INV-33] by the keyboard: ⌘K, the year, the tabs, their menu, the picker', async ({ page, run }) => {
  await open(page)
  const { mod } = await shortcutKeys(page)
  const year = Number(run.today.slice(0, 4))

  await page.keyboard.press(`${mod}+k`)
  await page.keyboard.type('month sum')
  await expect(page.getByRole('option', { name: 'Dashboards › Month Summary' })).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  await expect(tab(page, 'Month Summary')).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByRole('heading', { level: 1 })).toBeFocused()
  await expect(entries(page)).toContainText('Ready.')
  await checkA11y(page)

  // ⌥[ twelve times is the same month a year before; › there is not an end
  for (let i = 0; i < 12; i++) await page.keyboard.press('Alt+BracketLeft')
  await expect.poll(() => query(page)).toMatchObject({ tab: 'month-summary', year: String(year - 1) })
  await expect(entries(page)).toContainText('Ready.')

  // the list: ↓ opens it, typing narrows it, Enter chooses, and focus is on its control again
  await page.getByRole('heading', { level: 1 }).focus()
  await tabTo(page, String(year - 1))
  await page.keyboard.press('ArrowDown')
  const search = page.getByRole('combobox', { name: 'Search: Year' })
  await expect(search).toBeFocused()
  await checkA11y(page)
  await page.keyboard.type('current')
  await expect(page.getByRole('option')).toHaveText([`Current year (${String(year)})`])
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: `Year Current year (${String(year)})` })).toBeFocused()
  expect(query(page)['year']).toBeUndefined()

  // the tabs: one stop; ← opens, ⇧→ moves, Shift+F10 the menu, Close the neighbour
  await tab(page, 'Month Summary').focus()
  await page.keyboard.press('ArrowLeft')
  await expect(tab(page, 'Year Summary')).toBeFocused()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Year Summary')
  await page.keyboard.press('Shift+ArrowRight')
  await expect(page.getByRole('tab')).toHaveText(['Month Summary', 'Year Summary'])
  await expect(tab(page, 'Year Summary')).toBeFocused()
  await page.keyboard.press('Shift+F10')
  await expect(page.getByRole('menu', { name: 'Menu for Year Summary' })).toBeVisible()
  await checkA11y(page)
  await page.keyboard.press('End')
  await expect(page.getByRole('menuitem', { name: 'Close' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('tab')).toHaveText(['Month Summary'])
  await expect(tab(page, 'Month Summary')).toBeFocused()
  await page.keyboard.press('Shift+F10')
  await expect(page.getByRole('menu', { name: 'Menu for Month Summary' })).toBeVisible()
  await page.keyboard.press('End')
  await page.keyboard.press('Enter')
  await expect(page.getByText('No dashboard open.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Open a dashboard…' })).toBeFocused()

  // the picker; a broken file says why in its own tab
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: 'Open a dashboard' })).toBeVisible()
  await checkA11y(page)
  await page.keyboard.type('trav')
  await expect(page.getByRole('option')).toHaveCount(1)
  await page.keyboard.press('Enter')
  await expect(tab(page, 'Travel')).toBeFocused()
  await expect(page.getByText('This dashboard cannot run: its recipe has a mistake.')).toBeVisible()
})

test('a run no longer wanted closes its request; the new one is drawn', async ({ page, run }) => {
  await open(page)
  let release = () => {}
  const released = new Promise<void>((resolve) => {
    release = resolve
  })
  const last = String(Number(run.today.slice(0, 4)) - 1)
  await page.route('**/ops/dashboards.run', async (route) => {
    if (route.request().postData()?.includes(last) === true) await released
    await route.fallback()
  })
  const started = page.waitForRequest('**/ops/dashboards.run')
  await page.getByRole('button', { name: /^Previous year/ }).click()
  const old = await started
  const ended = page.waitForEvent('requestfailed', (r) => r === old)
  await page.getByRole('button', { name: /^Next year/ }).click()
  await ended
  release()
  await expect(entries(page)).toContainText('Ready.')
  expect(query(page)).toEqual({ tab: 'year-summary' })
})

test('[EP-31] the pointer drags and closes a tab; a narrow window scrolls the tabs, not the page', async ({ page }) => {
  await open(page)
  const from = await tab(page, 'Year Summary').boundingBox()
  const to = await tab(page, 'Month Summary').boundingBox()
  if (from === null || to === null) throw new Error('no tabs')
  await page.mouse.move(from.x + 20, from.y + 10)
  await page.mouse.down()
  await page.mouse.move(to.x + to.width + 10, to.y + 10, { steps: 4 })
  await page.mouse.up()
  await expect(page.getByRole('tab')).toHaveText(['Month Summary', 'Year Summary'])
  await expect(tab(page, 'Year Summary')).toHaveAttribute('aria-selected', 'true')

  await page.setViewportSize({ width: 400, height: 800 })
  const wide = await page.evaluate(() => {
    const main = document.querySelector('main')
    return main === null ? 1 : main.scrollWidth - main.clientWidth
  })
  expect(wide).toBe(0)
  await expect(page.getByRole('button', { name: 'Menu for Year Summary' })).toBeInViewport()
  await expect(tab(page, 'Year Summary')).toBeInViewport()
  await page.setViewportSize({ width: 1280, height: 800 })
  await page
    .locator('[data-slot="ft-tab"]', { has: tab(page, 'Year Summary') })
    .locator('button')
    .last()
    .click()
  await expect(page.getByRole('tab')).toHaveText(['Month Summary'])
})
