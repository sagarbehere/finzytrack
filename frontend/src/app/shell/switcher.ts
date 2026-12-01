// What the switcher list shows for one answer of `GET /api/workspaces` (CAP-WS-SWITCH, CAP-WS-REGISTRY; S0196; the
// switch mock-up, board "1 · Before", frame "1 · The switcher"; owner, 2026-11-30: "The rest looks good"). Pure
// (INV-12): the rows, their order (the last opened first), each status and its words are the server's
// (`app.api.workspaces`); this only adds the tag ("Pinned" or "Recent"), a tone per status code (as the canvas: Available
// in the accent, Blocked in the error colour, Open now and Unavailable muted), where focus starts (the open workspace's
// row, else the first), and what Enter does: the open workspace's row only closes the list (it is open), every other
// row starts a switch to its key, whatever its status: the switch decides, and says why when it cannot open.
import type { WorkspacesData } from '../../api/schemas'
import { afterMessage } from '../../components/app/errorFacts'

type Entry = WorkspacesData['workspaces'][number]

export interface SwitcherRow {
  readonly key: string
  readonly name: string
  readonly tag: 'Pinned' | 'Recent'
  readonly path: string
  /** The status in the server's words. */
  readonly status: string
  readonly tone: 'info' | 'error' | 'muted'
  /** The open workspace's row. */
  readonly open: boolean
}

export type SwitcherView =
  /** The list is being read (each time it opens: an earlier answer may be stale). */
  | { kind: 'loading' }
  /** A failed read: what happened and what to do, in the one AppError's words (EP-27). */
  | { kind: 'failed'; message: string; nextStep: string }
  /** The app's own problem (a registry this app may not write): its words, no row. */
  | { kind: 'problem'; heading: string; cause: string | null; nextStep: string }
  | { kind: 'empty' }
  | { kind: 'rows'; rows: readonly SwitcherRow[]; focus: number }

export type SwitcherPress = { kind: 'close' } | { kind: 'open'; key: string }

const TONES: Record<Entry['status'], SwitcherRow['tone']> = {
  OPEN_NOW: 'muted',
  AVAILABLE: 'info',
  UNAVAILABLE: 'muted',
  BLOCKED: 'error',
}

/** A failed read's words: the AppError's message, next step and whether the server said the data is safe. */
export interface ReadFailure {
  readonly message: string
  readonly nextStep: string
  readonly dataSafe: boolean
}

/** `data` the last answer, `error` a failed read's words, `fetching` a read under way. */
export function switcherView(
  data: WorkspacesData | undefined,
  error: ReadFailure | null,
  fetching: boolean,
): SwitcherView {
  if (fetching) return { kind: 'loading' }
  if (error !== null)
    return { kind: 'failed', message: error.message, nextStep: afterMessage(error.dataSafe, error.nextStep) }
  if (data === undefined) return { kind: 'loading' }
  if (data.problem !== null) {
    return {
      kind: 'problem',
      heading: data.problem.message,
      cause: data.problem.cause,
      nextStep: afterMessage(data.problem.data_safe, data.problem.next_step), // S0203 round 1, V1
    }
  }
  if (data.workspaces.length === 0) return { kind: 'empty' }
  const rows = data.workspaces.map((w): SwitcherRow => ({
    key: w.key,
    name: w.name,
    tag: w.pinned ? 'Pinned' : 'Recent',
    path: w.path,
    status: w.status_text,
    tone: TONES[w.status],
    open: w.status === 'OPEN_NOW',
  }))
  return {
    kind: 'rows',
    rows,
    focus: Math.max(
      0,
      rows.findIndex((r) => r.open),
    ),
  }
}

export function switcherPress(row: SwitcherRow): SwitcherPress {
  return row.open ? { kind: 'close' } : { kind: 'open', key: row.key }
}
