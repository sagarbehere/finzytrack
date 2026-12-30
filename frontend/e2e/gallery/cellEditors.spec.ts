// [INV-33] [INV-15] [CAP-TXN-INLINE-EDIT] [CAP-UI-PICKERS] The grid's typed cell editors in real Chromium and WebKit
// (S1055, A-transactions TS15; Part A "Editing", board 3; B.2.3 "Editors in cells"), on the gallery's table in cell
// mode (`/dev/gallery/table?mode=cell`: invented transactions; the pickers read the invented list server's accounts
// and commodities). Keyboard only: Flag and "Tags and links" shown from the Columns menu, a flag kept and one refused,
// chips made and a word refused, an account picked by typing and ↓, R2-D10's words for a name that matches nothing,
// ⌫ clearing the Currency cell (R2-D27), Tab from the last column to the next row (R2-D39), ⌘F keeping an open
// cell's edit (R2-D1); axe with each editor open. "Last change" (`#change`) is the kept edit the page received.
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled, shortcutKeys } from '../keys'
import { quietDevClient } from './devClient'

async function openCells(page: Page, theme: 'light' | 'dark' = 'light'): Promise<void> {
  // the clock runs from an invented instant (see table.spec.ts's `openTable`: Vue's listeners under a frozen clock)
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await quietDevClient(page)
  await page.goto(`/dev/gallery/table?blocks=50&theme=${theme}&mode=cell`)
  await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
  // Flag and "Tags and links" are in the column menu (as on the Transactions page): shown by keyboard
  const button = page.getByRole('button', { name: 'Columns', exact: true })
  await button.focus()
  await page.keyboard.press('Enter')
  for (const name of ['Flag', 'Tags and links']) {
    await page.getByRole('menuitemcheckbox', { name }).focus()
    await page.keyboard.press(' ')
    await expect(page.getByRole('menuitemcheckbox', { name })).toHaveAttribute('aria-checked', 'true')
  }
  await page.keyboard.press('Escape')
  await expect(button).toBeFocused()
  await page.keyboard.press('Tab')
  await expect.poll(() => focusAt(page)).toEqual({ n: '1', line: 0, col: 1 })
}

// the columns (aria-colindex): 1 the checkbox, 2 #, 3 Date, 4 Flag, 5 Payee, 6 Narration, 7 Tags and links, 8 Account,
// 9 Amount, 10 Currency
const FLAG = 4
const TAGS = 7
const ACCOUNT = 8
const CURRENCY = 10

/** What has focus: a cell's block number, line (0-based) and column, with the open editor's text when focus is in one. */
const focusAt = (page: Page) =>
  page.evaluate(() => {
    const el = document.activeElement
    const td = el?.closest('td')
    const body = el?.closest('tbody')
    const tr = el?.closest('tr')
    if (el == null || td == null || body == null || tr == null) return { tag: el?.tagName ?? null }
    const first: (Element | undefined)[] = [...(body.querySelector('tr')?.querySelectorAll('td') ?? [])]
    return {
      n: first[1]?.textContent.trim() ?? '',
      line: [...body.querySelectorAll('tr')].indexOf(tr),
      col: Number(td.getAttribute('aria-colindex')),
      ...(el instanceof HTMLInputElement ? { editor: el.value } : {}),
    }
  })
const right = async (page: Page, n: number) => {
  for (let i = 0; i < n; i++) await page.keyboard.press('ArrowRight')
}
const change = (page: Page) => page.locator('#change')
const listbox = (page: Page) => page.getByRole('listbox')
const highlighted = (page: Page) => listbox(page).locator('[role="option"][aria-selected="true"]')

test.describe('[INV-33] S1055: the typed cell editors, keyboard only', () => {
  test('flag, chips, account, currency; ⌫ clears; Tab from the last column; ⌘F keeps the edit', async ({ page }) => {
    await openCells(page)
    const mod = (await shortcutKeys(page)).mod

    // Flag: `!` typed and kept; Enter moves down
    await right(page, FLAG - 1)
    await page.keyboard.press('Shift+!')
    await expect.poll(() => focusAt(page)).toEqual({ n: '1', line: 0, col: FLAG, editor: '!' })
    await page.keyboard.press('Enter')
    await expect(change(page)).toHaveText('flag of t0: !')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: FLAG })
    // a lower-case letter is refused, kept in the box with the reason; Esc keeps nothing
    await page.keyboard.press('a')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('alert').filter({ hasText: 'A flag is one character' })).toBeVisible()
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: FLAG, editor: 'a' })
    await page.keyboard.press('Escape')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: FLAG })
    await expect(change(page)).toHaveText('flag of t0: !')

    // Tags and links of #2 (`#work ^exp-118`): `#trip` Space makes a chip; `lunch` Space is refused and kept
    await right(page, TAGS - FLAG)
    await page.keyboard.press('Enter')
    await expect(page.getByRole('textbox', { name: 'Tags and links: #work ^exp-118' })).toBeFocused()
    await page.keyboard.type('#trip lunch ')
    await expect(page.getByRole('alert').filter({ hasText: 'Start a tag with # or a link with ^.' })).toBeVisible()
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: TAGS, editor: 'lunch' })
    await page.keyboard.press('Tab') // refused: the edit stays open
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: TAGS, editor: 'lunch' })
    for (let i = 0; i < 5; i++) await page.keyboard.press('Backspace')
    await page.keyboard.press('Tab')
    await expect(change(page)).toHaveText('tags of t1: #work ^exp-118 #trip')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: ACCOUNT })

    // Account: typing filters and highlights the first match; Enter keeps it and moves down
    await page.keyboard.type('bak')
    await expect(highlighted(page)).toContainText('Expenses:Food:Bakery')
    await expect(page.getByText(/^Accounts open on 2026-11-02 · 1 of \d+ · new names are not made here$/)).toBeVisible()
    await page.keyboard.press('Enter')
    await expect(change(page)).toHaveText('account of t1 line 1: Expenses:Food:Bakery')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 1, col: ACCOUNT })
    // a name that matches nothing: R2-D10's words; Enter keeps the editor open; Esc keeps nothing
    await page.keyboard.type('zzz')
    await expect(
      page.getByText('No account matches. Open new accounts before categorising (Accounts page).'),
    ).toBeVisible()
    await page.keyboard.press('Enter')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 1, col: ACCOUNT, editor: 'zzz' })
    await page.keyboard.press('Escape')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 1, col: ACCOUNT })

    // Currency (the last column): ⌫ clears it and opens the whole list (R2-D27); `us` highlights USD; Tab keeps it and,
    // on the transaction's last line, goes to the next transaction's first editable cell (R2-D39)
    await right(page, CURRENCY - ACCOUNT)
    await page.keyboard.press('Backspace')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 1, col: CURRENCY, editor: '' })
    await expect(listbox(page).getByRole('option')).toHaveCount(7)
    await page.keyboard.type('us')
    await expect(highlighted(page)).toHaveText('USD')
    await page.keyboard.press('Tab')
    await expect(change(page)).toHaveText('currency of t1 line 2: USD')
    await expect.poll(() => focusAt(page)).toEqual({ n: '3', line: 0, col: 3 })

    // R2-D1: ⌘F in an open cell keeps its edit, then goes to the page's filter field
    await right(page, 5 - 3)
    await page.keyboard.press('Enter')
    await page.keyboard.press('ArrowRight')
    await page.keyboard.type(' East')
    await page.keyboard.press(`${mod}+f`)
    await expect(change(page)).toHaveText(/^payee of t2: .+ East$/)
    await expect(page.getByRole('searchbox', { name: 'Filter' })).toBeFocused()
  })

  // S1055 fix round 1 (V2, V3): ⌘K and ⌘/ over an open cell; the text keys stay in a picker's box; the silent keys
  test('⌘K and ⌘/ act over an open cell; a picker left without a pick keeps the held value', async ({ page }) => {
    await openCells(page)
    const mod = (await shortcutKeys(page)).mod
    // a text cell (Payee of #1): ⌘K opens the page search with the typed edit kept
    await right(page, 5 - 1)
    await page.keyboard.press('Enter')
    await page.keyboard.press('ArrowRight')
    await page.keyboard.type(' West')
    await page.keyboard.press(`${mod}+k`)
    // the harness records the shell's action; the open cell keeps its text, and Enter keeps it
    await expect(page.locator('#shell')).toHaveText(/search/)
    await expect.poll(() => focusAt(page)).toMatchObject({ n: '1', line: 0, col: 5 })
    expect(((await focusAt(page)) as { editor?: string }).editor).toMatch(/ West$/)
    await page.keyboard.press('Enter')
    await expect(change(page)).toHaveText(/^payee of t0: .+ West$/)
    // the account picker of #1: `bak` highlights Bakery; ⌘/ lists the keys, and nothing is picked
    await page
      .locator('table[role="grid"] tbody:not([aria-hidden])')
      .first()
      .locator(`td[aria-colindex="${String(ACCOUNT)}"]`)
      .first()
      .focus()
    await page.keyboard.type('bak')
    await expect(highlighted(page)).toContainText('Expenses:Food:Bakery')
    await page.keyboard.press(`${mod}+/`)
    await expect(page.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(change(page)).toHaveText(/^payee of t0: .+ West$/)
    // a press elsewhere with a highlight: nothing picked (a highlight is not a choice)
    await page
      .locator(`td[aria-colindex="${String(ACCOUNT)}"]`)
      .first()
      .focus()
    await page.keyboard.type('bak')
    await expect(highlighted(page)).toContainText('Expenses:Food:Bakery')
    await page.getByRole('button', { name: 'Columns', exact: true }).click()
    await page.keyboard.press('Escape')
    await expect(change(page)).toHaveText(/^payee of t0: .+ West$/)
    await expect(page.locator('table[role="grid"] input')).toHaveCount(0)
  })

  test('@regression-guard in a picker’s box the text keys are the box’s; ⌘D ⌘E ⌘[ do nothing', async ({ page }) => {
    await openCells(page)
    const mod = (await shortcutKeys(page)).mod
    // a listener after every one of the page's: it sees whether the page took the press
    await page.evaluate(() => {
      const w = window as unknown as { __ftLast?: { key: string; taken: boolean } }
      window.addEventListener('keydown', (e) => {
        w.__ftLast = { key: e.key, taken: e.defaultPrevented }
      })
    })
    const last = () => page.evaluate(() => (window as unknown as { __ftLast?: unknown }).__ftLast ?? null)
    await right(page, ACCOUNT - 1)
    await page.keyboard.type('bak')
    const shell = await page.locator('#shell').textContent()
    for (const chord of ['a', 'c', 'x', 'v', 'z', 'd', 'e', '[']) {
      await page.keyboard.press(`${mod}+${chord}`)
      expect(await last(), chord).toEqual({ key: chord, taken: false })
      await expect.poll(() => focusAt(page), chord).toMatchObject({ n: '1', line: 0, col: ACCOUNT })
      await expect(page.locator('#shell')).toHaveText(shell ?? '')
    }
    await expect(change(page)).toHaveText('none')
    await page.keyboard.press('Escape')
    await expect(change(page)).toHaveText('none')
  })

  test('V4: the row’s ⋯ never covers the open Currency picker (1440 px)', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await openCells(page)
    await right(page, CURRENCY - 1)
    await page.keyboard.press('Enter')
    await expect(listbox(page)).toBeVisible()
    await expect(page.getByRole('button', { name: /^Actions for / })).toHaveCount(0)
    const box = await page.locator('table[role="grid"] input[role="combobox"]').boundingBox()
    expect(box).not.toBeNull()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('button', { name: /^Actions for / }).first()).toBeVisible()
  })

  for (const theme of ['light', 'dark'] as const)
    test(`axe passes with the account picker open and with a refused word (${theme}; INV-18)`, async ({ page }) => {
      await openCells(page, theme)
      await right(page, ACCOUNT - 1)
      await page.keyboard.type('foo')
      await expect(highlighted(page)).toBeVisible()
      await settled(page)
      await checkA11y(page)
      await page.keyboard.press('Escape')
      await page.keyboard.press('Home')
      await right(page, TAGS - 1)
      await page.keyboard.press('Enter')
      await page.keyboard.type('lunch ')
      await expect(page.getByRole('alert').filter({ hasText: 'Start a tag' })).toBeVisible()
      await settled(page)
      await checkA11y(page)
    })
})
