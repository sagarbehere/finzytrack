<script setup lang="ts">
// ChangeView (S0263, S-U2 U2-6; shared-layer §6 "ChangeView (D2)"; Part A "ChangeView", "At 400 px"; boards 2, 3, 6):
// one change as its record holds it, top to bottom:
// 1. **Breaks a reconciled balance** (only when it does): a warning strip, one sentence per balance (`balanceWords.ts`);
//    none for a change not saved, and for one that cannot be told "If this change was saved, …" (fix round 1,
//    verifier V1); the sentence speaks of "after this change", so it is the same before a save, after it and when
//    the save cannot be told (S0300, BL-0470).
//    The account name opens its transactions (D6, a drill link).
// 2. **Warnings accepted**: "Saved with 1 warning accepted." and each recorded error (its type, message, account and
//    date); a record from before Finzytrack kept their text says so.
// 3. **Net effect** (`NetEffectPills`).
// 4. **Two tabs** (PageTabs): "Transactions (N)" and "File diff (N files)"; the first opens, or the diff when the change
//    lists no transactions.
// 5. **Transactions**: the shared DataTable, row mode, as the transaction grid, grouped Added / Changed / Removed
//    (`changeEntries.ts`); no sort (B.5). It scrolls sideways inside its own box at 400 px, its # column pinned.
// 6. **File diff** (`FileDiff`).
// Every text is drawn as text (INV-09); every number as the server sent it (EP-23).
// S0264 (U2-8): a proposal before its save (`outcome: 'proposed'`, ProposalReview): "This save breaks a reconciled
// balance." over the facts (no sentence about the ledger now: it is not saved yet), and "1 new ledger error. You can save
// anyway." with each error (S2000 round 3, verifier X2: Finzytrack's advice is counted as advice, "1 piece of advice
// from Finzytrack", never as a ledger error); `focusTarget()` is where the dialog's focus starts: the table's active row (or its region
// before a row is drawn), else the open tab.
// S1027 (the UX red team's UX-3, UX-5, UX-6, UX-15, UX-17; INV-22):
// - the figures are labelled by the outcome: "Would have changed:" before the pills of a change not saved (the trail
//   keeps its plan's lines) and its groups "Would add · N"; "If saved:" for one that cannot be told, and its groups
//   "If saved, adds · N" (verifier round 1, F-2);
// - the strip of a change since undone speaks in the past ("Broke a reconciled balance (since undone)."), or "…; it
//   may since have been undone." when that cannot be told; the balance sentence stays anchored "after this change";
// - an accepted error that is a broken balance's own (the strip's key) is not listed again under it, and an error is
//   said in its words, without the engine's class name;
// - in a dialog (`proposed`) the strip names the flow's verb ("This undo breaks …"), or has no heading when the
//   why-line above already says it (`saidAbove`);
// - a table of one currency names it in its Amount header and has no Currency column (conventions §3, MR2-3).
import { computed, shallowRef, useTemplateRef, watch } from 'vue'

import { formatCount } from '../../../domain/format'
import { useDrillLink } from '../filters/useDrillLink'
import PageTabs from '../PageTabs.vue'
import DataTable from '../table/DataTable.vue'
import { breakRest } from './balanceWords'
import { changeColumns } from './changeColumns'
import { entryBlocks, groupCounts, groupOfRow, soleCommodity } from './changeEntries'
import FileDiff from './FileDiff.vue'
import NetEffectPills from './NetEffectPills.vue'
import type { ShownChange } from './types'

const props = defineProps<{
  change: ShownChange
  /** Whether the change was saved (fix round 1, verifier V1): only a saved change breaks a balance; one that was not
   * saved shows no broken balance, and one that cannot be told shows the facts as conditional, with no sentence about
   * the ledger now. The warnings were accepted for it either way. `proposed`: not saved yet (S0264). S1027 (UX-5):
   * `undone`, saved and since undone; `undo-unknown`, saved, and whether it was undone cannot be told. */
  outcome: 'saved' | 'not-saved' | 'unknown' | 'proposed' | 'undone' | 'undo-unknown'
  /** A proposal's flow (S1027, UX-15): its strip says "This undo breaks …" for an undo. Default `save`. */
  verb?: 'save' | 'undo'
  /** The why-line above already says that it breaks a reconciled balance (S1027, UX-15): the strip has no heading. */
  saidAbove?: boolean
  /** Names the table's read (its selection is bound to it): the change's id. */
  readKey: string
}>()

const TRANSACTION = { one: 'transaction', other: 'transactions' }
const plural = (n: number, one: string, other: string) => `${formatCount(n)} ${n === 1 ? one : other}`

const breaks = computed(() => (props.outcome === 'not-saved' ? [] : (props.change.breaks_reconciled ?? [])))
/** The strip's heading (null: none, the why-line above says it). */
const stripHeading = computed((): string | null => {
  switch (props.outcome) {
    case 'saved':
      return 'Breaks a reconciled balance.'
    case 'undone':
      return 'Broke a reconciled balance (since undone).'
    case 'undo-unknown':
      return 'Broke a reconciled balance; it may since have been undone.'
    case 'proposed':
      return props.saidAbove ? null : `This ${props.verb ?? 'save'} breaks a reconciled balance.`
    default:
      return 'If this change was saved, it breaks a reconciled balance.'
  }
})
/** Saved, whether or not since undone. */
const wasSaved = computed(() => ['saved', 'undone', 'undo-unknown'].includes(props.outcome))
const warnings = computed(() => {
  const n = props.change.acknowledged_error_keys.length
  if (n === 0) return null
  if (props.outcome === 'proposed') {
    const advice = (props.change.acknowledged_errors ?? []).filter((e) => e.advice === true).length
    const errors = n - advice
    const parts = [
      ...(errors > 0 ? [plural(errors, 'new ledger error', 'new ledger errors')] : []),
      ...(advice > 0 ? [`${plural(advice, 'piece', 'pieces')} of advice from Finzytrack`] : []),
    ]
    return `${parts.join(' and ')}. You can save anyway.`
  }
  const what = plural(n, 'warning', 'warnings')
  return wasSaved.value ? `Saved with ${what} accepted.` : `${what} accepted for this change.`
})
/** The accepted errors to list: not a broken balance's own, which the strip above says (S1027, UX-6). */
const listedErrors = computed(() => {
  const errors = props.change.acknowledged_errors
  if (errors === null) return null
  const said = new Set(breaks.value.map((b) => b.key))
  return errors.filter((e) => !said.has(e.key))
})
/** The words before the pills (S1027, UX-3). */
const netLead = computed(() =>
  props.outcome === 'not-saved' ? 'Would have changed:' : props.outcome === 'unknown' ? 'If saved:' : null,
)
const blocks = computed(() => (props.change.entries === null ? [] : entryBlocks(props.change.entries)))
const groupOf = computed(() =>
  groupOfRow(
    groupCounts(props.change.entries ?? []),
    props.outcome === 'not-saved' ? 'not-saved' : props.outcome === 'unknown' ? 'unknown' : 'done',
  ),
)
const columns = computed(() => changeColumns(soleCommodity(props.change.entries ?? [])))
const total = computed(() => props.change.entries_total ?? props.change.entries?.length ?? null)
const tabs = computed(() => {
  const n = total.value
  const files = props.change.diff?.length ?? null
  return [
    {
      id: 'entries',
      label: n === null || props.change.entries === null ? 'Transactions' : `Transactions (${formatCount(n)})`,
    },
    { id: 'diff', label: files === null ? 'File diff' : `File diff (${plural(files, 'file', 'files')})` },
  ]
})
const tab = shallowRef(props.change.entries === null ? 'diff' : 'entries')
watch(
  () => props.readKey,
  () => {
    tab.value = props.change.entries === null ? 'diff' : 'entries'
  },
)

const root = useTemplateRef<HTMLElement>('root')
const table = useTemplateRef<{ activeCell: () => HTMLElement | null }>('table')
/** Where a dialog's focus starts (S0264): the table's active row (or its region), else the open tab. */
function focusTarget(): HTMLElement | null {
  return (
    table.value?.activeCell() ?? root.value?.querySelector<HTMLElement>('[role="tab"][data-state="active"]') ?? null
  )
}
defineExpose({ focusTarget })

const drill = useDrillLink()
const accountLink = (account: string) => drill.to({ account: { name: account, match: 'exact' } }, account)
</script>

<template>
  <div ref="root" class="flex min-w-0 flex-col gap-3">
    <div
      v-if="breaks.length > 0"
      class="bg-notice-warning text-notice-warning-foreground flex flex-col gap-1 rounded-lg px-3.5 py-2.5 text-sm"
    >
      <p v-if="stripHeading !== null" class="font-semibold">{{ stripHeading }}</p>
      <p v-for="b in breaks" :key="b.key" class="[overflow-wrap:anywhere]">
        <RouterLink
          :id="`ft-break-${b.key}`"
          :to="accountLink(b.account)"
          class="underline underline-offset-2"
          tabindex="0"
          @click="drill.open($event, `ft-break-${b.key}`, accountLink(b.account))"
          >{{ b.account }}</RouterLink
        >{{ breakRest(b) }}
      </p>
    </div>
    <div v-if="warnings !== null" class="flex flex-col gap-1 text-sm">
      <p class="font-semibold">{{ warnings }}</p>
      <ul v-if="listedErrors !== null" class="flex flex-col gap-0.5">
        <li v-for="e in listedErrors" :key="e.key" class="[overflow-wrap:anywhere]">
          {{ e.message
          }}<span v-if="e.account !== null || e.date !== null" class="text-muted-foreground">
            ({{ [e.account, e.date].filter((x) => x !== null).join(', ') }})</span
          >
        </li>
      </ul>
      <p v-else class="text-muted-foreground">
        This change was recorded before Finzytrack kept the text of its warnings.
      </p>
    </div>
    <NetEffectPills :lines="props.change.net_effect" :lead="netLead" />
    <PageTabs v-model="tab" :tabs="tabs" label="What this change did">
      <div v-if="tab === 'entries'" class="flex flex-col gap-2 pt-2">
        <p v-if="props.change.entries === null" class="text-muted-foreground text-sm">
          This change does not list its transactions. See the file diff.
        </p>
        <DataTable
          v-else
          ref="table"
          class="h-[min(32rem,70vh)]"
          label="Transactions in this change"
          :columns="columns"
          :blocks="blocks"
          :total="total"
          :noun="TRANSACTION"
          :read-key="props.readKey"
          :group-of="groupOf"
          grid-lines="ledger"
        />
      </div>
      <div v-else class="pt-2">
        <FileDiff :diff="props.change.diff" :truncated="props.change.diff_truncated" />
      </div>
    </PageTabs>
  </div>
</template>
