<script setup lang="ts">
// The top bar (CAP-UI-HISTORY-BUTTONS; S0175; the board `ShellChosen.dc.html`): back, forward and refresh, the
// search, then the bell and the theme toggle on the right. Each icon button's name carries its shortcut. While the
// boot has not ended READY, back, forward and the search are inactive.
import { ArrowLeft, ArrowRight, Monitor, Moon, RotateCw, Sun } from '@lucide/vue'
import { computed, ref } from 'vue'

import IconButton from '../../components/app/IconButton.vue'
import PopupLayer from '../../components/app/PopupLayer.vue'
import { KEYS } from '../../components/app/keyActions'
import { themeLabel, useTheme } from './theme'
import NotificationsButton from './NotificationsButton.vue'
import type { PageId } from './pages'
import PageSearch from './PageSearch.vue'
import { usePlatform } from './platform'
import { useShellActions } from './useShellActions'

const props = defineProps<{ active: boolean }>()
const emit = defineEmits<{ go: [page: PageId] }>()

const { hint } = usePlatform()
const actions = useShellActions()
const theme = useTheme()
const themeIcon = computed(() => ({ system: Monitor, light: Sun, dark: Moon })[theme.choice.value])
const search = ref<InstanceType<typeof PageSearch> | null>(null)

defineExpose({
  focusSearch(): void {
    search.value?.focus()
  },
})
</script>

<template>
  <header class="bg-card flex items-center gap-1 border-b px-7 py-3">
    <PopupLayer>
      <IconButton label="Go back" :shortcut="hint(KEYS.shell.back)" :disabled="!props.active" @click="actions.back()">
        <ArrowLeft aria-hidden="true" />
      </IconButton>
      <IconButton
        label="Go forward"
        :shortcut="hint(KEYS.shell.forward)"
        :disabled="!props.active"
        @click="actions.forward()"
      >
        <ArrowRight aria-hidden="true" />
      </IconButton>
      <IconButton label="Refresh page" :shortcut="hint(KEYS.shell.refresh)" @click="actions.refresh()">
        <RotateCw aria-hidden="true" />
      </IconButton>
      <PageSearch ref="search" :disabled="!props.active" @go="emit('go', $event)" />
      <span class="ml-auto flex gap-1">
        <NotificationsButton />
        <IconButton :label="themeLabel(theme.choice.value)" @click="theme.cycle()">
          <component :is="themeIcon" aria-hidden="true" />
        </IconButton>
      </span>
    </PopupLayer>
  </header>
</template>
