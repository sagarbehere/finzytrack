// [L9-13] [L9.M-2] [L8.M-15] [INV-33] [INV-18] Toasts in real Chromium and WebKit (S0198), through the dev gallery's
// Toasts section (the gallery is a dev-server page, left out of the build, so these projects run against `vite` on
// its own port; playwright.config.ts). What a unit test cannot see: an open modal dialog sets `pointer-events: none`
// on the body and hides the rest of the page from assistive technology; a toast raised then must still be announced
// (inside the live region, not hidden) and take a real pointer click, without closing the dialog (D6i). Keyboard only:
// ⌥T / Alt+T reaches the newest toast, Tab its action, Enter presses it, focus goes back to where it was; Esc too.
import type { Locator, Page } from '@playwright/test'

import { expect, test } from '../harness/fixtures'
// Longer than TOAST_DURATION_MS (5 s; src/components/app/useToasts.ts, which imports a .vue file the spec runner
// cannot load); the test stays right if that constant is lowered.
const PAST_THE_DURATION_MS = 6500
import { settled } from '../keys'
import { quietDevClient } from './devClient'

async function openGallery(page: Page, theme: 'light' | 'dark' = 'light'): Promise<Locator> {
  // The dev server's client opens a WebSocket for hot reload; it is answered here, by a socket that reaches nothing
  // (the harness refuses every real WebSocket, INV-24), and the page is never reloaded.
  await quietDevClient(page)
  await page.goto(`/dev/gallery?theme=${theme}`)
  const section = page.locator('section[aria-labelledby="g-toasts"]')
  await section.scrollIntoViewIfNeeded()
  return section
}

const toasts = (page: Page) => page.locator('[data-sonner-toast]')
const liveRegion = (page: Page) => page.locator('section[aria-live="polite"]')

test.describe('[L9-13] [L9.M-2] a toast over an open dialog', () => {
  test('is announced and clickable, and the dialog stays open', async ({ page }) => {
    await openGallery(page)
    await page.getByRole('button', { name: 'Over a dialog…' }).click()
    const dialog = page.getByRole('dialog', { name: 'Edit budget' })
    await expect(dialog).toBeVisible()
    // the gallery raises the toast while the dialog is open (a save that failed)
    await expect(toasts(page)).toHaveCount(1)
    await expect(liveRegion(page)).toContainText('Could not save the budget')
    // not hidden from assistive technology by the dialog
    expect(await liveRegion(page).evaluate((el) => el.closest('[aria-hidden="true"], [inert]') === null)).toBe(true)
    // a real pointer click: the body has pointer-events none while the dialog is open
    await toasts(page).getByRole('button', { name: 'Try again' }).click()
    // the page's status line is hidden from assistive technology while the dialog is open, so it is found by its text
    await expect(page.getByText('Tried again (not really).')).toBeVisible()
    await expect(dialog).toBeVisible()
    await expect(page.getByRole('alertdialog')).toHaveCount(0)
    await expect(toasts(page)).toHaveCount(0)
  })

  test('its Dismiss closes only the toast', async ({ page }) => {
    await openGallery(page)
    await page.getByRole('button', { name: 'Over a dialog…' }).click()
    const dialog = page.getByRole('dialog', { name: 'Edit budget' })
    await expect(toasts(page)).toHaveCount(1)
    await toasts(page).getByRole('button', { name: 'Dismiss' }).click()
    await expect(toasts(page)).toHaveCount(0)
    await expect(dialog).toBeVisible()
    await expect(page.getByRole('alertdialog')).toHaveCount(0)
  })
})

test.describe('[L8.M-15] repeats and stacks', () => {
  test('a repeat shows one toast with its count; five at once offer "Dismiss all (5)"', async ({ page }) => {
    const section = await openGallery(page)
    for (let i = 0; i < 3; i += 1) await section.getByRole('button', { name: 'Repeat' }).click()
    await expect(toasts(page)).toHaveCount(1)
    await expect(toasts(page)).toContainText('×3')
    await expect(liveRegion(page)).toContainText('3 times')
    await toasts(page).getByRole('button', { name: 'Dismiss' }).click() // the toast's, not the notice band's (S0202)
    await section.getByRole('button', { name: 'Five at once' }).click()
    await expect(toasts(page)).toHaveCount(5)
    await page.getByRole('button', { name: 'Dismiss all (5)' }).click()
    await expect(toasts(page)).toHaveCount(0)
  })
})

// S0270 (verifier round 1, F1): a toast raised just as another's item leaves the page. vue-sonner's leaving item
// dismisses its id once more as it unmounts, and that dismiss lands two animation frames later; the store frees the
// id only after those frames. The unit test pins the order in happy-dom; this pins it in each real browser's frames.
// Raised 0, 1 or 2 frames after the item leaves, or 0 or 20 ms after (a task, not a frame): the second toast stays.
test.describe('[L8.M-15] a toast raised as another leaves the page', () => {
  for (const when of ['0 frames', '1 frame', '2 frames', '0 ms', '20 ms']) {
    test(`a toast raised ${when} after an item leaves stays`, async ({ page }) => {
      await openGallery(page)
      const out = await page.evaluate(async (when) => {
        // the gallery's own store (the dev server serves the module once, so this is the instance its host draws)
        const url = '/src/components/app/useToasts.ts'
        const m = (await import(/* @vite-ignore */ url)) as typeof import('../../src/components/app/useToasts')
        const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))
        m.showToast({ tone: 'error', title: 'First' })
        for (let i = 0; i < 100 && document.querySelectorAll('[data-sonner-toast]').length === 0; i += 1)
          await sleep(10)
        const after = (n: number, run: () => void): void => {
          if (n === 0) run()
          else
            requestAnimationFrame(() => {
              after(n - 1, run)
            })
        }
        const state = { raised: false } // set by the observer's callback
        const raise = () => {
          if (state.raised) return
          state.raised = true
          m.showToast({ tone: 'error', title: 'Second' })
        }
        const [count, unit] = when.split(' ')
        const watcher = new MutationObserver((records) => {
          for (const r of records)
            for (const node of r.removedNodes)
              if (node instanceof HTMLElement && node.dataset['testid'] !== undefined) {
                if (unit === 'ms') setTimeout(raise, Number(count))
                else after(Number(count), raise)
              }
        })
        watcher.observe(document.body, { childList: true, subtree: true })
        m.dismissAllToasts()
        for (let i = 0; i < 200 && !state.raised; i += 1) await sleep(10)
        watcher.disconnect()
        // an errant late dismiss lands within frames and then the item's closing animation: by now it would have
        await sleep(1000)
        return {
          raised: state.raised,
          store: m.toastEntries.value.map((t) => t.title),
          drawn: [...document.querySelectorAll('[data-sonner-toast]')].map((e) => e.textContent),
        }
      }, when)
      expect(out.raised).toBe(true)
      expect(out.store).toEqual(['Second'])
      expect(out.drawn).toEqual([expect.stringContaining('Second')])
    })
  }
})

test.describe('[INV-33] keyboard only', () => {
  test('⌥T / Alt+T reaches the newest toast, Tab its action, Enter presses it, focus goes back', async ({ page }) => {
    const section = await openGallery(page)
    const trigger = section.getByRole('button', { name: 'With an action' })
    await trigger.focus()
    await page.keyboard.press('Enter')
    await expect(toasts(page)).toHaveCount(1)
    await expect(trigger).toBeFocused() // a toast never takes focus by itself
    await page.keyboard.press('Alt+KeyT')
    await expect(toasts(page).first()).toBeFocused()
    // the app's focus ring on the toast (vue-sonner's own is a faint shadow; theme.css)
    await expect(toasts(page).first()).toHaveCSS('outline-style', 'solid')
    await expect(toasts(page).first()).toHaveCSS('outline-width', '3px')
    await page.keyboard.press('Tab')
    await expect(toasts(page).getByRole('button', { name: 'Try again' })).toBeFocused() // the toast's (the states' specimens have their own, S0203)
    await page.keyboard.press('Enter')
    await expect(toasts(page)).toHaveCount(0)
    await expect(trigger).toBeFocused()
  })

  test('after a mouse click, ⌥T / Alt+T still shows the focus ring on the toast', async ({ page }) => {
    const section = await openGallery(page)
    await section.getByRole('button', { name: 'Error' }).click() // browsers do not count a modifier chord as keyboard use
    await expect(toasts(page)).toHaveCount(1)
    await page.keyboard.press('Alt+KeyT')
    await expect(toasts(page).first()).toBeFocused()
    await expect(toasts(page).first()).toHaveCSS('outline-style', 'solid')
    await settled(page)
  })

  test('a timed toast reached with the key stays while focus is in it (D4b; S0198 verifier V1)', async ({ page }) => {
    const section = await openGallery(page)
    const trigger = section.getByRole('button', { name: 'Info' })
    await trigger.focus()
    await page.keyboard.press('Enter')
    await expect(toasts(page)).toHaveCount(1)
    await page.keyboard.press('Alt+KeyT')
    await expect(toasts(page).first()).toBeFocused()
    await page.mouse.move(0, 0) // the pointer away from the toasts: only focus holds it
    await page.waitForTimeout(PAST_THE_DURATION_MS) // past the time an info toast stays
    await expect(toasts(page)).toHaveCount(1)
    await page.keyboard.press('Escape')
    await expect(trigger).toBeFocused()
    await expect(toasts(page)).toHaveCount(0, { timeout: PAST_THE_DURATION_MS + 2000 }) // then it runs its time
  })

  // S0198 verifier round 2, F1: WebKit fires no focusout when a focused toast is removed; the hold on the timers must
  // still end, or every later timed toast stays for good.
  test('click a toast, then its Dismiss: a later timed toast still closes', async ({ page }) => {
    const section = await openGallery(page)
    await section.getByRole('button', { name: 'Error' }).click()
    const error = toasts(page).filter({ hasText: 'The ledger engine stopped' })
    await expect(error).toHaveCount(1)
    await error.getByText('Open Finzytrack again.').click() // WebKit focuses the toast item
    await error.getByRole('button', { name: 'Dismiss' }).click()
    await expect(error).toHaveCount(0)
    await section.getByRole('button', { name: 'Info' }).click()
    await page.mouse.move(0, 0)
    await expect(toasts(page)).toHaveCount(1)
    await expect(toasts(page)).toHaveCount(0, { timeout: PAST_THE_DURATION_MS + 2000 })
  })

  test('Tab into a toast, Enter on its Dismiss: a later timed toast still closes', async ({ page }) => {
    const section = await openGallery(page)
    const trigger = section.getByRole('button', { name: 'Error' })
    await trigger.focus()
    await page.keyboard.press('Enter')
    await expect(toasts(page)).toHaveCount(1)
    await toasts(page).first().getByRole('button', { name: 'Dismiss' }).focus() // as Tab reaches it: no key, no way back
    await page.keyboard.press('Enter')
    await expect(toasts(page)).toHaveCount(0)
    await section.getByRole('button', { name: 'Success' }).click()
    await page.mouse.move(0, 0)
    await expect(toasts(page)).toHaveCount(1)
    await expect(toasts(page)).toHaveCount(0, { timeout: PAST_THE_DURATION_MS + 2000 })
  })

  // S0198 verifier round 3, R3-F1: a focused toast closed by no press inside the toasts (pushed out by the stack
  // limit) gives focus back to where the key came from.
  test('a focused toast pushed out by the stack limit gives focus back', async ({ page }) => {
    const section = await openGallery(page)
    const trigger = section.getByRole('button', { name: 'With an action' })
    await trigger.focus()
    await page.keyboard.press('Enter')
    await page.keyboard.press('Alt+KeyT')
    await expect(toasts(page).first()).toBeFocused()
    // five more toasts, raised without moving focus (as a background error would): the focused one is the oldest
    await page.evaluate(() => {
      const five = [...document.querySelectorAll<HTMLElement>('section[aria-labelledby="g-toasts"] button')].find(
        (b) => b.textContent.trim() === 'Five at once',
      )
      five?.click()
    })
    await expect(toasts(page).filter({ hasText: 'Try again' })).toHaveCount(0)
    await expect(trigger).toBeFocused()
    await settled(page)
  })

  // R3-F2: once focus has left the toasts by Tab or a click, nothing sends it back to where the key came from.
  test('after leaving the toasts by Shift+Tab and a click on the page, a toast change moves no focus', async ({
    page,
  }) => {
    const section = await openGallery(page)
    const trigger = section.getByRole('button', { name: 'Error' })
    await trigger.focus()
    await page.keyboard.press('Enter')
    await page.keyboard.press('Alt+KeyT')
    await expect(toasts(page).first()).toBeFocused()
    await page.keyboard.press('Shift+Tab') // out of the toasts, to the element before them
    await expect(trigger).not.toBeFocused()
    await page.mouse.click(400, 5) // a click on no control
    await page.evaluate(() => {
      const info = [...document.querySelectorAll<HTMLElement>('section[aria-labelledby="g-toasts"] button')].find(
        (b) => b.textContent.trim() === 'Info',
      )
      info?.click() // a toast added: the host reads the page again
    })
    await expect(toasts(page)).toHaveCount(2)
    await page.waitForTimeout(500) // any wrong return of focus would have happened by now
    await expect(trigger).not.toBeFocused()
    await settled(page)
  })

  test('Esc leaves the toasts and gives focus back', async ({ page }) => {
    const section = await openGallery(page)
    const trigger = section.getByRole('button', { name: 'Error' })
    await trigger.focus()
    await page.keyboard.press('Enter')
    await expect(toasts(page)).toHaveCount(1)
    await page.keyboard.press('Alt+KeyT')
    await expect(toasts(page).first()).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(trigger).toBeFocused()
    await expect(toasts(page)).toHaveCount(1) // Esc leaves; it does not dismiss
    await settled(page) // the stack's closing animation, before the harness's axe run
  })
})

test.describe('[INV-18] the toasts in both themes', () => {
  for (const theme of ['light', 'dark'] as const) {
    test(`axe finds nothing with every tone shown (${theme})`, async ({ page }) => {
      const section = await openGallery(page, theme)
      for (const name of ['Info', 'Success', 'Error', 'With an action'])
        await section.getByRole('button', { name }).click()
      await expect(toasts(page)).toHaveCount(4)
      await settled(page) // the stack's entry animation; then the harness's end-of-test axe run checks the page
    })
  }
})
