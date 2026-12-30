// The Accounts page's details panel state (S2007, A-accounts UI1c; Part A §1 "The details panel", board 2): which
// account it shows (null: closed), following the focused row after the filters' pause, and what it is given from the
// page's reads (the figure, the facts its words need, Show Transactions' filters for its count, `words.ts` `drillOf`).
// - ⌥O or the ⋯ menu's Details opens it on the row; ⌥O again or its × closes it, focus back to the row.
// - It follows the row keyboard focus or a press moves to (a `focusin` in the tree, the row named by its Account
//   cell's `data-account`), after `SETTLE_MS`, only while it is open.
// - Esc in it gives focus back to its row; it stays open. Focus never falls to the page's body (S2007 fix round 1, V4):
//   when its row is no longer drawn (a collapse, a search), focus goes to the tree's active row, else the page heading.
// - What the page's reads are doing is said, never read as "nothing" (fix round 1, V1, V2): the figures and the marks
//   each `read`, `reading` or `failed`; the count is read only once the figure says which scope it counts (V3).
import { computed, nextTick, onBeforeUnmount, reactive, ref, shallowRef, watch, type ComputedRef, type Ref } from 'vue'

import type { AccountBalance, AccountItem, AccountMark } from '../../api/schemas'
import { SETTLE_MS } from '../../components/app/filters/useFilters'
import type { CivilDate } from '../../domain/brands'
import { filterInput } from '../../domain/filters'
import { TRANSACTION_FILTERS, type TxnFilters } from '../../domain/transactionFilters'
import type { DetailsFacts } from './details'
import type { AccountRow } from './tree'
import { drillOf, type BalancesInput } from './words'

interface PanelInputs {
  readonly input: ComputedRef<BalancesInput>
  readonly figures: ComputedRef<{
    readonly items: ReadonlyMap<string, AccountBalance>
    readonly precision: ReadonlyMap<string, number>
    readonly operating: readonly string[]
  } | null>
  /** The figures' and the marks' queries: their errors (a first read that failed) and the marks' data. */
  readonly reads: {
    readonly figures: { readonly error: Ref<unknown>; readonly isPlaceholderData: Ref<boolean> }
    readonly marks: {
      readonly data: Ref<ReadonlyMap<string, AccountMark> | undefined>
      readonly error: Ref<unknown>
      readonly isPlaceholderData: Ref<boolean>
    }
  }
  readonly accounts: { readonly data: Ref<readonly AccountItem[] | undefined> }
  readonly tree: ComputedRef<{ readonly inTree: ReadonlySet<string> }>
  readonly showClosed: ComputedRef<boolean>
  readonly today: ComputedRef<CivilDate>
  /** Focus the account's row; false when it is not drawn. */
  focusRow(name: string): Promise<boolean> | undefined
  /** Focus the tree's active row, else the page's heading. */
  focusTree(): void
  onOpen(r: Pick<AccountRow, 'name' | 'basis'>): void
  showActivity(r: Pick<AccountRow, 'name'>): void
}

export function useDetailsPanel(p: PanelInputs) {
  /** The account the panel shows, or null while it is closed. */
  const panel: Ref<string | null> = ref(null)
  function openPanel(name: string): void {
    panel.value = name
  }
  async function toRow(name: string): Promise<void> {
    await nextTick()
    if ((await p.focusRow(name)) !== true) p.focusTree()
  }
  function closePanel(): void {
    const name = panel.value
    panel.value = null
    if (name !== null) void toRow(name)
  }
  /** Esc in the panel: focus back to the row it shows (it stays open). */
  function backToRow(): void {
    if (panel.value !== null) void toRow(panel.value)
  }

  let follow: ReturnType<typeof setTimeout> | null = null
  function onTreeFocus(e: FocusEvent): void {
    if (panel.value === null || !(e.target instanceof Element)) return
    const name = e.target.closest('tbody')?.querySelector('[data-account]')?.getAttribute('data-account') ?? null
    if (name === null) return
    if (follow !== null) clearTimeout(follow)
    follow = setTimeout(() => {
      follow = null
      if (panel.value !== null) panel.value = name
    }, SETTLE_MS)
  }
  onBeforeUnmount(() => {
    if (follow !== null) clearTimeout(follow)
  })

  const accountByName = computed(
    () => new Map((p.accounts.data.value ?? []).map((a): [string, AccountItem] => [a.name, a])),
  )
  const detailsFacts = computed((): DetailsFacts => ({
    accounts: accountByName.value,
    precision: p.figures.value?.precision ?? new Map<string, number>(),
    operating: p.figures.value?.operating ?? [],
    asOf: p.input.value.as_of,
    periodFrom: p.input.value.period_from,
    today: p.today.value,
    showClosed: p.showClosed.value,
    inTree: p.tree.value.inTree,
  }))
  type ReadState = 'read' | 'reading' | 'failed'
  // an answer kept while a newer period reads (Vue Query's placeholder) is the older period's: it is "reading", never
  // worded under the new period's heading; a failed read is "failed" even with an older answer kept (round 2, V8)
  const stateOf = (q: { readonly error: Ref<unknown>; readonly isPlaceholderData: Ref<boolean> }, has: boolean) =>
    q.error.value != null ? 'failed' : has && !q.isPlaceholderData.value ? 'read' : 'reading'
  const figuresState = computed((): ReadState => stateOf(p.reads.figures, p.figures.value !== null))
  const marksState = computed((): ReadState => stateOf(p.reads.marks, p.reads.marks.data.value !== undefined))
  const mark = computed(() =>
    panel.value === null || marksState.value !== 'read' ? undefined : p.reads.marks.data.value?.get(panel.value),
  )
  // an account's basis never changes with the period: any earlier answer says it, kept here per account while a newer
  // read is under way or has failed (round 2, V9; the window never compares a kind's name, EP-23); never read: null
  const rawFigure = computed(() => (panel.value === null ? null : (p.figures.value?.items.get(panel.value) ?? null)))
  const bases = shallowRef(new Map<string, 'balance' | 'period'>())
  watch(
    () => p.figures.value,
    (f) => {
      if (f !== null) bases.value = new Map([...bases.value, ...[...f.items].map(([n, x]) => [n, x.basis] as const)])
    },
    { immediate: true },
  )
  const basis = computed(() =>
    panel.value === null ? null : (rawFigure.value?.basis ?? bases.value.get(panel.value) ?? null),
  )
  const panelFigure = computed(() => (figuresState.value === 'read' ? rawFigure.value : null))
  /** Show Transactions' filters for the panel's account, as the operation's input, and their dates (S2007 I1). */
  const panelSpan = computed(() => {
    const name = panel.value
    // the count's scope is the figure's (a balance's rows, or a period's): unread, it is not counted (V3)
    if (name === null || figuresState.value !== 'read') return null
    const link = drillOf({ name, basis: panelFigure.value?.basis ?? null }, p.input.value)
    const period = link.filters.period
    const range = period !== undefined && 'range' in period ? period.range : null
    return {
      input: filterInput(TRANSACTION_FILTERS, link.filters as TxnFilters, { today: p.today.value }),
      from: range?.from ?? null,
      to: p.input.value.as_of,
    }
  })
  function panelTransactions(): void {
    if (panel.value !== null) p.onOpen({ name: panel.value, basis: basis.value })
  }
  function panelActivity(): void {
    if (panel.value !== null) p.showActivity({ name: panel.value })
  }
  /** ⌥O: close the panel when it is open, else open it on the row. */
  function toggle(name: string | null): void {
    if (panel.value !== null) panel.value = null
    else if (name !== null) openPanel(name)
  }
  const item = computed(() => (panel.value === null ? undefined : accountByName.value.get(panel.value)))
  // one reactive object: the page's template reads its fields unwrapped
  return reactive({
    name: panel,
    open: openPanel,
    toggle,
    close: closePanel,
    back: backToRow,
    onTreeFocus,
    item,
    facts: detailsFacts,
    figure: panelFigure,
    figuresState,
    marksState,
    basis,
    mark,
    span: panelSpan,
    transactions: panelTransactions,
    activity: panelActivity,
  })
}
