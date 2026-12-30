<script setup lang="ts">
// The Accounts page (S0329, A-accounts UI1a; CAP-ACCT-TREE, CAP-ACCT-FILTERS, CAP-ACCT-PERIOD-BAL, CAP-ACCT-DRILL;
// A-accounts.md Part A §1 "The Accounts page", boards 1 and 11): every account as a tree with its balance.
// - **Layout** (MR1-MR4): the header; the filter bar (the shared period control, which opens on Year to date; the text
//   field "Find an account (name, account number…)", live after its pause; "Show closed accounts (N)"); the header line
//   in words with its help (Finance meaning 1, 15; Q22: why the roots do not add to zero), whose text opens on a click
//   or Enter, never on hover (MR2-4); "Expand all · Collapse all"; the tree (DataTable tree rows, UI0a/UI0b), the
//   roots expanded one level until the user changes it (kept per workspace). No totals across accounts (MR1).
// - **Reads** (`reads.ts`): the accounts catalog (shared with the pickers), the figures for the period, and the
//   search's names while it has text. The tree is the list's (`tree.ts`); a figure is never summed here (B.5).
// - **States** (board 11): the list's first read failing is the page's error (ErrorState with Try again); a failed
//   re-read keeps the rows under the strip "Could not update the accounts. Showing what was read at 14:32."; figures
//   that fail alone keep the tree and say "Could not read the balances." with Try again; loading "Reading your
//   accounts…" over the skeleton rows (MR3-30); an empty ledger "No accounts yet. Open your first account." (New
//   account joins with UI2a); a search with no match "No accounts match. Clear the search." with Clear; a search
//   matching only hidden closed accounts "No open account matches. 1 closed account does." with "Show it" (MR3-11).
//   The words are the design's and board 11's (S0337 fix round 1, BL-0633); the `?` list names the keys "Accounts".
// - **Keys** (INV-33; the keyboard map's Accounts rows this slice owns): the tree's keys (UI0b), Enter shows the
//   row's transactions (the account and its sub-accounts; Assets, Liabilities and Equity up to the as-of day, Income
//   and Expenses over the period: the figure's own scope; "Show Transactions" in the `?` list, board 11), and Back
//   returns focus to the row; ⌥I on a row opens its "incl." list, and Esc gives focus back to the row (S0329 fix
//   round 1, INV-33); `/` goes to the search field and Enter there back to the tree. The row's accessible name is its
//   account, its close date, its balance and its "incl." words.
// - **S0337 (A-accounts UI1b):** the reconciliation marks (`reconcile.status` at the period's end, `reads.ts`) give each
//   Assets and Liabilities row its marker (`marker.ts`, `ReconcileMarker.vue`): the server's state and words, a
//   collapsed parent's "Check fails · Checking"; the marks failing alone keep the tree and say "Could not read the
//   reconciliation status." with Try again. ⌥J goes to the next account whose check fails, opening its branch
//   ("No other account needs you." when there is none, said only once the marks are read). The ⋯ has a column of its
//   own, so it never covers the balance (board 1). The ⋯ menu (on the selected row, Shift+F10, a right-click) has
//   the items built so far: Show Transactions (Enter) and Show Activity (⌥H: Activity with the account and its
//   sub-accounts). ⌥E opens "+3 more"'s list. One row popup is open at a time (`view.ts`). The row's accessible name
//   adds the marker's title and lines.
// Not here: the ⋯ menu's Reconcile…, Edit…, Rename or move…, Close…, Merge into… and Delete… (their slices: RC,
// UI2a-UI2d); ◐ Reconciling (RC2a, BL-0601); New account and ⌥N (UI2a). S2007: ⌥O's details panel is `panel.ts`.
import { Info } from '@lucide/vue'
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { computed, nextTick, provide, ref, useId, useTemplateRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useAccounts } from '../../catalog/accounts'
import EmptyState from '../../components/app/EmptyState.vue'
import FilterBar from '../../components/app/filters/FilterBar.vue'
import { useDrillLink } from '../../components/app/filters/useDrillLink'
import { useFilters } from '../../components/app/filters/useFilters'
import IconButton from '../../components/app/IconButton.vue'
import { KEYS } from '../../components/app/keyActions'
import { pageKey } from '../../components/app/keyGroups'
import { usePopupLayer } from '../../components/app/popupLayer'
import QueryState from '../../components/app/QueryState.vue'
import { useRecordReturnFocus, useReturnFocus } from '../../components/app/returnFocus'
import DataTable from '../../components/app/table/DataTable.vue'
import type { PageKey, RowMenuItem } from '../../components/app/table/types'
import { useTreeRows } from '../../components/app/table/useTreeRows'
import UpdatingNote from '../../components/app/UpdatingNote.vue'
import { chordOf } from '../../components/app/keyGroups'
import { showToast } from '../../components/app/useToasts'
import { useQueryState } from '../../components/app/useQueryState'
import { Button } from '../../components/ui/button'
import { Checkbox } from '../../components/ui/checkbox'
import DetailsPanel from './DetailsPanel.vue'
import { useDetailsPanel } from './panel'
import { ACCOUNTS_FILTERS, balancesInput } from './accountsFilters'
import { ACCOUNT_COLUMNS, balanceText } from './columns'
import { nextNeedingYou, treeOrder } from './marker'
import { watchInput } from './modality'
import { useFigures, useMarks, useSearch } from './reads'
import { buildTree, inclNotes, type AccountRow, type InclNote } from './tree'
import { useMarkers } from './useMarkers'
import { ACCOUNTS_VIEW, type OpenPopup } from './view'
import { drillOf, headerLine, HELP_TEXT, noOpenMatch } from './words'

const route = useRoute()
const router = useRouter()
const ws = String(route.params['ws'] ?? '')

const filters = useFilters(ACCOUNTS_FILTERS)
const applied = computed(() => filters.applied.value)
const input = computed(() => balancesInput(applied.value.period, filters.today()))
const showClosed = computed(() => applied.value.closed === true)
const text = computed(() => applied.value.search)

const accounts = useAccounts(ws)
const figures = useFigures(ws, input)
const search = useSearch(ws, text)
const marks = useMarks(ws, () => input.value.as_of)
watchInput()

const figureData = computed(() => figures.data.value ?? null)
const tree = computed(() => {
  const f = figureData.value
  const searching = text.value !== undefined && text.value !== ''
  return buildTree({
    accounts: accounts.data.value ?? [],
    balances: f?.items ?? null,
    rootOrder: f?.rootOrder ?? [],
    precision: f?.precision ?? new Map(),
    operating: f?.operating ?? [],
    showClosed: showClosed.value,
    matches: searching ? (search.data.value ?? null) : null,
  })
})
const searching = computed(() => text.value !== undefined && text.value !== '' && search.data.value !== undefined)

// the browsing tree keeps its expansion per workspace (UI0a); a search opens every branch it draws, stored nowhere,
// so a search never rewrites the user's expansion
const browse = useTreeRows(() => (searching.value ? [] : tree.value.roots), {
  tableId: 'accounts',
  depth: 1,
  name: (r: AccountRow) => r.segment,
})
const found = useTreeRows(() => (searching.value ? tree.value.roots : []), {
  tableId: null,
  depth: Number.MAX_SAFE_INTEGER,
  name: (r: AccountRow) => r.segment,
})
const rows = computed(() => (searching.value ? found : browse))
const blocks = computed(() => rows.value.blocks.value)

const notes = computed(() => {
  const f = figureData.value
  if (f === null) return new Map<string, InclNote>()
  const segments = new Map((accounts.data.value ?? []).map((a) => [a.name as string, a.segment]))
  return inclNotes({
    shown: blocks.value.map((b) => b.id),
    inTree: tree.value.inTree,
    figures: f.items,
    parentOf: tree.value.parentOf,
    segmentOf: (name) => segments.get(name) ?? name,
    showClosed: showClosed.value,
    precision: f.precision,
    operating: f.operating,
  })
})
function turnOnClosed(): void {
  filters.set({ closed: true })
}

// --- The reconciliation markers (S0337) ------------------------------------------------------------------------------
const today = computed(() => filters.today())
const { ownMarkers, markers } = useMarkers({
  accounts: () => accounts.data.value ?? [],
  marks: () => marks.data.value,
  precision: () => figureData.value?.precision ?? new Map<string, number>(),
  asOf: () => input.value.as_of,
  today,
  roots: () => tree.value.roots,
  inTree: () => tree.value.inTree,
  shown: () => blocks.value.map((b) => b.id),
  collapsed: (id) => rows.value.tree.facts(id)?.expanded === false,
})
const marksFailed = computed(() => marks.error.value !== null)

/** The row popup that is open: the "incl." list, the marker's detail or the breakdown; it closes when its row's
 * content leaves. */
const open = ref<OpenPopup | null>(null)
watch([notes, markers, blocks], ([n, m, b]) => {
  const o = open.value
  if (o === null) return
  const gone =
    (o.kind === 'incl' && !n.has(o.name)) ||
    (o.kind === 'marker' && !m.has(o.name)) ||
    (o.kind === 'breakdown' && !b.some((x) => x.id === o.name && x.block.balance?.more != null))
  if (gone) open.value = null
})
function focusRow(name: string): void {
  void table.value?.activateBlock(name)
}
provide(ACCOUNTS_VIEW, { notes, markers, showClosed: turnOnClosed, open, focusRow })

/** ⌥J: the next account whose check fails, its branch opened (conventions §5's "next needing you"). With none found,
 * it says so only when the marks were read: while they are unread or their read failed, nothing is known, so it says
 * that instead (S0337 fix round 1, V3; INV-02). */
async function nextNeeding(block: AccountRow | null): Promise<void> {
  const needs = new Set([...ownMarkers.value].filter(([, m]) => m?.state === 'fails').map(([n]) => n))
  const id = nextNeedingYou(treeOrder(tree.value.roots), block?.name ?? null, needs)
  if (id === null) {
    const title = marksFailed.value
      ? 'Could not read the reconciliation status.'
      : marks.data.value === undefined
        ? 'The reconciliation status is still being read.'
        : 'No other account needs you.'
    showToast({ tone: 'info', title })
    return
  }
  const up: string[] = []
  for (let p = tree.value.parentOf.get(id) ?? null; p !== null; p = tree.value.parentOf.get(p) ?? null) up.unshift(p)
  for (const p of up) rows.value.tree.setExpanded(p, true)
  await nextTick()
  await table.value?.activateBlock(id)
}

/** Show Activity (⌥H): the changes to the account and its sub-accounts (Activity's URL contract: `account`, with
 * sub-accounts by default, `features/activity/activityFilters.ts`). */
function showActivity(r: Pick<AccountRow, 'name'>): void {
  recordReturn(`${RETURN_PREFIX}${r.name}`)
  void router.push({ name: 'activity', params: { ws }, query: { account: r.name } })
}

const rowMenu = (r: AccountRow): readonly RowMenuItem[] => [
  {
    label: 'Show Transactions',
    keys: chordOf(KEYS.table.enter),
    run: () => {
      onOpen(r)
    },
  },
  {
    label: 'Details',
    keys: chordOf(KEYS.accounts.details),
    run: () => {
      dp.open(r.name)
    },
  },
  {
    label: 'Show Activity',
    keys: chordOf(KEYS.accounts.activity),
    run: () => {
      showActivity(r)
    },
  },
]

/** The page's keys: ⌥I, ⌥J, ⌥H, ⌥E (the key registry's `KEYS.accounts`). */
const keys: readonly PageKey<AccountRow>[] = [
  pageKey(KEYS.accounts.incl, ({ block }: { block: AccountRow | null }) => {
    if (block !== null && notes.value.has(block.name)) open.value = { kind: 'incl', name: block.name, byFocus: false }
  }),
  pageKey(KEYS.accounts.next_needing_you, ({ block }: { block: AccountRow | null }) => {
    void nextNeeding(block)
  }),
  pageKey(KEYS.accounts.activity, ({ block }: { block: AccountRow | null }) => {
    if (block !== null) showActivity(block)
  }),
  pageKey(KEYS.accounts.breakdown, ({ block }: { block: AccountRow | null }) => {
    if (block?.balance?.more != null) open.value = { kind: 'breakdown', name: block.name, byFocus: false }
  }),
  pageKey(KEYS.accounts.details, ({ block }: { block: AccountRow | null }) => {
    dp.toggle(block?.name ?? null)
  }),
]

const dp = useDetailsPanel({
  input,
  figures: figureData,
  reads: { figures, marks },
  accounts,
  tree,
  showClosed,
  today,
  focusRow: (name) => table.value?.activateBlock(name),
  focusTree: () => (table.value?.activeCell() ?? heading.value)?.focus(),
  onOpen,
  showActivity,
})

const state = useQueryState(accounts, { isEmpty: () => tree.value.roots.length === 0 })
const figuresFailed = computed(() => figures.error.value !== null)
const searchFailed = computed(() => search.error.value !== null)

const header = computed(() => headerLine(input.value))

// --- Show Transactions (Enter; CAP-ACCT-DRILL) -----------------------------------------------------------------------
const drill = useDrillLink()
const recordReturn = useRecordReturnFocus()
const RETURN_PREFIX = 'accounts-row:'
function onOpen(r: Pick<AccountRow, 'name' | 'basis'>): void {
  const link = drillOf(r, input.value)
  recordReturn(`${RETURN_PREFIX}${r.name}`)
  void router.push(drill.to(link.filters, link.from))
}
useReturnFocus({
  ready: () => state.kind.value === 'data',
  heading: () => heading.value,
  focus: async (id) =>
    id.startsWith(RETURN_PREFIX)
      ? ((await table.value?.activateBlock(id.slice(RETURN_PREFIX.length))) ?? false)
      : false,
})

/** The row's accessible name: "Assets:Bank, 16,852.40 EUR, incl. 5.00 EUR on Bank itself, …" (the words are no Tab
 * stop, so a screen reader hears them with the row), then its marker: "Check fails: The check at the end of …"
 * (S0337). */
const rowName = (r: AccountRow): string => {
  const note = notes.value.get(r.name)
  const closed = r.closeDate === null ? '' : `closed ${r.closeDate}`
  const m = markers.value.get(r.name)
  const mark = m === undefined ? '' : `${m.below === null ? m.title : `${m.title} · ${m.below}`}: ${m.lines.join(' ')}`
  return [r.name, closed, balanceText(r), note?.words ?? '', mark].filter((p) => p !== '').join(', ')
}

// --- Keys and focus --------------------------------------------------------------------------------------------------
const bar = useTemplateRef<{ focusText(): void }>('bar')
const table = useTemplateRef<{ activeCell(): HTMLElement | null; activateBlock(id: string): Promise<boolean> }>('table')
const heading = useTemplateRef<HTMLElement>('heading')
function focusFilter(): void {
  bar.value?.focusText()
}
function toTable(): void {
  table.value?.activeCell()?.focus()
}
function clearSearch(): void {
  filters.set({ search: undefined })
  focusFilter()
}
function onToggle(v: boolean | 'indeterminate'): void {
  filters.set({ closed: v === true ? true : undefined })
}

const closedId = useId()
const closedLabel = computed(() => `Show closed accounts (${String(tree.value.closedCount)})`)
const helpOpen = ref(false)
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3">
    <div>
      <div class="flex items-baseline gap-3">
        <h1 ref="heading" tabindex="-1" class="text-page-title tracking-title font-bold focus-visible:outline-2">
          Accounts
        </h1>
        <UpdatingNote :updating="state.updating.value" />
      </div>
      <p class="text-muted-foreground mt-0.5">Your accounts and their balances.</p>
    </div>
    <FilterBar
      ref="bar"
      :filters="filters"
      label="Find accounts"
      search-label="Find an account by its name or account number"
      search-placeholder="Find an account (name, account number…)"
      :add-filter="false"
      @submit="toTable"
    >
      <template #fields>
        <label :for="closedId" class="inline-flex items-center gap-2 text-sm">
          <!-- the count changes after the first read: the name is the attribute, so it is never read stale -->
          <Checkbox :id="closedId" :aria-label="closedLabel" :model-value="showClosed" @update:model-value="onToggle" />
          <span aria-hidden="true">{{ closedLabel }}</span>
        </label>
      </template>
    </FilterBar>
    <div class="text-muted-foreground flex flex-wrap items-center gap-1.5 text-sm">
      <p>{{ header }}</p>
      <PopoverRoot v-model:open="helpOpen">
        <PopoverTrigger as-child>
          <IconButton label="About these balances" size="icon-sm"><Info aria-hidden="true" /></IconButton>
        </PopoverTrigger>
        <PopoverPortal v-bind="target === null ? { disabled: true } : { to: target }">
          <PopoverContent
            align="start"
            :side-offset="4"
            class="bg-popover text-popover-foreground z-50 w-96 rounded-xl border p-3 text-sm shadow-md"
          >
            <p v-for="(line, i) in HELP_TEXT(input)" :key="i" class="mt-1 first:mt-0">{{ line }}</p>
          </PopoverContent>
        </PopoverPortal>
      </PopoverRoot>
    </div>
    <p
      v-if="figuresFailed"
      role="status"
      class="bg-card shadow-card flex items-center gap-3 rounded-lg px-3.5 py-2 text-sm"
    >
      Could not read the balances.
      <Button variant="outline" size="sm" @click="() => void figures.refetch()">Try again</Button>
    </p>
    <p
      v-if="marksFailed"
      role="status"
      class="bg-card shadow-card flex items-center gap-3 rounded-lg px-3.5 py-2 text-sm"
    >
      Could not read the reconciliation status.
      <Button variant="outline" size="sm" @click="() => void marks.refetch()">Try again</Button>
    </p>
    <p
      v-if="searchFailed"
      role="status"
      class="bg-card shadow-card flex items-center gap-3 rounded-lg px-3.5 py-2 text-sm"
    >
      Could not search the accounts.
      <Button variant="outline" size="sm" @click="() => void search.refetch()">Try again</Button>
    </p>
    <div class="flex min-h-0 flex-1 flex-col gap-3 lg:flex-row">
      <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -- focusin only follows focus -->
      <div class="flex min-h-0 min-w-0 flex-1 flex-col" @focusin="dp.onTreeFocus">
        <QueryState :state="state" noun="accounts" :columns="2" table class="min-h-72 flex-1">
          <template #table>
            <DataTable
              ref="table"
              class="min-h-72 flex-1"
              label="Accounts"
              :columns="ACCOUNT_COLUMNS"
              :blocks="blocks"
              :noun="{ one: 'account', other: 'accounts' }"
              :read-key="JSON.stringify({ input, search: text ?? null, closed: showClosed })"
              :state="state"
              table-id="accounts"
              :tree="rows.tree"
              :on-open="onOpen"
              :row-menu="rowMenu"
              open-words="Show Transactions"
              :row-name="rowName"
              :keys="keys"
              keys-title="Accounts"
              loading-words="Reading your accounts…"
              menu-room
              :focus-filter="focusFilter"
            >
              <template #toolbar>
                <Button variant="link" size="sm" class="px-0" @click="rows.tree.expandAll()">Expand all</Button>
                <span aria-hidden="true" class="text-muted-foreground">·</span>
                <Button variant="link" size="sm" class="px-0" @click="rows.tree.collapseAll()">Collapse all</Button>
              </template>
              <template #empty>
                <EmptyState
                  v-if="text !== undefined && tree.hiddenClosedMatches > 0"
                  title="No open account matches."
                  :body="noOpenMatch(tree.hiddenClosedMatches)"
                  :action="tree.hiddenClosedMatches === 1 ? 'Show it' : 'Show them'"
                  @action="turnOnClosed"
                />
                <EmptyState
                  v-else-if="text !== undefined"
                  title="No accounts match."
                  body="Clear the search."
                  action="Clear"
                  @action="clearSearch"
                />
                <!-- New account joins with UI2a (A-accounts B.10) -->
                <EmptyState v-else title="No accounts yet." body="Open your first account." />
              </template>
            </DataTable>
          </template>
        </QueryState>
      </div>
      <DetailsPanel
        v-if="dp.name !== null"
        :ws="ws"
        :name="dp.name"
        :item="dp.item"
        :figure="dp.figure"
        :figures-state="dp.figuresState"
        :basis="dp.basis"
        :mark="dp.mark"
        :marks-state="dp.marksState"
        :facts="dp.facts"
        :span="dp.span"
        @close="dp.close"
        @back="dp.back"
        @show-closed="turnOnClosed"
        @show-transactions="dp.transactions"
        @show-activity="dp.activity"
        @retry-figures="() => void figures.refetch()"
        @retry-marks="() => void marks.refetch()"
      />
    </div>
  </div>
</template>
