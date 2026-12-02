// [CAP-NOTIFY-SERVER] [INV-10] [INV-33] [INV-09] The notice band (S0207; the owner's pick P3a, 2026-12-02): at most
// three notices, then one line "N more notices" that shows the rest in place and becomes "Show fewer"; a notice's
// action (Show details) before its Dismiss; after Dismiss, focus goes to the next notice, else the page heading; a
// notice that arrives by itself never moves focus; ledger text is shown as text.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { h, nextTick } from 'vue'

import { BAND_CAP, createNotices, installNotices, type Notices } from '../../../src/app/notices'
import NoticeBand from '../../../src/app/shell/NoticeBand.vue'
import { TooltipProvider } from '../../../src/components/ui/tooltip'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

function mountBand(notices: Notices) {
  // a page heading to go back to, as the shell's main region has
  document.body.innerHTML = '<main id="main" tabindex="-1"><h1 tabindex="-1">Accounts</h1></main><div id="band"></div>'
  const w = mount(TooltipProvider, {
    attachTo: '#band',
    slots: { default: () => h(NoticeBand) },
    global: {
      plugins: [
        {
          install: (app) => {
            installNotices(app, notices)
          },
        },
      ],
    },
  })
  mounted.push(w)
  return w
}

const notice = (n: number) => ({
  id: `n${String(n)}`,
  tone: 'warning' as const,
  title: `Notice ${String(n)}.`,
  body: '',
})
const statuses = () =>
  [...document.querySelectorAll('[role="status"]')].map((e) => e.querySelector('strong')?.textContent)
const buttonNamed = (name: string) =>
  [...document.querySelectorAll('button')].find(
    (b) => b.getAttribute('aria-label') === name || b.textContent.trim() === name,
  ) ?? null

describe('[CAP-NOTIFY-SERVER] [INV-10] the band shows at most three notices (P3a)', () => {
  it('the cap is 3', () => {
    expect(BAND_CAP).toBe(3)
  })

  it('three notices show with no "more" line @regression-guard', () => {
    const notices = createNotices()
    for (const n of [1, 2, 3]) notices.show(notice(n))
    mountBand(notices)
    expect(statuses()).toEqual(['Notice 1.', 'Notice 2.', 'Notice 3.'])
    expect(document.body.textContent).not.toContain('more notice')
  })

  // must-not-pass: a fourth notice shown, or hidden with nothing saying so
  it('five show the first three and "2 more notices", which shows the rest in place and becomes "Show fewer"', async () => {
    const notices = createNotices()
    for (const n of [1, 2, 3, 4, 5]) notices.show(notice(n))
    mountBand(notices)
    expect(statuses()).toEqual(['Notice 1.', 'Notice 2.', 'Notice 3.'])
    const more = buttonNamed('2 more notices')
    expect(more?.getAttribute('aria-expanded')).toBe('false')
    more?.focus()
    more?.click()
    await nextTick()
    expect(statuses()).toEqual(['Notice 1.', 'Notice 2.', 'Notice 3.', 'Notice 4.', 'Notice 5.'])
    const fewer = buttonNamed('Show fewer')
    expect(fewer?.getAttribute('aria-expanded')).toBe('true')
    expect(document.activeElement).toBe(fewer) // the same button, renamed
    fewer?.click()
    await nextTick()
    expect(statuses()).toHaveLength(3)
  })

  it('four show "1 more notice"', () => {
    const notices = createNotices()
    for (const n of [1, 2, 3, 4]) notices.show(notice(n))
    mountBand(notices)
    expect(buttonNamed('1 more notice')).not.toBeNull()
  })
})

describe("[CAP-NOTIFY-SERVER] [INV-33] a notice's buttons and focus", () => {
  it('shows the action before Dismiss and runs it', async () => {
    const notices = createNotices()
    let ran = 0
    notices.show({ ...notice(1), action: { label: 'Show details', run: () => (ran += 1) } })
    mountBand(notices)
    const buttons = [...document.querySelectorAll('[role="status"] button')]
    expect(buttons.map((b) => b.getAttribute('aria-label') ?? b.textContent.trim())).toEqual([
      'Show details',
      'Dismiss',
    ])
    ;(buttons[0] as HTMLButtonElement).click()
    await nextTick()
    expect(ran).toBe(1)
  })

  it('after Dismiss focus goes to the next notice, then the one above, then the page heading', async () => {
    const notices = createNotices()
    for (const n of [1, 2, 3]) notices.show(notice(n))
    mountBand(notices)
    const dismiss = (i: number) => document.querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss"]')[i]
    dismiss(0)?.focus()
    dismiss(0)?.click()
    await nextTick()
    await nextTick()
    expect(document.activeElement?.closest('[role="status"]')?.textContent).toContain('Notice 2.')
    dismiss(1)?.focus()
    dismiss(1)?.click() // the last one: no next, so the one above
    await nextTick()
    await nextTick()
    expect(document.activeElement?.closest('[role="status"]')?.textContent).toContain('Notice 2.')
    dismiss(0)?.click()
    await nextTick()
    await nextTick()
    expect(document.activeElement?.tagName).toBe('H1')
  })

  it('a notice that arrives by itself does not move focus @regression-guard', async () => {
    const notices = createNotices()
    mountBand(notices)
    const heading = document.querySelector<HTMLElement>('h1')
    heading?.focus()
    notices.show(notice(1))
    await nextTick()
    expect(document.activeElement).toBe(heading)
  })

  // INV-09: ledger text is never markup
  it("shows a notice's words as text, never as markup @regression-guard", () => {
    const notices = createNotices()
    notices.show({ ...notice(1), title: '<img src=x onerror=alert(1)>', body: '<b>bold</b>' })
    mountBand(notices)
    expect(document.querySelector('[role="status"] img')).toBeNull()
    expect(document.querySelector('[role="status"] b')).toBeNull()
    expect(document.querySelector('[role="status"]')?.textContent).toContain('<img src=x onerror=alert(1)>')
  })
})
