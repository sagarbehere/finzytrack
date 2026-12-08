// Show in Activity (S0263, S-U2 U2-6; Part A "Show in Activity", D3; CAP-ACT-SHOW-IN): a link to Activity with one
// transaction's entry filter (`?entry=<key digest>&entryLabel=…`, lane A's ⌥H builds it) opens the change that wrote it.
// - **One change found** (the list's first answer for that filter holds exactly one change and nothing more to read):
//   its page opens in place of the list (the history entry is replaced, so Back leaves both).
// - **Several** (two transactions written alike, an add followed by an edit): the filtered list stays.
// - **None**: the list, empty, says `NO_CHANGE` (the page's empty state).
// It acts once per arrival of an entry filter: a list the person goes back to, or reads again, is never left by itself.
import { watch, type Ref } from 'vue'
import { useRouter } from 'vue-router'

import type { ActivityRow } from '../../api/schemas'
import { changeRoute } from './changeRoute'

export const NO_CHANGE = {
  title: 'No change in Activity wrote this transaction as it is now.',
  body: 'It may be older than what Activity keeps, or written outside Finzytrack.',
} as const

/** The one change of a list read, or null when it holds none or more than one (or more rows wait to be read). */
function onlyChange(rows: readonly ActivityRow[], total: number | null): string | null {
  const changes = rows.filter((r) => r.change !== null)
  if (changes.length !== 1 || total !== 1) return null
  return changes[0]?.change?.change_id ?? null
}

export interface ShowInActivityInput {
  readonly ws: string
  /** The entry filter the list's rows were read for (undefined: none). */
  readonly entry: () => string | undefined
  /** The rows on screen and the read's count, once the read for the current filters answered (null meanwhile). */
  readonly answer: Ref<{ rows: readonly ActivityRow[]; total: number | null } | null>
}

export function useShowInActivity(input: ShowInActivityInput): void {
  const router = useRouter()
  let handled: string | null = null
  watch(
    [input.entry, input.answer],
    ([entry, answer]) => {
      if (entry === undefined) {
        handled = null
        return
      }
      if (answer === null || handled === entry) return
      handled = entry
      const id = onlyChange(answer.rows, answer.total)
      if (id !== null) void router.replace(changeRoute(input.ws, id))
    },
    { immediate: true },
  )
}
