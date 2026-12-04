// [INV-33] [L9-15] The DataTable in real Chromium and WebKit (S0223; A-transactions.md Part B, B.1.4-B.1.5, B.1.11,
// B.1.13), on the gallery's table page (`/dev/gallery/table`, invented transactions): keyboard only, one Tab stop and
// every row-mode key, the selection, ⌘C, the shell's chords still reaching the shell from the table, and the
// structural speed checks P1 (only the blocks near the view are drawn), P2 (no block is ever split) and P4 (the
// active block stays drawn and focused far away). The harness runs axe on the page at the end.
import type { Page } from '@playwright/test'

import { expect, test } from '../harness/fixtures'
import { settled, shortcutKeys } from '../keys'

async function openTable(page: Page, blocks = 200, theme: 'light' | 'dark' = 'light'): Promise<void> {
  // The dev server's hot-reload socket is answered by one that reaches nothing (INV-24), as in the other gallery specs.
  await page.routeWebSocket(/^ws:\/\/localhost:5299\//, () => undefined)
  await page.goto(`/dev/gallery/table?blocks=${String(blocks)}&theme=${theme}`)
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
      for (const td of b.querySelectorAll('td')) {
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
            (td.nextElementSibling === null && Math.abs(r.right - edge.right) < 1))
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

/** How many blocks intersect the scroll region's visible area under the sticky header. */
const visibleBlocks = (page: Page) =>
  page.evaluate(() => {
    const region = document.querySelector('[role="region"][aria-label="Transactions"]')
    const head = region?.querySelector('thead')
    if (!region || !head) return 0
    const top = head.getBoundingClientRect().bottom
    const bottom = region.getBoundingClientRect().bottom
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
    await page.getByRole('button', { name: 'Change the filter' }).focus()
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

    // the shell's chords pass through the table (the table marks only its own keys handled)
    await page.keyboard.press(`${keys.mod}+1`)
    await expect(page.locator('#shell')).toHaveText(/^page /)
    expect(await focusedNumber(page)).toBe('2')

    // `/` goes to the filter bar; Shift+Tab from the table leaves it in one step, Tab returns to the same row
    await page.keyboard.press('/')
    await expect(page.getByRole('searchbox', { name: 'Filter' })).toBeFocused()
    await page.getByRole('button', { name: 'Change the filter' }).focus()
    await page.keyboard.press('Tab')
    expect(await focusedNumber(page)).toBe('2')
    await page.keyboard.press('Tab')
    expect(await focusedNumber(page)).toBeNull()
  })

  test('a new read clears the selection and says so; new data with the same ids keeps the row', async ({ page }) => {
    await openTable(page)
    await page.getByRole('button', { name: 'Change the filter' }).focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press(' ')
    await expect(page.locator('#selected')).toHaveText('1')
    await page.getByRole('button', { name: 'New data' }).click()
    await page.getByRole('button', { name: 'Change the filter' }).focus()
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
    await page.getByRole('button', { name: 'Change the filter' }).focus()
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
    await page.getByRole('button', { name: 'Change the filter' }).focus()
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
    await page.getByRole('button', { name: 'Change the filter' }).focus()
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
    await page.getByRole('button', { name: 'Change the filter' }).focus()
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
  await page.getByRole('button', { name: 'Change the filter' }).focus()
  await page.keyboard.press('Tab')
  await page.keyboard.press(' ')
  await expect(page.locator('tbody tr[aria-selected="true"]').first()).toBeVisible()
})
