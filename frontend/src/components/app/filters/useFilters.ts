// A page's filters in step with its URL (S0227; A-transactions.md Part B, B.1.6, B.1.11 row "`useFilters` and the URL";
// Part A "Filter bar": live after a 150 ms pause, no Apply, Back and Forward step through the filters; CAP-TXN-DEEPLINK).
// - **The URL is the source**: `input` (the operation's flat filter input, which is the read's query key, so a new
//   filter starts a new read and Vue Query aborts the older one: P8) and `view` (the sort) are read from the route's
//   query by the schema (`domain/filters.ts`). The bar's `values` change at once as the user acts; the URL, and so the
//   read, follow after `SETTLE_MS` with no further change.
// - **History**: a settled change is a `router.push`, one Back step; while the text field keeps focus, later typing
//   replaces that entry (`historyStep`), so one search is one Back step; after the field loses focus (`endTyping`) the
//   next change pushes again. A change that leaves the URL as it is navigates nowhere.
// - **Arrivals**: a query the bar did not write (Back, Forward, a link, the global search on the same page) resets the
//   values from the URL and drops a pending change; when the schema left a value out, one info toast names it, once per
//   arrival (a navigation that leaves the query as it was is none). Parameters the schema does not know are kept.
//   Changes of another page's route are not ours (the page is leaving) and are ignored.
import { computed, onScopeDispose, shallowRef, watch, type ComputedRef, type Ref, type ShallowRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import type { CivilDate } from '../../../domain/brands'
import {
  chipsOf,
  filterInput,
  menuFields,
  readFilters,
  viewInput,
  writeFilters,
  type Chip,
  type FilterField,
  type FilterSchema,
  type InputLimits,
  type Query,
  type ReadContext,
} from '../../../domain/filters'
import { showToast } from '../useToasts'
import { historyStep, leftOutText, queryKey } from './history'
import { useToday } from './today'

/** The pause after the last change before the URL (and the read) follow (Part A: "live after a 150 ms pause"). */
export const SETTLE_MS = 150

export interface UseFilters<Vs> {
  readonly schema: FilterSchema<Vs>
  /** The bar's values: changed at once by `set`, reset from the URL on an arrival. */
  readonly values: Readonly<Ref<Vs>>
  /** The values the URL holds (what the read uses). */
  readonly applied: ComputedRef<Vs>
  /** The operation's flat filter input, from the URL (the list's and the totals' query). */
  readonly input: ComputedRef<Record<string, unknown>>
  /** The view's part of a list's input (the sort), from the URL. */
  readonly view: ComputedRef<Record<string, unknown>>
  /** The chips for the bar's values. */
  readonly chips: ComputedRef<Chip[]>
  /** The fields "+ Filter" offers. */
  readonly menu: ComputedRef<FilterField<Vs, keyof Vs & string>[]>
  readonly today: () => CivilDate
  /** Changes some values; the URL follows after the pause. `typing`: a keystroke in the text field. */
  set(patch: Partial<Vs>, options?: { typing?: boolean }): void
  /** Removes one field's value (a chip's ×). */
  remove(id: string): void
  /** Every filter removed (v0.3's 7.27, the period to its cleared value), the view kept. */
  clear(): void
  /** The text field lost focus: the next change is a new history entry. */
  endTyping(): void
}

export interface FiltersOptions {
  /** The operation's input limits (`api/limits.ts`): a value the operation would refuse is left out and named. */
  readonly limits?: InputLimits
}

export function useFilters<Vs>(schema: FilterSchema<Vs>, options: FiltersOptions = {}): UseFilters<Vs> {
  const route = useRoute()
  const router = useRouter()
  const today = useToday()
  const page = route.name

  const ctx = (): ReadContext => ({
    today: today(),
    ...(options.limits === undefined ? {} : { limits: options.limits }),
  })
  const read = computed(() => readFilters(schema, route.query as Query, ctx()))
  // typed by hand: `shallowRef`'s conditional return type stays unresolved for a type parameter
  const values: ShallowRef<Vs> = shallowRef(read.value.values)
  let timer: ReturnType<typeof setTimeout> | null = null
  let pendingTyping = false
  /** The current typing session already made its history entry. */
  let typingPushed = false
  /** The query the bar last wrote; its arrival is not an arrival. */
  let written: string | null = null

  const cancel = () => {
    if (timer !== null) clearTimeout(timer)
    timer = null
  }
  onScopeDispose(cancel)

  // the query's identity while this page is shown, else null: a navigation that leaves it as it was (a forced push of
  // the same URL, a popstate to the same entry) is no arrival
  watch(
    () => (route.name === page ? queryKey(route.query as Query) : null),
    (key) => {
      // the page left (another page drawn by the same instance): a pending change is dropped, never written there
      if (key === null) {
        cancel()
        return
      }
      if (key === written) {
        written = null
        return
      }
      written = null
      cancel()
      typingPushed = false
      values.value = read.value.values
      const leftOut = read.value.leftOut
      if (leftOut.length > 0) showToast({ tone: 'info', title: leftOutText(leftOut), key: `filters-left-out:${key}` })
    },
    { immediate: true },
  )

  function commit(): void {
    timer = null
    const query = writeFilters(schema, values.value, route.query as Query)
    const key = queryKey(query)
    if (key === queryKey(route.query)) return
    const step = historyStep(pendingTyping, typingPushed)
    typingPushed = pendingTyping
    written = key
    void (step === 'push' ? router.push({ query: query }) : router.replace({ query: query }))
  }

  function change(next: Vs, typing: boolean): void {
    values.value = next
    cancel()
    pendingTyping = typing
    timer = setTimeout(commit, SETTLE_MS)
  }
  function set(patch: Partial<Vs>, options: { typing?: boolean } = {}): void {
    change({ ...values.value, ...patch }, options.typing === true)
  }

  return {
    schema,
    values,
    applied: computed(() => read.value.values),
    input: computed(() => filterInput(schema, read.value.values, ctx())),
    view: computed(() => viewInput(schema, read.value.values)),
    chips: computed(() => chipsOf(schema, values.value)),
    // (the cast: Vue's unwrapping widens the fields' generic key; the value is the same array)
    menu: computed<FilterField<Vs, keyof Vs & string>[]>(() => menuFields(schema, values.value)),
    today,
    set,
    remove: (id) => {
      set({ [id]: undefined } as Partial<Vs>)
    },
    clear: () => {
      change(schema.cleared(values.value), false)
    },
    endTyping: () => {
      typingPushed = false
    },
  }
}
