// [CAP-TXN-INLINE-EDIT] What the posting editor's server check sends (S1074, BL-1178; the owner's OQ-1 "C";
// `encode.checkInputs`, `transactions.check_steps`): the row's hand steps its view applied, in the draft's order, each
// naming this row only, then the new step on the row as the list gives it. Must not pass: a step on another row sent,
// a step the view did not apply sent, the new step sent before the earlier ones. Invented data (INV-23).
import { describe, expect, it } from 'vitest'

import {
  addHandStep,
  EMPTY_DRAFT,
  type Draft,
  type HandAction,
} from '../../../../../src/features/transactions/draft/draft'
import { checkInputs } from '../../../../../src/features/transactions/draft/encode'
import { viewOf } from '../../../../../src/features/transactions/draft/view'
import { block } from './blocks'

function made(draft: Draft, id: string, blocks: ReturnType<typeof block>[], action: HandAction): Draft {
  const out = addHandStep(draft, {
    id,
    label: id,
    blocks,
    action,
    onScreen: () => true,
    ambiguous: () => false,
  })
  if (!out.ok) throw new Error(out.why)
  return out.draft
}

const PRICE: HandAction = {
  kind: 'posting',
  source_index: 0,
  set: { price: { form: '@', number: '2', currency: 'USD' } },
  clear: [],
}

describe('checkInputs: the row as the user sees it, then the new step', () => {
  it("the row's applied hand steps, narrowed to it, in order; then the new step at the row's key digest", () => {
    const a = block(1)
    const b = block(2)
    let draft = made(EMPTY_DRAFT, 's1.0', [a, b], { kind: 'set', field: 'narration', value: 'x' })
    draft = made(draft, 's2.0', [b], { kind: 'delete' })
    draft = made(draft, 's3.0', [a], { kind: 'tags', add: ['trip'] })
    const steps = checkInputs(draft, a, viewOf(a, draft), [{ label: 'Amount', action: PRICE }])
    expect(steps?.map((s) => s.action.kind)).toEqual(['set', 'tags', 'posting'])
    for (const s of steps ?? [])
      expect(s.scope).toEqual({ kind: 'targets', targets: [{ id: 't1', content_hash: 'h1', key_digest: 'd1' }] })
    expect(steps?.at(-1)?.action).toEqual(PRICE)
  })
  it('must not pass: a step the view refused on the row is sent (fix round 1, V2: the view lists it in steps too)', () => {
    const a = block(1)
    let draft = made(EMPTY_DRAFT, 's1.0', [a], { kind: 'posting_remove', source_index: 7 })
    draft = made(draft, 's2.0', [a], { kind: 'set', field: 'payee', value: null })
    const view = viewOf(a, draft)
    expect(view.problems.map((p) => p.stepId)).toEqual(['s1.0'])
    const steps = checkInputs(draft, a, view, [{ label: 'Amount', action: PRICE }])
    expect(steps?.map((s) => s.action.kind)).toEqual(['set', 'posting'])
  })
  it('a row no file holds: nothing to send', () => {
    expect(
      checkInputs(EMPTY_DRAFT, block(1, { key_digest: null }), { steps: [], problems: [] }, [
        { label: 'Amount', action: PRICE },
      ]),
    ).toBeNull()
  })
})
