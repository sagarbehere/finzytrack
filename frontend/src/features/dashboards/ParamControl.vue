<script setup lang="ts">
// One parameter of a dashboard in its header (S2538; B-boards "Header", boards 1 and 2): a `select` is a button with
// the shown choice (`Current year (2026) ▾`) that opens its list (Enter, Space, ↓ or a press; typing narrows it; Esc
// closes); a day is the shared DateField, a number a number box, a yes/no a checkbox. Each asks for a value, or for none
// (`null`: the default again). Focus stays on the control after a choice ([UX4-D12]).
import { ChevronDown } from '@lucide/vue'
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { computed, ref, useId } from 'vue'

import DateField from '../../components/app/DateField.vue'
import { withModifier } from '../../components/app/keyGroups'
import { usePopupLayer } from '../../components/app/popupLayer'
import { Button } from '../../components/ui/button'
import { Checkbox } from '../../components/ui/checkbox'
import { Input } from '../../components/ui/input'
import { parseCivilDate, type CivilDate } from '../../domain/brands'
import ChoiceList from './ChoiceList.vue'
import { boundsOf, choicesOf, inBounds, shownText, valueOf, type Told } from './controls'
import type { RecipeParam } from './recipe'

const props = defineProps<{
  param: RecipeParam
  given: ReadonlyMap<string, string>
  told: Told
  /** The run's today, for the calendar. */
  today: CivilDate
}>()
const emit = defineEmits<{ choose: [value: string | null] }>()

const id = useId()
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
const open = ref(false)
const text = computed(() => shownText(props.param, props.given, props.told))
const value = computed(() => valueOf(props.param.name, props.given, props.told))
const DEFAULT = 'default'
const lines = computed(() =>
  choicesOf(props.param, props.given, props.told).map((c) => ({
    key: c.value === null ? DEFAULT : `=${c.value}`,
    label: c.label,
  })),
)
const chosen = computed(() => {
  const own = props.given.get(props.param.name)
  return own === undefined ? DEFAULT : `=${own}`
})
function pick(key: string): void {
  open.value = false
  emit('choose', key === DEFAULT ? null : key.slice(1))
}

/** ↓ opens the list too, as on any combobox (the button's own keys are Enter and Space). */
const opens: Record<string, unknown> = {
  onKeydown: (e: KeyboardEvent) => {
    // eslint-disable-next-line ft/keys-through-registry -- native: the WAI-ARIA combobox's own key
    if (e.key !== 'ArrowDown' || withModifier(e)) return
    e.preventDefault()
    open.value = true
  },
}

/** What the last typed entry was refused for, or nothing. */
const refused = ref('')
const revision = ref(0)
const bounds = computed(() => boundsOf(props.param, props.given, props.told))
function range(): string {
  const { min, max } = bounds.value
  if (min !== null && max !== null) return `from ${min} to ${max}`
  return min !== null ? `from ${min}` : `up to ${max ?? ''}`
}
function enter(next: string | null): void {
  if (next !== null && !inBounds(props.param, next, props.given, props.told)) {
    refused.value = `Choose a value ${range()}.`
    return
  }
  refused.value = ''
  revision.value += 1
  if (next !== (props.given.get(props.param.name) ?? null)) emit('choose', next)
}
function onNumber(e: Event): void {
  const box = e.target as HTMLInputElement
  if (box.validity.badInput) refused.value = 'Enter a number.'
  else enter(box.value === '' ? null : box.value)
}
/** The number box's own attributes: the vendored Input's type names none. */
const numberBox = computed((): Record<string, unknown> => ({
  type: 'number',
  step: 'any',
  min: bounds.value.min ?? undefined,
  max: bounds.value.max ?? undefined,
  'aria-labelledby': `${id}-label`,
  'aria-invalid': refused.value !== '',
  'aria-describedby': refused.value === '' ? undefined : `${id}-why`,
  onChange: onNumber,
}))
</script>

<template>
  <div class="flex min-w-0 max-w-full flex-wrap items-center gap-x-2 gap-y-1">
    <template v-if="props.param.type === 'select'">
      <span :id="`${id}-label`" class="text-muted-foreground text-sm">{{ props.param.label }}</span>
      <PopoverRoot v-model:open="open">
        <PopoverTrigger as-child>
          <Button
            :id="id"
            variant="outline"
            aria-haspopup="dialog"
            :aria-labelledby="`${id}-label ${id}-text`"
            class="h-auto min-h-9 max-w-full min-w-[min(7rem,100%)] justify-between py-1 font-normal whitespace-normal"
            v-bind="opens"
          >
            <span :id="`${id}-text`" class="min-w-0 text-left [overflow-wrap:anywhere]">{{ text }}</span>
            <ChevronDown aria-hidden="true" class="size-3.5 opacity-60" />
          </Button>
        </PopoverTrigger>
        <PopoverPortal v-bind="target === null ? { disabled: true } : { to: target }">
          <PopoverContent
            align="start"
            :side-offset="4"
            :aria-label="props.param.label"
            class="bg-popover text-popover-foreground z-50 w-64 max-w-[calc(100vw-2rem)] rounded-xl border p-2 shadow-md"
          >
            <ChoiceList
              :label="props.param.label"
              :groups="[{ name: null, lines }]"
              :chosen="chosen"
              none="Nothing matches."
              @pick="pick"
            />
          </PopoverContent>
        </PopoverPortal>
      </PopoverRoot>
    </template>
    <DateField
      v-else-if="props.param.type === 'date'"
      :value="value === null ? null : parseCivilDate(value)"
      :label="props.param.label"
      :today="props.today"
      :invalid="refused !== ''"
      :described-by="refused === '' ? null : `${id}-why`"
      :revision="revision"
      @commit="enter"
      @invalid="refused = 'Enter a day as YYYY-MM-DD.'"
    />
    <template v-else-if="props.param.type === 'number'">
      <span :id="`${id}-label`" class="text-muted-foreground text-sm">{{ props.param.label }}</span>
      <Input :id="id" :model-value="value ?? ''" class="bg-card w-28 max-w-full" v-bind="numberBox" />
    </template>
    <label v-else :for="id" class="flex items-center gap-2 text-sm">
      <Checkbox
        :id="id"
        :model-value="value === 'true'"
        @update:model-value="emit('choose', $event === true ? 'true' : 'false')"
      />{{ props.param.label }}</label
    >
    <p v-if="refused !== ''" :id="`${id}-why`" role="alert" class="text-destructive basis-full text-xs">
      {{ refused }}
    </p>
  </div>
</template>
