// [CAP-ACT-PAGE] The Activity list's Status words stay inside their cell whatever the font's width (S1027's UX-9, S1029):
// letter spacing stands in for a wider font on every runner, and the whole list is walked, since rows are drawn only
// near the view. Apart from `activity.spec.ts` (S1029; owner, 2026-12-20: "B now") so it can wait for BL-1075 in WebKit
// on Linux while that file runs everywhere. Must not pass: a Status marker kept on one line (the base: "Breaks
// balance" and "Recorded by a newer Finzytrack" ran past the cell); a list without the three longest words.
import type { Page } from '@playwright/test'

import { fixmeOnLinuxWebkit } from '../fixme'
import { expect, test } from '../harness/fixtures'
import { settled } from '../keys'
import { quietDevClient } from './devClient'

const WS = '0123456789abcdef' // the gallery harness's invented workspace (HARNESS_WORKSPACE)

async function openActivity(page: Page, query: string): Promise<void> {
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await quietDevClient(page)
  await page.goto(`/dev/gallery/activity/w/${WS}/activity?${query}&theme=light`)
  await expect(page.getByRole('heading', { level: 1, name: 'Activity' })).toBeVisible()
}

test.describe('[CAP-ACT-PAGE] the Status words wrap in their cell (S1029, UX-9)', () => {
  test.use({ viewport: { width: 1400, height: 900 } })

  // S1029: a wider font (the Linux runner's, a person's own) must not push Status's words over When: the cell's
  // markers wrap inside it. Letter spacing stands in for a wider font on every runner. Must not pass: a marker kept on
  // one line ("Cannot tell whether undone" ran past its cell on CI's WebKit; here "Breaks balance" too).
  test('with a wider font the Status words still stay in their cell', async ({ page, browserName }) => {
    fixmeOnLinuxWebkit(
      {
        id: 'BL-1075',
        due: 'Platform',
        until: '2026-12-27',
        reason: 'on the Linux runner the walk never sees "Cannot tell whether undone"; the trace slice finds why',
      },
      browserName,
    )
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
