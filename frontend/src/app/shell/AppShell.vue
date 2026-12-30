<script setup lang="ts">
// The app shell as the owner chose it (S0175; board `ShellChosen.dc.html`, owner 2026-11-29: v0.3's shell, plus the
// narrow notice band under the top bar and each page's shortcut beside its sidebar item): the skip link, the sidebar,
// the top bar, the notice band and the main region. Until `GET /api/boot` says the workspace may open, the main region
// shows the boot's state and the menu is inactive (board `BootInShell.dc.html`). Since S0195 a quit or a switch shows
// its own card there first (the switch mock-up, A1 and C2): a quit that runs (`GET /api/app/quiesce`), then a switch
// (`GET /api/switch`), which once one has run also says which workspace is open (the boot's answer is the boot's
// own). Until both the switch and the quit have answered once, the shell is not active: it shows the boot's neutral
// "Starting" card (or, if a read failed, the failure and Try again), so a page loaded during a switch or a quit never
// shows the old workspace live (round 1, V2). One key listener runs the shortcuts (INV-33); `?` works in every state, ⌘R in every state but while a switch
// or a quit runs, the others only once the shell is active; Esc is Stay while a switch offers it (D1). ⌘O opens the
// switcher list (S0196); a boot screen's or a switch end's "Open another workspace" opens it too; a switch that starts
// closes it. The toasts (S0198): one ToastHost; ⌥T reaches them; the error path's errors show there; every toast
// closes when the open workspace changes. Unsaved edits (S0202): a row of the switcher list asks "Discard unsaved
// changes?" before its press, so nothing is unmounted before the user answered (L8-14); a leave question still open
// when a switch's or a quit's screen takes the page is ended (answered "stay") and nothing follows from it; the
// lost-edits flag and its notice at the next start are `unsavedFlag.ts`'s (BL-0097). The error dialog (S0203,
// BL-0352): one ErrorHost; modal-class errors open it, a conflict's Reload reads the page's data again (as ⌘R, which
// since E10a reads the data on screen again and asks nothing); it closes, as the toasts do, when the open workspace
// changes; the sink is told which workspace is open, so another workspace's error is never shown here; Copy
// diagnostics builds its summary from the boot's facts and the page's title. The focus check (S0206, BL-0323; the
// owner's "F2: on focus and ⌘R (Recommended)"): when the window gains focus or the page becomes visible, with a
// workspace open, the shell asks whether the ledger on disk changed (`app/focusCheck.ts`; ⌘R and Refresh ask through
// `useShellActions`); the check is told which workspace is open (a switch drops a running check), and the pages show
// "Updating…" while it waits.
// The notices (S0207, BL-0331; the owner's picks P1a-P5a): the load-errors notice of the open workspace with its Show
// details dialog (`LoadErrorsNotice.vue`, one per open); the agent changes that broke a reconciled balance and are not
// reviewed (`ActivityAlerts.vue`, one per open, S0257); the open's drive notices (S0212: saves there are best effort); the bell's entries are every toast (the
// toasts' recorder, set here) and every error the error dialog shows (recorded read); a change of the open workspace
// clears the bell as it closes the toasts; entries older than an hour are pruned every minute.
// Undo (S0280, U2-10): one `UndoHost` per open workspace runs the window's undo flow and draws the Undo preview; every
// Undo press (a saved toast, Activity, a change's page) reaches it through `requestUndo`.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch, watchEffect } from 'vue'
import { useRoute, useRouter, type RouteLocationRaw } from 'vue-router'

import ConfirmHost from '../../components/app/ConfirmHost.vue'
import { provideDiagnostics } from '../../components/app/diagnostics'
import { provideTablePort } from '../../components/app/table/tablePort'
import ErrorHost from '../../components/app/ErrorHost.vue'
import { provideLedgerChecking } from '../../components/app/ledgerChecking'
import { closeErrorDialog } from '../../components/app/useErrorDialog'
import PopupLayer from '../../components/app/PopupLayer.vue'
import ToastHost from '../../components/app/ToastHost.vue'
import { dismissAllToasts, focusToasts, setToastRecorder } from '../../components/app/useToasts'
import { abortLeaveQuestions, confirmLeaveAll, discardEdits } from '../../components/app/useUnsavedGuard'
import { TooltipProvider } from '../../components/ui/tooltip'
import BootScreen from '../boot/BootScreen.vue'
import WorkspaceCard from '../pages/WorkspaceCard.vue'
import { pagePath, REHOME, rehomeTarget, routeView, routeWorkspace } from '../routes'
import { useErrors } from '../errors'
import { diagnosticsPort } from '../errors/diagnostics'
import { showErrors } from '../errors/present'
import { useFocusCheck } from '../focusCheck'
import { useNotices } from '../notices'
import { createDriveNotices } from '../notices/driveNotices'
import { parseWorkspaceKey } from '../../domain/brands'
import { browserStorage, workspaceStorage } from '../../platform/storage'
import { bootHeading, useBoot, type ShellBoot } from '../boot/useBoot'
import QuitScreen from '../quit/QuitScreen.vue'
import { useQuit } from '../quit/useQuit'
import SwitchScreen from '../switch/SwitchScreen.vue'
import { useSwitch } from '../switch/useSwitch'
import type { ChoiceAction, ProblemScreen, Strip } from '../switch/view'
import AppSidebar from './AppSidebar.vue'
import type { ShortcutAction } from './keymap'
import ActivityAlerts from './ActivityAlerts.vue'
import { UndoHost } from '../../features/changes'
import LoadErrorsNotice from './LoadErrorsNotice.vue'
import NoticeBand from './NoticeBand.vue'
import { provideOpenWorkspace } from './openWorkspace'
import { ALL_PAGES, type PageId } from './pages'
import { usePlatform } from './platform'
import { provideShellKeys } from './shellKeys'
import ShortcutsDialog from './ShortcutsDialog.vue'
import { tableSettingsStore } from './tableSettings'
import TopBar from './TopBar.vue'
import { useUnsavedFlag } from './unsavedFlag'
import { useShellActions } from './useShellActions'
import { useShortcuts } from './useShortcuts'
import { useWorkspaces } from './useWorkspaces'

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
    notices.show({ id: `boot-notice-${String(shownBootNotices)}`, tone: 'info', rank: 'data', title, body: '' }) // once: a dismissed one stays dismissed
  }
})
// S0198, S0203: the errors the app records from now on show as toasts or in the error dialog (ARCHITECTURE.md §6.4).
const errors = useErrors()
const sw = useSwitch()
const quit = useQuit()
const quitScreen = computed(() => {
  const q = quit.screen.value
  return q.kind === 'none' ? null : q
})
const switchScreen = computed(() => (sw.shell.value.kind === 'screen' ? sw.shell.value : null))
/** The boot's card while the switch or the quit is not known yet (V2): starting, or the failed read's words. */
const unknown = computed((): Exclude<ShellBoot, { kind: 'ready' }> | null => {
  if (sw.known.value && quit.known.value) return null
  const failure = sw.failure.value ?? quit.failure.value
  return failure === null ? { kind: 'starting' } : { kind: 'unreachable', message: failure }
})
/** The boot's card the main region shows, if any: the boot's own while it has not answered or failed, else the card
 * for an unknown switch or quit, else the boot's state when it is not ready. */
const bootCard = computed((): Exclude<ShellBoot, { kind: 'ready' }> | null => {
  const v = view.value
  if (v.kind === 'starting' || v.kind === 'unreachable') return v
  if (unknown.value !== null) return unknown.value
  return v.kind === 'ready' ? null : v
})
/** The open workspace the shell shows: the one a switch left open, else the boot's (once it is ready). */
const ready = computed(() => {
  if (unknown.value !== null || quitScreen.value !== null || switchScreen.value !== null) return null
  const s = sw.shell.value
  if (s.kind === 'open')
    return { kind: 'ready' as const, workspace: s.workspace, key: s.workspace.key, drives: s.drives }
  return view.value.kind === 'ready' ? { ...view.value, key: boot.facts.value.workspaceKey } : null
})
// S0212 (BL-0166): the drive notices of the workspace shown (saves on its drive are best effort), from the answer that
// opened it; none while no workspace is shown (`notices/driveNotices.ts`).
const driveNotices = createDriveNotices(notices)
watch(
  () => [ready.value?.key ?? null, ready.value?.drives ?? null] as const,
  ([key, drives]) => {
    driveNotices.open(key, drives)
  },
  { immediate: true },
)
// S0203 (BL-0352): only the open workspace's errors are shown; with none open, none. S0206: the focus check (and its
// version tracker) follows the same open.
const check = useFocusCheck()
provideLedgerChecking(check.checking)
watch(
  () => ready.value?.key ?? null,
  (key) => {
    errors.setOpenWorkspace(key)
    check.setOpen(key)
  },
  { immediate: true },
)
// The window gained focus, or the page became visible: has the ledger changed on disk? (A no-op with none open; two
// events of one return join one check.)
function onFocus(): void {
  if (document.visibilityState === 'hidden') return
  void check.run('focus')
}
// S0207: the bell's entries from the toasts (a repeat of a toast on screen updates its entry), and pruning.
const PRUNE_EVERY_MS = 60_000
let toastEntry = 0
let pruning: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  window.addEventListener('focus', onFocus)
  document.addEventListener('visibilitychange', onFocus)
  setToastRecorder((toast, again) => {
    toastEntry += 1
    const id = again?.id ?? `toast-${String(toastEntry)}`
    notices.notify({ id, ...toast })
    return {
      id,
      read: () => {
        notices.markRead(id)
      },
    }
  })
  pruning = setInterval(() => {
    notices.prune()
  }, PRUNE_EVERY_MS)
})
onBeforeUnmount(() => {
  window.removeEventListener('focus', onFocus)
  document.removeEventListener('visibilitychange', onFocus)
  setToastRecorder(null)
  clearInterval(pruning)
})

/** A switch or a quit runs, or is not known yet: the page shortcuts, ⌘O and ⌘R do nothing (the switch mock-up's
 * Keyboard board). */
const busy = computed(() => unknown.value !== null || quitScreen.value !== null || switchScreen.value?.busy === true)
// S0198: no toast outlives the workspace it was about. When the open workspace goes (a switch's or a quit's screen
// takes the page) or another one is open, every toast closes; the first open after the boot closes nothing.
watch(
  () => ready.value?.workspace.path ?? null,
  (now, before) => {
    if (before !== null && now !== before) {
      dismissAllToasts()
      closeErrorDialog()
      notices.clear()
    }
  },
)
const workspace = computed(() => {
  if (ready.value !== null) return ready.value.workspace
  if (unknown.value !== null || quitScreen.value !== null) return null
  if (switchScreen.value !== null) return switchScreen.value.sidebar
  const v = view.value
  return v.kind === 'problem' ? v.workspace : null
})

// The window title: the page's ("Budgets - Finzytrack") once the shell is active, else the boot screen's heading.
const route = useRoute()
const router = useRouter()

// S0220 (ADR-0018; design/specs/verticals/A-transactions.md Part B, B.1.3; the technical review's T1 and O7): the open
// workspace's key, for the sidebar's and the top bar's links; what the main region draws for the route (the page only
// when the route names the open workspace); and the route placed under the open workspace. A path without a workspace
// is rehomed once one is open; when a switch opens another workspace while the route shows the previous one's page,
// the URL becomes the same page in the opened one, without its query (the previous one's filters name its accounts).
// The order at a switch's end: the open key changes; the URL is replaced while the main region draws nothing
// (`rehoming`); the page, keyed by the open workspace, renders once the replace has settled; then focus moves (below).
const openKey = computed(() => ready.value?.key ?? null)
provideOpenWorkspace(() => openKey.value)
const pageView = computed(() => routeView(openKey.value, route))
const rehoming = ref(false)
let placing: Promise<unknown> = Promise.resolve()
function place(before: string | null): void {
  const open = openKey.value
  if (open === null || rehoming.value) return
  const r = router.currentRoute.value
  let target: RouteLocationRaw | null = null
  if (r.name === REHOME) target = rehomeTarget(r.path, r.query, open)
  else if (before !== null && before !== open && routeWorkspace(r) === before) {
    const page = ALL_PAGES.find((p) => p.id === r.name)
    if (page !== undefined) target = pagePath(page, open)
  }
  if (target === null) return
  rehoming.value = true
  placing = router.replace(target).finally(() => {
    rehoming.value = false
  })
}
// The workspace last shown: a switch's screen takes the page first (no workspace shown in between), so the previous
// workspace is the last one shown, not the key's previous value (null then).
let lastShown: string | null = null
watch(openKey, (now) => {
  const before = lastShown
  if (now !== null) lastShown = now
  place(before)
})
watch(
  () => route.fullPath,
  () => {
    if (route.name === REHOME) place(null)
  },
  { immediate: true },
)
// S0221: the workspace card (Part B, B.1.3) for an address naming another workspace: the workspace list names it
// (the switcher's app-scoped read, only while the card shows); Open <it> is the switcher's press (`openFromList`), its
// refusal shown on the card; Go to <page> in <open workspace> leaves it, focus on that page's heading (S0220 verifier
// V4: never the body).
const cardShown = computed(() => ready.value !== null && pageView.value === 'other-workspace' && !rehoming.value)
const cardList = useWorkspaces(cardShown)
const cardRefusal = shallowRef<Strip | null>(null)
watch(
  () => route.fullPath,
  () => {
    cardRefusal.value = null
  },
)
function toOpenWorkspace(): void {
  // S0263: a change's page goes to its page's list (Activity) in the open workspace
  const page = ALL_PAGES.find((p) => p.id === (route.meta.pageId ?? route.name))
  if (openKey.value === null || page === undefined) return
  void router.push(pagePath(page, openKey.value)).then(() =>
    nextTick(() => {
      main.value?.querySelector<HTMLElement>('h1[tabindex="-1"]')?.focus()
    }),
  )
}
watchEffect(() => {
  const q = quitScreen.value
  const sc = switchScreen.value?.screen
  document.title =
    q !== null
      ? q.heading
      : sc !== undefined
        ? sc.kind === 'problem'
          ? sc.problem.heading
          : sc.heading
        : ready.value !== null
          ? route.meta.title === undefined
            ? 'Finzytrack'
            : `${route.meta.title} - Finzytrack`
          : bootCard.value !== null
            ? bootHeading(bootCard.value)
            : 'Finzytrack'
})

const actions = useShellActions(() => openKey.value)
const { apple } = usePlatform()
let dialogEntry = 0
showErrors(errors, {
  reload: () => {
    actions.refresh()
  },
  shownInDialog: (error) => {
    dialogEntry += 1
    notices.notify({
      id: `dialog-${String(dialogEntry)}`,
      tone: 'error',
      title: error.message,
      body: error.nextStep,
      facts: { code: error.code, reference: error.correlationId },
      read: true,
    })
  },
})
provideDiagnostics(
  diagnosticsPort(
    () => ({
      appVersion: boot.facts.value.version,
      appPhase: boot.facts.value.phase,
      page: ready.value === null || typeof route.name !== 'string' ? null : route.name, // a PageId (S0203 V5)
      workspaceOpen: ready.value !== null,
    }),
    apple,
  ),
)
// The DataTable's port (S0223): the command key (BL-1048: its ⌘C copies through the app's one clipboard); and (S0225) the open workspace's column
// settings, taken by each table when it mounts (the RouterView is keyed by the open workspace, so it never outlives it).
provideTablePort({
  apple,
  settings: () => {
    const key = parseWorkspaceKey(ready.value?.key ?? '')
    return key === null ? null : tableSettingsStore(workspaceStorage(key))
  },
})
// The key registry (S0233): the `?` list's groups and the shell's chords; a DataTable adds "This table".
provideShellKeys(apple)
const helpOpen = ref(false)
const workspaceOpen = ref(false)
/** The switcher list's refused press (S0196), shown in the list; cleared when it opens or closes and by a new press. */
const listRefusal = shallowRef<Strip | null>(null)
watch(workspaceOpen, () => {
  listRefusal.value = null
})
// A switch or a quit that starts takes the page: the list closes (its focus is the switch card's then).
watch(busy, (now) => {
  if (now) workspaceOpen.value = false
})

/** A row of the switcher list: a switch to its key, sent once (S0195's press) and only after the unsaved-edits question
 * was answered Discard (or there were none); a refusal shows in the list. */
async function openFromList(
  key: string,
  refused: (strip: Strip) => void = (strip) => (listRefusal.value = strip),
): Promise<void> {
  listRefusal.value = null
  cardRefusal.value = null
  if (!(await confirmLeaveAll())) return
  // The user's Discard: no lost-edits notice for these edits, unless the press is refused and the page stays.
  const undo = discardEdits()
  sw.open(key, { retry: false }, (strip) => {
    undo()
    refused(strip)
  })
}
// The page is gone (a switch's or a quit's screen took it): a leave question about it ends, answered "stay".
watch(
  () => ready.value === null,
  (gone) => {
    if (gone) abortLeaveQuestions()
  },
)
// BL-0097: the lost-edits notice at the start, and the flag while there are unsaved edits.
useUnsavedFlag(browserStorage(), notices, () => ready.value?.workspace.name ?? null, openKey)
const topBar = ref<InstanceType<typeof TopBar> | null>(null)
const main = ref<HTMLElement | null>(null)
const sidebar = ref<InstanceType<typeof AppSidebar> | null>(null)

// When a switch's card gives way to the open workspace, focus goes to the workspace button after Stay (so ⌘O or Enter
// opens the menu again), else to the page's heading (the Keyboard board; a heading takes focus by `tabindex="-1"`,
// no Tab stop), or the main region on a page without one.
watch(
  () => (ready.value === null ? null : sw.shell.value),
  (now, before) => {
    if (now === null || before !== null || now.kind !== 'open') return
    const stayed = now.stayed
    // after the route is placed under the opened workspace (S0220, O7), so the heading is the page's
    void nextTick()
      .then(() => placing)
      .then(() => nextTick())
      .then(() => {
        if (stayed) sidebar.value?.focusWorkspace()
        else (main.value?.querySelector<HTMLElement>('h1[tabindex="-1"]') ?? main.value)?.focus()
      })
  },
)

/** A choice on a problem screen: Retry and Keep name `problem.target`, Back `problem.back`; Stay acknowledges; Open
 * another workspace opens the switcher list. */
function choose(problem: ProblemScreen | null, action: Exclude<ChoiceAction, 'keep'>): void {
  if (action === 'another') {
    workspaceOpen.value = true // S0196 (BL-0333): the switcher list, anchored at the workspace's place
    return
  }
  if (problem === null) return
  if (action === 'stay') sw.acknowledge()
  else if (action === 'retry' && problem.target !== null) sw.open(problem.target, { retry: true })
  else if (action === 'back' && problem.back !== null) sw.open(problem.back, { retry: false })
}

function keep(problem: ProblemScreen | null, confirm: string): void {
  if (problem?.target != null) sw.open(problem.target, { retry: false, confirm })
}

const switchProblem = computed(() => {
  const sc = switchScreen.value?.screen
  return sc?.kind === 'problem' ? sc.problem : null
})

function goFromSearch(page: PageId): void {
  void actions.goTo(page).then((opened) => {
    if (opened) void nextTick(() => main.value?.focus())
  })
}

function run(action: ShortcutAction): void {
  if (action.kind === 'help') {
    helpOpen.value = true
    return
  }
  if (action.kind === 'toasts') {
    focusToasts() // in every state: a toast may tell why a switch or the boot failed
    return
  }
  if (busy.value) {
    if (action.kind === 'escape') escape()
    return
  }
  if (action.kind === 'refresh') {
    actions.refresh()
    return
  }
  if (action.kind === 'escape') {
    escape()
    return
  }
  if (ready.value === null) return
  switch (action.kind) {
    case 'page':
      void actions.goTo(action.page)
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

/** Try again on the boot's card: the boot, the switch and the quit are read again (each read that failed). */
function retryReads(): void {
  if (view.value.kind === 'unreachable') boot.retry()
  if (sw.failure.value !== null) sw.refetch()
  if (quit.failure.value !== null) quit.refetch()
}

/** D1: Esc is Stay while the switch offers it (and on a "needs the user" end), otherwise nothing; never Cancel. */
function escape(): void {
  const sc = switchScreen.value?.screen
  if (sc?.kind === 'progress' && sc.stay !== null) sw.stay()
  else if (sc?.kind === 'problem' && sc.escStays) sw.acknowledge()
}

useShortcuts(apple, run, () => busy.value || ready.value === null)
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
      <AppSidebar
        ref="sidebar"
        v-model:workspace-open="workspaceOpen"
        :active="ready !== null"
        :workspace="workspace"
        :list-refusal="listRefusal"
        :return-focus="!busy"
        @open-workspace="void openFromList($event)"
      />
      <div class="flex min-w-0 flex-1 flex-col">
        <TopBar ref="topBar" :active="ready !== null" @go="goFromSearch" />
        <NoticeBand />
        <main id="main" ref="main" tabindex="-1" class="flex min-h-0 flex-1 flex-col overflow-auto px-page-x py-page-y">
          <PopupLayer>
            <QuitScreen
              v-if="quitScreen"
              :screen="quitScreen"
              :anyway="quit.anyway.value"
              :dialog="quit.dialog.value"
              @open="quit.openDialog()"
              @keep-waiting="quit.keepWaiting()"
              @confirm="quit.confirm()"
            />
            <SwitchScreen
              v-else-if="switchScreen"
              :screen="switchScreen.screen"
              :refusal="sw.refusal.value"
              @stay="sw.stay()"
              @cancel="sw.cancel()"
              @choose="choose(switchProblem, $event)"
              @keep="keep(switchProblem, $event)"
            />
            <template v-else-if="ready">
              <!-- S0220: the page only under the open workspace's address, keyed by it (T1); nothing while the route
                   is placed -->
              <RouterView v-if="pageView === 'page' && !rehoming" :key="ready.key ?? ''" />
              <WorkspaceCard
                v-else-if="pageView === 'other-workspace' && !rehoming"
                :target="routeWorkspace(route) ?? ''"
                :page="route.meta.title ?? ''"
                :workspace="ready.workspace.name"
                :list="cardList.data.value"
                :failed="cardList.failed.value"
                :refusal="cardRefusal"
                @open="void openFromList($event, (strip) => (cardRefusal = strip))"
                @go="toOpenWorkspace()"
              />
            </template>
            <BootScreen
              v-else-if="bootCard"
              :view="bootCard"
              :problem="boot.problem.value"
              :refusal="sw.refusal.value"
              @retry="retryReads()"
              @choose="choose(boot.problem.value, $event)"
              @keep="keep(boot.problem.value, $event)"
            />
          </PopupLayer>
        </main>
      </div>
      <ShortcutsDialog v-model:open="helpOpen" />
      <!-- The one host of the questions asked through useConfirm (S0197). -->
      <ConfirmHost />
      <!-- The one host of the toasts (S0198), outside the main region and the dialogs. -->
      <ToastHost :apple="apple" />
      <!-- The one host of the error dialog (S0203), outside the main region. -->
      <ErrorHost />
      <!-- Show details of the load-errors notice (S0207). -->
      <LoadErrorsNotice
        v-if="ready?.key"
        :key="ready.key"
        :ws="ready.key"
        :workspace="ready.workspace.name"
        :copy-key="apple ? '⌘C' : 'Ctrl+C'"
      />
      <!-- The band's and the bell's agent changes that broke a reconciled balance (S0257), one per open. -->
      <ActivityAlerts v-if="ready?.key" :key="ready.key" :ws="ready.key" />
      <!-- The window's one undo flow and its Undo preview (S0280, U2-10), one per open workspace. -->
      <UndoHost v-if="ready?.key" :key="ready.key" :ws="ready.key" />
    </div>
  </TooltipProvider>
</template>
