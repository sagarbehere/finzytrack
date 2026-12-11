<script setup lang="ts">
// "+ Filter" (S0227; A-transactions.md Part B, B.1.6: "a menu of the schema's other fields"; board `Main` draws only the
// button): one popover that first lists the fields with no value yet (↑/↓ between them, Enter or a press chooses), then
// shows the chosen field's small form (its inputs from the schema's `menu`, `domain/filters.ts`): Enter or "Add filter"
// adds it when the form reads, else one sentence says what to fix; "Back" returns to the list; Esc closes, and focus
// returns to "+ Filter" (Reka's). A field with no inputs ("Unbalanced only") is added by choosing it. It only asks: the
// bar adds the value.
import { Plus } from '@lucide/vue'
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { computed, nextTick, ref, useId } from 'vue'

import type { MenuInput } from '../../../domain/filters'
import { Button } from '../../ui/button'
import { usePopupLayer } from '../popupLayer'
import type { MenuEntry } from './types'

const props = defineProps<{ entries: readonly MenuEntry[] }>()
const emit = defineEmits<{ add: [id: string, value: unknown] }>()

const open = ref(false)
const chosen = ref<MenuEntry | null>(null)
const texts = ref<Record<string, string>>({})
const error = ref('')
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
const uid = useId()
const inputId = (key: string) => `${uid}-${key}`
const formId = `${uid}-form`

const shown = (input: MenuInput) =>
  input.when === undefined || input.when.values.includes(texts.value[input.when.key] ?? '')

function reset(): void {
  chosen.value = null
  texts.value = {}
  error.value = ''
}
function onOpen(next: boolean): void {
  open.value = next
  if (!next) reset()
}
function choose(entry: MenuEntry): void {
  if (entry.menu.inputs.length === 0) {
    add(entry)
    return
  }
  chosen.value = entry
  texts.value = {}
  error.value = ''
  // the form's first control takes focus
  void nextTick(() => {
    document.getElementById(formId)?.querySelector<HTMLElement>('input')?.focus()
  })
}
function back(): void {
  reset()
  void nextTick(() => {
    document.getElementById(`${uid}-list`)?.querySelector<HTMLElement>('button')?.focus()
  })
}
function add(entry: MenuEntry): void {
  const r = entry.menu.build(texts.value)
  if ('error' in r) {
    error.value = r.error
    return
  }
  emit('add', entry.id, r.value)
  onOpen(false)
}
function onListKey(e: KeyboardEvent): void {
  // eslint-disable-next-line ft/keys-through-registry -- native: a menu list moves on ↑ ↓
  if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
  const list = e.currentTarget instanceof HTMLElement ? e.currentTarget : null
  const items = [...(list?.querySelectorAll<HTMLElement>('button') ?? [])]
  const at = items.findIndex((el) => el === document.activeElement)
  // eslint-disable-next-line ft/keys-through-registry -- native: ↑ or ↓
  const next = items[(at + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length]
  if (next === undefined) return
  e.preventDefault()
  next.focus()
}
const setText = (key: string, value: string) => {
  texts.value = { ...texts.value, [key]: value }
}
const FIELD =
  'border-input bg-card h-8 w-full min-w-0 rounded-md border px-2.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive'
</script>

<template>
  <PopoverRoot :open="open" @update:open="onOpen">
    <PopoverTrigger as-child>
      <Button variant="outline" size="sm" :disabled="props.entries.length === 0"
        ><Plus aria-hidden="true" />Filter</Button
      >
    </PopoverTrigger>
    <PopoverPortal v-bind="target === null ? { disabled: true } : { to: target }">
      <PopoverContent
        align="start"
        :side-offset="4"
        class="bg-popover text-popover-foreground z-50 w-72 max-w-[calc(100vw-2rem)] rounded-xl border p-2 shadow-md"
      >
        <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -- delegated: ↑/↓ between the items inside -->
        <div v-if="chosen === null" :id="`${uid}-list`" class="flex flex-col gap-0.5" @keydown="onListKey">
          <Button
            v-for="e in props.entries"
            :key="e.id"
            variant="ghost"
            size="sm"
            class="justify-start"
            @click="choose(e)"
            >{{ e.menu.label }}</Button
          >
        </div>
        <form v-else :id="formId" class="flex flex-col gap-2 p-1" novalidate @submit.prevent="add(chosen)">
          <p class="text-sm font-semibold">{{ chosen.menu.label }}</p>
          <template v-for="input in chosen.menu.inputs" :key="input.key">
            <fieldset v-if="input.kind === 'choice' && shown(input)" class="flex flex-col gap-1">
              <legend class="sr-only">{{ input.label }}</legend>
              <label
                v-for="c in input.choices ?? []"
                :key="c.value"
                :for="`${inputId(input.key)}-${c.value}`"
                class="flex items-center gap-2 text-sm"
              >
                <input
                  :id="`${inputId(input.key)}-${c.value}`"
                  type="radio"
                  :name="inputId(input.key)"
                  :value="c.value"
                  :checked="texts[input.key] === c.value"
                  class="accent-primary"
                  @change="setText(input.key, c.value)"
                />{{ c.label }}</label
              >
            </fieldset>
            <label
              v-else-if="input.kind === 'text' && shown(input)"
              :for="inputId(input.key)"
              class="text-muted-foreground flex flex-col gap-1 text-xs"
            >
              {{ input.label }}
              <input
                :id="inputId(input.key)"
                :value="texts[input.key] ?? ''"
                :placeholder="input.placeholder"
                :inputmode="input.decimal === true ? 'decimal' : 'text'"
                :aria-invalid="error !== ''"
                :aria-describedby="error === '' ? undefined : `${uid}-error`"
                autocomplete="off"
                :class="FIELD"
                @input="setText(input.key, ($event.target as HTMLInputElement).value)"
              />
            </label>
          </template>
          <p v-if="error !== ''" :id="`${uid}-error`" role="alert" class="text-destructive text-xs">{{ error }}</p>
          <div class="flex justify-between gap-2 pt-1">
            <Button type="button" variant="ghost" size="sm" @click="back">Back</Button>
            <Button type="submit" size="sm">Add filter</Button>
          </div>
        </form>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>
