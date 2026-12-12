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
