// @vitest-environment node
// `changes.mark_reviewed`'s body from the generated API types (S0254 fix round 2, verifier V2-F1): the window's ⌥R
// sends `{request_id, change_ids}` and nothing else (the request id since S0307 fix round 1, F9: required of every
// stage), so the generated type must not require any other field (openapi-typescript makes a field with a non-null
// default required); the backend refuses any filter, `account_match` or `skip_flagged` beside `change_ids`. This file
// fails in `vue-tsc` when the contract makes another field required again.
import { describe, expect, expectTypeOf, it } from 'vitest'

import type { components } from '../../../src/api/generated/openapi'

type MarkReviewed = components['schemas']['MarkReviewed']

describe('[CAP-ACT-REVIEWED] the generated body of changes.mark_reviewed', () => {
  it('takes the ids alone with the request id, as the window sends them', () => {
    const ids: MarkReviewed = {
      request_id: '0193a8f0-0000-7abc-8def-0000000000aa',
      change_ids: ['0193a8f0-0000-7abc-8def-000000000001'],
    }
    expect(Object.keys(ids)).toEqual(['request_id', 'change_ids'])
    expectTypeOf<MarkReviewed['request_id']>().toEqualTypeOf<string>()
    expectTypeOf<Required<MarkReviewed>['skip_flagged']>().toEqualTypeOf<boolean | null>()
  })

  it('takes Mark all with its filters, skip_flagged left out (null: true)', () => {
    const all: MarkReviewed = {
      request_id: '0193a8f0-0000-7abc-8def-0000000000ab',
      through: '0193a8f0-0000-7abc-8def-000000000002',
      reviewed: false,
    }
    expect(all.skip_flagged).toBeUndefined()
  })
})
