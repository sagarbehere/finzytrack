// [CAP-UI-MONEY-FORMAT] [L3-08] The number family in real Chromium and WebKit (S0222; A-transactions.md Part B, B.1.8),
// through the dev gallery's "Numbers" section: each browser's own `Intl.NumberFormat` groups INR by lakh and USD by
// thousands, a negative amount shows the real minus sign in red and a signed positive one `+` in green, in light and
// in dark. The harness runs axe on every page (the colours' contrast included). Nothing here is interactive.
import type { Locator, Page } from '@playwright/test'

import { expect, test } from '../harness/fixtures'
import { quietDevClient } from './devClient'

async function openGallery(page: Page, theme: 'light' | 'dark'): Promise<Locator> {
  // The dev server's client opens a WebSocket for hot reload; it is answered here, by a socket that reaches nothing
  // (the harness refuses every real WebSocket, INV-24), and the page is never reloaded.
  await quietDevClient(page)
  await page.goto(`/dev/gallery?theme=${theme}`)
  const section = page.locator('section[aria-labelledby="g-numbers"]')
  await section.scrollIntoViewIfNeeded()
  return section
}

const colour = (l: Locator) => l.evaluate((e) => getComputedStyle(e).color)

for (const theme of ['light', 'dark'] as const) {
  test(`groups by the currency, every amount in the text colour (${theme})`, async ({ page }) => {
    const section = await openGallery(page, theme)
    const lakh = section.getByText('12,34,56,789.50 INR', { exact: true })
    const thousands = section.getByText('12,345,678.50 USD', { exact: true })
    const negative = section.getByText('−1,450.00 EUR', { exact: true })
    const positive = section.getByText('+9,264.60 EUR', { exact: true })
    const zero = section.getByText('0.00 EUR', { exact: true })
    for (const shown of [lakh, thousands, negative, positive, zero]) await expect(shown).toBeVisible()
    const text = await section.evaluate((e) => getComputedStyle(e).color)
    // S1046 (A-transactions R2-D42, J-D8; conventions §2): no colour on an amount by itself, the sign in the text;
    // S0222's green and red by sign are gone
    for (const shown of [lakh, thousands, negative, positive, zero]) expect(await colour(shown)).toBe(text)
    await expect(section.getByText('1,25,000.5 NIFTYBEES', { exact: true })).toBeVisible()
    await expect(section.getByText('−3.25%', { exact: true })).toBeVisible()
  })
}
