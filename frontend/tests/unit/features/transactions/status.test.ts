// [CAP-TXN-STATUS] [INV-18] [INV-06] The Status column's kinds and words (S1046, A-transactions TS12; Part A "Layout and
// columns": "Status column, problems first", A-J21; "States": "Unbalanced, said exactly", A-J17; conventions §3).
// Only what the server states is shown: Beancount's own unbalanced report (residual and tolerance per commodity), the
// flag `!`, the count of `document*` keys. Each case that must pass sits beside its near miss (EP-29). Invented data
// (INV-23).
// Must not pass: a "possible duplicate" kind on this page (A-J21); a sign read from the residual ("miss zero by
// −0.10"); a guessed amount when Beancount reports the transaction with no commodity past its tolerance; a status for a
// balanced, cleared transaction with no documents; "present" or "missing" said of a document (no read gives its state).
import { describe, expect, it } from 'vitest'

import type { TransactionItem } from '../../../../src/api/schemas'
import { STATUS_KINDS, statusMarks, statusText, unbalancedWords } from '../../../../src/features/transactions/status'

type Facts = Pick<TransactionItem, 'flag' | 'document_count' | 'unbalanced'>
const facts = (over: Partial<Facts> = {}): Facts => ({ flag: '*', document_count: 0, unbalanced: null, ...over })
const off = (commodity: string, residual: string, tolerance: string) =>
  ({ commodity, residual, tolerance }) as NonNullable<Facts['unbalanced']>[number]

describe('[CAP-TXN-STATUS] the kinds, problems first (A-J21)', () => {
  it('lists unbalanced, pending, documents and (S1067) changed in that order, and never “possible duplicate”', () => {
    expect(STATUS_KINDS.map((k) => k.kind)).toEqual(['unbalanced', 'pending', 'documents', 'changed'])
    expect(STATUS_KINDS.map((k) => k.legend)).toEqual(['unbalanced', 'pending', 'documents', 'changed in your draft'])
    expect(JSON.stringify(STATUS_KINDS)).not.toMatch(/duplicate/i)
  })

  it('a balanced, cleared transaction with no documents has no status at all', () => {
    expect(statusMarks(facts())).toEqual([])
    expect(statusText(facts())).toBe('')
  })

  it('every kind at once comes in the registry’s order, whatever order the facts name them', () => {
    const marks = statusMarks(facts({ flag: '!', document_count: 2, unbalanced: [off('EUR', '0.10', '0.005')] }))
    expect(marks.map((m) => m.kind)).toEqual(['unbalanced', 'pending', 'documents'])
  })
})

describe('[CAP-TXN-STATUS] [INV-06] “Unbalanced”, said in plain words (A-J17)', () => {
  it('says by how much the postings miss zero and what Beancount allows, with the currency', () => {
    expect(unbalancedWords([off('INR', '0.10', '0.005')])).toBe(
      'Unbalanced: the postings miss zero by 0.10 INR (Beancount allows 0.005 INR)',
    )
  })

  it('must not pass: a negative residual is said without its sign (the words carry the direction)', () => {
    const words = unbalancedWords([off('EUR', '-0.10', '0.005')])
    expect(words).toBe('Unbalanced: the postings miss zero by 0.10 EUR (Beancount allows 0.005 EUR)')
    expect(words).not.toMatch(/[−-]0\.10/)
  })

  it('writes the digits as the server sent them, grouped by the currency (never rounded)', () => {
    expect(unbalancedWords([off('INR', '123456.789', '0.0005')])).toBe(
      'Unbalanced: the postings miss zero by 1,23,456.789 INR (Beancount allows 0.0005 INR)',
    )
  })

  it('names every commodity it is off in, in the order sent', () => {
    expect(unbalancedWords([off('EUR', '0.10', '0.005'), off('USD', '-2.00', '0.005')])).toBe(
      'Unbalanced: the postings miss zero by 0.10 EUR (Beancount allows 0.005 EUR) and by 2.00 USD (Beancount allows 0.005 USD)',
    )
  })

  it('must not pass: Beancount’s report with no commodity past its tolerance here guesses no figure', () => {
    const words = unbalancedWords([])
    expect(words).toBe('Unbalanced: Beancount reports that the postings do not add up to zero.')
    expect(words).not.toMatch(/\d/)
    expect(statusMarks(facts({ unbalanced: [] })).map((m) => m.kind)).toEqual(['unbalanced'])
  })

  it('a balanced transaction (null) is never unbalanced', () => {
    expect(statusMarks(facts({ unbalanced: null })).some((m) => m.kind === 'unbalanced')).toBe(false)
  })
})

describe('[CAP-TXN-STATUS] pending and documents', () => {
  it('the `!` flag is pending; `*`, a missing flag and any other flag are not', () => {
    expect(statusMarks(facts({ flag: '!' }))).toEqual([{ kind: 'pending', words: 'Pending (flag !)', count: null }])
    for (const flag of ['*', null, 'P', 'txn'])
      expect(statusMarks(facts({ flag })).some((m) => m.kind === 'pending')).toBe(false)
  })

  it('says the count of documents, one or more, and nothing of their state', () => {
    expect(statusMarks(facts({ document_count: 1 }))).toEqual([{ kind: 'documents', words: '1 document', count: 1 }])
    expect(statusMarks(facts({ document_count: 1203 }))).toEqual([
      { kind: 'documents', words: '1,203 documents', count: 1203 },
    ])
    expect(statusMarks(facts({ document_count: 0 }))).toEqual([])
    expect(statusText(facts({ document_count: 2 }))).not.toMatch(/present|missing/)
  })

  it('statusText joins every status’s words, for the tooltip, the copy and the row’s name', () => {
    expect(statusText(facts({ flag: '!', document_count: 2, unbalanced: [off('EUR', '0.10', '0.005')] }))).toBe(
      'Unbalanced: the postings miss zero by 0.10 EUR (Beancount allows 0.005 EUR). Pending (flag !). 2 documents',
    )
  })
})
