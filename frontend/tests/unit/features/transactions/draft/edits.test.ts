// [CAP-TXN-INLINE-EDIT] [CAP-TXN-DELETE] [CAP-TXN-OPLOG] [INV-22] The page's acts on the draft (S1067, A-transactions
// TS19a; `draft/edits.ts`): each kept cell edit is one step, field for field as the user left it (the oracle written
// from Part A "Editing" and B.2.3's step kinds, never copied from the code); Delete (⌘⌫, R2-D32) and Keep (⌥K, R2-D15);
// Add a line (⌥A, S.5) and Remove line (D19's words on the last); ⌘Z's last step and R2-D17's words; the read-only
// rule of a cell (BL-1165). Each must-not-pass sits beside its must-pass (EP-29). Invented data (INV-23).
import { describe, expect, it } from 'vitest'

import type { TransactionItem } from '../../../../../src/api/schemas'
import type { CellEdit } from '../../../../../src/components/app/table/types'
import {
  addHandStep,
  EMPTY_DRAFT,
  NOT_EDITABLE,
  type Draft,
  type HandAction,
} from '../../../../../src/features/transactions/draft/draft'
import {
  actsOfEdit,
  ADDED_LINE,
  addLineAct,
  ALREADY_DELETED,
  AMOUNT_CURRENCY,
  AMOUNT_FORM,
  cellRefusal,
  currencyOf,
  DATE_FORM,
  deleteAct,
  DELETED_ROW,
  keepAct,
  lastStep,
  NEEDS_ACCOUNT,
  NOT_DELETED,
  NOTHING_TO_UNDO,
  ONE_LINE,
  PICK_ACCOUNT,
  PLUGIN_LINE,
  removeLine,
  REMOVED_LINE,
  type Acts,
} from '../../../../../src/features/transactions/draft/edits'
import { LOCKED } from '../../../../../src/features/transactions/draft/keptStore'
import { viewOf } from '../../../../../src/features/transactions/draft/view'
import { linesOf, type TxnRow } from '../../../../../src/features/transactions/rows'
import { block, line, nowhere } from './blocks'

let n = 0
function withStep(d: Draft, b: TransactionItem, action: HandAction): Draft {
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
function rowOf(b: TransactionItem, d: Draft = EMPTY_DRAFT, opts: { locked?: boolean; changes?: boolean } = {}) {
  const r: TxnRow = {
    n: 1,
    item: b,
    view: viewOf(b, d),
    locked: opts.locked === true ? LOCKED : null,
    showChanges: opts.changes === true,
  }
  return { row: r, lines: linesOf(r) }
}
const edit = (columnId: string, value: string, lineAt: number | null = null): CellEdit => ({
  blockId: 'b',
  line: lineAt,
  columnId,
  value,
})
function acts(a: Acts) {
  if (!a.ok) throw new Error(`refused: ${a.why}`)
  return a.acts.map((x) => ({ label: x.label, action: x.action }))
}
const why = (a: Acts) => (a.ok ? null : a.why)

describe('[CAP-TXN-INLINE-EDIT] a kept cell edit is one step, as the user left it', () => {
  const { row, lines } = rowOf(block(1))
  it('the transaction’s own fields: Date, Flag, Payee, Narration', () => {
    expect(acts(actsOfEdit(row, lines, edit('date', '2026-12-01')))).toEqual([
      { label: 'Date · 1 txn', action: { kind: 'set', field: 'date', value: '2026-12-01' } },
    ])
    expect(acts(actsOfEdit(row, lines, edit('flag', '!')))).toEqual([
      { label: 'Flag · 1 txn', action: { kind: 'set', field: 'flag', value: '!' } },
    ])
    expect(acts(actsOfEdit(row, lines, edit('payee', 'Corner Bakery')))).toEqual([
      { label: 'Payee · 1 txn', action: { kind: 'set', field: 'payee', value: 'Corner Bakery' } },
    ])
    expect(acts(actsOfEdit(row, lines, edit('narration', '')))).toEqual([
      { label: 'Narration · 1 txn', action: { kind: 'set', field: 'narration', value: '' } },
    ])
  })
  it('an emptied Payee is no payee (null), never the text "null" or an empty string kept as written', () => {
    expect(acts(actsOfEdit(row, lines, edit('payee', '')))[0]?.action).toEqual({
      kind: 'set',
      field: 'payee',
      value: null,
    })
  })
  it('must not pass: a date not written as year-month-day makes no step', () => {
    expect(why(actsOfEdit(row, lines, edit('date', '1/12/2026')))).toBe(DATE_FORM)
    expect(why(actsOfEdit(row, lines, edit('date', '')))).toBe(DATE_FORM)
  })
  it('Tags and links: the whole set of each that changed, one step each; a word without # or ^ is refused', () => {
    // block(1) has the tag `food`, no link
    expect(acts(actsOfEdit(row, lines, edit('tags', '#food #trip')))).toEqual([
      { label: 'Tags · 1 txn', action: { kind: 'set', field: 'tags', value: ['food', 'trip'] } },
    ])
    expect(acts(actsOfEdit(row, lines, edit('tags', '#food ^inv-12')))).toEqual([
      { label: 'Links · 1 txn', action: { kind: 'set', field: 'links', value: ['inv-12'] } },
    ])
    expect(acts(actsOfEdit(row, lines, edit('tags', '^inv-12')))).toEqual([
      { label: 'Tags · 1 txn', action: { kind: 'set', field: 'tags', value: [] } },
      { label: 'Links · 1 txn', action: { kind: 'set', field: 'links', value: ['inv-12'] } },
    ])
    expect(acts(actsOfEdit(row, lines, edit('tags', '#food')))).toEqual([]) // nothing changed: no step
    expect(why(actsOfEdit(row, lines, edit('tags', '#food lunch')))).toBe('Start a tag with # or a link with ^.')
  })
  it('a line’s Account, Currency and the posting editor’s change, at the line’s place as written', () => {
    expect(acts(actsOfEdit(row, lines, edit('account', 'Expenses:Food', 0)))).toEqual([
      { label: 'Account · 1 txn', action: { kind: 'posting', source_index: 0, set: { account: 'Expenses:Food' } } },
    ])
    expect(acts(actsOfEdit(row, lines, edit('currency', 'USD', 1)))).toEqual([
      { label: 'Currency · 1 txn', action: { kind: 'posting', source_index: 1, set: { commodity: 'USD' } } },
    ])
    const change = { kind: 'posting' as const, source_index: 1, set: { units: '-12.50' }, clear: [] }
    expect(acts(actsOfEdit(row, lines, { ...edit('amount', '-12.50', 1), posting: change }))).toEqual([
      { label: 'Amount · 1 txn', action: { kind: 'posting', source_index: 1, set: { units: '-12.50' }, clear: [] } },
    ])
  })
  it('the place is the line’s written place, never its row number (a sale booked as two rows)', () => {
    const sale = block(2, {
      postings: [
        line({ account: 'Assets:Broker:VTI', amount: '-4', commodity: 'VTI', source_index: 0 }),
        line({ account: 'Assets:Broker:VTI', amount: '-6', commodity: 'VTI', source_index: 0 }),
        line({ account: 'Assets:Broker:Cash', amount: '2300', commodity: 'USD', source_index: 1 }),
      ],
    })
    const r = rowOf(sale)
    expect(acts(actsOfEdit(r.row, r.lines, edit('account', 'Assets:Cash', 2)))[0]?.action).toEqual({
      kind: 'posting',
      source_index: 1,
      set: { account: 'Assets:Cash' },
    })
  })
  it('must not pass: an emptied Account, a line no file holds, an Amount with no posting change', () => {
    expect(why(actsOfEdit(row, lines, edit('account', '', 0)))).toBe(NEEDS_ACCOUNT)
    const plugin = rowOf(block(3, { postings: [line({ source_index: null }), line({ source_index: 0 })] }))
    expect(why(actsOfEdit(plugin.row, plugin.lines, edit('account', 'Expenses:Food', 0)))).toBe(PLUGIN_LINE)
    expect(why(actsOfEdit(row, lines, edit('amount', '5', 0)))).toBe(AMOUNT_FORM)
  })
  it('must not pass: a row being saved, a deleted row, a transaction no file holds', () => {
    const locked = rowOf(block(1), EMPTY_DRAFT, { locked: true })
    expect(why(actsOfEdit(locked.row, locked.lines, edit('payee', 'x')))).toBe(LOCKED)
    const d = withStep(EMPTY_DRAFT, block(1), { kind: 'delete' })
    const deleted = rowOf(block(1), d)
    expect(why(actsOfEdit(deleted.row, deleted.lines, edit('payee', 'x')))).toBe(DELETED_ROW)
    const keyless = rowOf(block(4, { key_digest: null }))
    expect(why(actsOfEdit(keyless.row, keyless.lines, edit('payee', 'x')))).toBe(NOT_EDITABLE)
  })
  it('must not pass: a line a step added, or one a step removed (Show changes draws it), takes no edit', () => {
    let d = withStep(EMPTY_DRAFT, block(1), {
      kind: 'posting_add',
      posting: { account: 'Expenses:Tips', units: '1.00' },
    })
    const added = rowOf(block(1), d)
    expect(why(actsOfEdit(added.row, added.lines, edit('account', 'Expenses:Food', 2)))).toBe(ADDED_LINE)
    d = withStep(EMPTY_DRAFT, block(1), { kind: 'posting_remove', source_index: 0 })
    const removed = rowOf(block(1), d, { changes: true })
    expect(removed.lines[0]?.removed).toBe(true)
    expect(why(actsOfEdit(removed.row, removed.lines, edit('account', 'Expenses:Food', 0)))).toBe(REMOVED_LINE)
  })
})

describe('[CAP-TXN-DELETE] Delete and Keep (R2-D32, R2-D15)', () => {
  it('Delete marks the transaction; Keep reverses it; each is one step', () => {
    const { row } = rowOf(block(1))
    expect(acts(deleteAct(row))).toEqual([{ label: 'Delete · 1 txn', action: { kind: 'delete' } }])
    const d = withStep(EMPTY_DRAFT, block(1), { kind: 'delete' })
    expect(acts(keepAct(rowOf(block(1), d).row))).toEqual([{ label: 'Keep · 1 txn', action: { kind: 'keep' } }])
    const kept = withStep(d, block(1), { kind: 'keep' })
    expect(rowOf(block(1), kept).row.view.kind).not.toBe('deleted')
  })
  it('must not pass: Delete of a deleted row, Keep of a row not deleted, either on a row being saved', () => {
    const d = withStep(EMPTY_DRAFT, block(1), { kind: 'delete' })
    expect(why(deleteAct(rowOf(block(1), d).row))).toBe(ALREADY_DELETED)
    expect(why(keepAct(rowOf(block(1)).row))).toBe(NOT_DELETED)
    expect(why(deleteAct(rowOf(block(1), EMPTY_DRAFT, { locked: true }).row))).toBe(LOCKED)
    expect(why(keepAct(rowOf(block(1), d, { locked: true }).row))).toBe(LOCKED)
    expect(why(deleteAct(rowOf(block(4, { key_digest: null })).row))).toBe(NOT_EDITABLE)
  })
})

describe('[CAP-TXN-INLINE-EDIT] Add posting and Remove posting (S.5, D19; Part A’s words, verifier round 1, V6)', () => {
  it('the transaction’s currency is offered when its lines have exactly one, else none (never invented)', () => {
    expect(currencyOf(rowOf(block(1)).lines)).toBe('EUR')
    const mixed = block(5, { postings: [line(), line({ commodity: 'USD', source_index: 1 })] })
    expect(currencyOf(rowOf(mixed).lines)).toBeNull()
  })
  it('a line with an account, units as typed (any sign) and a currency; units left out for Beancount', () => {
    const { row } = rowOf(block(1))
    expect(acts(addLineAct(row, { account: 'Expenses:Tips', units: ' -2.50 ', commodity: 'EUR' }))).toEqual([
      {
        label: 'Add posting · 1 txn',
        action: { kind: 'posting_add', posting: { account: 'Expenses:Tips', units: '-2.50', commodity: 'EUR' } },
      },
    ])
    expect(acts(addLineAct(row, { account: 'Expenses:Tips', units: '', commodity: '' }))[0]?.action).toEqual({
      kind: 'posting_add',
      posting: { account: 'Expenses:Tips' },
    })
  })
  it('must not pass: no account, an amount that is not a number, an amount with no currency', () => {
    const { row } = rowOf(block(1))
    expect(why(addLineAct(row, { account: '', units: '1', commodity: 'EUR' }))).toBe(PICK_ACCOUNT)
    expect(why(addLineAct(row, { account: 'A:B', units: '1,5', commodity: 'EUR' }))).toBe(AMOUNT_FORM)
    expect(why(addLineAct(row, { account: 'A:B', units: '1.50', commodity: '' }))).toBe(AMOUNT_CURRENCY)
  })
  it('Remove posting: a written line by its place; a line a step added by taking that step back', () => {
    const r = rowOf(block(1))
    expect(removeLine(EMPTY_DRAFT, r.row, r.lines, 1)).toEqual({
      kind: 'step',
      act: { label: 'Remove posting · 1 txn', action: { kind: 'posting_remove', source_index: 1 } },
    })
    const d = withStep(EMPTY_DRAFT, block(1), { kind: 'posting_add', posting: { account: 'Expenses:Tips' } })
    const added = rowOf(block(1), d)
    expect(removeLine(d, added.row, added.lines, 2)).toEqual({ kind: 'undo', stepId: d.steps[0]?.id })
    // two added lines: the second line's step, never the first's
    const two = withStep(d, block(1), { kind: 'posting_add', posting: { account: 'Expenses:Fees' } })
    const both = rowOf(block(1), two)
    expect(both.lines[3]?.account).toBe('Expenses:Fees')
    expect(removeLine(two, both.row, both.lines, 3)).toEqual({ kind: 'undo', stepId: two.steps[1]?.id })
  })
  it('must not pass: removing the last line, a removed line, or on a row being saved', () => {
    const single = rowOf(block(6, { postings: [line()] }))
    expect(removeLine(EMPTY_DRAFT, single.row, single.lines, 0)).toEqual({ kind: 'refused', why: ONE_LINE })
    const d = withStep(EMPTY_DRAFT, block(1), { kind: 'posting_remove', source_index: 0 })
    const one = rowOf(block(1), d, { changes: true })
    expect(removeLine(d, one.row, one.lines, 1)).toEqual({ kind: 'refused', why: ONE_LINE })
    expect(removeLine(d, one.row, one.lines, 0)).toEqual({ kind: 'refused', why: REMOVED_LINE })
    const locked = rowOf(block(1), EMPTY_DRAFT, { locked: true })
    expect(removeLine(EMPTY_DRAFT, locked.row, locked.lines, 0)).toEqual({ kind: 'refused', why: LOCKED })
  })
})

describe('[CAP-TXN-OPLOG] ⌘Z (J-D4, R2-D17)', () => {
  it('undoes the last step; with none, says where a saved change is undone', () => {
    expect(lastStep(EMPTY_DRAFT)).toEqual({ why: NOTHING_TO_UNDO })
    const d = withStep(withStep(EMPTY_DRAFT, block(1), { kind: 'delete' }), block(2), { kind: 'delete' })
    expect(lastStep(d)).toEqual({ id: d.steps[1]?.id, label: 'x' })
    expect(NOTHING_TO_UNDO).toBe(
      'Nothing to undo in the draft. To undo the last save, use Undo on its message (⌥T) or in Activity.',
    )
  })
})

describe('[CAP-TXN-SAVE] the read-only cell (BL-1165)', () => {
  it('a row being saved, a deleted row, a plugin’s or added line say why; any other cell is editable', () => {
    const plain = rowOf(block(1))
    expect(cellRefusal(plain.row, plain.lines[0], 'account')).toBeNull()
    expect(cellRefusal(plain.row, undefined, 'payee')).toBeNull()
    const locked = rowOf(block(1), EMPTY_DRAFT, { locked: true })
    for (const c of ['date', 'payee', 'account', 'amount', 'tags'])
      expect(cellRefusal(locked.row, locked.lines[0], c)).toBe(LOCKED)
    const d = withStep(EMPTY_DRAFT, block(1), { kind: 'delete' })
    expect(cellRefusal(rowOf(block(1), d).row, undefined, 'payee')).toBe(DELETED_ROW)
    const plugin = rowOf(block(3, { postings: [line({ source_index: null }), line({ source_index: 0 })] }))
    expect(cellRefusal(plugin.row, plugin.lines[0], 'amount')).toBe(PLUGIN_LINE)
    expect(cellRefusal(plugin.row, plugin.lines[0], 'payee')).toBeNull() // the transaction's own cells stay editable
  })
})
