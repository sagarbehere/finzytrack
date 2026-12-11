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
import { useId } from 'vue'

import { Tabs, TabsContent, TabsList, TabsTrigger } from '../ui/tabs'
import { DISCARD_CHANGES, useConfirm } from './useConfirm'
import { provideTabGuards } from './useUnsavedGuard'

const props = defineProps<{
  tabs: readonly { id: string; label: string }[]
  /** The tab list's name, when the page has more than one. */
  label?: string
}>()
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
  if (guards.dirty()) {
    asking = true
    try {
      if (!(await confirm(DISCARD_CHANGES, { returnFocus: openTrigger }))) return
    } finally {
      asking = false
    }
  }
  active.value = id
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
const keys = (i: number) => ({
  onKeydown: (event: KeyboardEvent) => {
    onKeydown(event, i)
  },
})

const LIST = 'h-auto w-full justify-start gap-5 rounded-none border-b border-border bg-transparent p-0'
const TRIGGER =
  '-mb-px h-auto flex-none rounded-none border-0 border-b-2 border-transparent px-0.5 pt-1 pb-2 text-muted-foreground ' +
  'dark:text-muted-foreground hover:text-foreground data-[state=active]:border-primary ' +
  'data-[state=active]:bg-transparent data-[state=active]:text-foreground data-[state=active]:shadow-none ' +
  'dark:data-[state=active]:border-primary dark:data-[state=active]:bg-transparent dark:data-[state=active]:text-foreground'
</script>

<template>
  <Tabs :model-value="active" activation-mode="manual" class="gap-4">
    <TabsList :id="listId" :class="LIST" v-bind="props.label ? { 'aria-label': props.label } : {}">
      <TabsTrigger
        v-for="(tab, i) in props.tabs"
        :key="tab.id"
        :value="tab.id"
        :class="TRIGGER"
        v-bind="keys(i)"
        @click="void ask(tab.id)"
        >{{ tab.label }}</TabsTrigger
      >
    </TabsList>
    <TabsContent :value="active">
      <slot />
    </TabsContent>
  </Tabs>
</template>
