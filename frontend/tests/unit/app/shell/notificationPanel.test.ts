// [CAP-NOTIFY-PANEL] [INV-33] [INV-09] The bell's panel (S0207, BL-0331; the owner's pick P4a, 2026-12-02): v0.3's
// list in the visual language. Each entry: a tone icon, the title (bold while unread) and the time ("14:32"); Enter or
// a click marks it read and opens or folds its details in place (what to do next, the code, a reference for a
// report). "Mark all as read" and "Clear" at the top. The entries are one Tab stop (↑/↓/Home/End move between them);
// opening the panel focuses the first entry, Esc gives focus to the bell, after Clear the list takes it.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { h, nextTick } from 'vue'

import { createNotices, installNotices, type Notices } from '../../../../src/app/notices'
import NotificationPanel from '../../../../src/app/shell/NotificationPanel.vue'
import NotificationsButton from '../../../../src/app/shell/NotificationsButton.vue'
import { provideTimeZone } from '../../../../src/components/app/timeZone'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'

const T0 = 1_764_686_000_000
const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

function filled(): Notices {
  let t = T0
  const notices = createNotices(50, () => t)
  notices.notify({ id: 'old', tone: 'success', title: 'Diagnostics copied' })
  t += 60_000
  notices.notify({
    id: 'err',
    tone: 'error',
    title: 'Could not update the accounts.',
    body: 'Try again.',
    facts: { code: 'ENGINE_STOPPED', reference: '7f3a91c2' },
  })
  return notices
}

function mountWith(component: object, notices: Notices) {
  const w = mount(TooltipProvider, {
    attachTo: document.body,
    slots: { default: () => h(component) },
    global: {
      plugins: [
        {
          install: (app) => {
            installNotices(app, notices)
            // a zone this machine is not in: the time is the app's zone's, never the computer's (BL-1048, R-61/R-62)
            provideTimeZone(app, () => 'Asia/Tokyo')
          },
        },
      ],
    },
  })
  mounted.push(w)
  return w
}

const entries = () => [...document.querySelectorAll<HTMLButtonElement>('li > button')]
const key = (k: string) =>
  document.activeElement?.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }))
const named = (name: string) => [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === name)

describe('[CAP-NOTIFY-PANEL] the entries', () => {
  it('lists newest first, with a tone icon, the title bold while unread, and the time', () => {
    mountWith(NotificationPanel, filled())
    const e = entries()
    expect(e.map((b) => b.querySelector('span')?.textContent)).toEqual([
      'Could not update the accounts.',
      'Diagnostics copied',
    ])
    expect(e[0]?.querySelector('span')?.getAttribute('class')).toContain('font-semibold')
    expect(e[0]?.querySelector('time')?.textContent).toBe('23:34')
    expect(e[0]?.querySelector('svg.text-destructive')).not.toBeNull()
    expect(e[1]?.querySelector('svg.text-success')).not.toBeNull()
  })

  it('a press marks the entry read and opens its details in place; again folds them', async () => {
    const notices = filled()
    mountWith(NotificationPanel, notices)
    const first = entries()[0]
    expect(first?.getAttribute('aria-expanded')).toBe('false')
    first?.click()
    await nextTick()
    expect(notices.items.value[0]?.read).toBe(true)
    expect(entries()[0]?.getAttribute('aria-expanded')).toBe('true')
    const details = document.querySelector('[id$="-details-0"]')?.textContent ?? ''
    expect(details).toContain('Try again.')
    expect(details).toContain('ENGINE_STOPPED')
    expect(details).toContain('7f3a91c2')
    entries()[0]?.click()
    await nextTick()
    expect(document.querySelector('[id*="-details-"]')).toBeNull()
  })

  it('an entry with nothing more to show has no details: a press marks it read only', async () => {
    const notices = filled()
    mountWith(NotificationPanel, notices)
    expect(entries()[1]?.hasAttribute('aria-expanded')).toBe(false)
    entries()[1]?.click()
    await nextTick()
    expect(notices.items.value[1]?.read).toBe(true)
    expect(document.querySelector('[id*="-details-"]')).toBeNull()
  })

  it('Mark all as read and Clear', async () => {
    const notices = filled()
    mountWith(NotificationPanel, notices)
    named('Mark all as read')?.click()
    await nextTick()
    expect(notices.unread.value).toBe(0)
    named('Clear')?.click()
    await nextTick()
    expect(notices.items.value).toEqual([])
    expect(document.body.textContent).toContain('No notifications.')
    expect(document.activeElement?.textContent.trim()).toBe('No notifications.') // after Clear, the list takes focus
  })

  it('shows "No notifications." when empty, and offers neither Mark all as read nor an entry', () => {
    mountWith(NotificationPanel, createNotices())
    expect(document.body.textContent).toContain('No notifications.')
    expect(entries()).toEqual([])
    expect(named('Mark all as read')).toBeUndefined()
  })

  // INV-09: a title may hold ledger text
  it('shows words as text, never as markup', () => {
    const notices = createNotices(50, () => T0)
    notices.notify({
      id: 'x',
      tone: 'error',
      title: '<img src=x>',
      body: '<b>b</b>',
      facts: { code: 'C', reference: null },
    })
    mountWith(NotificationPanel, notices)
    entries()[0]?.click()
    expect(document.querySelector('img, b')).toBeNull()
  })
})

describe('[CAP-NOTIFY-PANEL] [INV-33] keyboard', () => {
  it('the entries are one Tab stop; ↑/↓/Home/End move between them', async () => {
    mountWith(NotificationPanel, filled())
    await nextTick()
    // the list is the one stop; it hands focus to its current entry
    expect(document.querySelector<HTMLElement>('ul')?.tabIndex).toBe(0)
    expect(entries().map((b) => b.tabIndex)).toEqual([-1, -1])
    entries()[0]?.focus()
    await nextTick()
    expect(entries().map((b) => b.tabIndex)).toEqual([0, -1])
    key('ArrowDown')
    await nextTick()
    await nextTick()
    expect(document.activeElement).toBe(entries()[1])
    expect(entries().map((b) => b.tabIndex)).toEqual([-1, 0])
    key('ArrowDown') // wraps
    await nextTick()
    expect(document.activeElement).toBe(entries()[0])
    key('End')
    await nextTick()
    expect(document.activeElement).toBe(entries()[1])
    key('Home')
    await nextTick()
    expect(document.activeElement).toBe(entries()[0])
  })

  it('Enter on an entry opens its details', async () => {
    mountWith(NotificationPanel, filled())
    entries()[0]?.focus()
    entries()[0]?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    entries()[0]?.click() // a button's Enter is its click
    await nextTick()
    expect(entries()[0]?.getAttribute('aria-expanded')).toBe('true')
  })

  it('an entry pruned while it has focus gives focus to the list', async () => {
    let t = T0
    const notices = createNotices(50, () => t)
    notices.notify({ id: 'a', title: 'A' })
    mountWith(NotificationPanel, notices)
    entries()[0]?.focus()
    t += 3_600_001
    notices.prune()
    for (let i = 0; i < 4; i += 1) await nextTick()
    expect(document.activeElement?.textContent.trim()).toBe('No notifications.')
  })

  it('opening the bell focuses the first entry; Esc gives focus back to the bell', async () => {
    mountWith(NotificationsButton, filled())
    const bell = document.querySelector<HTMLButtonElement>('button[aria-label^="Notifications"]')
    bell?.focus()
    bell?.click()
    for (let i = 0; i < 5; i += 1) await nextTick()
    await new Promise((r) => setTimeout(r, 0))
    expect(document.activeElement).toBe(entries()[0])
    document.activeElement?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    for (let i = 0; i < 5; i += 1) await nextTick()
    expect(document.activeElement).toBe(bell)
  })
})
