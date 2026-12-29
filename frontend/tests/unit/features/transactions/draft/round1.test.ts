// [CAP-TXN-MODIFIED] [CAP-TXN-OPLOG] S1059 fix round 1: the verifier's (V) and the data-safety red team's (RT) findings,
// each as the case that failed on a6f498f3 beside its near miss (EP-29). Expected values from the spec (B.2.3, the
// journal's I5 and I7) and the server's fold, never from this code. Invented data (INV-23).
import { readFileSync } from 'node:fs'
import { resolve as resolvePath } from 'node:path'

import { describe, expect, it } from 'vitest'

import type { AllScope, StepAnswer, TransactionItem } from '../../../../../src/api/schemas'
import {
  addHandStep,
  addScopeStep,
  changedElsewhere,
  dropMine,
  EMPTY_DRAFT,
  rebase,
  rowKey,
  twinKeys,
  TWINS,
  UNCOMPARED_POSTING_FIELDS,
  undoable,
  type Draft,
  type HandAction,
  type Made,
} from '../../../../../src/features/transactions/draft/draft'
import {
  ACTION_SHAPES,
  decodeStep,
  inputsToSend,
  SHAPES,
  UNKNOWN_STEP,
} from '../../../../../src/features/transactions/draft/encode'
import { ADD_META, PLACE_MOVED, UNSTATED, viewOf } from '../../../../../src/features/transactions/draft/view'
import { block, changed, everywhere, held, line, nowhere } from './blocks'

function ok(made: Made): Draft {
  if (!made.ok) throw new Error(made.why)
  return made.draft
}
function hand(d: Draft, id: string, blocks: readonly TransactionItem[], action: HandAction): Draft {
  return ok(addHandStep(d, { id, label: '', blocks, action, onScreen: everywhere, ambiguous: nowhere }))
}
function viewAfter(b: TransactionItem, ...actions: HandAction[]) {
  return viewOf(
    b,
    actions.reduce((d, a, i) => hand(d, `s${String(i)}`, [b], a), EMPTY_DRAFT),
  )
}

const contract = JSON.parse(
  readFileSync(resolvePath(import.meta.dirname, '../../../../../../contracts/openapi.json'), 'utf8'),
) as { components: { schemas: Record<string, { required?: string[]; properties: Record<string, unknown> }> } }
const SCHEMAS = contract.components.schemas

const NO_COST = { form: '{}', per: null, total: null, commodity: null, date: null, label: null }
// a sale of 5 VTI booked from two lots: -3 at 100.00 USD and -2 at 120.00 USD; the written posting is `-5 VTI {}`
const SPLIT = block(7, {
  postings: [
    line({
      account: 'Assets:Broker',
      amount: '-3',
      commodity: 'VTI',
      cost_amount: '100.00',
      cost_commodity: 'USD',
      cost_written: NO_COST,
      balance_after: [{ commodity: 'VTI', units: '7' }],
    }),
    line({
      account: 'Assets:Broker',
      amount: '-2',
      commodity: 'VTI',
      cost_amount: '120.00',
      cost_commodity: 'USD',
      cost_written: NO_COST,
      balance_after: [{ commodity: 'VTI', units: '5' }],
    }),
    line({
      account: 'Assets:Cash',
      amount: '600',
      commodity: 'USD',
      source_index: 1,
      balance_after: [{ commodity: 'USD', units: '900' }],
    }),
  ],
})

describe('F1: a posting a step touches shows its written parts only (I7)', () => {
  it('a price-only edit on a sale booked from two lots shows no lot’s units or cost as the posting’s', () => {
    const v = viewAfter(SPLIT, {
      kind: 'posting',
      source_index: 0,
      set: { price: { form: '@', number: '120.00', currency: 'USD' } },
    })
    const p0 = v.item.postings[0]
    expect(v.item.postings).toHaveLength(2)
    expect(p0).toMatchObject({
      amount: null,
      auto: false,
      cost_amount: null,
      cost_commodity: null,
      price_amount: null,
      balance_after: null,
    })
    expect(v.unstated.has('posting:0:units')).toBe(true)
    expect(v.old.get('posting:0:lines')).toBe(2)
  })

  it('the old units of a written posting booked as two lots are not stated (never the first lot’s -3)', () => {
    const v = viewAfter(SPLIT, { kind: 'posting', source_index: 0, set: { units: '-6' } })
    expect(v.old.get('posting:0:units')).toBe(UNSTATED)
    expect(v.item.postings[0]?.amount).toBe('-6')
    expect(v.unstated.has('posting:0:units')).toBe(false)
  })

  it('a units change under @@ or {{}} blanks the booked per-unit price and cost; a one-line posting keeps its units', () => {
    const atat = block(2, {
      postings: [
        line({
          account: 'Assets:Broker',
          amount: '10',
          commodity: 'HOOL',
          price_written: { form: '@@', amount: '100.50' },
          price_amount: '10.05',
          price_commodity: 'USD',
        }),
        line({ account: 'Assets:Cash', amount: '-100.50', commodity: 'USD', source_index: 1 }),
      ],
    })
    expect(viewAfter(atat, { kind: 'posting', source_index: 0, set: { units: '20' } }).item.postings[0]).toMatchObject({
      amount: '20',
      price_amount: null,
      price_written: { form: '@@', amount: '100.50' },
      price_commodity: 'USD',
    })
    const total = block(3, {
      postings: [
        line({
          account: 'Assets:Broker',
          amount: '10',
          commodity: 'VTI',
          cost_amount: '100',
          cost_commodity: 'USD',
          cost_written: { form: '{{}}', per: null, total: '1000', commodity: 'USD', date: null, label: null },
        }),
        line({ account: 'Assets:Cash', amount: '-1000', commodity: 'USD', source_index: 1 }),
      ],
    })
    const v = viewAfter(total, { kind: 'posting', source_index: 0, set: { units: '20' } })
    expect(v.item.postings[0]).toMatchObject({
      amount: '20',
      cost_amount: null,
      cost_written: { form: '{{}}', total: '1000' },
    })
    const priced = viewAfter(atat, {
      kind: 'posting',
      source_index: 0,
      set: { price: { form: '@', number: '10', currency: 'USD' } },
    })
    expect(priced.item.postings[0]?.amount).toBe('10')
  })

  it('once a line changes, the units Beancount fills in and every running balance are blank; untouched otherwise', () => {
    const b = block(4, {
      postings: [
        line({ amount: '10.00', balance_after: [{ commodity: 'EUR', units: '50' }] }),
        line({
          account: 'Assets:Bank',
          amount: '-10.00',
          auto: true,
          source_index: 1,
          balance_after: [{ commodity: 'EUR', units: '-50' }],
        }),
      ],
    })
    const v = viewAfter(b, { kind: 'posting', source_index: 0, set: { units: '12.00' } })
    expect(v.item.postings.map((p) => [p.amount, p.balance_after])).toEqual([
      ['12.00', null],
      [null, null],
    ])
    expect(v.unstated.has('posting:1:units')).toBe(true)
    const payee = viewAfter(b, { kind: 'set', field: 'payee', value: 'x' })
    expect(payee.item.postings).toEqual(b.postings)
    expect(payee.unstated.size).toBe(0)
  })
})

describe('F2, RT-E: a price’s currency is part of the price', () => {
  it('a price changing only its currency is a change, with the old currency', () => {
    const b = block(1, {
      postings: [
        line({
          account: 'Assets:Broker',
          amount: '10',
          commodity: 'HOOL',
          price_written: { form: '@', amount: '1.10' },
          price_amount: '1.10',
          price_commodity: 'USD',
        }),
        line({ account: 'Assets:Cash', amount: '-11.00', commodity: 'USD', source_index: 1 }),
      ],
    })
    const v = viewAfter(b, {
      kind: 'posting',
      source_index: 0,
      set: { price: { form: '@', number: '1.10', currency: 'EUR' } },
    })
    expect(v.item.postings[0]?.price_commodity).toBe('EUR')
    expect(v.old.get('posting:0:price')).toEqual({ written: { form: '@', amount: '1.10' }, currency: 'USD' })
    expect(v.rebooked).toBe(true)
    const same = viewAfter(b, {
      kind: 'posting',
      source_index: 0,
      set: { price: { form: '@', number: '1.10', currency: 'USD' } },
    })
    expect([same.old.size, same.rebooked]).toEqual([0, false])
  })
})

describe('RT-A: a line edit on a row whose lines moved elsewhere is not drawn at its place', () => {
  const b1 = block(1)
  const moved = changed(b1, 'e1', {
    postings: [
      line({ account: 'Assets:Bank', amount: '-10.00', source_index: 0 }),
      line({ amount: '10.00', source_index: 1 }),
    ],
  })

  it('the user’s 12.00 is not drawn on the bank line; the step is listed until the row is settled', () => {
    const d = hand(EMPTY_DRAFT, 's1', [b1], { kind: 'posting', source_index: 0, set: { units: '12.00' } })
    const v = viewOf(moved, d)
    expect(v.stale).toBe(true)
    expect(v.item.postings.map((p) => p.amount)).toEqual(['-10.00', '10.00'])
    expect(v.problems).toEqual([{ stepId: 's1', why: PLACE_MOVED }])
    expect(v.steps).toEqual([])
    // the version it was made on still shows it (TS20's "you started from")
    expect(viewOf(b1, d).item.postings[0]?.amount).toBe('12.00')
  })

  it('on a row changed elsewhere with its lines equal, the line edit is drawn; a transaction-level step always is', () => {
    let d = hand(EMPTY_DRAFT, 's1', [b1], { kind: 'posting', source_index: 0, set: { units: '12.00' } })
    d = hand(d, 's2', [b1], { kind: 'set', field: 'payee', value: 'x' })
    const same = viewOf(changed(b1, 'e1', { narration: 'Other' }), d)
    expect([same.item.postings[0]?.amount, same.item.payee, same.problems]).toEqual(['12.00', 'x', []])
    expect(viewOf(moved, d).item.payee).toBe('x')
  })

  it('a version no longer held (read back after a restart) does not draw a line edit on a changed row', () => {
    const d = hand(EMPTY_DRAFT, 's1', [b1], { kind: 'posting', source_index: 0, set: { units: '12.00' } })
    const lost: Draft = { steps: d.steps, bases: new Map() }
    expect(viewOf(changed(b1, 'e1'), lost).problems).toEqual([{ stepId: 's1', why: PLACE_MOVED }])
    expect(viewOf(b1, lost).problems).toEqual([])
  })
})

describe('F3, RT-B: I5 compares every field the list gives a posting', () => {
  const swap = (field: string, x: unknown, y: unknown) => {
    const mk = (a: unknown, c: unknown) => [
      line({ account: 'Expenses:Food', amount: '10.00', [field]: a, source_index: 0 }),
      line({ account: 'Expenses:Food', amount: '10.00', [field]: c, source_index: 1 }),
    ]
    const b = block(5, { postings: mk(x, y) })
    return { b, now: changed(b, 'e5', { postings: mk(y, x) }) }
  }

  it('two lines equal but for their memo or price currency, swapped elsewhere: a line edit does not move', () => {
    for (const [field, x, y] of [
      ['memo', 'client lunch', 'own lunch'],
      ['price_commodity', 'USD', 'EUR'],
      ['account_kind', 'Expenses', 'Income'],
      ['cost_amount', '1', '2'],
    ] as const) {
      const { b, now } = swap(field, x, y)
      const d = hand(EMPTY_DRAFT, 's1', [b], { kind: 'posting', source_index: 0, set: { account: 'Expenses:Work' } })
      expect([field, rebase(d, { id: 'r', label: '', blocks: [now], ambiguous: nowhere }).made.ok]).toEqual([
        field,
        false,
      ])
    }
  })

  it('a running balance that moved (another transaction changed) does not refuse it', () => {
    const { b, now } = swap('balance_after', [{ commodity: 'EUR', units: '1' }], [{ commodity: 'EUR', units: '2' }])
    const d = hand(EMPTY_DRAFT, 's1', [b], { kind: 'posting', source_index: 0, set: { account: 'Expenses:Work' } })
    expect(rebase(d, { id: 'r', label: '', blocks: [now], ambiguous: nowhere }).made.ok).toBe(true)
  })

  it('[inventory] every field of the contract’s PostingItem is compared but the listed ones, which it has', () => {
    const fields = Object.keys(SCHEMAS['PostingItem']?.properties ?? {})
    expect(fields.length).toBeGreaterThan(10)
    for (const f of Object.keys(UNCOMPARED_POSTING_FIELDS)) expect(fields).toContain(f)
    // the compared fields are all the others: a line that differs only in one of them refuses the move
    for (const f of fields.filter((f) => !(f in UNCOMPARED_POSTING_FIELDS) && f !== 'source_index')) {
      const { b, now } = swap(f, 'a', 'b')
      const d = hand(EMPTY_DRAFT, 's1', [b], { kind: 'posting_remove', source_index: 0 })
      expect([f, rebase(d, { id: 'r', label: '', blocks: [now], ambiguous: nowhere }).made.ok]).toEqual([f, false])
    }
  })
})

describe('RT-C: a row excluded from "all matching" that changed elsewhere is marked', () => {
  const scope: AllScope = {
    kind: 'all',
    filters: {} as AllScope['filters'],
    excluded: [held(1)],
    at_step: { ledger_version: 'v', count: 2 },
  }
  it('marked, consistently with Apply my edit and with what the save refuses', () => {
    const d = ok(
      addScopeStep(EMPTY_DRAFT, { id: 's1', label: '', scope, action: { kind: 'set', field: 'flag', value: '!' } }),
    )
    const now = changed(block(1), 'e1')
    expect([changedElsewhere(d, now), viewOf(now, d, () => true).stale]).toEqual([true, true])
    expect([changedElsewhere(d, block(1)), changedElsewhere(d, changed(block(2), 'e2'))]).toEqual([false, false])
    const settled = ok(rebase(d, { id: 'r', label: '', blocks: [now], ambiguous: nowhere }).made)
    expect(changedElsewhere(settled, now)).toBe(false)
  })
})

describe('RT-D: two rows with one reference (twins, BL-0059) take no step and no rebase', () => {
  const a = block(1, { key_digest: 'dA' })
  const twin = block(1, { key_digest: 'dB', tags: ['other'] })

  it('twinKeys names a reference two entries answer; one entry given twice is no twin', () => {
    expect([...twinKeys([a, twin, block(2)])]).toEqual([rowKey(a)])
    expect(twinKeys([a, a, block(2)]).size).toBe(0)
  })

  it('a step on either twin is refused; on another row of the same list it is made', () => {
    const ambiguous = (k: string) => twinKeys([a, twin, block(2)]).has(k)
    const step = (b: TransactionItem) =>
      addHandStep(EMPTY_DRAFT, {
        id: 's',
        label: '',
        blocks: [b],
        action: { kind: 'delete' },
        onScreen: everywhere,
        ambiguous,
      })
    expect(step(a)).toEqual({ ok: false, why: TWINS })
    expect(step(twin)).toEqual({ ok: false, why: TWINS })
    expect(step(block(2)).ok).toBe(true)
  })

  it('a row whose reference names two rows shows no step of the draft and is not marked', () => {
    const d = hand(EMPTY_DRAFT, 's1', [a], { kind: 'set', field: 'payee', value: 'Mine' })
    const v = viewOf(twin, d, undefined, (k) => k === rowKey(a))
    expect([v.item.payee, v.stale, v.problems]).toEqual(['Café Roma', false, [{ stepId: 's1', why: TWINS }]])
    // stated limit: without the page's fact a twin reads as the row changed elsewhere (marked, never silently edited)
    expect(viewOf(twin, d).stale).toBe(true)
  })

  it('a rebase onto a twin is refused, whether the twins come together or the page says so', () => {
    const d = hand(EMPTY_DRAFT, 's1', [a], { kind: 'set', field: 'payee', value: 'Mine' })
    expect(rebase(d, { id: 'r', label: '', blocks: [twin, a], ambiguous: nowhere }).refused).toEqual([
      { key: rowKey(a), why: TWINS },
    ])
    expect(rebase(d, { id: 'r', label: '', blocks: [twin], ambiguous: (k) => k === rowKey(a) }).made).toEqual({
      ok: false,
      why: TWINS,
    })
    // one row given twice is not twins: it rebases once
    const once = rebase(d, { id: 'r', label: '', blocks: [twin, twin], ambiguous: nowhere }).made
    expect(once.ok && once.draft.steps.at(-1)?.action).toEqual({
      kind: 'rebase',
      targets: [{ id: 't1', content_hash: 'h1', key_digest: 'dB' }],
    })
  })
})

describe('F4: the stated cost (B.2.3): no scan of whole target lists', () => {
  const N = 6000
  const blocks = Array.from({ length: N }, (_, i) => block(i))
  it('undoable over two 6,000-row steps and the view of 1,000 rows stay fast', () => {
    let d = hand(EMPTY_DRAFT, 'a', blocks, { kind: 'set', field: 'payee', value: 'x' })
    d = hand(d, 'b', blocks, { kind: 'set', field: 'narration', value: 'y' })
    const scope: AllScope = {
      kind: 'all',
      filters: {} as AllScope['filters'],
      excluded: blocks.map((b) => ({ id: b.id, content_hash: b.content_hash, key_digest: b.key_digest as string })),
      at_step: { ledger_version: 'v', count: 1 },
    }
    d = ok(addScopeStep(d, { id: 'c', label: '', scope, action: { kind: 'set', field: 'flag', value: '!' } }))
    viewOf(blocks[0] as TransactionItem, d, () => true)
    const t0 = performance.now()
    expect(undoable(d, 'a').ok).toBe(true)
    for (let i = N - 1000; i < N; i++) viewOf(blocks[i] as TransactionItem, d, () => true)
    // a regression guard by size, not a budget: 599 ms at a6f498f3, about 10 ms after the fix (S1059 verifier V5)
    expect(performance.now() - t0).toBeLessThan(200)
  })
})

describe('RT-F: an added line with metadata on an existing row is a problem (the fold’s ADD_META)', () => {
  it('listed, not drawn; without metadata it is drawn', () => {
    const v = viewAfter(block(1), {
      kind: 'posting_add',
      posting: {
        account: 'Expenses:Fees',
        units: '1.00',
        commodity: 'EUR',
        meta: [{ key: 'note', type: 'text', value: 'x' }],
      },
    })
    expect([v.problems, v.added, v.item.postings.length]).toEqual([[{ stepId: 's0', why: ADD_META }], [], 2])
    expect(
      viewAfter(block(1), { kind: 'posting_add', posting: { account: 'Expenses:Fees', meta: [] } }).added,
    ).toHaveLength(1)
  })
})

describe('RT-G: what a save sends is the effective steps, never the steps as made', () => {
  it('a dropped row is not named, a rebased row is named at its new digest, an emptied step is not sent', () => {
    let d = hand(EMPTY_DRAFT, 's1', [block(1), block(2)], { kind: 'set', field: 'payee', value: 'x' })
    d = hand(d, 's2', [block(3)], { kind: 'delete' })
    d = ok(dropMine(d, { id: 'x', label: '', rows: [held(1), held(3)] }))
    d = ok(rebase(d, { id: 'r', label: '', blocks: [changed(block(2), 'e2')], ambiguous: nowhere }).made)
    expect(inputsToSend(d)).toEqual([
      {
        label: '',
        scope: { kind: 'targets', targets: [{ id: 't2', content_hash: 'h2', key_digest: 'e2' }] },
        action: { kind: 'set', field: 'payee', value: 'x' },
        reached_off_screen: false,
      },
    ])
  })

  it('a scope step is sent with its exclusions rebased; an add as made', () => {
    const scope: AllScope = {
      kind: 'all',
      filters: {} as AllScope['filters'],
      excluded: [held(1)],
      at_step: { ledger_version: 'v', count: 2 },
    }
    let d = ok(addScopeStep(EMPTY_DRAFT, { id: 's1', label: '', scope, action: { kind: 'delete' } }))
    d = ok(rebase(d, { id: 'r', label: '', blocks: [changed(block(1), 'e1')], ambiguous: nowhere }).made)
    expect(inputsToSend(d)[0]?.scope).toEqual({
      ...scope,
      excluded: [{ id: 't1', content_hash: 'h1', key_digest: 'e1' }],
    })
  })
})

describe('F5: a malformed answer is refused whole by the decoder', () => {
  const base = { id: 'r.0', label: '', reached_off_screen: false }
  it('a required part answered null or missing, at any depth, refuses the step', () => {
    const bad = [
      { ...base, scope: { kind: 'targets', targets: null }, action: { kind: 'delete' } },
      {
        ...base,
        scope: { kind: 'targets', targets: [{ id: 't1', content_hash: null, key_digest: 'd1' }] },
        action: { kind: 'delete' },
      },
      { ...base, scope: { kind: 'all', filters: {}, at_step: null }, action: { kind: 'delete' } },
      {
        ...base,
        scope: { kind: 'targets', targets: [held(1)] },
        action: { kind: 'append', field: 'payee', text: null },
      },
      { ...base, scope: { kind: 'targets', targets: [held(1)] }, action: { kind: 'posting', source_index: null } },
      {
        ...base,
        scope: { kind: 'targets', targets: [held(1)] },
        action: { kind: 'posting', source_index: 0, set: { price: { form: '@', number: null, currency: 'USD' } } },
      },
      {
        ...base,
        scope: null,
        action: { kind: 'add', transaction: { date: '2026-01-01', narration: 'x', postings: [{ account: null }] } },
      },
      { ...base, label: null, scope: { kind: 'targets', targets: [held(1)] }, action: { kind: 'delete' } },
    ]
    for (const b of bad) expect(decodeStep(b as unknown as StepAnswer)).toEqual({ ok: false, why: UNKNOWN_STEP })
    const good = {
      ...base,
      scope: { kind: 'targets', targets: [held(1)] },
      action: { kind: 'posting', source_index: 0, set: { price: null, units: '1' }, clear: null },
    }
    expect(decodeStep(good as unknown as StepAnswer).ok).toBe(true)
  })

  it('[inventory] the decoder’s required parts are the contract’s, for every part of a step', () => {
    for (const [name, shape] of Object.entries(SHAPES))
      expect([name, [...shape.required].sort()]).toEqual([name, [...(SCHEMAS[name]?.required ?? [])].sort()])
    expect(Object.values(ACTION_SHAPES).sort()).toEqual(
      [
        'SetField',
        'AppendText',
        'TagsEdit',
        'LinksEdit',
        'PostingEdit',
        'PostingAdd',
        'PostingRemove',
        'ReplaceAccount',
        'MetaEdit',
        'DeleteAction',
        'KeepAction',
        'AddAction',
      ].sort(),
    )
  })
})

describe('F6: the verifier’s surviving mutants', () => {
  it('rebase-no-dedupe: one row given twice is one target', () => {
    const d = hand(EMPTY_DRAFT, 's1', [block(1)], { kind: 'set', field: 'payee', value: 'x' })
    const now = changed(block(1), 'e1')
    const r = rebase(d, { id: 'r', label: '', blocks: [now, now], ambiguous: nowhere }).made
    expect(r.ok && r.draft.steps.at(-1)?.action).toEqual({
      kind: 'rebase',
      targets: [{ id: 't1', content_hash: 'h1', key_digest: 'e1' }],
    })
  })

  it('move-check-all: a line edit already on the new version is not checked against a version no longer held', () => {
    let d = hand(EMPTY_DRAFT, 's1', [block(1)], { kind: 'set', field: 'payee', value: 'x' })
    const now = changed(block(1), 'e1', { postings: [line({ amount: '99.00' }), block(1).postings[1]] })
    d = hand(d, 's2', [now], { kind: 'posting', source_index: 0, set: { account: 'Expenses:Food' } })
    const lost: Draft = { steps: d.steps, bases: new Map() }
    expect(rebase(lost, { id: 'r', label: '', blocks: [now], ambiguous: nowhere }).made.ok).toBe(true)
  })

  it('view-no-unbook: a touched line’s running balance is blank', () => {
    expect(
      viewAfter(SPLIT, { kind: 'posting', source_index: 1, set: { units: '601' } }).item.postings.map(
        (p) => p.balance_after,
      ),
    ).toEqual([null, null, null])
  })
})
