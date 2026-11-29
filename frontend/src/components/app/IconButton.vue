<script setup lang="ts">
// An icon-only button (ADR-0035's IconButton, L9-05): its name is required, and its shortcut, when it has one, is part
// of that name ("Go back (⌘[)") and shown in its tooltip beside the name, on hover and on keyboard focus (INV-33;
// visual-language §15). The tooltip is drawn in place, inside the button's landmark, not portalled to the end of the
// page (axe's `region` rule: all content in landmarks); its look is the vendored tooltip's (components/ui/tooltip).
import { TooltipArrow, TooltipContent, TooltipPortal } from 'reka-ui'
import { computed } from 'vue'

import { Button } from '../ui/button'
import { Kbd } from '../ui/kbd'
import { Tooltip, TooltipTrigger } from '../ui/tooltip'

const props = defineProps<{ label: string; shortcut?: string; disabled?: boolean }>()
const emit = defineEmits<{ click: [event: MouseEvent] }>()

const name = computed(() => (props.shortcut === undefined ? props.label : `${props.label} (${props.shortcut})`))
</script>

<template>
  <Tooltip>
    <TooltipTrigger as-child>
      <Button
        variant="ghost"
        size="icon"
        class="text-muted-foreground"
        :aria-label="name"
        :disabled="props.disabled"
        @click="emit('click', $event)"
      >
        <slot />
      </Button>
    </TooltipTrigger>
    <TooltipPortal disabled>
      <TooltipContent
        :side-offset="4"
        class="bg-foreground text-background z-50 w-fit rounded-md px-3 py-1.5 text-xs text-balance"
      >
        {{ props.label }}
        <Kbd v-if="props.shortcut !== undefined" class="ml-1">{{ props.shortcut }}</Kbd>
        <TooltipArrow class="fill-foreground" />
      </TooltipContent>
    </TooltipPortal>
  </Tooltip>
</template>
