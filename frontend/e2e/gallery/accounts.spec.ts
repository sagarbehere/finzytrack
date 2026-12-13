// [INV-33] [INV-15] [CAP-UI-PICKERS] [CAP-TXN-QUERY] The filter bar's account field and "Account type" in real Chromium
// and WebKit (S0241, BL-0420; A-transactions.md Part A "Filter bar", Part B B.1.9, B.1.11 row "AccountCombobox"), on
// the gallery's filters page (`/dev/gallery/filters/…`: the paged table and the FilterBar over the invented server,
// which answers `accounts.list` too, with a web history). Keyboard only. "Last read:" is the list input the invented
// server last received, so each flow checks that the read sends exactly what the bar shows. Invented data only
// (INV-23): the invented server's accounts (`INVENTED_ACCOUNTS`), among them a closed one, one written with a combining
// accent, CJK and right-to-left names and a very long one, and (S0245) the parents `accounts.list` answers
// (`declared: false`), offered by the filter's field as "Expenses (and sub-accounts)".
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled } from '../keys'
import { quietDevClient } from './devClient'

const WS = '0123456789abcdef'
const NOW = Date.parse('2026-12-05T03:00:00Z')

async function open(page: Page, query = '', theme: 'light' | 'dark' = 'light') {
  await page.clock.setSystemTime(NOW)
  await quietDevClient(page)
  await page.goto(`/dev/gallery/filters/w/${WS}/transactions?period=all${query}&blocks=300&delay=40&theme=${theme}`)
  await expect(page.getByRole('heading', { name: 'Transactions', level: 1 })).toBeVisible()
}
const read = async (page: Page): Promise<Record<string, unknown>> => {
  const text = (await page.locator('#last-read').textContent()) ?? 'none'
  return text === 'none' ? {} : (JSON.parse(text) as Record<string, unknown>)
}
const url = (page: Page) => Object.fromEntries(new URL(page.url()).searchParams)
const chips = (page: Page) => page.getByRole('search', { name: 'Filters' }).locator('.bg-chip')
const field = (page: Page) => page.getByRole('button', { name: 'Filter by account: Any account' })
const searchBox = (page: Page) => page.getByRole('combobox', { name: 'Search accounts (Filter by account)' })
const listbox = (page: Page) => page.getByRole('listbox')
const highlighted = (page: Page) => listbox(page).locator('[role="option"][data-highlighted]')
const textField = (page: Page) => page.getByRole('searchbox', { name: 'Search payee, narration, memo and metadata' })
const addFilter = (page: Page) => page.getByRole('button', { name: 'Filter', exact: true })

/** `?accounts=fail` (the first two accounts reads fail): opens the page and waits until its own accounts read has
 * failed, so the field's opening reads again (the second failure) and the next read succeeds. Opened while the page's
 * read was still out (under load), the field read nothing, and Try again met the second failure (S0271, BL-0479). */
async function openFailing(page: Page, theme: 'light' | 'dark' = 'light') {
  await open(page, '&accounts=fail', theme)
  await expect(page.locator('#accounts-read')).toHaveText('error')
}

/** Tab from the text field to the account field, then Enter: the popup opens with focus in its search box. */
async function openField(page: Page): Promise<void> {
  await textField(page).focus()
  await page.keyboard.press('Tab')
  await expect(field(page)).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(searchBox(page)).toBeFocused()
}

/** S0287: the page drawing late, forced. Every `requestAnimationFrame` callback the page asks for is held, not run, until
 * `drawFrames`; then they run at the next frame, in order. Keys pressed meanwhile arrive before any of them, as on a
 * busy page that has not drawn since the popup opened or the text changed (CI's loaded runners). Playwright's own
 * polling runs in its own world, so `expect` still works while frames are held. */
async function holdFrames(page: Page): Promise<void> {
  await page.evaluate(() => {
    const w = window as unknown as { __held?: FrameRequestCallback[]; __draw?: () => void }
    const real = window.requestAnimationFrame.bind(window)
    const held: FrameRequestCallback[] = []
    w.__held = held
    window.requestAnimationFrame = (cb) => {
      held.push(cb)
      return 0
    }
    w.__draw = () => {
      window.requestAnimationFrame = real
      for (const cb of held.splice(0)) real(cb)
    }
  })
}
async function drawFrames(page: Page): Promise<void> {
  await page.evaluate(() => {
    ;(window as unknown as { __draw: () => void }).__draw()
  })
  await settled(page)
}

test.describe('[INV-33] the account field, keyboard only', () => {
  test('Tab, Enter, type, Enter picks the first match; the chip takes the field’s place with focus on its ×', async ({
    page,
  }) => {
    await open(page)
    await openField(page)
    await page.keyboard.type('groc')
    await expect(highlighted(page)).toHaveText('Expenses:Food:Groceries')
    await page.keyboard.press('Enter')
    const remove = page.getByRole('button', {
      name: 'Remove filter: Account: Expenses:Food:Groceries (and sub-accounts)',
    })
    await expect(remove).toBeFocused()
    await expect(chips(page)).toHaveText(['Account: Expenses:Food:Groceries (and sub-accounts)'])
    await expect(field(page)).toHaveCount(0)
    await expect(listbox(page)).toHaveCount(0)
    await expect.poll(() => url(page)['account']).toBe('Expenses:Food:Groceries')
    await expect.poll(() => read(page)).toMatchObject({ account: 'Expenses:Food:Groceries', account_match: 'subtree' })
    // × by Enter: the filter goes, the field comes back, and it opens again with an empty search
    await page.keyboard.press('Enter')
    await expect(chips(page)).toHaveCount(0)
    await expect(addFilter(page)).toBeFocused()
    await expect.poll(() => url(page)['account']).toBeUndefined()
    await openField(page)
    await expect(searchBox(page)).toHaveValue('')
  })

  test('↓ and Alt+↓ open it; ↑/↓ move; Esc closes with focus back on the field; nothing is picked', async ({
    page,
  }) => {
    await open(page)
    await field(page).focus()
    await page.keyboard.press('ArrowDown')
    await expect(searchBox(page)).toBeFocused()
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    // nothing typed, nothing highlighted: Enter on an untouched list picks nothing
    await expect(highlighted(page)).toHaveCount(0)
    await page.keyboard.press('ArrowDown')
    await expect(highlighted(page)).toHaveCount(1)
    const a = (await highlighted(page).textContent()) ?? ''
    await page.keyboard.press('ArrowDown')
    await expect(highlighted(page)).not.toHaveText(a)
    const b = (await highlighted(page).textContent()) ?? ''
    await page.keyboard.press('ArrowUp')
    await expect(highlighted(page)).toHaveText(a)
    await page.keyboard.press('ArrowDown')
    await expect(highlighted(page)).toHaveText(b)
    await page.keyboard.press('Escape')
    await expect(listbox(page)).toHaveCount(0)
    await expect(field(page)).toBeFocused()
    await page.keyboard.press('Alt+ArrowDown')
    await expect(searchBox(page)).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(field(page)).toBeFocused()
    await expect(chips(page)).toHaveCount(0)
    expect(url(page)['account']).toBeUndefined()
  })

  test('Tab and Shift+Tab leave the open popup as if it had never opened', async ({ page }) => {
    await open(page)
    await openField(page)
    await page.keyboard.type('trans')
    await page.keyboard.press('Tab')
    await expect(listbox(page)).toHaveCount(0)
    await expect(addFilter(page)).toBeFocused()
    await page.keyboard.press('Shift+Tab')
    await expect(field(page)).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(searchBox(page)).toBeFocused()
    await page.keyboard.press('Shift+Tab')
    await expect(listbox(page)).toHaveCount(0)
    await expect(textField(page)).toBeFocused()
    await expect(chips(page)).toHaveCount(0)
  })

  test('a parent is offered as “Expenses (and sub-accounts)”: Enter sets its chip, the read and the footer’s headline (S0245)', async ({
    page,
  }) => {
    await open(page)
    await openField(page)
    await page.keyboard.type('expenses')
    // every keystroke highlights the first match a frame later; ↓ waits for the last one (as a person's would)
    await expect(searchBox(page)).toHaveValue('expenses')
    await settled(page)
    await expect(highlighted(page)).toHaveText('Expenses (and sub-accounts)')
    // ↓ moves from the parent to the next choice and ↑ back, as between any two accounts
    await page.keyboard.press('ArrowDown')
    await expect(highlighted(page)).not.toHaveText('Expenses (and sub-accounts)')
    await page.keyboard.press('ArrowUp')
    await expect(highlighted(page)).toHaveText('Expenses (and sub-accounts)')
    await page.keyboard.press('Enter')
    const remove = page.getByRole('button', { name: 'Remove filter: Account: Expenses (and sub-accounts)' })
    await expect(remove).toBeFocused()
    await expect(chips(page)).toHaveText(['Account: Expenses (and sub-accounts)'])
    await expect.poll(() => url(page)['account']).toBe('Expenses')
    await expect.poll(() => read(page)).toMatchObject({ account: 'Expenses', account_match: 'subtree' })
    await expect(page.getByText('Expenses and sub-accounts, matching postings, whole filter:')).toBeVisible()
  })

  test('a deeper parent and its declared children: the parent first, unmarked; a pick by ↓ (S0245)', async ({
    page,
  }) => {
    await open(page)
    await openField(page)
    await page.keyboard.type('food')
    await expect(searchBox(page)).toHaveValue('food')
    await settled(page)
    await expect(listbox(page).getByRole('option')).toHaveText([
      'Expenses:Food (and sub-accounts)',
      'Expenses:Food:Bakery',
      'Expenses:Food:Groceries',
    ])
    await page.keyboard.press('ArrowDown')
    await expect(highlighted(page)).toHaveText('Expenses:Food:Bakery')
    await page.keyboard.press('ArrowUp')
    await expect(highlighted(page)).toHaveText('Expenses:Food (and sub-accounts)')
    await page.keyboard.press('Enter')
    await expect(chips(page)).toHaveText(['Account: Expenses:Food (and sub-accounts)'])
    await expect.poll(() => read(page)).toMatchObject({ account: 'Expenses:Food', account_match: 'subtree' })
  })

  test('opened by Enter, nothing is highlighted and Enter picks nothing (B.1.9, INV-15; S0287)', async ({ page }) => {
    await open(page)
    await openField(page)
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    // Reka highlights the first option as it opens (part of it a frame later); the field puts it back to none
    await settled(page)
    await expect(highlighted(page)).toHaveCount(0)
    await page.keyboard.press('Enter')
    await expect(searchBox(page)).toBeFocused()
    await expect(chips(page)).toHaveCount(0)
    await page.waitForTimeout(300) // past the bar's pause: nothing was written
    expect(url(page)['account']).toBeUndefined()
  })

  test('no match: the list says so and Enter picks nothing (INV-15)', async ({ page }) => {
    await open(page)
    await openField(page)
    await page.keyboard.type('zzz')
    await expect(page.getByText('No account matches “zzz”.')).toBeVisible()
    await expect(listbox(page).getByRole('option')).toHaveCount(0)
    await page.keyboard.press('Enter')
    await expect(searchBox(page)).toBeFocused()
    await expect(chips(page)).toHaveCount(0)
    await page.waitForTimeout(300) // past the bar's pause: nothing was written
    expect(url(page)['account']).toBeUndefined()
  })

  test('a closed account is listed and marked; a name with a combining accent is found from “caf\u00e9”', async ({
    page,
  }) => {
    await open(page)
    await openField(page)
    await page.keyboard.type('savings')
    await expect(listbox(page).getByRole('option')).toHaveText(['Assets:Old Savings, closed'])
    for (let i = 0; i < 'savings'.length; i += 1) await page.keyboard.press('Backspace')
    await page.keyboard.type('caf\u00e9')
    await expect(highlighted(page)).toHaveText('Expenses:Cafe\u0301')
    await page.keyboard.press('Enter')
    await expect.poll(() => url(page)['account']).toBe('Expenses:Cafe\u0301')
    await expect.poll(() => read(page)).toMatchObject({ account: 'Expenses:Cafe\u0301' })
  })

  test('a long list is virtualized: ↓ reaches far down with only a few options drawn', async ({ page }) => {
    await open(page, '&accounts=1500')
    await openField(page)
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    // Home starts at the first option (S0287: nothing is highlighted as the popup opens); each ↓ then lands on
    // exactly the next one, so a lost or skipped press fails here (S0285 verifier F1). Like ↑ in the End and Home
    // flow, each press waits until its option is drawn (Reka's ↓ moves only among the options drawn)
    await page.keyboard.press('Home')
    await expect(highlighted(page)).toHaveAttribute('data-index', '0')
    for (let at = 0; at < 40; at += 1) {
      await expect(listbox(page).locator(`[role="option"][data-index="${String(at + 1)}"]`)).toBeAttached()
      await page.keyboard.press('ArrowDown')
      await expect(highlighted(page)).toHaveAttribute('data-index', String(at + 1))
    }
    // the 40 presses reached option 40, well past the first drawn window: the first option is no longer drawn
    await expect(listbox(page).locator('[role="option"][data-index="0"]')).not.toBeAttached()
    await expect(highlighted(page)).toBeInViewport()
    expect(await listbox(page).getByRole('option').count()).toBeLessThan(80)
    await page.keyboard.type('item 1499')
    await expect(highlighted(page)).toHaveText('Expenses:Invented:Item 1499')
    await page.keyboard.press('Enter')
    await expect.poll(() => url(page)['account']).toBe('Expenses:Invented:Item 1499')
  })

  // S0302 (BL-0506; S0287 verifier F1's observation): a scroll (a wheel) takes the highlighted option
  // out of the virtualizer's drawn window; Reka keeps pointing at the element that left. The search box names only an
  // option that is drawn and highlighted. Must not pass: `aria-activedescendant` naming an id no longer in the page.
  test('[INV-18] the highlighted option scrolled out of the drawn window: the search box names no option that is gone; ↓ names a drawn one', async ({
    page,
  }) => {
    await open(page, '&accounts=1500')
    await openField(page)
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    await page.keyboard.press('Home')
    await expect(highlighted(page)).toHaveAttribute('data-index', '0')
    // BL-0534: the page draws first, while Home's hold is in force. Reka's own highlight as the popup opens lands a
    // frame later (its virtualizer's `requestAnimationFrame` after a synthetic PageUp); on a slow page that frame ran
    // after the wheel below had ended the hold, and highlighted the first option then drawn (index 753: drawn, so
    // INV-18 held, but the box named it and this test's premise, "nothing highlighted is drawn", was gone).
    await settled(page)
    await expect(highlighted(page)).toHaveAttribute('data-index', '0')
    const first = await highlighted(page).getAttribute('id')
    expect(first).toBeTruthy()
    await expect(searchBox(page)).toHaveAttribute('aria-activedescendant', first ?? '')
    // a wheel (its event, then the scroll it makes; the pointer stays off the list, which would highlight what it is
    // over): the user's act, which ends Home's watching of the list (S0245)
    await listbox(page).evaluate((el) => {
      el.dispatchEvent(new WheelEvent('wheel', { bubbles: true, deltaY: 4000 }))
      el.scrollTop = el.scrollHeight / 2
    })
    await expect(listbox(page).locator('[role="option"][data-index="0"]')).not.toBeAttached()
    await expect(searchBox(page)).not.toHaveAttribute('aria-activedescendant', /.+/)
    await settled(page)
    await checkA11y(page)
    await page.keyboard.press('ArrowDown')
    await expect(highlighted(page)).toHaveCount(1)
    const now = await highlighted(page).getAttribute('id')
    await expect(searchBox(page)).toHaveAttribute('aria-activedescendant', now ?? '')
    await expect(page.locator(`[id="${now ?? ''}"]`)).toBeAttached()
  })

  test('the accounts read failing: Tab reaches Try again, Enter reads again with focus back in the search box; no toast (fix round 1, F1, F2)', async ({
    page,
  }) => {
    await openFailing(page)
    await openField(page)
    await expect(page.getByText('Could not read the accounts.')).toBeVisible()
    const retry = page.getByRole('button', { name: 'Try again' })
    await page.keyboard.press('Tab')
    await expect(retry).toBeFocused()
    // Shift+Tab goes back to the search box; Tab again to Try again; past it, the popup closes and Tab moves on
    await page.keyboard.press('Shift+Tab')
    await expect(searchBox(page)).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(retry).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    await expect(searchBox(page)).toBeFocused()
    await page.keyboard.type('groc')
    await page.keyboard.press('Enter')
    await expect.poll(() => url(page)['account']).toBe('Expenses:Food:Groceries')
    await expect(page.locator('#recorded')).toHaveText('0')
  })

  test('Tab past Try again closes the popup and moves on from the field (fix round 1, F1)', async ({ page }) => {
    await openFailing(page)
    await openField(page)
    await expect(page.getByText('Could not read the accounts.')).toBeVisible()
    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: 'Try again' })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(page.getByRole('dialog', { name: /^Choose an account/ })).toHaveCount(0)
    await expect(addFilter(page)).toBeFocused()
  })

  test('the accounts read failing, then Esc and the field again: opening reads again (verifier V1b)', async ({
    page,
  }) => {
    await openFailing(page)
    await openField(page)
    await expect(page.getByText('Could not read the accounts.')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(field(page)).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    await expect(searchBox(page)).toBeFocused()
  })

  test('Space on the field opens it; typing then Enter at once picks the first match (verifier V2, V3)', async ({
    page,
  }) => {
    await open(page)
    await expect(listbox(page)).toHaveCount(0)
    await field(page).focus()
    await page.keyboard.press('Space')
    await expect(searchBox(page)).toBeFocused()
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    await page.keyboard.type('groc', { delay: 0 })
    await page.keyboard.press('Enter')
    await expect.poll(() => url(page)['account']).toBe('Expenses:Food:Groceries')
  })

  test('Home and End go to the list’s ends; a right-to-left name is found by typing (verifier V8, V10)', async ({
    page,
  }) => {
    await open(page)
    await openField(page)
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('End')
    await expect(highlighted(page)).toHaveText('Vermoegen:Depot')
    await page.keyboard.press('Home')
    // S0245: the list's first choice is now the parent `Assets`, a filter's choice
    await expect(highlighted(page)).toHaveText('Assets (and sub-accounts)')
    await page.keyboard.type('\u0647\u062f\u064a')
    await expect(highlighted(page)).toHaveText('Expenses:Gifts:\u0647\u062f\u064a\u0629')
    await page.keyboard.press('Enter')
    await expect.poll(() => url(page)['account']).toBe('Expenses:Gifts:\u0647\u062f\u064a\u0629')
  })

  test('End and Home in a long list reach its last and first choice, not the last one drawn (S0245)', async ({
    page,
  }) => {
    // Reka's own End highlights the last option drawn one frame after it asks the virtualizer to scroll, which in a
    // list longer than the drawn window is often a middle one (seen in WebKit once parents made the list 30 long)
    await open(page, '&accounts=1500')
    await openField(page)
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    for (let round = 0; round < 3; round += 1) {
      await page.keyboard.press('End')
      await expect(highlighted(page)).toHaveText('Vermoegen:Depot')
      await expect(highlighted(page)).toBeInViewport()
      await page.keyboard.press('Home')
      await expect(highlighted(page)).toHaveText('Assets (and sub-accounts)')
      await expect(highlighted(page)).toBeInViewport()
    }
    await page.keyboard.press('End')
    await expect(highlighted(page)).toHaveText('Vermoegen:Depot')
    await page.keyboard.press('ArrowUp')
    await expect(highlighted(page)).toHaveText('Vermoegen (and sub-accounts)')
    // ↑ far enough that the list scrolls and redraws: End no longer holds the highlight (any key ends it)
    await page.keyboard.press('End')
    await expect(highlighted(page)).toHaveText('Vermoegen:Depot')
    for (let i = 0; i < 25; i += 1) {
      // Reka's ↑ moves only among the options drawn, and the list draws more only once the browser has told it of the
      // scroll; a press as soon as the highlight moved outran a browser that draws rarely (WebKit under load) and was
      // lost at the first option drawn (S0285, a second sighting): each press waits until its option is drawn
      const at = Number(await highlighted(page).getAttribute('data-index'))
      await expect(listbox(page).locator(`[role="option"][data-index="${String(at - 1)}"]`)).toBeAttached()
      await page.keyboard.press('ArrowUp')
      await expect(highlighted(page)).toHaveAttribute('data-index', String(at - 1))
    }
    await settled(page)
    await expect(highlighted(page)).toHaveText(/^Expenses:Invented:Item 1/)
    await expect(highlighted(page)).toBeInViewport()
    await page.keyboard.press('End')
    await expect(highlighted(page)).toHaveText('Vermoegen:Depot')
    await page.keyboard.press('ArrowUp')
    await expect(highlighted(page)).toHaveText('Vermoegen (and sub-accounts)')
    await page.keyboard.press('Enter')
    await expect.poll(() => url(page)['account']).toBe('Vermoegen')
  })

  test('End and Home pressed right as the popup opens, in a long list, still reach the ends (S0245 fix round 1, F1)', async ({
    page,
  }) => {
    // the virtualizer may put the list back at its top as it starts, after the key: the end is still reached. The
    // accounts are read once first (while they load, Home and End are not taken: there is no list to go through)
    await open(page, '&accounts=1500')
    await openField(page)
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(field(page)).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(searchBox(page)).toBeFocused()
    await page.keyboard.press('End')
    await expect(highlighted(page)).toHaveText('Vermoegen:Depot')
    await settled(page)
    await expect(highlighted(page)).toHaveText('Vermoegen:Depot')
    await expect(highlighted(page)).toBeInViewport()
    await page.keyboard.press('Escape')
    await expect(field(page)).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(searchBox(page)).toBeFocused()
    await page.keyboard.press('Home')
    await expect(highlighted(page)).toHaveText('Assets (and sub-accounts)')
    await settled(page)
    await expect(highlighted(page)).toHaveText('Assets (and sub-accounts)')
    await expect(highlighted(page)).toBeInViewport()
  })

  test('the accounts read slow: the popup says it is loading', async ({ page }) => {
    await open(page, '&accounts=slow')
    await openField(page)
    await expect(page.getByText('Loading accounts…')).toBeVisible()
  })

  test('"+ Filter" → "Account type" offers the ledger’s kinds; a kind by keys adds its chip and read', async ({
    page,
  }) => {
    await open(page)
    await addFilter(page).focus()
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('dialog', { name: 'Filter' })
    await dialog.getByRole('button', { name: 'Account type' }).focus()
    await page.keyboard.press('Enter')
    const radios = dialog.getByRole('radio')
    // the kinds in the order the accounts first give them (by name): the invented server's five
    await expect(radios).toHaveCount(5)
    await expect(radios.first()).toBeFocused()
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('Enter')
    await expect(chips(page)).toHaveText([/^Account type: /])
    const kind = ((await chips(page).textContent()) ?? '').trim().replace('Account type: ', '')
    await expect.poll(() => read(page)).toMatchObject({ account_kind: kind })
    expect(url(page)['accountType']).toBe(kind)
  })

  test('a link naming an account the ledger does not have: the chip says what the link says, and it is sent', async ({
    page,
  }) => {
    await open(page, '&account=Expenses%3AGone')
    await expect(chips(page)).toHaveText(['Account: Expenses:Gone (and sub-accounts)'])
    await expect(field(page)).toHaveCount(0)
    await expect.poll(() => read(page)).toMatchObject({ account: 'Expenses:Gone', account_match: 'subtree' })
  })

  test('the field removed while its popup is open (Back to a link with an account): no error, the popup goes', async ({
    page,
  }) => {
    await open(page, '&account=Expenses%3ATransport')
    await page.getByRole('button', { name: 'Remove filter: Account: Expenses:Transport (and sub-accounts)' }).focus()
    await page.keyboard.press('Enter')
    await expect.poll(() => url(page)['account']).toBeUndefined()
    await openField(page)
    await page.goBack()
    await expect(chips(page)).toHaveText(['Account: Expenses:Transport (and sub-accounts)'])
    await expect(field(page)).toHaveCount(0)
    await expect(listbox(page)).toHaveCount(0)
    await expect(searchBox(page)).toHaveCount(0)
  })
})

for (const theme of ['light', 'dark'] as const) {
  test(`axe: the account field open with a closed account listed, ${theme}`, async ({ page }) => {
    await open(page, '', theme)
    await openField(page)
    await page.keyboard.type('a')
    await expect(highlighted(page)).toHaveCount(1)
    await settled(page)
    await checkA11y(page)
  })
  test(`axe: parents listed among declared accounts, a parent highlighted (S0245), ${theme}`, async ({ page }) => {
    await open(page, '', theme)
    await openField(page)
    await page.keyboard.type('food')
    await expect(highlighted(page)).toHaveText('Expenses:Food (and sub-accounts)')
    await settled(page)
    await checkA11y(page)
  })
  // fix round 1, F4 (the verifier's V5-V7): each state of the popup
  test(`axe: no match after a highlighted match, ${theme}`, async ({ page }) => {
    await open(page, '', theme)
    await openField(page)
    await page.keyboard.type('food')
    await expect(highlighted(page)).toHaveCount(1)
    await page.keyboard.type('zzz')
    await expect(page.getByText('No account matches “foodzzz”.')).toBeVisible()
    await expect(searchBox(page)).not.toHaveAttribute('aria-activedescendant', /.+/)
    await settled(page)
    await checkA11y(page)
  })
  test(`axe: the read failed, ${theme}`, async ({ page }) => {
    await openFailing(page, theme)
    await openField(page)
    await expect(page.getByText('Could not read the accounts.')).toBeVisible()
    await settled(page)
    await checkA11y(page)
  })
  test(`axe: the read loading, ${theme}`, async ({ page }) => {
    await open(page, '&accounts=slow', theme)
    await openField(page)
    await expect(page.getByText('Loading accounts…')).toBeVisible()
    await checkA11y(page)
  })
}

// S0287 (CI on 4e785d5c; a second sighting after S0285's): Reka highlights the first option as the popup opens, and the
// first match after typing, partly a frame later; on a page that draws late, that undid a ↓ already pressed (the
// highlight jumped back to the top, and Enter picked the first match). The option the user moved to is now held until
// the user's next act.
test.describe('the account field when the page draws late (S0287)', () => {
  test('frames held: two ↓ after opening land on the first two options and stay there once the page draws; Enter picks the second', async ({
    page,
  }) => {
    await open(page)
    await holdFrames(page)
    await openField(page)
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    await page.keyboard.press('ArrowDown')
    await expect(highlighted(page)).toHaveAttribute('data-index', '0')
    await page.keyboard.press('ArrowDown')
    await expect(highlighted(page)).toHaveAttribute('data-index', '1')
    const second = (await highlighted(page).locator('span[title]').getAttribute('title')) ?? ''
    // the page draws: what Reka asked for as the popup opened (the first option) must not undo the two presses
    await drawFrames(page)
    await expect(highlighted(page)).toHaveAttribute('data-index', '1')
    await page.keyboard.press('Enter')
    await expect.poll(() => url(page)['account']).toBe(second)
  })

  test('frames held: ↓ after typing moves to the second match and stays; Enter picks it', async ({ page }) => {
    await open(page)
    await openField(page)
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    await settled(page)
    await holdFrames(page)
    await page.keyboard.type('food')
    await expect(listbox(page).getByRole('option')).toHaveText([
      'Expenses:Food (and sub-accounts)',
      'Expenses:Food:Bakery',
      'Expenses:Food:Groceries',
    ])
    await page.keyboard.press('ArrowDown')
    await expect(highlighted(page)).toHaveText('Expenses:Food:Bakery')
    await drawFrames(page)
    await expect(highlighted(page)).toHaveText('Expenses:Food:Bakery')
    await page.keyboard.press('Enter')
    await expect.poll(() => url(page)['account']).toBe('Expenses:Food:Bakery')
  })

  test('a pointer on the list ends the hold: hovering an option after ↓ highlights it, and ↓ moves on from there', async ({
    page,
  }) => {
    await open(page)
    await openField(page)
    await expect(listbox(page).getByRole('option').first()).toBeVisible()
    await page.keyboard.press('ArrowDown')
    await expect(highlighted(page)).toHaveAttribute('data-index', '0')
    await listbox(page).locator('[role="option"][data-index="3"]').hover()
    await expect(highlighted(page)).toHaveAttribute('data-index', '3')
    await page.keyboard.press('ArrowDown')
    await expect(highlighted(page)).toHaveAttribute('data-index', '4')
  })
})

test.describe('phone width (visual-language §16, EP-31)', () => {
  test.use({ viewport: { width: 360, height: 760 } })
  test('keyboard only at 360 px: the popup fits the window, widens nothing, and a pick works', async ({ page }) => {
    await open(page)
    await expect(page.getByText(/^Showing 100 of/)).toBeVisible()
    // the gallery page itself is wider than 360 px (its table's columns, before this slice); the popup adds nothing
    await openField(page)
    await page.keyboard.type('long-name')
    await expect(highlighted(page)).toHaveCount(1)
    // S0287 (a second sighting, after S0260's): the page's own width still changes as its table is laid out (389,
    // 399, then 389 px wide), so a width read before opening was no fair base ("Expected <= 360, Received 389").
    // The popup's own share is read at one instant: the page's width with the popup, then with it hidden
    const fit = await page.evaluate(() => {
      const list = document.querySelector<HTMLElement>('[role="dialog"][aria-label^="Choose an account"]')
      const layer = list?.closest<HTMLElement>('[data-reka-popper-content-wrapper]') ?? list
      const withIt = document.documentElement.scrollWidth
      if (layer) layer.style.display = 'none'
      const without = document.documentElement.scrollWidth
      if (layer) layer.style.display = ''
      return { right: list?.getBoundingClientRect().right ?? Infinity, width: window.innerWidth, withIt, without }
    })
    expect(fit.right).toBeLessThanOrEqual(fit.width)
    expect(fit.withIt).toBe(fit.without)
    await page.keyboard.press('Enter')
    await expect(chips(page)).toHaveText([/^Account: Expenses:Projects:Long-Name-/])
    await expect(page.getByRole('button', { name: /^Remove filter: Account: Expenses:Projects/ })).toBeFocused()
  })

  test('keyboard only at 360 px: a parent with a long name keeps “(and sub-accounts)” in view, and a pick works (S0245)', async ({
    page,
  }) => {
    await open(page)
    await openField(page)
    await page.keyboard.type('very-long-parent')
    await expect(highlighted(page)).toHaveText(/^Expenses:Archive:Very-Long-Parent-.*End \(and sub-accounts\)$/)
    // the name is cut short; the words that say what the pick is stay whole, inside the window
    const words = highlighted(page).getByText('(and sub-accounts)')
    await expect(words).toBeInViewport({ ratio: 1 })
    const clip = await words.evaluate((el) => {
      const option = el.closest('[role="option"]')?.getBoundingClientRect()
      const own = el.getBoundingClientRect()
      return {
        whole: el.scrollWidth <= el.clientWidth + 1,
        inside: option !== undefined && own.right <= option.right + 1,
      }
    })
    expect(clip).toEqual({ whole: true, inside: true })
    const fit = await page.evaluate(() => {
      const list = document.querySelector('[role="dialog"][aria-label^="Choose an account"]')
      return { right: list?.getBoundingClientRect().right ?? Infinity, width: window.innerWidth }
    })
    expect(fit.right).toBeLessThanOrEqual(fit.width)
    await page.keyboard.press('Enter')
    await expect(chips(page)).toHaveText([/^Account: Expenses:Archive:Very-Long-Parent-.*End \(and sub-accounts\)\s*$/])
    await expect(
      page.getByRole('button', { name: /^Remove filter: Account: Expenses:Archive:Very-Long/ }),
    ).toBeFocused()
  })
})
