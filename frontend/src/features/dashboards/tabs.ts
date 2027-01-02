// The open dashboards (S2538; B-boards "Tabs"; CAP-DASH-TABS): which, in what order, each with its own choices, and the
// one last shown, kept per workspace on this computer (`dashboards.tabs`). Pure: each act gives the new tabs.
import { type Query } from './address'

export interface Tab {
  readonly id: string
  /** Its address's choices ([UX4-D3]: each tab keeps its own). */
  readonly query: Query
  /** Its file and its title, as the list last gave them: a file with a mistake in it may have no id, and is then known
   * by its name alone. */
  readonly file?: { readonly path: string; readonly title: string }
}
export interface Tabs {
  readonly open: readonly Tab[]
  readonly shown: string | null
}

/** v0.3's first tabs ([UX-A11]); one the workspace does not have is left out. */
const DEFAULTS = ['financial-overview', 'year-summary', 'month-summary']
/** No list of tabs grows past this (INV-10); a further one takes the place of the first. */
const MAX_TABS = 50

/** The tabs kept in storage; the defaults for a workspace that has none, or whose record cannot be read. */
export function readTabs(stored: unknown): Tabs {
  const record = typeof stored === 'object' && stored !== null ? (stored as Readonly<Record<string, unknown>>) : {}
  const open = record['open']
  if (!Array.isArray(open)) return { open: DEFAULTS.map((id) => ({ id, query: {} })), shown: null }
  const tabs: Tab[] = []
  for (const one of open as readonly unknown[]) {
    if (typeof one !== 'object' || one === null) continue
    const { id, query, file } = one as { id?: unknown; query?: unknown; file?: unknown }
    if (typeof id !== 'string' || tabs.some((t) => t.id === id)) continue
    const texts = Object.entries(typeof query === 'object' && query !== null ? query : {}).filter(
      (e): e is [string, string] => typeof e[1] === 'string',
    )
    const { path, title } = (typeof file === 'object' && file !== null ? file : {}) as Record<string, unknown>
    tabs.push({
      id,
      query: Object.fromEntries(texts),
      ...(typeof path === 'string' && typeof title === 'string' ? { file: { path, title } } : {}),
    })
  }
  return { open: tabs.slice(0, MAX_TABS), shown: typeof record['shown'] === 'string' ? record['shown'] : null }
}

/** Without the tabs whose dashboard is not there. */
export const existing = (tabs: Tabs, there: (tab: Tab) => boolean): Tabs => ({
  ...tabs,
  open: tabs.open.filter(there),
})

/** Each tab with the file `fileOf` gives for its dashboard; one it gives none for keeps what it had. */
export const filed = (tabs: Tabs, fileOf: (id: string) => Tab['file']): Tabs => ({
  ...tabs,
  open: tabs.open.map((t) => {
    const file = fileOf(t.id)
    return file === undefined ? t : { ...t, file }
  }),
})

/** The tab an address without one means: the one last shown, else the first. */
export const resumed = (tabs: Tabs): Tab | null => tabs.open.find((t) => t.id === tabs.shown) ?? tabs.open[0] ?? null

/** Shows dashboard `id` with the choices `query`: in its tab when it is open, else in a new one at the end. */
export function show(tabs: Tabs, id: string, query: Query): Tabs {
  if (tabs.open.some((t) => t.id === id))
    return { open: tabs.open.map((t) => (t.id === id ? { ...t, query } : t)), shown: id }
  return { open: [...tabs.open, { id, query }].slice(-MAX_TABS), shown: id }
}

/** Without tab `id`; when it was shown, its right neighbour is, else its left. */
export function close(tabs: Tabs, id: string): Tabs {
  const at = tabs.open.findIndex((t) => t.id === id)
  if (at < 0) return tabs
  const open = tabs.open.filter((t) => t.id !== id)
  return { open, shown: tabs.shown === id ? ((open[at] ?? open[at - 1])?.id ?? null) : tabs.shown }
}

/** Tab `id` at the place `to`. */
export function move(tabs: Tabs, id: string, to: number): Tabs {
  const tab = tabs.open.find((t) => t.id === id)
  if (tab === undefined) return tabs
  const rest = tabs.open.filter((t) => t.id !== id)
  return { ...tabs, open: [...rest.slice(0, to), tab, ...rest.slice(to)] }
}
