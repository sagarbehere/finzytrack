<script setup lang="ts">
// The narrow notice band under the top bar (CAP-NOTIFY-SERVER; S0175; the owner's pick from the re-imagined shell):
// one line per standing notice, its title in bold, then what it means, its action (Show details) and a Dismiss icon
// button (L9-05). It reads the notices store and shows nothing while the store has none.
// S0207 (the owner's pick P3a, 2026-12-02; INV-10): at most BAND_CAP notices, then one line "N more notices" that
// shows the rest in place and becomes "Show fewer" (focus stays on it). After Dismiss, focus goes to the notice that
// took its place, else the one above, else the page heading (or the main region); a notice that arrives by itself
// never moves focus (INV-33). Ledger words are text, never markup (INV-09).
import { TriangleAlert, X } from '@lucide/vue'
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'

import IconButton from '../../components/app/IconButton.vue'
import { Button } from '../../components/ui/button'
import { BAND_CAP, useNotices } from '../notices'

const notices = useNotices()
const expanded = ref(false)
const all = notices.band
const hidden = computed(() => Math.max(0, all.value.length - BAND_CAP))
const shown = computed(() => (expanded.value ? all.value : all.value.slice(0, BAND_CAP)))
watch(hidden, (n) => {
  if (n === 0) expanded.value = false
})
const moreLabel = computed(() =>
  expanded.value ? 'Show fewer' : hidden.value === 1 ? '1 more notice' : `${String(hidden.value)} more notices`,
)

const band = useTemplateRef<HTMLElement>('band')

function focusAfterDismiss(index: number): void {
  void nextTick(() => {
    const lines = band.value?.querySelectorAll<HTMLElement>('[role="status"]') ?? []
    const next = lines[index] ?? lines[index - 1]
    const target =
      next?.querySelector<HTMLElement>('button') ??
      document.querySelector<HTMLElement>('#main h1[tabindex="-1"]') ??
      document.getElementById('main')
    target?.focus()
  })
}

function dismiss(id: string, index: number): void {
  notices.dismiss(id)
  focusAfterDismiss(index)
}
</script>

<template>
  <div v-if="all.length > 0" ref="band">
    <div
      v-for="(notice, index) in shown"
      :key="notice.id"
      role="status"
      class="bg-notice-warning text-notice-warning-foreground flex items-center gap-2.5 border-b px-7 py-2 text-sm"
    >
      <TriangleAlert aria-hidden="true" class="size-4 shrink-0" />
      <p class="min-w-0 flex-1">
        <strong class="font-semibold">{{ notice.title }}</strong>
        {{ notice.body }}
      </p>
      <Button
        v-if="notice.action"
        variant="link"
        size="sm"
        class="text-notice-warning-foreground h-auto shrink-0 px-1 py-0 font-semibold underline"
        @click="notice.action.run()"
      >
        {{ notice.action.label }}
      </Button>
      <IconButton
        label="Dismiss"
        size="icon-sm"
        class="text-notice-warning-foreground hover:text-notice-warning-foreground hover:bg-transparent"
        @click="dismiss(notice.id, index)"
      >
        <X aria-hidden="true" />
      </IconButton>
    </div>
    <div v-if="hidden > 0" class="bg-notice-warning text-notice-warning-foreground border-b px-7 py-1 text-sm">
      <Button
        variant="link"
        size="sm"
        class="text-notice-warning-foreground h-auto px-0 py-0.5 font-semibold underline"
        :aria-expanded="expanded ? 'true' : 'false'"
        @click="expanded = !expanded"
      >
        {{ moreLabel }}
      </Button>
    </div>
  </div>
</template>
