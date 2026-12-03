// The shell's notice band and notification bell read one typed client store (S0175; CAP-NOTIFY-PANEL,
// CAP-NOTIFY-SERVER). S0207 (BL-0331): a band notice may carry an action and a signature (Dismiss remembers the
// signature for the session); the bell's entries carry a tone, a time from the injected clock (EP-10, IMP-0101), a
// body and facts, and are pruned after an hour.
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { h } from 'vue'

import { createNotices, installNotices, NOTIFICATION_MAX_AGE_MS } from '../../../src/app/notices'
import NoticeBand from '../../../src/app/shell/NoticeBand.vue'
import { TooltipProvider } from '../../../src/components/ui/tooltip'

const warning = {
  id: 'ledger-errors',
  tone: 'warning',
  rank: 'data',
  title: 'Your ledger has 2 errors.',
  body: 'Finzytrack shows what it could read.',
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
    expect(status.text()).toContain('Finzytrack shows what it could read.')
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

describe('[CAP-NOTIFY-SERVER] band notices: actions, signatures, withdrawal (S0207)', () => {
  it('a dismissed notice stays dismissed until its signature changes', () => {
    const notices = createNotices()
    notices.show({ ...warning, signature: '2' })
    notices.dismiss('ledger-errors')
    notices.show({ ...warning, signature: '2' })
    expect(notices.band.value).toEqual([])
    notices.show({ ...warning, title: 'Your ledger has 3 errors.', signature: '3' })
    expect(notices.band.value.map((n) => n.title)).toEqual(['Your ledger has 3 errors.'])
  })

  // must-not-pass: a notice with no signature (a switch's, the boot's) suppressed after a dismissal
  it('a notice with no signature is never remembered as dismissed @regression-guard', () => {
    const notices = createNotices()
    notices.show({ id: 'switch-acted', tone: 'info', rank: 'data', title: 'One', body: '' })
    notices.dismiss('switch-acted')
    notices.show({ id: 'switch-acted', tone: 'info', rank: 'data', title: 'Two', body: '' })
    expect(notices.band.value.map((n) => n.title)).toEqual(['Two'])
  })

  it('`again` shows a dismissed notice (a press asked for it); without it, nothing', () => {
    const notices = createNotices()
    notices.show({ ...warning, signature: 's' })
    notices.dismiss('ledger-errors')
    notices.show({ ...warning, signature: 's' })
    expect(notices.band.value).toEqual([])
    notices.show({ ...warning, signature: 's' }, { again: true })
    expect(notices.band.value).toHaveLength(1)
  })

  it('withdraw removes a notice and keeps its dismissal unless told to forget it', () => {
    const notices = createNotices()
    notices.show({ ...warning, signature: 's' })
    notices.dismiss('ledger-errors')
    notices.withdraw('ledger-errors')
    notices.show({ ...warning, signature: 's' })
    expect(notices.band.value).toEqual([])
    notices.withdraw('ledger-errors', { forget: true })
    notices.show({ ...warning, signature: 's' })
    expect(notices.band.value).toHaveLength(1)
    notices.withdraw('ledger-errors')
    expect(notices.band.value).toEqual([])
  })

  it('a second Dismiss of the same notice changes nothing', () => {
    const notices = createNotices()
    notices.show(warning)
    notices.show({ id: 'other', tone: 'info', rank: 'data', title: 'Other', body: '' })
    notices.dismiss('ledger-errors')
    const before = notices.band.value
    notices.dismiss('ledger-errors')
    expect(notices.band.value).toBe(before)
  })
})

describe('[CAP-NOTIFY-PANEL] bell entries (S0207)', () => {
  const clock = () => {
    let t = 1_000_000
    return {
      now: () => t,
      advance: (ms: number) => {
        t += ms
      },
    }
  }

  it('stamps each entry with the clock, keeps its tone, body and facts', () => {
    const c = clock()
    const notices = createNotices(50, c.now)
    notices.notify({
      id: 'e',
      tone: 'error',
      title: 'Could not read.',
      body: 'Try again.',
      facts: { code: 'X', reference: 'r1' },
    })
    expect(notices.items.value).toEqual([
      {
        id: 'e',
        tone: 'error',
        title: 'Could not read.',
        body: 'Try again.',
        facts: { code: 'X', reference: 'r1' },
        at: 1_000_000,
        read: false,
      },
    ])
  })

  it('an entry may be recorded read (an error the dialog showed)', () => {
    const notices = createNotices()
    notices.notify({ id: 'e', tone: 'error', title: 'Seen.', read: true })
    expect(notices.unread.value).toBe(0)
  })

  it('a notify of an id it holds replaces that entry: first, unread again, the new time', () => {
    const c = clock()
    const notices = createNotices(50, c.now)
    notices.notify({ id: 'a', title: 'A' })
    notices.notify({ id: 'b', title: 'B' })
    notices.markAllRead()
    c.advance(5)
    notices.notify({ id: 'a', title: 'A' })
    expect(notices.items.value.map((n) => [n.id, n.read, n.at])).toEqual([
      ['a', false, 1_000_005],
      ['b', true, 1_000_000],
    ])
  })

  it('Clear empties the bell', () => {
    const notices = createNotices()
    notices.notify({ id: 'a', title: 'A' })
    notices.clear()
    expect(notices.items.value).toEqual([])
    expect(notices.unread.value).toBe(0)
  })

  // must-not-pass: an entry kept past the hour, or one dropped before it
  it('prunes entries older than one hour, and keeps one exactly an hour old', () => {
    const c = clock()
    const notices = createNotices(50, c.now)
    notices.notify({ id: 'old', title: 'Old' })
    c.advance(60_000)
    notices.notify({ id: 'new', title: 'New' })
    c.advance(NOTIFICATION_MAX_AGE_MS - 60_000)
    notices.prune()
    expect(notices.items.value.map((n) => n.id)).toEqual(['new', 'old'])
    c.advance(1)
    notices.prune()
    expect(notices.items.value.map((n) => n.id)).toEqual(['new'])
    expect(NOTIFICATION_MAX_AGE_MS).toBe(3_600_000)
  })

  // mutant `prune-at-the-hour`: one entry past the hour and one exactly at it, pruned together
  it('drops only the one past the hour when another is exactly an hour old', () => {
    const c = clock()
    const notices = createNotices(50, c.now)
    notices.notify({ id: 'older', title: 'Older' })
    c.advance(1)
    notices.notify({ id: 'hour', title: 'An hour' })
    c.advance(NOTIFICATION_MAX_AGE_MS)
    notices.prune()
    expect(notices.items.value.map((n) => n.id)).toEqual(['hour'])
  })
})
