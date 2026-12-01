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
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../ui/tabs'

const props = defineProps<{
  tabs: readonly { id: string; label: string }[]
  /** The tab list's name, when the page has more than one. */
  label?: string
}>()
const active = defineModel<string>({ required: true })

// Asking for the open tab emits nothing (`defineModel` emits only a change).
function ask(id: string): void {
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
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const to = target(from, event.key)
  const tab = to === null ? undefined : props.tabs[to]
  if (tab !== undefined) ask(tab.id) // Reka's roving focus moves focus to the same tab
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
    <TabsList :class="LIST" v-bind="props.label ? { 'aria-label': props.label } : {}">
      <TabsTrigger
        v-for="(tab, i) in props.tabs"
        :key="tab.id"
        :value="tab.id"
        :class="TRIGGER"
        v-bind="keys(i)"
        @click="ask(tab.id)"
        >{{ tab.label }}</TabsTrigger
      >
    </TabsList>
    <TabsContent :value="active">
      <slot />
    </TabsContent>
  </Tabs>
</template>
