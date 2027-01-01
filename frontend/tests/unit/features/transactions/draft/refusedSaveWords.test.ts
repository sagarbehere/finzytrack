// [CAP-TXN-SAVE] A refused save's words (S1074 fix rounds 3 and 4; `saveWords.refusedSaveWords`): the transaction as
// the server names it, its date and payee, or its narration when it has no payee or an empty one (RT4-2).
import { describe, expect, it } from 'vitest'

import { refusedSaveWords } from '../../../../../src/features/transactions/draft/saveWords'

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
