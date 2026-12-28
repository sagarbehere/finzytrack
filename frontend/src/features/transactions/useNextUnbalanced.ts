// ⌥U, the next unbalanced transaction (S1046, A-transactions TS12; Part A keyboard map and R2-T24; "Where focus goes":
// ⌥U → the unbalanced row). From the focused row, the next loaded row Beancount reports as not balancing, in the list's
// order (`nextUnbalancedIndex`); focus goes to it (the row; its Amount cell once the grid is in cell mode, TS15).
// **Past the loaded rows** it reads the next pages through the list's own paging (`loadNext`, asked only when that end
// is idle and nothing is being read, so the table's own scroll-driven reads and this never ask twice), "Searching…
// Esc stops" meanwhile, until it finds one. What it says is stated by the server, never inferred:
// - "No more unbalanced transactions below." only when the list answered that no page is left after the last one
//   searched (`hasNext` false, nothing being read), for the same read (its read key) at one generation.
// - A page that fails, or a list that does not start the read (its shown pages' re-read failed: the stale strip and
//   its Try again come first, `loadNext` answers false): "Could not load more, so the search stopped." (the end's own
//   "Could not load more." and Try again stay on the table); never "no more".
// - A read that ends with the same last row while the list still says a page is left (a page with no rows):
//   "The next page added no rows, so the search stopped."; never "no more", never a wait with no end (verifier F2).
// - A new filter or sort, or a ledger change (another generation, or the last searched row gone): the search stops,
//   "The list changed, so the search stopped."; never "no more" about a list it did not finish.
// - Esc (the table asks the page first, `escapeFirst`, so it does not also clear the selection) or the Stop button:
//   "Search stopped."
// The URL and the history are never touched (R2-D31). Stated limit: a list whose pages are let go at the top while it
// reads on (past 10 pages) keeps only the last 10 held; the row found is among them.
import { ref, watch, type Ref } from 'vue'

import type { LedgerVersion } from '../../domain/brands'
import type { TablePaging } from '../../components/app/table/types'
import { showToast } from '../../components/app/useToasts'
import { nextUnbalancedIndex, type TxnBlock } from './view'

export const NO_MORE = 'No more unbalanced transactions below.'
export const PAGE_FAILED = 'Could not load more, so the search stopped.'
export const LIST_CHANGED = 'The list changed, so the search stopped.'
export const STOPPED = 'Search stopped.'
export const NO_ROWS = 'The next page added no rows, so the search stopped.'

export interface NextUnbalancedInput {
  readonly blocks: Readonly<Ref<readonly TxnBlock[]>>
  readonly paging: Readonly<Ref<TablePaging>>
  readonly readKey: Readonly<Ref<string>>
  readonly ledgerVersion: Readonly<Ref<LedgerVersion | null>>
  /** Makes the loaded block `id` the active one and focuses it (the DataTable's `activateBlock`). */
  activate(id: string): Promise<boolean>
}

type Outcome = 'more' | 'end' | 'failed' | 'empty' | 'changed' | 'stopped'

export function useNextUnbalanced(input: NextUnbalancedInput) {
  const searching = ref(false)
  /** The last search's stop, said on the page ("Search stopped."); empty otherwise. */
  const said = ref('')
  const stopped = ref(false)

  function stop(): void {
    if (searching.value) stopped.value = true
  }

  /** Waits for the page after `last` (asking for it when that end is idle), or for a reason to stop. */
  function nextPage(last: string | null, key: string, version: LedgerVersion | null): Promise<Outcome> {
    let asked = false
    /** The asked page's read was seen under way: its end, with no new last row, is a page that added none. */
    let reading = false
    const check = (): Outcome | null => {
      if (stopped.value) return 'stopped'
      if (input.readKey.value !== key) return 'changed'
      const p = input.paging.value
      const now = input.ledgerVersion.value
      if (now !== version && !(now === null && p.busy)) return 'changed'
      if (p.next === 'failed') return 'failed'
      if (p.next === 'loading') {
        if (asked) reading = true
        return null
      }
      if (p.busy) return null
      if ((input.blocks.value.at(-1)?.id ?? null) !== last) return 'more'
      if (!p.hasNext) return 'end'
      if (reading) return 'empty'
      if (!asked) {
        asked = true
        if (!p.loadNext()) return 'failed'
        reading = input.paging.value.next === 'loading'
      }
      return null
    }
    return new Promise((resolve) => {
      const first = check()
      if (first !== null) {
        resolve(first)
        return
      }
      const unwatch = watch([input.blocks, input.paging, input.readKey, input.ledgerVersion, stopped], () => {
        const outcome = check()
        if (outcome === null) return
        unwatch()
        resolve(outcome)
      })
    })
  }

  /** ⌥U from the block `fromId` (null: from the top). */
  async function run(fromId: string | null): Promise<void> {
    if (searching.value) return
    said.value = ''
    const list = input.blocks.value
    const from = fromId === null ? -1 : list.findIndex((b) => b.id === fromId)
    const at = nextUnbalancedIndex(list, from < 0 ? null : from)
    const found = at === null ? undefined : list[at]
    if (found !== undefined) {
      await input.activate(found.id)
      return
    }
    const key = input.readKey.value
    const version = input.ledgerVersion.value
    let last = list.at(-1)?.id ?? null
    searching.value = true
    stopped.value = false
    try {
      for (;;) {
        const outcome = await nextPage(last, key, version)
        if (outcome === 'end') {
          showToast({ tone: 'info', title: NO_MORE })
          return
        }
        if (outcome === 'failed' || outcome === 'empty') {
          showToast({ tone: 'info', title: outcome === 'failed' ? PAGE_FAILED : NO_ROWS })
          return
        }
        if (outcome !== 'more') {
          said.value = outcome === 'stopped' ? STOPPED : LIST_CHANGED
          return
        }
        const blocks = input.blocks.value
        const after = last === null ? -1 : blocks.findIndex((b) => b.id === last)
        if (last !== null && after < 0) {
          said.value = LIST_CHANGED
          return
        }
        const next = nextUnbalancedIndex(blocks, after < 0 ? null : after)
        const hit = next === null ? undefined : blocks[next]
        if (hit !== undefined) {
          await input.activate(hit.id)
          return
        }
        last = blocks.at(-1)?.id ?? null
      }
    } finally {
      searching.value = false
      stopped.value = false
    }
  }

  return { searching, said, run, stop }
}
