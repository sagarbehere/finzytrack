<script setup lang="ts">
// The top bar's search (CAP-UI-GLOBAL-SEARCH; S0175): ⌘K focuses it; typing lists the pages whose name matches,
// ↑/↓ choose one and Enter opens it, Esc closes the list. Account and transaction results come with the accounts
// catalog and the transactions route (BL-0332); until then it finds pages and dashboards, which its placeholder says.
// S2538: the open workspace's dashboards by title, read once something is typed; a choice opens the dashboard in its
// tab with the choices it had. A list that cannot be read adds none: the dashboards page says why.
// Built on Reka's combobox primitives directly: the vendored combobox copy would need a type-gate patch in each of its
// files, and its input draws a command palette's look, not the top bar's field (S0175 journal). The list is drawn in
// place, inside the top bar's landmark (axe's `region` rule), and "No page matches." is a disabled option, since a
// list box with no option is invalid ARIA (axe's `aria-required-children`). No `ComboboxViewport`: it adds an inline
// `<style>`, which the CSP refuses (`style-src 'self'`).
import { Search } from '@lucide/vue'
import { ComboboxAnchor, ComboboxContent, ComboboxInput, ComboboxItem, ComboboxPortal, ComboboxRoot } from 'reka-ui'
import { computed, nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { Kbd } from '../../components/ui/kbd'
import { KEYS } from '../../components/app/keyActions'
import { openItems, rememberedAddress, titleOf, useDashboards } from '../../features/dashboards'
import { useOpenWorkspace } from './openWorkspace'
import type { PageId } from './pages'
import { usePlatform } from './platform'
import { matchDashboards, matchPages } from './search'

const props = defineProps<{ disabled: boolean }>()
const emit = defineEmits<{ go: [page: PageId] }>()

const { hint } = usePlatform()
const term = ref('')
const results = computed(() => matchPages(term.value))
const ws = useOpenWorkspace()
const router = useRouter()
/** Something was typed once: the list stays from then on (a choice clears the box, and would end a read on its way). */
const searched = ref(false)
watch(term, () => {
  searched.value = true
})
const list = useDashboards(() => (searched.value ? ws.value : null))
const dashboards = computed(() =>
  matchDashboards(
    term.value,
    openItems(list.data.value?.dashboards ?? []).map((i) => ({ id: i.id, title: titleOf(i) })),
  ),
)
const DASHBOARD = 'dashboard:'
const input = ref<{ $el: HTMLInputElement } | null>(null)

async function openDashboard(key: string, id: string): Promise<void> {
  term.value = ''
  await router.push({ name: 'dashboards', params: { ws: key }, query: rememberedAddress(key, id) })
  await nextTick()
  // its heading, so the page's own keys (⌥[ ⌥]) act at once; the page itself while it is still read
  const main = document.getElementById('main')
  ;(main?.querySelector<HTMLElement>('h1[tabindex="-1"]') ?? main)?.focus()
}

function choose(value: unknown): void {
  const found = dashboards.value.find((d) => `${DASHBOARD}${d.id}` === value)
  if (found !== undefined && ws.value !== null) {
    void openDashboard(ws.value, found.id)
    return
  }
  const page = results.value.find((p) => p.id === value)
  if (page === undefined) return
  term.value = ''
  emit('go', page.id)
}

defineExpose({
  focus(): void {
    input.value?.$el.focus()
  },
})
</script>

<template>
  <ComboboxRoot
    :model-value="''"
    ignore-filter
    :reset-search-term-on-blur="false"
    :disabled="props.disabled"
    class="ml-2 w-full max-w-md"
    @update:model-value="choose"
  >
    <ComboboxAnchor
      class="bg-secondary text-muted-foreground focus-within:ring-ring/50 flex w-full items-center gap-2 rounded-lg px-3 py-1.5 focus-within:ring-3"
    >
      <Search aria-hidden="true" class="size-4 shrink-0" />
      <ComboboxInput
        ref="input"
        v-model="term"
        :aria-label="`Search (${hint(KEYS.shell.search)})`"
        placeholder="Go to a page or dashboard…"
        class="text-foreground placeholder:text-muted-foreground min-w-0 flex-1 bg-transparent outline-none"
      />
      <Kbd v-if="!props.disabled" aria-hidden="true">{{ hint(KEYS.shell.search) }}</Kbd>
    </ComboboxAnchor>
    <ComboboxPortal disabled>
      <ComboboxContent
        position="popper"
        align="start"
        :side-offset="4"
        class="bg-popover text-popover-foreground z-50 w-(--reka-combobox-trigger-width) min-w-60 rounded-lg border p-1 shadow-md"
      >
        <ComboboxItem
          v-if="results.length === 0 && dashboards.length === 0"
          value="no-match"
          disabled
          class="text-muted-foreground px-2 py-3 text-sm"
          >No page matches.</ComboboxItem
        >
        <ComboboxItem
          v-for="page in results"
          :key="page.id"
          :value="page.id"
          :text-value="page.label"
          class="data-[highlighted]:bg-accent data-[highlighted]:text-accent-foreground flex cursor-default items-center gap-2 rounded-md px-2 py-1.5 text-sm outline-none select-none"
        >
          {{ page.label }}
          <span class="text-muted-foreground ml-auto text-xs">{{ hint(KEYS.shell.go[page.id]) }}</span>
        </ComboboxItem>
        <ComboboxItem
          v-for="d in dashboards"
          :key="d.id"
          :value="`${DASHBOARD}${d.id}`"
          :text-value="d.label"
          class="data-[highlighted]:bg-accent data-[highlighted]:text-accent-foreground flex cursor-default items-center rounded-md px-2 py-1.5 text-sm [overflow-wrap:anywhere] outline-none select-none"
          >{{ d.label }}</ComboboxItem
        >
      </ComboboxContent>
    </ComboboxPortal>
  </ComboboxRoot>
</template>
