// The open dashboards in step with the address (S2538; B-boards "Tabs", "URL"). The address is the source: it names the
// dashboard shown and its choices, so Back, Forward, a link and a bookmark all act the same way. Nothing is judged
// before the list of dashboards has answered: then an address with no dashboard takes the tab last shown; one whose
// dashboard is not open opens it; one whose dashboard is not there says so and shows the first tab. A tab goes when its
// dashboard's file is gone, never for a mistake in it: the list then gives the file without a dashboard, and the tab,
// which kept the file's name, stays with its choices and says why. Each window has its own tabs (the owner, 2027-01-02):
// it reads them when the page opens and writes them at each change; the last write stands.
import { computed, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { showToast } from '../../components/app/useToasts'
import { parseWorkspaceKey } from '../../domain/brands'
import { workspaceStorage } from '../../platform/storage'
import { plainQuery, sameQuery, tabOf, withoutTab, withTab, type Query } from './address'
import type { DashboardItem } from '../../api/schemas'
import { openItems, titleOf } from './reads'
import { close, existing, filed, move, readTabs, resumed, show, type Tab, type Tabs } from './tabs'

const SETTING = 'dashboards.tabs'

function storeOf(ws: string) {
  const key = parseWorkspaceKey(ws)
  return key === null ? null : workspaceStorage(key)
}

/** The address of dashboard `id`: with its tab's choices when it is open in `tabs`. */
const addressOf = (tabs: Tabs, id: string): Query => withTab(id, tabs.open.find((t) => t.id === id)?.query ?? {})

/** The address that opens dashboard `id` from another page (the top bar's search), its tab's choices kept. */
export const rememberedAddress = (ws: string, id: string): Query => addressOf(readTabs(storeOf(ws)?.read(SETTING)), id)

/** `listed`: what `dashboards.list` answered, or undefined until it has. */
export function useTabs(ws: string, listed: () => readonly DashboardItem[] | undefined) {
  const route = useRoute()
  const router = useRouter()
  const page = route.name
  const store = storeOf(ws)
  const kept = shallowRef(readTabs(store?.read(SETTING)))
  const items = computed(() => openItems(listed() ?? []))
  const there = (id: string) => items.value.some((i) => i.id === id)
  /** The file of an open dashboard that cannot be shown now: the list names it by the dashboard's id, or, when none can
   * be read in it, by the file's name alone. */
  const brokenFile = (tab: Tab): DashboardItem | null =>
    there(tab.id)
      ? null
      : (listed()?.find(
          (i) =>
            i.source === null &&
            i.duplicate_of === null &&
            (i.id === tab.id || (i.id === null && i.path !== null && i.path === tab.file?.path)),
        ) ?? null)
  const tabs = computed(() => existing(kept.value, (t) => there(t.id) || brokenFile(t) !== null))
  const shown = computed((): Tab | null => tabs.value.open.find((t) => t.id === tabs.value.shown) ?? null)

  function keep(next: Tabs): void {
    kept.value = next
    store?.write(SETTING, next)
  }
  const go = (query: Query, how: 'push' | 'replace') => router[how]({ query })

  // null while another page is shown: its address is not ours
  const address = computed(() => (route.name === page ? plainQuery(route.query) : null))
  // the workspace's dashboards too: a file added or gone when the list is read again is a tab to show or to drop
  const files = computed(() => {
    const all = listed()
    return all === undefined ? null : JSON.stringify(all.map((i) => [i.id, i.source, i.path, i.title]))
  })
  /** The address last judged by a list. */
  let judged: Query | null = null
  watch(
    [address, files],
    ([query, read]) => {
      if (query === null || read === null) return
      const asked = query !== judged
      judged = query
      kept.value = filed(kept.value, (of) => {
        const item = items.value.find((i) => i.id === of)
        return item === undefined || item.path === null ? undefined : { path: item.path, title: titleOf(item) }
      })
      const id = tabOf(query)
      if (id !== null && (there(id) || tabs.value.open.some((t) => t.id === id))) {
        keep(show(tabs.value, id, withoutTab(query)))
        return
      }
      // a dashboard that went while it was shown is dropped with no message; an address that asks for one is answered
      if (id !== null && asked)
        showToast({
          tone: 'info',
          title: `There is no dashboard "${id}" in this workspace.`,
          key: `no-dashboard:${id}`,
        })
      const tab = id === null ? resumed(tabs.value) : (tabs.value.open[0] ?? null)
      if (tab !== null) void go(addressOf(tabs.value, tab.id), 'replace')
      else if (id !== null) void go({}, 'replace')
    },
    { immediate: true },
  )

  return {
    tabs,
    shown,
    brokenFile,
    /** Shows dashboard `id`, in its tab or in a new one. */
    open: (id: string) => go(addressOf(tabs.value, id), 'push'),
    async close(id: string): Promise<void> {
      const wasShown = shown.value?.id === id
      keep(close(tabs.value, id))
      const next = shown.value
      if (wasShown) await go(next === null ? {} : addressOf(tabs.value, next.id), 'replace')
    },
    move(id: string, to: number): void {
      keep(move(tabs.value, id, to))
    },
    /** Writes the shown dashboard's choices in the address: a choice is one Back step, a correction none. */
    choose(query: Query, how: 'push' | 'replace'): void {
      const tab = shown.value
      if (tab !== null && !sameQuery(query, tab.query)) void go(withTab(tab.id, query), how)
    },
  }
}
