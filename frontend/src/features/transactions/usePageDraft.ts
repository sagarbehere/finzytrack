// The draft on the Transactions page (S1067, A-transactions TS19a; INV-12: the page's logic out of its component): the
// kept draft and its save (`useDraftSave`), the rows drawn with the draft on them (`rows.ts`), the grid's columns, and
// the acts (`draft/edits.ts`) by cell, key and menu:
// - a kept cell edit is one step (`onCommit`); a cell the draft holds read-only says why (`readOnly`, BL-1165);
// - ⌘⌫ Delete and ⌥K Keep on the focused transaction (R2-D32, R2-D15), ⌥A Add posting (its dialog's state), the ⋯'s
//   Delete or Keep, Add posting… and Remove posting (the focused line, never one the draft already removed: fix round
//   1, V7); Part A's words (fix round 1, V6); ⌘Z the last step, R2-D17's words with none;
// - Show changes and Show draft only (the bar's toggles); the draft rows these filters do not select, counted from
//   the server's answer (`transactions.of_targets`, R2-D8: never from the loaded pages), and Show draft only drawing
//   exactly that answer's transactions;
// - S1073 (R2-D11, BL-1164): the bar's promotion line from `changes.save_guard`'s facts (`promotion.ts`).
import { useQuery } from '@tanstack/vue-query'
import { computed, ref, shallowRef, watch, type ComputedRef, type Ref } from 'vue'

import { useApi } from '../../api/client'
import type { TransactionFilters, TransactionItem } from '../../api/schemas'
import { KEYS } from '../../components/app/keyActions'
import { chordOf, pageKey } from '../../components/app/keyGroups'
import type { CellEdit, PageKey, RowMenuItem } from '../../components/app/table/types'
import { showToast } from '../../components/app/useToasts'
import { transactionColumns, type TxnLine, type TxnRow } from './columns'
import { addHandStep, rowKey, twinKeys } from './draft/draft'
import {
  actsOfEdit,
  addLineAct,
  cellRefusal,
  currencyOf,
  deleteAct,
  keepAct,
  lastStep,
  removeLine,
  type Acts,
} from './draft/edits'
import { hiddenCount, notShownWords } from './draft/saveWords'
import { useDraftSave } from './draft/useDraftSave'
import { promotionNotice } from './promotion'
import { closedMark, draftTargets, lockedRows, rowMaker } from './rows'
import { blockId } from './view'

const OF_TARGETS = '/api/w/{ws}/ops/transactions.of_targets' as const
const SAVE_GUARD = '/api/w/{ws}/ops/changes.save_guard' as const

/** What the page's table offers the draft's menu items. */
export interface TableFocus {
  activeId(): string | null
  activeLine(): number | null
  /** The block made the active one, focused and scrolled to (false: the grid does not hold it). */
  activateBlock(id: string): Promise<boolean>
  /** S1074 fix round 6 (RT6-2): whether a cell's editor is open. */
  editing(): boolean
  /** S1078 (BL-1202): the cell that holds the grid's Tab stop, and the focus moved there. */
  activeCell(): HTMLElement | null
  focusActive(): Promise<void>
}

export function usePageDraft(
  ws: string,
  page: {
    readonly root: Readonly<Ref<HTMLElement | null>>
    /** The list's filter input (`useFilters`), as the list sends it. */
    readonly filters: ComputedRef<Record<string, unknown>>
    readonly readKey: ComputedRef<string>
    /** The loaded pages' transactions. */
    readonly listed: ComputedRef<readonly TransactionItem[] | undefined>
    readonly ledgerVersion: Readonly<Ref<string | null>>
    /** `accounts.list`'s accounts: the closed mark (BL-1157). */
    readonly accounts: ComputedRef<
      readonly { readonly name: string; readonly close_date?: string | null }[] | undefined
    >
    readonly table: () => TableFocus | null
  },
) {
  const api = useApi()
  const showChanges = ref(false)
  const draftOnly = ref(false)
  const hidden = shallowRef(0)
  const draftSave = useDraftSave(ws, {
    root: page.root,
    hidden,
    showChanges,
    draftOnly,
    undoLast: () => {
      undoLast()
    },
    // S1074 fix rounds 4 and 5: the bar's "Show it" makes a refused save's transaction the active row, by its exact
    // reference (two rows may share a date and payee); false for one the grid does not hold. Fix round 6: nothing
    // while a cell's editor stays open (RT6-2: the grid's active row would move under it, and the editor's Enter
    // would then move on from the refused row; the press already gave the focus back to the editor, at its reason);
    // why the grid does not hold the row, read from the rows drawn and the server's answer for these filters
    reveal: {
      show: (target) => {
        const table = page.table()
        if (table === null) return Promise.resolve(false)
        if (table.editing()) return Promise.resolve(null)
        return table.activateBlock(rowKey(target))
      },
      hidden: (target) => (held.value.has(rowKey(target)) ? null : notShownWords(target, ofTargets.data.value?.items)),
    },
    // S1078 (BL-1202, INV-33): the bar gone from under the focus: the grid's active cell
    home: {
      cell: () => page.table()?.activeCell() ?? null,
      focus: () => page.table()?.focusActive() ?? Promise.resolve(),
    },
  })
  const draft = computed(() => draftSave.state.value.draft)

  // R2-D8: the draft's rows, and whether these filters select each, as the server states it
  const targets = computed(() => draftTargets(draft.value))
  const ofTargets = useQuery(
    computed(() => ({
      queryKey: [
        'transactions.of_targets',
        ws,
        page.readKey.value,
        JSON.stringify(targets.value),
        page.ledgerVersion.value,
      ],
      queryFn: async () =>
        (
          await api.post(
            OF_TARGETS,
            { path: { ws } },
            // the list's own filter input (`useFilters`, its limits the totals'), as the list sends it
            { targets: [...targets.value], filters: page.filters.value as TransactionFilters },
          )
        ).data,
      enabled: targets.value.length > 0,
      meta: { errors: 'state' as const },
    })),
  )
  watch(
    () => (targets.value.length === 0 ? 0 : hiddenCount(ofTargets.data.value?.items ?? [])),
    (n) => (hidden.value = n),
    { immediate: true },
  )
  watch(
    () => targets.value.length,
    (n) => {
      if (n === 0) draftOnly.value = false
    },
  )

  // S1073 (R2-D11, BL-1164): the save guard's facts, read once per workspace (they change only with a new build or a
  // test-copy mark); the bar's line from them and the draft's steps (`promotion.ts`)
  const guard = useQuery({
    queryKey: ['changes.save_guard', ws],
    queryFn: async () => (await api.get(SAVE_GUARD, { path: { ws } })).data,
    staleTime: Infinity,
    meta: { errors: 'state' as const },
  })
  const notice = computed(() => promotionNotice(guard.data.value, draft.value.steps))

  const items = computed(() =>
    draftOnly.value ? (ofTargets.data.value?.items ?? []).map((i) => i.transaction) : (page.listed.value ?? []),
  )
  const twins = computed(() => twinKeys(items.value))
  const loaded = computed(() => new Set((page.listed.value ?? []).map(blockId)))
  const locked = computed(() => lockedRows(draft.value, draftSave.state.value.sent))
  const makeRows = rowMaker()
  const blocks = computed(() =>
    makeRows(items.value, {
      draft: draft.value,
      locked: locked.value,
      showChanges: showChanges.value,
      ambiguous: (k) => twins.value.has(k),
    }),
  )
  /** The rows the grid holds (S1074 fix round 6: a refused save's "Show it" finds the row among them). */
  const held = computed(() => new Set(blocks.value.map((b) => b.id)))
  const closedBy = computed(
    () =>
      new Map<string, string>(
        (page.accounts.value ?? []).flatMap((a) => (a.close_date == null ? [] : [[a.name, a.close_date] as const])),
      ),
  )
  const columns = transactionColumns({
    ws,
    keep: (row) => {
      make(row, keepAct(row))
    },
    closed: (name) => closedMark(closedBy.value.get(name)),
  })

  /** The acts' steps made in the kept draft, in order; a refusal is said and stops the rest. */
  function make(row: TxnRow, acts: Acts): boolean {
    if (!acts.ok) {
      showToast({ tone: 'info', title: acts.why })
      return false
    }
    for (const a of acts.acts) {
      const why = draftSave.make((d, id) =>
        addHandStep(d, {
          id,
          label: a.label,
          blocks: [row.item],
          action: a.action,
          onScreen: (k) => loaded.value.has(k),
          ambiguous: (k) => twins.value.has(k),
        }),
      )
      if (why !== null) {
        showToast({ tone: 'info', title: why })
        return false
      }
    }
    return true
  }
  const entryOf = (row: TxnRow) => blocks.value.find((b) => b.block === row)

  function onCommit(edit: CellEdit): void {
    const entry = blocks.value.find((b) => b.id === edit.blockId)
    if (entry !== undefined) make(entry.block, actsOfEdit(entry.block, entry.lines, edit))
  }
  const readOnly = (row: TxnRow, line: TxnLine | undefined, column: string) => cellRefusal(row, line, column)

  /** ⌘Z with no cell open (J-D4, R2-D17). */
  function undoLast(): void {
    const last = lastStep(draft.value)
    if ('why' in last) {
      showToast({ tone: 'info', title: last.why })
      return
    }
    const before = draft.value.steps.length
    draftSave.undoStep(last.id)
    if (draft.value.steps.length < before) showToast({ tone: 'info', title: `Undone: ${last.label}` })
  }

  // ⌥A, the ⋯ menu: Add posting
  const addLine = shallowRef<{ row: TxnRow; currency: string | null } | null>(null)
  const addOpen = ref(false)
  const addRefused = ref<string | null>(null)
  function openAddLine(row: TxnRow): void {
    const refused = cellRefusal(row, undefined, 'payee')
    if (refused !== null) {
      showToast({ tone: 'info', title: refused })
      return
    }
    addLine.value = { row, currency: currencyOf(entryOf(row)?.lines ?? []) }
    addRefused.value = null
    addOpen.value = true
  }
  function onAddLine(line: { account: string; units: string; commodity: string }): void {
    const at = addLine.value
    if (at === null) return
    const acts = addLineAct(at.row, line)
    if (!acts.ok) {
      addRefused.value = acts.why
      return
    }
    if (make(at.row, acts)) addOpen.value = false
  }
  /** The ⋯'s Remove posting on the focused line. */
  function removeLineAt(row: TxnRow, index: number): void {
    const entry = entryOf(row)
    if (entry === undefined) return
    const r = removeLine(draft.value, row, entry.lines, index)
    if (r.kind === 'refused') showToast({ tone: 'info', title: r.why })
    else if (r.kind === 'undo') draftSave.undoStep(r.stepId)
    else make(row, { ok: true, acts: [r.act] })
  }

  /** The row's ⋯ items of the draft: Delete or Keep, Add posting…, and Remove posting on the focused line (its
   * account under it), not on a line the draft removed (Show changes draws it, struck). */
  function menuItems(row: TxnRow): RowMenuItem[] {
    const entry = entryOf(row)
    const table = page.table()
    const at = entry !== undefined && table?.activeId() === entry.id ? table.activeLine() : null
    const line = at === null ? undefined : entry?.lines[at]
    return [
      row.view.kind === 'deleted'
        ? { label: 'Keep', keys: chordOf(KEYS.transactions.keep), run: () => void make(row, keepAct(row)) }
        : { label: 'Delete', keys: chordOf(KEYS.transactions.delete), run: () => void make(row, deleteAct(row)) },
      {
        label: 'Add posting…',
        keys: chordOf(KEYS.transactions.add_line),
        run: () => {
          openAddLine(row)
        },
      },
      ...(line === undefined || at === null || line.removed
        ? []
        : [
            {
              label: 'Remove posting',
              note: line.account,
              run: () => {
                removeLineAt(row, at)
              },
            },
          ]),
    ]
  }

  /** The page's keys of the draft (the focused transaction). */
  const keys: readonly PageKey<TxnRow>[] = [
    pageKey(KEYS.transactions.delete, ({ block }: { block: TxnRow | null }) => {
      if (block !== null) make(block, deleteAct(block))
    }),
    pageKey(KEYS.transactions.keep, ({ block }: { block: TxnRow | null }) => {
      if (block !== null) make(block, keepAct(block))
    }),
    pageKey(KEYS.transactions.add_line, ({ block }: { block: TxnRow | null }) => {
      if (block !== null) openAddLine(block)
    }),
  ]

  return {
    draftSave,
    notice,
    showChanges,
    draftOnly,
    items,
    blocks,
    columns,
    onCommit,
    readOnly,
    menuItems,
    keys,
    addLine,
    addOpen,
    addRefused,
    onAddLine,
  }
}
