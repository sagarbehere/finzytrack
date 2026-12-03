// @vitest-environment node
// The ledger version an answer names (ADR-0037: "the response `meta.ledger_version` (monotonic, so a late response
// cannot roll the version back)"; mirror publish.md §3, §8; BL-0323, S0206). One tracker per app, for the workspace
// open now: the highest generation number seen in this open. An answer with a higher number tells that the ledger
// changed: the workspace's ledger queries are invalidated once, except the query that brought the news; an equal one
// changes nothing; a lower one is a late answer: it never moves the version back. Every open starts afresh (an A→B→A
// switch, a new session after the OS purged the cache: publish.md §3's one exception), and an answer to a request
// sent in an earlier open, or for a workspace that is not open, is ignored (INV-28).
import { describe, expect, it } from 'vitest'

import { createVersionTracker } from '../../../src/api/versions'
import { parseLedgerVersion, type LedgerVersion } from '../../../src/domain/brands'

const A = 'aaaaaaaaaaaaaaaa'
const B = 'bbbbbbbbbbbbbbbb'
const v = (n: number, d = 'c'): LedgerVersion => {
  const parsed = parseLedgerVersion(`${String(n)}/sha256:${d.repeat(64)}`)
  if (parsed === null) throw new Error('bad test version')
  return parsed
}

function tracker() {
  const calls: { ws: string; except: readonly unknown[] | null }[] = []
  const t = createVersionTracker((ws, except) => {
    calls.push({ ws, except })
  })
  return { t, calls }
}

function ticket(t: ReturnType<typeof createVersionTracker>, ws: string) {
  const k = t.begin(ws)
  if (k === null) throw new Error(`${ws} is not open`)
  return k
}

describe('[BL-0323] [CAP-DATA-EXTERNAL-EDIT] the version tracker', () => {
  it('takes the first version of an open as it is, and invalidates nothing more', () => {
    const { t, calls } = tracker()
    t.setOpen(A)
    calls.length = 0 // the open's own invalidation (below)
    expect(t.observe(ticket(t, A), v(5), ['ws', A, 'ledger', 'x'])).toBe('first')
    expect(calls).toEqual([])
  })

  // must-not-pass: after A→B→A the cache's answers of A's earlier open are shown as current
  it('a new open invalidates what the cache holds of that workspace from an earlier open, and nothing at a close', () => {
    const { t, calls } = tracker()
    t.setOpen(A)
    t.setOpen(null)
    t.setOpen(B)
    t.setOpen(B) // the same open: nothing
    t.setOpen(A)
    expect(calls).toEqual([
      { ws: A, except: null },
      { ws: B, except: null },
      { ws: A, except: null },
    ])
  })

  it('a higher number invalidates the workspace once, leaving out the query that brought it', () => {
    const { t, calls } = tracker()
    t.setOpen(A)
    calls.length = 0
    t.observe(ticket(t, A), v(5), null)
    const key = ['ws', A, 'ledger', '/api/w/{ws}/ops/ledger.errors', {}, null]
    expect(t.observe(ticket(t, A), v(6), key)).toBe('newer')
    expect(calls).toEqual([{ ws: A, except: key }])
    expect(t.observe(ticket(t, A), v(6), null)).toBe('same')
    expect(calls).toHaveLength(1)
  })

  // must-not-pass: a late answer rolls nothing back and invalidates nothing
  it('a lower number is a late answer: the version stays, nothing is invalidated', () => {
    const { t, calls } = tracker()
    t.setOpen(A)
    calls.length = 0
    t.observe(ticket(t, A), v(10), null)
    expect(t.observe(ticket(t, A), v(8), null)).toBe('older')
    expect(t.observe(ticket(t, A), v(9), null)).toBe('older') // still below 10: 8 did not lower the mark
    expect(t.observe(ticket(t, A), v(11), null)).toBe('newer')
    expect(calls).toHaveLength(1)
  })

  it('orders by the generation number, never by the text (9 < 10)', () => {
    const { t, calls } = tracker()
    t.setOpen(A)
    calls.length = 0
    t.observe(ticket(t, A), v(9, 'f'), null)
    expect(t.observe(ticket(t, A), v(10, '0'), null)).toBe('newer')
    expect(calls).toHaveLength(1)
  })

  it('an answer with no version tells nothing', () => {
    const { t } = tracker()
    t.setOpen(A)
    t.observe(ticket(t, A), v(3), null)
    expect(t.observe(ticket(t, A), null, null)).toBe('ignored')
    expect(t.observe(ticket(t, A), v(3), null)).toBe('same')
  })

  // must-not-pass (INV-28): another workspace's answer never reaches the open one
  it('has no ticket for a workspace that is not open, and none while nothing is open', () => {
    const { t } = tracker()
    expect(t.begin(A)).toBeNull()
    t.setOpen(A)
    expect(t.begin(B)).toBeNull()
    t.setOpen(null)
    expect(t.begin(A)).toBeNull()
  })

  // must-not-pass: an answer to a request of an earlier open (A→B→A) is ignored, and every open starts afresh
  it('starts afresh at every open and ignores an answer to a request sent before it', () => {
    const { t, calls } = tracker()
    t.setOpen(A)
    t.observe(ticket(t, A), v(40), null)
    const old = ticket(t, A)
    t.setOpen(null) // the switch's screen
    t.setOpen(B)
    t.setOpen(A)
    calls.length = 0
    expect(t.observe(old, v(41), ['ws', A, 'ledger'])).toBe('ignored')
    // publish.md §3: after a purge between sessions numbers may start lower; this open takes them
    expect(t.observe(ticket(t, A), v(2), null)).toBe('first')
    expect(t.observe(ticket(t, A), v(3), null)).toBe('newer')
    expect(calls).toEqual([{ ws: A, except: null }])
  })

  it('another workspace opened without a pause between is a new open too', () => {
    const { t } = tracker()
    t.setOpen(A)
    const old = ticket(t, A)
    t.setOpen(B)
    expect(t.observe(old, v(1), null)).toBe('ignored')
  })

  it('the same workspace said open again is the same open', () => {
    const { t } = tracker()
    t.setOpen(A)
    const k = ticket(t, A)
    t.observe(k, v(7), null)
    t.setOpen(A)
    expect(t.observe(k, v(7), null)).toBe('same')
  })
})
