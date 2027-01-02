<script setup lang="ts">
// The one tab component (ADR-0035's `PageTabs`, L9-07; S0200; the owner's picks F10a and F11a of 2026-12-01), over the
// vendored shadcn-vue `tabs` (Reka's WAI-ARIA tabs: a `tablist` of `tab`s, each controlling its `tabpanel`; only the
// list is one Tab stop that enters on the open tab, and Tab leaves the list to the panel). The open tab's panel is the default slot.
// Controlled: a click, ←/→ (wrapping), Home or End asks to open a tab (`update:modelValue`, F11a: at once, no Enter
// needed), and the tab changes only when the parent's value does, so a guard can refuse the switch (L9.M-1, batch 4).
// Reka runs in manual mode and its own requests are not passed on: it would also open a tab on a bare focus, and focus
// coming back to a tab after a refused switch must not ask again. One press asks once (Reka's mousedown and Enter are
// not passed on; the click that follows them is). F10a: an underline, the open tab in `foreground` on a 2 px `primary`
// line, the others `muted-foreground`, on the `border` line; the vendored trigger's focus ring (§14) is kept.
// The unsaved guard (L9.M-1, S0202): a guard registered inside the panel (`useUnsavedGuard`) with unsaved edits makes
// a request for another tab ask "Discard unsaved changes?" first; Cancel keeps the tab and its panel (not remounted,
// the edits stay), Discard opens the new tab; focus goes to the open tab either way. While it asks, another request
// is ignored. A guard outside the tabs is not
// asked: a tab switch does not unmount it.
// Closable and movable tabs (S2538; B-boards B.8 item 20; off unless the page asks for them): `closable` gives each tab
// a × that a click or a tap uses and Tab skips (WAI-ARIA allows no control inside a tab, so it stands beside it, out of
// the accessibility tree: a screen reader's Close is the menu's); `movable` moves a tab by a drag (`tabDrag.ts`) and by
// ⇧← and ⇧→ on a focused tab. Either gives the menu (Move left, Move right, Close), which the ⋯ at the right opens for
// the open tab and Shift+F10 for the focused one. Closing the open tab asks the unsaved question as a switch does. It
// only asks: the page closes (`close`) and moves (`move`, the place it takes). `after` is drawn behind the last tab (a
// "+"), `actions` before the ⋯. On a narrow window the list scrolls sideways inside itself and keeps the open tab in
// view; what stands beside it stays (EP-31).
import { Ellipsis, X } from '@lucide/vue'
import { useResizeObserver } from '@vueuse/core'
import { computed, nextTick, ref, shallowRef, useId, useTemplateRef, watch } from 'vue'

import IconButton from './IconButton.vue'
import { KEYS } from './keyActions'
import { actionFor, chordOf } from './keyGroups'
import { useTabDrag } from './tabDrag'
import RowMenu from './table/RowMenu.vue'
import { useTablePort } from './table/tablePort'
import type { RowMenuItem } from './table/types'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../ui/tabs'
import { DISCARD_CHANGES, useConfirm } from './useConfirm'
import { provideTabGuards } from './useUnsavedGuard'

const props = defineProps<{
  tabs: readonly { id: string; label: string }[]
  /** The tab list's name, when the page has more than one. */
  label?: string
  /** Each tab can be closed (`close`). */
  closable?: boolean
  /** The tabs can be moved (`move`). */
  movable?: boolean
}>()
const emit = defineEmits<{ close: [id: string]; move: [id: string, to: number] }>()
defineSlots<{ default?: () => unknown; after?: () => unknown; actions?: () => unknown }>()
const active = defineModel<string>({ required: true })

const guards = provideTabGuards()
const confirm = useConfirm()
const listId = useId()
let asking = false

/** The open tab's trigger, where focus goes after the question (read when it closes). */
const openTrigger = (): HTMLElement | null =>
  document.getElementById(listId)?.querySelector<HTMLElement>('[role="tab"][data-state="active"]') ?? null

// Asking for the open tab emits nothing (`defineModel` emits only a change).
async function ask(id: string): Promise<void> {
  if (asking || id === active.value) return
  if (await mayLeave()) active.value = id
}

/** The open tab's panel may go: nothing in it is unsaved, or the user discards it. */
async function mayLeave(): Promise<boolean> {
  if (!guards.dirty()) return true
  asking = true
  try {
    return await confirm(DISCARD_CHANGES, { returnFocus: openTrigger })
  } finally {
    asking = false
  }
}

async function close(id: string): Promise<void> {
  if (asking || (id === active.value && !(await mayLeave()))) return
  emit('close', id)
}

/** The tab a navigation key on `from` opens: the previous or next (wrapping), the first or the last. */
function target(from: number, key: string): number | null {
  const last = props.tabs.length - 1
  if (key === 'ArrowRight') return from === last ? 0 : from + 1
  if (key === 'ArrowLeft') return from === 0 ? last : from - 1
  if (key === 'Home') return 0
  if (key === 'End') return last
  return null
}

function onKeydown(event: KeyboardEvent, from: number): void {
  const own = actionFor(event, ownKeys.value, false)
  if (own !== null) {
    event.preventDefault()
    if (own === KEYS.tabs.menu) openMenu(from, event.currentTarget)
    else move(from, own === KEYS.tabs.move_left ? from - 1 : from + 1)
    return
  }
  // A modified key is not the tabs' (Reka moves no focus for it, and Alt+←/→ is back and forward; S0200 verifier V3).
  // eslint-disable-next-line ft/keys-through-registry -- native: the tab list’s keys take no modifier
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  // eslint-disable-next-line ft/keys-through-registry -- native: roving focus in a tab list (← → Home End)
  const to = target(from, event.key)
  const tab = to === null ? undefined : props.tabs[to]
  // Reka's roving focus moves focus to the same tab; when the switch asks first, the question takes focus and gives
  // it to the open tab when it closes (`returnFocus`), so nothing here holds focus back (S0202 verifier V5).
  if (tab !== undefined) void ask(tab.id)
}

// The type gate takes no keydown listener on a vendored component, so it is bound as an attribute object (Vue passes
// it to the trigger's button).
const keys = (i: number, id: string) => ({
  onClick: (event: MouseEvent) => {
    press(event, id)
  },
  onKeydown: (event: KeyboardEvent) => {
    onKeydown(event, i)
  },
})

// --- Closable, movable tabs -------------------------------------------------------------------------------------------
const rich = computed(() => props.closable || props.movable)
const ownKeys = computed(() => [
  ...(props.movable ? [KEYS.tabs.move_left, KEYS.tabs.move_right] : []),
  ...(rich.value ? [KEYS.tabs.menu] : []),
])
const { apple } = useTablePort()
const triggerOf = (id: string): HTMLElement | null =>
  [...(document.getElementById(listId)?.querySelectorAll<HTMLElement>('[role="tab"]') ?? [])][
    props.tabs.findIndex((t) => t.id === id)
  ] ?? null

/** Moves the tab at `from` to the place `to`, if there is one; focus stays on it. */
function move(from: number, to: number): void {
  const tab = props.tabs[from]
  if (tab === undefined || to < 0 || to >= props.tabs.length || to === from) return
  emit('move', tab.id, to)
  // the moved element leaves the document for a moment, and its focus with it
  void nextTick(() => triggerOf(tab.id)?.focus())
}

const wrappers = (): HTMLElement[] => [
  ...(document.getElementById(listId)?.querySelectorAll<HTMLElement>('[data-slot="ft-tab"]') ?? []),
]
const drag = useTabDrag(wrappers, move)
const dragging = drag.dragging
function onPointerdown(event: PointerEvent, from: number): void {
  if (props.movable) drag.start(event, from)
}
function press(event: MouseEvent, id: string): void {
  if (!drag.endedBy(event)) void ask(id)
  void nextTick(keepInView) // the open tab pressed where only a part of it showed
}

const menuOpen = ref(false)
const menuAt = shallowRef<HTMLElement | null>(null)
const menuFor = ref('')
function openMenu(i: number, at: EventTarget | null): void {
  const tab = props.tabs[i]
  if (tab === undefined || !(at instanceof HTMLElement)) return
  menuFor.value = tab.id
  menuAt.value = at
  menuOpen.value = true
}
function pressDots(): void {
  const i = props.tabs.findIndex((t) => t.id === active.value)
  openMenu(i, document.getElementById(`${listId}-menu`))
}
const menuItems = computed((): readonly RowMenuItem[] => {
  const i = props.tabs.findIndex((t) => t.id === menuFor.value)
  const step = (label: string, action: typeof KEYS.tabs.move_left, to: number) => ({
    label,
    keys: chordOf(action),
    disabled: to < 0 || to >= props.tabs.length,
    run: () => {
      move(i, to)
    },
  })
  return [
    ...(props.movable
      ? [step('Move left', KEYS.tabs.move_left, i - 1), step('Move right', KEYS.tabs.move_right, i + 1)]
      : []),
    ...(props.closable ? [{ label: 'Close', run: () => void close(menuFor.value) }] : []),
  ]
})
/** The menu closed by Esc or a choice: focus goes back to what opened it, while that is still there. */
function menuClosed(): void {
  const at = menuAt.value
  if (at?.isConnected === true && triggerOf(menuFor.value) !== null) at.focus()
}
const labelOf = (id: string) => props.tabs.find((t) => t.id === id)?.label ?? ''

function keepInView(): void {
  if (rich.value) triggerOf(active.value)?.parentElement?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}
watch(active, () => void nextTick(keepInView))
// the window, or the row around the list, got narrower (and the first time it is drawn)
useResizeObserver(useTemplateRef<HTMLElement>('row'), keepInView)
defineExpose({
  /** Focus the tab `id` (it was just opened, or the one beside it closed). */
  focusTab(id: string): void {
    triggerOf(id)?.focus()
  },
})

const LIST = 'h-auto w-full justify-start gap-5 rounded-none border-b border-border bg-transparent p-0'
/** A list that scrolls inside itself: the line is the row's around it, and the padding keeps the focus ring whole. */
const SCROLLING =
  '-mb-px h-auto w-auto min-w-0 justify-start gap-3 overflow-x-auto overflow-y-hidden rounded-none @max-3xs:basis-full bg-transparent px-1 pt-1 pb-0'
/** Where the window leaves no room for the names beside "+", ↻ and ⋯, the names have a line of their own. */
const ROW = 'border-border flex items-center gap-1 border-b @max-3xs:flex-wrap'
/** A tab with a × has its line under both (board 1). */
const RICH_TAB = 'gap-1 border-b-2 pr-0.5'
const TRIGGER =
  'h-auto flex-none rounded-none border-0 border-b-2 border-transparent px-0.5 pt-1 pb-2 text-muted-foreground ' +
  'dark:text-muted-foreground hover:text-foreground data-[state=active]:border-primary ' +
  'data-[state=active]:bg-transparent data-[state=active]:text-foreground data-[state=active]:shadow-none ' +
  'dark:data-[state=active]:border-primary dark:data-[state=active]:bg-transparent dark:data-[state=active]:text-foreground'
</script>

<template>
  <Tabs :model-value="active" activation-mode="manual" class="gap-4">
    <div :class="rich ? '@container' : 'contents'">
      <div ref="row" :class="rich ? ROW : 'contents'">
        <TabsList
          :id="listId"
          :class="rich ? SCROLLING : LIST"
          v-bind="props.label ? { 'aria-label': props.label } : {}"
        >
          <span
            v-for="(tab, i) in props.tabs"
            :key="tab.id"
            role="presentation"
            data-slot="ft-tab"
            class="relative flex max-w-full flex-none items-center"
            :class="[
              rich ? RICH_TAB : '-mb-px',
              rich && tab.id === active ? 'border-primary' : 'border-transparent',
              dragging?.from === i ? 'opacity-50' : '',
              dragging !== null && dragging.to === i && dragging.from !== i
                ? dragging.to < dragging.from
                  ? 'border-primary border-l-2'
                  : 'border-primary border-r-2'
                : '',
            ]"
            @pointerdown="onPointerdown($event, i)"
          >
            <TabsTrigger
              :value="tab.id"
              :class="[
                TRIGGER,
                rich
                  ? '!border-transparent min-w-0 flex-initial text-left whitespace-normal [overflow-wrap:anywhere]'
                  : '',
              ]"
              v-bind="keys(i, tab.id)"
              >{{ tab.label }}</TabsTrigger
            >
            <button
              v-if="props.closable"
              type="button"
              tabindex="-1"
              aria-hidden="true"
              class="text-muted-foreground hover:text-foreground hover:bg-muted rounded p-0.5"
              @pointerdown.stop
              @mousedown.prevent
              @click="void close(tab.id)"
            >
              <X class="size-3.5" />
            </button>
          </span>
        </TabsList>
        <slot name="after" />
        <template v-if="rich">
          <span class="ml-auto" />
          <slot name="actions" />
          <IconButton :id="`${listId}-menu`" size="icon-sm" :label="`Menu for ${labelOf(active)}`" @click="pressDots">
            <Ellipsis />
          </IconButton>
        </template>
      </div>
    </div>
    <RowMenu
      v-if="rich"
      v-model:open="menuOpen"
      :items="menuItems"
      :reference="menuAt"
      :label="`Menu for ${labelOf(menuFor)}`"
      :apple="apple"
      @closed="menuClosed"
    />
    <TabsContent :value="active">
      <slot />
    </TabsContent>
  </Tabs>
</template>
