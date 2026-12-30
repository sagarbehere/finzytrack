<script setup lang="ts">
// The sidebar (CAP-UI-NAV, CAP-UI-SIDEBAR-RESIZE; S0175; the board `ShellChosen.dc.html`): the app name, the
// workspace (its switcher list, S0196), the eight pages with their shortcut hints, Settings at the bottom,
// and the edge that resizes it by pointer or keyboard. The pages are one Tab stop with ↑/↓ between them (INV-33).
// While the boot has not ended READY the menu is inactive: names only, no links (the board `BootInShell.dc.html`).
import {
  History,
  LayoutDashboard,
  List,
  Settings,
  Sparkles,
  Target,
  TrendingUp,
  Upload,
  Wallet,
  type LucideIcon,
} from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { browserStorage } from '../../platform/storage'
import type { BootWorkspace } from '../boot/view'
import type { Strip } from '../switch/view'
import { pagePath } from '../routes'
import { KEYS } from '../../components/app/keyActions'
import { useOpenWorkspace } from './openWorkspace'
import { PAGES, SETTINGS, type Page, type PageId } from './pages'
import { usePlatform } from './platform'
import { rovingIndex } from '../../components/app/roving'
import { createSidebarWidth, MAX_WIDTH, MIN_WIDTH } from './sidebarWidth'
import { useSidebarEdge } from './useSidebarEdge'
import WorkspaceMenu from './WorkspaceMenu.vue'
import { useDraftDot } from './draftDot'

const props = defineProps<{
  active: boolean
  workspace: BootWorkspace | null
  /** The switcher list's refused press and whether it gives focus back on close (S0196; WorkspaceMenu). */
  listRefusal: Strip | null
  returnFocus: boolean
}>()
const emit = defineEmits<{ openWorkspace: [key: string] }>()
const workspaceOpen = defineModel<boolean>('workspaceOpen', { default: false })

const ICONS: Record<PageId, LucideIcon> = {
  dashboards: LayoutDashboard,
  import: Upload,
  transactions: List,
  accounts: Wallet,
  budgets: Target,
  investments: TrendingUp,
  activity: History,
  assistant: Sparkles,
  settings: Settings,
}

const { hint, keys } = usePlatform()
const route = useRoute()
const open = useOpenWorkspace()
/** A page's link: under the open workspace (S0220); without one, the path the router rehomes once one is open. */
const to = (page: Page) => (open.value === null ? page.path : pagePath(page, open.value))
const width = createSidebarWidth(browserStorage())
/** J-D2 (S1066): a dot on Transactions while the open workspace keeps a draft. */
const draftDot = useDraftDot(() => open.value)

// Roving focus: the current page's link is the Tab stop, and it follows ↑/↓.
const currentIndex = computed(() =>
  Math.max(
    0,
    PAGES.findIndex((p) => p.id === route.meta.pageId),
  ),
)
const stop = ref(currentIndex.value)
watch(currentIndex, (i) => (stop.value = i))
const list = ref<HTMLElement | null>(null)

function onListKey(e: KeyboardEvent, i: number): void {
  // eslint-disable-next-line ft/keys-through-registry -- native: roving focus in the sidebar’s page list (↑ ↓ Home End)
  const next = rovingIndex(i, e.key, PAGES.length)
  if (next === null) return
  e.preventDefault()
  stop.value = next
  list.value?.querySelectorAll<HTMLElement>('a')[next]?.focus()
}

// The edge: the WAI-ARIA window splitter (a focusable separator). Its listeners are added by `useSidebarEdge`: the
// a11y lint reads a separator as non-interactive and refuses template handlers on it, though a focusable one is a
// widget in ARIA (S0175 journal: a lint false positive, worked around rather than switched off).
const nav = ref<HTMLElement | null>(null)
const edge = ref<HTMLElement | null>(null)
useSidebarEdge(edge, nav, width)

/** Focus the workspace button (S0195: after Stay, so ⌘O or Enter opens the menu again). */
function focusWorkspace(): void {
  nav.value?.querySelector<HTMLElement>('button[aria-haspopup]')?.focus()
}
defineExpose({ focusWorkspace })

// One class string per state, so no two colour classes compete (S0175 verifier F1): the current page by its
// `aria-current` (an attribute selector outranks the plain colour), an inactive item in `muted-foreground` (Settings
// too: S0196, BL-0334).
const base = 'flex items-center gap-3 rounded-lg px-3 py-2 font-medium'
const itemClass = `${base} text-sidebar-foreground hover:bg-accent focus-visible:outline-2 focus-visible:outline-offset-[-2px] aria-[current=page]:bg-sidebar-accent aria-[current=page]:text-sidebar-accent-foreground aria-[current=page]:font-semibold`
const inactiveClass = `${base} text-muted-foreground`
</script>

<template>
  <nav
    ref="nav"
    aria-label="Main"
    class="bg-sidebar border-sidebar-border relative flex shrink-0 flex-col gap-0.5 border-r px-3.5 py-5"
    :style="{ width: `${String(width.px.value)}px` }"
  >
    <div class="text-brand px-3 font-bold tracking-tight">Finzytrack</div>
    <WorkspaceMenu
      v-model:open="workspaceOpen"
      :workspace="props.workspace"
      :active="props.active"
      :refusal="props.listRefusal"
      :return-focus="props.returnFocus"
      @open-workspace="emit('openWorkspace', $event)"
    />

    <ul v-if="props.active" ref="list" class="flex flex-col gap-0.5">
      <li v-for="(page, i) in PAGES" :key="page.id">
        <RouterLink
          :to="to(page)"
          :class="itemClass"
          :tabindex="i === stop ? 0 : -1"
          :aria-keyshortcuts="keys(KEYS.shell.go[page.id])"
          :aria-label="page.id === 'transactions' && draftDot ? `${page.label}, unsaved draft` : undefined"
          @keydown="onListKey($event, i)"
          @focus="stop = i"
        >
          <component :is="ICONS[page.id]" aria-hidden="true" class="size-5 shrink-0" :stroke-width="1.7" />
          <span class="flex-1">{{ page.label }}</span>
          <span
            v-if="page.id === 'transactions' && draftDot"
            aria-hidden="true"
            class="draft-dot bg-primary size-2 shrink-0 rounded-full"
          />
          <span aria-hidden="true" class="text-muted-foreground text-xs font-medium">{{
            hint(KEYS.shell.go[page.id])
          }}</span>
        </RouterLink>
      </li>
    </ul>
    <p v-if="!props.active" id="nav-inactive" class="sr-only">Pages open once the workspace is ready.</p>
    <ul v-if="!props.active" aria-describedby="nav-inactive" class="flex flex-col gap-0.5">
      <li v-for="page in PAGES" :key="page.id">
        <span aria-disabled="true" :class="inactiveClass">
          <component :is="ICONS[page.id]" aria-hidden="true" class="size-5 shrink-0" :stroke-width="1.7" />
          <span class="flex-1">{{ page.label }}</span>
        </span>
      </li>
    </ul>

    <div class="mt-auto">
      <RouterLink
        v-if="props.active"
        :to="to(SETTINGS)"
        tabindex="0"
        :class="itemClass"
        :aria-keyshortcuts="keys(KEYS.shell.go.settings)"
      >
        <Settings aria-hidden="true" class="size-5 shrink-0" :stroke-width="1.7" />
        <span class="flex-1">{{ SETTINGS.label }}</span>
        <span aria-hidden="true" class="text-muted-foreground text-xs font-medium">{{
          hint(KEYS.shell.go.settings)
        }}</span>
      </RouterLink>
      <span v-else aria-disabled="true" :class="inactiveClass">
        <Settings aria-hidden="true" class="size-5 shrink-0" :stroke-width="1.7" />
        <span class="flex-1">{{ SETTINGS.label }}</span>
      </span>
    </div>

    <div
      ref="edge"
      role="separator"
      tabindex="0"
      aria-orientation="vertical"
      aria-label="Resize the sidebar"
      :aria-valuenow="width.px.value"
      :aria-valuemin="MIN_WIDTH"
      :aria-valuemax="MAX_WIDTH"
      title="Drag to resize"
      class="hover:bg-border focus-visible:bg-ring/50 absolute top-0 -right-1 h-full w-2 cursor-col-resize touch-none focus-visible:outline-2"
    ></div>
  </nav>
</template>
