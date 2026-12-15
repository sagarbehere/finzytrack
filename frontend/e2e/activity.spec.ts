// [INV-33] [CAP-ACT-PAGE] The Activity page in the built app against the real sidecar, by the keyboard alone (S0252;
// S-U2 Part A "The Activity page", "Keyboard map"; board 7): ⌘7 opens it (and page search finds it); the demo
// workspace's trail holds no change, so it says "No changes yet."; Tab goes from the skip link through the filter bar
// (the period's segments, More, the account field, Who, Reviewed, "+ Filter") in that order; a period chosen by Enter
// writes the URL and reads the list again, now "No changes match these filters." with Clear filters, which leaves All
// (the URL's query empty) and puts focus back in the bar. Every control is reached by Tab (`tabTo`), never by
// `locator.focus()` (S0252 verifier F8). axe on each state. `/` from the table to the bar needs rows, so it is the gallery
// flow's (`e2e/gallery/activity`), as are the filled list, the outside rows, the damaged card with Tab to its buttons,
// and the cards at 400 px.
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from './harness/fixtures'
import { shortcutKeys, tabTo } from './keys'

async function openActivity(page: Page): Promise<void> {
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dashboards')
  const { mod } = await shortcutKeys(page)
  await page.keyboard.press(`${mod}+7`)
  await expect(page).toHaveURL(/\/w\/[0-9a-f]{16}\/activity$/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Activity')
  await expect(page).toHaveTitle('Activity - Finzytrack')
}

const focusedName = (page: Page) =>
  page.evaluate(() => {
    const el = document.activeElement
    // a text box by its label (S0314: the period's From and To)
    const label = el instanceof HTMLInputElement ? (el.labels?.[0]?.textContent.trim() ?? null) : null
    return el === null ? '' : (el.getAttribute('aria-label') ?? label ?? el.textContent.trim())
  })

test.describe('[INV-33] [CAP-ACT-PAGE] Activity by the keyboard alone', () => {
  test('⌘7 opens it; an empty trail says so; Tab walks the bar; a period, then Clear filters', async ({ page }) => {
    await openActivity(page)
    await expect(page.getByText('No changes yet.')).toBeVisible()
    await expect(page.getByText('Changes you or an agent save appear here.')).toBeVisible()
    await checkA11y(page)

    // from the skip link into the page: the bar's controls in order
    await page.keyboard.press('Tab')
    await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()
    await page.keyboard.press('Enter')
    const seen: string[] = []
    for (let i = 0; i < 16; i++) {
      await page.keyboard.press('Tab')
      const name = await focusedName(page)
      seen.push(name)
      if (name.startsWith('Reviewed')) break
    }
    expect(seen.slice(0, 8)).toEqual([
      'All time',
      'Year to date',
      'This month',
      'More periods',
      'From',
      'Choose a date for From',
      'To',
      'Choose a date for To',
    ])
    expect(seen).toContain('Who: All')
    expect(seen.at(-1)).toBe('Reviewed: All')
    // no text field on this page
    await expect(page.getByRole('searchbox')).toHaveCount(0)

    // a period by Enter: the URL and the read follow
    await tabTo(page, 'This month')
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/activity\?period=mtd$/)
    await expect(page.getByText('No changes match these filters.')).toBeVisible()
    await checkA11y(page)
    const clear = page.getByRole('button', { name: 'Clear filters' })
    await tabTo(page, 'Clear filters')
    await expect(clear).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/activity$/)
    await expect(page.getByText('No changes yet.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'All time', exact: true })).toBeFocused()
  })

  test('Who and Reviewed by the keyboard: Enter opens the choices, ↓ and Enter choose; the URL says it', async ({
    page,
    run,
  }) => {
    // The harness freezes the page's clock; Vue then runs only the first of its listeners on an event's path (`_vts`, by
    // `Date.now()`), which leaves Reka's menu keys unrun: the clock runs here from the run's instant (as the gallery's
    // table tests do)
    await page.clock.setSystemTime(new Date(run.frozenAt))
    await openActivity(page)
    await page.getByRole('heading', { level: 1 }).focus()
    await tabTo(page, 'Who: All')
    await page.keyboard.press('Enter')
    const who = page.getByRole('menu', { name: 'Who' })
    await expect(who).toBeVisible()
    await expect(who.getByRole('menuitemradio')).toHaveText(['All', 'You', 'AI Assistant'])
    // Enter opens the menu with focus on its first choice; ↓ moves to the next
    await expect(who.getByRole('menuitemradio', { name: 'All' })).toBeFocused()
    await page.keyboard.press('ArrowDown')
    await expect(who.getByRole('menuitemradio', { name: 'You' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/activity\?kind=window$/)
    await expect(page.getByRole('button', { name: 'Who: You' })).toBeFocused()
    await expect(page.getByText('Outside changes show only with no filter but the period.')).toBeVisible()
    await tabTo(page, 'Reviewed: All')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('menuitemradio', { name: 'All' })).toBeFocused()
    await page.keyboard.press('ArrowDown')
    await expect(page.getByRole('menuitemradio', { name: 'Not reviewed' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/kind=window/)
    await expect(page).toHaveURL(/reviewed=false/)
    await expect(page.getByText('No changes match these filters.')).toBeVisible()
    await checkA11y(page)
  })

  test('page search finds Activity', async ({ page }) => {
    await page.goto('/dashboard')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dashboards')
    const { mod } = await shortcutKeys(page)
    await page.keyboard.press(`${mod}+k`)
    await page.keyboard.type('activ')
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/activity$/)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Activity')
  })
})
