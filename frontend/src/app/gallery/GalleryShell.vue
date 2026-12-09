<script setup lang="ts">
// The gallery's shell harness (A-transactions.md Part B, B.1.11, the technical review's T6; S0233): a small shell around
// the gallery's table page, so the table's router and shortcut contracts are tested where they hold: the shell's one
// key listener (`useShortcuts`: ⌘1-⌘8 move between pages, `?` opens the real ShortcutsDialog, ⌥T the toasts), the key
// registry with the shell's groups (`provideShellKeys`; the table adds "This table"), the router's one guard asking
// "Discard unsaved changes?" when the page changes (never on a query change; `leaveAsks`, `confirmLeaveAll`), the
// toasts, the popup layer and the tooltips. The router has a memory history (`galleryHarness.ts`); `/dev/gallery/table`
// stays the address bar's. In the activity mode (S0257) it also draws the notice band with the Activity alerts. In the
// return mode (S0224, `/dev/gallery/return/…`) it has a web history instead. Dev only, like the gallery (tests/unit/app/galleryBuild.test.ts). Invented data only
// (INV-23).
import { ref } from 'vue'
import { RouterView, useRouter } from 'vue-router'

import ConfirmHost from '../../components/app/ConfirmHost.vue'
import PopupLayer from '../../components/app/PopupLayer.vue'
import { provideTablePort } from '../../components/app/table/tablePort'
import ToastHost from '../../components/app/ToastHost.vue'
import { focusToasts } from '../../components/app/useToasts'
import { TooltipProvider } from '../../components/ui/tooltip'
import { copyText } from '../../platform/clipboard'
import { parseWorkspaceKey } from '../../domain/brands'
import { isApplePlatform } from '../../platform/os'
import { workspaceStorage } from '../../platform/storage'
import { tableSettingsStore } from '../shell/tableSettings'
import type { ShortcutAction } from '../shell/keymap'
import { pageById } from '../shell/pages'
import { provideShellKeys } from '../shell/shellKeys'
import ActivityAlerts from '../shell/ActivityAlerts.vue'
import { UndoHost } from '../../features/changes'
import NoticeBand from '../shell/NoticeBand.vue'
import ShortcutsDialog from '../shell/ShortcutsDialog.vue'
import { useShortcuts } from '../shell/useShortcuts'
import { HARNESS_WORKSPACE } from './tableSpecimen'

const params = new URLSearchParams(window.location.search)
// S0257: in the activity mode, the band with the Activity alerts of the invented workspace (`ACTIVITY_BASE`)
const activity = window.location.pathname.startsWith('/dev/gallery/activity/')
// S0280: the activity and proposal modes run the window's undo flow (the saved toast's Undo, ⌥Z, the preview)
const undoable = activity || window.location.pathname.startsWith('/dev/gallery/proposal/')
const forced = params.get('theme')
if (forced === 'dark' || forced === 'light') document.documentElement.classList.toggle('dark', forced === 'dark')

const apple = isApplePlatform()
// the table's column settings under the harness's invented workspace key, as the app keeps them per workspace (S0225)
const harnessKey = parseWorkspaceKey(HARNESS_WORKSPACE)
const tableSettings = harnessKey === null ? null : tableSettingsStore(workspaceStorage(harnessKey))
provideTablePort({ copy: copyText, apple, settings: () => tableSettings })
provideShellKeys(apple)
const router = useRouter()
const helpOpen = ref(false)
/** The last shell action, for the tests: "page dashboards", "help", "toasts". */
const shell = ref('none')
useShortcuts(apple, (action: ShortcutAction) => {
  shell.value = action.kind === 'page' ? `page ${action.page}` : action.kind
  switch (action.kind) {
    case 'help':
      helpOpen.value = true
      return
    case 'toasts':
      focusToasts()
      return
    case 'page':
      void router.push(`/w/${HARNESS_WORKSPACE}${pageById(action.page).path}`)
      return
    case 'back':
      router.back()
      return
    case 'forward':
      router.forward()
      return
    default:
      return
  }
})
</script>

<template>
  <TooltipProvider>
    <div class="bg-background text-foreground flex h-screen flex-col">
      <header class="text-muted-foreground px-8 pt-3 text-sm">
        Shell harness · last shortcut: <output id="shell">{{ shell }}</output>
      </header>
      <NoticeBand v-if="activity" />
      <main id="main" class="flex min-h-0 flex-1 flex-col">
        <PopupLayer>
          <RouterView />
        </PopupLayer>
      </main>
      <ShortcutsDialog v-model:open="helpOpen" />
      <ActivityAlerts v-if="activity" :ws="HARNESS_WORKSPACE" />
      <UndoHost v-if="undoable" :ws="HARNESS_WORKSPACE" />
      <ConfirmHost />
      <ToastHost :apple="apple" />
    </div>
  </TooltipProvider>
</template>
