// [CAP-TXN-OPLOG] The window's draft encoder (S1059, A-transactions TS17; B.2.4 "The window's draft encoder"): the
// stage call sends each step field for field (every target once with its base, a scope's exclusions kept, nothing
// added), refuses `drop_mine` and `rebase` until TS20 gives them a wire shape, and a step read back from
// `transactions.drafts.get` (every field written, null for "not given") is the step that was staged. The answer's
// nulls are filled from the contract itself (`contracts/openapi.json`), so the oracle is the server's schema, not this
// code. Invented data (INV-23).
import { readFileSync } from 'node:fs'
import { resolve as resolvePath } from 'node:path'

import { describe, expect, it } from 'vitest'

import type { StepAnswer, StepInput } from '../../../../../src/api/schemas'
import type { DraftStep } from '../../../../../src/features/transactions/draft/draft'
import {
  decodeStep,
  encodeStep,
  NOT_SENT_YET,
  UNKNOWN_STEP,
} from '../../../../../src/features/transactions/draft/encode'

type Json = null | boolean | number | string | Json[] | { [k: string]: Json }
interface Schema {
  readonly $ref?: string
  readonly anyOf?: readonly Schema[]
  readonly oneOf?: readonly Schema[]
  readonly properties?: Readonly<Record<string, Schema>>
  readonly required?: readonly string[]
  readonly items?: Schema
  readonly type?: string
  readonly discriminator?: { readonly mapping: Readonly<Record<string, string>> }
  readonly const?: string
}

const contract = JSON.parse(
  readFileSync(resolvePath(import.meta.dirname, '../../../../../../contracts/openapi.json'), 'utf8'),
) as { components: { schemas: Record<string, Schema> } }
const SCHEMAS = contract.components.schemas

function resolve(s: Schema): Schema {
  return s.$ref === undefined ? s : resolve(SCHEMAS[s.$ref.split('/').at(-1) as string] as Schema)
}

/** The value as the server answers it under `schema`: every property the schema names written, null where absent. */
function answered(value: Json, schema: Schema): Json {
  const s = resolve(schema)
  if (value === null) return null
  const union = s.anyOf ?? s.oneOf
  if (union !== undefined) {
    const branches = union.map(resolve).filter((b) => b.type !== 'null')
    const fit =
      branches.find((b) => {
        const kind = b.properties?.['kind']?.const
        return kind !== undefined && typeof value === 'object' && !Array.isArray(value) && value['kind'] === kind
      }) ??
      branches.find((b) =>
        Array.isArray(value) ? b.type === 'array' : b.type === typeof value || b.properties !== undefined,
      )
    return fit === undefined ? value : answered(value, fit)
  }
  if (Array.isArray(value)) return value.map((v) => (s.items === undefined ? v : answered(v, s.items)))
  if (typeof value === 'object' && s.properties !== undefined) {
    const out: Record<string, Json> = {}
    for (const [k, sub] of Object.entries(s.properties)) out[k] = k in value ? answered(value[k] as Json, sub) : null
    return out
  }
  return value
}

function asAnswer(input: StepInput, id: string): StepAnswer {
  // the server's answer for a staged step: StepAnswer, every field written (S1012's `answered`)
  const filled = answered(
    { ...(input as unknown as Record<string, Json>), id },
    { $ref: '#/components/schemas/StepAnswer' },
  )
  return filled as unknown as StepAnswer
}

const T1 = { id: 't1', content_hash: 'h1', key_digest: 'd1' }
const T2 = { id: 't2', content_hash: 'h2', key_digest: 'd2' }

function step(
  action: DraftStep['action'],
  scope: DraftStep['scope'] = { kind: 'targets', targets: [T1, T2] },
): DraftStep {
  return { id: 'r.0', label: 'Fill account · 2 txns', scope, action, reachedOffScreen: true }
}

const ACTIONS: readonly DraftStep['action'][] = [
  { kind: 'set', field: 'payee', value: null },
  { kind: 'set', field: 'payee', value: '' },
  { kind: 'set', field: 'tags', value: ['a', 'b'] },
  { kind: 'set', field: 'date', value: '2026-12-01' },
  { kind: 'append', field: 'narration', text: ' (work)' },
  { kind: 'tags', add: ['trip'], remove: ['old'] },
  { kind: 'links', add: ['inv-1'] },
  {
    kind: 'posting',
    source_index: 2,
    set: {
      account: 'Assets:Broker',
      units: '-10',
      commodity: 'VTI',
      cost: { form: '{}', per: '502.12', total: '9.95', currency: 'USD', date: '2024-01-05', label: '' },
      price: { form: '@@', number: '2300.00', currency: 'USD' },
    },
  },
  { kind: 'posting', source_index: 0, clear: ['units', 'cost'] },
  {
    kind: 'posting_add',
    posting: {
      account: 'Expenses:Fees',
      units: '1.00',
      commodity: 'USD',
      meta: [{ key: 'k', type: 'number', value: '1' }],
    },
  },
  { kind: 'posting_remove', source_index: 1 },
  { kind: 'replace_account', from_account: 'Expenses:Uncategorized', to_account: 'Expenses:Food' },
  { kind: 'meta', op: 'set', key: 'invoice', type: 'amount', value: '10 USD' },
  { kind: 'meta', op: 'remove', key: 'invoice', source_index: 0 },
  { kind: 'meta', op: 'rename', key: 'a', to: 'b' },
  { kind: 'delete' },
  { kind: 'keep' },
]

const ALL: DraftStep['scope'] = {
  kind: 'all',
  filters: { account: 'Expenses:Uncategorized', account_match: 'subtree', amount_min: '0.50' } as never,
  excluded: [T2],
  at_step: { ledger_version: 'v7', count: 4213 },
}

const ADD: DraftStep['action'] = {
  kind: 'add',
  transaction: {
    date: '2026-12-01',
    flag: '!',
    narration: 'New',
    tags: ['x'],
    postings: [{ account: 'Expenses:Food', units: '5.00', commodity: 'EUR' }, { account: 'Assets:Bank' }],
  },
}

describe('encode', () => {
  it('every action kind, on targets and on all matching, is sent field for field', () => {
    for (const action of ACTIONS)
      for (const scope of [step(action).scope, ALL]) {
        const s = step(action, scope)
        expect(encodeStep(s)).toEqual({
          ok: true,
          input: { label: s.label, scope, action, reached_off_screen: true },
        })
      }
    const add = encodeStep(step(ADD, null))
    expect(add).toEqual({ ok: true, input: { label: 'Fill account · 2 txns', action: ADD, reached_off_screen: true } })
  })

  it('keeps every target once, in order, with its base, and a scope’s exclusions', () => {
    const e = encodeStep(step({ kind: 'delete' }))
    expect(e.ok && e.input.scope).toEqual({ kind: 'targets', targets: [T1, T2] })
    const a = encodeStep(step({ kind: 'delete' }, ALL))
    expect(a.ok && a.input.scope).toMatchObject({ excluded: [T2], at_step: { ledger_version: 'v7', count: 4213 } })
  })

  it('the input shares nothing with the draft (a later change to it changes no step)', () => {
    const s = step({ kind: 'tags', add: ['a'] })
    const e = encodeStep(s)
    if (!e.ok) throw new Error(e.why)
    ;(e.input.action as { add: string[] }).add.push('b')
    ;(e.input.scope as { targets: unknown[] }).targets.pop()
    expect(s.action).toEqual({ kind: 'tags', add: ['a'] })
    expect(s.scope).toEqual({ kind: 'targets', targets: [T1, T2] })
  })

  it('drop_mine and rebase are not sent until TS20 gives them a wire shape', () => {
    expect(encodeStep({ ...step({ kind: 'drop_mine', targets: [T1] }), scope: null })).toEqual({
      ok: false,
      why: NOT_SENT_YET,
    })
    expect(encodeStep({ ...step({ kind: 'rebase', targets: [T1] }), scope: null })).toEqual({
      ok: false,
      why: NOT_SENT_YET,
    })
  })
})

describe('decode: a step read back is the step staged', () => {
  it('each kind and scope round-trips through the server’s answer (every field written, nulls for not given)', () => {
    const cases = [
      ...ACTIONS.flatMap((a) => [step(a), step(a, ALL)]),
      step(ADD, null),
      { ...step({ kind: 'set', field: 'flag', value: '*' }), reachedOffScreen: false },
    ]
    for (const s of cases) {
      const e = encodeStep(s)
      if (!e.ok) throw new Error(e.why)
      const back = decodeStep(asAnswer(e.input, s.id))
      expect(back).toEqual({ ok: true, step: JSON.parse(JSON.stringify(s)) as DraftStep })
      const again = back.ok ? encodeStep(back.step) : null
      expect(again).toEqual(e)
    }
  })

  it('a generated set of steps round-trips (seeded; every optional part given or left out)', () => {
    let seed = 20261229
    const rnd = (): number => {
      seed = (seed * 1103515245 + 12345) % 2 ** 31
      return seed / 2 ** 31
    }
    const maybe = <T>(v: T): T | undefined => (rnd() < 0.5 ? v : undefined)
    const strip = (o: Record<string, unknown>): Record<string, unknown> =>
      Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined))
    for (let i = 0; i < 300; i++) {
      const cost = strip({
        form: rnd() < 0.5 ? '{}' : '{{}}',
        per: maybe('1.5'),
        total: maybe('9'),
        currency: maybe('USD'),
        date: maybe('2024-01-01'),
        label: maybe('lot'),
      })
      const set = strip({
        account: maybe('A:B'),
        units: maybe('-1.000'),
        commodity: maybe('EUR'),
        cost: maybe(cost),
        price: maybe({ form: '@', number: '2', currency: 'USD' }),
      })
      const actions: DraftStep['action'][] = [
        {
          kind: 'posting',
          source_index: Math.floor(rnd() * 4),
          set: { account: 'A', ...set },
          ...(rnd() < 0.5 ? { clear: [] } : {}),
        },
        { kind: 'set', field: 'payee', value: rnd() < 0.5 ? null : 'p' },
        strip({
          kind: 'meta',
          op: 'set',
          key: 'k',
          type: 'text',
          value: 'v',
          source_index: maybe(1),
        }) as DraftStep['action'],
        { kind: 'tags', ...(rnd() < 0.5 ? { add: ['a'] } : { remove: ['b'] }) },
      ]
      const action = actions[Math.floor(rnd() * actions.length)] as DraftStep['action']
      const scope: DraftStep['scope'] =
        rnd() < 0.5 ? { kind: 'targets', targets: [T1] } : { ...ALL, ...(rnd() < 0.5 ? { excluded: [] } : {}) }
      const s = step(action, scope)
      const e = encodeStep(s)
      if (!e.ok) throw new Error(e.why)
      const back = decodeStep(asAnswer(e.input, `r.${String(i)}`))
      expect(back.ok && encodeStep(back.step)).toEqual(e)
    }
  })

  it('set payee null stays null; any other null is "not given"', () => {
    const e = encodeStep(step({ kind: 'set', field: 'payee', value: null }))
    if (!e.ok) throw new Error(e.why)
    const back = decodeStep(asAnswer(e.input, 'r.0'))
    expect(back.ok && back.step.action).toEqual({ kind: 'set', field: 'payee', value: null })
    const answer = asAnswer(
      {
        label: '',
        reached_off_screen: false,
        scope: { kind: 'targets', targets: [T1] },
        action: { kind: 'posting', source_index: 0, set: { account: 'A' } },
      },
      'r.0',
    ) as unknown as { action: { set: Record<string, unknown>; clear: unknown } }
    // the answer writes every field: the filler is not a no-op
    expect(answer.action.set).toEqual({ account: 'A', units: null, commodity: null, cost: null, price: null })
    expect(answer.action.clear).toBeNull()
    const p = decodeStep(
      asAnswer(
        {
          label: '',
          reached_off_screen: false,
          scope: { kind: 'targets', targets: [T1] },
          action: { kind: 'posting', source_index: 0, set: { account: 'A' } },
        },
        'r.0',
      ),
    )
    expect(p.ok && p.step.action).toEqual({ kind: 'posting', source_index: 0, set: { account: 'A' } })
  })

  it('refuses whole a step of a kind or scope this build does not know, or an add with rows', () => {
    const base = { id: 'r.0', label: '', reached_off_screen: false }
    const bad = [
      { ...base, scope: { kind: 'targets', targets: [T1] }, action: { kind: 'suggested' } },
      { ...base, scope: { kind: 'some', targets: [T1] }, action: { kind: 'delete' } },
      { ...base, scope: null, action: { kind: 'delete' } },
      { ...base, scope: { kind: 'targets', targets: [T1] }, action: { kind: 'add', transaction: {} } },
      { ...base, scope: null, action: null },
    ]
    for (const b of bad) expect(decodeStep(b as unknown as StepAnswer)).toEqual({ ok: false, why: UNKNOWN_STEP })
  })

  it('[inventory] the one required part of a step that may be null is set’s value (I10)', () => {
    const found = new Set<string>()
    const seen = new Set<string>()
    const visit = (s: Schema, at: string): void => {
      if (s.$ref !== undefined) {
        const name = s.$ref.split('/').at(-1) as string
        if (seen.has(name)) return
        seen.add(name)
        visit(SCHEMAS[name] as Schema, name)
        return
      }
      for (const b of [...(s.anyOf ?? []), ...(s.oneOf ?? [])]) visit(b, at)
      if (s.items !== undefined) visit(s.items, at)
      for (const [k, sub] of Object.entries(s.properties ?? {})) {
        const r = resolve(sub)
        const nullable = (r.anyOf ?? []).some((b) => resolve(b).type === 'null') || r.type === 'null'
        if (nullable && (s.required ?? []).includes(k)) found.add(`${at}.${k}`)
        visit(sub, at)
      }
    }
    visit({ $ref: '#/components/schemas/StepInput' }, 'StepInput')
    expect([...found]).toEqual(['SetField.value'])
    // the visit reached every action kind (counts in): twelve actions, two scopes
    for (const name of [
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
      'TargetsScope',
      'AllScope',
    ])
      expect(seen.has(name)).toBe(true)
  })
})
