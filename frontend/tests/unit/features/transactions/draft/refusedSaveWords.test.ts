// [CAP-TXN-SAVE] A refused save's words (S1074 fix rounds 3 and 4; `saveWords.refusedSaveWords`): the transaction as
// the server names it, its date and payee, or its narration when it has no payee or an empty one (RT4-2).
import { describe, expect, it } from 'vitest'

import {
  notShownWords,
  refusedReason,
  refusedSaveWords,
} from '../../../../../src/features/transactions/draft/saveWords'

const MESSAGE = 'Beancount would not read this transaction as the change asked for.'

describe('refusedSaveWords', () => {
  it('the date and the payee, then the server’s words', () => {
    expect(refusedSaveWords({ date: '2026-03-31', payee: 'Riverside Books', narration: 'Novel' }, MESSAGE)).toBe(
      `Not saved. 2026-03-31 Riverside Books: ${MESSAGE} Change it and save again.`,
    )
  })
  it('must not pass (RT4-2): an empty payee, or none, names nothing: the narration then', () => {
    for (const payee of ['', null])
      expect(refusedSaveWords({ date: '2026-03-31', payee, narration: 'Novel' }, MESSAGE)).toBe(
        `Not saved. 2026-03-31 Novel: ${MESSAGE} Change it and save again.`,
      )
  })
})

// S1079 (BL-1195): the reason the server states for the transaction (one issue at the request) is said in place of
// the registry's message, exactly as sent; none: the message
describe('refusedReason', () => {
  const WHY = 'A price cannot be negative.'
  it('must not pass: the server’s stated reason is dropped or changed', () => {
    expect(refusedReason(MESSAGE, [{ path: '', message: WHY }])).toBe(WHY)
  })
  it('no issue: the message', () => {
    expect(refusedReason(MESSAGE, [])).toBe(MESSAGE)
  })
  it('an issue at a field is not a reason for the whole transaction: the message', () => {
    expect(refusedReason(MESSAGE, [{ path: '/steps/0', message: WHY }])).toBe(MESSAGE)
  })
})

// S1074 fix round 6 (V6-F2): why "Show it" found no row, from what the server states (`transactions.of_targets`:
// whether these filters, the search included, select the transaction)
describe('notShownWords', () => {
  const T = { id: 'a', content_hash: 'h' }
  const FILTERED = 'That transaction is not in the rows shown. Clear the search or filters to see it.'
  it('the filters do not select it: clear them', () => {
    expect(notShownWords(T, [{ transaction: T, selected: false }])).toBe(FILTERED)
  })
  it('must not pass (V6-F2): a transaction the filters select, only not loaded, is told to clear the filters', () => {
    const words = notShownWords(T, [
      { transaction: { id: 'b', content_hash: 'h' }, selected: false },
      { transaction: T, selected: true },
    ])
    expect(words).toBe('That transaction is not loaded yet. Scroll the list to load more rows.')
    expect(words).not.toContain('filters')
  })
  it('no answer for it yet: the fact alone, no advice', () => {
    for (const answer of [undefined, [], [{ transaction: { id: 'a', content_hash: 'other' }, selected: false }]])
      expect(notShownWords(T, answer)).toBe('That transaction is not in the rows shown.')
  })
})
