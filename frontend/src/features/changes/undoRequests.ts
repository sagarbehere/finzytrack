// Where an Undo press goes (S0280, S-U2 U2-10; B.4 `useUndo`): the one undo flow of the open workspace, which the shell's
// `UndoHost` runs (keyed by the workspace, so a switch ends it). Every way in calls here: the saved toast's Undo
// (`useProposal`), the Activity list's ⌥Z and ⋯ menu, a change's page. A toast outlives the component that showed it, so
// the way in is this module, not an injection. One host registers at a time; with none (outside the shell) a press
// says Undo is not available here and sends nothing.
// - A request names the workspace it was made in; the host refuses another's ("This change is in another workspace.";
//   T9: each toast's Undo bound to its workspace).
// - `running` is true while the host's undo (or chain) runs: every Undo is disabled then ("Undo is running."), so a
//   second press never proposes a second undo (T9; S0276 Q1).
import { computed, shallowRef, type ComputedRef } from 'vue'

import { showToast } from '../../components/app/useToasts'
import { OTHER_WORKSPACE, UNDO_RUNNING } from './undoWords'

/** Where the chain starts (D8): the change picked, and the agent's claimed name and its words. */
export interface ChainStart {
  readonly changeId: string
  /** The claimed name, exactly (the list's `client` filter). */
  readonly client: string
  /** The name as the list draws it, in plain text ("Claude Desktop (agent)"). */
  readonly label: string
}

/** What the host does (`useUndo`). */
export interface UndoPort {
  readonly ws: string
  readonly running: Readonly<{ value: boolean }>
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

/** An undo of this window runs (every Undo waits). */
export const undoRunning: ComputedRef<boolean> = computed(() => host.value?.running.value === true)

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
  if (h.running.value) {
    showToast({ tone: 'info', title: UNDO_RUNNING })
    return null
  }
  return h
}

/** Undo one change of workspace `ws` (Part A "Undo": at once, or the preview). */
export function requestUndo(ws: string, changeId: string): void {
  hostFor(ws)?.undo(changeId)
}

/** Undo this and every later change by an agent, one by one, newest first (D8). */
export function requestUndoChain(ws: string, start: ChainStart): void {
  hostFor(ws)?.chain(start)
}
