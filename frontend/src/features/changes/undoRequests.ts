// Where an Undo press goes (S0280, S-U2 U2-10; B.4 `useUndo`): the one undo flow of the open workspace, which the shell's
// `UndoHost` runs (keyed by the workspace, so a switch ends it). Every way in calls here: the saved toast's Undo
// (`useProposal`), the Activity list's ⌥Z and ⋯ menu, a change's page. A toast outlives the component that showed it, so
// the way in is this module, not an injection. One host registers at a time; with none (outside the shell) a press
// says Undo is not available here and sends nothing.
// - A request names the workspace it was made in; the host refuses another's ("This change is in another workspace.";
//   T9: each toast's Undo bound to its workspace).
// - **An undo is running** is kept here, per workspace, not in the host (S0280 fix round 3, red team F3): a host is
//   made anew when its workspace is opened again, and an undo's apply started by the old one may still be in flight.
//   `useUndo` raises it when an undo or a chain starts and lowers it only when its flow is idle and no call is in
//   flight (`useProposal.calling`), never when the host leaves. While it is raised every Undo of that workspace is
//   disabled ("Undo is running."), so a second press never proposes a second undo (T9; S0276 Q1).
// - **"Undo is running." closes when it is no longer true** (S1027, the UX red team's UX-14): the toast a press shows
//   while an undo runs (`tellUndoBlocked`) is dismissed when the last undo of its workspace ends.
import { computed, shallowRef, type ComputedRef } from 'vue'

import { dismissToast, showToast } from '../../components/app/useToasts'
import { OTHER_WORKSPACE, UNDO_RUNNING } from './undoWords'

/** Where the chain starts (D8): the change picked, and the app's key id and its words. */
export interface ChainStart {
  readonly changeId: string
  /** The app's key id (the list's `key` filter; S1006: an app is its key, whatever its name). */
  readonly key: string
  /** The name as the list draws it, in plain text ("Claude Desktop (agent)"). */
  readonly label: string
}

/** What the host does (`useUndo`). */
export interface UndoPort {
  readonly ws: string
  undo(changeId: string): void
  chain(start: ChainStart): void
}

const host = shallowRef<UndoPort | null>(null)

/** The host registers itself; the returned function lets it go (only if it is still the one registered). */
export function registerUndoHost(port: UndoPort): () => void {
  host.value = port
  return () => {
    if (host.value === port) host.value = null
  }
}

/** The undos running, by workspace: how many raised it and have not lowered it yet. */
const runningIn = shallowRef<ReadonlyMap<string, number>>(new Map())
/** The "Undo is running." toasts shown, by workspace: dismissed when its undos end (S1027, UX-14). */
const runningToasts = new Map<string, string>()

/** An undo (or a chain) of workspace `ws` starts; the returned function ends it, once. */
export function raiseUndoRunning(ws: string): () => void {
  const add = (by: number) => {
    const next = new Map(runningIn.value)
    const n = (next.get(ws) ?? 0) + by
    if (n > 0) next.set(ws, n)
    else {
      next.delete(ws)
      const toast = runningToasts.get(ws)
      runningToasts.delete(ws)
      if (toast !== undefined) dismissToast(toast)
    }
    runningIn.value = next
  }
  add(1)
  let lowered = false
  return () => {
    if (lowered) return
    lowered = true
    add(-1)
  }
}

const isRunning = (ws: string) => runningIn.value.has(ws)

/** An undo of the open workspace runs (every Undo waits). */
export const undoRunning: ComputedRef<boolean> = computed(() => host.value !== null && isRunning(host.value.ws))

/** The host for `ws`, or null with the reason told (a toast). */
function hostFor(ws: string): UndoPort | null {
  const h = host.value
  if (h === null) {
    showToast({ tone: 'info', title: 'Undo is not available here.' })
    return null
  }
  if (h.ws !== ws) {
    showToast({ tone: 'info', title: OTHER_WORKSPACE })
    return null
  }
  if (isRunning(ws)) {
    tellUndoBlocked(ws, UNDO_RUNNING)
    return null
  }
  return h
}

/** Says why an Undo of workspace `ws` is not offered now (a toast); "Undo is running." closes when the undo ends. */
export function tellUndoBlocked(ws: string, why: string): void {
  const id = showToast({ tone: 'info', title: why })
  if (why === UNDO_RUNNING && isRunning(ws)) runningToasts.set(ws, id)
}

/** Undo one change of workspace `ws` (Part A "Undo": at once, or the preview). */
export function requestUndo(ws: string, changeId: string): void {
  hostFor(ws)?.undo(changeId)
}

/** Undo this and every later change by an agent, one by one, newest first (D8). */
export function requestUndoChain(ws: string, start: ChainStart): void {
  hostFor(ws)?.chain(start)
}
