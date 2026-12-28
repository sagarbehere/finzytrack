// [INV-33] [L9-15] The DataTable in real Chromium and WebKit (S0223; A-transactions.md Part B, B.1.4-B.1.5, B.1.11,
// B.1.13), on the gallery's table page (`/dev/gallery/table`, invented transactions): keyboard only, one Tab stop and
// every row-mode key, the selection, ⌘C, the shell's chords still reaching the shell from the table, and the
// structural speed checks P1 (only the blocks near the view are drawn), P2 (no block is ever split) and P4 (the
// active block stays drawn and focused far away). The harness runs axe on the page at the end.
// S0233: the page runs inside the gallery's shell harness (a memory router, the shell's keys, the `?` list, the unsaved
// question; T6): the ⋯ menu (`.`, Shift+F10, a right-click, the ⋯ itself; Esc gives focus back to the row), the header
// checkbox and ⌘A, `?` listing "This table", ⌘1 leaving the page (and asking first with an unsaved edit, while a
// filter change asks nothing), and the read's states inside the table.
// S0237: the sort headers (↑ from the first row, ← →, Enter twice, ↓; a press, never from a grip) and cell mode
// (`?mode=cell`: the cell keys, the ring on the focused cell, the edit lifecycle by keyboard, a double click).
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled, shortcutKeys } from '../keys'
import { quietDevClient } from './devClient'

async function openTable(
  page: Page,
  blocks = 200,
  theme: 'light' | 'dark' = 'light',
  mode: 'row' | 'cell' = 'row',
): Promise<void> {
  // The harness freezes the page's clock (`setFixedTime`); Vue skips a second listener on an event's path when the
  // event is not newer than that listener (`_vts`, compared by `Date.now()`), so under a frozen clock only the first
  // Vue listener on a path runs (Reka's menu keys, a click inside a block). The table's tests let the clock run from
  // an invented instant (the gallery reads no date; S0233; BL-0398 for the harness).
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  // The dev server's hot-reload socket is answered by one that reaches nothing (INV-24), as in the other gallery specs.
  await quietDevClient(page)
  await page.goto(`/dev/gallery/table?blocks=${String(blocks)}&theme=${theme}${mode === 'cell' ? '&mode=cell' : ''}`)
  await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
}

/** The `#` of the block holding focus, or null when focus is outside a block. */
const focusedNumber = (page: Page) =>
  page.evaluate(() => {
    const body = document.activeElement?.closest('tbody')
    const cells: (Element | undefined)[] = [...(body?.querySelector('tr')?.querySelectorAll('td') ?? [])]
    return cells[1]?.textContent.trim() ?? null
  })

/** Whether the focused block's whole outer edge is marked (every cell that touches the edge draws its part, and no
 * inner cell does), and how many cells of other blocks draw a mark. */
const rowMarks = (page: Page) =>
  page.evaluate(() => {
    const focused = document.activeElement?.closest('tbody')
    let others = 0
    let all = focused !== null && focused !== undefined
    const edge = focused?.getBoundingClientRect()
    for (const b of document.querySelectorAll('table[role="grid"] tbody:not([aria-hidden])'))
      for (const td of b.querySelectorAll('td:not(.ft-row-actions)')) {
        const marked = getComputedStyle(td).boxShadow !== 'none'
        if (b !== focused) {
          if (marked) others += 1
          continue
        }
        const r = td.getBoundingClientRect()
        const touches =
          edge !== undefined &&
          (Math.abs(r.top - edge.top) < 1 ||
            Math.abs(r.bottom - edge.bottom) < 1 ||
            (td.previousElementSibling === null && Math.abs(r.left - edge.left) < 1) ||
            ((td.nextElementSibling === null || td.nextElementSibling.classList.contains('ft-row-actions')) &&
              Math.abs(r.right - edge.right) < 1))
        all &&= marked === touches
      }
    return { focused: all ? 'all' : 'not all', others }
  })

/** The drawn blocks: the `#` of each and its line count, in DOM order. */
const drawnBlocks = (page: Page) =>
  page.evaluate(() =>
    [...document.querySelectorAll('table[role="grid"] tbody:not([aria-hidden])')].map((b) => {
      const cells: (Element | undefined)[] = [...(b.querySelector('tr')?.querySelectorAll('td') ?? [])]
      return { n: Number(cells[1]?.textContent.trim()), lines: b.querySelectorAll('tr').length }
    }),
  )

/** How many blocks intersect the scroll region's visible box (the virtualizer's own view: the strip under the sticky
 * header counts). Never the `<thead>` box's rect: only its cells stick, the box scrolls away with the rows, and scrolled
 * it counted the overscan above as visible (S1029). */
const visibleBlocks = (page: Page) =>
  page.evaluate(() => {
    const region = document.querySelector('[role="region"][aria-label="Transactions"]')
    if (!region) return 0
    const { top, bottom } = region.getBoundingClientRect()
    return [...region.querySelectorAll('tbody:not([aria-hidden])')].filter((b) => {
      const r = b.getBoundingClientRect()
      return r.bottom > top && r.top < bottom
    }).length
  })

/** The specimen's rule: block n has three postings when (n - 1) % 7 === 3, else two (`tableSpecimen.ts`). */
const expectedLines = (n: number) => ((n - 1) % 7 === 3 ? 3 : 2)

test.describe('[INV-33] keyboard only', () => {
  test('one Tab stop; every row-mode key; the shell’s chords still reach the shell', async ({ page }) => {
    await openTable(page)
    const keys = await shortcutKeys(page)
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    expect(await focusedNumber(page)).toBe('1')
    // the whole focused row is marked (owner, 2026-12-04: "Mark the whole row"): every cell of the focused block draws
    // its part of the line, and no cell of another block does
    await expect.poll(() => rowMarks(page)).toEqual({ focused: 'all', others: 0 })
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    expect(await focusedNumber(page)).toBe('4') // the block with three postings
    await expect.poll(() => rowMarks(page)).toEqual({ focused: 'all', others: 0 })
    await page.keyboard.press('Home')
    await expect.poll(() => focusedNumber(page)).toBe('1')

    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    expect(await focusedNumber(page)).toBe('3')
    await page.keyboard.press('ArrowUp')
    expect(await focusedNumber(page)).toBe('2')
    await page.keyboard.press('End')
    await expect.poll(() => focusedNumber(page)).toBe('200')
    await page.keyboard.press('Home')
    await expect.poll(() => focusedNumber(page)).toBe('1')
    await page.keyboard.press('PageDown')
    await expect.poll(async () => Number(await focusedNumber(page))).toBeGreaterThan(3)
    await page.keyboard.press(`${keys.mod}+ArrowDown`)
    await expect.poll(() => focusedNumber(page)).toBe('200')
    await page.keyboard.press(`${keys.mod}+ArrowUp`)
    await expect.poll(() => focusedNumber(page)).toBe('1')

    // Space selects, Shift+↓ extends, Esc clears
    await page.keyboard.press(' ')
    await page.keyboard.press('Shift+ArrowDown')
    await expect(page.locator('#selected')).toHaveText('2')
    await expect(page.locator('tbody tr[aria-selected="true"]').first()).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.locator('#selected')).toHaveText('0')

    // Enter opens the row
    await page.keyboard.press('Enter')
    await expect(page.locator('#opened')).toHaveText('#2 City Power')

    // ⌘F goes to the filter bar (S1027: `/` is retired, JA-24); Shift+Tab from the table leaves it in one step, Tab
    // returns to the same row
    await page.keyboard.press(`${keys.mod}+KeyF`)
    await expect(page.getByRole('searchbox', { name: 'Filter' })).toBeFocused()
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    expect(await focusedNumber(page)).toBe('2')
    await page.keyboard.press('Tab')
    expect(await focusedNumber(page)).toBeNull()
  })

  test('a new read clears the selection and says so; new data with the same ids keeps the row', async ({ page }) => {
    await openTable(page)
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press(' ')
    await expect(page.locator('#selected')).toHaveText('1')
    await page.getByRole('button', { name: 'New data' }).click()
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    expect(await focusedNumber(page)).toBe('2') // the same id kept the Tab stop across new data
    await page.getByRole('button', { name: 'Change the filter' }).click()
    await expect(page.getByRole('status').filter({ hasText: 'Selection cleared' })).toHaveText(
      'Selection cleared: the filter changed.',
    )
    await expect(page.locator('#selected')).toHaveText('0')
  })
})

const rowOf = (page: Page, n: number) =>
  page
    .locator('table[role="grid"] tbody:not([aria-hidden])')
    .filter({ has: page.locator(`td:nth-child(2):text-is("${String(n)}")`) })

test.describe('[L9-15] the pointer (verifier V1, V4)', () => {
  test('a Shift-click on a checkbox extends from the block the keyboard left active', async ({ page }) => {
    await openTable(page)
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    expect(await focusedNumber(page)).toBe('3')
    await rowOf(page, 6)
      .locator('td')
      .first()
      .click({ modifiers: ['Shift'] })
    await expect(page.locator('#selected')).toHaveText('4') // 3, 4, 5 and 6
  })

  test('with an anchor (Space first), a Shift-click extends from it', async ({ page }) => {
    await openTable(page)
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press(' ')
    await rowOf(page, 6)
      .locator('td')
      .first()
      .click({ modifiers: ['Shift'] })
    await expect(page.locator('#selected')).toHaveText('4')
  })

  test('text selected with the mouse survives, and ⌘C copies that text, not the block', async ({ page }) => {
    await openTable(page)
    const keys = await shortcutKeys(page)
    const cell = rowOf(page, 3).locator('td').nth(3) // Payee: "Corner Bakery"
    const box = await cell.boundingBox()
    if (!box) throw new Error('no box for the payee cell')
    // the text sits at the top of the cell (it spans the block's two lines)
    await page.mouse.move(box.x + 6, box.y + 20)
    await page.mouse.down()
    await page.mouse.move(box.x + box.width - 6, box.y + 20, { steps: 8 })
    await page.mouse.up()
    const selected = await page.evaluate(() => String(window.getSelection()))
    expect(selected).toContain('Bakery')
    // the press is left to the browser, which copies the selected text (the table marks it handled only when it copies)
    await page.evaluate(() => {
      const w = window as Window & { ftCopyTaken?: boolean }
      window.addEventListener('keydown', (e) => {
        if (e.key.toLowerCase() === 'c') w.ftCopyTaken = e.defaultPrevented
      })
    })
    await page.keyboard.press(`${keys.mod}+c`)
    expect(await page.evaluate(() => (window as Window & { ftCopyTaken?: boolean }).ftCopyTaken)).toBe(false)
    expect(await page.evaluate(() => String(window.getSelection()))).toBe(selected)
    await expect(page.locator('[data-sonner-toast]')).toHaveCount(0) // the table copied nothing and claims nothing
  })
})

test.describe('[L9-15] ⌘C', () => {
  test('copies the selected transactions as TSV and says so', async ({ page, context, browserName }) => {
    if (browserName === 'chromium') await context.grantPermissions(['clipboard-read', 'clipboard-write'])
    await openTable(page)
    const keys = await shortcutKeys(page)
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press(' ')
    await page.keyboard.press('Shift+ArrowDown')
    await page.keyboard.press(`${keys.mod}+c`)
    await expect(page.locator('[data-sonner-toast]').first()).toContainText('Copied 2 transactions.')
    if (browserName === 'chromium') {
      const text = await page.evaluate(() => navigator.clipboard.readText())
      const lines = text.trimEnd().split('\n')
      expect(lines[0]).toBe('#\tDate\tPayee\tNarration\tAccount\tAmount\tCurrency')
      expect(lines).toHaveLength(5) // the header, then two postings for each of the two transactions
      expect(lines[1]).toBe('1\t2026-11-01\tMarket Hall\tWeekly shop\tExpenses:Food:Groceries\t1.00\tEUR')
      expect(lines[2]).toBe('1\t2026-11-01\tMarket Hall\tWeekly shop\tAssets:Bank:Checking\t-1.00\tEUR')
    }
    await settled(page) // axe measures the toast once its entrance has ended
  })
})

test.describe('[L9-15] virtualization (P1, P2, P4)', () => {
  test('P1: with 10,000 blocks only those near the view are drawn, at the top, the middle and the end', async ({
    page,
  }) => {
    await openTable(page, 10000)
    const region = page.getByRole('region', { name: 'Transactions' })
    for (const where of [0, 0.5, 1]) {
      await region.evaluate((el, f) => {
        el.scrollTop = (el.scrollHeight - el.clientHeight) * f
      }, where)
      await page.waitForTimeout(100)
      await expect
        .poll(async () => (await drawnBlocks(page)).length - (await visibleBlocks(page)))
        .toBeLessThanOrEqual(2 * 6 + 2)
      expect((await drawnBlocks(page)).length).toBeGreaterThan(0)
    }
  })

  test('P2: at 50 offsets every drawn block holds all its lines', async ({ page }) => {
    await openTable(page, 10000)
    const region = page.getByRole('region', { name: 'Transactions' })
    for (let i = 0; i < 50; i++) {
      const f = ((i * 7919) % 1000) / 1000
      await region.evaluate((el, at) => {
        el.scrollTop = (el.scrollHeight - el.clientHeight) * at
      }, f)
      for (const b of await drawnBlocks(page))
        expect(b.lines, `block ${String(b.n)} at ${String(f)}`).toBe(expectedLines(b.n))
    }
  })

  test('P4: the active block stays drawn, with focus on its cell, 5,000 blocks away', async ({ page }) => {
    await openTable(page, 10000)
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press('ArrowDown')
    expect(await focusedNumber(page)).toBe('2')
    const region = page.getByRole('region', { name: 'Transactions' })
    await region.evaluate((el) => {
      el.scrollTop = el.scrollHeight / 2
    })
    await expect.poll(async () => (await drawnBlocks(page)).some((b) => b.n > 4000)).toBe(true)
    expect((await drawnBlocks(page)).some((b) => b.n === 2)).toBe(true)
    expect(await focusedNumber(page)).toBe('2')
    // and the keyboard brings it back into view
    await page.keyboard.press('ArrowDown')
    await expect.poll(() => focusedNumber(page)).toBe('3')
    await expect(page.locator(':focus')).toBeInViewport()
  })
})

test('[INV-18] the table in dark mode passes axe with a selected row', async ({ page }) => {
  await openTable(page, 50, 'dark')
  await page.getByRole('button', { name: 'Columns', exact: true }).focus()
  await page.keyboard.press('Tab')
  await page.keyboard.press(' ')
  await expect(page.locator('tbody tr[aria-selected="true"]').first()).toBeVisible()
})

/** The ⋯ menu, when open. */
const menu = (page: Page) => page.getByRole('menu')
/** Tabs into the table from the button before it, and moves to block `n`. */
async function tabTo(page: Page, n: number): Promise<void> {
  await page.getByRole('button', { name: 'Columns', exact: true }).focus()
  await page.keyboard.press('Tab')
  for (let i = 1; i < n; i++) await page.keyboard.press('ArrowDown')
  expect(await focusedNumber(page)).toBe(String(n))
}

test.describe('[INV-33] S0233: the ⋯ menu', () => {
  test('`.` and Shift+F10 open the active row’s menu; Esc gives focus back to the row; a choice runs', async ({
    page,
  }) => {
    await openTable(page)
    await tabTo(page, 3)
    // the ⋯ shows on the focused row with no hover, named for the row, and is no Tab stop
    const more = rowOf(page, 3).getByRole('button', { name: /^Actions for Corner Bakery/ })
    await expect(more).toBeVisible()
    await expect(more).toHaveAttribute('tabindex', '-1')
    const at = await more.boundingBox() // before the menu opens: an open menu hides the page from the accessibility tree
    await page.keyboard.press('Shift+F10')
    await expect(menu(page)).toBeVisible()
    await expect(menu(page)).toBeInViewport() // placed at the row's ⋯, not off screen
    const box = await menu(page).boundingBox()
    expect(Math.abs((box?.y ?? 0) - ((at?.y ?? 0) + (at?.height ?? 0)))).toBeLessThan(12) // just under the ⋯
    await expect(page.getByRole('menuitem', { name: /Show details/ })).toBeFocused() // opened by a key: the first item
    await page.keyboard.press('Escape')
    await expect(menu(page)).toHaveCount(0)
    expect(await focusedNumber(page)).toBe('3')
    await page.keyboard.press('Shift+F10')
    await expect(page.getByRole('menuitem', { name: /Show details/ })).toBeFocused()
    await page.keyboard.press('ArrowDown')
    await expect(page.getByRole('menuitem', { name: /Show in Activity/ })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(menu(page)).toHaveCount(0)
    await expect(page.locator('#opened')).toHaveText('activity #3')
    expect(await focusedNumber(page)).toBe('3')
    await settled(page)
  })

  test('a right-click on a row makes it active and opens its menu; a press on the ⋯ opens it too', async ({ page }) => {
    await openTable(page)
    await rowOf(page, 5).locator('td').nth(3).click({ button: 'right' })
    await expect(menu(page)).toBeVisible()
    await page.keyboard.press('Escape')
    expect(await focusedNumber(page)).toBe('5')
    await rowOf(page, 2).locator('td').nth(3).hover()
    await rowOf(page, 2)
      .getByRole('button', { name: /^Actions for City Power/ })
      .click()
    await expect(menu(page)).toBeVisible()
    await page.getByRole('menuitem', { name: /Show details/ }).click()
    await expect(page.locator('#opened')).toHaveText('details #2')
  })

  test('with the menu open, a press on another row reaches that row; focus never ends on the page (verifier F1)', async ({
    page,
  }) => {
    await openTable(page)
    await tabTo(page, 3)
    await page.keyboard.press('Shift+F10')
    await expect(menu(page)).toBeVisible()
    await rowOf(page, 6).locator('td').nth(3).click({ button: 'right' })
    await expect(page.getByRole('menu', { name: /^Actions for Hardware Store/ })).toBeVisible() // row 6's menu
    expect(await page.evaluate(() => document.activeElement?.closest('[role="menu"]') !== null)).toBe(true)
    await page.keyboard.press('Escape')
    expect(await focusedNumber(page)).toBe('6')
    await page.keyboard.press('Shift+F10')
    await expect(menu(page)).toBeVisible()
    await rowOf(page, 8).locator('td').nth(3).click()
    await expect(menu(page)).toHaveCount(0)
    await expect.poll(() => focusedNumber(page)).toBe('8')
    await page.keyboard.press('Shift+F10')
    await expect(menu(page)).toBeVisible()
  })

  for (const theme of ['light', 'dark'] as const)
    test(`axe passes with the menu open (${theme}; verifier F2, INV-18)`, async ({ page }) => {
      await openTable(page, 200, theme)
      await tabTo(page, 3)
      await page.keyboard.press('Shift+F10')
      await expect(menu(page)).toBeVisible()
      await settled(page)
      await checkA11y(page)
    })

  test('the page’s key runs from the table with the active row', async ({ page }) => {
    await openTable(page)
    await tabTo(page, 4)
    await page.keyboard.press('Alt+KeyO')
    await expect(page.locator('#opened')).toHaveText('details #4')
    await page.getByRole('searchbox', { name: 'Filter' }).fill('o')
    await expect(page.locator('#opened')).toHaveText('details #4') // typing never fires it
  })
})

test.describe('[INV-33] S0233: the header checkbox and ⌘A (v0.3 inventory 5.2)', () => {
  test('the header checkbox selects or clears the loaded rows, with a dash when some are; ⌘A from the keyboard', async ({
    page,
  }) => {
    await openTable(page, 50)
    const keys = await shortcutKeys(page)
    const all = page.getByRole('checkbox', { name: 'Select all loaded transactions' })
    await expect(all).toHaveAttribute('aria-checked', 'false')
    await tabTo(page, 2)
    await page.keyboard.press(' ')
    await expect(all).toHaveAttribute('aria-checked', 'mixed')
    await all.click()
    await expect(all).toHaveAttribute('aria-checked', 'true')
    await expect(page.locator('#selected')).toHaveText('50')
    expect(await focusedNumber(page)).toBe('2') // focus back on the table's Tab stop
    await all.click()
    await expect(page.locator('#selected')).toHaveText('0')
    await page.keyboard.press(`${keys.mod}+a`)
    await expect(page.locator('#selected')).toHaveText('50')
    await expect(all).toHaveAttribute('aria-checked', 'true')
    await page.keyboard.press('Escape')
    await expect(page.locator('#selected')).toHaveText('0')
  })
})

test.describe('[INV-33] S0233: inside the shell (T6)', () => {
  test('`?` lists "This table" with the table’s keys; Esc gives focus back to the row', async ({ page }) => {
    await openTable(page)
    const keys = await shortcutKeys(page)
    await tabTo(page, 2)
    await page.keyboard.press('Shift+?')
    const dialog = page.getByRole('dialog', { name: 'Keyboard shortcuts' })
    await expect(dialog).toBeVisible()
    const group = dialog.getByRole('region', { name: 'This table' })
    await expect(group).toContainText('Select all loaded rows')
    await expect(group).toContainText(keys.hint('A'))
    await expect(group).toContainText('Open the row’s menu')
    await expect(group).toContainText('Show details')
    await expect(dialog.getByRole('region', { name: 'Go to' })).toBeVisible()
    await settled(page)
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    expect(await focusedNumber(page)).toBe('2')
  })

  test('⌘1 leaves the page from the table; with an unsaved edit it asks first, and a filter change asks nothing', async ({
    page,
  }) => {
    await openTable(page)
    const keys = await shortcutKeys(page)
    await page.getByRole('button', { name: 'Make an unsaved edit' }).click()
    await page.getByRole('button', { name: 'Change the filter' }).click()
    await expect(page.getByRole('alertdialog')).toHaveCount(0)
    await tabTo(page, 2)
    await page.keyboard.press(`${keys.mod}+1`)
    const ask = page.getByRole('alertdialog', { name: 'Discard unsaved changes?' })
    await expect(ask).toBeVisible()
    await expect(ask.getByRole('button', { name: 'Cancel' })).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(ask).toHaveCount(0)
    await expect(page.getByRole('heading', { name: 'Transactions' })).toBeVisible()
    await page.getByRole('button', { name: 'Make an unsaved edit' }).click()
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    expect(await focusedNumber(page)).toBe('2') // the Tab stop stayed on the row
    await page.keyboard.press(`${keys.mod}+1`)
    await expect(page.getByRole('heading', { name: 'Dashboards' })).toBeVisible()
    await expect(page.locator('#shell')).toHaveText('page dashboards')
  })
})

test.describe('[L9-14] S0233: the read’s states inside the table', () => {
  test('loading keeps the header with skeleton rows; empty shows the message; reading again shows the bar', async ({
    page,
  }) => {
    await openTable(page, 50)
    const grid = page.getByRole('grid', { name: 'Transactions' })
    await page.getByRole('button', { name: 'Loading', exact: true }).click()
    await expect(page.getByRole('region', { name: 'Transactions' })).toHaveAttribute('aria-busy', 'true')
    await expect(grid.getByRole('columnheader', { name: 'Payee' })).toBeVisible()
    await expect(page.getByText('Still working…')).toBeVisible()
    await page.getByRole('button', { name: 'Empty', exact: true }).click()
    await expect(grid).toContainText('No transactions match these filters.')
    await page.getByRole('button', { name: 'Reading again' }).click()
    await expect(page.getByRole('progressbar', { name: 'Updating the transactions' })).toBeVisible()
    await page.getByRole('button', { name: 'Re-read failed' }).click()
    await expect(page.getByRole('alert')).toContainText('Could not update the transactions.')
    await expect(grid.locator('tbody:not([aria-hidden])').first()).toBeVisible()
    await settled(page)
  })
})

test.describe('[INV-33] S0224: focus restore by row id (the neighbour rule)', () => {
  /** The region's scroll offset. */
  const scrollTop = (page: Page) =>
    page.getByRole('region', { name: 'Transactions' }).evaluate((el) => Math.round(el.scrollTop))

  test('the focused row leaves the data: focus goes to the row now at its place, then to the new last row', async ({
    page,
  }) => {
    await openTable(page, 4)
    await tabTo(page, 2)
    await page.keyboard.press('Alt+KeyX') // the page's key: the data read again without this row
    await expect.poll(() => focusedNumber(page)).toBe('3')
    await page.keyboard.press('End')
    await expect.poll(() => focusedNumber(page)).toBe('4')
    await page.keyboard.press('Alt+KeyX')
    await expect.poll(() => focusedNumber(page)).toBe('3')
    await expect(page.locator(':focus')).toHaveAttribute('tabindex', '0')
    await expect(page.locator('table[role="grid"] [tabindex="0"]')).toHaveCount(1)
    await settled(page)
  })

  test('the last row left: focus goes to the table’s region, and Tab moves on from there', async ({ page }) => {
    await openTable(page, 1)
    await tabTo(page, 1)
    await page.keyboard.press('Alt+KeyX')
    await expect(page.getByRole('region', { name: 'Transactions' })).toBeFocused()
    await expect(page.getByRole('grid', { name: 'Transactions' })).toContainText('No transactions match these filters.')
    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: 'Show all' })).toBeFocused()
  })

  test('the ⋯ menu open on a row that leaves: the menu closes and focus goes to the row now at its place', async ({
    page,
  }) => {
    await openTable(page, 20)
    await tabTo(page, 3)
    await page.keyboard.press('Alt+KeyL') // the page's key: drop this row in a moment
    await page.keyboard.press('Shift+F10')
    await expect(menu(page)).toBeVisible()
    await expect(menu(page)).toHaveCount(0)
    await expect.poll(() => focusedNumber(page)).toBe('4')
    await settled(page)
  })

  test('delete through a dialog opened from the row: on Delete, focus goes to the row now at its place', async ({
    page,
  }) => {
    await openTable(page, 20)
    await tabTo(page, 5)
    await page.keyboard.press('Shift+F10')
    await page.keyboard.press('End') // the menu's last item
    await expect(page.getByRole('menuitem', { name: 'Delete…' })).toBeFocused()
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('alertdialog', { name: 'Delete this transaction?' })
    await expect(dialog).toBeVisible()
    await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(dialog.getByRole('button', { name: 'Delete' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(dialog).toHaveCount(0)
    await expect.poll(() => focusedNumber(page)).toBe('6')
    // and Cancel gives focus back to the same row
    await page.keyboard.press('Shift+F10')
    await page.keyboard.press('End')
    await page.keyboard.press('Enter')
    await expect(dialog).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await expect.poll(() => focusedNumber(page)).toBe('6')
    await settled(page)
  })

  test('the row leaves while a dialog opened from it is open: on Cancel, focus goes to the row now at its place', async ({
    page,
  }) => {
    await openTable(page, 20)
    await tabTo(page, 5)
    await page.keyboard.press('Alt+KeyL') // the page's key: drop this row in a moment
    await page.keyboard.press('Shift+F10')
    await page.keyboard.press('End')
    await page.keyboard.press('Enter') // Delete…
    const dialog = page.getByRole('alertdialog', { name: 'Delete this transaction?' })
    await expect(dialog).toBeVisible()
    await expect(rowOf(page, 5)).toHaveCount(0) // gone while the dialog is open (verifier F3)
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await expect.poll(() => focusedNumber(page)).toBe('6')
    await settled(page)
  })

  test('a restore never scrolls: the row far from the view leaves, its neighbour takes focus where it is', async ({
    page,
  }) => {
    await openTable(page, 2000)
    await tabTo(page, 2)
    const region = page.getByRole('region', { name: 'Transactions' })
    await region.evaluate((el) => {
      el.scrollTop = 30000
    })
    await expect.poll(async () => (await drawnBlocks(page)).some((b) => b.n > 200)).toBe(true)
    const before = await scrollTop(page)
    await page.keyboard.press('Alt+KeyX') // focus is still on row 2 (the pinned block)
    await expect.poll(() => focusedNumber(page)).toBe('3')
    // the view did not move to row 3: at most the removed row's height (since S0226 the virtualizer keeps the block in
    // view where it was, so the offset drops by that height in both browsers; the browser's own anchoring is off)
    expect(Math.abs((await scrollTop(page)) - before)).toBeLessThanOrEqual(2 * 44 + 1)
    await expect(page.locator(':focus')).not.toBeInViewport()
  })

  test('P9 (the table’s half): new data with the same ids keeps the focused row and the scroll offset', async ({
    page,
  }) => {
    await openTable(page, 200)
    await tabTo(page, 8)
    const region = page.getByRole('region', { name: 'Transactions' })
    await region.evaluate((el) => {
      el.scrollTop = 120
    })
    await expect.poll(() => scrollTop(page)).toBe(120)
    await page.keyboard.press('Alt+KeyG') // the page's key: the same rows read again (a stale cursor's restart gives the same)
    await expect(page.locator('#reads')).toHaveText('1')
    expect(await focusedNumber(page)).toBe('8')
    expect(await scrollTop(page)).toBe(120)
    await expect(page.getByRole('alert')).toHaveCount(0)
  })

  test('focus outside the table: a row that leaves moves the Tab stop to its neighbour, not focus', async ({
    page,
  }) => {
    await openTable(page, 20)
    await tabTo(page, 2)
    await page.getByRole('button', { name: 'Drop the first block' }).focus()
    await page.keyboard.press('Enter') // row 1 leaves; row 2 stays active
    await expect(page.getByRole('button', { name: 'Drop the first block' })).toBeFocused()
    await page.keyboard.press('Enter') // row 2, the active one, leaves
    await expect(page.getByRole('button', { name: 'Drop the first block' })).toBeFocused()
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    expect(await focusedNumber(page)).toBe('3')
  })
})

// --- S0225: per-table settings, the column menu, resize and density (A-transactions.md B.1.4; board 2; fixes S.6) ---

/** The visible headers' texts, in order (the checkbox and ⋯ columns left out). */
const headerTexts = (page: Page) =>
  page.evaluate(() =>
    [...document.querySelectorAll('table[role="grid"] thead th')]
      .map((th) => th.textContent.trim())
      .filter((t) => t !== '' && t !== 'Actions'),
  )
/** A column's drawn width in CSS px, read from its header. */
const headerWidth = (page: Page, header: string) =>
  page.evaluate((name) => {
    const th = [...document.querySelectorAll('table[role="grid"] thead th')].find((x) => x.textContent.trim() === name)
    return th === undefined ? null : Math.round(th.getBoundingClientRect().width)
  }, header)
const columnMenu = (page: Page) => page.getByRole('menu', { name: 'Columns' })
const DEFAULT_HEADERS = ['#', 'Date', 'Payee', 'Narration', 'Account', 'Amount', 'Currency']

test.describe('[INV-33] S0225: the column menu, resize and density', () => {
  test('keyboard only: show a column, reorder, widen, compact, close; Reset says so', async ({ page }) => {
    await openTable(page, 50)
    expect(await headerTexts(page)).toEqual(DEFAULT_HEADERS)
    await page.getByRole('button', { name: 'Drop the first block' }).focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press('Tab')
    const button = page.getByRole('button', { name: 'Columns', exact: true })
    await expect(button).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(columnMenu(page)).toBeVisible()
    // show Flag (hidden by default): Space; the menu stays open
    await page.getByRole('menuitemcheckbox', { name: 'Flag' }).focus()
    await page.keyboard.press(' ')
    await expect
      .poll(() => headerTexts(page))
      .toEqual(['#', 'Date', 'Flag', 'Payee', 'Narration', 'Account', 'Amount', 'Currency'])
    await expect(columnMenu(page)).toBeVisible()
    await expect(page.getByRole('menuitemcheckbox', { name: 'Flag' })).toHaveAttribute('aria-checked', 'true')
    // ↓ to Payee, ⌥↓ moves it after Narration; focus stays on it
    await page.keyboard.press('ArrowDown')
    await expect(page.getByRole('menuitemcheckbox', { name: 'Payee' })).toBeFocused()
    await page.keyboard.press('Alt+ArrowDown')
    await expect
      .poll(() => headerTexts(page))
      .toEqual(['#', 'Date', 'Flag', 'Narration', 'Payee', 'Account', 'Amount', 'Currency'])
    await expect(page.getByRole('menuitemcheckbox', { name: 'Payee' })).toBeFocused()
    await expect(page.getByRole('status').filter({ hasText: 'Payee moved' })).toHaveText('Payee moved to place 5 of 9.')
    // → widens it by 16 px and reads the width out (S1046, R2-D33: the stepper's keys are ← →)
    const before = (await headerWidth(page, 'Payee')) ?? 0
    await page.keyboard.press('ArrowRight')
    await expect.poll(() => headerWidth(page, 'Payee')).toBe(before + 16)
    await expect(page.getByRole('status').filter({ hasText: 'pixels' })).toHaveText(
      `Payee, ${String(before + 16)} pixels`,
    )
    // Compact density (the transaction grid only)
    await page.getByRole('menuitemradio', { name: 'Compact' }).focus()
    await page.keyboard.press(' ')
    await expect(page.locator('.density-compact')).toHaveCount(1)
    // Esc closes it, focus back on the button
    await page.keyboard.press('Escape')
    await expect(columnMenu(page)).toHaveCount(0)
    await expect(button).toBeFocused()
    // Reset this table: the last item; the defaults, and a toast with Undo
    await page.keyboard.press('Enter')
    await expect(columnMenu(page)).toBeVisible()
    await page.keyboard.press('End')
    await expect(page.getByRole('menuitem', { name: 'Reset this table' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(columnMenu(page)).toHaveCount(0)
    await expect.poll(() => headerTexts(page)).toEqual(DEFAULT_HEADERS)
    await expect(page.locator('.density-compact')).toHaveCount(0)
    await expect(page.getByText('Table settings reset.')).toBeVisible()
    await settled(page)
  })

  test('Undo after Reset brings the settings back; they are kept across a reload (per table and workspace)', async ({
    page,
  }) => {
    await openTable(page, 50)
    const button = page.getByRole('button', { name: 'Columns', exact: true })
    await button.click()
    await page.getByRole('menuitemcheckbox', { name: 'Narration' }).click()
    await expect.poll(() => headerTexts(page)).toEqual(['#', 'Date', 'Payee', 'Account', 'Amount', 'Currency'])
    await page.keyboard.press('Escape')
    await page.reload()
    await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
    expect(await headerTexts(page)).toEqual(['#', 'Date', 'Payee', 'Account', 'Amount', 'Currency'])
    await button.click()
    await page.getByRole('menuitem', { name: 'Reset this table' }).click()
    await expect.poll(() => headerTexts(page)).toEqual(DEFAULT_HEADERS)
    await page.getByRole('button', { name: 'Undo' }).click()
    await expect.poll(() => headerTexts(page)).toEqual(['#', 'Date', 'Payee', 'Account', 'Amount', 'Currency'])
    await page.reload()
    await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
    expect(await headerTexts(page)).toEqual(['#', 'Date', 'Payee', 'Account', 'Amount', 'Currency'])
  })

  test('a drag on a header’s right edge resizes live, never below the minimum, and is kept', async ({ page }) => {
    await openTable(page, 50)
    const grip = page.locator('thead th', { hasText: 'Narration' }).locator('.ft-grip')
    const box = await grip.boundingBox()
    if (box === null) throw new Error('no grip')
    const y = box.y + box.height / 2
    await page.mouse.move(box.x + box.width / 2, y)
    await page.mouse.down()
    await page.mouse.move(box.x + 60, y, { steps: 4 })
    await expect.poll(() => headerWidth(page, 'Narration')).toBeGreaterThan(260)
    await page.mouse.move(box.x - 600, y, { steps: 4 }) // far past the minimum
    await expect.poll(() => headerWidth(page, 'Narration')).toBe(80)
    await page.mouse.up()
    await page.reload()
    await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
    expect(await headerWidth(page, 'Narration')).toBe(80)
  })

  test('a drag by touch (Chromium) or mouse (WebKit) keeps the grip off its edge (capture) and stores once (verifier V2)', async ({
    page,
    browserName,
  }) => {
    await openTable(page, 50)
    // count the table-settings writes the page makes
    await page.evaluate(() => {
      const w = window as unknown as { tableWrites: number }
      w.tableWrites = 0
      // the prototype's method, wrapped (an own `setItem` on localStorage would be stored as a key)
      // eslint-disable-next-line @typescript-eslint/unbound-method -- called with its own `this` below
      const setItem = Storage.prototype.setItem
      Storage.prototype.setItem = function (this: Storage, k: string, v: string) {
        if (k.includes('/table/')) w.tableWrites += 1
        setItem.call(this, k, v)
      }
    })
    const writes = () => page.evaluate(() => (window as unknown as { tableWrites: number }).tableWrites)
    const box = await page.locator('thead th', { hasText: 'Narration' }).locator('.ft-grip').boundingBox()
    if (box === null) throw new Error('no grip')
    const x = box.x + box.width / 2
    const y = box.y + box.height / 2
    const before = (await headerWidth(page, 'Narration')) ?? 0
    if (browserName === 'chromium') {
      const cdp = await page.context().newCDPSession(page)
      const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', px: number) =>
        cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x: px, y }] })
      await touch('touchStart', x)
      for (let i = 1; i <= 5; i++) await touch('touchMove', x + i * 12)
      await touch('touchMove', x + 140) // far off the grip: capture keeps it
      expect(await writes()).toBe(0)
      await touch('touchEnd', x + 140)
    } else {
      await page.mouse.move(x, y)
      await page.mouse.down()
      await page.mouse.move(x + 140, y + 200, { steps: 6 }) // far off the grip and the header: capture keeps it
      expect(await writes()).toBe(0)
      await page.mouse.up()
    }
    await expect.poll(() => headerWidth(page, 'Narration')).toBe(before + 140)
    expect(await writes()).toBe(1)
  })

  for (const theme of ['light', 'dark'] as const)
    test(`axe passes with the column menu open (${theme}; INV-18)`, async ({ page }) => {
      await openTable(page, 50, theme)
      await page.getByRole('button', { name: 'Columns', exact: true }).click()
      await expect(columnMenu(page)).toBeVisible()
      await settled(page)
      await checkA11y(page)
    })
})

// --- S0237 -----------------------------------------------------------------------------------------------------

/** What has focus: a header's name, or a cell's block number, line (0-based) and column (`aria-colindex`), with an
 * editor's value when focus is in one, and whether the focused element draws a ring (box-shadow). */
const focusAt = (page: Page) =>
  page.evaluate(() => {
    const el = document.activeElement
    if (el === null) return null
    const ringed = getComputedStyle(el).boxShadow !== 'none'
    if (el.tagName === 'TH') return { header: el.textContent.replace(/[↑↓]/g, '').trim(), ringed }
    const td = el.closest('td')
    const body = el.closest('tbody')
    const tr = el.closest('tr')
    if (td === null || body === null || tr === null) return { tag: el.tagName }
    const first: (Element | undefined)[] = [...(body.querySelector('tr')?.querySelectorAll('td') ?? [])]
    return {
      n: first[1]?.textContent.trim() ?? '',
      line: [...body.querySelectorAll('tr')].indexOf(tr),
      col: Number(td.getAttribute('aria-colindex')),
      ...(el instanceof HTMLInputElement ? { editor: el.value } : { ringed }),
    }
  })
/** How many cells other than the focused element draw a ring. */
const otherRings = (page: Page) =>
  page.evaluate(
    () =>
      [...document.querySelectorAll('table[role="grid"] td, table[role="grid"] th')].filter(
        (c) =>
          c !== document.activeElement && getComputedStyle(c).boxShadow !== 'none' && !c.closest('.ft-row-actions'),
      ).length,
  )
const header = (page: Page, name: string) =>
  page.locator('table[role="grid"] thead th').filter({ hasText: new RegExp(`^${name}\\s*[↑↓]?$`) })

test.describe('[INV-33] S0237: sort headers (the server sorts; the gallery stands in for it)', () => {
  test('keyboard only: ↑ from the first row reaches a header, → moves, Enter sorts and again reverses, ↓ returns', async ({
    page,
  }) => {
    await openTable(page, 50)
    await tabTo(page, 1)
    await page.keyboard.press('ArrowUp')
    await expect.poll(() => focusAt(page)).toEqual({ header: 'Date', ringed: true })
    await page.keyboard.press('ArrowRight')
    await expect.poll(() => focusAt(page)).toEqual({ header: 'Payee', ringed: true })
    await page.keyboard.press('ArrowRight')
    await expect.poll(() => focusAt(page)).toEqual({ header: 'Amount', ringed: true }) // Narration, Account do not sort
    expect(await otherRings(page)).toBe(0)
    await page.keyboard.press('Enter')
    await expect(page.locator('#sort')).toHaveText('amount asc')
    await expect(header(page, 'Amount')).toHaveAttribute('aria-sort', 'ascending')
    await expect(header(page, 'Amount')).toContainText('↑')
    await page.keyboard.press('Enter')
    await expect(page.locator('#sort')).toHaveText('amount desc')
    await expect(header(page, 'Amount')).toHaveAttribute('aria-sort', 'descending')
    await expect(page.locator('thead th[aria-sort]')).toHaveCount(1)
    await expect.poll(() => focusAt(page)).toEqual({ header: 'Amount', ringed: true })
    // Tab leaves the table and Shift+Tab comes back to the header that holds the Tab stop
    await page.keyboard.press('Tab')
    await page.keyboard.press('Shift+Tab')
    await expect.poll(() => focusAt(page)).toEqual({ header: 'Amount', ringed: true })
    await page.keyboard.press('ArrowDown')
    const first = await page.evaluate(
      () =>
        document.querySelector('table[role="grid"] tbody:not([aria-hidden]) tr')?.querySelectorAll('td')[1]
          ?.textContent,
    )
    await expect.poll(() => focusedNumber(page)).toBe(first?.trim())
  })

  test('a press on a header sorts it; a press on its grip does not', async ({ page }) => {
    await openTable(page, 50)
    await header(page, 'Payee').click()
    await expect(page.locator('#sort')).toHaveText('payee asc')
    await expect.poll(() => focusAt(page)).toEqual({ header: 'Payee', ringed: true })
    await header(page, 'Amount').locator('.ft-grip').click()
    await header(page, 'Narration').click()
    await expect(page.locator('#sort')).toHaveText('payee asc')
  })

  for (const theme of ['light', 'dark'] as const)
    test(`axe passes with a sorted header focused (${theme}; INV-18)`, async ({ page }) => {
      await openTable(page, 50, theme)
      await tabTo(page, 1)
      await page.keyboard.press('ArrowUp')
      await page.keyboard.press('Enter')
      await expect(page.locator('#sort')).toHaveText('date asc')
      await settled(page)
      await checkA11y(page)
    })
})

test.describe('[INV-33] S0237: cell mode', () => {
  test('keyboard only: the cell keys, the ring on the focused cell, and the edit lifecycle', async ({ page }) => {
    await openTable(page, 50, 'light', 'cell')
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    await expect.poll(() => focusAt(page)).toEqual({ n: '1', line: 0, col: 1, ringed: true })
    for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowRight')
    await expect.poll(() => focusAt(page)).toEqual({ n: '1', line: 0, col: 4, ringed: true }) // Payee
    expect(await otherRings(page)).toBe(0)

    // Enter edits with the text selected; typing replaces it; Enter keeps it and moves down
    await page.keyboard.press('Enter')
    await expect.poll(() => focusAt(page)).toEqual({ n: '1', line: 0, col: 4, editor: 'Market Hall' })
    await page.keyboard.type('Market Hall East')
    await page.keyboard.press('Enter')
    await expect(page.locator('#change')).toHaveText('payee of t0: Market Hall East')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: 4, ringed: true })
    await expect(page.locator('table[role="grid"]')).toContainText('Market Hall East')

    // a typed capital starts an edit with it; Tab keeps and moves right
    await page.keyboard.press('Shift+Z')
    await page.keyboard.type('oo')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: 4, editor: 'Zoo' })
    await page.keyboard.press('Tab')
    await expect(page.locator('#change')).toHaveText('payee of t1: Zoo')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: 5, ringed: true }) // Narration

    // F2 and Shift+Tab: nothing changed, so nothing is kept; focus one column left
    await page.keyboard.press('F2')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: 5, editor: 'Electricity, November' })
    await page.keyboard.press('Shift+Tab')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: 4, ringed: true })
    await expect(page.locator('#change')).toHaveText('payee of t1: Zoo')

    // Esc cancels with focus back on the cell; Esc again is the table's (clears the selection)
    await page.keyboard.press(' ')
    await expect(page.locator('#selected')).toHaveText('1')
    await page.keyboard.press('Enter')
    await page.keyboard.type('Nothing')
    await page.keyboard.press('Escape')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: 4, ringed: true })
    await expect(page.locator('#change')).toHaveText('payee of t1: Zoo')
    await expect(page.locator('#selected')).toHaveText('1')
    await page.keyboard.press('Escape')
    await expect(page.locator('#selected')).toHaveText('0')

    // a line column moves by line: Account of #2, its second posting, then the next transaction's first
    await page.keyboard.press('ArrowRight')
    await page.keyboard.press('ArrowRight')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 0, col: 6, ringed: true })
    await page.keyboard.press('ArrowDown')
    await expect.poll(() => focusAt(page)).toEqual({ n: '2', line: 1, col: 6, ringed: true })
    await page.keyboard.press('ArrowDown')
    await expect.poll(() => focusAt(page)).toEqual({ n: '3', line: 0, col: 6, ringed: true })
    // the owner's rule (2026-12-04): the page's shortcut is ⌥O; a bare o types into the cell like any character
    await page.keyboard.press('Alt+KeyO')
    await expect(page.locator('#opened')).toHaveText('details #3')
    await page.keyboard.press('o')
    await expect.poll(() => focusAt(page)).toEqual({ n: '3', line: 0, col: 6, editor: 'o' })
    await page.keyboard.press('Escape')
    // ⌥U is a dead key on a US Mac (it waits to accent the next letter): the table takes it by its place, and the next
    // character typed into a cell arrives as itself. Playwright sends keys without the OS input method, so a real
    // Mac's pending accent is not reproduced here (stated in the journal).
    await page.keyboard.press('Alt+KeyU')
    await expect(page.locator('#opened')).toHaveText('marked #3')
    await page.keyboard.press('e')
    await expect.poll(() => focusAt(page)).toEqual({ n: '3', line: 0, col: 6, editor: 'e' })
    await page.keyboard.press('Escape')
    // S1046 (R2-D1, replacing verifier V1's rule): `?` types on an editable cell; ⌘/ lists the keys from it
    await page.keyboard.press('Shift+?')
    await expect.poll(() => focusAt(page)).toEqual({ n: '3', line: 0, col: 6, editor: '?' })
    await page.keyboard.press('Escape')
    await expect(page.locator('table[role="grid"] input')).toHaveCount(0)
    await page.keyboard.press(`${(await shortcutKeys(page)).mod}+/`)
    await expect(page.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.locator('table[role="grid"] input')).toHaveCount(0)
    // ↑ on the first row reaches the header row
    await page.keyboard.press(`${(await shortcutKeys(page)).mod}+ArrowUp`)
    await page.keyboard.press('ArrowUp')
    await expect.poll(() => focusAt(page)).toEqual({ header: 'Date', ringed: true })
  })

  test('a double click edits the cell; a press elsewhere keeps the edit', async ({ page }) => {
    await openTable(page, 50, 'light', 'cell')
    const cell = page.locator('table[role="grid"] tbody:not([aria-hidden])').nth(2).locator('td[aria-colindex="4"]')
    await cell.dblclick()
    await expect.poll(() => focusAt(page)).toEqual({ n: '3', line: 0, col: 4, editor: 'Corner Bakery' })
    // → collapses the selected text to its end (End does not move the caret in a macOS text field, whose editing keys
    // both engines follow on a Mac host)
    await page.keyboard.press('ArrowRight')
    await page.keyboard.type(' & Co')
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await expect(page.locator('#change')).toHaveText('payee of t2: Corner Bakery & Co')
    await expect(page.locator('table[role="grid"] input')).toHaveCount(0)
  })

  // S0315 (BL-0510; conventions §5 "On Windows and Linux"; A-transactions R2-D1): in an open cell the ⌘ keys that
  // edit or move text are the field's, and the ones that act on a closed cell (⌘D, ⌘E) or are the shell's but ⌘K, ⌘R
  // (⌘1) are silent. gallery-chromium runs it in the Windows form (Ctrl), gallery-webkit in a Mac's (⌘). The app's part
  // is checked on every host: the press is not prevented, the editor keeps focus, no row, toast or page changes. The
  // text's part (Ctrl+Backspace deletes a word, Ctrl+Z undoes it, Ctrl+A then Ctrl+X cuts all) only in the Windows form
  // on a Linux or Windows host: on a Mac host the browser edits text with the Mac's keys whatever form the page is in.
  test('@regression-guard keyboard only: in an open cell the text keys are the field’s, in the Windows form too', async ({
    page,
  }) => {
    await openTable(page, 50, 'light', 'cell')
    const keys = await shortcutKeys(page)
    const textToo = keys.mod === 'Control' && process.platform !== 'darwin'
    // a listener after every one of the page's: it sees whether the page took the press
    await page.evaluate(() => {
      const w = window as unknown as { __ftLast?: { key: string; taken: boolean } }
      window.addEventListener('keydown', (e) => {
        w.__ftLast = { key: e.key, taken: e.defaultPrevented }
      })
    })
    const last = () => page.evaluate(() => (window as unknown as { __ftLast?: unknown }).__ftLast ?? null)
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowRight')
    await page.keyboard.press('Enter')
    await page.keyboard.press('ArrowRight')
    await page.keyboard.type(' and Co')
    await expect.poll(() => focusAt(page)).toEqual({ n: '1', line: 0, col: 4, editor: 'Market Hall and Co' })
    const shellBefore = await page.locator('#shell').textContent()

    const leftToField = async (chord: string, key: string, text?: string) => {
      await page.keyboard.press(`${keys.mod}+${chord}`)
      expect(await last(), chord).toEqual({ key, taken: false })
      const at = await focusAt(page)
      expect(at && 'editor' in at, `${chord}: the editor keeps focus`).toBe(true)
      if (textToo && text !== undefined) expect(at, chord).toEqual({ n: '1', line: 0, col: 4, editor: text })
      await expect(page.locator('#selected')).toHaveText('0')
      await expect(page.locator('#shell')).toHaveText(shellBefore ?? '')
      await expect(page.getByText(/^Copied/)).toHaveCount(0)
    }
    await leftToField('Backspace', 'Backspace', 'Market Hall and ') // Ctrl+Backspace: delete the word
    await leftToField('z', 'z', 'Market Hall and Co')
    await leftToField('a', 'a')
    await leftToField('c', 'c')
    await leftToField('x', 'x', '')
    await leftToField('z', 'z', 'Market Hall and Co')
    await leftToField('ArrowUp', 'ArrowUp')
    await leftToField('ArrowDown', 'ArrowDown')
    await leftToField('d', 'd')
    await leftToField('e', 'e')
    await leftToField('1', '1')
    await leftToField('v', 'v')
    // Esc cancels: nothing was kept
    await page.keyboard.press('Escape')
    await expect.poll(() => focusAt(page)).toEqual({ n: '1', line: 0, col: 4, ringed: true })
    await expect(page.locator('#change')).not.toContainText('Market Hall and')

    // on a closed cell the same chords are the table's and the shell's: taken, and acting
    await page.keyboard.press(`${keys.mod}+a`)
    expect(await last()).toEqual({ key: 'a', taken: true })
    await expect(page.locator('#selected')).toHaveText('50')
    await page.keyboard.press(`${keys.mod}+1`)
    await expect(page.locator('#shell')).toHaveText('page dashboards')
  })

  for (const theme of ['light', 'dark'] as const)
    test(`axe passes with an editor open (${theme}; INV-18)`, async ({ page }) => {
      await openTable(page, 50, theme, 'cell')
      await page.getByRole('button', { name: 'Columns', exact: true }).focus()
      await page.keyboard.press('Tab')
      for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowRight')
      await page.keyboard.press('Enter')
      await expect(page.locator('table[role="grid"] input')).toBeFocused()
      await settled(page)
      await checkA11y(page)
    })
})

// --- S0249: group header rows (`?groups=1`; S-U2 B.4, boards 2, 4, 5) ----------------------------------------------

test.describe('[INV-33] [L9-15] group header rows (S0249)', () => {
  async function openGrouped(page: Page, theme: 'light' | 'dark' = 'light'): Promise<void> {
    await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
    await quietDevClient(page)
    await page.goto(`/dev/gallery/table?blocks=200&groups=1&theme=${theme}`)
    await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
  }
  /** The `#` of the block holding focus, read from its first line row (a group header row may come first). */
  const focusedN = (page: Page) =>
    page.evaluate(() => {
      const row = document.activeElement?.closest('tbody')?.querySelector('tr.ft-line')
      return row?.querySelectorAll('td')[1]?.textContent.trim() ?? null
    })
  /** Where the group header row `label` is against the region's view under the sticky column header. */
  const headerInView = (page: Page, label: string) =>
    page.evaluate((text) => {
      const region = document.querySelector('[role="region"][aria-label="Transactions"]')
      const th = [...document.querySelectorAll('tr.ft-group [role="rowheader"]')].find((e) =>
        e.textContent.startsWith(text),
      )
      // the column header's cells are sticky, not its row group (whose box scrolls away): the view starts under them
      const top = Math.max(
        region?.getBoundingClientRect().top ?? 0,
        region?.querySelector('thead th')?.getBoundingClientRect().bottom ?? 0,
      )
      const r = th?.getBoundingClientRect()
      return r !== undefined && r.top >= top - 1 && r.bottom <= (region?.getBoundingClientRect().bottom ?? 0)
    }, label)

  test('keyboard only: ↓ ↑ skip the header rows, Home and End reach the ends with the first header in view', async ({
    page,
  }) => {
    await openGrouped(page)
    const heads = page.locator('tr.ft-group [role="rowheader"]')
    await expect(heads.first()).toHaveText('Added · 3Added, 3 transactions')
    await expect(heads.nth(1)).toHaveText('Changed · 195Changed, 195 transactions')
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    expect(await focusedN(page)).toBe('1')
    for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowDown')
    // #3 → #4: across the "Changed" row, which never takes focus
    await expect.poll(() => focusedN(page)).toBe('4')
    expect(await page.evaluate(() => document.activeElement?.closest('tr')?.classList.contains('ft-group'))).toBe(false)
    await page.keyboard.press('ArrowUp')
    await expect.poll(() => focusedN(page)).toBe('3')
    // ↑ into a group's first block from below: its header comes into view with it (verifier F3)
    await page.keyboard.press('PageDown')
    await page.keyboard.press('PageDown')
    await expect.poll(() => headerInView(page, 'Changed')).toBe(false)
    for (let i = 0; i < 100 && (await focusedN(page)) !== '4'; i++) await page.keyboard.press('ArrowUp')
    expect(await focusedN(page)).toBe('4')
    await expect.poll(() => headerInView(page, 'Changed')).toBe(true)
    await page.keyboard.press('End')
    await expect.poll(() => focusedN(page)).toBe('200')
    await expect.poll(() => headerInView(page, 'Removed')).toBe(true)
    await page.keyboard.press('Home')
    await expect.poll(() => focusedN(page)).toBe('1')
    // the first block's header is in view, under the sticky column header (it is measured with its block)
    await expect.poll(() => headerInView(page, 'Added')).toBe(true)
    // Space, then ⇧↓ across the group boundary: blocks only
    for (let i = 0; i < 2; i++) await page.keyboard.press('ArrowDown')
    await page.keyboard.press(' ')
    await page.keyboard.press('Shift+ArrowDown')
    await expect(page.locator('#selected')).toHaveText('2')
    await expect(page.locator('tr.ft-group[aria-selected]')).toHaveCount(0)
    // a press on a header row does nothing: the Tab stop stays on #4
    await heads.nth(1).click()
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    expect(await focusedN(page)).toBe('4')
  })

  test('a group emptied by the data loses its header; the next block takes it', async ({ page }) => {
    await openGrouped(page)
    for (let i = 0; i < 3; i++) await page.getByRole('button', { name: 'Drop the first block' }).click()
    const heads = page.locator('tr.ft-group [aria-hidden="true"]')
    await expect(heads.first()).toHaveText('Changed · 195')
    await expect(page.locator('tr.ft-group').filter({ hasText: 'Added' })).toHaveCount(0)
    // the header row sits right above #4's first line, with no gap or overlap (its block measured with it)
    const gap = await page.evaluate(() => {
      const head = document.querySelector('tr.ft-group')
      const line = head?.nextElementSibling
      return (line?.getBoundingClientRect().top ?? 0) - (head?.getBoundingClientRect().bottom ?? 0)
    })
    expect(Math.abs(gap)).toBeLessThan(1)
  })

  test('virtualization with headers: P1 and P4 hold, and a header is never drawn without its block', async ({
    page,
  }) => {
    await openGrouped(page)
    await page.getByRole('button', { name: 'Columns', exact: true }).focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press('End')
    await expect.poll(() => focusedN(page)).toBe('200')
    const drawn = await page.locator('table[role="grid"] tbody:not([aria-hidden])').count()
    expect(drawn).toBeLessThan(60)
    // every header row is inside a drawn block's rowgroup, before that block's first line
    const orphans = await page.evaluate(
      () =>
        [...document.querySelectorAll('tr.ft-group')].filter(
          (r) => r.parentElement?.querySelector(':scope > tr.ft-line') === null || r.previousElementSibling !== null,
        ).length,
    )
    expect(orphans).toBe(0)
  })

  test('at 400 px the table scrolls inside its card and the header’s label stays in view when scrolled sideways', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 400, height: 800 })
    await openGrouped(page)
    const region = page.getByRole('region', { name: 'Transactions' })
    await region.evaluate((el) => {
      el.scrollLeft = 300
    })
    const label = page.locator('tr.ft-group [aria-hidden="true"]').first()
    const [r, l] = await Promise.all([region.boundingBox(), label.boundingBox()])
    expect(l).not.toBeNull()
    expect(r).not.toBeNull()
    if (l !== null && r !== null) {
      expect(l.x).toBeGreaterThanOrEqual(r.x)
      expect(l.x + l.width).toBeLessThanOrEqual(r.x + r.width)
    }
  })

  for (const theme of ['light', 'dark'] as const)
    test(`[INV-18] axe: the grouped table, ${theme}`, async ({ page }) => {
      await openGrouped(page, theme)
      await settled(page)
      await checkA11y(page)
    })
})
