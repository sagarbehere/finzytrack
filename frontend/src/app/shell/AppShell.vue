<script setup lang="ts">
// The app shell as the owner chose it (S0175; board `ShellChosen.dc.html`, owner 2026-11-29: v0.3's shell, plus the
// narrow notice band under the top bar and each page's shortcut beside its sidebar item): the skip link, the sidebar,
// the top bar, the notice band and the main region. Until `GET /api/boot` says the workspace may open, the main region
// shows the boot's state and the menu is inactive (board `BootInShell.dc.html`). One key listener runs the shortcuts
// (INV-33); `?` and ⌘R work in every state, the others only once the shell is active.
import { computed, nextTick, ref, watchEffect } from 'vue'
import { useRoute } from 'vue-router'

import { TooltipProvider } from '../../components/ui/tooltip'
import BootScreen from '../boot/BootScreen.vue'
import { useNotices } from '../notices'
import { bootHeading, useBoot } from '../boot/useBoot'
import AppSidebar from './AppSidebar.vue'
import type { ShortcutAction } from './keymap'
import NoticeBand from './NoticeBand.vue'
import type { PageId } from './pages'
import { usePlatform } from './platform'
import ShortcutsDialog from './ShortcutsDialog.vue'
import TopBar from './TopBar.vue'
import { useShellActions } from './useShellActions'
import { useShortcuts } from './useShortcuts'

const boot = useBoot()
const view = boot.view
// The boot's notices go to the notice band (S0184: "Finzytrack undid an interrupted save in <workspace>."), each once.
// One per undone workspace, so two may have the same words (round 1, V2): a notice is its place in the boot's list,
// which the boot fixes once its recover-all has ended and never changes while it polls.
const notices = useNotices()
let shownBootNotices = 0
watchEffect(() => {
  const texts = boot.notices.value
  for (; shownBootNotices < texts.length; shownBootNotices += 1) {
    const title = texts[shownBootNotices] ?? ''
    notices.show({ id: `boot-notice-${String(shownBootNotices)}`, tone: 'info', title, body: '' }) // once: a dismissed one stays dismissed
  }
})
const ready = computed(() => (view.value.kind === 'ready' ? view.value : null))
const workspace = computed(() => {
  const v = view.value
  return v.kind === 'ready' || v.kind === 'problem' ? v.workspace : null
})

// The window title: the page's ("Budgets - Finzytrack") once the shell is active, else the boot screen's heading.
const route = useRoute()
watchEffect(() => {
  const v = view.value
  document.title =
    v.kind !== 'ready'
      ? bootHeading(v)
      : route.meta.title === undefined
        ? 'Finzytrack'
        : `${route.meta.title} - Finzytrack`
})

const actions = useShellActions()
const { apple } = usePlatform()
const helpOpen = ref(false)
const workspaceOpen = ref(false)
const topBar = ref<InstanceType<typeof TopBar> | null>(null)
const main = ref<HTMLElement | null>(null)

function goFromSearch(page: PageId): void {
  actions.goTo(page)
  void nextTick(() => main.value?.focus())
}

function run(action: ShortcutAction): void {
  if (action.kind === 'help') {
    helpOpen.value = true
    return
  }
  if (action.kind === 'refresh') {
    actions.refresh()
    return
  }
  if (ready.value === null) return
  switch (action.kind) {
    case 'page':
      actions.goTo(action.page)
      return
    case 'search':
      topBar.value?.focusSearch()
      return
    case 'back':
      actions.back()
      return
    case 'forward':
      actions.forward()
      return
    case 'workspace':
      workspaceOpen.value = true
      return
  }
}

useShortcuts(apple, run)
</script>

<template>
  <TooltipProvider>
    <div class="bg-background text-foreground flex h-screen overflow-hidden">
      <a
        href="#main"
        tabindex="0"
        class="bg-card sr-only z-50 rounded-lg px-3 py-2 font-medium focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
        >Skip to content</a
      >
      <AppSidebar v-model:workspace-open="workspaceOpen" :active="ready !== null" :workspace="workspace" />
      <div class="flex min-w-0 flex-1 flex-col">
        <TopBar ref="topBar" :active="ready !== null" @go="goFromSearch" />
        <NoticeBand />
        <main id="main" ref="main" tabindex="-1" class="flex min-h-0 flex-1 flex-col overflow-auto px-page-x py-page-y">
          <RouterView v-if="ready" />
          <BootScreen v-else-if="view.kind !== 'ready'" :view="view" @retry="boot.retry()" />
        </main>
      </div>
      <ShortcutsDialog v-model:open="helpOpen" />
    </div>
  </TooltipProvider>
</template>
