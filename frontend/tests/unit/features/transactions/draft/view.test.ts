// [CAP-TXN-MODIFIED] A row as the draft leaves it (S1059, A-transactions TS17; B.2.3 "The view"). The oracle is the
// server fold's own statement of what each step does (`app.transactions.fold`'s docstring, TS6/S1013), written here
// as cases, never copied from this code: append "Lunch" + " (work)" is "Lunch (work)", a payee that is none takes the
// text alone; tags and links as sets; the cost `{10.00 USD, 2024-01-05}` with per 12.00 is `{12.00 USD, 2024-01-05}`;
// `replace_account` on every written posting then on `from`; a deleted row sends only its delete. Changes compare as
// written (I6). Invented data (INV-23).
import { describe, expect, it } from 'vitest'

import type { AllScope, TransactionItem } from '../../../../../src/api/schemas'
import {
  addHandStep,
  addScopeStep,
  dropMine,
  EMPTY_DRAFT,
  rebase,
  type Draft,
  type HandAction,
  type Made,
} from '../../../../../src/features/transactions/draft/draft'
import {
  COMPOUND,
  mergedCost,
  NO_FROM,
  NO_PLACE,
  POSTING_META,
  REMOVED,
  RENAME,
  viewOf,
} from '../../../../../src/features/transactions/draft/view'
import { block, bookedOn, changed, edited, everywhere, held, line, nowhere, shown } from './blocks'

function ok(made: Made): Draft {
  if (!made.ok) throw new Error(made.why)
  return made.draft
}

function steps(b: TransactionItem, ...actions: HandAction[]): Draft {
  return actions.reduce(
    (d, action, i) =>
      ok(
        addHandStep(d, {
          id: `s${String(i)}`,
          label: '',
          blocks: [b],
          action,
          onScreen: everywhere,
          ambiguous: nowhere,
        }),
      ),
    EMPTY_DRAFT,
  )
}

function viewAfter(b: TransactionItem, ...actions: HandAction[]) {
  return edited(viewOf(b, steps(b, ...actions)))
}

const COSTED = block(5, {
  postings: [
    line({
      account: 'Assets:Broker',
      amount: '5',
      commodity: 'VTI',
      cost_amount: '10.00',
      cost_commodity: 'USD',
      cost_date: '2024-01-05',
      cost_written: { form: '{}', per: '10.00', total: null, commodity: 'USD', date: '2024-01-05', label: 'lot1' },
    }),
    line({ account: 'Assets:Cash', amount: '-50.00', commodity: 'USD', source_index: 1 }),
  ],
})

describe('transaction fields', () => {
  it('a row with no steps is shown as it is, nothing changed', () => {
    const v = viewOf(block(1), EMPTY_DRAFT)
    expect(shown(v)).toEqual(block(1))
    expect([v.kind, v.stale, v.steps, v.problems]).toEqual(['listed', false, [], []])
  })

  it('set changes the field and keeps its first old value', () => {
    const v = viewAfter(
      block(1),
      { kind: 'set', field: 'payee', value: 'Roma' },
      { kind: 'set', field: 'payee', value: 'Rome' },
      { kind: 'set', field: 'date', value: '2026-11-30' },
      { kind: 'set', field: 'flag', value: '!' },
    )
    expect([v.row.payee, v.row.date, v.row.flag]).toEqual(['Rome', '2026-11-30', '!'])
    expect(Object.fromEntries(v.old)).toEqual({ payee: 'Café Roma', date: '2026-11-29', flag: '*' })
    expect(v.steps).toEqual(['s0', 's1', 's2', 's3'])
  })

  it('set payee to null is no payee; an empty text is an empty payee, kept apart', () => {
    expect(viewAfter(block(1), { kind: 'set', field: 'payee', value: null }).row.payee).toBeNull()
    expect(viewAfter(block(1), { kind: 'set', field: 'payee', value: '' }).row.payee).toBe('')
  })

  it('append adds to the value as it is then; a payee that is none takes the text alone', () => {
    expect(
      viewAfter(block(1, { narration: 'Lunch' }), { kind: 'append', field: 'narration', text: ' (work)' }).row
        .narration,
    ).toBe('Lunch (work)')
    const after = viewAfter(
      block(1),
      { kind: 'set', field: 'payee', value: 'Roma' },
      { kind: 'append', field: 'payee', text: ' bar' },
    )
    expect(after.row.payee).toBe('Roma bar')
    expect(after.old.get('payee')).toBe('Café Roma')
    expect(viewAfter(block(1, { payee: null }), { kind: 'append', field: 'payee', text: 'Roma' }).row.payee).toBe(
      'Roma',
    )
    // the text alone, as typed (a leading space kept), and never an empty payee before it
    const alone = viewAfter(block(1, { payee: null }), { kind: 'append', field: 'payee', text: ' bar ' })
    expect(alone.row.payee).toBe(' bar ')
  })

  it('tags and links: added and removed as sets; set gives the whole set', () => {
    const v = viewAfter(block(1, { tags: ['food', 'work'] }), { kind: 'tags', add: ['trip', 'food'], remove: ['work'] })
    expect(new Set(v.row.tags)).toEqual(new Set(['food', 'trip']))
    expect(v.old.get('tags')).toEqual(['food', 'work'])
    const l = viewAfter(block(1, { links: ['a'] }), { kind: 'links', remove: ['a'] }, { kind: 'links', add: ['b'] })
    expect(l.row.links).toEqual(['b'])
    expect(viewAfter(block(1), { kind: 'set', field: 'tags', value: ['x', 'x'] }).row.tags).toEqual(['x'])
  })

  it('a field set back to the same text is no change (I6); the same number written otherwise is a change', () => {
    expect(viewAfter(block(1), { kind: 'set', field: 'payee', value: 'Café Roma' }).old.size).toBe(0)
    expect(
      viewAfter(
        block(1),
        { kind: 'set', field: 'payee', value: 'x' },
        { kind: 'set', field: 'payee', value: 'Café Roma' },
      ).old.size,
    ).toBe(0)
    expect(viewAfter(block(1, { tags: ['a', 'b'] }), { kind: 'set', field: 'tags', value: ['b', 'a'] }).old.size).toBe(
      0,
    )
    const scale = viewAfter(block(1), { kind: 'posting', source_index: 0, set: { units: '10.0' } })
    expect(scale.old.get('posting:0:units')).toBe('10.00')
    expect(
      viewAfter(block(1), { kind: 'posting', source_index: 0, set: { units: '10.00' } }).old.has('posting:0:units'),
    ).toBe(false)
  })
})

describe('postings', () => {
  it('a posting step sets the parts at its place; units left out show as auto', () => {
    const v = viewAfter(block(1), {
      kind: 'posting',
      source_index: 0,
      set: { account: 'Expenses:Food', units: '12.00' },
    })
    expect(v.row.lines[0]).toMatchObject({
      account: 'Expenses:Food',
      units: '12.00',
      auto: false,
      source_index: 0,
    })
    // the other line as written: its account, units and commodity, nothing booked
    expect(v.row.lines[1]).toEqual({
      source_index: 1,
      account: 'Assets:Bank',
      units: '-10.00',
      auto: false,
      commodity: 'EUR',
      cost_written: null,
      price_written: null,
      price_commodity: null,
      memo: null,
    })
    expect(Object.fromEntries(v.old)).toEqual({
      'posting:0:account': 'Expenses:Uncategorized',
      'posting:0:units': '10.00',
    })
    expect(v.rebooked).toBe(true)
    const auto = viewAfter(block(1), { kind: 'posting', source_index: 1, clear: ['units'] })
    expect(auto.row.lines[1]).toMatchObject({ units: null, auto: true })
  })

  it('a cost keeps the date, label and currency it does not give (the cost correction keeps the lot’s date)', () => {
    const v = viewAfter(COSTED, { kind: 'posting', source_index: 0, set: { cost: { form: '{}', per: '12.00' } } })
    expect(v.row.lines[0]?.cost_written).toEqual({
      form: '{}',
      per: '12.00',
      total: null,
      commodity: 'USD',
      date: '2024-01-05',
      label: 'lot1',
    })
    // the booked figures are blank: Beancount books it at save (I7)
    expect(bookedOn(v.row.lines[0])).toEqual([])
    expect(v.old.get('posting:0:cost')).toEqual(COSTED.postings[0]?.cost_written)
  })

  it('a cost giving no number keeps the numbers only in the same form', () => {
    const date = viewAfter(COSTED, {
      kind: 'posting',
      source_index: 0,
      set: { cost: { form: '{}', date: '2024-02-01' } },
    })
    expect(date.row.lines[0]?.cost_written).toMatchObject({ per: '10.00', date: '2024-02-01', label: 'lot1' })
    const total = viewAfter(COSTED, { kind: 'posting', source_index: 0, set: { cost: { form: '{{}}' } } })
    expect(total.row.lines[0]?.cost_written).toMatchObject({
      form: '{{}}',
      per: null,
      total: null,
      commodity: 'USD',
    })
    expect(mergedCost({ form: '{}', per: '1', currency: 'EUR', label: '' }, null)).toEqual({
      form: '{}',
      per: '1',
      total: null,
      commodity: 'EUR',
      date: null,
      label: '',
    })
  })

  it('a cleared cost keeps nothing; one number of a compound cost is refused', () => {
    const cleared = viewAfter(
      COSTED,
      { kind: 'posting', source_index: 0, clear: ['cost'] },
      { kind: 'posting', source_index: 0, set: { cost: { form: '{}', per: '12.00' } } },
    )
    expect(cleared.row.lines[0]?.cost_written).toEqual({
      form: '{}',
      per: '12.00',
      total: null,
      commodity: null,
      date: null,
      label: null,
    })
    const compound = block(6, {
      postings: [
        line({ cost_written: { form: '{}', per: '1.00', total: '9.95', commodity: 'USD', date: null, label: null } }),
      ],
    })
    const half = viewAfter(compound, { kind: 'posting', source_index: 0, set: { cost: { form: '{}', per: '1.10' } } })
    expect(half.problems).toEqual([{ stepId: 's0', why: COMPOUND }])
    expect(half.row.lines[0]?.cost_written?.per).toBe('1.00')
    const both = viewAfter(compound, {
      kind: 'posting',
      source_index: 0,
      set: { cost: { form: '{}', per: '1.10', total: '10' } },
    })
    expect(both.problems).toEqual([])
  })

  it('a price is written as given; cleared, it is gone', () => {
    const v = viewAfter(block(1), {
      kind: 'posting',
      source_index: 0,
      set: { price: { form: '@@', number: '2300.00', currency: 'USD' } },
    })
    expect(v.row.lines[0]).toMatchObject({
      price_written: { form: '@@', amount: '2300.00' },
      price_commodity: 'USD',
    })
    expect(bookedOn(v.row.lines[0])).toEqual([])
    const gone = viewAfter(
      block(1),
      { kind: 'posting', source_index: 0, set: { price: { form: '@', number: '1', currency: 'USD' } } },
      { kind: 'posting', source_index: 0, clear: ['price'] },
    )
    expect(gone.row.lines[0]?.price_written).toBeNull()
    expect(gone.old.has('posting:0:price')).toBe(false)
  })

  it('a written posting booked as two lines shows as one written line once the row has a step', () => {
    const split = block(7, {
      postings: [
        line({ account: 'Assets:Broker', amount: '-3', commodity: 'VTI', source_index: 0 }),
        line({ account: 'Assets:Broker', amount: '-2', commodity: 'VTI', source_index: 0 }),
        line({ account: 'Assets:Cash', amount: '500', commodity: 'USD', source_index: 1 }),
      ],
    })
    const acct = viewAfter(split, { kind: 'posting', source_index: 0, set: { account: 'Assets:Broker2' } })
    expect(acct.row.lines.map((p) => [p.account, p.units])).toEqual([
      ['Assets:Broker2', null],
      ['Assets:Cash', '500'],
    ])
    expect(acct.unstated.has('posting:0:units')).toBe(true)
    const units = viewAfter(split, { kind: 'posting', source_index: 0, set: { units: '-6' } })
    expect(units.row.lines.map((p) => p.units)).toEqual(['-6', '500'])
    // only what a step changed is old: the units (not stated as written for two lots), not the lines
    expect([...units.old.keys()]).toEqual(['posting:0:units'])
  })

  it('posting_add adds a line after the others; posting_remove takes the place out', () => {
    const v = viewAfter(
      block(1),
      { kind: 'posting_remove', source_index: 1 },
      { kind: 'posting_add', posting: { account: 'Assets:Card', units: '-10.00', commodity: 'EUR' } },
    )
    expect(v.row.lines.map((p) => [p.account, p.units, p.source_index])).toEqual([
      ['Expenses:Uncategorized', '10.00', 0],
      ['Assets:Card', '-10.00', null],
    ])
    expect(v.added).toEqual([{ account: 'Assets:Card', units: '-10.00', commodity: 'EUR' }])
    expect(v.old.get('posting:1')).toMatchObject({ source_index: 1, account: 'Assets:Bank', units: '-10.00' })
    expect(v.rebooked).toBe(true)
  })

  it('replace_account moves every written posting then on from, none on a row with none', () => {
    const two = block(8, {
      postings: [line(), line({ source_index: 1, amount: '5.00' }), line({ account: 'Assets:Bank', source_index: 2 })],
    })
    const v = viewAfter(two, {
      kind: 'replace_account',
      from_account: 'Expenses:Uncategorized',
      to_account: 'Expenses:Food',
    })
    expect(v.row.lines.map((p) => p.account)).toEqual(['Expenses:Food', 'Expenses:Food', 'Assets:Bank'])
    // a place an earlier step removed is not moved
    const removed = viewAfter(
      block(1),
      { kind: 'posting_remove', source_index: 0 },
      { kind: 'replace_account', from_account: 'Expenses:Uncategorized', to_account: 'Expenses:Food' },
    )
    expect([...removed.old.keys()]).toEqual(['posting:0'])
    const none = viewAfter(block(1), { kind: 'replace_account', from_account: 'Expenses:Nothing', to_account: 'X' })
    expect([none.old.size, none.rebooked]).toEqual([0, false])
    // an earlier step's account counts: the account as it is then
    const after = viewAfter(
      block(1),
      { kind: 'posting', source_index: 1, set: { account: 'Expenses:Uncategorized' } },
      { kind: 'replace_account', from_account: 'Expenses:Uncategorized', to_account: 'Expenses:Food' },
    )
    expect(after.row.lines.map((p) => p.account)).toEqual(['Expenses:Food', 'Expenses:Food'])
  })

  it('a plugin’s line (no place) is never addressed and, on a row with a step, not drawn (worked out at save)', () => {
    const b = block(9, { postings: [...block(9).postings, line({ account: 'Equity:Plugin', source_index: null })] })
    const v = viewAfter(b, { kind: 'replace_account', from_account: 'Equity:Plugin', to_account: 'X' })
    expect(v.row.lines.map((p) => p.account)).toEqual(['Expenses:Uncategorized', 'Assets:Bank'])
    expect([v.old.size, v.unstated.has('posting:plugin')]).toEqual([0, true])
    expect(shown(viewOf(b, EMPTY_DRAFT)).postings).toHaveLength(3)
  })

  it('a step the server would refuse on this row is reported, never applied or thrown', () => {
    const cases: readonly [HandAction[], string][] = [
      [[{ kind: 'posting', source_index: 5, set: { account: 'X' } }], NO_PLACE],
      [[{ kind: 'posting_remove', source_index: 5 }], NO_PLACE],
      [
        [
          { kind: 'posting_remove', source_index: 1 },
          { kind: 'posting', source_index: 1, set: { account: 'X' } },
        ],
        REMOVED,
      ],
      [
        [
          { kind: 'posting_remove', source_index: 1 },
          { kind: 'posting_remove', source_index: 1 },
        ],
        REMOVED,
      ],
      [[{ kind: 'meta', op: 'remove', key: 'k', source_index: 0 }], POSTING_META],
      [[{ kind: 'meta', op: 'rename', key: 'k', to: 'j' }], RENAME],
      [[{ kind: 'replace_account', to_account: 'X' }], NO_FROM],
    ]
    for (const [actions, why] of cases) {
      const v = viewAfter(block(1), ...actions)
      expect(v.problems).toEqual([{ stepId: `s${String(actions.length - 1)}`, why }])
    }
  })
})

describe('delete, metadata, marks', () => {
  it('a deleted row shows only the delete; Keep brings its edits back', () => {
    const del = viewOf(block(1), steps(block(1), { kind: 'set', field: 'payee', value: 'x' }, { kind: 'delete' }))
    expect([del.kind, shown(del)]).toEqual(['deleted', block(1)])
    const kept = viewAfter(block(1), { kind: 'set', field: 'payee', value: 'x' }, { kind: 'delete' }, { kind: 'keep' })
    expect([kept.kind, kept.row.payee]).toEqual(['edited', 'x'])
  })

  it('the transaction’s metadata changes are listed in order', () => {
    const v = viewAfter(
      block(1),
      { kind: 'meta', op: 'set', key: 'invoice', type: 'text', value: 'A-1' },
      { kind: 'meta', op: 'remove', key: 'old' },
    )
    expect(v.meta.map((m) => [m.op, m.key])).toEqual([
      ['set', 'invoice'],
      ['remove', 'old'],
    ])
  })

  it('only the row’s own steps apply; a dropped step does not', () => {
    let d = ok(
      addHandStep(EMPTY_DRAFT, {
        id: 'a',
        label: '',
        blocks: [block(1), block(2)],
        action: { kind: 'set', field: 'payee', value: 'x' },
        onScreen: everywhere,
        ambiguous: nowhere,
      }),
    )
    expect(viewOf(block(3), d).steps).toEqual([])
    d = ok(dropMine(d, { id: 'x', label: '', rows: [held(1)] }))
    expect(shown(viewOf(block(1), d)).payee).toBe('Café Roma')
    expect(edited(viewOf(block(2), d)).row.payee).toBe('x')
  })

  it('a row changed elsewhere is marked stale and shows the steps on the version given', () => {
    const d = steps(block(1), { kind: 'append', field: 'narration', text: ' (work)' })
    const now = changed(block(1), 'e1', { narration: 'Dinner' })
    const v = edited(viewOf(now, d))
    expect([v.stale, v.row.narration]).toEqual([true, 'Dinner (work)'])
    // the base block the step was made on gives the value the user started from (TS20's three values)
    const base = d.bases.get('t1\u0000h1\u0000d1') as TransactionItem
    expect(edited(viewOf(base, d)).row.narration).toBe('Lunch (work)')
    const settled = ok(rebase(d, { id: 'r', label: '', ambiguous: nowhere, blocks: [now] }).made)
    expect(viewOf(now, settled).stale).toBe(false)
  })

  it('a scope step applies only where the caller marks it, never on an excluded row, in the draft’s order', () => {
    const scope: AllScope = {
      kind: 'all',
      filters: {} as AllScope['filters'],
      excluded: [{ id: 't2', content_hash: 'h2', key_digest: 'd2' }],
      at_step: { ledger_version: 'v', count: 3 },
    }
    let d = ok(
      addHandStep(EMPTY_DRAFT, {
        id: 'h',
        label: '',
        blocks: [block(1)],
        action: { kind: 'set', field: 'narration', value: 'A' },
        onScreen: everywhere,
        ambiguous: nowhere,
      }),
    )
    d = ok(addScopeStep(d, { id: 'all', label: '', scope, action: { kind: 'append', field: 'narration', text: '+' } }))
    d = ok(
      addHandStep(d, {
        id: 'h2',
        label: '',
        blocks: [block(1)],
        action: { kind: 'append', field: 'narration', text: '!' },
        onScreen: everywhere,
        ambiguous: nowhere,
      }),
    )
    expect(edited(viewOf(block(1), d)).row.narration).toBe('A!')
    expect(edited(viewOf(block(1), d, (id) => id === 'all')).row.narration).toBe('A+!')
    expect(viewOf(block(1), d, (id) => id === 'all').steps).toEqual(['h', 'all', 'h2'])
    expect(shown(viewOf(block(2), d, () => true)).narration).toBe('Lunch')
  })

  it('the view never changes the block it is given', () => {
    const b = block(1)
    const snapshot = JSON.stringify(b)
    viewAfter(
      b,
      { kind: 'tags', add: ['x'] },
      { kind: 'posting', source_index: 0, set: { account: 'X', units: '1' } },
      { kind: 'posting_remove', source_index: 1 },
    )
    expect(JSON.stringify(b)).toBe(snapshot)
  })
})
