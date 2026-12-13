// [CAP-ACT-PAGE] A change's status as its page says it (S0263; S0300, BL-0463: a change not saved names why in the
// registry's words, `changes.get`'s `reason`; a code this build has no words for is shown as the code). Pure.
import { describe, expect, it } from 'vitest'

import type { ChangeAnswer } from '../../../../src/api/schemas'
import { parseUntrustedText } from '../../../../src/domain/brands'
import { detailStatus } from '../../../../src/features/activity/detail'

const answer = (over: Partial<ChangeAnswer>): ChangeAnswer => ({
  change_id: 'c1',
  status: 'not_applied',
  code: null,
  reason: null,
  change: null,
  newer: false,
  undone: false,
  undone_by: null,
  undo_refused: 'not_applied',
  reviewed: null,
  ...over,
})

describe('[CAP-ACT-PAGE] Not saved, and why', () => {
  it('the registry’s words when the server gives them (never the code beside them)', () => {
    const s = detailStatus(answer({ code: parseUntrustedText('WRITES_PAUSED'), reason: 'Finzytrack paused saving.' }))
    expect(s).toEqual({ text: 'Not saved', line: 'Finzytrack paused saving.', checkLedger: false })
  })

  it('a code with no words (a newer Finzytrack’s): the code, as text @regression-guard', () => {
    expect(detailStatus(answer({ code: parseUntrustedText('SOME_NEWER_CODE'), reason: null })).line).toBe(
      'Finzytrack’s reason code: SOME_NEWER_CODE.',
    )
  })

  it('no code: no line @regression-guard', () => {
    expect(detailStatus(answer({})).line).toBeNull()
  })
})
