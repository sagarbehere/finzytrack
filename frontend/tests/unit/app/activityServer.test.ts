// [CAP-ACT-REVIEWED] [CAP-ACT-PAGE] [INV-22] The invented Activity server keeps the sidecar's "breaks a reconciled
// balance" rule (S0301, BL-0505; backend `app.changes.activity.flagged_of`): an undone change breaks none now, so the
// `flagged` filter leaves it out and Mark all marks it without counting it left. Must not pass: an undone change under
// `flagged=true`, or counted in `left_flagged`.
import { describe, expect, it } from 'vitest'

import { createActivityServer } from '../../../src/app/gallery/activityServer'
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
