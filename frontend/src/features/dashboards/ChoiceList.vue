<script setup lang="ts">
// A list that narrows as you type (S2538; conventions §5; B-boards "Picker", the Year and Currency lists): a search box
// over the list, ↑ ↓ Home End to move, Enter or a press to choose. The box keeps focus (Reka's listbox with its filter,
// the WAI-ARIA combobox pattern). The chosen line is marked and starts highlighted. It only asks (`pick`). Every text
// is drawn as text: a dashboard's title and description are its author's.
import { Check } from '@lucide/vue'
import { ListboxContent, ListboxFilter, ListboxGroup, ListboxGroupLabel, ListboxItem, ListboxRoot } from 'reka-ui'
import { computed, nextTick, onMounted, ref, useId, useTemplateRef } from 'vue'

interface Line {
  readonly key: string
  readonly label: string
  readonly detail?: string
  /** A word after the detail: "Open". */
  readonly mark?: string
}

const props = defineProps<{
  /** The list's name. */
  label: string
  groups: readonly { readonly name: string | null; readonly lines: readonly Line[] }[]
  chosen?: string | null
  /** What a search with no match says. */
  none: string
}>()
const emit = defineEmits<{ pick: [key: string] }>()

const term = ref('')
const listId = useId()
/** The box's own attributes: the component's type names none. */
const box = computed((): Record<string, unknown> => ({
  role: 'combobox',
  'aria-expanded': 'true',
  'aria-autocomplete': 'list',
  'aria-controls': listId,
  'aria-label': `Search: ${props.label}`,
  placeholder: 'Type to search',
  autocomplete: 'off',
}))
const shown = computed(() => {
  const wanted = term.value.trim().toLowerCase()
  return props.groups
    .map((g) => ({
      name: g.name,
      lines: g.lines.filter((l) => `${l.label} ${l.detail ?? ''}`.toLowerCase().includes(wanted)),
    }))
    .filter((g) => g.lines.length > 0)
})
function pick(key: unknown): void {
  if (typeof key === 'string') emit('pick', key)
}
const root = useTemplateRef<{ highlightSelected(): unknown }>('root')
onMounted(() => void nextTick(() => root.value?.highlightSelected()))
</script>

<template>
  <ListboxRoot
    ref="root"
    v-bind="props.chosen == null ? {} : { modelValue: props.chosen }"
    selection-behavior="replace"
    class="flex min-h-0 flex-col gap-1"
  >
    <ListboxFilter
      v-model="term"
      v-bind="box"
      class="border-input bg-card focus-visible:border-ring focus-visible:ring-ring/50 h-8 w-full min-w-0 rounded-md border px-2.5 text-sm outline-none focus-visible:ring-3"
    />
    <ListboxContent
      v-if="shown.length > 0"
      :id="listId"
      :aria-label="props.label"
      class="max-h-80 min-h-0 overflow-y-auto"
    >
      <ListboxGroup v-for="(g, i) in shown" :key="i">
        <ListboxGroupLabel v-if="g.name !== null" class="text-muted-foreground px-2 pt-2 pb-1 text-xs">{{
          g.name
        }}</ListboxGroupLabel>
        <ListboxItem
          v-for="l in g.lines"
          :key="l.key"
          :value="l.key"
          class="group data-[highlighted]:bg-accent data-[highlighted]:text-accent-foreground flex cursor-default items-baseline gap-3 rounded-md px-2 py-1.5 text-sm outline-none select-none"
          @select.prevent="pick(l.key)"
        >
          <span class="max-w-2/3 flex-none [overflow-wrap:anywhere]">{{ l.label }}</span>
          <span
            v-if="l.detail || l.mark"
            class="text-muted-foreground group-data-[highlighted]:text-accent-foreground ml-auto text-right text-xs [overflow-wrap:anywhere]"
          >
            {{ l.detail }}<template v-if="l.detail && l.mark"> · </template><strong v-if="l.mark">{{ l.mark }}</strong>
          </span>
          <Check v-if="l.key === props.chosen" aria-hidden="true" class="ml-auto size-3.5 shrink-0 self-center" />
        </ListboxItem>
      </ListboxGroup>
    </ListboxContent>
    <p v-else :id="listId" role="status" class="text-muted-foreground px-2 py-3 text-sm">{{ props.none }}</p>
  </ListboxRoot>
</template>
