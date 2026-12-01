<script setup lang="ts">
// The bell (CAP-NOTIFY-PANEL; S0175): its unread count on a badge and in its name, and a panel listing the
// notifications, newest first, with "Mark all as read". It reads the notices store; nothing fills it yet (BL-0331).
// The bell is an IconButton (L9-05, S0200), so it has the top bar's tooltip too. The panel is the vendored popover's,
// drawn at the end of the page (its copy has no target; a popup layer for it comes with CAP-DASH-HELP's popover).
import { Bell } from '@lucide/vue'
import { computed } from 'vue'

import IconButton from '../../components/app/IconButton.vue'
import { Button } from '../../components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '../../components/ui/popover'
import { useNotices } from '../notices'

const notices = useNotices()
const unread = notices.unread
const name = computed(() => (unread.value === 0 ? 'Notifications' : `Notifications, ${String(unread.value)} unread`))
const badge = computed(() => (unread.value > 99 ? '99+' : String(unread.value)))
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
    <PopoverContent align="end" aria-label="Notifications" class="flex flex-col gap-2">
      <p v-if="notices.items.value.length === 0" class="text-muted-foreground text-sm">No notifications.</p>
      <template v-else>
        <ul class="flex flex-col gap-2">
          <li v-for="n in notices.items.value" :key="n.id" class="text-sm">
            <p :class="n.read ? '' : 'font-semibold'">{{ n.title }}</p>
            <p v-if="n.body" class="text-muted-foreground">{{ n.body }}</p>
          </li>
        </ul>
        <Button v-if="unread > 0" variant="link" size="sm" class="self-start px-0" @click="notices.markAllRead()">
          Mark all as read
        </Button>
      </template>
    </PopoverContent>
  </Popover>
</template>
