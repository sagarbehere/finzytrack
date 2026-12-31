// [CAP-TXN-SAVE] S1066 (A-transactions TS18): the bar's words count transactions, never lines (Δ1, R2-D37); the
// "Last save" line counts the applied plan (A-J28, B-J2); the focus follows only the server's pairs (R2-D7); the page
// settles its draft only once its save flow rests. Must not pass: a row paired by content when the server paired it
// with none; a settle asked while a call is in flight or a Cannot tell is held.
import { describe, expect, it } from 'vitest'

import type { HeldTarget, Proposal } from '../../../../../src/api/schemas'
import { addHandStep, EMPTY_DRAFT, rowKey, type Draft } from '../../../../../src/features/transactions/draft/draft'
import {
  barWords,
  draftCount,
  heldKeys,
  lastSaveLine,
  mustSettle,
  remapKey,
} from '../../../../../src/features/transactions/draft/saveWords'
import { proposalMachine } from '../../../../../src/features/changes/proposalMachine'

const T = (n: number): HeldTarget => ({
  id: `id${String(n)}`,
  content_hash: `h${String(n)}`,
  key_digest: `k${String(n)}`,
})
function step(d: Draft, id: string, ...rows: number[]): Draft {
  const made = addHandStep(d, {
    id,
    label: 'Set payee',
    blocks: rows.map((n) => ({ ...T(n), postings: [] }) as never),
    action: { kind: 'set', field: 'payee', value: 'x' } as never,
    onScreen: () => true,
    ambiguous: () => false,
  })
  if (!made.ok) throw new Error(made.why)
  return made.draft
}

describe('[CAP-TXN-SAVE] the bar’s words', () => {
  it('counts each row once over its steps, and steps apart', () => {
    const d = step(step(EMPTY_DRAFT, 's1', 1, 2), 's2', 2, 3)
    expect(draftCount(d)).toBe(3)
    expect(barWords(d)).toEqual({
      stepsLabel: '2 steps',
      summary: '3 transactions changed · nothing is saved yet',
      saveLabel: 'Save 3 transactions',
    })
    expect([...heldKeys(d)].sort()).toEqual(['k1', 'k2', 'k3'])
  })

  it('a held row the plan changes counts as on screen by its new key digest (the server’s pair only)', () => {
    const d = step(EMPTY_DRAFT, 's1', 1, 2)
    const plan = {
      targets: [
        { old: { id: 'id1', content_hash: 'h1' }, new: { id: 'id9', content_hash: 'h9', key_digest: 'k9' } },
        { old: { id: 'id2', content_hash: 'h2' }, new: null },
        { old: { id: 'id7', content_hash: 'h7' }, new: { id: 'x', content_hash: 'y', key_digest: 'k7' } },
      ],
    }
    expect([...heldKeys(d, plan)].sort()).toEqual(['k1', 'k2', 'k9'])
  })

  it('one step, one transaction', () => {
    expect(barWords(step(EMPTY_DRAFT, 's1', 1))).toEqual({
      stepsLabel: '1 step',
      summary: '1 transaction changed · nothing is saved yet',
      saveLabel: 'Save 1 transaction',
    })
  })
})

describe('[CAP-TXN-SAVE] after a save', () => {
  it('the Last save line counts the plan’s entries, at the time told', () => {
    const at = '14:32'
    expect(lastSaveLine({ entries: [{}, {}, {}] } as unknown as Proposal, at)).toBe(
      'Last save: 3 transactions at 14:32.',
    )
    expect(lastSaveLine({ entries: null }, at)).toBe('Last save at 14:32.')
  })
  // Δ10 (S1067 verifier round 2, V2-1): the line has the toast's shape for the same Proposal, so the deleted ones are
  // said apart and never counted in the first number ("Saved 42 transactions. 2 deleted.").
  it('the Last save line says the deleted apart, as the toast does; only deletions: "2 transactions deleted"', () => {
    const at = '14:32'
    const of = (changes: string[]) => ({ entries: changes.map((change) => ({ change })) }) as unknown as Proposal
    const mixed = of([...Array.from({ length: 42 }, () => 'changed'), 'removed', 'removed'])
    expect(lastSaveLine(mixed, at)).toBe('Last save: 42 transactions, 2 deleted, at 14:32.')
    expect(lastSaveLine(of(['added', 'removed']), at)).toBe('Last save: 1 transaction, 1 deleted, at 14:32.')
    expect(lastSaveLine(of(['removed', 'removed']), at)).toBe('Last save: 2 transactions deleted at 14:32.')
    expect(lastSaveLine(of(['removed']), at)).toBe('Last save: 1 transaction deleted at 14:32.')
  })

  it('a row follows the server’s pair; must not pass: a row paired when the server gave none', () => {
    const answer = {
      targets: [
        { old: { id: 'id1', content_hash: 'h1' }, new: { id: 'id9', content_hash: 'h9', key_digest: 'k9' } },
        { old: { id: 'id2', content_hash: 'h2' }, new: null },
        { old: { id: 'id3', content_hash: 'h3' }, new: { id: null, content_hash: null, key_digest: 'k8' } },
      ],
    }
    expect(remapKey(answer, rowKey(T(1)))).toBe(rowKey({ id: 'id9', content_hash: 'h9' }))
    expect(remapKey(answer, rowKey(T(2)))).toBeNull()
    expect(remapKey(answer, rowKey(T(3)))).toBeNull() // the server could not name its new id: never guessed
    expect(remapKey(answer, rowKey(T(4)))).toBeNull()
    expect(remapKey({ targets: null }, rowKey(T(1)))).toBeNull()
  })

  it.each([
    [{ tag: 'idle', held: false, calling: false }, true],
    [{ tag: 'notSaved', held: false, calling: false, canRetry: true }, false], // RT-I: its Save again uses the plan
    [{ tag: 'notSaved', held: false, calling: false, canRetry: false }, true], // round 2 (V2-1): no Save again
    [{ tag: 'stale', held: false, calling: false }, true], // round 2 (V2-1): stale has no Save
    [{ tag: 'idle', held: true, calling: false }, false],
    [{ tag: 'unknown', held: true, calling: false }, false],
    [{ tag: 'proposing', held: false, calling: true }, false],
    [{ tag: 'applying', held: false, calling: true }, false],
    [{ tag: 'reviewing', held: false, calling: false }, false],
    [{ tag: 'checking', held: true, calling: true }, false],
  ])('settles when the flow rests: %o → %s', (flow, settle) => {
    expect(mustSettle(flow)).toBe(settle)
  })

  // round 2 (V2-1): the table read from the window save's statechart, not written by hand: a resting state settles
  // exactly when no press there applies the plan shown (its CONFIRM, with its guard)
  it.each([
    ['idle', false],
    ['reviewing', false],
    ['notSaved', true],
    ['notSaved', false],
    ['stale', false],
  ] as const)('a resting %s (may pass: %s) settles exactly when its CONFIRM cannot apply the plan', (tag, canRetry) => {
    const states = proposalMachine.config.states as Record<string, { on?: Record<string, unknown> }>
    const confirm = states[tag]?.on?.['CONFIRM'] as { guard?: unknown } | undefined
    const applies = confirm !== undefined && (confirm.guard !== 'canRetry' || canRetry)
    expect(mustSettle({ tag, held: false, calling: false, canRetry })).toBe(!applies)
  })
})
