// The shortcut key the page under test uses (INV-33): ⌘ where the page sees an Apple system, Ctrl elsewhere. The
// projects emulate different systems (Desktop Chrome a Windows user agent, Desktop Safari a Mac's), so a flow asks the
// page, as the app itself does (src/platform/os.ts), and presses that key, never the host's.
import type { Locator, Page, Request } from '@playwright/test'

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

/** Starts watching for motion on *page*: a transition or a finite animation that already runs when the watch starts
 * (S0271 fix round 1, F1: one that started after `settled` last looked, whose `transitionrun` was sent before these
 * listeners existed; `getAnimations` brings the page's style up to date first, so a change of class just made counts
 * too), and one that starts from then on (`transitionrun`, `animationstart`, in the capture phase; a script's
 * `Element.animate`, which fires no event, by wrapping it while the watch lasts). `movedSince` then says whether
 * anything moved, so a measurement made in between (axe) can be told it saw a colour that was changing (S0271,
 * BL-0478). A looping animation (a skeleton's pulse) is not motion here, as in `settled`. A second call replaces the
 * first watch. Not seen: an animation a script builds with `new Animation()` and plays after the watch starts, and
 * that ends before `movedSince` looks. */
export async function watchMotion(page: Page): Promise<void> {
  await page.evaluate(() => {
    const w = window as unknown as { __ftMotion?: { started: number; stop: () => void } }
    w.__ftMotion?.stop()
    const looping = (e: Event) =>
      e instanceof AnimationEvent &&
      e.target instanceof Element &&
      e.target
        .getAnimations()
        .some(
          (a) =>
            a instanceof CSSAnimation &&
            a.animationName === e.animationName &&
            a.effect?.getTiming().iterations === Infinity,
        )
    const animate = Object.getOwnPropertyDescriptor(Element.prototype, 'animate')
    const watch = {
      started: 0,
      stop: () => {
        document.removeEventListener('transitionrun', onStart, true)
        document.removeEventListener('animationstart', onStart, true)
        if (animate !== undefined) Object.defineProperty(Element.prototype, 'animate', animate)
      },
    }
    function onStart(e: Event): void {
      if (!looping(e)) watch.started++
    }
    document.addEventListener('transitionrun', onStart, true)
    document.addEventListener('animationstart', onStart, true)
    const original = animate?.value as Element['animate']
    Object.defineProperty(Element.prototype, 'animate', {
      ...animate,
      value: function (this: Element, ...args: Parameters<Element['animate']>): Animation {
        const a = original.apply(this, args)
        if (a.effect?.getTiming().iterations !== Infinity) watch.started++
        return a
      },
    })
    w.__ftMotion = watch
    // what already moves: started after `settled` last looked, its start event possibly sent before the listeners
    if (document.getAnimations().some((a) => a.effect?.getTiming().iterations !== Infinity)) watch.started++
  })
}

/** Ends the watch `watchMotion` started and says whether anything moved since it started: a transition or finite
 * animation ran when it started, one started (its event is let through: two frames pass first), a script started one,
 * or one still runs. A page that navigated meanwhile lost its watch, and counts as moved. */
export async function movedSince(page: Page): Promise<boolean> {
  return page.evaluate(async () => {
    await new Promise<void>((resolve) => {
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          resolve()
        })
      })
    })
    const w = window as unknown as { __ftMotion?: { started: number; stop: () => void } }
    const watch = w.__ftMotion
    if (watch === undefined) return true
    watch.stop()
    delete w.__ftMotion
    const running = document.getAnimations().some((a) => a.effect?.getTiming().iterations !== Infinity)
    return watch.started > 0 || running
  })
}

/** The Activity page's own first reads (S0252): its list and the account field's accounts. Call it before the key that
 * opens the page and await it before leaving: a flow that leaves at once would abort them. It waits for each request to **finish** (its body read), not for its response: a response is its
 * headers, and leaving while the body still streams aborts the read (S0257: `shell.spec.ts` "⌘1-⌘8", an aborted
 * `accounts.list`, seen in S0258 and S0257). The list is the page's own read, never the shell's Activity alerts read
 * (`kind=agent`, S0257). Since S0279 the harness no longer counts a read ended by leaving its page (the third
 * sighting of that abort); this wait stays so the flow leaves a loaded page. */
export function activityRead(page: Page, options: { catalog?: boolean } = {}): Promise<unknown> {
  const finished = (wanted: (url: string) => boolean) => page.waitForEvent('requestfinished', (r) => wanted(r.url()))
  return Promise.all([
    finished((url) => url.includes('/ops/changes.list') && !url.includes('kind=agent')),
    // S0329: the accounts are one cached read the Accounts page shares; a flow that opened Accounts first passes
    // `catalog: false`, since Activity then reads them only if that read had not ended
    ...(options.catalog === false ? [] : [finished((url) => url.includes('/ops/accounts.list'))]),
  ])
}

/** The reads a page starts (lane/accounts' merge of `next`, 2026-12-26): call it before the key that opens the page,
 * then call what it returns once the page is drawn, which stops collecting and waits until each read started since has
 * answered or failed. A flow that leaves Accounts at once waits for its reads, as for Activity's (S0252): at the merge,
 * the shell's ⌘1-⌘8 flow failed in 4 of 7 Chromium runs with Accounts' three reads (`accounts.list`,
 * `accounts.balances`, `reconcile.status`) cancelled and recorded with the Accounts URL at both start and failure, so
 * the harness's left-page rule (S0279) did not accept them. Which of them a visit starts depends on what is cached, so
 * the reads are collected, never named. */
export function readsOf(page: Page): () => Promise<unknown> {
  const started: Request[] = []
  const seen = (r: Request) => {
    if (r.url().includes('/ops/')) started.push(r)
  }
  page.on('request', seen)
  return () => {
    page.off('request', seen)
    return Promise.all(started.map((r) => r.response()))
  }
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

/** Presses Tab until focus is on or inside one of `target`'s elements, at most `most` times, and fails otherwise
 * (S2008, BL-2009: a loop that ended silently let the arrows that followed act on the sidebar, failing far from the
 * cause). Tab passes a target whose Tab stop is not drawn yet, so the caller first waits for that stop. */
export async function tabInto(page: Page, target: Locator, most = 10): Promise<void> {
  const inside = () => target.evaluateAll((els) => els.some((el) => el.contains(document.activeElement)))
  for (let i = 0; i < most; i++) {
    if (await inside()) return
    await page.keyboard.press('Tab')
  }
  if (!(await inside())) throw new Error(`Tab did not reach ${String(target)} within ${String(most)} presses`)
}
