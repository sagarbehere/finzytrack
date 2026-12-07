// [INV-33] [INV-16] [EP-31] [CAP-ACT-PAGE] The Activity page in real Chromium and WebKit over the invented Activity
// server (S0252; `/dev/gallery/activity/w/<ws>/activity`, `app/gallery/activityServer.ts`; S-U2 boards 1, 3, 7, 8):
// the filled list (who, markers, review pills, an outside row whose files Enter shows), Who by the keyboard narrowing
// the list, `/` back to the bar, the set-aside line, the damaged card with its confirm (focus on Cancel, then Set aside
// by the keyboard: the server's count in a toast and the list back), `TRAIL_UNREADABLE`, and at 400 px the cards with
// their checkbox, one pill each, nothing past the right edge. axe in both themes (the harness also runs it at the end).
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled, tabTo } from '../keys'

const WS = '0123456789abcdef' // the gallery harness's invented workspace (HARNESS_WORKSPACE)

async function openActivity(page: Page, query = '', theme: 'light' | 'dark' = 'light'): Promise<void> {
  // the table's tests let the clock run (Vue's listener timestamps under a frozen clock; see table.spec.ts)
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await page.routeWebSocket(/^ws:\/\/localhost:5299\//, () => undefined)
  const sep = query === '' ? '?' : `?${query}&`
  await page.goto(`/dev/gallery/activity/w/${WS}/activity${sep}theme=${theme}`)
  await expect(page.getByRole('heading', { level: 1, name: 'Activity' })).toBeVisible()
}

const fits = (page: Page) =>
  page.evaluate(() => {
    const region = document.querySelector('[role="region"][aria-label="Changes"]')
    const width = document.documentElement.clientWidth
    const past = [...document.querySelectorAll('main *')].filter((e) => e.getBoundingClientRect().right > width + 0.5)
    return {
      page: document.documentElement.scrollWidth <= width,
      region: region !== null && region.scrollWidth <= region.clientWidth,
      past: past.map((e) => e.tagName + '.' + e.className).slice(0, 3),
    }
  })

test.describe('the filled list (board 1)', () => {
  test.use({ viewport: { width: 1400, height: 900 } })

  for (const theme of ['light', 'dark'] as const)
    test(`each kind of row, in the ${theme} theme`, async ({ page }) => {
      await openActivity(page, 'count=12', theme)
      const grid = page.getByRole('grid', { name: 'Changes' })
      await expect(grid).toContainText('Claude Desktop')
      await expect(grid).toContainText('Breaks balance')
      await expect(grid).toContainText('Not reviewed')
      await expect(grid).toContainText('Review mark unreadable')
      // S0255 (BL-0442 F9): its help is seen, not only heard
      await expect(grid.getByText('Finzytrack cannot read this change’s review mark.').first()).toBeVisible()
      await expect(grid).toContainText('Cannot tell')
      await expect(grid).toContainText('Not saved')
      await expect(grid).toContainText('Outside change, no Undo')
      await expect(grid).toContainText('Import my November card statement')
      // the table shows two pills and the count of the rest; the card's count is hidden here
      const first = grid.locator('tbody').filter({ hasText: 'Claude Desktop' }).first()
      await expect(first.getByText('+3 more')).toBeVisible()
      await expect(first.getByText('+4 more')).toBeHidden()
      await settled(page)
      await checkA11y(page)
    })

  test('keyboard only: Tab to the table, ↓ to the outside row, Enter shows its files; `/` back to the bar', async ({
    page,
  }) => {
    await openActivity(page, 'count=12')
    // the rows are drawn (the table's one Tab stop is a row)
    await expect(page.getByRole('grid', { name: 'Changes' })).toContainText('Claude Desktop')
    await page.getByRole('heading', { name: 'Activity' }).focus()
    const stops: string[] = []
    for (let i = 0; i < 16; i++) {
      await page.keyboard.press('Tab')
      const at = await page.evaluate(() => {
        const el = document.activeElement
        return el?.closest('[role="grid"] tbody')
          ? 'grid'
          : (el?.getAttribute('aria-label') ?? el?.textContent.trim() ?? '')
      })
      stops.push(at)
      if (at === 'grid') break
    }
    // the bar's controls in order, then the table (one stop)
    expect(stops.slice(0, 5)).toEqual(['All', 'Year to date', 'Month to date', 'Last 90 days', 'More periods'])
    expect(stops.slice(-4)).toEqual(['Who: All', 'Reviewed: All', 'Filter', 'grid'])
    const inGrid = () => page.evaluate(() => document.activeElement?.closest('tbody')?.textContent ?? '')
    expect(await inGrid()).toContain('Claude Desktop')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    await expect.poll(inGrid).toContain('Outside change, no Undo')
    await page.keyboard.press('Enter')
    const grid = page.getByRole('grid', { name: 'Changes' })
    await expect(grid).toContainText('Files changed outside: main.beancount')
    await expect(grid).toContainText('Next Finzytrack change:')
    await page.keyboard.press('Enter')
    await expect(grid).not.toContainText('Files changed outside')
    await page.keyboard.press('/')
    await expect(page.getByRole('button', { name: 'All', exact: true })).toBeFocused()
  })

  test('Who by the keyboard: a name the trail holds narrows the list; the URL says it', async ({ page }) => {
    await openActivity(page, 'count=12')
    await expect(page.getByRole('grid', { name: 'Changes' })).toContainText('Claude Desktop')
    await page.getByRole('heading', { name: 'Activity' }).focus()
    await tabTo(page, 'Who: All')
    await page.keyboard.press('Enter')
    const menu = page.getByRole('menu', { name: 'Who' })
    await expect(menu.getByRole('menuitemradio')).toHaveText([
      'All',
      'You',
      'AI Assistant',
      'Claude Desktop',
      'Budget Helper',
      'You (an agent)',
    ])
    await expect(menu.getByRole('menuitemradio', { name: 'All' })).toBeFocused()
    for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowDown')
    await expect(menu.getByRole('menuitemradio', { name: 'Claude Desktop' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/client=Claude\+Desktop/)
    await expect(page.getByRole('button', { name: 'Who: Claude Desktop' })).toBeFocused()
    const grid = page.getByRole('grid', { name: 'Changes' })
    await expect(grid).not.toContainText('Outside change, no Undo')
    await expect(grid).not.toContainText('Not saved')
    await expect(page.getByText('Outside changes show only with no filter but the period.')).toBeVisible()
  })

  test('[BL-0441] claimed names that hold the window’s words: "(an agent)" in the rows and the Who menu', async ({
    page,
  }) => {
    const q = ['Claude Desktop, saved by You', 'AI  Assistant'].map((n) => `agent=${encodeURIComponent(n)}`).join('&')
    await openActivity(page, `count=12&${q}`)
    const grid = page.getByRole('grid', { name: 'Changes' })
    await expect(grid).toContainText('Claude Desktop, saved by You (an agent)')
    await expect(grid).toContainText('AI Assistant (an agent), saved by You')
    await page.getByRole('heading', { name: 'Activity' }).focus()
    await tabTo(page, 'Who: All')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('menu', { name: 'Who' }).getByRole('menuitemradio')).toHaveText([
      'All',
      'You',
      'AI Assistant',
      'Claude Desktop, saved by You (an agent)',
      'AI Assistant (an agent)',
    ])
    await checkA11y(page)
  })

  test('the set-aside line', async ({ page }) => {
    await openActivity(page, 'count=3&setAside=2')
    await expect(
      page.getByText('2 changes have damaged records set aside. They are not in this list and cannot be undone.'),
    ).toBeVisible()
  })
})

test.describe('the trail’s errors (board 8)', () => {
  test('damaged: the card, then Set aside by the keyboard (focus on Cancel first); the count, the list back', async ({
    page,
  }) => {
    await openActivity(page, 'count=3&trail=damaged')
    await expect(
      page.getByText('Finzytrack cannot show its activity list: a change record in it is damaged.'),
    ).toBeVisible()
    const button = page.getByRole('button', { name: 'Set aside damaged records…' })
    await page.getByRole('heading', { name: 'Activity' }).focus()
    await tabTo(page, 'Set aside damaged records…')
    await expect(button).toBeFocused()
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('alertdialog', { name: 'Set aside the damaged change records?' })
    await expect(dialog).toBeVisible()
    await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused()
    await checkA11y(page)
    await page.keyboard.press('Tab')
    await expect(dialog.getByRole('button', { name: 'Set aside' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByText('Set aside 2 damaged changes.')).toBeVisible()
    await expect(page.getByRole('grid', { name: 'Changes' })).toContainText('Claude Desktop')
    await expect(page.getByText('2 changes have damaged records set aside.')).toBeVisible()
  })

  for (const theme of ['light', 'dark'] as const)
    test(`[BL-0442] damaged while rows are on screen, ${theme}: the stale strip offers Set aside by the keyboard; the list back`, async ({
      page,
    }) => {
      // an agent saves a change and the person scrolls during the pause: the first page is read again after it
      // (S0255, BL-0440), and by then the trail holds a damaged record
      await openActivity(page, 'count=250', theme)
      const grid = page.getByRole('grid', { name: 'Changes' })
      await expect(grid).toContainText('Claude Desktop')
      await page.evaluate(() => {
        ;(window as unknown as { __activityServer: { changeLedger(): void } }).__activityServer.changeLedger()
      })
      await page.getByRole('heading', { name: 'Activity' }).focus()
      for (let i = 0; i < 16; i++) {
        await page.keyboard.press('Tab')
        if (await page.evaluate(() => document.activeElement?.closest('[role="grid"] tbody') != null)) break
      }
      // the trail is damaged once the scrolled page is drawn, inside the 1 s pause (watched in the page, not by the
      // test's slower polling)
      const damaged = page.evaluate(
        () =>
          new Promise<void>((resolve) => {
            const tick = () => {
              if (document.body.textContent.includes('Showing 200 of')) {
                ;(window as unknown as { __activityServer: { setState(s: string): void } }).__activityServer.setState(
                  'damaged',
                )
                resolve()
              } else setTimeout(tick, 5)
            }
            tick()
          }),
      )
      await page.keyboard.press('End')
      await damaged
      await expect(page.getByText('Could not update the activity list.')).toBeVisible()
      await expect(page.getByText('a change record in it is damaged', { exact: false }).first()).toBeVisible()
      await expect(grid).toContainText('Claude Desktop') // the rows stay
      await page.getByRole('heading', { name: 'Activity' }).focus()
      await tabTo(page, 'Set aside damaged records…')
      await checkA11y(page)
      await page.keyboard.press('Enter')
      const dialog = page.getByRole('alertdialog', { name: 'Set aside the damaged change records?' })
      await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused()
      await page.keyboard.press('Tab')
      await page.keyboard.press('Enter')
      await expect(page.getByText('Set aside 2 damaged changes.')).toBeVisible()
      await expect(page.getByText('Could not update the activity list.')).toBeHidden()
      await expect(grid).toContainText('Claude Desktop')
    })

  test('damaged: Esc in the confirm sends nothing', async ({ page }) => {
    await openActivity(page, 'count=3&trail=damaged')
    await expect(page.getByRole('button', { name: 'Set aside damaged records…' })).toBeVisible()
    await page.getByRole('heading', { name: 'Activity' }).focus()
    await tabTo(page, 'Set aside damaged records…')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('alertdialog')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('alertdialog')).toBeHidden()
    const sent = await page.evaluate(
      () =>
        (window as unknown as { __activityServer: { reads: { path: string }[] } }).__activityServer.reads.filter(
          (r) => r.path === 'changes.set_aside_damaged',
        ).length,
    )
    expect(sent).toBe(0)
    await expect(page.getByRole('button', { name: 'Set aside damaged records…' })).toBeFocused()
  })

  test('unreadable: the registry’s words with Try again (Copy diagnostics is the app’s port, not the gallery’s)', async ({
    page,
  }) => {
    await openActivity(page, 'count=3&trail=unreadable')
    await expect(page.getByText('Finzytrack could not read its activity list.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
    await page.getByRole('heading', { name: 'Activity' }).focus()
    await tabTo(page, 'Try again')
    await checkA11y(page)
  })
})

for (const width of [400, 360])
  test.describe(`at ${String(width)} px (board 3)`, () => {
    test.use({ viewport: { width, height: 760 } })

    test('[BL-0441] the Who button shows a long claimed name whole, its "(an agent)" seen', async ({ page }) => {
      const name = `AI Assistant ${'x'.repeat(60)}`
      await openActivity(page, `count=12&agent=${encodeURIComponent(name)}&client=${encodeURIComponent(name)}`)
      const who = page.getByRole('button', { name: `Who: ${name} (an agent)` })
      await expect(who).toBeVisible()
      await expect(who.getByText('(an agent)', { exact: false })).toBeVisible()
      const box = await who.evaluate((b) => {
        const words = b.querySelector('span:nth-of-type(2)')
        const r = b.getBoundingClientRect()
        return {
          right: r.right <= document.documentElement.clientWidth + 0.5,
          clipped: words === null || words.scrollWidth > words.clientWidth + 0.5,
        }
      })
      expect(box).toEqual({ right: true, clipped: false })
      expect(await fits(page)).toEqual({ page: true, region: true, past: [] })
    })

    test('cards with their checkbox, one pill each; nothing passes the right edge', async ({ page }) => {
      await openActivity(page, 'count=12')
      const cards = page.locator('td.ft-card')
      await expect(cards.first()).toBeVisible()
      await expect(page.locator('thead')).toHaveCount(0)
      await expect(cards.first().locator('.ft-cell-select')).toBeVisible()
      await expect(cards.first().locator('.ft-card-meta')).toContainText('Claude Desktop')
      await expect(cards.first().getByText('Liabilities:Card')).toBeVisible()
      // the card shows the first pill and counts the rest
      await expect(cards.first().getByText('Expenses:Food:Groceries')).toBeHidden()
      await expect(cards.first().getByText('+4 more')).toBeVisible()
      expect(await fits(page)).toEqual({ page: true, region: true, past: [] })
      await settled(page)
      await checkA11y(page)
    })
  })
