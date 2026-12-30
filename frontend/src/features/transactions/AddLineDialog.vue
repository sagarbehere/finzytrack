<script setup lang="ts">
// "Add posting" (S1067, A-transactions TS19a; Part A "Add posting (⌥A or the ⋯ menu) uses the transaction's currency",
// S.5; board 3's note; INV-15, INV-33): a small form for one new posting of the focused transaction, made into one draft
// step when it is done (`edits.addLineAct`). The page mounts it already open (`v-if`), so its fields are set on mount
// as on every later open (fix round 1, V2: the first open left the currency empty). Account: the accounts the ledger declares, open on the transaction's date
// (never a new name, INV-15). Amount: as typed, with its sign (no sign is assumed for any account), or empty for
// Beancount to fill in. Currency: the ledger's commodities, the transaction's currency first (`currencyOf`).
// Keys: focus starts on Account; Tab moves on; Enter on Add makes the line; Esc closes with focus back on the row
// (DialogShell). A refusal stays in the form with its one line.
import { computed, ref, useId, watch } from 'vue'

import AccountCombobox from '../../components/app/accounts/AccountCombobox.vue'
import DialogShell from '../../components/app/DialogShell.vue'
import PickerField from '../../components/app/editors/PickerField.vue'
import FormField from '../../components/app/FormField.vue'
import { Button } from '../../components/ui/button'
import { Input } from '../../components/ui/input'
import type { CivilDate } from '../../domain/brands'

const props = defineProps<{
  ws: string
  /** "Corner Bakery, 2026-11-29": the transaction the line goes to. */
  rowLabel: string
  openOn: CivilDate | undefined
  /** The transaction's currency, when its lines have exactly one. */
  currency: string | null
  /** The last refusal's words, from the page. */
  refused: string | null
}>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ add: [line: { account: string; units: string; commodity: string }] }>()

const uid = useId()
const account = ref<string | null>(null)
const units = ref('')
const commodity = ref<string | null>(null)
watch(
  open,
  (now) => {
    if (!now) return
    account.value = null
    units.value = ''
    commodity.value = props.currency
  },
  { immediate: true },
)
const dirty = computed(() => account.value !== null || units.value !== '')

/** The currency picker's Tab or Shift+Tab kept its pick: focus moves on through the form's controls. */
function moveFrom(from: HTMLElement, direction: 'next' | 'previous'): void {
  const form = from.closest('form')
  if (form === null) return
  const all = [...form.querySelectorAll<HTMLElement>('button, input')].filter((el) => el.tabIndex >= 0)
  const at = all.findIndex((el) => el === from || el.contains(from) || from.contains(el))
  all[direction === 'next' ? at + 1 : at - 1]?.focus()
}

function add(): void {
  emit('add', { account: account.value ?? '', units: units.value, commodity: commodity.value ?? '' })
}
</script>

<template>
  <DialogShell v-model:open="open" title="Add posting" :description="props.rowLabel" :dirty="dirty">
    <form class="flex flex-col gap-3" @submit.prevent="add">
      <FormField :id="`${uid}-account`" label="Account">
        <AccountCombobox
          :id="`${uid}-account`"
          v-model="account"
          :ws="props.ws"
          label="Account"
          placeholder="Pick an account"
          use="posting"
          v-bind="props.openOn === undefined ? {} : { openOn: props.openOn }"
        />
      </FormField>
      <FormField :id="`${uid}-units`" label="Amount" help="Leave it empty for Beancount to fill it in." optional>
        <Input
          :id="`${uid}-units`"
          :model-value="units"
          v-bind="{ inputmode: 'decimal', autocomplete: 'off' }"
          class="text-right"
          @update:model-value="(v: string | number) => (units = String(v))"
        />
      </FormField>
      <FormField :id="`${uid}-currency`" label="Currency">
        <PickerField
          :id="`${uid}-currency`"
          :ws="props.ws"
          label="Currency"
          :value="commodity"
          @change="(v: string) => (commodity = v)"
          @move="(d: 'next' | 'previous', el: HTMLElement) => moveFrom(el, d)"
        />
      </FormField>
      <p v-if="props.refused !== null" role="alert" class="text-destructive text-sm">{{ props.refused }}</p>
      <div class="flex justify-end gap-2">
        <Button type="button" variant="outline" @click="open = false">Cancel</Button>
        <Button type="submit">Add posting</Button>
      </div>
    </form>
  </DialogShell>
</template>
