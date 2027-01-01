// [CAP-TXN-OPLOG] [CAP-TXN-MODIFIED] The window's draft model (S1059, A-transactions TS17; B.2.3 "The model", "Undo of a
// step", "Changed elsewhere"): steps with their base key digest, the effective steps after `drop_mine` and `rebase`,
// the changed-elsewhere mark, the step undo (Δ4) and Apply my edit's refusal when a line moved (the journal's I5).
// Every case that must pass sits beside its near miss (EP-29). Invented data (INV-23).
import { describe, expect, it } from 'vitest'

import type { AllScope, TransactionItem } from '../../../../../src/api/schemas'
import {
  addHandStep,
  addNew,
  addScopeStep,
  basesOn,
  changedElsewhere,
  dropMine,
  EMPTY_DRAFT,
  effectiveSteps,
  handRows,
  handStepsOn,
  heldTarget,
  ID_TAKEN,
  LATER_STEP,
  LINE_CHANGED,
  NO_BASE,
  NO_ROWS,
  NO_STEP,
  NOT_EDITABLE,
  NOTHING_TO_APPLY,
  NOTHING_TO_DROP,
  rebase,
  ROW_TWICE,
  rowKey,
  stepsOnRow,
  undo,
  undoable,
  undoLast,
  type Draft,
  type HandAction,
  type Made,
} from '../../../../../src/features/transactions/draft/draft'
import { blockId } from '../../../../../src/features/transactions/view'
import { block, changed, everywhere, held, line, nowhere } from './blocks'

function ok(made: Made): Draft {
  if (!made.ok) throw new Error(made.why)
  return made.draft
}

function hand(d: Draft, id: string, blocks: readonly TransactionItem[], action: HandAction): Draft {
  return ok(addHandStep(d, { id, label: id, blocks, action, onScreen: everywhere, ambiguous: nowhere }))
}

const PAYEE = { kind: 'set', field: 'payee', value: 'Roma' } as const
const NARRATION = { kind: 'set', field: 'narration', value: 'Dinner' } as const
const ACCOUNT = { kind: 'posting', source_index: 0, set: { account: 'Expenses:Food' } } as const
const SCOPE: AllScope = {
  kind: 'all',
  filters: { account: 'Expenses:Uncategorized' } as AllScope['filters'],
  excluded: [{ id: 't3', content_hash: 'h3', key_digest: 'd3' }],
  at_step: { ledger_version: 'v1', count: 40 },
}

describe('making a step', () => {
  it('records each row by its reference with the key digest it was made on (R2-T1)', () => {
    const d = hand(EMPTY_DRAFT, 's1', [block(1), block(2)], PAYEE)
    const step = d.steps[0]
    expect(step?.scope).toEqual({
      kind: 'targets',
      targets: [
        { id: 't1', content_hash: 'h1', key_digest: 'd1' },
        { id: 't2', content_hash: 'h2', key_digest: 'd2' },
      ],
    })
    expect(step?.action).toEqual(PAYEE)
    expect(step?.reachedOffScreen).toBe(false)
    expect([...d.bases.keys()]).toEqual(['t1\u0000h1\u0000d1', 't2\u0000h2\u0000d2'])
  })

  it('the row key is the page block id (one key for one transaction)', () => {
    expect(rowKey({ id: 't1', content_hash: 'h1' })).toBe(blockId(block(1)))
  })

  it('a row not loaded now makes the step reach off screen (B.1.10 fact 2); all loaded does not', () => {
    const made = addHandStep(EMPTY_DRAFT, {
      id: 's1',
      label: '',
      blocks: [block(1), block(2)],
      action: PAYEE,
      onScreen: (k) => k === rowKey(block(1)),
      ambiguous: nowhere,
    })
    expect(made.ok && made.draft.steps[0]?.reachedOffScreen).toBe(true)
  })

  it('a scope step always reaches off screen; an add does not', () => {
    const d = ok(addScopeStep(EMPTY_DRAFT, { id: 's1', label: '', scope: SCOPE, action: PAYEE }))
    expect(d.steps[0]?.reachedOffScreen).toBe(true)
    expect(d.steps[0]?.scope).toEqual(SCOPE)
    const a = ok(
      addNew(d, {
        id: 's2',
        label: '',
        action: { kind: 'add', transaction: { date: '2026-12-01', flag: '*', narration: 'x', postings: [] } },
      }),
    )
    expect(a.steps[1]?.reachedOffScreen).toBe(false)
    expect(a.steps[1]?.scope).toBeNull()
  })

  it('refuses a row no file holds (no key digest, I9), no rows, a row twice and a used step id', () => {
    expect(heldTarget(block(1, { key_digest: null }))).toBeNull()
    expect(heldTarget(block(1, { key_digest: '' }))).toBeNull()
    const run = (blocks: readonly TransactionItem[], d: Draft = EMPTY_DRAFT, id = 's1') =>
      addHandStep(d, { id, label: '', blocks, action: PAYEE, onScreen: everywhere, ambiguous: nowhere })
    expect(run([block(1), block(2, { key_digest: null })])).toEqual({ ok: false, why: NOT_EDITABLE })
    expect(run([])).toEqual({ ok: false, why: NO_ROWS })
    expect(run([block(1), block(1)])).toEqual({ ok: false, why: ROW_TWICE })
    const d = ok(run([block(1)]))
    expect(run([block(2)], d)).toEqual({ ok: false, why: ID_TAKEN })
    expect(run([block(2)], d, 's2').ok).toBe(true)
  })

  it('a step never shares its targets with the draft caller (a later change to the input changes nothing)', () => {
    const b = block(1)
    const d = hand(EMPTY_DRAFT, 's1', [b], PAYEE)
    ;(b as { key_digest: string }).key_digest = 'other'
    expect(d.steps[0]?.scope).toEqual({
      kind: 'targets',
      targets: [{ id: 't1', content_hash: 'h1', key_digest: 'd1' }],
    })
  })
})

describe('the effective steps after drop_mine and rebase', () => {
  it('a drop takes only this draft’s earlier hand steps off the named row (I4)', () => {
    let d = hand(EMPTY_DRAFT, 's1', [block(1), block(2)], PAYEE)
    d = ok(dropMine(d, { id: 'x', label: '', rows: [held(1)] }))
    d = hand(d, 's2', [block(1)], NARRATION)
    expect(handStepsOn(d, rowKey(block(1))).map((e) => e.step.id)).toEqual(['s2'])
    expect(handStepsOn(d, rowKey(block(2))).map((e) => e.step.id)).toEqual(['s1'])
    expect(effectiveSteps(d).map((e) => [e.step.id, e.targets?.map((t) => t.id)])).toEqual([
      ['s1', ['t2']],
      ['s2', ['t1']],
    ])
    expect(handRows(d)).toEqual([rowKey(block(2)), rowKey(block(1))])
  })

  it('a drop never touches a scope step or its exclusions (dropping an exclusion would apply the bulk change)', () => {
    let d = ok(addScopeStep(EMPTY_DRAFT, { id: 's1', label: '', scope: SCOPE, action: PAYEE }))
    d = hand(d, 's2', [block(3)], NARRATION)
    d = ok(dropMine(d, { id: 'x', label: '', rows: [held(3)] }))
    expect(effectiveSteps(d)[0]?.excluded).toEqual(SCOPE.excluded)
    expect(effectiveSteps(d)[1]?.targets).toEqual([])
    // a row with only an exclusion has nothing of the user's to drop
    const only = ok(addScopeStep(EMPTY_DRAFT, { id: 's1', label: '', scope: SCOPE, action: PAYEE }))
    expect(dropMine(only, { id: 'x', label: '', rows: [held(3)] })).toEqual({
      ok: false,
      why: NOTHING_TO_DROP,
    })
  })

  it('a drop names only rows with hand steps, each once', () => {
    const d = hand(EMPTY_DRAFT, 's1', [block(1)], PAYEE)
    const t1 = held(1)
    const made = ok(dropMine(d, { id: 'x', label: 'Drop', rows: [t1, held(2), t1] }))
    expect(made.steps[1]).toEqual({
      id: 'x',
      label: 'Drop',
      scope: null,
      action: { kind: 'drop_mine', targets: [t1] },
      reachedOffScreen: false,
    })
  })

  it('a rebase moves the earlier hand steps’ base and the exclusions, never a later step’s', () => {
    let d = ok(addScopeStep(EMPTY_DRAFT, { id: 's0', label: '', scope: SCOPE, action: PAYEE }))
    d = hand(d, 's1', [block(1), block(2)], PAYEE)
    const new1 = changed(block(1), 'e1')
    const new3 = changed(block(3), 'e3')
    const r = rebase(d, { id: 'r', label: '', ambiguous: nowhere, blocks: [new1, new3] })
    d = ok(r.made)
    expect(r.refused).toEqual([])
    expect(d.steps.at(-1)?.action).toEqual({
      kind: 'rebase',
      targets: [
        { id: 't1', content_hash: 'h1', key_digest: 'e1' },
        { id: 't3', content_hash: 'h3', key_digest: 'e3' },
      ],
    })
    const eff = effectiveSteps(d)
    expect(eff[0]?.excluded).toEqual([{ id: 't3', content_hash: 'h3', key_digest: 'e3' }])
    expect(eff[1]?.targets).toEqual([
      { id: 't1', content_hash: 'h1', key_digest: 'e1' },
      { id: 't2', content_hash: 'h2', key_digest: 'd2' },
    ])
    expect(d.bases.get('t1\u0000h1\u0000e1')).toBe(new1)
    // the draft's own steps are never rewritten: the rebase is a step of its own
    expect(d.steps[1]?.scope).toEqual({
      kind: 'targets',
      targets: [
        { id: 't1', content_hash: 'h1', key_digest: 'd1' },
        { id: 't2', content_hash: 'h2', key_digest: 'd2' },
      ],
    })
  })

  it('two rebases of a row: the later version wins', () => {
    let d = hand(EMPTY_DRAFT, 's1', [block(1)], PAYEE)
    d = ok(rebase(d, { id: 'r1', label: '', ambiguous: nowhere, blocks: [changed(block(1), 'e1')] }).made)
    d = ok(rebase(d, { id: 'r2', label: '', ambiguous: nowhere, blocks: [changed(block(1), 'e2')] }).made)
    expect(basesOn(d, rowKey(block(1)))).toEqual(['e2'])
  })

  it('a drop after a rebase drops the rebased steps; a rebase after a drop moves only the steps between', () => {
    let d = hand(EMPTY_DRAFT, 's1', [block(1)], PAYEE)
    d = ok(rebase(d, { id: 'r1', label: '', ambiguous: nowhere, blocks: [changed(block(1), 'e1')] }).made)
    d = ok(dropMine(d, { id: 'x', label: '', rows: [held(1)] }))
    expect(handStepsOn(d, rowKey(block(1)))).toEqual([])
    d = hand(d, 's2', [changed(block(1), 'e1')], NARRATION)
    d = ok(rebase(d, { id: 'r2', label: '', ambiguous: nowhere, blocks: [changed(block(1), 'e2')] }).made)
    expect(handStepsOn(d, rowKey(block(1))).map((e) => [e.step.id, e.targets?.[0]?.key_digest])).toEqual([['s2', 'e2']])
  })
})

describe('changed elsewhere (Δ11; I2, I3)', () => {
  it('marks a row the list brings with another key digest than a hand step’s base', () => {
    const d = hand(EMPTY_DRAFT, 's1', [block(1)], PAYEE)
    expect(changedElsewhere(d, block(1))).toBe(false)
    expect(changedElsewhere(d, changed(block(1), 'e1'))).toBe(true)
    // a row with no hand step: not marked; one no file holds any more (a plugin's now): marked (V2-4)
    expect(changedElsewhere(d, changed(block(2), 'e2'))).toBe(false)
    expect(changedElsewhere(d, changed(block(2), 'e2', { key_digest: null }))).toBe(false)
    expect(changedElsewhere(d, changed(block(1), 'e1', { key_digest: null }))).toBe(true)
    expect(basesOn(d, rowKey(block(1)))).toEqual(['d1'])
  })

  it('a step made on the new version beside an old one leaves the row marked until it is settled', () => {
    let d = hand(EMPTY_DRAFT, 's1', [block(1)], PAYEE)
    const now = changed(block(1), 'e1')
    d = hand(d, 's2', [now], NARRATION)
    expect(changedElsewhere(d, now)).toBe(true)
    expect(basesOn(d, rowKey(block(1)))).toEqual(['d1', 'e1'])
    const settled = ok(rebase(d, { id: 'r', label: '', ambiguous: nowhere, blocks: [now] }).made)
    expect(changedElsewhere(settled, now)).toBe(false)
  })

  it('a row whose reference no longer comes back is not re-paired with another row: its steps stay as made', () => {
    const d = hand(EMPTY_DRAFT, 's1', [block(1)], PAYEE)
    // the same id with another content hash is another reference, never this row
    const other = block(1, { content_hash: 'h9', key_digest: 'e9' })
    expect(changedElsewhere(d, other)).toBe(false)
    expect(rebase(d, { id: 'r', label: '', ambiguous: nowhere, blocks: [other] }).made).toEqual({
      ok: false,
      why: NOTHING_TO_APPLY,
    })
    expect(handStepsOn(d, rowKey(block(1))).map((e) => e.targets)).toEqual([
      [{ id: 't1', content_hash: 'h1', key_digest: 'd1' }],
    ])
  })
})

describe('Apply my edit: what moves (I5)', () => {
  const nowSame = changed(block(1), 'e1', { payee: 'Elsewhere' })
  const nowLineAdded = changed(block(1), 'e1', {
    postings: [
      line({ account: 'Expenses:Tips', amount: '1.00' }),
      ...block(1).postings.map((p) => ({ ...p, source_index: (p.source_index ?? 0) + 1 })),
    ],
  })

  it('a posting step moves when the written postings are equal place by place', () => {
    const d = hand(EMPTY_DRAFT, 's1', [block(1)], ACCOUNT)
    const r = rebase(d, { id: 'r', label: '', ambiguous: nowhere, blocks: [nowSame] })
    expect(r.made.ok).toBe(true)
    expect(r.refused).toEqual([])
  })

  it('a posting step is refused, the row whole, when a line was added, removed or changed elsewhere', () => {
    let d = hand(EMPTY_DRAFT, 's1', [block(1)], PAYEE)
    d = hand(d, 's2', [block(1)], ACCOUNT)
    const r = rebase(d, { id: 'r', label: '', ambiguous: nowhere, blocks: [nowLineAdded] })
    expect(r.made).toEqual({ ok: false, why: LINE_CHANGED })
    expect(r.refused).toEqual([{ key: rowKey(block(1)), why: LINE_CHANGED }])
    for (const over of [
      { amount: '11.00' },
      { account: 'Expenses:Other' },
      { commodity: 'USD' },
      { auto: true },
      { cost_written: { form: '{}', per: '1', total: null, commodity: 'EUR', date: null, label: null } },
      { price_written: { form: '@', amount: '1' } },
    ]) {
      const moved = changed(block(1), 'e1', { postings: [line(over), block(1).postings[1]] })
      expect(rebase(d, { id: 'r', label: '', ambiguous: nowhere, blocks: [moved] }).made).toEqual({
        ok: false,
        why: LINE_CHANGED,
      })
    }
    for (const action of [
      { kind: 'posting_remove', source_index: 1 },
      { kind: 'meta', op: 'remove', key: 'k', source_index: 0 },
    ] as const) {
      const p = hand(EMPTY_DRAFT, 's1', [block(1)], action)
      expect(rebase(p, { id: 'r', label: '', ambiguous: nowhere, blocks: [nowLineAdded] }).made.ok).toBe(false)
    }
  })

  it('transaction-level steps and replace_account move whatever the lines did', () => {
    for (const action of [
      PAYEE,
      { kind: 'append', field: 'narration', text: ' (work)' },
      { kind: 'tags', add: ['trip'] },
      { kind: 'links', remove: ['x'] },
      { kind: 'meta', op: 'remove', key: 'k' },
      { kind: 'delete' },
      { kind: 'keep' },
      { kind: 'replace_account', from_account: 'Expenses:Uncategorized', to_account: 'Expenses:Food' },
    ] satisfies HandAction[]) {
      const d = hand(EMPTY_DRAFT, 's1', [block(1)], action)
      expect(rebase(d, { id: 'r', label: '', ambiguous: nowhere, blocks: [nowLineAdded] }).made.ok).toBe(true)
    }
  })

  it('refuses a posting step whose base block is not held (read back after a restart)', () => {
    const d = hand(EMPTY_DRAFT, 's1', [block(1)], ACCOUNT)
    const lost: Draft = { steps: d.steps, bases: new Map() }
    expect(rebase(lost, { id: 'r', label: '', ambiguous: nowhere, blocks: [nowSame] }).made).toEqual({
      ok: false,
      why: NO_BASE,
    })
  })

  it('moves the rows it can and names the others; a row already on its version is left out', () => {
    let d = hand(EMPTY_DRAFT, 's1', [block(1)], ACCOUNT)
    d = hand(d, 's2', [block(2)], PAYEE)
    const r = rebase(d, {
      id: 'r',
      label: '',
      ambiguous: nowhere,
      blocks: [nowLineAdded, changed(block(2), 'e2'), block(4)],
    })
    expect(r.refused).toEqual([{ key: rowKey(block(1)), why: LINE_CHANGED }])
    const moved = ok(r.made)
    expect(moved.steps.at(-1)?.action).toEqual({
      kind: 'rebase',
      targets: [{ id: 't2', content_hash: 'h2', key_digest: 'e2' }],
    })
    expect(rebase(d, { id: 'r', label: '', ambiguous: nowhere, blocks: [block(1), block(2)] }).made).toEqual({
      ok: false,
      why: NOTHING_TO_APPLY,
    })
    expect(
      rebase(d, { id: 'r', label: '', ambiguous: nowhere, blocks: [changed(block(2), 'e2', { key_digest: null })] })
        .made.ok,
    ).toBe(false)
  })
})

describe('undo of a step (Δ4)', () => {
  it('the last step always; ⌘Z takes it out', () => {
    let d = hand(EMPTY_DRAFT, 's1', [block(1)], PAYEE)
    d = hand(d, 's2', [block(1)], PAYEE)
    expect(undoable(d, 's2')).toEqual({ ok: true })
    const back = undoLast(d)
    expect(back?.undone.id).toBe('s2')
    expect(back?.draft.steps.map((s) => s.id)).toEqual(['s1'])
    expect(undoLast(EMPTY_DRAFT)).toBeNull()
  })

  it('an earlier step only when no later step touches the same row and field', () => {
    let d = hand(EMPTY_DRAFT, 's1', [block(1), block(2)], PAYEE)
    d = hand(d, 's2', [block(2)], NARRATION)
    d = hand(d, 's3', [block(3)], PAYEE)
    expect(undoable(d, 's1')).toEqual({ ok: true })
    expect(ok(undo(d, 's1')).steps.map((s) => s.id)).toEqual(['s2', 's3'])
    const blocked = hand(d, 's4', [block(2)], { kind: 'append', field: 'payee', text: '!' })
    expect(undoable(blocked, 's1')).toEqual({ ok: false, why: LATER_STEP })
    expect(undo(blocked, 's1')).toEqual({ ok: false, why: LATER_STEP })
    expect(undo(blocked, 'nope')).toEqual({ ok: false, why: NO_STEP })
  })

  it('cells: a posting’s part by place, tags by set or by add, a delete by delete or keep', () => {
    const cases: readonly [HandAction, HandAction, boolean][] = [
      [ACCOUNT, { kind: 'posting', source_index: 1, set: { account: 'X' } }, true],
      [ACCOUNT, { kind: 'posting', source_index: 0, set: { units: '1' } }, true],
      [ACCOUNT, { kind: 'posting', source_index: 0, set: { account: 'X' } }, false],
      [ACCOUNT, { kind: 'posting', source_index: 0, clear: ['units'] }, true],
      [
        { kind: 'posting', source_index: 0, clear: ['units'] },
        { kind: 'posting', source_index: 0, set: { units: '2' } },
        false,
      ],
      [ACCOUNT, { kind: 'posting_remove', source_index: 0 }, false],
      [ACCOUNT, { kind: 'posting_remove', source_index: 1 }, true],
      [ACCOUNT, { kind: 'replace_account', from_account: 'A', to_account: 'B' }, false],
      [
        { kind: 'posting', source_index: 3, set: { account: 'X' } },
        { kind: 'replace_account', from_account: 'A', to_account: 'B' },
        false,
      ],
      [
        { kind: 'posting_add', posting: { account: 'A' } },
        { kind: 'replace_account', from_account: 'A', to_account: 'B' },
        true,
      ],
      [{ kind: 'posting_add', posting: { account: 'A' } }, { kind: 'posting_add', posting: { account: 'B' } }, false],
      [{ kind: 'set', field: 'tags', value: ['a'] }, { kind: 'tags', add: ['b'] }, false],
      [{ kind: 'tags', add: ['b'] }, { kind: 'links', add: ['b'] }, true],
      [{ kind: 'delete' }, { kind: 'keep' }, false],
      [{ kind: 'delete' }, PAYEE, true],
      [
        { kind: 'meta', op: 'set', key: 'a', type: 'text', value: 'x' },
        { kind: 'meta', op: 'remove', key: 'a' },
        false,
      ],
      [{ kind: 'meta', op: 'set', key: 'a', type: 'text', value: 'x' }, { kind: 'meta', op: 'remove', key: 'b' }, true],
      [
        { kind: 'meta', op: 'set', key: 'a', type: 'text', value: 'x' },
        { kind: 'meta', op: 'rename', key: 'b', to: 'a' },
        false,
      ],
      [{ kind: 'meta', op: 'remove', key: 'a' }, { kind: 'meta', op: 'remove', key: 'a', source_index: 0 }, true],
      [{ kind: 'meta', op: 'remove', key: 'a', source_index: 0 }, ACCOUNT, true],
      [{ kind: 'meta', op: 'remove', key: 'a', source_index: 0 }, { kind: 'posting_remove', source_index: 0 }, false],
    ]
    for (const [first, later, free] of cases) {
      const d = hand(hand(EMPTY_DRAFT, 's1', [block(1)], first), 's2', [block(1)], later)
      expect([first, later, undoable(d, 's1').ok]).toEqual([first, later, free])
    }
  })

  it('a scope step touches every row on its fields, both ways', () => {
    let d = hand(EMPTY_DRAFT, 's1', [block(1)], PAYEE)
    d = ok(addScopeStep(d, { id: 's2', label: '', scope: SCOPE, action: PAYEE }))
    expect(undoable(d, 's1').ok).toBe(false)
    const n = ok(addScopeStep(EMPTY_DRAFT, { id: 's1', label: '', scope: SCOPE, action: PAYEE }))
    expect(undoable(hand(n, 's2', [block(9)], PAYEE), 's1').ok).toBe(false)
    expect(undoable(hand(n, 's2', [block(9)], NARRATION), 's1').ok).toBe(true)
  })

  it('drop_mine and rebase are undone like any step, bringing the edits and old bases back (R2-D38)', () => {
    let d = hand(EMPTY_DRAFT, 's1', [block(1)], PAYEE)
    d = ok(dropMine(d, { id: 'x', label: '', rows: [held(1)] }))
    expect(handStepsOn(d, rowKey(block(1)))).toEqual([])
    const back = undoLast(d)?.draft as Draft
    expect(handStepsOn(back, rowKey(block(1))).map((e) => e.step.id)).toEqual(['s1'])
    d = ok(rebase(back, { id: 'r', label: '', ambiguous: nowhere, blocks: [changed(block(1), 'e1')] }).made)
    expect(basesOn(d, rowKey(block(1)))).toEqual(['e1'])
    expect(basesOn(undoLast(d)?.draft as Draft, rowKey(block(1)))).toEqual(['d1'])
    // an earlier step on a dropped or rebased row waits for the drop or rebase to be undone first
    const dropped = ok(dropMine(back, { id: 'x', label: '', rows: [held(1)] }))
    expect(undoable(dropped, 's1').ok).toBe(false)
    expect(undoable(d, 's1').ok).toBe(false)
    // a drop is not blocked by a later step on another row
    const other = hand(dropped, 's2', [block(2)], PAYEE)
    expect(undoable(other, 'x').ok).toBe(true)
    expect(undoable(hand(dropped, 's2', [block(1)], NARRATION), 'x').ok).toBe(false)
  })

  it('an add is never blocked and blocks nothing', () => {
    let d = ok(
      addNew(EMPTY_DRAFT, {
        id: 'a',
        label: '',
        action: { kind: 'add', transaction: { date: '2026-12-01', flag: '*', narration: 'x', postings: [] } },
      }),
    )
    d = hand(d, 's1', [block(1)], PAYEE)
    expect(undoable(d, 'a').ok).toBe(true)
  })
})

// S1078 (BL-1201; the owner's "2", 2027-01-01): a refused save's words last while the refused row's steps are unchanged
describe('what the draft does to one row (stepsOnRow)', () => {
  const k1 = rowKey(block(1))
  it('must not pass: a step on another row changes the value; one on the row, a scope step, a drop or a rebase of the row does not', () => {
    const d = hand(EMPTY_DRAFT, 's1', [block(1)], PAYEE)
    const at = stepsOnRow(d, k1)
    expect(at).not.toBeNull()
    const other = hand(d, 's2', [block(2)], NARRATION)
    expect(stepsOnRow(other, k1)).toBe(at)
    expect(
      stepsOnRow(
        ok(rebase(other, { id: 'r', label: '', ambiguous: nowhere, blocks: [changed(block(2), 'e2')] }).made),
        k1,
      ),
    ).toBe(at)
    expect(stepsOnRow(hand(d, 's3', [block(1)], NARRATION), k1)).not.toBe(at)
    expect(stepsOnRow(ok(addScopeStep(d, { id: 's4', label: '', scope: SCOPE, action: NARRATION })), k1)).not.toBe(at)
    expect(stepsOnRow(ok(dropMine(d, { id: 'x', label: '', rows: [held(1)] })), k1)).not.toBe(at)
    expect(
      stepsOnRow(ok(rebase(d, { id: 'r', label: '', ambiguous: nowhere, blocks: [changed(block(1), 'e1')] }).made), k1),
    ).not.toBe(at)
    expect(stepsOnRow(ok(undo(hand(d, 's5', [block(1), block(2)], NARRATION), 's5')), k1)).toBe(at)
    expect(stepsOnRow(ok(undo(d, 's1')), k1)).toBeNull()
  })

  it('must not pass (fix round 1, Q2): a rebase of a row a scope step excludes leaves the value (what applies to it changed)', () => {
    const k3 = rowKey(block(3)) // SCOPE excludes t3
    const d = ok(addScopeStep(EMPTY_DRAFT, { id: 's1', label: '', scope: SCOPE, action: PAYEE }))
    const at = stepsOnRow(d, k3)
    const moved = ok(rebase(d, { id: 'r', label: '', ambiguous: nowhere, blocks: [changed(block(3), 'e3')] }).made)
    expect(stepsOnRow(moved, k3)).not.toBe(at)
    // a rebase of another row (one a hand step names) leaves row 3's value
    const withOne = hand(d, 's2', [block(1)], NARRATION)
    const before = stepsOnRow(withOne, k3)
    const other = ok(
      rebase(withOne, { id: 'r', label: '', ambiguous: nowhere, blocks: [changed(block(1), 'e1')] }).made,
    )
    expect(stepsOnRow(other, k3)).toBe(before)
  })

  it('a row no step names by its reference and no scope step: null (the page then reads the whole draft)', () => {
    expect(stepsOnRow(hand(EMPTY_DRAFT, 's1', [block(2)], PAYEE), k1)).toBeNull()
    expect(stepsOnRow(EMPTY_DRAFT, k1)).toBeNull()
  })
})
