// [CAP-TXN-MODIFIED] [CAP-TXN-SAVE] [INV-22] The page's rows with the draft on them (S1067, A-transactions TS19a;
// `rows.ts`), Show changes' old and new (R2-T25, R2-D34: "<column>: <new>, was <old>", "(empty)" for an empty side),
// the rows a save sent (BL-1165), the closed mark (BL-1157), the hidden draft rows' count from the server's answer
// (R2-D8; `saveWords.hiddenCount`) and the deleted count in the saved toast (Δ10; `reviewWords.savedToast`). The
// oracle is Part A's text and B.2.3's view rules, written here; each must-not-pass beside its must-pass (EP-29).
// Invented data (INV-23).
import { describe, expect, it } from 'vitest'

import type { TransactionItem } from '../../../../src/api/schemas'
import { changedWords } from '../../../../src/components/app/table/changedWords'
import { savedToast } from '../../../../src/features/changes/reviewWords'
import {
  addHandStep,
  EMPTY_DRAFT,
  type Draft,
  type HandAction,
} from '../../../../src/features/transactions/draft/draft'
import { LOCKED } from '../../../../src/features/transactions/draft/keptStore'
import { barWords, hiddenCount } from '../../../../src/features/transactions/draft/saveWords'
import { viewOf } from '../../../../src/features/transactions/draft/view'
import {
  closedMark,
  draftTargets,
  EMPTY_SIDE,
  linesOf,
  lockedRows,
  oldOf,
  rowMaker,
  type TxnRow,
} from '../../../../src/features/transactions/rows'
import { rowMarks } from '../../../../src/features/transactions/status'
import { blockId } from '../../../../src/features/transactions/view'
import { entry, proposal } from '../changes/proposalFixtures'
import { block, line, nowhere } from './draft/blocks'

let n = 0
function step(d: Draft, b: TransactionItem, action: HandAction): Draft {
  n += 1
  const made = addHandStep(d, {
    id: `s${String(n)}.0`,
    label: 'x',
    blocks: [b],
    action,
    onScreen: () => true,
    ambiguous: nowhere,
  })
  if (!made.ok) throw new Error(made.why)
  return made.draft
}
const row = (b: TransactionItem, d: Draft, changes = false): TxnRow => ({
  n: 1,
  item: b,
  view: viewOf(b, d),
  locked: null,
  showChanges: changes,
})

describe('[CAP-TXN-MODIFIED] the rows the grid draws', () => {
  it('a row with no step draws the list’s booked lines; an edited row its written lines and the added ones', () => {
    const b = block(1)
    expect(linesOf(row(b, EMPTY_DRAFT)).map((l) => [l.account, l.amount, l.path])).toEqual([
      ['Expenses:Uncategorized', '10.00', null],
      ['Assets:Bank', '-10.00', null],
    ])
    const d = step(EMPTY_DRAFT, b, {
      kind: 'posting_add',
      posting: { account: 'Expenses:Tips', units: '1.00', commodity: 'EUR' },
    })
    const lines = linesOf(row(b, d))
    expect(lines.map((l) => [l.account, l.amount, l.path, l.added])).toEqual([
      ['Expenses:Uncategorized', '10.00', 'posting:0', null],
      ['Assets:Bank', '-10.00', 'posting:1', null],
      ['Expenses:Tips', '1.00', 'posting:+0', 0],
    ])
    expect(lines.every((l) => l.booked === null)).toBe(true) // an edited row: written parts only (S1059)
  })
  it('with Show changes on, a removed line is drawn, struck, at its place; with it off, it is not', () => {
    const b = block(1)
    const d = step(EMPTY_DRAFT, b, { kind: 'posting_remove', source_index: 0 })
    expect(linesOf(row(b, d)).map((l) => l.account)).toEqual(['Assets:Bank'])
    const shown = linesOf(row(b, d, true))
    expect(shown.map((l) => [l.account, l.removed])).toEqual([
      ['Expenses:Uncategorized', true],
      ['Assets:Bank', false],
    ])
  })
  it('a units cleared by a step is not drawn as a figure (Beancount works it out at save)', () => {
    const b = block(1)
    const d = step(EMPTY_DRAFT, b, { kind: 'posting', source_index: 1, set: {}, clear: ['units', 'commodity'] })
    const l = linesOf(row(b, d))[1]
    expect(l?.amount).toBeNull()
    expect(l?.auto).toBe(true)
  })
})

describe('[CAP-TXN-MODIFIED] Show changes: the old value as written (R2-T25, R2-D34)', () => {
  it('each changed cell’s old value; an unchanged cell has none', () => {
    const b = block(1)
    let d = step(EMPTY_DRAFT, b, { kind: 'set', field: 'payee', value: 'Corner Bakery' })
    d = step(d, b, { kind: 'posting', source_index: 0, set: { account: 'Expenses:Food', units: '12.50' } })
    const r = row(b, d, true)
    const lines = linesOf(r)
    expect(oldOf(r, undefined, 'payee')).toBe('Café Roma')
    expect(oldOf(r, undefined, 'narration')).toBeNull()
    expect(oldOf(r, lines[0], 'account')).toBe('Expenses:Uncategorized')
    expect(oldOf(r, lines[0], 'amount')).toBe('10.00')
    expect(oldOf(r, lines[0], 'currency')).toBeNull()
    expect(oldOf(r, lines[1], 'account')).toBeNull()
  })
  it('as written: 1.50 set over 1.5 is a change; the same text is not', () => {
    const b = block(1, { postings: [line({ amount: '1.5' }), line({ source_index: 1, amount: '-1.5' })] })
    const same = step(EMPTY_DRAFT, b, { kind: 'posting', source_index: 0, set: { units: '1.5' } })
    expect(oldOf(row(b, same, true), linesOf(row(b, same, true))[0], 'amount')).toBeNull()
    const longer = step(EMPTY_DRAFT, b, { kind: 'posting', source_index: 0, set: { units: '1.50' } })
    expect(oldOf(row(b, longer, true), linesOf(row(b, longer, true))[0], 'amount')).toBe('1.5')
  })
  it('an emptied side reads "(empty)"; an added line’s cells were empty; tags and links read as written', () => {
    const b = block(1)
    let d = step(EMPTY_DRAFT, b, { kind: 'set', field: 'payee', value: null })
    d = step(d, b, { kind: 'set', field: 'links', value: ['inv-12'] })
    d = step(d, b, { kind: 'posting_add', posting: { account: 'Expenses:Tips' } })
    const r = row(b, d, true)
    expect(oldOf(r, undefined, 'payee')).toBe('Café Roma')
    expect(oldOf(r, undefined, 'tags')).toBe('#food')
    const added = linesOf(r).find((l) => l.added !== null)
    expect(oldOf(r, added, 'account')).toBe(EMPTY_SIDE)
    expect(oldOf(r, added, 'cost')).toBeNull()
  })
  it('must not pass: a row with no step, or a deleted row, has no old value', () => {
    const b = block(1)
    expect(oldOf(row(b, EMPTY_DRAFT, true), undefined, 'payee')).toBeNull()
    const d = step(step(EMPTY_DRAFT, b, { kind: 'set', field: 'payee', value: 'X' }), b, { kind: 'delete' })
    expect(oldOf(row(b, d, true), undefined, 'payee')).toBeNull()
  })
  it('R2-D34: the cell’s words say both, never the strike alone', () => {
    expect(changedWords('Payee', 'Corner Bakery', 'Corner Bkry')).toBe('Payee: Corner Bakery, was Corner Bkry')
    expect(changedWords('Payee', '', 'Corner Bkry')).toBe('Payee: (empty), was Corner Bkry')
    expect(changedWords('Account', 'Expenses:Tips', '')).toBe('Account: Expenses:Tips, was (empty)')
  })
})

describe('[CAP-TXN-MODIFIED] the Status column’s draft marks (verifier round 1, V3: M15)', () => {
  const kinds = (b: TransactionItem, d: Draft) => rowMarks(row(b, d)).map((m) => m.kind)
  it('a row with a step that changes it is marked changed; a deleted row is marked deleted', () => {
    const b = block(1)
    expect(kinds(b, step(EMPTY_DRAFT, b, { kind: 'set', field: 'payee', value: 'Riverside Deli' }))).toEqual([
      'changed',
    ])
    expect(kinds(b, step(EMPTY_DRAFT, b, { kind: 'delete' }))).toEqual(['deleted'])
  })
  it('must not pass: a row whose steps leave it as it was (a delete, then Keep) marked changed', () => {
    const b = block(1)
    const d = step(step(EMPTY_DRAFT, b, { kind: 'delete' }), b, { kind: 'keep' })
    expect(kinds(b, d)).toEqual([])
    expect(kinds(b, EMPTY_DRAFT)).toEqual([])
  })
})

describe('[CAP-TXN-SAVE] the rows a save sent (BL-1165)', () => {
  it('every target of a sent step, and only those', () => {
    const d = step(step(EMPTY_DRAFT, block(1), { kind: 'delete' }), block(2), { kind: 'delete' })
    const [first, second] = d.steps
    expect([...lockedRows(d, new Set([first?.id ?? '']))]).toEqual([blockId(block(1))])
    expect([...lockedRows(d, new Set([first?.id ?? '', second?.id ?? '']))].sort()).toEqual(
      [blockId(block(1)), blockId(block(2))].sort(),
    )
    expect(lockedRows(d, new Set()).size).toBe(0)
  })
  it('a locked row says so, and its row object changes when it locks and unlocks (it is drawn again)', () => {
    const make = rowMaker()
    const b = block(1)
    const ctx = { draft: EMPTY_DRAFT, locked: new Set<string>(), showChanges: false, ambiguous: nowhere }
    const [open] = make([b], ctx)
    const [lockedRow] = make([b], { ...ctx, locked: new Set([blockId(b)]) })
    expect(lockedRow?.block.locked).toBe(LOCKED)
    expect(lockedRow).not.toBe(open)
    const [again] = make([b], { ...ctx, locked: new Set([blockId(b)]) })
    expect(again).toBe(lockedRow) // nothing it draws changed: the same object (P3)
  })
})

describe('[CAP-TXN-MODIFIED] the draft rows the filters hide (R2-D8)', () => {
  const t = (i: number) => ({ id: `t${String(i)}`, content_hash: `h${String(i)}` })
  it('counts the rows the server answers and selects none of; twins count once; a row not answered is not hidden', () => {
    expect(
      hiddenCount([
        { transaction: t(1), selected: true },
        { transaction: t(2), selected: false },
        { transaction: t(3), selected: false },
        { transaction: t(4), selected: false },
        { transaction: t(4), selected: true }, // twins: one of them selected, so the row is shown
        { transaction: t(5), selected: true }, // twins in the other order: still shown
        { transaction: t(5), selected: false },
      ]),
    ).toBe(2)
    expect(hiddenCount([])).toBe(0)
  })
  it('the bar says "(5 not shown by these filters)", and nothing with none hidden', () => {
    const d = step(EMPTY_DRAFT, block(1), { kind: 'delete' })
    expect(barWords(d, 5).summary).toBe('1 transaction changed (5 not shown by these filters) · nothing is saved yet')
    expect(barWords(d, 0).summary).toBe('1 transaction changed · nothing is saved yet')
  })
  it('asks the server about each draft row once, in the order first named', () => {
    let d = step(EMPTY_DRAFT, block(2), { kind: 'delete' })
    d = step(d, block(1), { kind: 'set', field: 'payee', value: 'X' })
    d = step(d, block(2), { kind: 'keep' })
    expect(draftTargets(d)).toEqual([t(2), t(1)])
  })
})

describe('[CAP-TXN-SAVE] Δ10: the saved toast counts the deleted transactions from the Proposal', () => {
  // Δ10's own numbers: the change as built read "Saved 44 transactions." (every entry listed); Part A's words for the
  // same change are "Saved 42 transactions. 2 deleted.", so the first number leaves the deleted ones out (verifier
  // round 1, V1). Must not pass: a deleted transaction counted in both numbers.
  it('"Saved 42 transactions. 2 deleted." for 44 entries of which 2 are removed (Δ10)', () => {
    const entries = [
      ...Array.from({ length: 42 }, () => entry({ change: 'changed' })),
      entry({ change: 'removed' }),
      entry({ change: 'removed' }),
    ]
    expect(savedToast(proposal({ entries })).title).toBe('Saved 42 transactions. 2 deleted.')
  })
  it('an added transaction counts as saved; none deleted, no second sentence', () => {
    const p = proposal({
      entries: [entry({ change: 'added' }), entry({ change: 'changed' }), entry({ change: 'removed' })],
    })
    expect(savedToast(p).title).toBe('Saved 2 transactions. 1 deleted.')
    expect(savedToast(proposal({ entries: [entry({ change: 'changed' })] })).title).toBe('Saved 1 transaction.')
  })
  it('only deletions: "Saved. 2 transactions deleted." (never "Saved 0 transactions.")', () => {
    const two = proposal({ entries: [entry({ change: 'removed' }), entry({ change: 'removed' })] })
    expect(savedToast(two).title).toBe('Saved. 2 transactions deleted.')
    expect(savedToast(proposal({ entries: [entry({ change: 'removed' })] })).title).toBe(
      'Saved. 1 transaction deleted.',
    )
  })
})

describe('[CAP-TXN-GRID] the closed mark (BL-1157)', () => {
  it('an account the ledger closed is marked with its date; one still open is not', () => {
    expect(closedMark('2026-11-30')).toBe('closed 2026-11-30')
    expect(closedMark(null)).toBeNull()
    expect(closedMark(undefined)).toBeNull()
  })
})
