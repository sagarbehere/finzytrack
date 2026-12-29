// The paging adapter (A-transactions.md Part B, B.1.3 "The paging adapter"; shared-layer §5 "Paging", SQ2, SQ7; S0226,
// BL-0396): one way for a page to read a list operation (`Page = {items, next_cursor, prev_cursor, total}`) a page at a
// time, over Vue Query's infinite query, for the DataTable.
// - **Bounded** (INV-10): at most `maxListPages` pages are held (the app's `CacheBounds`, provided here by
//   `installListBounds`: `api` may not import `app`); reading on past the bound drops the pages at the other end, and
//   scrolling back reads them again from their `prev_cursor` / `next_cursor` (both directions, SQ7). An invalidation
//   reads the held pages again, one read each (Vue Query re-reads from the first held page's cursor on), plus at most
//   one restart each (P13, P14).
// - **A stale cursor restarts where it was** (P9's adapter half): a page answered `CURSOR_STALE` is read once more from
//   its `details.restart_cursor` inside the query function, so it never reaches the error path or QueryState. A second
//   `CURSOR_STALE` for the same read, `CURSOR_MISMATCH` (a bug) and every other error go to the error path. A restarted
//   page may hold rows the other held pages already have (rows moved since, shared-layer §5): those are dropped by the
//   page's own `key` (transactions may share an `id`, BL-0059, so the page chooses the identity); a twin in a page that
//   was not restarted is never dropped.
// - **One generation** (B.1.3, O6): each held page keeps its answer's `ledger_version`. Pages of two generations (a next
//   page restarted after the ledger changed) are never shown as one: the adapter reads the held pages again once it
//   is idle, and meanwhile reports no generation, so the footer waits ("Totals · computing…"). A `first-page` list
//   (S0252, S0255) is not read here: the version tracker's pause cuts it to its first page and reads that.
// - **Errors as state** (T9): the list's errors never also go to the toasts. The `query` view (for `useQueryState`)
//   counts only the first read and a re-read of what is shown; a failed next or previous page is that end's state
//   (`paging`), the line "Could not load more." with Try again, never the stale strip. While the read of what is
//   shown has failed, no end is asked for (S0255): Try again in the strip comes first. Stated limit: a stale error
//   Try again cannot mend, on a page that offers no step of its own, keeps the ends shut until a newer ledger
//   version or another input reads the list again.
// - The read passes its signal: a newer input starts a new key and Vue Query aborts the older read (P8). The old pages
//   stay on screen while the new input's first page loads (`placeholderData`: "Updating…" over the old rows), and
//   `placeholder` says so (S0257: a page acting on what is shown, such as Mark all, waits for the new input's rows).
// - **Each held page keeps its own read time** (`readAt`, S0257, BL-0443), so a list cut to its first page
//   (`readFirstPageAgain`, the version tracker's) keeps that page's read time, never its last page's.
import {
  keepPreviousData,
  useInfiniteQuery,
  type InfiniteData,
  type Query,
  type QueryClient,
} from '@tanstack/vue-query'
import {
  computed,
  inject,
  toValue,
  watch,
  type App,
  type ComputedRef,
  type InjectionKey,
  type MaybeRefOrGetter,
} from 'vue'

import { generationOf, type LedgerVersion } from '../domain/brands'
import { nowMs } from '../platform/clock'
import type { Api } from './client'
import { AppError } from './errors'
import { queryKey, type QueryKey, type ReadParams, type ReadPath } from './keys'
import type { paths } from './generated/openapi'

/** One page of a list operation, as the server answers it. */
interface CursorPage<T> {
  readonly items: readonly T[]
  readonly next_cursor: string | null
  readonly prev_cursor: string | null
  readonly total: number | null
}

/** A page as the adapter holds it: the answer, its generation, and whether it was read through a restart. `answer` is
 * the whole page as the server sent it, with the fields an operation adds beside the four (S0252: `changes.list`'s
 * `set_aside` and `clients`). */
export interface HeldPage<T> extends CursorPage<T> {
  readonly ledgerVersion: LedgerVersion | null
  readonly restarted: boolean
  /** When its answer arrived (the app's clock; BL-0443: a cut keeps its first page's). */
  readonly readAt: number
  readonly answer: CursorPage<T>
}

/** A path of the contract whose GET answers a page and takes a cursor. */
export type PagedPath = {
  [P in ReadPath]: paths[P] extends {
    get: {
      parameters: { query?: { cursor?: string | null } }
      responses: { 200: { content: { 'application/json': { data: CursorPage<unknown> } } } }
    }
  }
    ? P
    : never
}[ReadPath]

type ItemOf<P extends PagedPath> = paths[P] extends {
  get: { responses: { 200: { content: { 'application/json': { data: CursorPage<infer T> } } } } }
}
  ? T
  : never

/** The whole page a list operation answers, with its own fields beside the four (S0252). */
type PageOf<P extends PagedPath> = paths[P] extends {
  get: { responses: { 200: { content: { 'application/json': { data: infer D } } } } }
}
  ? D
  : never

/** The state of one end of the loaded pages. */
type EndState = 'idle' | 'loading' | 'failed'

/** What the DataTable reads of the paging (its `paging` prop; the same shape as `components/app/table/types.ts`'
 * `TablePaging`, declared on each side since `api` and `components/app` may not import each other). */
interface ListPaging {
  readonly hasNext: boolean
  readonly hasPrevious: boolean
  /** The list is being read (a first read, a re-read or an end): no end is asked for meanwhile. */
  readonly busy: boolean
  readonly next: EndState
  readonly previous: EndState
  /** Asks for the next page; true when its read started (false: busy, or the shown pages' re-read failed). */
  loadNext(): boolean
  loadPrevious(): void
}

// --- The bound --------------------------------------------------------------------------------------------------
const boundKey: InjectionKey<number> = Symbol('ft-list-bounds')
/** Pages held when the app provided no bound (tests of a component alone): the desktop default. */
const DEFAULT_MAX_LIST_PAGES = 10

function checked(maxListPages: number): number {
  if (!Number.isSafeInteger(maxListPages) || maxListPages < 1)
    throw new Error(`maxListPages must be a positive whole number, not ${String(maxListPages)}`)
  return maxListPages
}

/** The app's bound on the pages one list holds (`CacheBounds.maxListPages`). */
export function installListBounds(app: App, maxListPages: number): void {
  app.provide(boundKey, checked(maxListPages))
}

// --- Pure parts ---------------------------------------------------------------------------------------------------
/** The held pages' items in order; a restarted page's item whose key **another** held page has (a page not restarted,
 * or a restarted one before it) is left out. Items within one page are never compared with each other: one answer
 * never repeats a row, so two alike in one page are two transactions (BL-0059: identical entries share their fallback
 * id and their content hash; S0226 verifier F2). Stated limit: an identical twin split across a page that was not
 * restarted and a restarted one cannot be told from a row seen twice by this key, and is drawn once. */
export function heldItems<T>(pages: readonly HeldPage<T>[], key: (item: T) => string): T[] {
  const others = new Set<string>()
  for (const p of pages) if (!p.restarted) for (const item of p.items) others.add(key(item))
  const out: T[] = []
  for (const p of pages) {
    if (!p.restarted) {
      out.push(...p.items)
      continue
    }
    const kept = p.items.filter((item) => !others.has(key(item)))
    out.push(...kept)
    // a later restarted page drops what this one holds (another page), never what it holds itself
    for (const item of kept) others.add(key(item))
  }
  return out
}

/** The one generation every held page was read in; null when they differ, or when none says. */
export function heldGeneration<T>(pages: readonly HeldPage<T>[]): LedgerVersion | null {
  const first = pages[0]?.ledgerVersion ?? null
  if (first === null) return null
  const n = generationOf(first)
  return pages.every((p) => p.ledgerVersion !== null && generationOf(p.ledgerVersion) === n) ? first : null
}

/** The restart cursor of a `CURSOR_STALE` answer, or null for any other error. */
export function restartCursorOf(error: unknown): string | null {
  if (!(error instanceof AppError) || error.code !== 'CURSOR_STALE') return null
  const details = error.details
  if (typeof details !== 'object' || details === null) return null
  const cursor: unknown = (details as { restart_cursor?: unknown }).restart_cursor
  return typeof cursor === 'string' && cursor !== '' ? cursor : null
}

interface PageAnswer<T> {
  readonly data: CursorPage<T>
  readonly meta: { readonly ledger_version: LedgerVersion | null }
}

/** Reads the page at `cursor`; a stale cursor is read once more from its restart cursor (never twice). */
export async function readPage<T>(
  read: (cursor: string | null) => Promise<PageAnswer<T>>,
  cursor: string | null,
): Promise<HeldPage<T>> {
  let answer: PageAnswer<T>
  let restarted = false
  try {
    answer = await read(cursor)
  } catch (error) {
    const restart = restartCursorOf(error)
    if (restart === null) throw error
    answer = await read(restart)
    restarted = true
  }
  const { items, next_cursor, prev_cursor, total } = answer.data
  return {
    items,
    next_cursor,
    prev_cursor,
    total,
    ledgerVersion: answer.meta.ledger_version,
    restarted,
    readAt: nowMs(),
    answer: answer.data,
  }
}

function isPaged(data: unknown): data is InfiniteData<unknown> {
  return (
    typeof data === 'object' &&
    data !== null &&
    Array.isArray((data as { pages?: unknown }).pages) &&
    Array.isArray((data as { pageParams?: unknown }).pageParams)
  )
}

/** Whether `data` is held pages of which every one was read in generation `newest` (or later): `HeldPage.
 * ledgerVersion`. A page that names no version, or data that is not pages, is not known to be current. */
export function pagesCurrentAt(data: unknown, newest: number): boolean {
  if (!isPaged(data) || data.pages.length === 0) return false
  return data.pages.every((page) => {
    const version: unknown = (page as { ledgerVersion?: unknown } | null)?.ledgerVersion
    return typeof version === 'string' && generationOf(version as LedgerVersion) >= newest
  })
}

/** Cuts a paged `query` to its first held page and reads that page again (S0252's first-page rule). The cut keeps
 * the first page's own read time (`HeldPage.readAt`, BL-0443), else the query's, never the cut's, so a failed
 * re-read's stale strip names when what is shown was read. Data that is not pages is only read again. A running read is joined, never cancelled (the version tracker waits for one first). */
export function readFirstPageAgain(client: QueryClient, query: Query): void {
  const data = query.state.data
  if (isPaged(data) && data.pages.length > 1) {
    const first: unknown = (data.pages[0] as { readAt?: unknown } | null)?.readAt
    client.setQueryData(
      query.queryKey,
      { pages: data.pages.slice(0, 1), pageParams: data.pageParams.slice(0, 1) },
      { updatedAt: typeof first === 'number' ? first : query.state.dataUpdatedAt },
    )
  }
  void client.invalidateQueries({ queryKey: query.queryKey, exact: true }, { cancelRefetch: false })
}

// --- The composable -----------------------------------------------------------------------------------------------
export interface CursorPagesOptions<T> {
  /** The item's identity: drops a row seen twice after a restart, and is the table's block id. */
  readonly key: (item: T) => string
  /** A smaller bound than the app's, for this list only (the gallery's paged page: pages leave within a short scroll). */
  readonly maxPages?: number
  /** `first-page` (S0252; S-U2 T6): at a new ledger version only the first page is read again, after a pause
   * (`app/ledgerVersions.ts`); by default every held page is read again at once. */
  readonly refresh?: 'first-page'
}

export interface CursorPages<T, D = CursorPage<T>> {
  /** The held pages as the server answered them, in order (S0252: a page's own fields, such as `changes.list`'s
   * `set_aside`), or undefined before the first answer. */
  readonly answers: ComputedRef<readonly D[] | undefined>
  /** The held pages' items, in order (a row seen twice after a restart drawn once). */
  readonly items: ComputedRef<readonly T[] | undefined>
  /** How many items the read matches (the list's `total`), or null. */
  readonly total: ComputedRef<number | null>
  /** The held page whose counts are reported (`total` is its), the newest generation's: read a page's own counts
   * (S0310: `changes.list`'s `total_changes`) from it, so they are never of another page than `total`. */
  readonly countPage: ComputedRef<D | undefined>
  /** The one generation of the held pages, or null (none yet, or pages of two generations). */
  readonly ledgerVersion: ComputedRef<LedgerVersion | null>
  /** The rows shown are a previous input's, kept while this input's first page reads (S0257). */
  readonly placeholder: ComputedRef<boolean>
  /** The read as `useQueryState` reads it: the first read and a re-read of what is shown only. */
  readonly query: {
    readonly data: ComputedRef<readonly T[] | undefined>
    readonly error: ComputedRef<unknown>
    readonly isFetching: ComputedRef<boolean>
    readonly dataUpdatedAt: ComputedRef<number>
    readonly errorUpdatedAt: ComputedRef<number>
    refetch(options?: { cancelRefetch?: boolean }): Promise<unknown>
  }
  /** The two ends, for the DataTable. */
  readonly paging: ComputedRef<ListPaging>
  /** The infinite query's key (for tests and invalidation). */
  readonly queryKey: ComputedRef<QueryKey>
}

/** Reads list operation `path` with `params` (its filters and sort; the cursor is the adapter's) a page at a time. */
export function useCursorPages<P extends PagedPath>(
  api: Api,
  path: P,
  params: MaybeRefOrGetter<ReadParams<P>>,
  options: CursorPagesOptions<ItemOf<P>>,
): CursorPages<ItemOf<P>, PageOf<P>> {
  type T = ItemOf<P>
  const app = inject(boundKey, DEFAULT_MAX_LIST_PAGES)
  const maxPages = options.maxPages === undefined ? app : Math.min(app, checked(options.maxPages))
  // The generated key of the op with its input, marked as the pages of that read: a plain read of the same input
  // (`readQuery`) holds another shape and must never share its entry. It keeps the op's ['ws', ws, scope] prefix
  // (`ledger`, or `trail` for the change log's list, S1057), so a new ledger version invalidates it like every such
  // read.
  const key = computed((): QueryKey => [...queryKey(path, toValue(params)), 'pages'])

  const result = useInfiniteQuery(
    computed(() => {
      const base = toValue(params)
      const own = key.value
      return {
        queryKey: own,
        queryFn: ({ pageParam, signal }: { pageParam: string | null; signal: AbortSignal }) =>
          readPage<T>((cursor) => {
            const loose = base as { query?: Readonly<Record<string, unknown>> }
            const withCursor = { ...loose, query: { ...loose.query, cursor } }
            return api.get(path, withCursor as ReadParams<P>, signal, own) as Promise<PageAnswer<T>>
          }, pageParam),
        initialPageParam: null as string | null,
        getNextPageParam: (last: HeldPage<T>) => last.next_cursor ?? undefined,
        getPreviousPageParam: (first: HeldPage<T>) => first.prev_cursor ?? undefined,
        maxPages,
        placeholderData: keepPreviousData,
        meta: { errors: 'state' as const, ...(options.refresh === undefined ? {} : { refresh: options.refresh }) },
      }
    }),
  )

  const pages = computed((): readonly HeldPage<T>[] | undefined => {
    const data: InfiniteData<HeldPage<T>> | undefined = result.data.value
    return data?.pages
  })
  const items = computed(() => (pages.value === undefined ? undefined : heldItems(pages.value, options.key)))
  // The rows of a previous input shown while a new input's first page reads (`placeholderData`) have no generation for
  // this input: none is reported, so the new input's totals are never drawn beside the old input's rows (verifier F3)
  const ledgerVersion = computed(() =>
    pages.value === undefined || result.isPlaceholderData.value ? null : heldGeneration(pages.value),
  )
  const counted = computed(() => {
    const held = pages.value ?? []
    // one generation: every page says the same; else the newest page's count
    let best: HeldPage<T> | undefined
    for (const p of held)
      if (best === undefined || (p.ledgerVersion !== null && newer(p.ledgerVersion, best.ledgerVersion))) best = p
    return best
  })
  const total = computed(() => counted.value?.total ?? null)
  const countPage = computed(() => counted.value?.answer as PageOf<P> | undefined)

  // Pages of two generations: read the held pages again once nothing is reading (one invalidation, P14), **once per
  // such state**: a re-read that fails keeps the same data, which is not read again by itself; the failure is the
  // read's (QueryState's stale strip with its Try again; nothing retries by itself, ADR-0037; S0226 verifier F1).
  // A `first-page` list is left to the version tracker's rule (`app/ledgerVersions.ts`; S0255, BL-0440): its pages of
  // two generations come from a newer version, whose pause then cuts it to its first page and reads that alone;
  // reading every held page here at once is what the rule exists to avoid.
  let rereadFor: unknown = null
  watch(
    () => options.refresh === undefined && pages.value !== undefined && mixed(pages.value) && !result.isFetching.value,
    (again) => {
      const data = result.data.value
      if (!again || data === rereadFor) return
      rereadFor = data
      void result.refetch()
    },
  )

  const endFailed = computed(() => result.isFetchNextPageError.value || result.isFetchPreviousPageError.value)
  /** The read of what is shown failed (not an end): the stale strip, or the first read's error. */
  const readFailed = computed(() => result.error.value !== null && !endFailed.value)
  const query = {
    data: items,
    // a failed next or previous page is that end's, never the read's error (no stale strip)
    error: computed(() => (endFailed.value ? null : result.error.value)),
    isFetching: computed(
      () => result.isFetching.value && !result.isFetchingNextPage.value && !result.isFetchingPreviousPage.value,
    ),
    dataUpdatedAt: computed(() => result.dataUpdatedAt.value),
    errorUpdatedAt: computed(() => result.errorUpdatedAt.value),
    refetch: (o?: { cancelRefetch?: boolean }) => result.refetch(o),
  }
  const paging = computed((): ListPaging => ({
    hasNext: result.hasNextPage.value,
    hasPrevious: result.hasPreviousPage.value,
    busy: result.isFetching.value,
    next: result.isFetchingNextPage.value ? 'loading' : result.isFetchNextPageError.value ? 'failed' : 'idle',
    previous: result.isFetchingPreviousPage.value
      ? 'loading'
      : result.isFetchPreviousPageError.value
        ? 'failed'
        : 'idle',
    // no end is asked for while the shown pages' re-read has failed (the stale strip): their cursors are of what was
    // read before, and an end's failure would put the end's line in place of the strip (S0255); Try again comes first
    loadNext() {
      if (result.isFetching.value || readFailed.value) return false
      void result.fetchNextPage()
      return true
    },
    loadPrevious() {
      if (!result.isFetching.value && !readFailed.value) void result.fetchPreviousPage()
    },
  }))
  const answers = computed(() => pages.value?.map((p) => p.answer as PageOf<P>))
  const placeholder = computed(() => result.isPlaceholderData.value)
  return { answers, items, total, countPage, ledgerVersion, placeholder, query, paging, queryKey: key }
}

function newer(a: LedgerVersion, b: LedgerVersion | null): boolean {
  return b === null || generationOf(a) > generationOf(b)
}

function mixed<T>(pages: readonly HeldPage<T>[]): boolean {
  const known = pages.flatMap((p) => (p.ledgerVersion === null ? [] : [generationOf(p.ledgerVersion)]))
  return new Set(known).size > 1
}
