// [CAP-AI-PROPOSALS] A change's transactions as table blocks (S0263, S-U2 Part A "ChangeView" item 5; boards 2, 4, 6):
// grouped Added, Changed, Removed, each group in the server's order (never sorted), old values kept beside the new,
// postings paired by place, a removed transaction struck whole. Invented entries (INV-23).
import { describe, expect, it } from 'vitest'

import { entryBlocks, groupCounts, groupOfRow } from '../../../../src/components/app/change/changeEntries'
import type { ShownEntry, ShownOld, ShownPosting } from '../../../../src/components/app/change/types'
import { parseMoney, type Money } from '../../../../src/domain/money'

const m = (wire: string): Money => {
  const v = parseMoney(wire)
  if (v === null) throw new TypeError(wire)
  return v
}
const post = (account: string, amount: string | null, commodity = 'EUR'): ShownPosting => ({
  account,
  amount: amount === null ? null : m(amount),
  commodity,
})
const NO_OLD: ShownOld = {
  changed: [],
  date: null,
  flag: null,
  payee: null,
  narration: null,
  tags: null,
  links: null,
  postings: null,
}
const entry = (over: Partial<ShownEntry> = {}): ShownEntry => ({
  change: 'added',
  key_digest: 'd',
  date: '2026-11-28',
  flag: '*',
  payee: 'Market Hall',
  narration: 'Weekly shop',
  tags: [],
  links: [],
  postings: [post('Expenses:Food:Groceries', '70.00'), post('Liabilities:Card', '-70.00')],
  old: null,
  ...over,
})

describe('[CAP-AI-PROPOSALS] entry blocks', () => {
  it('groups Added, Changed, Removed and keeps the server order inside each (no sort)', () => {
    const entries = [
      entry({ change: 'removed', payee: 'R1' }),
      entry({ change: 'added', payee: 'Zeta' }),
      entry({ change: 'changed', payee: 'C1' }),
      entry({ change: 'added', payee: 'Alpha' }),
    ]
    const blocks = entryBlocks(entries)
    // must-not-pass: Alpha before Zeta (a sort), or a group split in two runs
    expect(blocks.map((b) => [b.block.n, b.block.group, b.block.payee.now])).toEqual([
      [1, 'added', 'Zeta'],
      [2, 'added', 'Alpha'],
      [3, 'changed', 'C1'],
      [4, 'removed', 'R1'],
    ])
    expect(new Set(blocks.map((b) => b.id)).size).toBe(4)
    const counts = groupCounts(entries)
    expect(counts).toEqual({ added: 2, changed: 1, removed: 1 })
    const [first, , , last] = blocks
    if (first === undefined || last === undefined) throw new Error('blocks missing')
    expect(groupOfRow(counts)(first.block)).toEqual({ id: 'added', label: 'Added', count: 2 })
    expect(groupOfRow(counts)(last.block)).toEqual({ id: 'removed', label: 'Removed', count: 1 })
  })

  it('an added entry has no old values; one line per posting', () => {
    const [b] = entryBlocks([entry()])
    expect(b?.block.date).toEqual({ now: '2026-11-28', old: null })
    expect(b?.block.removed).toBe(false)
    expect(b?.lines.map((l) => [l.account.now, l.amount.now, l.amount.old, l.gone])).toEqual([
      ['Expenses:Food:Groceries', '70.00', null, false],
      ['Liabilities:Card', '-70.00', null, false],
    ])
  })

  it('a changed payee and amount keep their earlier values (board 4, board 6)', () => {
    const old: ShownOld = {
      ...NO_OLD,
      changed: ['payee', 'postings'],
      payee: 'Green Grocr',
      postings: [post('Expenses:Food:Groceries', '45.00'), post('Liabilities:Card', '-45.00')],
    }
    const e = entry({
      change: 'changed',
      payee: 'Green Grocer',
      postings: [post('Expenses:Food:Groceries', '105.00'), post('Liabilities:Card', '-105.00')],
      old,
    })
    const [b] = entryBlocks([e])
    expect(b?.block.payee).toEqual({ now: 'Green Grocer', old: { value: 'Green Grocr' } })
    // a field the change did not name stays as it is, whatever `old` holds for it
    expect(b?.block.narration).toEqual({ now: 'Weekly shop', old: null })
    expect(b?.lines.map((l) => [l.amount.now, l.amount.old])).toEqual([
      ['105.00', { value: '45.00' }],
      ['-105.00', { value: '-45.00' }],
    ])
    expect(b?.lines[0]?.account).toEqual({ now: 'Expenses:Food:Groceries', old: null })
  })

  it('a payee that was none reads as changed from empty', () => {
    const e = entry({ change: 'changed', payee: 'Bakery', old: { ...NO_OLD, changed: ['payee'], payee: null } })
    expect(entryBlocks([e])[0]?.block.payee).toEqual({ now: 'Bakery', old: { value: '' } })
  })

  it('a posting taken away is a struck line of its own; a new one has no old value', () => {
    const old: ShownOld = {
      ...NO_OLD,
      changed: ['postings'],
      postings: [post('Expenses:Food', '10.00'), post('Expenses:Fees', '1.00'), post('Assets:Cash', '-11.00')],
    }
    const fewer = entry({
      change: 'changed',
      postings: [post('Expenses:Food', '10.00'), post('Assets:Cash', '-10.00')],
      old,
    })
    const lines = entryBlocks([fewer])[0]?.lines ?? []
    expect(lines.map((l) => [l.account.now, l.account.old?.value ?? null, l.gone])).toEqual([
      ['Expenses:Food', null, false],
      ['Assets:Cash', 'Expenses:Fees', false],
      ['Assets:Cash', null, true],
    ])
  })

  it('a removed entry is struck whole', () => {
    const [b] = entryBlocks([entry({ change: 'removed' })])
    expect(b?.block.removed).toBe(true)
  })

  it('tags, links and a flag other than * under the narration; a changed flag keeps its old text', () => {
    const plain = entryBlocks([entry({ tags: ['trip'], links: ['inv-7'] })])[0]?.block.meta
    expect(plain).toEqual({ now: '#trip ^inv-7', old: null })
    const flagged = entryBlocks([
      entry({ change: 'changed', flag: '!', old: { ...NO_OLD, changed: ['flag'], flag: '*' } }),
    ])[0]?.block.meta
    expect(flagged).toEqual({ now: '!', old: { value: '' } })
  })
})
