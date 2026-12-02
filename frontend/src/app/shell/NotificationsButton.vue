<script setup lang="ts">
// The bell (CAP-NOTIFY-PANEL; S0175, S0207): its unread count on a badge and in its name, and its panel
// (`NotificationPanel.vue`, the owner's pick P4a). Opening the panel puts focus on its first entry; Esc closes it and
// gives focus back to the bell (Reka's popover). The bell is an IconButton (L9-05, S0200), so it has the top bar's
// tooltip too. The panel is the vendored popover's, drawn at the end of the page (its copy has no target; a popup
// layer for it comes with CAP-DASH-HELP's popover).
import { Bell } from '@lucide/vue'
import { computed, useTemplateRef } from 'vue'

import IconButton from '../../components/app/IconButton.vue'
import { Popover, PopoverContent, PopoverTrigger } from '../../components/ui/popover'
import { useNotices } from '../notices'
import NotificationPanel from './NotificationPanel.vue'

const notices = useNotices()
const unread = notices.unread
const name = computed(() => (unread.value === 0 ? 'Notifications' : `Notifications, ${String(unread.value)} unread`))
const badge = computed(() => (unread.value > 99 ? '99+' : String(unread.value)))
const panel = useTemplateRef<InstanceType<typeof NotificationPanel>>('panel')

/** Reka would focus the first button (Mark all as read); the list's first entry takes focus instead. */
function openAutoFocus(event: Event): void {
  event.preventDefault()
  panel.value?.focusFirst()
}
</script>

<template>
  <Popover>
    <PopoverTrigger as-child>
      <IconButton :label="name" class="relative">
        <Bell aria-hidden="true" />
        <span
          v-if="unread > 0"
          aria-hidden="true"
          class="bg-count text-count-foreground absolute top-0.5 right-0.5 min-w-4 rounded-full px-1 text-center text-xs leading-4 font-bold"
          >{{ badge }}</span
        >
      </IconButton>
    </PopoverTrigger>
    <PopoverContent align="end" aria-label="Notifications" class="w-85 p-0" @open-auto-focus="openAutoFocus">
      <NotificationPanel ref="panel" />
    </PopoverContent>
  </Popover>
</template>
