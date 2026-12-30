// [CAP-TXN-GRID] [CAP-TXN-SELECT] [CAP-TXN-QUICKFIND] The Transactions page's pure parts (S1045, A-transactions TS11):
// the Memo cell's fallback (B-J18), tags and links in one cell, the blocks made once per item and place (P3), the
// selection line's counts ("40 selected (12 not on screen)", "Select all N matching"; S.7, R2-D5) and the Amount sort's
// words (R2-D20). Each case that must pass sits beside its near miss (EP-29). Invented data (INV-23).
import { describe, expect, it } from 'vitest'

import type { TransactionItem, TransactionPosting } from '../../../../src/api/schemas'
import { emptySelection, selectAllMatching, toggle } from '../../../../src/components/app/table/selection'
import type { TxnFilters } from '../../../../src/domain/transactionFilters'
import { memoOf, tagsAndLinks, TRANSACTION_COLUMNS } from '../../../../src/features/transactions/columns'
import { EMPTY_DRAFT } from '../../../../src/features/transactions/draft/draft'
import { rowMaker, type ShownLine, type TxnRow } from '../../../../src/features/transactions/rows'
import { blockId, nextUnbalancedIndex, selectionLine, sortWords } from '../../../../src/features/transactions/view'

/** S1067: the page's rows with no draft on them (`rowMaker`), as the reading slice's `blockMaker` made them. */
function blockMaker() {
  const make = rowMaker()
  return (items: readonly TransactionItem[]) =>
    make(items, { draft: EMPTY_DRAFT, locked: new Set(), showChanges: false, ambiguous: () => false })
}
/** A row with no step on it. */
function listed(n: number, t: TransactionItem): TxnRow {
  return {
    n,
    item: t,
    view: { kind: 'listed', item: t, stale: false, steps: [], problems: [] },
    locked: null,
    showChanges: false,
  }
}
/** A listed posting as the grid draws it. */
function shownOf(p: TransactionPosting): ShownLine {
  return { ...p, auto: p.auto === true, path: null, booked: p, removed: false, added: null }
}

function posting(over: Partial<TransactionPosting> = {}): TransactionPosting {
  return {
    account: 'Expenses:Food',
    account_kind: 'Expenses',
    amount: '10.00',
    commodity: 'EUR',
    cost_amount: null,
    cost_commodity: null,
    cost_date: null,
    cost_label: null,
    memo: null,
    price_amount: null,
    price_commodity: null,
    source_index: 0,
    price_written: null,
    cost_written: null,
    auto: false,
    balance_after: null,
    ...over,
  } as TransactionPosting
}
function item(n: number, over: Partial<TransactionItem> = {}): TransactionItem {
  return {
    id: `t${String(n)}`,
    content_hash: `h${String(n)}`,
    key_digest: null,
    date: '2026-11-29',
    flag: '*',
    payee: 'Market Hall',
    narration: 'Weekly shop',
    tags: [],
    links: [],
    document_count: 0,
    unbalanced: null,
    memo: null,
    postings: [
      posting(),
      posting({
        account: 'Assets:Bank' as TransactionPosting['account'],
        amount: '-10.00' as TransactionPosting['amount'],
      }),
    ],
    ...over,
  } as TransactionItem
}

describe('[CAP-TXN-GRID] the columns', () => {
  it('shows Status, #, Date, Payee, Narration, Account, Amount and Currency; Flag, Memo, Tags and links in the menu', () => {
    const shown = TRANSACTION_COLUMNS.filter((c) => c.hidden !== true).map((c) => c.header)
    expect(shown).toEqual(['Status', '#', 'Date', 'Payee', 'Narration', 'Account', 'Amount', 'Currency'])
    // S1046 (Part A: "Checkbox, Status and # stay put when the table scrolls sideways")
    expect(TRANSACTION_COLUMNS.filter((c) => c.pinned === true).map((c) => c.header)).toEqual(['Status', '#'])
    const hidden = TRANSACTION_COLUMNS.filter((c) => c.hidden === true).map((c) => c.header)
    // S1058 (TS16, D9): Cost and Price as own columns, in the menu
    expect(hidden).toEqual(['Flag', 'Memo', 'Tags and links', 'Cost', 'Price'])
    expect(TRANSACTION_COLUMNS.filter((c) => c.sortKey !== undefined).map((c) => c.sortKey)).toEqual([
      'date',
      'payee',
      'amount',
    ])
    expect(TRANSACTION_COLUMNS.filter((c) => c.hideable === false).map((c) => c.header)).toEqual([
      'Status',
      'Date',
      'Account',
      'Amount',
    ])
  })

  it('B-J18: a posting’s Memo cell shows its own memo, else the transaction’s, else nothing', () => {
    const t = item(1, { memo: 'Imported memo' as TransactionItem['memo'] })
    const own = posting({ memo: 'on the card' as TransactionPosting['memo'] })
    expect(memoOf({ item: t }, own)).toBe('on the card')
    expect(memoOf({ item: t }, posting())).toBe('Imported memo')
    expect(memoOf({ item: item(2) }, posting())).toBe('')
    expect(memoOf({ item: t }, undefined)).toBe('Imported memo')
  })

  it('copies plain values: the amount as sent, the memo by its fallback, tags and links as the ledger writes them', () => {
    const t = item(1, {
      memo: 'Imported memo' as TransactionItem['memo'],
      tags: ['trip', 'summer'] as TransactionItem['tags'],
      links: ['lease-2026'] as TransactionItem['links'],
    })
    const row = listed(7, t)
    const line = posting({ amount: '-1234.50' as TransactionPosting['amount'] })
    const text = (id: string) => TRANSACTION_COLUMNS.find((c) => c.id === id)?.copyText(row, shownOf(line))
    expect(text('n')).toBe('7')
    expect(text('amount')).toBe('-1234.50')
    expect(text('memo')).toBe('Imported memo')
    expect(text('tags')).toBe('#trip #summer ^lease-2026')
    expect(tagsAndLinks(item(3))).toBe('')
    // S1046: the Status column copies its words; a row with no status copies nothing
    expect(text('status')).toBe('')
    const pending = listed(8, item(4, { flag: '!', document_count: 2 }))
    expect(TRANSACTION_COLUMNS.find((c) => c.id === 'status')?.copyText(pending, shownOf(line))).toBe(
      'Pending (flag !). 2 documents',
    )
  })
})

describe('[CAP-TXN-GRID] cost and price as written, and "auto" (S1058, TS16)', () => {
  const sale = posting({
    amount: '-10' as TransactionPosting['amount'],
    commodity: 'VTI',
    cost_written: {
      form: '{}',
      per: '210.00',
      total: null,
      commodity: 'USD',
      date: '2024-01-03',
      label: null,
    } as TransactionPosting['cost_written'],
    price_written: { form: '@@', amount: '2300.00' } as TransactionPosting['price_written'],
    price_commodity: 'USD',
  })
  const row = listed(1, item(1, { postings: [sale] }))
  const text = (id: string, line: TransactionPosting, r = row) =>
    TRANSACTION_COLUMNS.find((c) => c.id === id)?.copyText(r, shownOf(line))
  it("the Cost and Price columns: board 3's posting as written", () => {
    expect(text('cost', sale)).toBe('{210.00 USD, 2024-01-03}')
    expect(text('price', sale)).toBe('@@ 2,300.00 USD')
    expect(text('amount', sale)).toBe('-10')
  })
  it('RT1-1 and C1: a sale booked as two lots draws its written cost and price once, "whole line:"; ⌘C copies the text', () => {
    const lot = (amount: string) =>
      posting({
        amount: amount as TransactionPosting['amount'],
        commodity: 'VTI',
        source_index: 0,
        cost_written: { form: '{}', per: null, total: null, commodity: null, date: null, label: null },
        price_written: { form: '@@', amount: '2300.00' } as TransactionPosting['price_written'],
        price_commodity: 'USD',
      })
    const four = lot('-4')
    const six = lot('-6')
    const split = listed(2, item(2, { postings: [four, six] }))
    // fix round 2, C1: ⌘C copies the posting's written text, never the "whole line:" words (the cells draw them:
    // `written.test.ts`, `postingAmount.test.ts`, e2e)
    expect(text('price', four, split)).toBe('@@ 2,300.00 USD')
    expect(text('cost', four, split)).toBe('{}')
    expect(text('price', six, split)).toBe('@@ 2,300.00 USD')
    expect(text('cost', six, split)).toBe('{}')
    // what the Cost and Price cells draw: once, marked, on the first lot; nothing under the second lot's units
    const drawn = (id: string, line: TransactionPosting) =>
      (TRANSACTION_COLUMNS.find((c) => c.id === id)?.cell as unknown as (p: object) => string)({
        block: split,
        line: shownOf(line),
      })
    expect(drawn('price', four)).toBe('whole line: @@ 2,300.00 USD')
    expect(drawn('cost', four)).toBe('whole line: {}')
    expect(drawn('price', six)).toBe('')
    expect(drawn('cost', six)).toBe('')
  })
  it('must not pass: a posting with no cost or price has empty Cost and Price', () => {
    expect(text('cost', posting())).toBe('')
    expect(text('price', posting())).toBe('')
  })
})

describe('[CAP-TXN-GRID] the blocks', () => {
  it('numbers the loaded transactions from 1 and keeps a block while its item and place stay', () => {
    const make = blockMaker()
    const a = item(1)
    const b = item(2)
    const first = make([a, b])
    expect(first.map((x) => x.block.n)).toEqual([1, 2])
    expect(first[0]?.id).toBe(blockId(a))
    const again = make([a, b])
    expect(again[0]).toBe(first[0]) // the same object: its row is not drawn again (P3)
    const shifted = make([item(0), a, b])
    expect(shifted.map((x) => x.block.n)).toEqual([1, 2, 3])
    expect(shifted[1]).not.toBe(first[0]) // a new place, a new number
    expect(shifted[1]?.block.item).toBe(a)
  })

  it('tells two transactions with one id apart by their content hash (BL-0059)', () => {
    expect(blockId(item(1))).not.toBe(blockId(item(1, { content_hash: 'other' })))
  })
})

describe('[CAP-TXN-SELECT] the selection line', () => {
  const loaded = ['a', 'b', 'c']

  it('says nothing while nothing is selected', () => {
    expect(selectionLine(emptySelection('k'), loaded, 412)).toEqual({ text: null, selectAll: null, allSelected: false })
  })

  it('counts the selected rows and offers all that match', () => {
    const one = toggle(emptySelection('k'), 'b')
    expect(selectionLine(one, loaded, 412)).toEqual({
      text: '1 selected',
      selectAll: 'Select all 412 matching',
      allSelected: false,
    })
  })

  it('says how many of all matching are not loaded, and that all are selected', () => {
    expect(selectionLine(selectAllMatching('k'), loaded, 412)).toEqual({
      text: '412 selected (409 not on screen)',
      selectAll: 'All 412 matching are selected',
      allSelected: true,
    })
    const less = toggle(selectAllMatching('k'), 'a')
    expect(selectionLine(less, loaded, 4213)).toEqual({
      text: '4,212 selected (4,210 not on screen)',
      selectAll: 'Select all 4,213 matching',
      allSelected: false,
    })
  })

  it('counts a selected row the pages let go as not on screen', () => {
    const s = toggle(toggle(emptySelection('k'), 'a'), 'gone')
    expect(selectionLine(s, loaded, 412).text).toBe('2 selected (1 not on screen)')
  })

  it('claims nothing about rows not loaded when the total is not known', () => {
    expect(selectionLine(selectAllMatching('k'), loaded, null)).toEqual({
      text: 'All matching selected',
      selectAll: null,
      allSelected: true,
    })
    expect(selectionLine(toggle(emptySelection('k'), 'a'), loaded, null)).toEqual({
      text: '1 selected',
      selectAll: null,
      allSelected: false,
    })
  })

  it('must not pass (V1): a count of ids equal to the total is never "all matching"', () => {
    // a and b selected of a, b, c; then a is deleted outside the app: total 2, c matches and is not selected
    const s = toggle(toggle(emptySelection('k'), 'a'), 'b')
    expect(selectionLine(s, ['b', 'c'], 2)).toMatchObject({
      selectAll: 'Select all 2 matching',
      allSelected: false,
    })
    // every loaded row selected by id: still offered, so the selection becomes the filter itself
    expect(selectionLine(toggle(toggle(emptySelection('k'), 'b'), 'c'), ['b', 'c'], 2)).toMatchObject({
      text: '2 selected',
      selectAll: 'Select all 2 matching',
      allSelected: false,
    })
  })

  it('"all matching" with a row taken out is not all, with or without a total', () => {
    const less = toggle(selectAllMatching('k'), 'a')
    expect(selectionLine(less, loaded, 3).allSelected).toBe(false)
    expect(selectionLine(less, loaded, null)).toEqual({
      text: 'All matching selected but 1',
      selectAll: null,
      allSelected: false,
    })
  })

  it('a selection with no row of a total of 0 says nothing', () => {
    expect(selectionLine(selectAllMatching('k'), [], 0).text).toBeNull()
  })
})

describe('[CAP-TXN-QUERY] the Amount sort’s words (R2-D20)', () => {
  const none: TxnFilters = { period: { preset: 'all' }, sort: { key: 'amount', direction: 'desc' } }
  it('says how an Amount sort orders transactions, and nothing for the others', () => {
    expect(sortWords({ key: 'amount', direction: 'desc' }, none)).toBe(
      'Sorted by each transaction’s largest amount, sign ignored, whatever the currency (100.00 USD and 100.00 INR sort together).',
    )
    expect(sortWords({ key: 'date', direction: 'desc' }, none)).toBeNull()
    expect(sortWords({ key: 'payee', direction: 'asc' }, none)).toBeNull()
  })

  it('says it reads only the lines a posting filter selects', () => {
    const withAccount: TxnFilters = { ...none, account: { name: 'Expenses', match: 'subtree' } }
    expect(sortWords({ key: 'amount', direction: 'asc' }, withAccount)).toContain(
      'largest amount among the lines these filters select',
    )
    expect(sortWords({ key: 'amount', direction: 'asc' }, { ...none, search: 'bakery' })).not.toContain('among')
  })
})

describe('[CAP-TXN-STATUS] [CAP-TXN-KEYBOARD] ⌥U’s next unbalanced among the loaded rows (R2-T24)', () => {
  const off = [{ commodity: 'EUR', residual: '0.10', tolerance: '0.005' }] as TransactionItem['unbalanced']
  const blocks = blockMaker()([
    item(0),
    item(1, { unbalanced: off }),
    item(2),
    item(3, { unbalanced: [] as TransactionItem['unbalanced'] }),
    item(4),
  ])
  it('finds the next unbalanced row after the focused one, in the list’s order', () => {
    expect(nextUnbalancedIndex(blocks, 0)).toBe(1)
    expect(nextUnbalancedIndex(blocks, 1)).toBe(3) // strictly after: the focused row itself is not the next
    expect(nextUnbalancedIndex(blocks, 2)).toBe(3) // Beancount's report with no figure is unbalanced too
  })
  it('from no focused row, starts at the first row', () => {
    expect(nextUnbalancedIndex(blocks, null)).toBe(1)
  })
  it('must not pass: nothing below the last unbalanced row, and never wraps to the top', () => {
    expect(nextUnbalancedIndex(blocks, 3)).toBeNull()
    expect(nextUnbalancedIndex(blocks, 4)).toBeNull()
    expect(nextUnbalancedIndex([], null)).toBeNull()
  })
})
