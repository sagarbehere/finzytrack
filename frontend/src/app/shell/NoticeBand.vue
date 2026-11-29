<script setup lang="ts">
// The narrow notice band under the top bar (CAP-NOTIFY-SERVER; S0175; the owner's pick from the re-imagined shell):
// one line per standing notice, its title in bold, then what it means, and a Dismiss button. It reads the notices
// store and shows nothing while the store has none (its sources are BL-0331).
import { TriangleAlert, X } from '@lucide/vue'

import { Button } from '../../components/ui/button'
import { useNotices } from '../notices'

const notices = useNotices()
</script>

<template>
  <div
    v-for="notice in notices.band.value"
    :key="notice.id"
    role="status"
    class="bg-notice-warning text-notice-warning-foreground flex items-center gap-2.5 border-b px-7 py-2 text-sm"
  >
    <TriangleAlert aria-hidden="true" class="size-4 shrink-0" />
    <p class="flex-1">
      <strong class="font-semibold">{{ notice.title }}</strong>
      {{ notice.body }}
    </p>
    <Button
      variant="ghost"
      size="icon-sm"
      class="text-notice-warning-foreground hover:text-notice-warning-foreground hover:bg-transparent"
      aria-label="Dismiss"
      @click="notices.dismiss(notice.id)"
    >
      <X aria-hidden="true" />
    </Button>
  </div>
</template>
