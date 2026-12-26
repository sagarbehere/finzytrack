// [CAP-ACT-REVIEWED] [CAP-ACT-PAGE] [INV-22] The invented Activity server keeps the sidecar's "breaks a reconciled
// balance" rule (S0301, BL-0505; backend `app.changes.activity.flagged_of`): an undone change breaks none now, so the
// `flagged` filter leaves it out and Mark all marks it without counting it left. Must not pass: an undone change under
// `flagged=true`, or counted in `left_flagged`.
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import { serverErrorClasses } from '../../../src/api/generated/errors.gen'
import { ACTIVITY_ERRORS, createActivityServer } from '../../../src/app/gallery/activityServer'
import { HARNESS_WORKSPACE } from '../../../src/app/gallery/tableSpecimen'

const base = `http://127.0.0.1/api/v1/workspaces/${HARNESS_WORKSPACE}/`

type Server = ReturnType<typeof createActivityServer>

async function call(s: Server, path: string, body?: unknown): Promise<Record<string, unknown>> {
  const init = body === undefined ? undefined : { method: 'POST', body: JSON.stringify(body) }
  const answer = await s.respond(new Request(base + path, init))
  const json = (await answer.json()) as { data: Record<string, unknown> }
  return json.data
}

async function undo(s: Server, changeId: string): Promise<void> {
  const plan = await call(s, 'changes.propose_undo', { change_id: changeId })
  await call(s, 'changes.apply', { plan_id: plan['plan_id'], preview_hash: plan['preview_hash'] })
}

const listed = async (s: Server, query: string) =>
  ((await call(s, `changes.list?${query}`))['items'] as { id: string }[]).map((r) => r.id)

describe('the invented server: an undone change is not flagged (S0301)', () => {
  it('the flagged filter leaves an undone change to the other half', async () => {
    const s = createActivityServer({ count: 10 })
    expect(await listed(s, 'flagged=true')).toEqual(['c0', 'c5'])
    await undo(s, 'c0')
    expect(s.undone().get('c0')).toBeDefined()
    expect(await listed(s, 'flagged=true')).toEqual(['c5'])
    expect(await listed(s, 'flagged=false')).toContain('c0')
  })

  it('Mark all marks an undone flagged change and never counts it left', async () => {
    const s = createActivityServer({ count: 10 })
    await undo(s, 'c0')
    const answer = await call(s, 'changes.mark_reviewed', { through: 'c0', reviewed: false, skip_flagged: true })
    expect(answer['left_flagged']).toBe(0)
    expect(s.marked()).toContain('c0')
  })
})

// S0302 (BL-0515; S0301 verifier V3): an undo whose outcome is unknown leaves its change "cannot tell whether undone",
// as the sidecar's undone rule answers it (`undone: null`, `undo_refused: 'cannot_tell'`, `undone_by` the undo), and
// such a change keeps its flag. Must not pass: the change read "not undone" (`undone: false`), or left out of
// `flagged=true` (the mutant `c.undone === false` in `flaggedOf`).
describe('the invented server: an undo of unknown outcome (S0302)', () => {
  for (const answer of [{ error: 'CHANGE_OUTCOME_UNKNOWN' as const }, { status: 'unknown' as const }]) {
    it(`reads "cannot tell whether undone" after ${JSON.stringify(answer)}, and keeps the flag`, async () => {
      const s = createActivityServer({ count: 10 })
      s.applyUndo(answer)
      await undo(s, 'c0')
      const rows = (await call(s, 'changes.list'))['items'] as { id: string; change: Record<string, unknown> }[]
      const c0 = rows.find((r) => r.id === 'c0')?.change
      expect(c0).toMatchObject({ undone: null, undone_by: 'u1', undo_refused: 'cannot_tell' })
      expect(s.undone().get('c0')).toBeUndefined()
      expect(await listed(s, 'flagged=true')).toEqual(['c0', 'c5'])
      const answerMark = await call(s, 'changes.mark_reviewed', { through: 'c0', reviewed: false, skip_flagged: true })
      expect(answerMark['left_flagged']).toBe(1) // c0 (c5 was saved by the window: never left)
      expect(s.marked()).not.toContain('c0')
    })
  }

  it('an undo not saved leaves the change not undone', async () => {
    const s = createActivityServer({ count: 10 })
    s.applyUndo({ status: 'not_applied' })
    await undo(s, 'c0')
    const rows = (await call(s, 'changes.list'))['items'] as { id: string; change: Record<string, unknown> }[]
    expect(rows.find((r) => r.id === 'c0')?.change).toMatchObject({
      undone: false,
      undone_by: null,
      undo_refused: null,
    })
  })
})

// S1027 (the UX red team's UX-18): the invented server answers each error in the registry's words and the contract's
// class, so a page tested over it says what the sidecar would. Must not pass: a code missing from the registry, a
// message, next step or retryable that drifted from it (the stale CHANGE_NOT_FOUND next step and "entries"), or a stale
// code an undo's apply may answer missing.
describe('the invented server: errors as the sidecar answers them (S1027, UX-18)', () => {
  /** The backend registry's specs, read from its source: each code's message, next step and retryable, with Python's
   * adjacent string literals joined. */
  function registry(): Map<string, { message: string; next_step: string; retryable: boolean }> {
    const here = dirname(fileURLToPath(import.meta.url))
    const source = readFileSync(join(here, '../../../../backend/src/app/platform/errors/registry.py'), 'utf8')
    const specs = new Map<string, { message: string; next_step: string; retryable: boolean }>()
    const strings = (text: string) =>
      [...text.matchAll(/"((?:[^"\\]|\\.)*)"/g)].map((m) => (m[1] ?? '').replace(/\\"/g, '"')).join('')
    for (const block of source.split('ErrorSpec(').slice(1)) {
      const code = /^\s*ErrorCode\.([A-Z_]+),/.exec(block)?.[1]
      if (code === undefined) continue
      const field = (name: string) => {
        const m = new RegExp(`\\n\\s*${name}=((?:\\(\\s*)?(?:"(?:[^"\\\\]|\\\\.)*"\\s*(?:#[^\\n]*)?\\s*)+)`).exec(block)
        return m === null ? '' : strings(m[1] ?? '')
      }
      const retry = /\n\s*retryable=(True|False)/.exec(block)?.[1]
      specs.set(code, { message: field('message'), next_step: field('next_step'), retryable: retry === 'True' })
    }
    return specs
  }

  it('every error it answers is the registry’s, in its words', () => {
    const specs = registry()
    expect(specs.size).toBeGreaterThan(50) // the parse read the registry, not nothing
    for (const [code, e] of Object.entries(ACTIVITY_ERRORS)) {
      const spec = specs.get(code)
      expect(spec, code).toBeDefined()
      const { klass, ...words } = e
      expect({ code, ...words }).toEqual({ code, ...spec })
      expect({ code, klass }).toEqual({ code, klass: (serverErrorClasses as Record<string, string>)[code] })
    }
  })

  it('it answers the stale codes an undo’s apply may get, with the contract’s class', async () => {
    for (const code of ['LEDGER_EXTERNALLY_CHANGED', 'PLAN_EXPIRED', 'PLAN_UNKNOWN', 'PREVIEW_STALE'] as const) {
      const s = createActivityServer({ count: 12 })
      s.applyUndo({ error: code })
      const plan = await call(s, 'changes.propose_undo', { change_id: 'c0' })
      const answer = await s.respond(
        new Request(base + 'changes.apply', {
          method: 'POST',
          body: JSON.stringify({ plan_id: plan['plan_id'], preview_hash: plan['preview_hash'] }),
        }),
      )
      const body = (await answer.json()) as { error: { code: string; class: string } }
      expect(body.error.code).toBe(code)
      expect(body.error.class).toBe(serverErrorClasses[code])
    }
  })

  it('a change that was not saved keeps its plan’s net effect, as the trail records it', async () => {
    const s = createActivityServer({ count: 12 })
    const items = (await call(s, 'changes.list'))['items'] as { id: string; change: { net_effect: unknown[] } | null }[]
    expect(items.find((r) => r.id === 'c3')?.change?.net_effect).toHaveLength(2)
    const record = (await call(s, 'changes.get?change_id=c3'))['change'] as { net_effect: unknown[] }
    expect(record.net_effect).toHaveLength(2)
  })
})
