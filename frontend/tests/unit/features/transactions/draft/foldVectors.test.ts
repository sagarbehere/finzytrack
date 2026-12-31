// @vitest-environment node
// [INV-02] [CAP-TXN-MODIFIED] The window's fold equals the server's (S1074, BL-1178; the owner's OQ-1 "C", 2026-12-31;
// A-transactions B.2.3 "As built (S1074)"): every case of `corpora/vectors/draft_fold/draft_fold.json`, which the
// server made at random (`backend/scripts/gen_draft_fold_vectors.py`: rows, steps, undos, and the result of
// `app.transactions.fold` over the server's draft), replayed through the window's draft (`draft.ts`: each step an act,
// each undo ⌘Z or a step's own Undo) and drawn by `viewOf`. The window must give the same: the first refused step with
// the same refusal, or on every row the same effect (deleted; each field, tag, link and posting part the server's
// request sets, at the value it sets; no part changed that the request does not set; the same lines removed and
// added; the same metadata changes). The expected values are the server's, never computed here from the window's code.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import type { StepAction, TransactionItem } from '../../../../../src/api/schemas'
import {
  addHandStep,
  EMPTY_DRAFT,
  undo,
  undoLast,
  type Draft,
  type HandAction,
} from '../../../../../src/features/transactions/draft/draft'
import * as view from '../../../../../src/features/transactions/draft/view'
import { viewOf, type EditedLine, type TxnView } from '../../../../../src/features/transactions/draft/view'
import { blockId } from '../../../../../src/features/transactions/view'

type Json = Record<string, unknown>
interface Step {
  id: string
  label: string
  scope: { kind: 'targets'; targets: { id: string; content_hash: string; key_digest: string }[] }
  action: StepAction
}
type Act = { step: Step } | { undo: string }
interface Effect {
  id: string
  content_hash: string
  deleted?: true
  unchanged?: true
  fields?: Json
  tags?: string[]
  links?: string[]
  places?: Record<string, Json>
  added?: Json[]
  meta?: Json[]
}
interface Case {
  id: string
  rows: TransactionItem[]
  acts: Act[]
  result: { refused: { step: string; kind: string } } | { effects: Effect[] }
}

// FT_DRAFT_FOLD_VECTORS: a file of more cases for a hunt (the generator's `--explore`), never the committed run's
const FILE =
  process.env['FT_DRAFT_FOLD_VECTORS'] ??
  fileURLToPath(new URL('../../../../../../corpora/vectors/draft_fold/draft_fold.json', import.meta.url))
const vectors = JSON.parse(readFileSync(FILE, 'utf8')) as { cases: Case[] }

/** The cases' acts through the window's draft, as the page makes them. */
function replay(c: Case): Draft {
  let draft = EMPTY_DRAFT
  const rows = new Map(c.rows.map((r) => [blockId(r), r]))
  for (const act of c.acts) {
    if ('undo' in act) {
      const last = draft.steps.at(-1)
      if (last?.id === act.undo) draft = (undoLast(draft) as { draft: Draft }).draft
      else {
        const made = undo(draft, act.undo)
        if (!made.ok) throw new Error(`${c.id}: the window refused the undo of ${act.undo}: ${made.why}`)
        draft = made.draft
      }
      continue
    }
    const s = act.step
    const made = addHandStep(draft, {
      id: s.id,
      label: s.label,
      blocks: s.scope.targets.map((t) => rows.get(blockId(t as TransactionItem)) as TransactionItem),
      action: s.action as HandAction,
      onScreen: () => true,
      ambiguous: () => false,
    })
    if (!made.ok) throw new Error(`${c.id}: the window refused step ${s.id}: ${made.why}`)
    draft = made.draft
  }
  return draft
}

/** The constant a refusal's name stands for in the window's view (`view.ts` has one per fold refusal). */
function refusalText(kind: string): string {
  const text = (view as unknown as Record<string, unknown>)[kind]
  if (typeof text !== 'string') throw new Error(`the view has no refusal ${kind}`)
  return text
}

const cost = (c: EditedLine['cost_written']): Json | null =>
  c === null ? null : { form: c.form, per: c.per, total: c.total, currency: c.commodity, date: c.date, label: c.label }
// a line with no price has no price currency either (fix round 1: a currency left behind is told apart)
const price = (l: EditedLine): Json | null =>
  l.price_written === null
    ? l.price_commodity === null
      ? null
      : { form: null, number: null, currency: l.price_commodity }
    : { form: l.price_written.form, number: l.price_written.amount, currency: l.price_commodity }
const part = (l: EditedLine, name: string): unknown =>
  name === 'cost' ? cost(l.cost_written) : name === 'price' ? price(l) : l[name as 'account' | 'units' | 'commodity']
const added = (l: EditedLine): Json => ({
  account: l.account,
  units: l.units,
  commodity: l.commodity,
  cost: cost(l.cost_written),
  price: price(l),
})
const metaOf = (m: Extract<StepAction, { kind: 'meta' }>): Json =>
  m.op === 'set' ? { set: m.key, kind: m.type, value: m.value } : { remove: m.key }
const sorted = (names: readonly string[]): string[] => [...new Set(names)].sort()

/** The row's view against the server's effect on it (the file's header). */
function compare(c: Case, item: TransactionItem, v: TxnView, e: Effect): void {
  const at = `${c.id} ${blockId(item)}`
  if (e.deleted === true) {
    expect(v.kind, at).toBe('deleted')
    return
  }
  expect(v.kind, at).not.toBe('deleted')
  if (v.kind !== 'edited') {
    expect(e.unchanged, `${at}: the window draws no step, the server changes the row`).toBe(true)
    return
  }
  const fields = e.fields ?? {}
  const touched = new Set<string>(Object.keys(fields))
  for (const [name, value] of Object.entries(fields)) expect(v.row[name as 'date'], `${at} ${name}`).toEqual(value)
  for (const name of ['tags', 'links'] as const) {
    const now = e[name]
    if (now !== undefined) {
      touched.add(name)
      expect(sorted(v.row[name]), `${at} ${name}`).toEqual(now)
    }
  }
  const lines = new Map<number, EditedLine>()
  for (const l of v.row.lines) if (l.source_index !== null) lines.set(l.source_index, l)
  const places = e.places ?? {}
  const removed = new Set(
    Object.entries(places)
      .filter(([, p]) => p['removed'] === true)
      .map(([i]) => Number(i)),
  )
  const written = new Set(item.postings.flatMap((p) => (p.source_index === null ? [] : [p.source_index])))
  for (const i of written) expect(lines.has(i), `${at} line ${String(i)} removed?`).toBe(!removed.has(i))
  for (const [i, p] of Object.entries(places)) {
    const line = lines.get(Number(i))
    for (const [name, value] of Object.entries(p)) {
      if (name === 'removed') continue
      touched.add(`posting:${i}:${name}`)
      // a line removed later has no value to compare: only that the server set the part too
      if (line !== undefined) expect(part(line, name), `${at} posting ${i} ${name}`).toEqual(value)
      // units the request leaves out are Beancount's to fill in: the line reads "auto" (fix round 1, RT1-3)
      if (line !== undefined && name === 'units') expect(line.auto, `${at} posting ${i} auto`).toBe(value === null)
    }
  }
  // every field the window changed, the server's request sets
  for (const path of v.old.keys()) {
    if (/^posting:\d+$/.test(path) || /^posting:\+\d+$/.test(path)) continue // removed and added lines: compared above
    expect(touched.has(path), `${at}: the window changed ${path}, the server's request does not`).toBe(true)
  }
  expect(v.row.lines.filter((l) => l.source_index === null).map(added), `${at} added lines`).toEqual(e.added ?? [])
  expect(v.meta.map(metaOf), `${at} metadata`).toEqual(e.meta ?? [])
  if (e.unchanged === true) expect(v.old.size, `${at}: the server leaves the row as it is`).toBe(0)
}

describe("the window's fold equals the server's (OQ-1 C; the server's random cases)", () => {
  it('the cases hold every act and every refusal, undos and effects of each kind', () => {
    const kinds = new Set<string>()
    let undos = 0
    for (const c of vectors.cases)
      for (const a of c.acts) {
        if ('undo' in a) undos++
        else kinds.add(a.step.action.kind)
      }
    expect([...kinds].sort()).toEqual(
      [
        'append',
        'delete',
        'keep',
        'links',
        'meta',
        'posting',
        'posting_add',
        'posting_remove',
        'replace_account',
        'set',
        'tags',
      ].sort(),
    )
    expect(undos).toBeGreaterThanOrEqual(30)
    const refusals = new Set(vectors.cases.flatMap((c) => ('refused' in c.result ? [c.result.refused.kind] : [])))
    expect([...refusals].sort()).toEqual(
      ['ADD_META', 'COMPOUND', 'NO_FROM', 'NO_PLACE', 'POSTING_META', 'REMOVED', 'RENAME'].sort(),
    )
    expect(vectors.cases.filter((c) => 'effects' in c.result).length).toBeGreaterThanOrEqual(100)
  })

  it('every case: the same first refused step and refusal, or the same effect on every row', () => {
    for (const c of vectors.cases) {
      const draft = replay(c)
      const order = new Map(draft.steps.map((s, i) => [s.id, i]))
      const views = c.rows.map((r) => [r, viewOf(r, draft)] as const)
      const problems = views
        .flatMap(([, v]) => v.problems)
        .sort((a, b) => (order.get(a.stepId) ?? 0) - (order.get(b.stepId) ?? 0))
      if ('refused' in c.result) {
        const refused = c.result.refused
        const first = problems[0]
        expect(first, `${c.id}: the server refuses step ${refused.step}, the window draws it`).toBeDefined()
        expect(first?.stepId, c.id).toBe(refused.step)
        // the server tells the refusal on the first of the step's rows that meets one, in the step's order
        const step = draft.steps.find((s) => s.id === refused.step)
        const named = step?.scope?.kind === 'targets' ? step.scope.targets : []
        const byRow = new Map(views.map(([r, v]) => [blockId(r), v]))
        const why = named
          .map((t) => byRow.get(blockId(t as TransactionItem))?.problems.find((p) => p.stepId === first?.stepId)?.why)
          .find((w) => w !== undefined)
        expect(why, c.id).toBe(refusalText(refused.kind))
        continue
      }
      expect(problems, `${c.id}: the window refuses a step the server folds`).toEqual([])
      const effects = new Map(c.result.effects.map((e) => [`${e.id}\u0000${e.content_hash}`, e]))
      for (const [item, v] of views) compare(c, item, v, effects.get(`${item.id}\u0000${item.content_hash}`) as Effect)
    }
  })
})
