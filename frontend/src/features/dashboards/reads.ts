// The dashboards page's reads (S2538; B-boards B.2; ADR-0037): the list, a dashboard's recipe, and its runs. Errors are
// state: the page shows them in place, never as a toast.
// **A run's answer names what it answers** (EP-33): it is kept with the key of the question it was asked with, and
// `answer` is that of the question on screen or null, so an old run's late answer is never drawn for new choices,
// whether or not it could still be aborted. A question nobody shows any more aborts its request (Vue Query's signal),
// which ends the run (S2517). Each of a tab's runs takes its turn in the tab's lane (`lane.ts`).
// **A question belongs to the day it is asked on** (`day`, in its key): "Current year" asked yesterday is another
// question, so an answer kept from another day is never drawn for today. The day is this computer's when the page asks;
// where a run says another one, the run is right, and the question is asked as of that day.
import { hashKey, useQuery } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { postReadQuery, readQuery, useApi } from '../../api/client'
import type { DashboardItem } from '../../api/schemas'
import type { Query } from './address'
import type { Lane } from './lane'

const LIST = '/api/w/{ws}/ops/dashboards.list' as const
const GET = '/api/w/{ws}/ops/dashboards.get' as const
const RUN = '/api/w/{ws}/ops/dashboards.run' as const
const IN_PLACE = { errors: 'state' as const }

/** A dashboard that can be opened: a file that is not shown has no source. */
export interface OpenItem extends DashboardItem {
  readonly id: string
}
export const openItems = (items: readonly DashboardItem[]): readonly OpenItem[] =>
  items.filter((i): i is OpenItem => i.id !== null && i.source !== null)
export const titleOf = (item: OpenItem): string => item.title ?? item.id

/** Every dashboard of the workspace `ws()` (null: no read). */
export function useDashboards(ws: () => string | null) {
  const api = useApi()
  return useQuery(
    computed(() => {
      const key = ws()
      const read = readQuery(api, LIST, { path: { ws: key ?? 'none' } })
      return { ...read, enabled: key !== null, meta: IN_PLACE }
    }),
  )
}

export function useRecipe(ws: string, id: string) {
  return useQuery({ ...readQuery(useApi(), GET, { path: { ws }, query: { id } }), meta: IN_PLACE })
}

interface Asked {
  readonly id: string
  readonly params: Query
  /** The one card to run, with its own choices. */
  readonly card?: { readonly id: string; readonly params: Query }
  /** The one card to check: the question is what the defaults are, which every answer says. */
  readonly check?: string
}

/** The run `asked()` gives (null: none is wanted); `day`: the day the page asks on. */
export function useRun(ws: string, lane: Lane, day: Ref<string>, asked: () => Asked | null) {
  const api = useApi()
  const wanted = computed(() => {
    const a = asked()
    if (a === null) return null
    const own =
      a.check !== undefined
        ? { widgets: [a.check] }
        : a.card === undefined
          ? {}
          : { widgets: [a.card.id], widget_params: { [a.card.id]: a.card.params } }
    const read = postReadQuery(
      api,
      RUN,
      { path: { ws } },
      { id: a.id, params: a.params, ...own, check_only: a.check !== undefined },
      [day.value],
    )
    return { read, day: day.value, key: hashKey(read.queryKey) }
  })
  const query = useQuery(
    computed(() => {
      const w = wanted.value
      return {
        queryKey: w?.read.queryKey ?? ['ws', ws, 'ledger', 'no run'],
        queryFn: async ({ signal }: { signal: AbortSignal }) => {
          if (w === null) throw new Error('no run is wanted')
          const run = await lane.run(signal, () => w.read.queryFn({ signal }))
          if (run.today !== w.day) day.value = run.today
          return { key: w.key, run }
        },
        enabled: w !== null,
        meta: IN_PLACE,
      }
    }),
  )
  const answer = computed(() => {
    const got = query.data.value
    return got !== undefined && got.key === wanted.value?.key ? got.run : null
  })
  return { query, answer }
}
