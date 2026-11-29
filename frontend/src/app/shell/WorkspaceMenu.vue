<script setup lang="ts">
// The workspace under the app name (S0175; the board `ShellChosen.dc.html`): a button that opens the workspace menu
// (⌘O), which shows the open workspace's name and folder. Switching to another workspace is BL-0102's slice, which
// adds its list here; until then the menu only tells where the open workspace is. While the boot has not ended READY
// the name is plain text.
import { ChevronDown } from '@lucide/vue'

import { Button } from '../../components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '../../components/ui/popover'
import type { BootWorkspace } from '../boot/view'
import { usePlatform } from './platform'

const props = defineProps<{ workspace: BootWorkspace | null; active: boolean }>()
const open = defineModel<boolean>('open', { default: false })
const { hint } = usePlatform()
</script>

<template>
  <div class="mt-0.5 mb-4 min-h-8">
    <Popover v-if="props.active && props.workspace" v-model:open="open">
      <PopoverTrigger as-child>
        <Button
          variant="ghost"
          size="sm"
          class="text-muted-foreground max-w-full justify-start px-3 font-normal"
          :aria-label="`Workspace: ${props.workspace.name} (${hint('O')})`"
        >
          <span class="truncate">{{ props.workspace.name }}</span>
          <ChevronDown aria-hidden="true" />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" aria-label="Workspace" class="flex flex-col gap-1">
        <p class="font-semibold">{{ props.workspace.name }}</p>
        <p class="text-muted-foreground text-sm break-all">{{ props.workspace.path }}</p>
      </PopoverContent>
    </Popover>
    <p v-else-if="props.workspace" class="text-muted-foreground truncate px-3 py-1.5 text-sm">
      {{ props.workspace.name }}
    </p>
  </div>
</template>
