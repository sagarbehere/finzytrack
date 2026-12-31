// [CAP-TXN-SAVE] S1073 (A-transactions TS19b, R2-D11, BL-1164; the owner's Q3 of 2026-12-30, "Add a small read
// (Rec.)"): the bar's line "Edits to existing transactions cannot be saved to this ledger yet. Adding one new transaction
// works." shows, from the first edit that needs it, only on the facts `changes.save_guard` states: the workspace is not
// a test copy and `txn.batch` (the writer of every edit, B.2.4) is not promoted. The oracle is R2-D11's text.
import { describe, expect, it } from 'vitest'

import { PROMOTION_NOTICE, promotionNotice } from '../../../../src/features/transactions/promotion'

const REAL = { test_copy: false, promoted: ['balance.add', 'data.undo', 'txn.add'] }
const edit = { action: { kind: 'set' } }
const del = { action: { kind: 'delete' } }
const add = { action: { kind: 'add' } }

describe('[CAP-TXN-SAVE] R2-D11, the promotion line', () => {
  it('says R2-D11’s words, word for word', () => {
    expect(PROMOTION_NOTICE).toBe(
      'Edits to existing transactions cannot be saved to this ledger yet. Adding one new transaction works.',
    )
  })

  it('shows from the first edit or delete of a ledger row, on a real ledger, txn.batch not promoted', () => {
    expect(promotionNotice(REAL, [edit])).toBe(PROMOTION_NOTICE)
    expect(promotionNotice(REAL, [del])).toBe(PROMOTION_NOTICE)
    expect(promotionNotice(REAL, [add, edit])).toBe(PROMOTION_NOTICE)
  })

  it.each([
    ['no step yet', REAL, []],
    ['only a new transaction (Δ6: it saves)', REAL, [add]],
    ['a test copy (it saves any writer)', { ...REAL, test_copy: true }, [edit]],
    ['txn.batch promoted', { ...REAL, promoted: [...REAL.promoted, 'txn.batch'] }, [edit]],
    ['the facts not read yet (no guess)', undefined, [edit]],
  ])('must not pass: the line shown with %s', (_why, facts, steps) => {
    expect(promotionNotice(facts, steps)).toBeNull()
  })
})
