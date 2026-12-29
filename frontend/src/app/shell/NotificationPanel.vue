<script setup lang="ts">
// The bell's list (CAP-NOTIFY-PANEL; S0207, BL-0331; the owner's pick P4a, 2026-12-02: v0.3's panel in the visual
// language). At the top "Mark all as read" (while any is unread) and "Clear"; then the entries, newest first: a tone
// icon, the title (bold while unread) and the time ("14:32"). A press (Enter or a click) marks an entry read and, when
// it has details (what to do next, the code, a reference for a report), opens or folds them under it. The entries
// are one Tab stop (Reka's roving focus: ↑/↓ wrap, Home, End). `focusFirst` (the bell, on open) puts
// focus on the first entry, or on "No notifications."; after Clear, and when the entry that had focus is pruned, focus
// goes there too, so it is never lost. Words are text, never markup (INV-09).
import { ChevronDown, ChevronRight, CircleCheck, CircleX, Info, TriangleAlert } from '@lucide/vue'
import { RovingFocusGroup, RovingFocusItem } from 'reka-ui'
import { nextTick, shallowRef, useId, useTemplateRef, watch } from 'vue'

import { useTimeZone } from '../../components/app/timeZone'
import { Button } from '../../components/ui/button'
import { localClock } from '../../domain/dates'
import { useNotices, type Notification, type NotificationTone } from '../notices'

const notices = useNotices()
const zone = useTimeZone()
const uid = useId()
const items = notices.items
const open = shallowRef<ReadonlySet<string>>(new Set())
const root = useTemplateRef<HTMLElement>('root')
const emptyLine = useTemplateRef<HTMLElement>('empty')

const icons = { error: CircleX, warning: TriangleAlert, success: CircleCheck, info: Info } as const
const toneClass: Record<NotificationTone, string> = {
  error: 'text-destructive',
  warning: 'text-notice-warning-foreground',
  success: 'text-success',
  info: 'text-primary',
}
const detailsId = (index: number) => `${uid}-details-${String(index)}`
const hasDetails = (n: Notification) => n.body !== undefined || n.facts !== undefined

/** Focus on the first entry, or on "No notifications.". */
function focusFirst(): void {
  void nextTick(() => {
    ;(root.value?.querySelector<HTMLElement>('li > button') ?? emptyLine.value)?.focus()
  })
}
defineExpose({ focusFirst })

function press(n: Notification): void {
  notices.markRead(n.id)
  if (!hasDetails(n)) return
  const next = new Set(open.value)
  if (next.has(n.id)) next.delete(n.id)
  else next.add(n.id)
  open.value = next
}

function clear(): void {
  notices.clear()
  open.value = new Set()
  focusFirst()
}

// An entry removed while focus was in the list (pruned, or the bell cleared elsewhere): focus stays in the list.
watch(
  items,
  () => {
    const inList = () => root.value !== null && root.value.contains(document.activeElement)
    const had = inList()
    void nextTick(() => {
      if (had && !inList()) focusFirst()
    })
  },
  { flush: 'pre' },
)
</script>

<template>
  <div ref="root" class="flex flex-col">
    <div class="border-border flex items-center justify-between gap-2 border-b px-3 py-2">
      <strong class="text-sm font-semibold">Notifications</strong>
      <span class="flex gap-1">
        <Button
          v-if="notices.unread.value > 0"
          variant="link"
          size="sm"
          class="h-auto px-1 py-0"
          @click="notices.markAllRead()"
        >
          Mark all as read
        </Button>
        <Button v-if="items.length > 0" variant="link" size="sm" class="h-auto px-1 py-0" @click="clear()"
          >Clear</Button
        >
      </span>
    </div>
    <p v-if="items.length === 0" ref="empty" tabindex="-1" class="text-muted-foreground px-3 py-6 text-center text-sm">
      No notifications.
    </p>
    <RovingFocusGroup v-else as="ul" orientation="vertical" loop class="max-h-80 overflow-y-auto">
      <li v-for="(n, index) in items" :key="n.id" class="border-border border-t first:border-t-0">
        <RovingFocusItem as-child>
          <Button
            variant="ghost"
            :aria-expanded="hasDetails(n) ? (open.has(n.id) ? 'true' : 'false') : undefined"
            :aria-controls="hasDetails(n) && open.has(n.id) ? detailsId(index) : undefined"
            class="h-auto w-full items-start justify-start gap-2 rounded-none px-3 py-2 text-left text-sm font-normal whitespace-normal"
            @click="press(n)"
          >
            <component
              :is="icons[n.tone]"
              aria-hidden="true"
              class="mt-0.5 size-4 shrink-0"
              :class="toneClass[n.tone]"
            />
            <span class="min-w-0 flex-1" :class="n.read ? '' : 'font-semibold'">{{ n.title }}</span>
            <time class="text-muted-foreground shrink-0 text-xs">{{ localClock(n.at, zone()) }}</time>
            <template v-if="hasDetails(n)">
              <ChevronDown v-if="open.has(n.id)" aria-hidden="true" class="mt-0.5 size-3.5 shrink-0" />
              <ChevronRight v-else aria-hidden="true" class="mt-0.5 size-3.5 shrink-0" />
            </template>
          </Button>
        </RovingFocusItem>
        <div
          v-if="hasDetails(n) && open.has(n.id)"
          :id="detailsId(index)"
          class="bg-muted mx-3 mb-2 ml-9 rounded-lg px-3 py-2 text-xs"
        >
          <p v-if="n.body !== undefined" class="mb-1">{{ n.body }}</p>
          <dl v-if="n.facts !== undefined" class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
            <dt class="text-muted-foreground">Code</dt>
            <dd>
              <code>{{ n.facts.code }}</code>
            </dd>
            <template v-if="n.facts.reference !== null">
              <dt class="text-muted-foreground">Reference</dt>
              <dd>
                <code>{{ n.facts.reference }}</code>
              </dd>
            </template>
          </dl>
        </div>
      </li>
    </RovingFocusGroup>
  </div>
</template>
