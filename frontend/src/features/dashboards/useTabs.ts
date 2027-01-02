// The open dashboards in step with the address (S2538; B-boards "Tabs", "URL"). The address is the source: it names the
// dashboard shown and its choices, so Back, Forward, a link and a bookmark all act the same way. Nothing is judged
// before the list of dashboards has answered: then an address with no dashboard takes the tab last shown; one whose
// dashboard is not open opens it; one whose dashboard is not there says so and shows that same tab. Each window reads
// the tabs when the page opens and writes them at each change; the last write stands (EP-34: no window follows
// another).
import { computed, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { showToast } from '../../components/app/useToasts'
import { parseWorkspaceKey } from '../../domain/brands'
import { workspaceStorage } from '../../platform/storage'
import { plainQuery, sameQuery, tabOf, withoutTab, withTab, type Query } from './address'
import type { OpenItem } from './reads'
import { close, existing, move, readTabs, resumed, show, type Tab, type Tabs } from './tabs'

const SETTING = 'dashboards.tabs'

function storeOf(ws: string) {
  const key = parseWorkspaceKey(ws)
  return key === null ? null : workspaceStorage(key)
}

/** The address of dashboard `id`: with its tab's choices when it is open in `tabs`. */
const addressOf = (tabs: Tabs, id: string): Query => withTab(id, tabs.open.find((t) => t.id === id)?.query ?? {})

/** The address that opens dashboard `id` from another page (the top bar's search), its tab's choices kept. */
export const rememberedAddress = (ws: string, id: string): Query => addressOf(readTabs(storeOf(ws)?.read(SETTING)), id)

/** `items`: the workspace's dashboards, or undefined until they are read. */
export function useTabs(ws: string, items: () => readonly OpenItem[] | undefined) {
  const route = useRoute()
  const router = useRouter()
  const page = route.name
  const store = storeOf(ws)
  const kept = shallowRef(readTabs(store?.read(SETTING)))
  const there = (id: string) => items()?.some((i) => i.id === id) === true
  const tabs = computed(() => existing(kept.value, there))
  const shown = computed((): Tab | null => tabs.value.open.find((t) => t.id === tabs.value.shown) ?? null)

  function keep(next: Tabs): void {
    kept.value = next
    store?.write(SETTING, next)
  }
  const go = (query: Query, how: 'push' | 'replace') => router[how]({ query })

  // null while another page is shown: its address is not ours
  const address = computed(() => (route.name === page ? plainQuery(route.query) : null))
  // the workspace's dashboards too: a file added or gone when the list is read again is a tab to show or to drop
  const ids = computed(
    () =>
      items()
        ?.map((i) => i.id)
        .join(' ') ?? null,
  )
  watch(
    [address, ids],
    ([query, listed], [before]) => {
      if (query === null || listed === null) return
      const id = tabOf(query)
      if (id !== null && there(id)) {
        keep(show(tabs.value, id, withoutTab(query)))
        return
      }
      // a dashboard that went while it was shown is dropped with no message; an address that asks for one is answered
      if (id !== null && query !== before)
        showToast({
          tone: 'info',
          title: `There is no dashboard "${id}" in this workspace.`,
          key: `no-dashboard:${id}`,
        })
      const tab = resumed(tabs.value)
      if (tab !== null) void go(addressOf(tabs.value, tab.id), 'replace')
      else if (id !== null) void go({}, 'replace')
    },
    { immediate: true },
  )

  return {
    tabs,
    shown,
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
