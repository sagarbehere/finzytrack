<script setup lang="ts">
// The Account cell's editor (S1055, A-transactions TS15; Part A "Editing", Account; B.2.3 `account`; board 3's A): the
// cell picker (`CellCombobox`) over the accounts catalog (`catalog/accounts.ts`, the read the filter bar's field
// shares), offering a posting's choices (`choices.ts`, `use: 'posting'`): the declared accounts open on the row's date
// by Beancount's rule, and the account the posting holds, marked "closed" or "not open yet" when it is not open then;
// never a parent, never a new name (INV-15). Each option carries its kind as a badge (board 3). With nothing matching,
// R2-D10's words, or, for the exact name of an account not open on that date, when it opens or closed (`postingNoMatch`).
// The footer: "Accounts open on <date> · 3 of 214 · new names are not made here" (board 3).
import { computed } from 'vue'

import { useAccounts } from '../../../catalog/accounts'
import type { CivilDate } from '../../../domain/brands'
import { accountChoices, postingNoMatch } from '../accounts/choices'
import type { PickOption } from '../table/cellChoice'
import type { EditorExit } from '../table/gridKeys'
import CellCombobox from './CellCombobox.vue'

const props = defineProps<{
  ws: string
  openOn: CivilDate | undefined
  start: string
  selectAll: boolean
  label: string
  held: string
  done: (how: EditorExit | 'blur', value: string) => void
}>()

const accounts = useAccounts(() => props.ws)
const status = computed(() => (accounts.isError.value ? 'error' : accounts.isPending.value ? 'loading' : 'ready'))
const list = computed(() => accounts.data.value ?? [])
const options = (search: string) =>
  accountChoices(list.value, { use: 'posting', search, openOn: props.openOn, held: props.held })
const total = computed(() => options('').length)

function choices(filter: string): readonly PickOption[] {
  const kinds = new Map<string, string | null>(list.value.map((a) => [a.name, a.account_kind]))
  return options(filter).map((c) => ({ name: c.name, mark: c.mark, badge: kinds.get(c.name) ?? null }))
}
function footer(shown: number): string {
  const where = props.openOn === undefined ? 'Accounts' : `Accounts open on ${props.openOn}`
  return `${where} · ${String(shown)} of ${String(total.value)} · new names are not made here`
}
</script>

<template>
  <CellCombobox
    :start="props.start"
    :select-all="props.selectAll"
    :label="props.label"
    :held="props.held"
    :choices="choices"
    :status="status"
    list-label="Accounts"
    loading-text="Loading accounts…"
    error-text="Could not read the accounts."
    :retry="() => void accounts.refetch()"
    :no-match="(text: string) => postingNoMatch(text, list, props.openOn)"
    none-text="There are no accounts to choose."
    :footer="footer"
    :done="props.done"
  />
</template>
