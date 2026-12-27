<script setup lang="ts">
// The workspace under the app name and its switcher list (S0175; S0196, the switch mock-up's frame "1 · The
// switcher", owner 2026-11-30: "The rest looks good"; BL-0342): a button that opens the list (⌘O) while the shell is
// active, plain text otherwise. The list is anchored at the workspace's place, so a boot screen's "Open another
// workspace" opens it too while the sidebar is inactive (BL-0333). It shows every registered workspace in the
// server's order with its tag (Pinned or Recent), folder and status in the server's words; the rows are one Tab stop,
// ↑ ↓ (Home, End) move, Enter opens the focused workspace (the open one's row only closes the list), Esc closes. Focus
// starts on the open workspace's row (else the first) and goes back to the workspace button, or to the button that
// opened the list, unless a switch took over the page (`returnFocus` false). No row menu: Pin, Rename, Reveal, Locate
// and Forget write the registry (BL-0342).
import { ChevronDown } from '@lucide/vue'
import { nextTick, ref, watch } from 'vue'

import { Button } from '../../components/ui/button'
import { Popover, PopoverAnchor, PopoverContent } from '../../components/ui/popover'
import { KEYS } from '../../components/app/keyActions'
import type { BootWorkspace } from '../boot/view'
import type { Strip } from '../switch/view'
import { usePlatform } from './platform'
import { rovingIndex } from '../../components/app/roving'
import { switcherPress, type SwitcherRow } from './switcher'
import { useWorkspaces } from './useWorkspaces'

const props = defineProps<{
  workspace: BootWorkspace | null
  active: boolean
  /** A refused press from the list, in the error's words. */
  refusal: Strip | null
  /** Give focus back when the list closes (false once a switch's card has taken the page). */
  returnFocus: boolean
}>()
const emit = defineEmits<{ openWorkspace: [key: string] }>()
const open = defineModel<boolean>('open', { default: false })
const { hint } = usePlatform()
const { view } = useWorkspaces(open)

const TONES: Record<SwitcherRow['tone'], string> = {
  info: 'text-primary',
  error: 'text-destructive',
  muted: 'text-muted-foreground',
}

const anchor = ref<HTMLElement | null>(null)
const body = ref<HTMLElement | null>(null)
const rows = ref<HTMLElement | null>(null)
const stop = ref(0)
let opener: HTMLElement | null = null

watch(open, (now) => {
  if (now) opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
})

function focusAt(i: number): void {
  stop.value = i
  rows.value?.querySelectorAll<HTMLElement>('button')[i]?.focus()
}

/** Focus where the list starts: the start row once the rows are there, else the list itself (Esc still closes it). */
function focusStart(): void {
  const v = view.value
  if (v.kind === 'rows') focusAt(v.focus)
  else body.value?.focus()
}

watch(view, (v, before) => {
  if (!open.value || v.kind !== 'rows' || before.kind === 'rows') return
  void nextTick(() => {
    if (body.value?.contains(document.activeElement) === true) focusStart()
  })
})

function onOpenFocus(e: Event): void {
  e.preventDefault()
  void nextTick(focusStart)
}

function onCloseFocus(e: Event): void {
  e.preventDefault()
  if (!props.returnFocus) return
  const trigger = anchor.value?.querySelector<HTMLElement>('button[aria-haspopup]') ?? null
  ;(trigger ?? opener)?.focus()
}

/** A press on the workspace button is not "outside": the button itself toggles the list (no Reka trigger here, so
 * the dialog is named by its own label, "Workspaces", as the canvas draws it; a trigger would name it after itself). */
function onOutside(e: Event): void {
  if (e.target instanceof Node && anchor.value?.contains(e.target) === true) e.preventDefault()
}

function press(row: SwitcherRow): void {
  const p = switcherPress(row)
  if (p.kind === 'close') open.value = false
  else emit('openWorkspace', p.key)
}

function onKey(e: KeyboardEvent, i: number, count: number): void {
  // eslint-disable-next-line ft/keys-through-registry -- native: roving focus in the workspace list (↑ ↓ Home End)
  const next = rovingIndex(i, e.key, count)
  if (next === null) return
  e.preventDefault()
  focusAt(next)
}

/** The roving tab stop's attributes and listeners for row `i`, passed to the button's root element (the type gate
 * accepts no `tabindex` or key listener named on a vendored component; BlockedChoices does the same). */
function roving(i: number, count: number): Record<string, unknown> {
  return {
    tabindex: i === stop.value ? 0 : -1,
    onKeydown: (e: KeyboardEvent) => {
      onKey(e, i, count)
    },
    onFocus: () => {
      stop.value = i
    },
  }
}
</script>

<template>
  <Popover v-model:open="open">
    <div ref="anchor" class="mt-0.5 mb-4 min-h-8">
      <PopoverAnchor>
        <Button
          v-if="props.active && props.workspace"
          variant="ghost"
          size="sm"
          class="text-muted-foreground max-w-full justify-start px-3 font-normal"
          aria-haspopup="dialog"
          :aria-expanded="open"
          :aria-label="`Workspace: ${props.workspace.name} (${hint(KEYS.shell.workspace)})`"
          @click="open = !open"
        >
          <span class="truncate">{{ props.workspace.name }}</span>
          <ChevronDown aria-hidden="true" />
        </Button>
        <p v-else-if="props.workspace" class="text-muted-foreground truncate px-3 py-1.5 text-sm">
          {{ props.workspace.name }}
        </p>
      </PopoverAnchor>
    </div>
    <PopoverContent
      align="start"
      aria-label="Workspaces"
      class="w-[26rem] max-w-[calc(100vw-2rem)] p-1.5"
      @open-auto-focus="onOpenFocus"
      @close-auto-focus="onCloseFocus"
      @interact-outside="onOutside"
    >
      <div ref="body" tabindex="-1" class="flex flex-col gap-0.5 outline-none">
        <p class="text-muted-foreground px-2 py-1 text-xs font-semibold">Workspaces</p>
        <p
          v-if="props.refusal"
          role="alert"
          class="bg-notice-warning text-notice-warning-foreground rounded-md p-2 text-sm"
        >
          <strong class="font-semibold">{{ props.refusal.title }}</strong>
          {{ props.refusal.body }}
        </p>
        <p v-if="view.kind === 'loading'" role="status" class="text-muted-foreground px-2 py-1 text-sm">
          Loading workspaces…
        </p>
        <p
          v-else-if="view.kind === 'failed'"
          role="alert"
          class="bg-notice-warning text-notice-warning-foreground rounded-md p-2 text-sm"
        >
          <strong class="font-semibold">{{ view.message }}</strong>
          {{ view.nextStep }}
        </p>
        <div v-else-if="view.kind === 'problem'" role="alert" class="flex flex-col gap-1 px-2 py-1 text-sm">
          <p class="font-semibold">{{ view.heading }}</p>
          <p v-if="view.cause">{{ view.cause }}</p>
          <p class="text-muted-foreground">{{ view.nextStep }}</p>
        </div>
        <p v-else-if="view.kind === 'empty'" class="text-muted-foreground px-2 py-1 text-sm">No workspaces yet.</p>
        <ul v-else ref="rows" aria-label="Registered workspaces" class="flex flex-col gap-0.5">
          <li v-for="(row, i) in view.rows" :key="row.key">
            <Button
              variant="ghost"
              class="h-auto w-full justify-between gap-3 px-2 py-1.5 text-left font-normal whitespace-normal"
              v-bind="roving(i, view.rows.length)"
              @click="press(row)"
            >
              <span class="flex min-w-0 flex-1 flex-col">
                <span class="text-sm font-semibold"
                  >{{ row.name }} <span class="text-muted-foreground text-xs font-medium">{{ row.tag }}</span></span
                >
                <span class="text-muted-foreground text-xs break-all">{{ row.path }}</span>
              </span>
              <span :class="TONES[row.tone]" class="shrink-0 text-xs font-semibold">{{ row.status }}</span>
            </Button>
          </li>
        </ul>
      </div>
    </PopoverContent>
  </Popover>
</template>
