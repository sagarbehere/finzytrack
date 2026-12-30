// [CAP-TXN-SAVE] [INV-22] S1066 (A-transactions TS18; B-J9): the reasons the server names in the Proposal
// (`review_reasons`, bound by its preview hash) open the review, and its why-line says each; the page's own facts are
// not asked for them. Must not pass: a plan whose `review_reasons` is not empty saving at once.
import { describe, expect, it } from 'vitest'

import { decideSave, decideUndo } from '../../../../src/features/changes/decideSave'
import { reasonLine } from '../../../../src/features/changes/reviewWords'
import { proposal } from './proposalFixtures'

const seen = { reachedOffScreen: false, heldKeys: new Set<string>() }

describe('[CAP-TXN-SAVE] review_reasons (B-J9)', () => {
  it('a reason the server names opens the review, with its count', () => {
    const p = proposal({ review_reasons: [{ kind: 'drops_import_key', count: 2 }] })
    expect(decideSave(p, seen)).toEqual({
      kind: 'review',
      reasons: [{ kind: 'server', reasons: [{ kind: 'drops_import_key', count: 2 }] }],
    })
  })

  it('no reason named: the save goes at once as before', () => {
    expect(decideSave(proposal({ review_reasons: [] }), seen)).toEqual({ kind: 'direct' })
  })

  it('its why-line names what an import key means for the user, in the plan’s count', () => {
    const line = reasonLine({ kind: 'server', reasons: [{ kind: 'drops_import_key', count: 1 }] })
    expect(line).toBe('1 deleted transaction came from an import: importing that statement again may bring it back.')
    const two = reasonLine({ kind: 'server', reasons: [{ kind: 'drops_import_key', count: 2 }] })
    expect(two).toBe('2 deleted transactions came from an import: importing that statement again may bring them back.')
  })

  it('an undo is not held back by a save’s reasons (its rule is its own)', () => {
    expect(decideUndo(proposal({ review_reasons: [{ kind: 'drops_import_key', count: 1 }] }))).toEqual({
      kind: 'direct',
    })
  })
})
