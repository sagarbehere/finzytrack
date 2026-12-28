// "Undo this and every later change by <agent>" (S0280, S-U2 U2-10; Part A "Undo", ways in 4; D8 as narrowed by the
// owner's scope of 2026-12-07: one by one, newest first, each its own undo), pure (INV-12): which changes the chain
// undoes, in order, from a `changes.list` read by that app's key id (newest first: the trail's place, never the clock).
// - **Later** is the list's order: the rows above the picked one. Only changes the app proposed are taken (its key id,
//   `kind: agent`; S1006, K1c: an app is its key, under every name it had, and never another app that had its name):
//   a window change "saved by" that app, or one of another app, never is.
// - **Nothing to undo** is skipped: a change already undone, an undo (an undo is never undone), a change not saved.
// - **A change that cannot be undone now** (any other `undo_refused`: its own outcome or an undo of it not known, a
//   record by a newer Finzytrack) ends the list there (`blocked`): the chain undoes the ones above it and stops before
//   it, never skipping a change it cannot judge, and its question says so before it starts (S0280 fix round 1, F5:
//   the count is of the changes it will try).
import type { ActivityRow, ListedChange, UndoRefused } from '../../api/schemas'
import { isAiApp } from '../../components/app/party'

/** One change the chain undoes. */
export interface ChainItem {
  readonly changeId: string
  readonly summary: string
}

const SKIP: ReadonlySet<ListedChange['undo_refused']> = new Set(['undone', 'an_undo', 'not_applied'])

/** The first change the chain cannot undo now, and why (the server's `undo_refused`). */
export interface ChainBlock extends ChainItem {
  readonly refused: UndoRefused
  /** The server's `undone_by` (the words of `cannot_tell` depend on it, S0300 fix round 1). */
  readonly undoneBy: string | null
}

/** The changes to undo, newest first, from `rows` (newest first, as `changes.list` answers them), up to the first one
 * that cannot be undone now (`blocked`); `found` false when the picked change is not among them (nothing is then
 * undone). */
export function chainOf(
  rows: readonly ActivityRow[],
  pickedId: string,
  key: string,
): { found: boolean; steps: ChainItem[]; blocked: ChainBlock | null } {
  const at = rows.findIndex((r) => r.change?.change_id === pickedId)
  if (at < 0) return { found: false, steps: [], blocked: null }
  const steps: ChainItem[] = []
  for (const r of rows.slice(0, at + 1)) {
    const c = r.change
    if (c === null || !isAiApp(c.proposer) || c.proposer.key !== key) continue
    if (SKIP.has(c.undo_refused)) continue
    if (c.undo_refused !== null)
      return {
        found: true,
        steps,
        blocked: { changeId: c.change_id, summary: c.summary, refused: c.undo_refused, undoneBy: c.undone_by },
      }
    steps.push({ changeId: c.change_id, summary: c.summary })
  }
  return { found: true, steps, blocked: null }
}
