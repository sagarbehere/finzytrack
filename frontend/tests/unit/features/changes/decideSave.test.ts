// [CAP-TXN-SAVE] [INV-13] The direct-save rule (S0264, S-U2 U2-8; ADR-0038 amendment of 2026-12-03; A-transactions
// B.1.10 fact 2, technical review T8): ⌘S saves at once only when the plan breaks no reconciled balance, adds no new
// ledger error and changes no row the user has not seen; otherwise the review opens, with one reason per cause.
// Must not pass: a direct save with `ack_required`, with a broken balance, with a new error, with a changed or removed
// row the draft does not hold, with a step that reached beyond the loaded pages, or with a plan that does not list its
// entries (it cannot be checked).
import { describe, expect, it } from 'vitest'

import { decideSave, type ScreenFacts } from '../../../../src/features/changes/decideSave'
import { BALANCE_ERROR, BREAK, breaking, entry, OTHER_ERROR, proposal } from './proposalFixtures'

const onScreen = (keys: string[] = []): ScreenFacts => ({ reachedOffScreen: false, heldKeys: new Set(keys) })

describe('[CAP-TXN-SAVE] decideSave: when ⌘S saves at once', () => {
  it('an added transaction with nothing to look at saves at once (an added row is always on screen)', () => {
    expect(decideSave(proposal(), onScreen())).toEqual({ kind: 'direct' })
  })

  it('changed and removed rows the draft holds save at once', () => {
    const p = proposal({
      entries: [entry({ change: 'changed', key_digest: 'k1' }), entry({ change: 'removed', key_digest: 'k2' })],
    })
    expect(decideSave(p, onScreen(['k1', 'k2']))).toEqual({ kind: 'direct' })
  })

  // must-not-pass: every cause below saves at once
  it('a broken reconciled balance opens the review, once (its balance error is not counted again)', () => {
    expect(decideSave(breaking(), onScreen())).toEqual({ kind: 'review', reasons: [{ kind: 'breaks', count: 1 }] })
  })

  it('a new ledger error opens the review, with the count of errors other than broken balances', () => {
    const p = proposal({ new_errors: [OTHER_ERROR], ack_required: true })
    expect(decideSave(p, onScreen())).toEqual({ kind: 'review', reasons: [{ kind: 'errors', count: 1 }] })
    const both = breaking({ new_errors: [BALANCE_ERROR, OTHER_ERROR] })
    expect(decideSave(both, onScreen())).toEqual({
      kind: 'review',
      reasons: [
        { kind: 'breaks', count: 1 },
        { kind: 'errors', count: 1 },
      ],
    })
  })

  it('ack_required alone (no error listed) still opens the review: it fails closed', () => {
    expect(decideSave(proposal({ ack_required: true }), onScreen()).kind).toBe('review')
  })

  it('a new error listed with ack_required false still opens the review', () => {
    expect(decideSave(proposal({ new_errors: [OTHER_ERROR] }), onScreen()).kind).toBe('review')
  })

  it('a broken balance with no error listed still opens the review', () => {
    expect(decideSave(proposal({ breaks_reconciled: [BREAK] }), onScreen()).kind).toBe('review')
  })

  it('a changed row the draft does not hold opens the review, with how many of how many', () => {
    const p = proposal({
      entries: [
        entry({ change: 'changed', key_digest: 'k1' }),
        entry({ change: 'removed', key_digest: 'k2' }),
        entry({ change: 'added', key_digest: 'k3' }),
      ],
    })
    expect(decideSave(p, onScreen(['k1']))).toEqual({
      kind: 'review',
      reasons: [{ kind: 'offscreen', total: 3, unseen: 1 }],
    })
  })

  it('a removed row the draft does not hold opens the review', () => {
    const p = proposal({ entries: [entry({ change: 'removed', key_digest: 'gone' })] })
    expect(decideSave(p, onScreen()).kind).toBe('review')
  })

  it('a step that reached beyond the loaded pages opens the review, even when every listed row is held', () => {
    const p = proposal({ entries: [entry({ change: 'changed', key_digest: 'k1' })] })
    expect(decideSave(p, { reachedOffScreen: true, heldKeys: new Set(['k1']) })).toEqual({
      kind: 'review',
      reasons: [{ kind: 'offscreen', total: 1, unseen: 0 }],
    })
  })

  it('a plan that does not list its entries cannot be checked, so it opens the review', () => {
    expect(decideSave(proposal({ entries: null }), onScreen())).toEqual({
      kind: 'review',
      reasons: [{ kind: 'offscreen', total: null, unseen: null }],
    })
  })

  it('every cause at once: one reason each, in the dialog’s order', () => {
    const p = breaking({
      new_errors: [BALANCE_ERROR, OTHER_ERROR],
      entries: [entry({ change: 'changed', key_digest: 'away' })],
    })
    expect(decideSave(p, onScreen()).kind === 'review' && decideSave(p, onScreen())).toEqual({
      kind: 'review',
      reasons: [
        { kind: 'breaks', count: 1 },
        { kind: 'errors', count: 1 },
        { kind: 'offscreen', total: 1, unseen: 1 },
      ],
    })
  })
})
