// [CAP-ACT-REVIEWED] [INV-22] [INV-13] What a mark says and sends (S0257; S-U2 Part A "The Activity page" Actions, D1,
// D2; B.2 item 3 "As built (S0254)"; B.5 row "Mark reviewed"): the outcome words are the server's counts, said exactly
// (`marked`, `not_marked`, `left_flagged`), with a generic cause for "could not be marked" (S0254 verifier F4); Mark
// all's body is the list's own filters with `through` the newest change on screen and `skip_flagged: true`; ⌥J's
// choice. Must not pass: "Marked" for a count the server did not answer; a left or not-marked count dropped or merged;
// the inexact cause "its review mark cannot be read"; Mark all without `skip_flagged: true`, with an outside row's id
// as `through`, or with a field the operation refuses; ⌥J landing on a reviewed or an outside row. S1015 (the broad
// review's C-5): Mark all carries every filter the list takes (less its paging), read from the contract, so it never
// marks a change the list did not show (must not pass: `key` dropped; a list filter `changes.mark_reviewed` lacks).
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

import type { ActivityRow, ListedChange } from '../../../../src/api/schemas'
import {
  markAllBody,
  markAllLabel,
  markAllOutcome,
  markOneOutcome,
  nextNotReviewed,
  shownReviewed,
} from '../../../../src/features/activity/review'

const answer = (marked: number, not_marked = 0, left_flagged = 0) => ({ marked, not_marked, left_flagged })

describe('one change (⌥R, the menu)', () => {
  it('marked: no toast, the live line says so', () => {
    expect(markOneOutcome(answer(1))).toEqual({ live: 'Marked as reviewed.', toast: null })
  })

  it('not marked: an error toast with a generic cause, never "cannot be read"', () => {
    const o = markOneOutcome(answer(0, 1))
    expect(o.live).toBeNull()
    expect(o.toast).toEqual({ tone: 'error', title: 'Could not mark this change as reviewed.', body: 'Try again.' })
  })

  it('neither count (the change was removed from Activity meanwhile): said, never "Marked"', () => {
    const o = markOneOutcome(answer(0, 0))
    expect(o.live).toBeNull()
    expect(o.toast).toEqual({
      tone: 'info',
      title: 'Not marked: this change is no longer in Activity.',
      body: undefined,
    })
  })
})

describe('Mark all', () => {
  it.each([
    [answer(35), 'success', 'Marked 35 changes as reviewed.', undefined],
    [answer(1), 'success', 'Marked 1 change as reviewed.', undefined],
    [
      answer(35, 0, 2),
      'success',
      'Marked 35 changes as reviewed.',
      '2 that broke a reconciled balance were left: review each one.',
    ],
    [
      answer(3, 0, 1),
      'success',
      'Marked 3 changes as reviewed.',
      '1 that broke a reconciled balance was left: review it.',
    ],
    [answer(35, 1), 'warning', 'Marked 35 changes as reviewed.', '1 could not be marked. Try again.'],
    [
      answer(1200, 3, 2),
      'warning',
      'Marked 1,200 changes as reviewed.',
      '2 that broke a reconciled balance were left: review each one. 3 could not be marked. Try again.',
    ],
    [
      answer(0, 0, 2),
      'info',
      'No change was marked as reviewed.',
      '2 that broke a reconciled balance were left: review each one.',
    ],
    [answer(0, 4), 'error', 'No change was marked as reviewed.', '4 could not be marked. Try again.'],
    [answer(0), 'info', 'No change was marked as reviewed.', undefined],
  ] as const)('%o → %s: %s %s', (a, tone, title, body) => {
    expect(markAllOutcome(a)).toEqual({ tone, title, body })
  })

  it('must not pass: the old, inexact cause', () => {
    for (const a of [answer(1, 1), answer(0, 1), answer(2, 3, 1)]) {
      const o = markAllOutcome(a)
      expect(`${o.title} ${o.body ?? ''}`).not.toContain('cannot be read')
    }
    const one = markOneOutcome(answer(0, 1)).toast
    expect(`${one?.title ?? ''} ${one?.body ?? ''}`).not.toContain('cannot be read')
  })

  it('the button names the list’s count', () => {
    expect(markAllLabel(37, 0)).toBe('Mark all reviewed (37)')
    expect(markAllLabel(1234, 0)).toBe('Mark all reviewed (1,234)')
    expect(markAllLabel(null, 0)).toBe('Mark all reviewed')
    // S1027 (UX-11): it counts what it marks, and says how many it leaves; with that count unknown, no number at all
    // (must not pass: the list's total, which counts the changes it leaves)
    expect(markAllLabel(5, 2)).toBe('Mark 3 reviewed (2 need a look)')
    expect(markAllLabel(1235, 1)).toBe('Mark 1,234 reviewed (1 needs a look)')
    expect(markAllLabel(5, null)).toBe('Mark all reviewed')
  })
})

// --- rows ---------------------------------------------------------------------------------------------------------
const party = { kind: 'agent', client: 'Claude Desktop', conversation: null } as unknown as ListedChange['proposer']
function changeRow(id: string, reviewed: boolean | null): ActivityRow {
  const change = {
    change_id: id,
    status: 'applied',
    code: null,
    proposer: party,
    applier: party,
    reason: null,
    summary: 'Add 1 transaction.',
    net_effect: [],
    net_effect_more: 0,
    breaks_reconciled: 0,
    entries: 1,
    reviewed,
  } as unknown as ListedChange
  return { id, at: '2026-12-02T14:32:00Z', newer: false, change, outside: null }
}
function outsideRow(id: string): ActivityRow {
  return {
    id,
    at: '2026-12-02T14:32:00Z',
    change: null,
    outside: { files: [{ path: 'main.beancount', last_change: 'c9' }], next_change: 'c1' },
  } as unknown as ActivityRow
}

describe('Mark all’s body', () => {
  const input = {
    since: '2026-11-01T00:00:00Z',
    until: '2026-12-01T00:00:00Z',
    account: 'Expenses:Food',
    account_match: 'subtree',
    kind: 'agent',
    client: 'Claude Desktop',
    reviewed: false,
    flagged: undefined,
    entry: undefined,
  }

  it('the list’s own filters, through the newest change on screen, skip_flagged true', () => {
    const rows = [outsideRow('outside-c2'), changeRow('c2', false), changeRow('c3', false)]
    expect(markAllBody(input, rows)).toEqual({
      since: '2026-11-01T00:00:00Z',
      until: '2026-12-01T00:00:00Z',
      account: 'Expenses:Food',
      account_match: 'subtree',
      kind: 'agent',
      client: 'Claude Desktop',
      reviewed: false,
      through: 'c2',
      skip_flagged: true,
    })
  })

  it('fix round 1 (verifier F4): the entry and the broken-balance filter are carried too @regression-guard', () => {
    const entry = 'a'.repeat(64)
    expect(markAllBody({ reviewed: false, entry, flagged: true }, [changeRow('c1', false)])).toEqual({
      reviewed: false,
      entry,
      flagged: true,
      through: 'c1',
      skip_flagged: true,
    })
  })

  it('must not pass: a field the operation refuses (the page’s cursor or limit), or an outside row as through', () => {
    const body = markAllBody({ ...input, cursor: 'x', limit: 100, sort: 'at' }, [changeRow('c7', false)])
    expect(body).not.toBeNull()
    expect(Object.keys(body ?? {})).not.toContain('cursor')
    expect(Object.keys(body ?? {})).not.toContain('limit')
    expect(Object.keys(body ?? {})).not.toContain('sort')
    expect(markAllBody(input, [outsideRow('outside-c1')])).toBeNull()
    expect(markAllBody(input, [])).toBeNull()
  })
})

describe('S1015 (C-5): Mark all covers exactly what the list shows', () => {
  interface Contract {
    paths: Record<string, { get?: { parameters?: { name: string; in: string }[] } }>
    components: { schemas: Record<string, { properties?: Record<string, unknown> }> }
  }
  const contract = JSON.parse(
    readFileSync(resolve(import.meta.dirname, '../../../../../contracts/openapi.json'), 'utf8'),
  ) as Contract
  const PAGING = ['cursor', 'limit']
  const listFilters = (contract.paths['/api/w/{ws}/ops/changes.list']?.get?.parameters ?? [])
    .filter((p) => p.in === 'query' && !PAGING.includes(p.name))
    .map((p) => p.name)
    .sort()
  const markFields = Object.keys(contract.components.schemas['MarkReviewed']?.properties ?? {})

  it('the contract: every filter of the list is a field of the mark (else Mark all would mark more than it shows) @regression-guard', () => {
    expect(listFilters.length).toBeGreaterThanOrEqual(10)
    expect(listFilters.filter((n) => !markFields.includes(n))).toEqual([])
  })

  it('must not pass: a filter of the list left out of Mark all’s body (`key`, BL-1006’s Who by key)', () => {
    const rows = [changeRow('c1', false)]
    const value = (name: string): unknown =>
      ({ reviewed: false, flagged: true, account_match: 'subtree', kind: 'agent', entry: 'a'.repeat(64) })[name] ??
      `v-${name}`
    for (const name of listFilters) {
      const body = markAllBody({ [name]: value(name) }, rows) as Readonly<Record<string, unknown>> | null
      expect([name, body?.[name]]).toEqual([name, value(name)])
    }
    expect(markAllBody({ key: 'AbCdEfGhIjK' }, rows)).toEqual({
      key: 'AbCdEfGhIjK',
      through: 'c1',
      skip_flagged: true,
    })
  })
})

describe('⌥J: the next change not reviewed', () => {
  const rows = [
    changeRow('c1', true),
    changeRow('c2', false),
    outsideRow('outside-c2'),
    changeRow('c3', true),
    changeRow('c4', null),
    changeRow('c5', false),
  ]
  const none = new Map<string, number>()

  it('the next after the active row, a mark that cannot be read counting as not reviewed', () => {
    expect(nextNotReviewed(rows, 'c2', none, 0)).toBe('c4')
    expect(nextNotReviewed(rows, 'c4', none, 0)).toBe('c5')
  })

  it('wraps to the top; from no active row starts at the top', () => {
    expect(nextNotReviewed(rows, 'c5', none, 0)).toBe('c2')
    expect(nextNotReviewed(rows, null, none, 0)).toBe('c2')
  })

  it('a change marked here since the list was read counts as reviewed; a newer read wins again', () => {
    const marked = new Map([['c4', 2000]])
    expect(nextNotReviewed(rows, 'c2', marked, 1000)).toBe('c5')
    expect(shownReviewed(rows[4]?.change ?? null, marked, 1000)).toBe(true)
    // the list was read after the mark: the server's word is the truth
    expect(shownReviewed(rows[4]?.change ?? null, marked, 3000)).toBeNull()
    expect(nextNotReviewed(rows, 'c2', marked, 3000)).toBe('c4')
  })

  it('none: null (never the active row itself, never a reviewed or outside row)', () => {
    const done = [changeRow('c1', true), outsideRow('outside-c1'), changeRow('c2', false)]
    expect(nextNotReviewed(done, 'c2', none, 0)).toBeNull()
    expect(nextNotReviewed([changeRow('c1', true), outsideRow('o')], null, none, 0)).toBeNull()
  })
})
