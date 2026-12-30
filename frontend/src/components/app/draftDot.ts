// The sidebar's dot for a kept draft (S1066, A-transactions TS18; J-D2: "While a workspace has a draft, the sidebar's
// Transactions entry shows a dot (its accessible name "Transactions, unsaved draft")"; B.2.6: the shell imports no
// feature). Per workspace: what the Transactions page's kept draft says (`setDraftDot`), else what the shell read from
// `transactions.drafts.get` when the workspace was first shown (`app/shell/draftDot.ts`). Shown while the draft has
// steps, as the server states them, or the window holds steps not kept yet.
import { shallowRef } from 'vue'

const dots = shallowRef<ReadonlyMap<string, boolean>>(new Map())

export function setDraftDot(ws: string, on: boolean): void {
  if (dots.value.get(ws) === on) return
  const next = new Map(dots.value)
  next.set(ws, on)
  dots.value = next
}

/** True or false once known for `ws`; undefined before anything said. */
export function draftDotOf(ws: string): boolean | undefined {
  return dots.value.get(ws)
}
