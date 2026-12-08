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
  rank: 'data' as const,
  title: `Notice ${String(n)}.`,
  body: '',
})
const advice = (n: number) => ({
  ...notice(n),
  id: `a${String(n)}`,
  rank: 'advice' as const,
  title: `Advice ${String(n)}.`,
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

describe('[CAP-NOTIFY-SERVER] [INV-33] [INV-18] verifier round 1 (S0207)', () => {
  // F1: a notice its source withdraws while it holds focus (a later check succeeded, the count fell to 0)
  it('a withdrawn notice that held focus gives focus to the next notice, else the one above, else the heading', async () => {
    const notices = createNotices()
    for (const n of [1, 2]) notices.show(notice(n))
    mountBand(notices)
    const dismissOf = (i: number) => document.querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss"]')[i]
    dismissOf(0)?.focus()
    notices.withdraw('n1')
    for (let i = 0; i < 4; i += 1) await nextTick()
    expect(document.activeElement?.closest('[role="status"]')?.textContent).toContain('Notice 2.')
    notices.withdraw('n2', { forget: true })
    for (let i = 0; i < 4; i += 1) await nextTick()
    expect(document.activeElement?.tagName).toBe('H1')
  })

  it('a withdrawn notice that did not hold focus moves nothing @regression-guard', async () => {
    const notices = createNotices()
    for (const n of [1, 2]) notices.show(notice(n))
    mountBand(notices)
    const heading = document.querySelector<HTMLElement>('h1')
    heading?.focus()
    notices.withdraw('n1')
    for (let i = 0; i < 4; i += 1) await nextTick()
    expect(document.activeElement).toBe(heading)
  })

  // mutant `focus-moved-though-kept`: another notice withdrawn while focus is on a notice that stays
  it('a notice withdrawn while focus is on another one leaves focus where it is', async () => {
    const notices = createNotices()
    notices.show(notice(1))
    notices.show({ ...notice(2), action: { label: 'Show details', run: () => undefined } })
    mountBand(notices)
    const kept = document.querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss"]')[1]
    kept?.focus()
    notices.withdraw('n1')
    for (let i = 0; i < 4; i += 1) await nextTick()
    expect(document.activeElement).toBe(kept)
  })

  // F4 (mutant M12): the shown-in-place state ends with the hidden notices
  it('"Show fewer" ends when nothing is hidden: a later fourth notice offers "1 more notice" again', async () => {
    const notices = createNotices()
    for (const n of [1, 2, 3, 4]) notices.show(notice(n))
    mountBand(notices)
    buttonNamed('1 more notice')?.click()
    await nextTick()
    notices.withdraw('n4')
    await nextTick()
    notices.show(notice(5))
    await nextTick()
    expect(buttonNamed('1 more notice')).not.toBeNull()
    expect(statuses()).toHaveLength(3)
  })

  // F5: a notice that arrives behind the cap is still announced (INV-18)
  it('a notice that arrives behind the cap is announced politely', async () => {
    const notices = createNotices()
    for (const n of [1, 2, 3]) notices.show(notice(n))
    mountBand(notices)
    notices.show({ ...notice(4), title: 'Finzytrack could not show the latest version of your ledger.' })
    await nextTick()
    const live = [...document.querySelectorAll('[aria-live="polite"]')].map((e) => e.textContent).join(' ')
    expect(live).toContain('Finzytrack could not show the latest version of your ledger.')
  })

  // R2-2 (mutant C): a notice drawn inside the cap has its own line; the live line stays quiet
  it('a notice that arrives inside the cap is not put on the live line', async () => {
    const notices = createNotices()
    notices.show(notice(1))
    mountBand(notices)
    notices.show({ ...notice(2), title: 'Inside the cap.' })
    await nextTick()
    expect(document.querySelector('p[aria-live="polite"]')?.textContent).not.toContain('Inside the cap.')
  })

  // R2-2 (mutant D): with the rest shown in place, an arriving notice has its own line
  it('a notice that arrives while the rest are shown in place is not put on the live line', async () => {
    const notices = createNotices()
    for (const n of [1, 2, 3, 4]) notices.show(notice(n))
    mountBand(notices)
    buttonNamed('1 more notice')?.click()
    await nextTick()
    notices.show({ ...notice(5), title: 'Shown in place.' })
    await nextTick()
    expect(document.querySelector('p[aria-live="polite"]')?.textContent).not.toContain('Shown in place.')
    expect(statuses()).toContain('Shown in place.')
  })

  // R2-2: the last of several withdrawn while it holds focus: the one above
  it('the last notice withdrawn while it holds focus gives focus to the one above', async () => {
    const notices = createNotices()
    for (const n of [1, 2]) notices.show(notice(n))
    mountBand(notices)
    document.querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss"]')[1]?.focus()
    notices.withdraw('n2')
    for (let i = 0; i < 4; i += 1) await nextTick()
    expect(document.activeElement?.closest('[role="status"]')?.textContent).toContain('Notice 1.')
  })
})

// S0212 fix round 2 (owner, 2026-12-03: "Data notices first (Recommended)"): notices about the ledger's data rank above
// advisories (the drive notices); within a rank, arrival order; the cap and "N more notices" after the order.
describe('[CAP-NOTIFY-SERVER] [INV-10] [INV-33] data notices first, then advisories', () => {
  it('a data notice that arrives while advisories fill the band shows within the cap; the last advisory folds', async () => {
    const notices = createNotices()
    for (const n of [1, 2, 3]) notices.show(advice(n))
    mountBand(notices)
    notices.show(notice(1))
    await nextTick()
    expect(statuses()).toEqual(['Notice 1.', 'Advice 1.', 'Advice 2.'])
    expect(buttonNamed('1 more notice')).not.toBeNull()
    buttonNamed('1 more notice')?.click()
    await nextTick()
    expect(statuses()).toEqual(['Notice 1.', 'Advice 1.', 'Advice 2.', 'Advice 3.'])
  })

  it('within a rank, arrival order: data in arrival order, then advice in arrival order', () => {
    const notices = createNotices()
    for (const n of [advice(1), notice(1), advice(2), notice(2)]) notices.show(n)
    mountBand(notices)
    expect(statuses()).toEqual(['Notice 1.', 'Notice 2.', 'Advice 1.'])
  })

  it('a replaced notice keeps its place within its rank @regression-guard', () => {
    const notices = createNotices()
    for (const n of [notice(1), notice(2), advice(1)]) notices.show(n)
    notices.show({ ...notice(1), title: 'Notice 1, again.' })
    mountBand(notices)
    expect(statuses()).toEqual(['Notice 1, again.', 'Notice 2.', 'Advice 1.'])
  })

  it('a data notice that arrives inside the cap is not put on the live line; the advisory it folds is not either', async () => {
    const notices = createNotices()
    for (const n of [1, 2, 3]) notices.show(advice(n))
    mountBand(notices)
    notices.show({ ...notice(1), title: 'Your ledger has 2 errors.' })
    await nextTick()
    const live = document.querySelector('p[aria-live="polite"]')?.textContent ?? ''
    expect(live).not.toContain('Your ledger has 2 errors.')
    expect(live).not.toContain('Advice 3.')
  })

  it('an advisory that arrives behind a full band of data notices is announced politely @regression-guard', async () => {
    const notices = createNotices()
    for (const n of [1, 2, 3]) notices.show(notice(n))
    mountBand(notices)
    notices.show({ ...advice(1), title: 'Your ledger is on a network drive.' })
    await nextTick()
    expect(statuses()).toEqual(['Notice 1.', 'Notice 2.', 'Notice 3.'])
    expect(document.querySelector('p[aria-live="polite"]')?.textContent).toContain('Your ledger is on a network drive.')
  })

  it('Dismiss of a data notice gives focus to the advisory that took its place', async () => {
    const notices = createNotices()
    for (const n of [advice(1), notice(1)]) notices.show(n)
    mountBand(notices)
    const dismiss = document.querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss"]')[0]
    expect(dismiss?.closest('[role="status"]')?.textContent).toContain('Notice 1.')
    dismiss?.focus()
    dismiss?.click()
    await nextTick()
    await nextTick()
    expect(document.activeElement?.closest('[role="status"]')?.textContent).toContain('Advice 1.')
  })

  it('an advisory that holds focus and is folded by an arriving data notice gives focus to "1 more notice"', async () => {
    const notices = createNotices()
    for (const n of [1, 2, 3]) notices.show(advice(n))
    mountBand(notices)
    const third = document.querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss"]')[2]
    third?.focus()
    notices.show(notice(1))
    for (let i = 0; i < 4; i += 1) await nextTick()
    expect(document.activeElement).toBe(buttonNamed('1 more notice'))
  })

  it('an advisory that holds focus and stays within the cap keeps it when a data notice arrives @regression-guard', async () => {
    const notices = createNotices()
    for (const n of [1, 2]) notices.show(advice(n))
    mountBand(notices)
    const first = document.querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss"]')[0]
    first?.focus()
    notices.show(notice(1))
    for (let i = 0; i < 4; i += 1) await nextTick()
    expect(document.activeElement).toBe(first)
  })

  // S0212 verifier round 2 F1 (its V8, V9): a notice that goes while others are hidden is not a fold, so focus takes
  // S0207's path, never "N more notices"
  it('with notices still hidden, Dismiss gives focus to the notice that took its place @regression-guard', async () => {
    const notices = createNotices()
    for (const n of [1, 2, 3, 4, 5]) notices.show(notice(n))
    mountBand(notices)
    const dismiss = document.querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss"]')[0]
    dismiss?.focus()
    dismiss?.click()
    for (let i = 0; i < 4; i += 1) await nextTick()
    expect(document.activeElement?.closest('[role="status"]')?.textContent).toContain('Notice 2.')
  })

  it('with notices still hidden, a withdrawn notice that held focus gives it to the notice that took its place @regression-guard', async () => {
    const notices = createNotices()
    for (const n of [1, 2, 3, 4, 5]) notices.show(notice(n))
    mountBand(notices)
    document.querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss"]')[1]?.focus()
    notices.withdraw('n2')
    for (let i = 0; i < 4; i += 1) await nextTick()
    expect(document.activeElement?.closest('[role="status"]')?.textContent).toContain('Notice 3.')
  })
})

describe('[CAP-NOTIFY-SERVER] a notice with no Dismiss (S0257; S-U2 "The band and the bell": it leaves on review)', () => {
  it('draws its action and no Dismiss; another notice keeps its Dismiss', () => {
    const notices = createNotices()
    let reviewed = 0
    notices.show({
      ...notice(1),
      dismissible: false,
      action: {
        label: 'Review',
        run: () => {
          reviewed += 1
        },
      },
    })
    notices.show(notice(2))
    mountBand(notices)
    const lines = [...document.querySelectorAll('[role="status"]')]
    expect(lines).toHaveLength(2)
    const names = (el: Element) =>
      [...el.querySelectorAll('button')].map((b) => b.getAttribute('aria-label') ?? b.textContent.trim())
    expect(names(lines[0] as Element)).toEqual(['Review'])
    expect(names(lines[1] as Element)).toEqual(['Dismiss'])
    buttonNamed('Review')?.click()
    expect(reviewed).toBe(1)
  })

  it('must not pass: dismiss() takes a notice that has no Dismiss away', () => {
    const notices = createNotices()
    notices.show({ ...notice(1), dismissible: false })
    notices.dismiss('n1')
    expect(notices.band.value.map((n) => n.id)).toEqual(['n1'])
  })
})
