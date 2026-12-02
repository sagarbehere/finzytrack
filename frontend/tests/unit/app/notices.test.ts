// The shell's notice band and notification bell read one typed client store (S0175; CAP-NOTIFY-PANEL,
// CAP-NOTIFY-SERVER). No server source exists yet (BL-0331), so nothing fills it in the app: it starts empty, and the
// band and the bell show nothing rather than invented content.
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { h } from 'vue'

import { createNotices, installNotices } from '../../../src/app/notices'
import NoticeBand from '../../../src/app/shell/NoticeBand.vue'
import { TooltipProvider } from '../../../src/components/ui/tooltip'

const warning = {
  id: 'ledger-errors',
  tone: 'warning',
  title: 'Your ledger has 2 errors.',
  body: 'Saving still works.',
} as const

describe('[CAP-NOTIFY-PANEL] the notices store', () => {
  it('starts empty', () => {
    const notices = createNotices()
    expect(notices.band.value).toEqual([])
    expect(notices.items.value).toEqual([])
    expect(notices.unread.value).toBe(0)
  })

  it('counts unread notifications and marks them all read', () => {
    const notices = createNotices()
    notices.notify({ id: 'a', title: 'Import finished.' })
    notices.notify({ id: 'b', title: 'Prices updated.' })
    expect(notices.unread.value).toBe(2)
    notices.markAllRead()
    expect(notices.unread.value).toBe(0)
    expect(notices.items.value.map((n) => n.id)).toEqual(['b', 'a']) // newest first
  })

  it('keeps one band notice per id and dismisses it', () => {
    const notices = createNotices()
    notices.show(warning)
    notices.show({ ...warning, title: 'Your ledger has 3 errors.' })
    expect(notices.band.value.map((n) => n.title)).toEqual(['Your ledger has 3 errors.'])
    notices.dismiss('ledger-errors')
    expect(notices.band.value).toEqual([])
  })

  it('keeps a bounded history (INV-10)', () => {
    const notices = createNotices(3)
    for (const id of ['1', '2', '3', '4']) notices.notify({ id, title: id })
    expect(notices.items.value.map((n) => n.id)).toEqual(['4', '3', '2'])
  })
})

describe('[CAP-NOTIFY-SERVER] the notice band', () => {
  // The band's Dismiss is an IconButton, whose tooltip needs the shell's TooltipProvider (S0200).
  const mountBand = (notices = createNotices()) =>
    mount(TooltipProvider, {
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

  it('renders nothing while the store has no band notice', () => {
    expect(mountBand().find('[role="status"]').exists()).toBe(false)
  })

  it('shows a notice as a status line with its title and body, and dismisses it by keyboard-reachable button', async () => {
    const notices = createNotices()
    notices.show(warning)
    const band = mountBand(notices)
    const status = band.get('[role="status"]')
    expect(status.text()).toContain('Your ledger has 2 errors.')
    expect(status.text()).toContain('Saving still works.')
    await band.get('button[aria-label="Dismiss"]').trigger('click')
    expect(notices.band.value).toEqual([])
  })
})

describe('[CAP-NOTIFY-TOASTS] [CAP-NOTIFY-PANEL] marking one notification read (S0206)', () => {
  it('marks only that one read; an id the bell does not hold changes nothing', () => {
    const notices = createNotices()
    notices.notify({ id: 'a', title: 'A' })
    notices.notify({ id: 'b', title: 'B' })
    notices.markRead('a')
    expect(notices.items.value.map((n) => [n.id, n.read])).toEqual([
      ['b', false],
      ['a', true],
    ])
    expect(notices.unread.value).toBe(1)
    const before = notices.items.value
    notices.markRead('gone')
    expect(notices.items.value).toBe(before)
  })
})
