// [INV-33] The shell, driven by the keyboard alone (S0175; BL-0329's first flow; the board `Shortcuts.dc.html`): no
// mouse event is sent anywhere in this file. It reaches every action the shell offers, checks the focus order, the
// visible focus ring, focus return after each dialog and menu, and that shortcuts stay silent while typing in a field.
// The run's sidecar answers `GET /api/boot` (the preview origin's /api is the run's sidecar, e2e/harness), and the
// demo workspace is READY, so the shell is active. The flows press the key the page uses: ⌘ where it sees an Apple
// system (WebKit's Desktop Safari), Ctrl elsewhere (Chromium's Desktop Chrome emulates Windows; e2e/keys.ts).
import type { Locator, Page } from '@playwright/test'

import { checkA11y, expect, test } from './harness/fixtures'
import { activityRead, readsOf, settled, shortcutKeys, type Keys } from './keys'

/** The accessible name of the focused element, or its text, so the focus order reads as the user hears it. */
async function focusedName(page: Page): Promise<string> {
  return page.evaluate(() => {
    const el = document.activeElement
    if (!el || el === document.body) return '(body)'
    const label = el.getAttribute('aria-label')
    if (label) return label
    const copy = el.cloneNode(true) as Element
    for (const hidden of copy.querySelectorAll('[aria-hidden="true"]')) hidden.remove()
    const text = copy.textContent.replace(/\s+/g, ' ').trim()
    return text || el.tagName.toLowerCase()
  })
}

async function ringShown(locator: Locator): Promise<boolean> {
  return locator.evaluate((el) => {
    const s = getComputedStyle(el)
    return (s.outlineStyle !== 'none' && s.outlineWidth !== '0px') || s.boxShadow !== 'none'
  })
}

async function openShell(page: Page, path = '/accounts'): Promise<Keys> {
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto(path)
  await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: /Accounts/ })).toBeVisible()
  return shortcutKeys(page)
}

const nav = (page: Page) => page.getByRole('navigation', { name: 'Main' })

test.describe('[INV-33] [CAP-UI-NAV] [CAP-UI-HISTORY-BUTTONS] [CAP-UI-SIDEBAR-RESIZE] [CAP-UI-THEME] the shell by keyboard alone', () => {
  test('Tab moves in reading order: skip link, sidebar, top bar; the skip link moves focus to the page', async ({
    page,
  }) => {
    const { hint } = await openShell(page)
    const order: string[] = []
    for (let i = 0; i < 11; i++) {
      await page.keyboard.press('Tab')
      order.push(await focusedName(page))
    }
    expect(order).toEqual([
      'Skip to content',
      `Workspace: workspace (${hint('O')})`,
      'Accounts',
      'Settings',
      'Resize the sidebar',
      `Go back (${hint('[')})`,
      `Go forward (${hint(']')})`,
      `Refresh page (${hint('R')})`,
      `Search (${hint('K')})`,
      'Notifications',
      'Theme: system. Switch to light',
    ])
    await page.keyboard.press('Shift+Tab')
    await page.keyboard.press('Shift+Tab')
    await expect(page.getByRole('combobox', { name: `Search (${hint('K')})` })).toBeFocused()
    // Back to the start: the skip link shows when focused and takes focus to the main region.
    await page.goto('/accounts')
    await page.keyboard.press('Tab')
    const skip = page.getByRole('link', { name: 'Skip to content' })
    await expect(skip).toBeFocused()
    await expect(skip).toBeInViewport()
    expect(await ringShown(skip)).toBe(true)
    await page.keyboard.press('Enter')
    await expect(page.locator('main#main')).toBeFocused()
    await checkA11y(page)
  })

  test('↑ and ↓ move between the pages, Enter opens one, and the focus ring shows', async ({ page }) => {
    await openShell(page)
    await page.keyboard.press('Tab')
    await page.keyboard.press('Tab')
    await page.keyboard.press('Tab')
    const accounts = nav(page).getByRole('link', { name: /Accounts/ })
    await expect(accounts).toBeFocused()
    expect(await ringShown(accounts)).toBe(true)
    await page.keyboard.press('ArrowDown')
    await expect(nav(page).getByRole('link', { name: /Budgets/ })).toBeFocused()
    await page.keyboard.press('ArrowUp')
    await page.keyboard.press('ArrowUp')
    await expect(nav(page).getByRole('link', { name: /Transactions/ })).toBeFocused()
    await page.keyboard.press('End')
    await expect(nav(page).getByRole('link', { name: /AI Assistant/ })).toBeFocused()
    await page.keyboard.press('ArrowDown')
    await expect(nav(page).getByRole('link', { name: /Dashboards/ })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/dashboards$/)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dashboards')
    await expect(nav(page).getByRole('link', { name: /Dashboards/ })).toHaveAttribute('aria-current', 'page')
  })

  test('⌘1-⌘8 and ⌘, open every page (⌘7 is Activity, S0252); ⌘[ and ⌘] go back and forward', async ({ page }) => {
    const { mod } = await openShell(page)
    const pages: [string, string, string][] = [
      ['1', '/dashboards', 'Dashboards'],
      ['2', '/import', 'Import'],
      ['3', '/transactions', 'Transactions'],
      ['4', '/accounts', 'Accounts'],
      ['5', '/budgets', 'Budgets'],
      ['6', '/investments', 'Investments'],
      ['7', '/activity', 'Activity'],
      ['8', '/assistant', 'AI Assistant'],
      [',', '/settings', 'Settings'],
    ]
    for (const [key, path, title] of pages) {
      // S0252: Activity's first reads answer before the next page (leaving at once would abort them)
      // S0329: Accounts (⌘4) read the accounts Activity's field shares
      const read = path === '/activity' ? activityRead(page, { catalog: false }) : null
      // lane/accounts' merge of next: Accounts' own reads answer before the next page, as Activity's; S1045: and
      // Transactions' (the list, the totals and the accounts its field reads)
      const accountsReads = path === '/accounts' || path === '/transactions' ? readsOf(page) : null
      await page.keyboard.press(`${mod}+${key}`)
      await expect(page).toHaveURL(new RegExp(`${path}$`))
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(title)
      await expect(page).toHaveTitle(`${title} - Finzytrack`)
      await read
      await accountsReads?.()
    }
    await page.keyboard.press(`${mod}+[`)
    await expect(page).toHaveURL(/\/assistant$/)
    await page.keyboard.press(`${mod}+[`)
    await expect(page).toHaveURL(/\/activity$/)
    await page.keyboard.press(`${mod}+]`)
    await expect(page).toHaveURL(/\/assistant$/)
  })

  test('⌘K focuses the search; typing finds a page and Enter opens it; shortcuts are silent while typing', async ({
    page,
  }) => {
    const { mod, hint } = await openShell(page)
    await page.keyboard.press(`${mod}+k`)
    const search = page.getByRole('combobox', { name: `Search (${hint('K')})` })
    await expect(search).toBeFocused()
    // Silent while typing: ⌘1 and ? do nothing in the field.
    await page.keyboard.press(`${mod}+1`)
    await page.keyboard.press('?')
    await expect(page).toHaveURL(/\/accounts$/)
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(search).toBeFocused()
    await page.keyboard.press('Backspace') // the ? typed above
    await page.keyboard.type('budg')
    await expect(page.getByRole('option', { name: 'Budgets' })).toBeVisible()
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/budgets$/)
    await expect(page.locator('main#main')).toBeFocused()
    await expect(search).toHaveValue('')
    // Esc closes the list and keeps the user where they were.
    await page.keyboard.press(`${mod}+k`)
    await page.keyboard.type('zzz')
    await expect(page.getByText('No page matches.')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.getByText('No page matches.')).toHaveCount(0)
    await expect(page).toHaveURL(/\/budgets$/)
  })

  test('? opens the shortcut list, which takes focus; Esc closes it and gives focus back', async ({ page }) => {
    const { mod } = await openShell(page)
    await page.keyboard.press('Tab')
    await page.keyboard.press('Tab')
    await page.keyboard.press('Tab') // the current page's link
    await page.keyboard.press('?')
    const dialog = page.getByRole('dialog', { name: 'Keyboard shortcuts' })
    await expect(dialog).toBeVisible()
    await expect(dialog).toContainText(
      mod === 'Meta' ? 'On Windows and Linux, Ctrl instead of ⌘.' : 'On a Mac, ⌘ instead of Ctrl.',
    )
    for (const row of ['Dashboards', 'Settings', 'Go back', 'Refresh the page', 'Show this list'])
      await expect(dialog).toContainText(row)
    expect(await dialog.evaluate((el) => el.contains(document.activeElement))).toBe(true)
    // Page shortcuts are silent while the dialog is open.
    await page.keyboard.press(`${mod}+1`)
    await expect(page).toHaveURL(/\/accounts$/)
    await checkA11y(page)
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await expect(nav(page).getByRole('link', { name: /Accounts/ })).toBeFocused()
  })

  test('the theme button cycles system, light, dark and back; the page follows', async ({ page }) => {
    await openShell(page)
    const html = page.locator('html')
    for (let i = 0; i < 11; i++) await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: 'Theme: system. Switch to light' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('button', { name: 'Theme: light. Switch to dark' })).toBeFocused()
    await expect(html).not.toHaveClass(/(^|\s)dark(\s|$)/)
    await page.keyboard.press('Enter')
    await expect(page.getByRole('button', { name: 'Theme: dark. Switch to system' })).toBeFocused()
    await expect(html).toHaveClass(/(^|\s)dark(\s|$)/)
    await settled(page)
    await checkA11y(page)
    await page.keyboard.press('Space')
    await expect(page.getByRole('button', { name: 'Theme: system. Switch to light' })).toBeFocused()
    await expect(html).not.toHaveClass(/(^|\s)dark(\s|$)/)
    // Under "system" the page follows the OS live.
    await page.emulateMedia({ colorScheme: 'dark' })
    await expect(html).toHaveClass(/(^|\s)dark(\s|$)/)
  })

  test('the sidebar edge resizes with the arrow keys and keeps its width after a reload', async ({ page }) => {
    await openShell(page)
    for (let i = 0; i < 5; i++) await page.keyboard.press('Tab')
    const edge = page.getByRole('separator', { name: 'Resize the sidebar' })
    await expect(edge).toBeFocused()
    expect(await ringShown(edge)).toBe(true)
    const before = (await nav(page).boundingBox())?.width ?? 0
    await page.keyboard.press('ArrowRight')
    await page.keyboard.press('ArrowRight')
    await expect(edge).toHaveAttribute('aria-valuenow', '272')
    expect(Math.round((await nav(page).boundingBox())?.width ?? 0)).toBe(Math.round(before) + 32)
    await page.reload()
    await expect(page.getByRole('separator', { name: 'Resize the sidebar' })).toHaveAttribute('aria-valuenow', '272')
    // S0247: the shell is ready before the first Tab (the CI run on c8515a00 saw the Enter land elsewhere once)
    await expect(nav(page).getByRole('link', { name: /Accounts/ })).toBeVisible()
    await settled(page)
    for (let i = 0; i < 5; i++) await page.keyboard.press('Tab')
    await expect(edge).toBeFocused()
    await page.keyboard.press('Enter') // back to the default width
    await expect(edge).toHaveAttribute('aria-valuenow', '240')
  })

  test('⌘O opens the workspace menu and the bell opens the notifications; Esc gives focus back', async ({ page }) => {
    const { mod, hint } = await openShell(page)
    await page.keyboard.press(`${mod}+o`)
    // S0196: the menu is the switcher list; the harness's one workspace is the open one
    const menu = page.getByRole('dialog', { name: 'Workspaces' })
    await expect(menu).toBeVisible()
    await expect(menu.getByRole('button', { name: /workspace.*Open now/ })).toBeFocused()
    await checkA11y(page)
    await page.keyboard.press('Escape')
    await expect(menu).toHaveCount(0)
    await expect(page.getByRole('button', { name: `Workspace: workspace (${hint('O')})` })).toBeFocused()
    for (let i = 0; i < 8; i++) await page.keyboard.press('Tab')
    const bell = page.getByRole('button', { name: 'Notifications' })
    await expect(bell).toBeFocused()
    await page.keyboard.press('Enter')
    const panel = page.getByRole('dialog', { name: 'Notifications' })
    await expect(panel).toContainText('No notifications.')
    await checkA11y(page) // S0200: the panel open (drawn at the end of the page by the vendored popover)
    await page.keyboard.press('Escape')
    await expect(panel).toHaveCount(0)
    await expect(bell).toBeFocused()
  })

  test('[S0203 E10a, Q1] ⌘R reads the data again and never reloads the window, in a field and under a dialog too', async ({
    page,
  }) => {
    const { mod, hint } = await openShell(page, '/budgets')
    const boots: string[] = []
    page.on('request', (r) => {
      if (new URL(r.url()).pathname === '/api/boot') boots.push(r.url())
    })
    // A value kept only in the page's memory: a window reload would lose it.
    await page.evaluate(() => Reflect.set(window, '__ftS0203', 'kept'))
    // ⌘R reads again; a press while a read is still running joins it (cancelRefetch: false), so each step presses until
    // a new read is seen
    const refresh = async () => {
      const before = boots.length
      await expect(async () => {
        await page.keyboard.press(`${mod}+r`)
        expect(boots.length).toBeGreaterThan(before)
      }).toPass()
    }
    await refresh()
    const search = page.getByRole('combobox', { name: `Search (${hint('K')})` })
    await search.focus()
    await refresh() // in a field
    await expect(search).toBeFocused()
    await page.keyboard.press('Escape')
    await page.locator('main').focus()
    await page.keyboard.press('?')
    const list = page.getByRole('dialog', { name: /Keyboard shortcuts/i })
    await expect(list).toBeVisible()
    await refresh() // under a dialog
    await expect(list).toBeVisible()
    expect(await page.evaluate(() => Reflect.get(window, '__ftS0203') as unknown)).toBe('kept')
    await page.keyboard.press('Escape')
    await expect(list).toBeHidden()
    await expect(page).toHaveURL(/\/budgets$/)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Budgets')
  })
})
