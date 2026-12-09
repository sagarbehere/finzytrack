<script setup lang="ts">
// A filter bar field of one choice (S0252; S-U2 Part A "Filter bar", board 1: "Who All ▾", "Reviewed All ▾"): a button
// with the field's name and the chosen choice's words, opening a menu of radio items (the vendored dropdown menu on
// Reka: ↑/↓ move, Enter or Space chooses, Esc closes and focus returns to the button). An optional note under the
// choices ("More names are not listed."). It only asks: the page sets the filter. Drawn in the popup layer of its
// landmark (L9.M-6), as the period's More. Choices are drawn as text (a name an agent gave is untrusted text); a choice
// marked `agent` is followed by the agent mark, in the menu and on the button, and the button's name says "(agent)"
// there (S0269, BL-0444). The chosen words are drawn whole, wrapping, never cut with an ellipsis: the mark comes last
// (S0255, BL-0441), and an information element is never dropped.
import { ChevronDown } from '@lucide/vue'
import { DropdownMenuContent, DropdownMenuPortal } from 'reka-ui'
import { computed } from 'vue'

import type { MenuChoice } from '../../../domain/filters'
import { Button } from '../../ui/button'
import AgentMark from '../AgentMark.vue'
import { withAgentWords } from '../agentMark'
import {
  DropdownMenu,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from '../../ui/dropdown-menu'
import { usePopupLayer } from '../popupLayer'

const props = defineProps<{
  /** The field's name: "Who". */
  label: string
  choices: readonly MenuChoice[]
  /** The chosen choice's value. */
  value: string
  note?: string | null
}>()
const emit = defineEmits<{ change: [value: string] }>()

const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
const chosenChoice = computed(() => props.choices.find((c) => c.value === props.value) ?? null)
const chosen = computed(() => chosenChoice.value?.label ?? props.value)
const chosenName = computed(() => (chosenChoice.value?.agent === true ? withAgentWords(chosen.value) : chosen.value))

function onPick(value: unknown): void {
  if (typeof value === 'string' && value !== props.value) emit('change', value)
}
</script>

<template>
  <DropdownMenu :modal="false">
    <DropdownMenuTrigger as-child>
      <Button
        variant="outline"
        size="sm"
        :aria-label="`${props.label}: ${chosenName}`"
        class="h-auto min-h-8 max-w-full min-w-0 py-1 whitespace-normal"
      >
        <span class="text-muted-foreground">{{ props.label }}</span>
        <span class="min-w-0 text-left [overflow-wrap:anywhere]"
          >{{ chosen }}<AgentMark v-if="chosenChoice?.agent === true"
        /></span>
        <ChevronDown aria-hidden="true" class="size-3.5" />
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuPortal v-bind="target === null ? { disabled: true } : { to: target }">
      <DropdownMenuContent
        data-slot="dropdown-menu-content"
        align="start"
        :side-offset="4"
        :aria-label="props.label"
        class="bg-popover text-popover-foreground z-50 max-h-80 max-w-[calc(100vw-2rem)] min-w-[12rem] overflow-x-hidden overflow-y-auto rounded-md border p-1 shadow-md"
      >
        <DropdownMenuRadioGroup :model-value="props.value" @update:model-value="onPick">
          <DropdownMenuRadioItem
            v-for="c in props.choices"
            :key="c.value"
            :value="c.value"
            class="[overflow-wrap:anywhere]"
          >
            <span>{{ c.label }}<AgentMark v-if="c.agent === true" /></span>
          </DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
        <p v-if="props.note" class="text-muted-foreground border-t px-2 pt-1.5 pb-1 text-xs">{{ props.note }}</p>
      </DropdownMenuContent>
    </DropdownMenuPortal>
  </DropdownMenu>
</template>
