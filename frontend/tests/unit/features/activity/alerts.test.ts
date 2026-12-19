// [CAP-ACT-REVIEWED] [CAP-NOTIFY-SERVER] [INV-22] The band's and the bell's words for AI changes that broke a
// reconciled balance (S0257; S1015: the broad review's R-1/C-1; S-U2 Part A "The band and the bell", board 1; ADR-0073
// decision 3, ADR-0076 decision 4; B.5 row "Band and bell"): the window tells every change of the server's flagged
// answer (`changes.list` with `flagged: true, reviewed: false`, the server's `flagged_of`) and judges none itself; one
// change says who, when, its state when it is not plainly saved, and each broken balance in the server's numbers; two
// or more are counted by the server's `total_changes`. Must not pass: a change of the answer left out (one whose save
// cannot be told, one still saving, one an AI undid, one that cannot tell whether undone, the AI Assistant's); the
// page's length counted in place of the server's total; an undone or cannot-tell change told with no word of its
// state; a sum or a rounding of the server's amounts; a claimed name drawn as the window's.
import { describe, expect, it } from 'vitest'

import type { ActivityPageAnswer, ActivityRow, ListedChange, RecordedBreak } from '../../../../src/api/schemas'
import { ALERT_TITLE, alertView, flaggedChanges, IF_SAVED_TITLE } from '../../../../src/features/activity/alerts'

const ZONE = 'Europe/Amsterdam'
type Party = ListedChange['proposer']
const agent = (name: string) => ({ kind: 'agent', client: name, conversation: null }) as unknown as Party
const window_ = { kind: 'window', client: null, conversation: null } as unknown as Party
const assistant = { kind: 'assistant', client: null, conversation: null } as unknown as Party

function row(id: string, over: Partial<ListedChange> = {}, at = '2026-12-02T13:32:00Z'): ActivityRow {
  const change = {
    change_id: id,
    status: 'applied',
    code: null,
    proposer: agent('Claude Desktop'),
    applier: agent('Claude Desktop'),
    reason: null,
    summary: 'Add 3 transactions dated 2026-11-28 to 2026-11-30.',
    net_effect: [],
    net_effect_more: 0,
    breaks_reconciled: 1,
    entries: 3,
    reviewed: false,
    undone: false,
    undone_by: null,
    undo_refused: null,
    ...over,
  } as unknown as ListedChange
  return { id, at, newer: false, change, outside: null }
}
const brk = (account: string, off_by: string | null, commodity = 'EUR') =>
  ({
    key: 'k',
    account,
    date: '2026-12-01',
    commodity,
    expected: null,
    actual: null,
    off_by,
  }) as unknown as RecordedBreak

/** The server's answer to the band's read: these rows, and `total` changes in all (default: the rows' count). */
function answer(rows: readonly ActivityRow[], total = rows.length): ActivityPageAnswer {
  return {
    items: [...rows],
    next_cursor: null,
    prev_cursor: null,
    total,
    total_changes: total,
    set_aside: 0,
    clients: [],
    clients_more: 0,
  }
}
/** The view of the server's answer of `rows`. */
const told = (rows: readonly ActivityRow[], total?: number) => flaggedChanges(answer(rows, total))

describe('which changes count: every one the server flags (S1015, R-1)', () => {
  it('an agent’s saved change, and one whose review mark cannot be read', () => {
    const v = told([row('a'), row('b', { reviewed: null })])
    expect(v.changes.map((c) => c.change_id)).toEqual(['a', 'b'])
    expect(v.total).toBe(2)
  })

  it('must not pass: a change the server flags left out (cannot tell, saving, undone by an AI, the Assistant’s)', () => {
    // S0288 (INV-22): a save that cannot be told stays flagged; S0310 (BL-0525): only a person's undo clears it, so an
    // AI's undo of its own change leaves it in the answer; C-16: the AI Assistant's change is an AI's change too
    const rows = [
      row('u', { status: 'unknown' }),
      row('p', { status: 'pending' }),
      row('q', { status: 'queued' }),
      row('d', { undone: true, undone_by: 'u1', undo_refused: 'undone' }),
      row('m', { undone: null }),
      row('s', { proposer: assistant, applier: assistant }),
      row('k', { proposer: window_, applier: agent('Claude Desktop') }),
    ]
    expect(told(rows).changes.map((c) => c.change_id)).toEqual(['u', 'p', 'q', 'd', 'm', 's', 'k'])
  })

  it('the server’s order is kept; an outside row (never in the flagged answer) is skipped', () => {
    const outside = {
      id: 'outside-a',
      at: '2026-12-02T13:32:00Z',
      change: null,
      outside: { files: [], next_change: 'a' },
      newer: false,
    } as unknown as ActivityRow
    expect(told([row('b'), outside, row('a')]).changes.map((c) => c.change_id)).toEqual(['b', 'a'])
  })

  it('C-15: must not pass: the page’s length counted in place of the server’s total', () => {
    const rows = Array.from({ length: 3 }, (_, i) => row(`c${String(i)}`))
    const v = alertView(told(rows, 1204), ZONE, null)
    expect(v.band).toEqual({
      title: '1,204 AI changes broke, or may have broken, reconciled balances.',
      body: '',
      changeId: null,
    })
    expect(v.entries).toHaveLength(3)
  })
})

describe('the band and the bell', () => {
  it('nothing to tell: no band, no entries', () => {
    expect(alertView(told([]), ZONE, null)).toEqual({ band: null, entries: [] })
  })

  it('one change: who, when (the computer’s time), each broken balance as the change the ledger needs (BL-0520)', () => {
    const v = alertView(told([row('a')]), ZONE, [brk('Liabilities:Shop', '-100.35')])
    expect(v.band).toEqual({
      title: ALERT_TITLE,
      body:
        // S1027 (UX-12): who and when end with a full stop; one colon in the balance's part
        'Claude Desktop (agent), 2026-12-02 14:32. Liabilities:Shop at the end of 2026-11-30: after this change your ' +
        'ledger would need +100.35 EUR to agree.',
      changeId: 'a', // S0263 (BL-0448): its Review opens this change's page
    })
    expect(v.entries).toEqual([
      {
        changeId: 'a',
        title: ALERT_TITLE,
        body: 'Claude Desktop (agent), 2026-12-02 14:32: Add 3 transactions dated 2026-11-28 to 2026-11-30.',
      },
    ])
  })

  it('several balances of one change, a positive off-by, lakh grouping, and one Beancount may have rounded', () => {
    const v = alertView(told([row('a', { breaks_reconciled: 3 })]), ZONE, [
      brk('Assets:Cash:Main', '1234.50', 'EUR'),
      brk('Assets:Cash:Spare', '-123456.00', 'INR'),
      brk('Liabilities:Shop', null),
      brk('Income:Other', '-4.20', 'EUR'),
    ])
    // must not pass: the server's off_by sign kept (after − statement), a magnitude with no sign, or a kind's words
    expect(v.band?.body).toBe(
      'Claude Desktop (agent), 2026-12-02 14:32. Assets:Cash:Main at the end of 2026-11-30: after this change your ' +
        'ledger would need −1,234.50 EUR to agree; Assets:Cash:Spare at the end of 2026-11-30: after this change ' +
        'your ledger would need +1,23,456.00 INR to agree; Liabilities:Shop at the end of 2026-11-30: after this ' +
        'change your ledger no longer agrees with the statement; Income:Other at the end of 2026-11-30: after this ' +
        'change your ledger would need +4.20 EUR to agree.',
    )
  })

  it('one change whose broken balances were not read (the read failed or the record holds none): who and when only', () => {
    expect(alertView(told([row('a')]), ZONE, null).band?.body).toBe('Claude Desktop (agent), 2026-12-02 14:32.')
    expect(alertView(told([row('a')]), ZONE, []).band?.body).toBe('Claude Desktop (agent), 2026-12-02 14:32.')
  })

  it('two or more: counted, one entry each', () => {
    const v = alertView(told([row('a'), row('b', {}, '2026-12-01T08:00:00Z')]), ZONE, null)
    expect(v.band).toEqual({ title: '2 AI changes broke reconciled balances.', body: '', changeId: null })
    expect(v.entries.map((e) => e.changeId)).toEqual(['a', 'b'])
    expect(v.entries[1]?.body).toBe(
      'Claude Desktop (agent), 2026-12-01 09:00: Add 3 transactions dated 2026-11-28 to 2026-11-30.',
    )
  })

  it('S1015 (D3): the title covers an AI app and the AI Assistant (conventions §1: “an AI”)', () => {
    expect(ALERT_TITLE).toBe('An AI’s change broke a reconciled balance.')
    const v = alertView(told([row('s', { proposer: assistant, applier: assistant })]), ZONE, null)
    expect(v.band).toEqual({ title: ALERT_TITLE, body: 'AI Assistant, 2026-12-02 14:32.', changeId: 's' })
  })

  it('S1015 (D4, INV-22): must not pass: a change not plainly saved told with no word of its state', () => {
    const view = (over: Partial<ListedChange>) =>
      alertView(told([row('a', over)]), ZONE, [brk('Liabilities:Shop', '-100.35')])
    // the Status column's own words (`rows.ts` `markers`), after the time, in the band and in the bell
    expect(view({ status: 'unknown' }).band?.body).toMatch(
      /^Claude Desktop \(agent\), 2026-12-02 14:32 \(Cannot tell whether it was saved\)\. /,
    )
    expect(view({ status: 'pending' }).band?.body).toMatch(/^Claude Desktop \(agent\), 2026-12-02 14:32 \(Saving\)\. /)
    expect(view({ status: 'queued' }).band?.body).toMatch(/^Claude Desktop \(agent\), 2026-12-02 14:32 \(Saving\)\. /)
    const undone = view({ undone: true, undone_by: 'u1', undo_refused: 'undone' })
    expect(undone.band?.body).toMatch(/^Claude Desktop \(agent\), 2026-12-02 14:32 \(Undone\)\. /)
    expect(undone.entries[0]?.body).toBe(
      'Claude Desktop (agent), 2026-12-02 14:32 (Undone): Add 3 transactions dated 2026-11-28 to 2026-11-30.',
    )
    expect(view({ undone: null }).band?.body).toMatch(
      /^Claude Desktop \(agent\), 2026-12-02 14:32 \(Cannot tell whether undone\)\. /,
    )
    expect(view({}).band?.body).toMatch(/^Claude Desktop \(agent\), 2026-12-02 14:32\. Liabilities:Shop /)
  })

  it('S1015 fix round 1 (V-1, INV-22): must not pass: a line that is false for the change’s state', () => {
    const view = (over: Partial<ListedChange>, b = brk('Liabilities:Shop', '-100.35')) =>
      alertView(told([row('a', over)]), ZONE, [b])
    // saved: it broke the balance; the figure is anchored "after this change" (balanceWords: never "now")
    const saved = view({})
    expect(saved.band?.title).toBe('An AI’s change broke a reconciled balance.')
    expect(saved.band?.body).toContain(': after this change your ledger would need +100.35 EUR to agree.')
    // cannot tell or still saving: conditional, as the change's page says ("If this change was saved, …")
    for (const status of ['unknown', 'pending', 'queued'] as const) {
      const v = view({ status })
      expect(v.band?.title).toBe(IF_SAVED_TITLE)
      expect(IF_SAVED_TITLE).toBe('If an AI’s change was saved, it broke a reconciled balance.')
      expect(v.entries[0]?.title).toBe(IF_SAVED_TITLE)
      expect(v.band?.body).toContain(': after this change your ledger would need +100.35 EUR to agree.')
    }
    // undone by an AI, or cannot tell whether undone: it broke the balance, its state is said, and no gap is told as
    // if the ledger still had it (the undo may have put it back)
    for (const over of [{ undone: true, undone_by: 'u1', undo_refused: 'undone' as const }, { undone: null }]) {
      for (const b of [brk('Liabilities:Shop', '-100.35'), brk('Liabilities:Shop', null)]) {
        const v = view(over, b)
        expect(v.band?.title).toBe(ALERT_TITLE)
        expect(v.band?.body).toMatch(/\. Liabilities:Shop at the end of 2026-11-30\.$/)
        expect(v.band?.body).not.toMatch(/would need|no longer agrees/)
      }
    }
  })

  it('S1015 fix round 1: several, any not plainly saved (or more than the page): "broke, or may have broken"', () => {
    const all = told([row('a'), row('b', { undone: true, undone_by: 'u1', undo_refused: 'undone' })])
    expect(alertView(all, ZONE, null).band?.title).toBe('2 AI changes broke reconciled balances.')
    const mixed = told([row('a'), row('b', { status: 'unknown' })])
    expect(alertView(mixed, ZONE, null).band?.title).toBe(
      '2 AI changes broke, or may have broken, reconciled balances.',
    )
    // the server counts more than the page holds: the rest's states are not read
    expect(alertView(told([row('a'), row('b')], 3), ZONE, null).band?.title).toBe(
      '3 AI changes broke, or may have broken, reconciled balances.',
    )
  })

  it('S1015 fix round 1: a bell entry first told as “(Saving)” stays true whatever happens next (history)', () => {
    // the bell notifies a change once and keeps its words: they must hold if it is then saved, not saved or undone
    const [entry] = alertView(told([row('a', { status: 'pending' })]), ZONE, null).entries
    expect(entry?.title).toBe('If an AI’s change was saved, it broke a reconciled balance.')
    expect(entry?.body).toBe(
      'Claude Desktop (agent), 2026-12-02 14:32 (Saving): Add 3 transactions dated 2026-11-28 to 2026-11-30.',
    )
    expect(`${entry?.title ?? ''} ${entry?.body ?? ''}`).not.toMatch(/\bnow\b|\bneeds\b|\bis broken\b/)
  })

  it('must not pass: an agent named "You" read as the window', () => {
    const v = alertView(told([row('a', { proposer: agent('You'), applier: agent('You') })]), ZONE, null)
    expect(v.band?.body).toBe('You (agent), 2026-12-02 14:32.')
  })
})
