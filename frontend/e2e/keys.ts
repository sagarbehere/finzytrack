// The shortcut key the page under test uses (INV-33): ⌘ where the page sees an Apple system, Ctrl elsewhere. The
// projects emulate different systems (Desktop Chrome a Windows user agent, Desktop Safari a Mac's), so a flow asks the
// page, as the app itself does (src/platform/os.ts), and presses that key, never the host's.
import type { Page } from '@playwright/test'

export interface Keys {
  /** The modifier to press: `Meta` or `Control`. */
  mod: 'Meta' | 'Control'
  /** A shortcut as the UI writes it: `⌘1` or `Ctrl+1`. */
  hint: (key: string) => string
}

export async function shortcutKeys(page: Page): Promise<Keys> {
  const apple = await page.evaluate(() => {
    const nav = navigator as Navigator & { userAgentData?: { platform?: string } }
    return /mac|iphone|ipad|ipod/i.test(nav.userAgentData?.platform ?? nav.platform)
  })
  return apple ? { mod: 'Meta', hint: (k) => `⌘${k}` } : { mod: 'Control', hint: (k) => `Ctrl+${k}` }
}

/** Waits until every running animation and transition has ended, so axe measures the colours the page settles on
 * (a theme switch fades the vendored buttons' colours: `transition-all`). A loop that never ends is not waited for; a
 * transition cancelled meanwhile (another theme change, a dialog closing) counts as ended. One transition can start
 * another once it ends (S0195: a dialog's buttons after a theme switch), so it waits until two frames pass with none
 * running. */
export async function settled(page: Page): Promise<void> {
  await page.evaluate(async () => {
    const frames = () =>
      new Promise<void>((resolve) => {
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            resolve()
          })
        })
      })
    for (;;) {
      await frames()
      const running = document.getAnimations().filter((a) => a.effect?.getTiming().iterations !== Infinity)
      if (running.length === 0) return
      await Promise.all(
        running.map((a) =>
          a.finished.then(
            () => undefined,
            () => undefined,
          ),
        ),
      )
    }
  })
}

/** The Activity page's own first reads (S0252): its list and the account field's accounts. Call it before the key that
 * opens the page and await it before leaving: a flow that leaves at once would abort them, which the harness counts as
 * failed requests. It waits for each request to **finish** (its body read), not for its response: a response is its
 * headers, and leaving while the body still streams aborts the read (S0257: `shell.spec.ts` "⌘1-⌘8", an aborted
 * `accounts.list`, seen in S0258 and S0257). The list is the page's own read, never the shell's Activity alerts read
 * (`kind=agent`, S0257). */
export function activityRead(page: Page): Promise<unknown> {
  const finished = (wanted: (url: string) => boolean) => page.waitForEvent('requestfinished', (r) => wanted(r.url()))
  return Promise.all([
    finished((url) => url.includes('/ops/changes.list') && !url.includes('kind=agent')),
    finished((url) => url.includes('/ops/accounts.list')),
  ])
}

/** Presses Tab until the focused element is named `name` (its `aria-label`, else its text), at most `most` times, and
 * fails otherwise (S0252 verifier F8: a keyboard-only flow reaches each control by Tab, never by `locator.focus()`). */
export async function tabTo(page: Page, name: string, most = 30): Promise<void> {
  const focused = () =>
    page.evaluate(() => {
      const el = document.activeElement
      return el === null ? '' : (el.getAttribute('aria-label') ?? el.textContent.trim())
    })
  for (let i = 0; i < most; i++) {
    if ((await focused()) === name) return
    await page.keyboard.press('Tab')
  }
  if ((await focused()) !== name) throw new Error(`Tab did not reach "${name}" within ${String(most)} presses`)
}
