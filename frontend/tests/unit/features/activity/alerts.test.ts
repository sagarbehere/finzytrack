// [CAP-ACT-REVIEWED] [CAP-NOTIFY-SERVER] [INV-22] The band's and the bell's words for agent changes that broke a
// reconciled balance (S0257; S-U2 Part A "The band and the bell", board 1; ADR-0073 decision 3; B.5 row "Band and
// bell"): only an agent's saved change that breaks one and is not reviewed counts; one change says who, when and each
// broken balance's account and off-by in the server's numbers; two or more are counted. Must not pass: a line for a
// window or assistant change, a reviewed one, one not saved or one that cannot be told; a sum or a rounding of the
// server's amounts; a claimed name drawn as the window's.
import { describe, expect, it } from 'vitest'

import type { ActivityRow, ListedChange, RecordedBreak } from '../../../../src/api/schemas'
import { ALERT_TITLE, alertView, flaggedAgentChanges } from '../../../../src/features/activity/alerts'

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

describe('which changes count', () => {
  it('an agent’s saved change that breaks a reconciled balance and is not reviewed (or whose mark cannot be read)', () => {
    const rows = [row('a'), row('b', { reviewed: null })]
    expect(flaggedAgentChanges(rows).map((c) => c.change_id)).toEqual(['a', 'b'])
  })

  it('must not pass: window, assistant, reviewed, not saved, cannot tell, saving, unflagged, unchecked, outside rows', () => {
    const rows = [
      row('w', { proposer: window_, applier: window_ }),
      row('s', { proposer: assistant, applier: assistant }),
      row('r', { reviewed: true }),
      row('n', { status: 'not_applied' }),
      row('u', { status: 'unknown' }),
      row('p', { status: 'pending' }),
      row('q', { status: 'queued' }),
      row('z', { breaks_reconciled: 0 }),
      row('x', { breaks_reconciled: null }),
      {
        id: 'outside-a',
        at: '2026-12-02T13:32:00Z',
        change: null,
        outside: { files: [], next_change: 'a' },
      } as unknown as ActivityRow,
    ]
    expect(flaggedAgentChanges(rows)).toEqual([])
  })

  it('S0280: must not pass: an undone change is still told (the band leaves on undo; Part A, the band and the bell)', () => {
    const rows = [row('a', { undone: true, undone_by: 'u1', undo_refused: 'undone' }), row('b', { undone: null })]
    // undone: gone; cannot tell whether undone: still told (its balance may still be broken)
    expect(flaggedAgentChanges(rows).map((c) => c.change_id)).toEqual(['b'])
  })
})

describe('the band and the bell', () => {
  it('nothing to tell: no band, no entries', () => {
    expect(alertView([], ZONE, null)).toEqual({ band: null, entries: [] })
  })

  it('one change: who, when (the computer’s time), each broken balance as the change the ledger needs (BL-0520)', () => {
    const v = alertView(flaggedAgentChanges([row('a')]), ZONE, [brk('Liabilities:Shop', '-100.35')])
    expect(v.band).toEqual({
      title: ALERT_TITLE,
      body:
        'Claude Desktop (agent), 2026-12-02 14:32: Liabilities:Shop at the end of 2026-11-30: to agree, your ledger ' +
        'would need +100.35 EUR.',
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
    const v = alertView(flaggedAgentChanges([row('a', { breaks_reconciled: 3 })]), ZONE, [
      brk('Assets:Cash:Main', '1234.50', 'EUR'),
      brk('Assets:Cash:Spare', '-123456.00', 'INR'),
      brk('Liabilities:Shop', null),
      brk('Income:Other', '-4.20', 'EUR'),
    ])
    // must not pass: the server's off_by sign kept (after − statement), a magnitude with no sign, or a kind's words
    expect(v.band?.body).toBe(
      'Claude Desktop (agent), 2026-12-02 14:32: Assets:Cash:Main at the end of 2026-11-30: to agree, your ledger ' +
        'would need −1,234.50 EUR; Assets:Cash:Spare at the end of 2026-11-30: to agree, your ledger would need ' +
        '+1,23,456.00 INR; Liabilities:Shop at the end of 2026-11-30: your ledger no longer agrees with the statement; ' +
        'Income:Other at the end of 2026-11-30: to agree, your ledger would need +4.20 EUR.',
    )
  })

  it('one change whose broken balances were not read (the read failed or the record holds none): who and when only', () => {
    expect(alertView(flaggedAgentChanges([row('a')]), ZONE, null).band?.body).toBe(
      'Claude Desktop (agent), 2026-12-02 14:32.',
    )
    expect(alertView(flaggedAgentChanges([row('a')]), ZONE, []).band?.body).toBe(
      'Claude Desktop (agent), 2026-12-02 14:32.',
    )
  })

  it('two or more: counted, one entry each', () => {
    const v = alertView(flaggedAgentChanges([row('a'), row('b', {}, '2026-12-01T08:00:00Z')]), ZONE, null)
    expect(v.band).toEqual({ title: '2 agent changes broke reconciled balances.', body: '', changeId: null })
    expect(v.entries.map((e) => e.changeId)).toEqual(['a', 'b'])
    expect(v.entries[1]?.body).toBe(
      'Claude Desktop (agent), 2026-12-01 09:00: Add 3 transactions dated 2026-11-28 to 2026-11-30.',
    )
  })

  it('must not pass: an agent named "You" read as the window', () => {
    const v = alertView(flaggedAgentChanges([row('a', { proposer: agent('You'), applier: agent('You') })]), ZONE, null)
    expect(v.band?.body).toBe('You (agent), 2026-12-02 14:32.')
  })
})
