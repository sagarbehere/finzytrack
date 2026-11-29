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
 * (a theme switch fades the vendored buttons' colours: `transition-all`). A loop that never ends is not waited for. */
export async function settled(page: Page): Promise<void> {
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((a) => a.effect?.getTiming().iterations !== Infinity)
        .map((a) => a.finished),
    ),
  )
}
