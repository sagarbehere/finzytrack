// The error dialog's store (BL-0352; ARCHITECTURE.md §6.4; S0203, the owner's picks E7a and E8a on the batch 5
// mock-up, 2026-12-01). The dialog is for errors that have no place on screen (a press, work in the background); a
// page's read error stays in the page (QueryState). One dialog at a time, app-wide (as useConfirm's question): the same
// code again while it is open counts "×N"; another error is refused (`false`) and the caller shows it as a sticky
// error toast, so dialogs never stack and no error is silent. With no host mounted it is refused too.
import { computed, shallowRef } from 'vue'

import type { ErrorFacts } from './errorFacts'

export interface DialogError {
  readonly facts: ErrorFacts
  /** When it happened (ms since the epoch), if known: for the diagnostics. */
  readonly at: number | null
  /** How many times it came while open. */
  readonly count: number
  /** Reload for a conflict (reads the page's data again), else null. */
  readonly reload: (() => void) | null
}

const current = shallowRef<DialogError | null>(null)
const hosts = shallowRef<readonly symbol[]>([])

/** The error the dialog shows, or null. */
export const openDialogError = computed(() => current.value)

export interface DialogOptions {
  at?: number | null
  reload?: (() => void) | null
}

/** Shows `facts` in the dialog; false when it cannot (no host, or another error is open): show a toast then. */
export function showErrorDialog(facts: ErrorFacts, options: DialogOptions = {}): boolean {
  if (hosts.value.length === 0) return false
  const open = current.value
  if (open !== null) {
    if (open.facts.code !== facts.code) return false
    current.value = { ...open, count: open.count + 1 }
    return true
  }
  current.value = { facts, at: options.at ?? null, count: 1, reload: options.reload ?? null }
  return true
}

export function closeErrorDialog(): void {
  current.value = null
}

export function claimErrorHost(id: symbol): void {
  if (hosts.value.length > 0)
    console.error('A second ErrorHost is mounted; only the first one shows errors (ADR-0035).')
  hosts.value = [...hosts.value, id]
}

/** A host leaves; if it was the one showing, the open error closes (a later error falls back to a toast if none is
 * left). */
export function releaseErrorHost(id: symbol): void {
  const showing = hosts.value[0] === id
  hosts.value = hosts.value.filter((h) => h !== id)
  if (showing) current.value = null
}

export const isShowingErrorHost = (id: symbol): boolean => hosts.value[0] === id
