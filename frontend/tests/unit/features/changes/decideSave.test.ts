// [CAP-TXN-SAVE] [INV-13] The direct-save rule (S0264, S-U2 U2-8; ADR-0038 amendment of 2026-12-03; A-transactions
// B.1.10 fact 2, technical review T8): ⌘S saves at once only when the plan breaks no reconciled balance, adds no new
// ledger error and changes no row the user has not seen; otherwise the review opens, with one reason per cause.
// Must not pass: a direct save with `ack_required`, with a broken balance, with a new error, with a changed or removed
// row the draft does not hold, with a step that reached beyond the loaded pages, or with a plan that does not list its
// entries (it cannot be checked).
import { describe, expect, it } from 'vitest'

import { decideSave, warningsOf, type ScreenFacts } from '../../../../src/features/changes/decideSave'
import { reasonLine, shownOfProposal, warningCount } from '../../../../src/features/changes/reviewWords'
import { ADVICE, BALANCE_ERROR, BREAK, breaking, entry, OTHER_ERROR, proposal } from './proposalFixtures'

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

  it('Finzytrack advice opens the review as advice, never counted as a new ledger error (S2000, verifier W3)', () => {
    const p = proposal({ new_errors: [ADVICE], ack_required: true })
    expect(decideSave(p, onScreen())).toEqual({ kind: 'review', reasons: [{ kind: 'advice', count: 1 }] })
    expect(warningsOf(p)).toEqual({ breaks: 0, errors: 0, advice: 1 })
    expect(reasonLine({ kind: 'advice', count: 1 })).toBe('This save has advice to read first.')
    expect(reasonLine({ kind: 'advice', count: 2 })).toBe('This save has 2 pieces of advice to read first.')
    expect(warningCount(p)).toBe(1) // the press accepts it, as a warning
    expect(shownOfProposal(p).acknowledged_error_keys).toEqual([ADVICE.key]) // and acknowledges its key
    const mixed = proposal({ new_errors: [OTHER_ERROR, ADVICE], ack_required: true })
    expect(decideSave(mixed, onScreen())).toEqual({
      kind: 'review',
      reasons: [
        { kind: 'errors', count: 1 },
        { kind: 'advice', count: 1 },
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

describe('[CAP-TXN-SAVE] one count of warnings on the whole dialog (fix round 1, verifier V1)', () => {
  // must-not-pass: a broken balance and its own BalanceError counted twice anywhere on the dialog
  it('a broken balance plus another error: two warnings, one why-line each, ChangeView lists the other error only', () => {
    const p = breaking({ new_errors: [BALANCE_ERROR, OTHER_ERROR] })
    expect(warningsOf(p)).toEqual({ breaks: 1, errors: 1, advice: 0 })
    const d = decideSave(p, onScreen())
    expect(d.kind === 'review' ? d.reasons.map(reasonLine) : []).toEqual([
      'This save breaks a balance that matched your statement.',
      'This save adds a new ledger error.',
    ])
    const view = shownOfProposal(p)
    expect(view.acknowledged_error_keys).toEqual([OTHER_ERROR.key])
    expect(view.acknowledged_errors).toEqual([OTHER_ERROR])
    expect(view.breaks_reconciled?.map((b) => b.key)).toEqual([BREAK.key])
    expect(warningCount(p)).toBe(2)
  })

  it('a broken balance alone: one warning, no error line, nothing listed under the strip', () => {
    const p = breaking()
    expect(warningsOf(p)).toEqual({ breaks: 1, errors: 0, advice: 0 })
    expect(shownOfProposal(p).acknowledged_error_keys).toEqual([])
    expect(warningCount(p)).toBe(1)
  })

  it('ack_required with no error listed and nothing broken: one unnamed warning', () => {
    const p = proposal({ ack_required: true })
    expect(warningsOf(p)).toEqual({ breaks: 0, errors: 1, advice: 0 })
    expect(warningCount(p)).toBe(1)
  })

  it('two other errors and nothing broken: two', () => {
    const p = proposal({ new_errors: [OTHER_ERROR, { ...OTHER_ERROR, key: 'err-2' }] })
    expect(warningsOf(p)).toEqual({ breaks: 0, errors: 2, advice: 0 })
    expect(shownOfProposal(p).acknowledged_error_keys).toEqual([OTHER_ERROR.key, 'err-2'])
  })
})
