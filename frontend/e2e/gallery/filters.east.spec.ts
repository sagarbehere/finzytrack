// [INV-07] [CAP-UI-DATE-PRESETS] The filter bar's "today" east of UTC (S0227 fix round 1, verifier V9), run only by the
// `gallery-kolkata` project (Asia/Kolkata): at 2026-12-04T20:00Z it is already 2026-12-05 01:30 there, while UTC still
// says 2026-12-04, so a preset taken from UTC would end a day early. Invented data only (INV-23).
import { expect, test } from '../harness/fixtures'
import { quietDevClient } from './devClient'

const WS = '0123456789abcdef'
const read = async (page: import('@playwright/test').Page): Promise<Record<string, unknown>> => {
  const text = (await page.locator('#last-read').textContent()) ?? 'none'
  return text === 'none' ? {} : (JSON.parse(text) as Record<string, unknown>)
}

test('the presets end on the zone’s today, not UTC’s', async ({ page }) => {
  await page.clock.setSystemTime(Date.parse('2026-12-04T20:00:00Z'))
  await quietDevClient(page)
  await page.goto(`/dev/gallery/filters/w/${WS}/transactions?blocks=300&delay=60&theme=light`)
  await expect(page.getByRole('heading', { name: 'Transactions', level: 1 })).toBeVisible()
  await expect(page.getByRole('textbox', { name: 'From', exact: true })).toHaveValue('2026-09-07')
  await expect(page.getByRole('textbox', { name: 'To', exact: true })).toHaveValue('2026-12-05')
  await expect.poll(() => read(page)).toMatchObject({ date_from: '2026-09-07', date_to: '2026-12-05' })
  await page.getByRole('button', { name: 'This month' }).focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('textbox', { name: 'From', exact: true })).toHaveValue('2026-12-01')
  await expect(page.getByRole('textbox', { name: 'To', exact: true })).toHaveValue('2026-12-05')
  await expect.poll(() => read(page)).toMatchObject({ date_from: '2026-12-01', date_to: '2026-12-05' })
})
