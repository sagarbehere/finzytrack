// [CAP-DATA-UNDO] [INV-22] [INV-13] Undo's pure parts (S0280, S-U2 U2-10; Part A "Undo": the rule for acting at once,
// the outcomes said as they are, when Undo is not offered; D4, D8): `decideUndo`, the undone toast, the disabled Undo's
// reasons (every value of the contract's `Refused`), the propose's refusal toast with the later changes named, the
// preview's line, the chain's choice of changes and its summary.
// Must not pass: an undo with a warning acting at once; "Undone" words from anything but a plan's entries or the
// change's summary; `cannot_tell` told as a cut-off undo alone; `CHANGE_TOUCHED_LATER_UNDONE` saying "Undo it first";
// the later changes named oldest first; a chain that takes an older change, another agent's, a window change saved by
// the agent, or one with nothing to undo.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

import { AppError, type SaveOutcome } from '../../../../src/api/errors'
import { serverErrorOutcomes } from '../../../../src/api/generated/errors.gen'
import type { ActivityRow, ChangeParty, ListedChange, UndoProposal, UndoRefused } from '../../../../src/api/schemas'
import { decideUndo } from '../../../../src/features/changes/decideSave'
import { flowWords } from '../../../../src/features/changes/reviewWords'
import { chainOf } from '../../../../src/features/changes/undoChain'
import {
  chainQuestion,
  chainToast,
  laterIds,
  refusalToast,
  undoingLine,
  undoneToast,
  undoReason,
} from '../../../../src/features/changes/undoWords'
import { BALANCE_ERROR, breaking, entry, OTHER_ERROR, proposal } from './proposalFixtures'

const refusal = (code: string, message: string, nextStep: string, details: unknown = null) =>
  new AppError({
    code: code as AppError['code'],
    errorClass: 'conflict',
    message,
    dataSafe: true,
    nextStep,
    issues: [],
    retryable: false,
    retryAfterMs: null,
    details,
    correlationId: 'corr',
    status: 409,
    // S1052: the server's outcome for the code (the first it may carry; none for a code no save answers)
    outcome: (serverErrorOutcomes as Record<string, readonly SaveOutcome[]>)[code]?.[0] ?? null,
  })

describe('[CAP-DATA-UNDO] decideUndo: when an undo acts at once (D5, Q2 (a))', () => {
  it('an undo with no warning acts at once, whatever it lists (rows on screen do not matter)', () => {
    expect(decideUndo(proposal())).toEqual({ kind: 'direct' })
    expect(decideUndo(proposal({ entries: null }))).toEqual({ kind: 'direct' })
    expect(decideUndo(proposal({ entries: [entry({ change: 'removed', key_digest: 'k-not-held' })] }))).toEqual({
      kind: 'direct',
    })
  })

  // must-not-pass: each cause below acting at once
  it('a broken reconciled balance opens the preview', () => {
    expect(decideUndo(breaking())).toEqual({ kind: 'review', reasons: [{ kind: 'breaks', count: 1 }] })
  })

  it('a new ledger error opens the preview; so does `ack_required` alone', () => {
    expect(decideUndo(proposal({ new_errors: [OTHER_ERROR], ack_required: true }))).toEqual({
      kind: 'review',
      reasons: [{ kind: 'errors', count: 1 }],
    })
    expect(decideUndo(proposal({ new_errors: [OTHER_ERROR], ack_required: false }))).toEqual({
      kind: 'review',
      reasons: [{ kind: 'errors', count: 1 }],
    })
    expect(decideUndo(proposal({ ack_required: true }))).toEqual({
      kind: 'review',
      reasons: [{ kind: 'errors', count: 1 }],
    })
    expect(decideUndo(breaking({ new_errors: [BALANCE_ERROR, OTHER_ERROR] }))).toEqual({
      kind: 'review',
      reasons: [
        { kind: 'breaks', count: 1 },
        { kind: 'errors', count: 1 },
      ],
    })
  })
})

describe('[CAP-DATA-UNDO] [INV-22] the words after an undo (S0276’s table)', () => {
  const S = 'Add 3 transactions dated 2026-11-28 to 2026-11-30.'
  it('"Undone." with the plan’s counts by kind', () => {
    const removed = [entry({ change: 'removed' }), entry({ change: 'removed' }), entry({ change: 'removed' })]
    expect(undoneToast(proposal({ entries: removed }), S)).toEqual({
      title: 'Undone.',
      body: '3 transactions removed.',
    })
    expect(undoneToast(proposal({ entries: [entry({ change: 'added' })] }), S)).toEqual({
      title: 'Undone.',
      body: '1 transaction put back.',
    })
    expect(undoneToast(proposal({ entries: [entry({ change: 'removed' }), entry({ change: 'added' })] }), S).body).toBe(
      '1 transaction removed. 1 transaction put back.',
    )
    expect(undoneToast(proposal({ entries: [entry({ change: 'changed' })] }), S).body).toBe(
      '1 transaction changed back.',
    )
  })

  it('a plan that lists no transactions: "Undone." with the undone change’s own summary (S0276 policy 4)', () => {
    expect(undoneToast(proposal({ entries: null }), S)).toEqual({ title: 'Undone.', body: S })
    expect(undoneToast(proposal({ entries: [] }), S)).toEqual({ title: 'Undone.', body: S })
  })

  it('the preview’s words: Undo, Undoing…, Not undone., Nothing was undone., cannot tell whether undone', () => {
    const w = flowWords('undo')
    expect(w.title).toBe('Undo preview')
    expect(w.action(0, 3)).toBe('Undo')
    expect(w.action(1, 3)).toBe('Undo with 1 warning')
    expect(w.action(2, null)).toBe('Undo with 2 warnings')
    expect(w.busy).toBe('Undoing…')
    expect(w.notDone).toBe('Not undone.')
    expect(w.cannotTell).toBe('Finzytrack cannot tell whether this change was undone.')
    const stale = refusal('PREVIEW_STALE', 'This preview is out of date.', 'Preview the change again.')
    expect(w.stale(stale)).toBe('The ledger changed since this preview. Nothing was undone.')
    const unknown = refusal('PLAN_UNKNOWN', 'Finzytrack does not know this preview.', 'Check your ledger first.')
    // PLAN_UNKNOWN claims no outcome (S0264 RT-5)
    expect(w.stale(unknown)).toBe('This preview is no longer available.')
    expect(w.reason({ kind: 'breaks', count: 1 })).toBe('This undo breaks a balance that matched your statement.')
    expect(w.reason({ kind: 'errors', count: 2 })).toBe('This undo adds 2 new ledger errors.')
    // the save's words are unchanged
    expect(flowWords('save').title).toBe('Review before saving')
    expect(flowWords('save').notDone).toBe('Not saved.')
  })
})

describe('[CAP-DATA-UNDO] when Undo is not offered (the server’s `undo_refused`)', () => {
  const contract = (): string[] => {
    const path = resolve(import.meta.dirname, '../../../../../contracts/openapi.json')
    const doc = JSON.parse(readFileSync(path, 'utf8')) as {
      components: { schemas: { Refused: { enum: string[] } } }
    }
    return doc.components.schemas.Refused.enum
  }
  const expected: Record<UndoRefused, string> = {
    not_applied: 'Nothing to undo: this change was not saved.',
    not_settled: 'Undo is not available: Finzytrack cannot tell whether this change was saved.',
    newer: 'Open it in the newer Finzytrack to undo it.',
    an_undo: 'An undo cannot be undone. To get the change back, apply it again.',
    undone: 'Already undone.',
    newer_after:
      'Undo is not available: a newer Finzytrack recorded a later change. Open it in the newer Finzytrack to undo it.',
    // no undo named (the trail could not be read whole, a record set aside): a text true for every cause (S0300 r1 F2)
    cannot_tell: 'Undo is not available: Finzytrack cannot tell whether this change was already undone.',
  }
  it('every value the contract declares has its words (a new value fails here until it has some)', () => {
    expect(contract().sort()).toEqual(Object.keys(expected).sort())
    for (const r of contract()) expect(undoReason(r as UndoRefused, null)).toBe(expected[r as UndoRefused])
  })
  // S0300 (BL-0465): each cause its own words; must not pass: the cut-off words for a newer record, or the reverse
  it('cannot_tell names the earlier undo; newer_after names the newer Finzytrack, never an undo of ours', () => {
    expect(undoReason('cannot_tell', 'u1')).toBe(
      'Undo is not available: Finzytrack cannot tell whether the earlier undo of this change was saved.',
    )
    expect(undoReason('cannot_tell', 'u1')).not.toMatch(/newer/)
    expect(undoReason('newer_after', 'n1')).toMatch(/newer Finzytrack/)
    expect(undoReason('newer_after', 'n1')).not.toMatch(/earlier undo/)
  })
  // S0300 r1 F2 (INV-22): with no undo named, nothing says one exists. Must not pass: "the earlier undo" for a trail
  // that could not be read whole or a change whose own record was set aside (`undone_by` null)
  it('cannot_tell with no undo named never claims an earlier undo', () => {
    expect(undoReason('cannot_tell', null)).not.toMatch(/earlier undo/)
  })
})

describe('[CAP-DATA-UNDO] a refused propose (nothing written: "Not undone.")', () => {
  it('the registry’s reason and next step', () => {
    const e = refusal('CHANGE_CHANGED_OUTSIDE', 'This file was changed outside Finzytrack since.', 'Undo it by hand.')
    expect(refusalToast(e)).toEqual({
      title: 'Not undone.',
      body: 'This file was changed outside Finzytrack since. Undo it by hand.',
    })
    expect(refusalToast(null)).toEqual({ title: 'Not undone.', body: 'Finzytrack did not undo this change.' })
  })

  it('CHANGE_TOUCHED_LATER: the later changes newest first, at most three named, the rest counted (D4)', () => {
    const e = refusal('CHANGE_TOUCHED_LATER', 'A later change edited these transactions.', 'Undo it first.', {
      later: ['c-old', 'c-mid', 'c-new'],
    })
    expect(laterIds(e)).toEqual(['c-new', 'c-mid', 'c-old'])
    const one = refusalToast(e, [
      { id: 'c-new', named: { summary: 'Add 1 transaction', who: 'Claude Desktop (agent)', when: '2026-12-02 14:40' } },
    ])
    expect(one.body).toBe(
      'A later change edited these transactions. Undo it first: “Add 1 transaction” (Claude Desktop (agent), 2026-12-02 14:40).',
    )
    const five = refusalToast(e, [
      { id: 'a', named: { summary: 'A', who: 'You', when: 't5' } },
      { id: 'b', named: null },
      { id: 'c', named: { summary: 'C', who: 'You', when: 't3' } },
      { id: 'd', named: null },
      { id: 'e', named: null },
    ])
    expect(five.body).toBe(
      'A later change edited these transactions. Undo them first, newest first: “A” (You, t5); a change Finzytrack could ' +
        'not read; “C” (You, t3); and 2 more.',
    )
  })

  it('CHANGE_TOUCHED_LATER_UNDONE keeps "Undo this change by hand." and never says "Undo it first"', () => {
    const e = refusal(
      'CHANGE_TOUCHED_LATER_UNDONE',
      'A later change edited these transactions and was undone since.',
      'Undo this change by hand.',
      { later: ['c-new'] },
    )
    expect(laterIds(e)).toEqual([])
    const t = refusalToast(e, [])
    expect(t.body).toBe('A later change edited these transactions and was undone since. Undo this change by hand.')
    expect(t.body).not.toContain('Undo it first')
  })
})

const KEY_A = 'AbCdEfGh-_1' // S1006: an AI app is known by its key's id
const KEY_B = 'ZyXwVuTs012'
const party = (kind: 'window' | 'agent' | 'assistant', client: string | null, key: string | null = null): ChangeParty =>
  ({ kind, client, conversation: null, key }) as ChangeParty

describe('[CAP-DATA-UNDO] the preview’s line (board 5)', () => {
  it('names the change it undoes, who and when, in the computer’s time', () => {
    const u = {
      change_id: 'c1',
      at: '2026-12-02T14:32:00Z',
      proposer: party('agent', 'Claude Desktop'),
      applier: party('agent', 'Claude Desktop'),
      summary: 'Add 3 transactions dated 2026-11-28 to 2026-11-30.',
    } as UndoProposal['undoing']
    expect(undoingLine(u, 'UTC')).toBe(
      'Undo “Add 3 transactions dated 2026-11-28 to 2026-11-30.” (Claude Desktop (agent), 2026-12-02 14:32)',
    )
    expect(undoingLine({ ...u, applier: party('window', null) }, 'UTC')).toContain(
      '(Claude Desktop (agent), saved by You, 2026-12-02 14:32)',
    )
  })
})

const row = (id: string, over: Partial<ListedChange> = {}): ActivityRow =>
  ({
    id,
    at: '2026-12-02T14:32:00Z',
    newer: false,
    outside: null,
    change: {
      change_id: id,
      status: 'applied',
      code: null,
      proposer: party('agent', 'Claude Desktop', KEY_A),
      applier: party('agent', 'Claude Desktop', KEY_A),
      reason: null,
      summary: `summary ${id}`,
      net_effect: [],
      net_effect_more: 0,
      breaks_reconciled: 0,
      entries: 1,
      reviewed: false,
      undone: false,
      undone_by: null,
      undo_refused: null,
      ...over,
    },
  }) as ActivityRow

describe('[CAP-DATA-UNDO] the chain: this and every later change by an agent (D8)', () => {
  const rows = [
    row('c5'),
    row('c4', { proposer: party('agent', 'Budget Helper', KEY_B), applier: party('agent', 'Budget Helper', KEY_B) }),
    row('c3', { proposer: party('window', null), applier: party('agent', 'Claude Desktop', KEY_A) }),
    row('c2', { undo_refused: 'undone', undone: true, undone_by: 'u1' }),
    row('u1', { undo_refused: 'an_undo' }),
    row('c1b', { undo_refused: 'not_applied', status: 'not_applied' }),
    row('c1a', { undo_refused: 'not_settled', status: 'unknown' }),
    row('c1'),
    row('c0'),
  ]
  it('newest first, from the top down to the picked change, only this agent’s own, skipping nothing to undo', () => {
    const clear = rows.filter((r) => r.id !== 'c1a')
    expect(chainOf(clear, 'c1', KEY_A)).toEqual({
      found: true,
      steps: [
        { changeId: 'c5', summary: 'summary c5' },
        { changeId: 'c1', summary: 'summary c1' },
      ],
      blocked: null,
    })
  })
  it('F5: a change it cannot undo now ends the list there: the ones above it, and it named (never skipped)', () => {
    expect(chainOf(rows, 'c1', KEY_A)).toEqual({
      found: true,
      steps: [{ changeId: 'c5', summary: 'summary c5' }],
      blocked: { changeId: 'c1a', summary: 'summary c1a', refused: 'not_settled', undoneBy: null },
    })
  })
  it('must not pass: an older change, another agent’s, a window change saved by the agent', () => {
    const ids = chainOf(rows, 'c1', KEY_A).steps.map((t) => t.changeId)
    expect(ids).not.toContain('c0')
    expect(ids).not.toContain('c4')
    expect(ids).not.toContain('c3')
    expect(ids).not.toContain('c2')
    expect(ids).not.toContain('u1')
    expect(ids).not.toContain('c1b')
  })
  it('S1006: the key’s changes under every name it had, never another app that had its name', () => {
    const named = [
      row('n4', { proposer: party('agent', 'Ledger helper', KEY_A) }), // the key, renamed
      row('n3', { proposer: party('agent', 'Claude Desktop', KEY_B) }), // another key, the same name
      row('n2', { proposer: party('agent', 'Claude Desktop') }), // a change recorded before keys
      row('n1'),
    ]
    expect(chainOf(named, 'n1', KEY_A).steps.map((t) => t.changeId)).toEqual(['n4', 'n1'])
    expect(chainOf(named, 'n3', KEY_B).steps.map((t) => t.changeId)).toEqual(['n3'])
  })
  it('a picked change not in the read: nothing', () => {
    expect(chainOf(rows, 'missing', KEY_A)).toEqual({ found: false, steps: [], blocked: null })
  })
  it('the question and the summary', () => {
    expect(chainQuestion(4, 'Claude Desktop (agent)')).toEqual({
      title: 'Undo 4 changes by Claude Desktop (agent)?',
      body:
        'Finzytrack undoes them one at a time, newest first. It stops before any change whose undo would add a ' +
        'warning or that cannot be undone; you undo that one on its own. An undo cannot be undone.',
      action: 'Undo 4 changes',
    })
    expect(chainQuestion(1, 'X').action).toBe('Undo 1 change')
    expect(chainToast(4, 4, 'X', { kind: 'done' })).toEqual({ tone: 'success', title: 'Undone 4 changes by X.' })
    const e = refusal('CHANGE_NOT_SETTLED', 'Finzytrack cannot tell yet.', 'Try again in a moment.')
    expect(chainToast(1, 4, 'X', { kind: 'refused', summary: 'S', error: e })).toEqual({
      tone: 'warning',
      title: 'Undid 1 of 4 changes by X.',
      body: 'Stopped at “S”: Finzytrack cannot tell yet. Try again in a moment.',
    })
    // fix round 3 (B): a change whose undo needs a look is never applied by the chain: it stops before it, named
    expect(chainToast(1, 4, 'X', { kind: 'look', changeId: 'c5', summary: 'S' })).toEqual({
      tone: 'warning',
      title: 'Undid 1 of 4 changes by X.',
      body: 'Stopped before “S”: undoing it would add a warning. Undo it on its own, with its preview.',
      link: { label: 'Open it', changeId: 'c5' },
    })
    // fix round 3 (red team F2): a step whose outcome is not known is never told "not undone", nor counted
    expect(chainToast(1, 4, 'X', { kind: 'unknown', summary: 'S', undoId: 'u9' })).toEqual({
      tone: 'warning',
      title: 'Undid 1 of 4 changes by X.',
      body: 'Cannot tell whether “S” was undone. Open Activity to check it.',
      link: { label: 'Open in Activity', changeId: 'u9' },
    })
    expect(chainToast(0, 4, 'X', { kind: 'stale', summary: 'S', error: refusal('PREVIEW_STALE', 'm', 'n') }).body).toBe(
      'Stopped at “S”: the ledger changed meanwhile, so it was not undone.',
    )
    expect(chainToast(1, 2, 'X', { kind: 'blocked', summary: 'S', reason: 'R.' }).body).toBe('Stopped before “S”. R.')
    expect(chainToast(1, 3, 'X', { kind: 'left' })).toEqual({
      tone: 'warning',
      title: 'Undid 1 of 3 changes by X.',
      body: 'Stopped: the workspace was closed.',
    })
    expect(chainQuestion(1, 'X', { summary: 'S', reason: 'R.' }).body).toMatch(/ It stops before “S”\. R\.$/)
  })
})

// S0300 (BL-0489; S0280 verifier round 4, V4-02): the stale stop names its cause by its code, by ProposalReview's rule
// (`reviewWords.staleCause`, S0264 red team RT-5); the outcome ("not undone") is the chain's, true for every code since
// it applies each plan once. Must not pass: "the ledger changed" for a plan Finzytrack no longer holds.
describe('[CAP-DATA-UNDO] the chain’s stale stop says why by its code', () => {
  it.each([
    // the ledger's own cause passed on base too (its words are unchanged)
    ['PREVIEW_STALE', '@regression-guard', 'Stopped at “S”: the ledger changed meanwhile, so it was not undone.'],
    [
      'LEDGER_EXTERNALLY_CHANGED',
      '@regression-guard',
      'Stopped at “S”: the ledger changed meanwhile, so it was not undone.',
    ],
    ['PLAN_EXPIRED', '', 'Stopped at “S”: the undo prepared for it is no longer available, so it was not undone.'],
    ['PLAN_UNKNOWN', '', 'Stopped at “S”: the undo prepared for it is no longer available, so it was not undone.'],
  ] as const)('%s %s', (code, _tag, body) => {
    expect(chainToast(0, 2, 'X', { kind: 'stale', summary: 'S', error: refusal(code, 'm', 'n') }).body).toBe(body)
  })
})
