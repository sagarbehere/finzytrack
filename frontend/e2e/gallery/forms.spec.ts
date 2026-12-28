// [L9-05] [L9-06] [L9-07] [L9.M-6] [INV-33] [INV-18] Forms, tabs and tooltips in real Chromium and WebKit (S0200),
// through the dev gallery's Forms section (the gallery is a dev-server page, left out of the build; playwright.config.ts
// runs these projects against `vite` on its own port). What a unit test cannot see: the real Tab order, the accessible
// name and description a browser computes for a field (its label, its help and error), the arrow keys moving between
// tabs, and whether a tooltip is really drawn where a user sees it: not clipped by a card that clips or scrolls, nor
// by a dialog whose body scrolls (L9.M-6), and inside its landmark and its dialog (axe `region`; a modal dialog hides
// the rest of the page). axe runs on every page at the end (light here; the dark theme in its own test).
import type { Locator, Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled } from '../keys'
import { quietDevClient } from './devClient'

async function openGallery(page: Page, theme: 'light' | 'dark' = 'light'): Promise<Locator> {
  // The dev server's client opens a WebSocket for hot reload; answered here by a socket that reaches nothing (the
  // harness refuses every real WebSocket, INV-24), and the page is never reloaded.
  await quietDevClient(page)
  await page.goto(`/dev/gallery?theme=${theme}`)
  const section = page.locator('section[aria-labelledby="g-forms"]')
  await section.scrollIntoViewIfNeeded()
  return section
}

/** True when the element's box is inside the viewport and the page shows it at its four inner corners. */
async function fullyShown(el: Locator): Promise<boolean> {
  return el.evaluate((node) => {
    const r = node.getBoundingClientRect()
    if (r.width === 0 || r.height === 0) return false
    if (r.left < 0 || r.top < 0 || r.right > window.innerWidth || r.bottom > window.innerHeight) return false
    const inset = 2
    const corners: [number, number][] = [
      [r.left + inset, r.top + inset],
      [r.right - inset, r.top + inset],
      [r.left + inset, r.bottom - inset],
      [r.right - inset, r.bottom - inset],
    ]
    return corners.every(([x, y]) => {
      const hit = document.elementFromPoint(x, y)
      return hit !== null && (hit === node || node.contains(hit))
    })
  })
}

test.describe('[L9-06] [INV-33] the "Add price" form by keyboard', () => {
  test('a failed Save moves focus to the field in error, whose error is read with it', async ({ page }) => {
    const section = await openGallery(page)
    const panel = section.getByRole('tabpanel')
    const commodity = panel.getByRole('textbox', { name: 'Commodity', exact: true })
    await commodity.focus()
    // reading order: Commodity, Date, its calendar button, Price, Currency, Note, the server checkbox, Cancel, Add price
    for (const next of [
      panel.getByRole('textbox', { name: 'Date', exact: true }),
      panel.getByRole('button', { name: 'Choose a date for Date' }),
      panel.getByRole('textbox', { name: 'Price', exact: true }),
      panel.getByRole('textbox', { name: 'Currency', exact: true }),
      panel.getByRole('textbox', { name: 'Note (optional)', exact: true }),
      panel.getByRole('checkbox', { name: /Refuse on the server/ }),
      panel.getByRole('button', { name: 'Cancel' }),
      panel.getByRole('button', { name: 'Add price' }),
    ]) {
      await page.keyboard.press('Tab')
      await expect(next).toBeFocused()
    }
    // Enter in a one-line field saves (F9a); the date is after today, so focus lands on Date (F8a)
    await panel.getByRole('textbox', { name: 'Price', exact: true }).focus()
    await page.keyboard.press('Enter')
    const date = panel.getByRole('textbox', { name: 'Date', exact: true })
    await expect(date).toBeFocused()
    await expect(date).toHaveAttribute('aria-invalid', 'true')
    await expect(date).toHaveAccessibleDescription(
      'The day of the price. Not after today. A price cannot be dated after today.',
    )
    // fixing it clears the error at once (F2: live once shown)
    await date.fill('2026-11-30')
    await expect(date).not.toHaveAttribute('aria-invalid', 'true')
    await expect(date).toHaveAccessibleDescription('The day of the price. Not after today.')
  })

  test('an error shows when the user leaves a field with content, not while typing, and not for an empty one', async ({
    page,
  }) => {
    const section = await openGallery(page)
    const panel = section.getByRole('tabpanel')
    const date = panel.getByRole('textbox', { name: 'Date', exact: true })
    await date.fill('2026-12-09')
    await expect(panel.getByText('A price cannot be dated after today.')).toHaveCount(0)
    // the calendar button is part of the Date field (S1051): Tab to it does not leave the field yet
    await page.keyboard.press('Tab')
    await expect(panel.getByRole('button', { name: 'Choose a date for Date' })).toBeFocused()
    await expect(panel.getByText('A price cannot be dated after today.')).toHaveCount(0)
    await page.keyboard.press('Tab')
    await expect(panel.getByText('A price cannot be dated after today.')).toBeVisible()
    const price = panel.getByRole('textbox', { name: 'Price', exact: true })
    await price.fill('')
    await page.keyboard.press('Tab')
    await expect(panel.getByText('Enter a price.')).toHaveCount(0)
  })

  test("a server's answer on a field marks it, focuses it, and goes when the field is edited", async ({ page }) => {
    const section = await openGallery(page)
    const panel = section.getByRole('tabpanel')
    await panel.getByRole('textbox', { name: 'Date', exact: true }).fill('2026-11-30')
    await panel.getByRole('checkbox', { name: /Refuse on the server/ }).check()
    await panel.getByRole('button', { name: 'Add price' }).click()
    const price = panel.getByRole('textbox', { name: 'Price', exact: true })
    await expect(price).toBeFocused()
    await expect(price).toHaveAccessibleDescription(
      'The price of one unit, in the currency below. This price is far from the last one. Check the digits.',
    )
    await expect(page.locator('[data-sonner-toast]')).toHaveCount(0) // placed whole: no toast
    await price.press('End')
    await page.keyboard.type('1')
    await expect(price).toHaveAccessibleDescription('The price of one unit, in the currency below.')
  })

  test('the dialog opened from a holding: read-only Commodity is a Tab stop, disabled Currency is not; Esc asks first', async ({
    page,
  }) => {
    await openGallery(page)
    await page.getByRole('button', { name: 'Add price from a holding…' }).click()
    const dialog = page.getByRole('dialog', { name: 'Add price' })
    const commodity = dialog.getByRole('textbox', { name: 'Commodity', exact: true })
    await expect(commodity).toBeFocused() // the dialog opens on its first field
    await expect(commodity).toHaveAttribute('readonly', '')
    await page.keyboard.press('Tab')
    await expect(dialog.getByRole('textbox', { name: 'Date', exact: true })).toBeFocused()
    await page.keyboard.press('Tab') // the calendar button
    await page.keyboard.press('Tab') // Price
    await page.keyboard.press('Tab')
    // Currency is disabled ("Chosen by the commodity."), so Tab goes on to Note
    await expect(dialog.getByRole('textbox', { name: 'Note (optional)', exact: true })).toBeFocused()
    await expect(dialog.getByRole('textbox', { name: 'Currency', exact: true })).toBeDisabled()
    await page.keyboard.type('From the statement')
    await page.keyboard.press('Escape')
    await expect(page.getByRole('alertdialog', { name: 'Discard unsaved changes?' })).toBeVisible()
    await page.keyboard.press('Enter') // Cancel has focus: the form stays
    await expect(dialog).toBeVisible()
  })
})

// S1051 (BL-0360; A-transactions.md "Editing", board 3; visual-language §9 F4c, F5c): the real DateField and
// MoneyInput in the form, by keyboard only.
test.describe('[CAP-UI-PICKERS] [INV-33] [INV-06] DateField and MoneyInput in the "Add price" form', () => {
  test('Alt+↓ opens the calendar from the box; a pick returns to the box, Esc too', async ({ page }) => {
    const section = await openGallery(page)
    const panel = section.getByRole('tabpanel')
    const date = panel.getByRole('textbox', { name: 'Date', exact: true })
    await date.focus()
    await page.keyboard.press('Alt+ArrowDown')
    const calendar = page.getByRole('dialog')
    await expect(calendar).toContainText('December 2026')
    await page.keyboard.press('ArrowLeft')
    await page.keyboard.press('Enter')
    await expect(calendar).toHaveCount(0)
    await expect(date).toBeFocused()
    await expect(date).toHaveValue('2026-12-04')
    await page.keyboard.press('Alt+ArrowDown')
    await expect(calendar).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(calendar).toHaveCount(0)
    await expect(date).toBeFocused()
    await checkA11y(page)
  })

  test('a typed amount is grouped by its currency after leaving the box; the text is as typed while editing', async ({
    page,
  }) => {
    const section = await openGallery(page)
    const panel = section.getByRole('tabpanel')
    const price = panel.getByRole('textbox', { name: 'Price', exact: true })
    await expect(price).toHaveValue('1,234.50')
    await price.fill('1234567.5')
    await expect(price).toHaveValue('1234567.5')
    await page.keyboard.press('Tab')
    await expect(price).toHaveValue('1,234,567.5')
    const currency = panel.getByRole('textbox', { name: 'Currency', exact: true })
    await currency.fill('INR')
    await expect(price).toHaveValue('12,34,567.5')
  })

  test('must not pass: a comma that could be a decimal comma is refused and marked; Save focuses it', async ({
    page,
  }) => {
    const section = await openGallery(page)
    const panel = section.getByRole('tabpanel')
    await panel.getByRole('textbox', { name: 'Date', exact: true }).fill('2026-11-30')
    const price = panel.getByRole('textbox', { name: 'Price', exact: true })
    await price.fill('1,5')
    await page.keyboard.press('Tab')
    await expect(price).toHaveValue('1,5')
    await expect(price).toHaveAttribute('aria-invalid', 'true')
    await expect(price).toHaveAccessibleDescription(
      'The price of one unit, in the currency below. Write the amount with the digits 0-9 and a point for decimals, for example 1234.50.',
    )
    await panel.getByRole('button', { name: 'Add price' }).press('Enter')
    await expect(price).toBeFocused()
    await price.fill('1.5')
    await page.keyboard.press('Enter')
    await expect(section.getByText('Added (not really): ACME 1.5 USD on 2026-11-30.')).toBeVisible()
  })
})

// S1051 fix round 1 (verifier V1, V4).
test.describe('[CAP-UI-PICKERS] [INV-06] fix round 1: an undone edit and the open calendar', () => {
  test('must not pass (V1): after an edit undone before leaving, the box shows what the form saves', async ({
    page,
  }) => {
    const section = await openGallery(page)
    const panel = section.getByRole('tabpanel')
    const date = panel.getByRole('textbox', { name: 'Date', exact: true })
    await date.fill('2026-11-30')
    const price = panel.getByRole('textbox', { name: 'Price', exact: true })
    await price.fill('5')
    await page.keyboard.press('Tab')
    await price.focus()
    await page.keyboard.press('End')
    await page.keyboard.type('6')
    await page.keyboard.press('Backspace')
    await page.keyboard.press('Tab')
    await panel.getByRole('button', { name: 'Add price' }).click()
    await expect(section.getByText('Added (not really): ACME 5 USD on 2026-11-30.')).toBeVisible()
    // the form is filled again: the box shows its price, and a second save saves what the box shows
    await expect(price).toHaveValue('1,234.50')
    await date.fill('2026-11-29')
    await date.press('Enter')
    await expect(section.getByText('Added (not really): ACME 1234.50 USD on 2026-11-29.')).toBeVisible()
    await expect(price).toHaveValue('1,234.50')
  })

  test('the Date error waits while the field’s own calendar is open (V4)', async ({ page }) => {
    const section = await openGallery(page)
    const panel = section.getByRole('tabpanel')
    const date = panel.getByRole('textbox', { name: 'Date', exact: true })
    await date.fill('2026-12-09')
    await page.keyboard.press('Alt+ArrowDown')
    await expect(page.getByRole('dialog')).toBeVisible()
    await expect(panel.getByText('A price cannot be dated after today.')).toHaveCount(0)
    await page.keyboard.press('Escape')
    await expect(date).toBeFocused()
    await page.keyboard.press('Tab')
    await page.keyboard.press('Tab')
    await expect(panel.getByText('A price cannot be dated after today.')).toBeVisible()
  })
})

// S1051 fix round 2 (verifier M2): in WebKit (the macOS window's engine) a press on a button does not focus it; the
// calendar button keeps focus in the field, so the Date error does not flash. Runs in both engines.
test.describe('[CAP-UI-PICKERS] fix round 2: the calendar opened by its button', () => {
  test('must not pass (M2): pressing the calendar button does not leave the field; the error waits', async ({
    page,
  }) => {
    const section = await openGallery(page)
    const panel = section.getByRole('tabpanel')
    const date = panel.getByRole('textbox', { name: 'Date', exact: true })
    await date.fill('2026-12-09')
    await panel.getByRole('button', { name: 'Choose a date for Date' }).click()
    await expect(page.getByRole('dialog')).toBeVisible()
    await expect(panel.getByText('A price cannot be dated after today.')).toHaveCount(0)
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(panel.getByText('A price cannot be dated after today.')).toHaveCount(0)
    await panel.getByRole('textbox', { name: 'Price', exact: true }).focus()
    await expect(panel.getByText('A price cannot be dated after today.')).toBeVisible()
  })
})

test.describe('[L9-07] [INV-33] tabs by keyboard (F11a)', () => {
  test('the arrow keys, Home and End open tabs at once; Tab leaves the list for the panel', async ({ page }) => {
    const section = await openGallery(page)
    const prices = section.getByRole('tab', { name: 'Prices' })
    await prices.focus()
    await page.keyboard.press('ArrowRight')
    await expect(section.getByRole('tab', { name: 'Statement' })).toBeFocused()
    await expect(section.getByRole('tab', { name: 'Statement' })).toHaveAttribute('aria-selected', 'true')
    await expect(section.getByRole('tabpanel')).toContainText('No statement for ACME yet.')
    await page.keyboard.press('End')
    await expect(section.getByRole('tab', { name: 'Setup & metadata' })).toHaveAttribute('aria-selected', 'true')
    await page.keyboard.press('ArrowRight') // wraps to the first
    await expect(prices).toHaveAttribute('aria-selected', 'true')
    await page.keyboard.press('Tab')
    await expect(section.getByRole('tabpanel')).toBeFocused()
  })
})

test.describe('[L9.M-6] [L9-05] tooltips are not clipped, and stay in their landmark and dialog', () => {
  const tooltip = (page: Page) => page.locator('[data-slot="ft-tooltip"]')
  /** Opens the button's tooltip by pointing at it. Reka closes a tooltip on any scroll of the page around its
   * button, and moving focus can scroll the page, so the clipping checks point instead of tabbing (the tooltip on
   * keyboard focus is the top bar's flow, e2e/shell.spec.ts). */
  async function point(page: Page, button: Locator): Promise<void> {
    await button.scrollIntoViewIfNeeded()
    await button.hover()
    await expect(tooltip(page)).toBeVisible()
  }

  test('in a card that clips and is placed by a transform, and in a card that scrolls', async ({ page }) => {
    await openGallery(page)
    for (const [card, name] of [
      ['#g-clipping-card', 'Copy price'],
      ['#g-scrolling-card', 'Copy row'],
    ] as const) {
      const button = page.locator(card).getByRole('button', { name })
      await point(page, button)
      await settled(page)
      expect(await fullyShown(tooltip(page)), `${name} tooltip fully shown`).toBe(true)
      expect(await tooltip(page).evaluate((el) => el.closest('main') !== null)).toBe(true)
      await page.mouse.move(0, 0)
      await expect(tooltip(page)).toHaveCount(0)
    }
  })

  // Not a clipping case without the layer: the dialog's transform makes it the containing block, outside its body's
  // scroller, so a tooltip drawn in place there is not cut either. This case pins that the tooltip is shown and inside
  // the dialog; that it is drawn in the dialog's own layer (not sent back into `main`) is pinned by
  // tests/unit/components/iconButton.test.ts.
  test('in a dialog whose body scrolls', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 420 })
    await openGallery(page)
    await page.getByRole('button', { name: 'Price history…' }).click()
    const dialog = page.getByRole('dialog', { name: 'Price history' })
    await expect(dialog).toBeVisible()
    const body = dialog.locator('[data-slot="ft-dialog-body"]')
    expect(await body.evaluate((el) => el.scrollHeight > el.clientHeight)).toBe(true) // it really scrolls
    const button = dialog.getByRole('button', { name: 'Copy all prices' })
    await point(page, button)
    await settled(page)
    expect(await fullyShown(tooltip(page))).toBe(true)
    expect(await tooltip(page).evaluate((el) => el.closest('[role="dialog"]') !== null)).toBe(true)
    await checkA11y(page)
  })

  test('the gallery passes axe with a tooltip open, in the dark theme', async ({ page }) => {
    await openGallery(page, 'dark')
    const button = page.locator('#g-clipping-card').getByRole('button', { name: 'Copy price' })
    await point(page, button)
    await settled(page)
    await checkA11y(page)
  })
})
