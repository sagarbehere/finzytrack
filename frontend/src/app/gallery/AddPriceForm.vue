<script setup lang="ts">
// The gallery's "Add price" form (S0200), the form of the forms canvas the owner approved on 2026-12-01 (F1-F11), over
// the real primitives: `FormField` for each field, one `useFieldErrors` for the form, Enter saves (F9a). Every value and
// word is invented (INV-23) and nothing is saved: Save waits a moment, then either says it would have added the price or,
// with "Refuse on the server" ticked, answers like the server's VALIDATION_FAILED with an issue on Price, which goes
// through the app's error path to the Price field (`present(error, { form })`). "Today" is a fixed invented date, so
// no clock is read. Date and Price are plain fields drawn in the looks the owner picked for M4's DateField (F4c: ISO
// text) and MoneyInput (F5c: right-aligned, as typed while editing): specimens of BL-0360, which builds them. Commodity
// and Currency are plain fields here; the pickers (INV-15: existing commodities only) are L9-08 and L9-09 (M4).
import { computed, reactive, ref, useId } from 'vue'

import { decodeError } from '../../api/errors'
import FormField from '../../components/app/FormField.vue'
import { useFieldErrors } from '../../components/app/useFieldErrors'
import { Button } from '../../components/ui/button'
import { Checkbox } from '../../components/ui/checkbox'
import { Input } from '../../components/ui/input'
import { useErrors } from '../errors'

const props = defineProps<{
  /** Opened from a holding's row: the commodity is fixed (read-only) and it chooses the currency (disabled), F7a. */
  fixed?: boolean
}>()
const emit = defineEmits<{ cancel: []; added: [text: string] }>()
const dirty = defineModel<boolean>('dirty', { default: false })
const busy = defineModel<boolean>('busy', { default: false })

const TODAY = '2026-12-01'
const INITIAL = { commodity: 'ACME', date: '2026-12-05', price: '1234.50', currency: 'USD', note: '' }
type Values = typeof INITIAL
type Name = keyof Values
const FIELDS: readonly Name[] = ['commodity', 'date', 'price', 'currency', 'note']
const values = reactive<Values>({ ...INITIAL })
const refuse = ref(false)
const refuseId = `g-refuse-${useId()}`

function validate(v: Values): Partial<Record<Name, string | null>> {
  const date =
    v.date === ''
      ? 'Enter a date.'
      : !/^\d{4}-\d{2}-\d{2}$/.test(v.date)
        ? 'Write the date as YYYY-MM-DD, for example 2026-11-30.'
        : v.date > TODAY
          ? 'A price cannot be dated after today.'
          : null
  return {
    commodity: v.commodity === '' ? 'Enter a commodity.' : null,
    date,
    price: v.price === '' ? 'Enter a price.' : null,
    currency: v.currency === '' ? 'Enter a currency.' : null,
  }
}

const form = useFieldErrors({ fields: FIELDS, values: () => values, validate })
const errors = useErrors()
const isDirty = computed(() => FIELDS.some((name) => values[name] !== INITIAL[name]))

function sync(): void {
  dirty.value = isDirty.value
}

/** The server's answer to a refused price, as the API layer decodes it. */
const refusal = () =>
  decodeError(422, {
    error: {
      code: 'VALIDATION_FAILED',
      class: 'invalid',
      message: 'Finzytrack could not accept this request because some values are not valid.',
      data_safe: true,
      next_step: 'Correct the marked values, then try again.',
      issues: [{ path: '/price', message: 'This price is far from the last one. Check the digits.' }],
      retryable: false,
      retry_after_ms: null,
      details: null,
      correlation_id: 'gallery',
    },
    meta: { request_id: 'gallery', workspace_id: null, ledger_version: null, config_version: null },
  })

async function save(): Promise<void> {
  if (busy.value) return
  const attempt = form.submit()
  if (attempt === null) return
  busy.value = true
  await new Promise((resolve) => setTimeout(resolve, 300))
  busy.value = false
  if (refuse.value) {
    errors.present(refusal(), { form: form.target(attempt) })
    return
  }
  const v = attempt.values
  emit('added', `Added (not really): ${v.commodity} ${v.price} ${v.currency} on ${v.date}.`)
  Object.assign(values, INITIAL)
  form.reset()
  sync()
}

function cancel(): void {
  emit('cancel')
}

function reset(): void {
  Object.assign(values, INITIAL)
  form.reset()
  sync()
}

defineExpose({ reset })

const set = (name: Name) => (value: string | number) => {
  values[name] = String(value)
  sync()
}
</script>

<template>
  <form novalidate class="flex flex-col gap-4" @submit.prevent="save" @keydown="form.onEnter">
    <FormField
      :id="form.id('commodity')"
      label="Commodity"
      :error="form.error('commodity')"
      :readonly="props.fixed"
      @leave="form.leave('commodity')"
    >
      <template #default="{ attrs }">
        <Input v-bind="attrs" :model-value="values.commodity" @update:model-value="set('commodity')($event)" />
      </template>
    </FormField>
    <FormField
      :id="form.id('date')"
      label="Date"
      help="The day of the price. Not after today."
      :error="form.error('date')"
      @leave="form.leave('date')"
    >
      <template #default="{ attrs }">
        <Input
          v-bind="{ ...attrs, inputmode: 'numeric', autocomplete: 'off' }"
          class="tabular-nums"
          placeholder="YYYY-MM-DD"
          :model-value="values.date"
          @update:model-value="set('date')($event)"
        />
      </template>
    </FormField>
    <FormField
      :id="form.id('price')"
      label="Price"
      help="The price of one unit, in the currency below."
      :error="form.error('price')"
      @leave="form.leave('price')"
    >
      <template #default="{ attrs }">
        <Input
          v-bind="{ ...attrs, inputmode: 'decimal', autocomplete: 'off' }"
          class="text-right tabular-nums"
          :model-value="values.price"
          @update:model-value="set('price')($event)"
        />
      </template>
    </FormField>
    <FormField
      :id="form.id('currency')"
      label="Currency"
      :help="props.fixed ? 'Chosen by the commodity.' : undefined"
      :error="form.error('currency')"
      :disabled="props.fixed"
      @leave="form.leave('currency')"
    >
      <template #default="{ attrs }">
        <Input v-bind="attrs" :model-value="values.currency" @update:model-value="set('currency')($event)" />
      </template>
    </FormField>
    <FormField :id="form.id('note')" label="Note" optional @leave="form.leave('note')">
      <template #default="{ attrs }">
        <Input
          v-bind="attrs"
          placeholder="From the broker's statement"
          :model-value="values.note"
          @update:model-value="set('note')($event)"
        />
      </template>
    </FormField>
    <label :for="refuseId" class="text-muted-foreground flex items-center gap-1.5 text-sm">
      <Checkbox :id="refuseId" :model-value="refuse" @update:model-value="refuse = $event === true" />
      Refuse on the server (a simulated answer)
    </label>
    <div class="flex justify-end gap-2">
      <Button type="button" variant="outline" @click="cancel">Cancel</Button>
      <Button type="submit" :disabled="busy">Add price</Button>
    </div>
  </form>
</template>
