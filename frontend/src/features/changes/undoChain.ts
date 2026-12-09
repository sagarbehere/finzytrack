// "Undo this and every later change by <agent>" (S0280, S-U2 U2-10; Part A "Undo", ways in 4; D8 as narrowed by the
// owner's scope of 2026-12-07: one by one, newest first, each its own undo), pure (INV-12): which changes the chain
// undoes, in order, from a `changes.list` read by that agent's name (newest first: the trail's place, never the clock).
// - **Later** is the list's order: the rows above the picked one. Only changes the agent proposed are taken (the name
//   matched exactly and `kind: agent`): a window change "saved by" that agent, or one of another agent, never is.
// - **Nothing to undo** is skipped: a change already undone, an undo (an undo is never undone), a change not saved.
//   Every other refusal (its own outcome or an undo of it not known, a record by a newer Finzytrack) stays in the list,
//   so the chain stops there with the server's own refusal rather than skip a change it cannot judge.
import type { ActivityRow, ListedChange } from '../../api/schemas'

/** One change the chain undoes. */
export interface ChainItem {
  readonly changeId: string
  readonly summary: string
}

const SKIP: ReadonlySet<ListedChange['undo_refused']> = new Set(['undone', 'an_undo', 'not_applied'])

/** The changes to undo, newest first, from `rows` (newest first, as `changes.list` answers them); `found` false when
 * the picked change is not among them (it is then not undone, nor anything after it). */
export function chainOf(
  rows: readonly ActivityRow[],
  pickedId: string,
  client: string,
): { found: boolean; steps: ChainItem[] } {
  const at = rows.findIndex((r) => r.change?.change_id === pickedId)
  if (at < 0) return { found: false, steps: [] }
  const steps: ChainItem[] = []
  for (const r of rows.slice(0, at + 1)) {
    const c = r.change
    if (c === null || c.proposer.kind !== 'agent' || c.proposer.client !== client) continue
    if (SKIP.has(c.undo_refused)) continue
    steps.push({ changeId: c.change_id, summary: c.summary })
  }
  return { found: true, steps }
}
