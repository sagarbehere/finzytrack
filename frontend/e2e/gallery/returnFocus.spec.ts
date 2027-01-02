// [INV-33] [CAP-TXN-DEEPLINK] Return focus in real Chromium and WebKit (S0224; A-transactions.md Part B, B.1.7, B.1.11,
// B.1.12; shared-layer §6 "Drill-down"), on the gallery's return page (`/dev/gallery/return/…`: the shell harness with
// a real web history, so Back and Forward are the browser's): a figure on Dashboards is a link that records its element
// id in the history entry and opens Transactions; ⌘[ (Back) lands on Dashboards with focus on that figure once the
// figures are drawn, else on the heading when the figure is gone. Nothing on Forward or on a reload. Keyboard only;
// invented figures (INV-23).
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled, shortcutKeys } from '../keys'
import { quietDevClient } from './devClient'

const WS = '0123456789abcdef'

async function open(page: Page, at: 'dashboards' | 'transactions', query = ''): Promise<void> {
  // Vue's listeners need a running clock (BL-0398; as the table spec): from an invented instant.
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await quietDevClient(page)
  await page.goto(`/dev/gallery/return/w/${WS}/${at}${query}`)
  const heading = at === 'dashboards' ? 'Dashboards' : 'Transactions'
  await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible()
}
const figure = (page: Page, name: RegExp) => page.getByRole('link', { name })
const GROCERIES = /^Groceries/

/** Opens a figure by keyboard: focus on it, then Enter. */
async function drill(page: Page, name: RegExp): Promise<void> {
  await figure(page, name).focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Transactions', level: 1 })).toBeVisible()
  await expect(figure(page, name)).toHaveCount(0)
}

test.describe('[INV-33] Back returns focus to the figure', () => {
  test('Back focuses the figure, once: Forward then Back takes no focus (verifier F5)', async ({ page }) => {
    await open(page, 'dashboards')
    const keys = await shortcutKeys(page) // the page's own system, once it is loaded
    await drill(page, GROCERIES)
    expect(new URL(page.url()).pathname).toBe(`/dev/gallery/return/w/${WS}/transactions`)
    await page.keyboard.press(`${keys.mod}+[`)
    await expect(page.getByRole('heading', { name: 'Dashboards', level: 1 })).toBeVisible()
    await expect(figure(page, GROCERIES)).toBeFocused()
    await page.keyboard.press(`${keys.mod}+]`)
    await expect(page.getByRole('heading', { name: 'Transactions', level: 1 })).toBeVisible()
    await page.keyboard.press(`${keys.mod}+[`)
    await expect(page.getByRole('heading', { name: 'Dashboards', level: 1 })).toBeVisible()
    await settled(page)
    await expect(figure(page, GROCERIES)).not.toBeFocused()
    await checkA11y(page)
  })

  test('the browser’s own Back does the same', async ({ page }) => {
    await open(page, 'dashboards')
    await drill(page, /^Rent/)
    await page.goBack()
    await expect(figure(page, /^Rent/)).toBeFocused()
  })

  test('a slow source: focus moves to the figure once the figures are drawn', async ({ page }) => {
    await open(page, 'dashboards', '?slow=1')
    const keys = await shortcutKeys(page)
    await expect(figure(page, GROCERIES)).toBeVisible()
    await drill(page, GROCERIES)
    await page.keyboard.press(`${keys.mod}+[`)
    await expect(page.getByText('Loading figures…')).toBeVisible()
    await expect(figure(page, GROCERIES)).toBeFocused()
  })

  test('the figure gone on return: the page’s heading', async ({ page }) => {
    await open(page, 'dashboards')
    const keys = await shortcutKeys(page) // the page's own system, once it is loaded
    await drill(page, /^Travel/)
    await page.keyboard.press(`${keys.mod}+[`)
    await expect(page.getByRole('heading', { name: 'Dashboards', level: 1 })).toBeFocused()
    await expect(figure(page, /^Travel/)).toHaveCount(0)
  })
})

test.describe('[INV-33] must not pass: no focus taken', () => {
  test('on Forward to the entry that recorded a figure', async ({ page }) => {
    await open(page, 'transactions')
    const keys = await shortcutKeys(page)
    await page.keyboard.press(`${keys.mod}+1`)
    await expect(page.getByRole('heading', { name: 'Dashboards', level: 1 })).toBeVisible()
    await drill(page, GROCERIES)
    await page.goBack() // Dashboards, focused
    await expect(figure(page, GROCERIES)).toBeFocused()
    await page.goBack() // Transactions
    await expect(page.getByRole('heading', { name: 'Transactions', level: 1 })).toBeVisible()
    await page.goForward() // Dashboards again, by Forward
    await expect(page.getByRole('heading', { name: 'Dashboards', level: 1 })).toBeVisible()
    await expect(figure(page, GROCERIES)).toBeVisible()
    await settled(page)
    await expect(figure(page, GROCERIES)).not.toBeFocused()
  })

  test('on a Back that is not from the drill: another page, then Back (verifier F5)', async ({ page }) => {
    await open(page, 'dashboards')
    const keys = await shortcutKeys(page)
    await drill(page, GROCERIES)
    await page.keyboard.press(`${keys.mod}+[`)
    await expect(figure(page, GROCERIES)).toBeFocused()
    await page.keyboard.press(`${keys.mod}+3`) // Transactions, by the sidebar's key: no drill
    await expect(page.getByRole('heading', { name: 'Transactions', level: 1 })).toBeVisible()
    await page.keyboard.press(`${keys.mod}+[`)
    await expect(page.getByRole('heading', { name: 'Dashboards', level: 1 })).toBeVisible()
    await expect(figure(page, GROCERIES)).toBeVisible()
    await settled(page)
    await expect(figure(page, GROCERIES)).not.toBeFocused()
  })

  test('on a reload of the source', async ({ page }) => {
    await open(page, 'dashboards')
    await drill(page, GROCERIES)
    await page.goBack()
    await expect(figure(page, GROCERIES)).toBeFocused()
    await page.reload()
    await expect(figure(page, GROCERIES)).toBeVisible()
    await settled(page)
    await expect(figure(page, GROCERIES)).not.toBeFocused()
  })
})
