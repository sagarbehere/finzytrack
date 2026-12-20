// [INV-33] [INV-16] [EP-31] [CAP-ACT-PAGE] The Activity page in real Chromium and WebKit over the invented Activity
// server (S0252; `/dev/gallery/activity/w/<ws>/activity`, `app/gallery/activityServer.ts`; S-U2 boards 1, 3, 7, 8):
// the filled list (who, markers, review pills, an outside row whose files Enter shows), Who by the keyboard narrowing
// the list, ⌘F back to the bar, the set-aside line, the damaged card with its confirm (focus on Cancel, then Set aside
// by the keyboard: the server's count in a toast and the list back), `TRAIL_UNREADABLE`, and at 400 px the cards with
// their checkbox, one pill each, nothing past the right edge. axe in both themes (the harness also runs it at the end).
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled, shortcutKeys, tabTo } from '../keys'
import { quietDevClient } from './devClient'

const WS = '0123456789abcdef' // the gallery harness's invented workspace (HARNESS_WORKSPACE)

async function openActivity(page: Page, query = '', theme: 'light' | 'dark' = 'light'): Promise<void> {
  // the table's tests let the clock run (Vue's listener timestamps under a frozen clock; see table.spec.ts)
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await quietDevClient(page)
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

/** The region's `scrollTop` sampled over `frames` animation frames: the most it reached. The virtualizer measures the
 * drawn blocks in the frames after they are drawn, so one reading could come before a move. */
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

// S1023 (the S-U1/S-U2 UX red team's UX-1): a list whose rows measure taller than their estimate opens at its top, the
// newest change in view; before, the virtualizer read the short estimate as "the view is at the end" and followed
// every measured row down, so the list opened 500 px or more down. In both layouts (the table, the cards).
test.describe('[CAP-ACT-PAGE] the newest change is in view when the list opens (S1023)', () => {
  // the 400 px case is @regression-guard (S1023): the cards' estimate is not shorter than the region there, so it passed
  // on the base too
  for (const [width, height] of [
    [1400, 900],
    [400, 760],
  ] as const)
    test(`at ${String(width)} px: the region at its top, the newest row seen, after every row is measured`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height })
      await openActivity(page, 'count=12')
      const region = page.getByRole('region', { name: 'Changes' })
      const newest = page.getByRole('grid', { name: 'Changes' }).locator('tbody[id]').first()
      await expect(newest).toContainText('Add 3 transactions dated 2026-11-28 to 2026-11-30.')
      await settled(page)
      // the list is taller than its region (else nothing could scroll and the test would prove nothing)
      expect(await region.evaluate((e) => e.scrollHeight > e.clientHeight + 100)).toBe(true)
      expect(await mostScrolled(page, 30)).toBe(0)
      // the newest row's top is inside the region, below the header row
      const seen = await newest.evaluate((row) => {
        const r = row.getBoundingClientRect()
        const box = row.closest('[role="region"]')?.getBoundingClientRect()
        return box !== undefined && r.top >= box.top && r.top < box.bottom
      })
      expect(seen).toBe(true)
    })

  // @regression-guard (S1023): the keyboard path the fix must not break (it held on the base too)
  test('keyboard: ↓ to the last row brings it into view and the view stays there as rows measure', async ({ page }) => {
    await page.setViewportSize({ width: 1400, height: 900 })
    await openActivity(page, 'count=12')
    const grid = page.getByRole('grid', { name: 'Changes' })
    await expect(grid.locator('tbody[id]').first()).toContainText('Claude Desktop')
    await settled(page)
    // Tab from the heading to the table's one stop (its first row), as a keyboard user does
    await page.getByRole('heading', { name: 'Activity' }).focus()
    const inGrid = () => page.evaluate(() => document.activeElement?.closest('[role="grid"] tbody') != null)
    for (let i = 0; i < 20 && !(await inGrid()); i++) await page.keyboard.press('Tab')
    expect(await inGrid()).toBe(true)
    for (let i = 0; i < 20; i++) await page.keyboard.press('ArrowDown')
    const region = page.getByRole('region', { name: 'Changes' })
    const focusedSeen = () =>
      page.evaluate(() => {
        const row = document.activeElement?.closest('tbody')
        const box = row?.closest('[role="region"]')?.getBoundingClientRect()
        const r = row?.getBoundingClientRect()
        return r !== undefined && box !== undefined && r.top >= box.top && r.bottom <= box.bottom + 1 // WebKit lays the row out a fraction past
      })
    await expect.poll(focusedSeen).toBe(true)
    await settled(page)
    const at = await region.evaluate((e) => e.scrollTop)
    expect(at).toBeGreaterThan(0)
    expect(await mostScrolled(page, 20)).toBe(at)
    expect(await focusedSeen()).toBe(true)
  })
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

  test('keyboard only: Tab to the table, ↓ to the outside row, Enter shows its files; ⌘F back to the bar', async ({
    page,
  }) => {
    await openActivity(page, 'count=12')
    // the rows are drawn (the table's one Tab stop is a row)
    await expect(page.getByRole('grid', { name: 'Changes' })).toContainText('Claude Desktop')
    await page.getByRole('heading', { name: 'Activity' }).focus()
    const stops: string[] = []
    for (let i = 0; i < 20; i++) {
      await page.keyboard.press('Tab')
      const at = await page.evaluate(() => {
        const el = document.activeElement
        // a text box by its label (S0314: the period's From and To)
        const label = el instanceof HTMLInputElement ? (el.labels?.[0]?.textContent.trim() ?? null) : null
        return el?.closest('[role="grid"] tbody')
          ? 'grid'
          : (el?.getAttribute('aria-label') ?? label ?? el?.textContent.trim() ?? '')
      })
      stops.push(at)
      if (at === 'grid') break
    }
    // the bar's controls in order, then the table (one stop)
    expect(stops.slice(0, 8)).toEqual([
      'All time',
      'Year to date',
      'This month',
      'More periods',
      'From',
      'Choose a date for From',
      'To',
      'Choose a date for To',
    ])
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
    // S1027: ⌘F, the retired `/`'s place (JA-24)
    await page.keyboard.press(`${(await shortcutKeys(page)).mod}+KeyF`)
    await expect(page.getByRole('button', { name: 'All time', exact: true })).toBeFocused()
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
      'Claude Desktop (agent)',
      'Budget Helper (agent)',
      'You (agent)',
    ])
    await expect(menu.getByRole('menuitemradio', { name: 'All' })).toBeFocused()
    for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowDown')
    await expect(menu.getByRole('menuitemradio', { name: 'Claude Desktop' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/client=Claude\+Desktop/)
    await expect(page.getByRole('button', { name: 'Who: Claude Desktop (agent)', exact: true })).toBeFocused()
    const grid = page.getByRole('grid', { name: 'Changes' })
    await expect(grid).not.toContainText('Outside change, no Undo')
    await expect(grid).not.toContainText('Not saved')
    await expect(page.getByText('Outside changes show only with no filter but the period.')).toBeVisible()
  })

  test('[BL-0444] the agent icon after every agent’s name, in the rows and the Who menu, never after You', async ({
    page,
  }) => {
    const q = ['Claude Desktop, saved by You', 'AI  Assistant'].map((n) => `agent=${encodeURIComponent(n)}`).join('&')
    await openActivity(page, `count=12&${q}`)
    const grid = page.getByRole('grid', { name: 'Changes' })
    await expect(grid).toContainText('Claude Desktop, saved by You (agent)')
    await expect(grid).toContainText('AI Assistant (agent), saved by You')
    // the icon is drawn, seen, and right after the name it marks; the screen reader hears "(agent)" there
    const marks = grid.locator('svg[data-agent-mark]')
    await expect(marks.first()).toBeVisible()
    // each Who with its mark drawn as "[agent]": the icon, then the screen-reader words " (agent)" at once after it
    const whos = await marks.evaluateAll((all) =>
      [...new Set(all.map((m) => m.parentElement))].map((span) => {
        if (span === null) return ''
        const copy = span.cloneNode(true) as Element
        for (const m of copy.querySelectorAll('svg[data-agent-mark]')) {
          const words = m.nextElementSibling
          if (words?.classList.contains('sr-only') !== true || words.textContent !== ' (agent)') return 'no words'
          words.remove()
          m.replaceWith('[agent]')
        }
        return copy.textContent
      }),
    )
    expect(new Set(whos)).toEqual(
      new Set(['Claude Desktop, saved by You[agent]', 'AI  Assistant[agent], saved by You']),
    )
    await page.getByRole('heading', { name: 'Activity' }).focus()
    await tabTo(page, 'Who: All')
    await page.keyboard.press('Enter')
    const menu = page.getByRole('menu', { name: 'Who' })
    await expect(menu.getByRole('menuitemradio')).toHaveText([
      'All',
      'You',
      'AI Assistant',
      'Claude Desktop, saved by You (agent)',
      'AI  Assistant (agent)',
    ])
    await expect(menu.locator('svg[data-agent-mark]')).toHaveCount(2)
    await expect(
      menu.getByRole('menuitemradio', { name: 'You', exact: true }).locator('svg[data-agent-mark]'),
    ).toHaveCount(0)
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
              // the second page is drawn: more than one page's changes shown (S0310: the footer counts changes)
              const shown = /Showing (\d+) of/.exec(document.body.textContent)
              if (shown !== null && Number(shown[1]) > 100) {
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

    test('[BL-0444] the Who button shows a long claimed name whole, its agent icon seen', async ({ page }) => {
      const name = `AI Assistant ${'x'.repeat(60)}`
      await openActivity(page, `count=12&agent=${encodeURIComponent(name)}&client=${encodeURIComponent(name)}`)
      const who = page.getByRole('button', { name: `Who: ${name} (agent)`, exact: true })
      await expect(who).toBeVisible()
      await expect(who.locator('svg[data-agent-mark]')).toBeVisible()
      expect(
        await who.locator('svg[data-agent-mark]').evaluate((m) => {
          const r = m.getBoundingClientRect()
          return r.right <= document.documentElement.clientWidth + 0.5 && r.width > 0
        }),
      ).toBe(true)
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

// S0257 (U2-7): Looks right, ⌥J (⌥N until S0294), Mark all reviewed and the band, by the keyboard alone (INV-33), in
// Chromium and WebKit
test.describe('[CAP-ACT-REVIEWED] marks and the band (board 1)', () => {
  test.use({ viewport: { width: 1400, height: 900 } })
  const activeRow = (page: Page) =>
    page.evaluate(() => document.activeElement?.closest('tbody')?.id.replace(/^.*-b-/, '') ?? '')
  const row = (page: Page, id: string) => page.locator(`tbody[id$="-b-${id}"]`)
  /** Tab from the heading until focus is in the table (its one stop). */
  async function tabToGrid(page: Page): Promise<void> {
    await page.getByRole('heading', { name: 'Activity' }).focus()
    for (let i = 0; i < 20; i++) {
      await page.keyboard.press('Tab')
      if (await page.evaluate(() => document.activeElement?.closest('[role="grid"] tbody') != null)) return
    }
    throw new Error('Tab did not reach the table')
  }

  test('keyboard only: ⌥J to the next change not reviewed, ⌥R marks it; the pill goes, focus stays', async ({
    page,
  }) => {
    await openActivity(page, 'count=12')
    await expect(row(page, 'c4')).toContainText('Review mark unreadable')
    await tabToGrid(page)
    await expect.poll(() => activeRow(page)).toBe('c0')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('Alt+KeyJ')
    await expect.poll(() => activeRow(page)).toBe('c4')
    await page.keyboard.press('Alt+KeyR')
    await expect(row(page, 'c4')).not.toContainText('Review mark unreadable')
    expect(await activeRow(page)).toBe('c4')
    await expect(page.getByText('Marked as reviewed.')).toBeAttached()
  })

  // S0294 (BL-0507; conventions §5, JA-3): "next needing you" is ⌥J on every page; ⌥N is "New …", which Activity
  // has not
  test('⌥N moves nothing; the `?` list names ⌥J for the next change not reviewed', async ({ page }) => {
    await openActivity(page, 'count=12')
    const apple = (await shortcutKeys(page)).mod === 'Meta'
    await expect(row(page, 'c4')).toContainText('Review mark unreadable')
    await tabToGrid(page)
    await expect.poll(() => activeRow(page)).toBe('c0')
    await page.keyboard.press('ArrowDown')
    await expect.poll(() => activeRow(page)).toBe('c1')
    await page.keyboard.press('Alt+KeyN')
    await page.waitForTimeout(200)
    expect(await activeRow(page)).toBe('c1')
    await page.keyboard.press('Shift+?')
    const dialog = page.getByRole('dialog', { name: 'Keyboard shortcuts' })
    await expect(dialog).toBeVisible()
    const group = dialog.getByRole('region', { name: 'This table' })
    const nextRow = group.locator('dl > div').filter({ hasText: 'Next change not reviewed' })
    await expect(nextRow).toContainText(apple ? '⌥J' : 'Alt+J')
    await expect(group).not.toContainText(apple ? '⌥N' : 'Alt+N')
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
  })

  for (const theme of ['light', 'dark'] as const)
    test(`Mark all reviewed (N) by Tab and Enter, ${theme}: the server’s counts in the toast`, async ({ page }) => {
      await openActivity(page, 'count=12&reviewed=false&flaggedEvery=2', theme)
      await expect(page.getByRole('grid', { name: 'Changes' })).toContainText('Claude Desktop')
      await page.getByRole('heading', { name: 'Activity' }).focus()
      // S1027 (UX-11): the button counts what it marks and says how many it leaves (once its count read answers)
      await expect(page.getByRole('button', { name: 'Mark 3 reviewed (2 need a look)' })).toBeVisible()
      await tabTo(page, 'Mark 3 reviewed (2 need a look)')
      await settled(page)
      await checkA11y(page)
      await page.keyboard.press('Enter')
      await expect(page.getByText('Marked 3 changes as reviewed.')).toBeVisible()
      await expect(page.getByText('2 that broke a reconciled balance were left: review each one.')).toBeVisible()
      // only the two that need a look are left: nothing for the button to mark
      await expect(page.getByRole('button', { name: /^Mark / })).toHaveCount(0)
    })

  // fix round 1 (verifier F2): focus is never dropped to the page while Mark all runs or after it
  const focusedText = (page: Page) =>
    page.evaluate(() => {
      const e = document.activeElement
      return e === null ? '' : `${e.tagName}:${e.textContent.trim()}`
    })
  test('focus stays on Mark all while it runs; it goes to the heading when nothing is left to mark', async ({
    page,
  }) => {
    await openActivity(page, 'count=12&reviewed=false&flaggedEvery=2&delay=200')
    await expect(page.getByRole('grid', { name: 'Changes' })).toContainText('Claude Desktop')
    await expect(page.getByRole('button', { name: 'Mark 3 reviewed (2 need a look)' })).toBeVisible()
    await page.getByRole('heading', { name: 'Activity' }).focus()
    await tabTo(page, 'Mark 3 reviewed (2 need a look)')
    await page.keyboard.press('Enter')
    expect(await focusedText(page)).toContain('BUTTON:Mark 3 reviewed')
    await expect(page.getByText('Marked 3 changes as reviewed.')).toBeVisible()
    // S1027 (UX-11): nothing left to mark, so the button leaves and focus goes to the page's heading
    await expect(page.getByRole('heading', { level: 1, name: 'Activity' })).toBeFocused()
  })

  // fix round 3 (verifier R3 F2, repro V3-N): on a "Not reviewed" list ⌥R keeps the row and focus, so ⌥J then visits
  // every change in turn, none skipped
  test('on "Not reviewed", a ⌥R ⌥J run visits every change in order', async ({ page }) => {
    await openActivity(page, 'count=40&reviewed=false&flaggedEvery=2')
    await expect(page.getByRole('grid', { name: 'Changes' })).toContainText('Claude Desktop')
    const order = await page.evaluate(() =>
      [...document.querySelectorAll('tbody[id*="-b-"]')].map((t) => t.id.replace(/^.*-b-/, '')).slice(0, 4),
    )
    await tabToGrid(page)
    await expect.poll(() => activeRow(page)).toBe(order[0])
    for (let i = 0; i < 3; i++) {
      await page.keyboard.press('Alt+KeyR')
      // the mark answered (a press while one runs sends nothing: "Still marking.")
      await expect
        .poll(() =>
          page.evaluate(() =>
            (window as unknown as { __activityServer: { marked(): string[] } }).__activityServer.marked(),
          ),
        )
        .toContain(order[i])
      await expect(row(page, order[i] ?? '')).not.toContainText('Not reviewed')
      // any list read the mark started has answered (the gallery's reads take 60 ms): the marked change is still
      // listed and still has focus (verifier R4-F2: before fix round 3 the list was read again and the row left)
      await page.waitForTimeout(300)
      await expect(row(page, order[i] ?? '')).toBeAttached()
      expect(await activeRow(page)).toBe(order[i])
      await page.keyboard.press('Alt+KeyJ')
      await expect.poll(() => activeRow(page)).toBe(order[i + 1])
    }
  })

  test('the list emptied by Mark all: focus on the page’s heading', async ({ page }) => {
    await openActivity(page, 'count=12&reviewed=false&flaggedEvery=1000&kind=assistant&delay=200')
    const button = page.getByRole('button', { name: /^Mark all reviewed/ })
    // S1029: the button shows before the count of what it marks is read ("Mark all reviewed", no number; UX-11), and
    // its words change when that read answers; Tab looks for the words it has then (read earlier, the words changed
    // during the Tab presses on CI's slower WebKit and Tab never found them)
    await expect(button).toHaveText('Mark all reviewed (2)')
    await page.getByRole('heading', { name: 'Activity' }).focus()
    await tabTo(page, 'Mark all reviewed (2)')
    await page.keyboard.press('Enter')
    await expect(page.getByText('Marked 2 changes as reviewed.')).toBeVisible()
    await expect(button).toHaveCount(0)
    await expect(page.getByRole('heading', { level: 1, name: 'Activity' })).toBeFocused()
  })

  for (const theme of ['light', 'dark'] as const)
    test(`the band, ${theme}: its line, Review by Tab, no Dismiss; Review opens the change; gone after ⌥R there`, async ({
      page,
    }) => {
      await openActivity(page, 'count=3', theme)
      const band = page.getByRole('status').filter({ hasText: 'An AI’s change broke a reconciled balance.' })
      await expect(band).toContainText(
        'Liabilities:Card at the end of 2026-11-30: after this change your ledger would need +100.35 EUR to agree.',
      )
      await expect(band.getByRole('button')).toHaveText(['Review'])
      await settled(page)
      await checkA11y(page)
      await page.evaluate(() => {
        ;(document.activeElement as HTMLElement | null)?.blur()
      })
      await tabTo(page, 'Review')
      await page.keyboard.press('Enter')
      // S0263 (BL-0448): one change: Review opens its page, focus on its title
      await expect(page).toHaveURL(new RegExp(`/w/${WS}/activity/c0$`))
      await expect(page.getByRole('heading', { level: 1 })).toBeFocused()
      await page.keyboard.press('Alt+KeyR')
      await expect(band).toHaveCount(0)
    })
})

// S1027 (the UX red team's UX-9): nothing overlaps on the list at 1400 px. Must not pass: a When cell whose date and
// time are cut or run into Who; the outside row's words printed over When; text of a scrolled row seen beside the header.
test.describe('[CAP-ACT-PAGE] the columns do not collide (S1027, UX-9)', () => {
  test.use({ viewport: { width: 1400, height: 900 } })
  test('When fits its text; the outside row’s words stay in Status; the header spans the region', async ({ page }) => {
    await openActivity(page, 'count=12')
    const grid = page.getByRole('grid', { name: 'Changes' })
    await expect(grid).toContainText('Outside change, no Undo')
    await settled(page)
    const found = await page.evaluate(() => {
      const region = document.querySelector('[role="region"][aria-label="Changes"]')
      const table = region?.querySelector('table')
      if (!region || !table) return null
      const heads = [...table.querySelectorAll('thead th')].map((th) => th.textContent.trim())
      const col = (name: string) => heads.indexOf(name)
      const cut: string[] = []
      const over: string[] = []
      for (const row of table.querySelectorAll('tbody tr')) {
        const cells = [...row.querySelectorAll('[role="gridcell"], [role="rowheader"]')]
        const when = cells[col('When')]
        const status = cells[col('Status')]
        // the date and time fit their cell (the text's own box inside the cell's)
        const text = when?.firstElementChild
        if (when && text && text.getBoundingClientRect().right > when.getBoundingClientRect().right + 0.5)
          cut.push(text.textContent)
        // nothing of Status reaches past its cell into When
        const content = status?.firstElementChild
        if (status && content && content.getBoundingClientRect().right > status.getBoundingClientRect().right + 0.5)
          over.push(content.textContent)
      }
      // a point on the header's line near the region's right edge belongs to the header
      const head = table.querySelector('thead')?.getBoundingClientRect()
      const box = region.getBoundingClientRect()
      const at = head ? document.elementFromPoint(box.right - 24, head.top + head.height / 2) : null
      return { cut, over, header: at?.closest('thead, [data-slot="ft-table-head"]') != null, heads }
    })
    expect(found?.heads).toContain('When')
    expect(found?.cut).toEqual([])
    expect(found?.over).toEqual([])
    expect(found?.header).toBe(true)
  })

  // S1029: a wider font (the Linux runner's, a person's own) must not push Status's words over When: the cell's
  // markers wrap inside it. Letter spacing stands in for a wider font on every runner. Must not pass: a marker kept on
  // one line ("Cannot tell whether undone" ran past its cell on CI's WebKit; here "Breaks balance" too).
  test('with a wider font the Status words still stay in their cell', async ({ page }) => {
    await openActivity(page, 'count=12&newer=1')
    const grid = page.getByRole('grid', { name: 'Changes' })
    await expect(grid).toContainText('Recorded by a newer Finzytrack')
    await page.addStyleTag({ content: '[role="grid"][aria-label="Changes"] tbody { letter-spacing: 0.08em }' })
    /** The drawn Status cells: their words, and the elements that reach past the cell's right edge. */
    const statusCells = () =>
      grid.evaluate((table) => {
        const heads = [...table.querySelectorAll('thead th')].map((th) => th.textContent.trim())
        const words: string[] = []
        const over: string[] = []
        for (const row of table.querySelectorAll('tbody tr')) {
          const status = row.querySelectorAll('[role="gridcell"], [role="rowheader"]')[heads.indexOf('Status')]
          if (!status) continue
          words.push(status.textContent)
          const right = status.getBoundingClientRect().right
          for (const el of status.querySelectorAll('*'))
            if (el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().right > right + 0.5)
              over.push(el.textContent)
        }
        return { words, over }
      })
    const region = page.getByRole('region', { name: 'Changes' })
    const seen: string[] = []
    // the whole list, half a view at a time (the rows are drawn only near the view; how many fit depends on the font:
    // on CI's Linux WebKit the middle rows were never drawn by a look at the top and the end only, S1029)
    for (let step = 0; step < 40; step++) {
      await settled(page)
      const { words, over } = await statusCells()
      expect(over).toEqual([])
      seen.push(...words)
      const atEnd = await region.evaluate((e) => {
        const end = e.scrollTop + e.clientHeight >= e.scrollHeight - 1
        e.scrollTop += e.clientHeight / 2
        return end
      })
      if (atEnd) break
    }
    for (const words of ['Breaks balance', 'Cannot tell whether undone', 'Recorded by a newer Finzytrack'])
      expect(
        seen.some((w) => w.includes(words)),
        words,
      ).toBe(true)
  })
})

// S1027 (the UX red team's UX-2; owner, 2026-12-19: "Neutral line"): when the band's read fails it says so, and Retry
// is reached by Tab (INV-33). Must not pass: the band left empty (a failed check read as "all clear").
test.describe('[CAP-NOTIFY-SERVER] the band when its read fails (S1027, UX-2)', () => {
  test('the neutral line with Retry; Retry by Tab and Enter; the alert is back', async ({ page }) => {
    await openActivity(page, 'count=3')
    const alert = page.getByRole('status').filter({ hasText: 'An AI’s change broke a reconciled balance.' })
    await expect(alert).toBeVisible()
    await page.evaluate(() => {
      const w = window as unknown as {
        __activityServer: { failReads(n: number): void; changeLedger(): void }
        __ledgerNews(): void
      }
      w.__activityServer.failReads(2)
      w.__activityServer.changeLedger()
      w.__ledgerNews()
    })
    const line = page.getByRole('status').filter({ hasText: 'Couldn’t check for AI changes that need a look.' })
    await expect(line).toBeVisible()
    await expect(alert).toHaveCount(0)
    await expect(line.getByRole('button')).toHaveText(['Retry'])
    await settled(page)
    await checkA11y(page)
    await page.evaluate(() => {
      ;(document.activeElement as HTMLElement | null)?.blur()
    })
    await tabTo(page, 'Retry')
    await page.keyboard.press('Enter')
    await expect(alert).toBeVisible()
    await expect(line).toHaveCount(0)
  })
})
