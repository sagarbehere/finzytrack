<script setup lang="ts">
// The posting editor (S1058, A-transactions TS16; Part A "Amount with cost or price": "Enter or ⌘E opens the posting
// editor (units, commodity, cost per unit `{}` or total `{{}}` with amount, currency and date, price none / `@` / `@@`)
// … it reads back the posting in Beancount's terms and keeps the cost date and `@@`"; Δ15 / Q4, R2-T12, "auto"; B.2.3;
// board 3's C). A non-modal dialog placed under the amount cell, in the cell's popup layer; the cell shows the units
// being edited. The rules are pure in `postingForm.ts`; this component binds MoneyInput, DateField and the commodity
// picker (`PickerField`) to them, unchanged.
// - **Opens** from Enter, F2, ⌘E or a double click with the units selected; from a typed character with that character
//   in Units (typing edits, as every cell); from ⌫ with Units empty. Focus starts in Units.
// - **The lines it shows:** under Units, Beancount's figure while the amount is left out ("auto: −84.30 EUR"); under
//   the cost, the cost of one unit (RF-4) or Beancount's booked one ("auto"); under the price, under `@@`, "≈ 460.00 USD
//   each (not written)" as the units are typed (Q4: the total stays); "Reads as" the posting's amount part.
// - **Keys** (the editor's own, from the key registry; INV-33): Tab and Shift+Tab move through the fields and stay in
//   the editor (from Done back to Units); Enter in a field or on a choice keeps the change and moves down (R2-D22: it
//   keeps, the save is the bottom bar's); Esc cancels, focus back on the cell. The date's calendar and a commodity's
//   list take their own Enter, Tab and Esc first. A press outside the editor keeps, as a press elsewhere keeps a cell's
//   edit; with a refused field it keeps nothing.
// - **Ends** through the table's `done`: an unchanged posting gives no change; a change gives the step's shape
//   (`changeOf`); a refused part (a price without an amount or currency, units without a commodity, a label over the
//   cap) stays open with one line saying why. With a `check` (S1074) the server is asked first ("Checking…"), and its
//   refusal stays open the same way (`usePostingEditor`). A line booked as several lots, or not in the ledger text, opens to one
//   line saying so, with Close.
// - **A dialog:** the shell's shortcuts are silent inside it, as inside every dialog (⌘R excepted).
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, useTemplateRef } from 'vue'

import { Button } from '../../ui/button'
import { Input } from '../../ui/input'
import { Kbd } from '../../ui/kbd'
import DateField from '../DateField.vue'
import { KEYS } from '../keyActions'
import { keysText } from '../keyGroups'
import { useToday } from '../filters/today'
import MoneyInput from '../MoneyInput.vue'
import { providePopupLayer, usePopupLayer } from '../popupLayer'
import { useEditorExit } from '../table/editorKeys'
import { useTablePort } from '../table/tablePort'
import type { EditorExit } from '../table/gridKeys'
import PickerField from './PickerField.vue'
import type { PostingChange, PostingRead } from './postingForm'
import { CHECKING, COSTS, PRICES, usePostingEditor } from './usePostingEditor'

const props = defineProps<{
  ws: string
  read: PostingRead
  start: string
  selectAll: boolean
  /** The column's header: the cell's name. */
  label: string
  /** The cell's value when the edit began (the posting as it reads). */
  original: string
  done: (how: EditorExit | 'blur', value: string, posting?: PostingChange) => void
  /** The server's check of a kept change (S1074): its refusal, or null to keep; none: kept at once. */
  check?: ((change: PostingChange) => Promise<string | null>) | undefined
}>()

const today = useToday()
const exitOf = useEditorExit()
const { apple } = useTablePort()
const uid = useId()
const id = (name: string) => `${uid}-${name}`
const ed = usePostingEditor(props, {
  refocus: () => {
    if (panel.value?.contains(document.activeElement) !== true) focusRefused()
  },
})
const { units, costAmount, costTotal, priceAmount } = ed
const {
  form,
  invalid,
  refusal,
  checking,
  revision,
  title,
  priceEach,
  costEach,
  auto,
  reads,
  blocked,
  cellText,
  showTotal,
  costDate,
  setLabel,
  chooseCost,
  choosePrice,
  end,
  keep,
} = ed

const panel = useTemplateRef<HTMLElement>('panel')
const layerEl = useTemplateRef<HTMLElement>('layer')
providePopupLayer(layerEl)

/** The editor's own Tab stops, in order (the popups in its layer are not among them). */
function stops(): HTMLElement[] {
  const root = panel.value
  if (root === null) return []
  return [...root.querySelectorAll<HTMLElement>('input, button, select, textarea')].filter(
    (el) =>
      layerEl.value?.contains(el) !== true &&
      !(el as HTMLInputElement).disabled &&
      el.tabIndex >= 0 &&
      !(el instanceof HTMLInputElement && el.type === 'radio' && !el.checked),
  )
}
function moveFrom(from: HTMLElement, direction: 'next' | 'previous'): void {
  const all = stops()
  const at = all.indexOf(from)
  const to = direction === 'next' ? (at + 1) % all.length : (at - 1 + all.length) % all.length
  all[to]?.focus()
}

function onKeydown(e: KeyboardEvent): void {
  if (e.defaultPrevented) return
  const target = e.target
  // the date's calendar and other popups of the editor's layer take their own keys
  if (!(target instanceof HTMLElement) || target.closest('[role="dialog"]') !== panel.value) return
  const how = exitOf(e)
  if (how === 'cancel') {
    e.preventDefault()
    end('cancel', props.original)
  } else if (how === 'save' || how === 'filter') {
    // R2-T8, R2-D1 (S1074 fix round 1, RT1-4): ⌘S and ⌘↵ keep the edit (asked of the server first), then save; ⌘F keeps
    // it, then goes to the filter bar
    e.preventDefault()
    keep(how)
  } else if (how === 'right' || how === 'left') {
    const all = stops()
    const last = how === 'right' ? all.at(-1) : all[0]
    if (target !== last) return
    e.preventDefault()
    moveFrom(target, how === 'right' ? 'next' : 'previous')
  } else if (how === 'down' && target instanceof HTMLInputElement) {
    // Enter in a field or on a choice keeps (the field read its text first: its own handler ran before this one)
    e.preventDefault()
    keep('down')
  }
}

// A press outside the editor keeps, as a press elsewhere keeps a cell's edit (its popups are inside it).
const anchor = useTemplateRef<HTMLElement>('anchor')
/** Focus the first box marked refused, else the first of the editor's stops. */
function focusRefused(): void {
  const marked = panel.value?.querySelector<HTMLElement>('[aria-invalid="true"]')
  ;(marked ?? stops()[0])?.focus()
}
function onPointerdown(e: PointerEvent): void {
  const target = e.target
  if (!(target instanceof Node)) return
  if (panel.value?.contains(target) === true || anchor.value?.contains(target) === true) return
  // a box or part that refused keeps the editor open: focus comes back to it after the press (fix round 1, V1)
  if (keep('blur') === 'refused') setTimeout(focusRefused, 0)
}

// The panel's place: under the cell, its right edge at the cell's, or above it when the window has no room below.
const place = ref<Record<string, string>>({})
const ROOM = 520
function placePanel(): void {
  const r = anchor.value?.getBoundingClientRect()
  if (r === undefined) return
  const width = Math.min(576, window.innerWidth - 32)
  const left = Math.max(16, Math.min(r.right - width, window.innerWidth - width - 16))
  const below = window.innerHeight - r.bottom >= ROOM || r.top < ROOM
  place.value = below
    ? { left: `${String(left)}px`, top: `${String(r.bottom + 4)}px`, width: `${String(width)}px` }
    : { left: `${String(left)}px`, bottom: `${String(window.innerHeight - r.top + 4)}px`, width: `${String(width)}px` }
}
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)

onMounted(() => {
  placePanel()
  window.addEventListener('scroll', placePanel, true)
  window.addEventListener('resize', placePanel)
  document.addEventListener('pointerdown', onPointerdown, true)
  void nextTick(() => {
    const box = panel.value?.querySelector<HTMLInputElement>(`#${CSS.escape(id('units'))}`)
    if (box == null) {
      panel.value?.querySelector<HTMLElement>('button')?.focus()
      return
    }
    box.focus({ preventScroll: true })
    if (props.selectAll) box.select()
    else {
      // a typed character, or ⌫ (empty), starts the units' text, as typing into a cell does
      box.value = props.start
      box.dispatchEvent(new Event('input'))
      box.setSelectionRange(box.value.length, box.value.length)
    }
  })
})
onBeforeUnmount(() => {
  window.removeEventListener('scroll', placePanel, true)
  window.removeEventListener('resize', placePanel)
  document.removeEventListener('pointerdown', onPointerdown, true)
})
</script>

<template>
  <span
    ref="anchor"
    class="border-primary bg-card ring-primary/20 -mx-2 -my-1 box-border flex w-[calc(100%+1rem)] items-center justify-end rounded-md border px-2 py-1 tabular-nums ring-3"
    >{{ cellText }}&nbsp;</span
  >
  <Teleport :to="target ?? 'body'" :disabled="target === null">
    <div
      ref="panel"
      role="dialog"
      :aria-labelledby="id('title')"
      class="bg-popover text-popover-foreground fixed z-50 max-h-[calc(100vh-2rem)] overflow-y-auto rounded-md border p-4 shadow-md"
      :style="place"
    >
      <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -- the editor's keys (the registry's editor actions) -->
      <form novalidate class="flex flex-col gap-3 text-sm" @submit.prevent="keep('keep')" @keydown="onKeydown">
        <p :id="id('title')" class="font-semibold">{{ title }}</p>
        <template v-if="blocked !== null">
          <p role="alert">{{ blocked }}</p>
          <div class="flex justify-end">
            <Button type="button" variant="outline" size="sm" @click="end('cancel', props.original)">Close</Button>
          </div>
        </template>
        <template v-else>
          <div class="grid grid-cols-2 gap-3">
            <div class="flex flex-col gap-1.5">
              <span :id="id('units-label')" class="font-medium">Units</span>
              <MoneyInput
                :id="id('units')"
                :aria-labelledby="id('units-label')"
                :value="form.units"
                :currency="form.commodity"
                :revision="revision"
                :invalid="invalid.has('units')"
                :described-by="auto === null ? null : id('auto')"
                @edit="units.edit"
                @commit="units.commit"
                @invalid="units.invalid"
              />
              <p v-if="auto !== null" :id="id('auto')" class="text-muted-foreground tabular-nums">{{ auto }}</p>
            </div>
            <div class="flex flex-col gap-1.5">
              <span class="font-medium" aria-hidden="true">Commodity</span>
              <PickerField
                :id="id('commodity')"
                :ws="props.ws"
                label="Commodity"
                :value="form.commodity"
                @change="(v) => (form.commodity = v)"
                @move="(d, el) => moveFrom(el, d)"
              />
            </div>
          </div>

          <fieldset>
            <legend :id="id('cost-part')" class="float-left mr-3 leading-7 font-semibold">Cost</legend>
            <div class="bg-muted inline-flex rounded-md p-0.5">
              <label
                v-for="c in COSTS"
                :key="c.value"
                :for="id(`cost-${c.value}`)"
                class="has-[:checked]:bg-card has-[:focus-visible]:ring-ring/50 cursor-pointer rounded px-2 py-0.5 has-[:checked]:shadow-xs has-[:focus-visible]:ring-3"
              >
                <input
                  :id="id(`cost-${c.value}`)"
                  type="radio"
                  class="sr-only"
                  :name="id('cost-form')"
                  :value="c.value"
                  :checked="form.cost.form === c.value"
                  @change="chooseCost(c.value)"
                />{{ c.label }}
              </label>
            </div>
            <div v-if="form.cost.form !== 'none'" class="mt-2 flex flex-col gap-2">
              <div class="grid grid-cols-3 gap-3">
                <div class="flex flex-col gap-1.5">
                  <span :id="id('cost-label')" class="font-medium">{{
                    form.cost.form === '{}' ? 'Per unit' : 'Total'
                  }}</span>
                  <MoneyInput
                    :id="id('cost')"
                    :aria-labelledby="`${id('cost-part')} ${id('cost-label')}`"
                    :value="form.cost.amount"
                    :currency="form.cost.currency"
                    :revision="revision"
                    :invalid="invalid.has('cost')"
                    @edit="costAmount.edit"
                    @commit="costAmount.commit"
                    @invalid="costAmount.invalid"
                  />
                </div>
                <div class="flex flex-col gap-1.5">
                  <span class="font-medium" aria-hidden="true">Currency</span>
                  <PickerField
                    :id="id('cost-currency')"
                    :ws="props.ws"
                    label="Cost currency"
                    :value="form.cost.currency"
                    @change="(v) => (form.cost = { ...form.cost, currency: v })"
                    @move="(d, el) => moveFrom(el, d)"
                  />
                </div>
                <div class="flex flex-col gap-1.5">
                  <span :id="id('date-label')" class="font-medium">Date</span>
                  <DateField
                    :id="id('date')"
                    :aria-labelledby="`${id('cost-part')} ${id('date-label')}`"
                    :value="form.cost.date"
                    label="Cost date"
                    :inline-label="false"
                    :today="today()"
                    :revision="revision"
                    :invalid="invalid.has('date')"
                    @edit="costDate.edit"
                    @commit="costDate.commit"
                    @invalid="costDate.invalid"
                  />
                </div>
              </div>
              <div class="grid grid-cols-3 gap-3">
                <div v-if="showTotal" class="flex flex-col gap-1.5">
                  <span :id="id('cost-total-label')" class="font-medium">Plus in total</span>
                  <MoneyInput
                    :id="id('cost-total')"
                    :aria-labelledby="`${id('cost-part')} ${id('cost-total-label')}`"
                    :value="form.cost.total"
                    :currency="form.cost.currency"
                    :revision="revision"
                    :invalid="invalid.has('costTotal')"
                    @edit="costTotal.edit"
                    @commit="costTotal.commit"
                    @invalid="costTotal.invalid"
                  />
                </div>
                <div class="col-span-2 flex flex-col gap-1.5">
                  <span :id="id('label-label')" class="font-medium">Label</span>
                  <Input
                    :id="id('label')"
                    :aria-labelledby="`${id('cost-part')} ${id('label-label')}`"
                    :model-value="form.cost.label ?? ''"
                    @update:model-value="(v) => setLabel(String(v))"
                  />
                </div>
              </div>
              <p v-if="costEach !== null" class="text-muted-foreground tabular-nums">{{ costEach }}</p>
            </div>
          </fieldset>

          <fieldset>
            <legend :id="id('price-part')" class="float-left mr-3 leading-7 font-semibold">Price</legend>
            <div class="bg-muted inline-flex rounded-md p-0.5">
              <label
                v-for="p in PRICES"
                :key="p.value"
                :for="id(`price-${p.value}`)"
                class="has-[:checked]:bg-card has-[:focus-visible]:ring-ring/50 cursor-pointer rounded px-2 py-0.5 has-[:checked]:shadow-xs has-[:focus-visible]:ring-3"
              >
                <input
                  :id="id(`price-${p.value}`)"
                  type="radio"
                  class="sr-only"
                  :name="id('price-form')"
                  :value="p.value"
                  :checked="form.price.form === p.value"
                  @change="choosePrice(p.value)"
                />{{ p.label }}
              </label>
            </div>
            <div v-if="form.price.form !== 'none'" class="mt-2 flex flex-col gap-2">
              <div class="grid grid-cols-3 gap-3">
                <div class="flex flex-col gap-1.5">
                  <span :id="id('price-label')" class="font-medium">{{
                    form.price.form === '@' ? 'Per unit' : 'Total'
                  }}</span>
                  <MoneyInput
                    :id="id('price')"
                    :aria-labelledby="`${id('price-part')} ${id('price-label')}`"
                    :value="form.price.amount"
                    :currency="form.price.currency"
                    :revision="revision"
                    :invalid="invalid.has('price')"
                    @edit="priceAmount.edit"
                    @commit="priceAmount.commit"
                    @invalid="priceAmount.invalid"
                  />
                </div>
                <div class="flex flex-col gap-1.5">
                  <span class="font-medium" aria-hidden="true">Currency</span>
                  <PickerField
                    :id="id('price-currency')"
                    :ws="props.ws"
                    label="Price currency"
                    :value="form.price.currency"
                    @change="(v) => (form.price = { ...form.price, currency: v })"
                    @move="(d, el) => moveFrom(el, d)"
                  />
                </div>
              </div>
              <p v-if="priceEach !== null" class="text-muted-foreground tabular-nums">{{ priceEach }}</p>
            </div>
          </fieldset>

          <p class="text-muted-foreground">
            Reads as: <span class="text-foreground tabular-nums">{{ reads === '' ? '(amount left out)' : reads }}</span>
          </p>
          <p v-if="checking" role="status" class="text-muted-foreground">{{ CHECKING }}</p>
          <p v-else-if="refusal !== null" role="alert" class="text-destructive">{{ refusal }}</p>
          <div class="flex justify-end gap-2">
            <Button type="button" variant="outline" size="sm" @click="end('cancel', props.original)"
              >Cancel <Kbd aria-hidden="true">{{ keysText(KEYS.editor.cancel, apple) }}</Kbd></Button
            >
            <Button type="submit" size="sm"
              >Done <Kbd aria-hidden="true">{{ keysText(KEYS.editor.down, apple) }}</Kbd></Button
            >
          </div>
        </template>
      </form>
      <div ref="layer" data-slot="ft-popups" />
    </div>
  </Teleport>
</template>
