// The draft on the Transactions page (S1067, A-transactions TS19a; INV-12: the page's logic out of its component): the
// kept draft and its save (`useDraftSave`), the rows drawn with the draft on them (`rows.ts`), the grid's columns, and
// the acts (`draft/edits.ts`) by cell, key and menu:
// - a kept cell edit is one step (`onCommit`); a cell the draft holds read-only says why (`readOnly`, BL-1165);
// - ⌘⌫ Delete and ⌥K Keep on the focused transaction (R2-D32, R2-D15), ⌥A Add posting (its dialog's state), the ⋯'s
//   Delete or Keep, Add posting… and Remove posting (the focused line, never one the draft already removed: fix round
//   1, V7); Part A's words (fix round 1, V6); ⌘Z the last step, R2-D17's words with none;
// - Show changes and Show draft only (the bar's toggles); the draft rows these filters do not select, counted from
//   the server's answer (`transactions.of_targets`, R2-D8: never from the loaded pages), and Show draft only drawing
//   exactly that answer's transactions.
import { useQuery } from '@tanstack/vue-query'
import { computed, ref, shallowRef, watch, type ComputedRef, type Ref } from 'vue'

import { useApi } from '../../api/client'
import type { TransactionFilters, TransactionItem } from '../../api/schemas'
import { KEYS } from '../../components/app/keyActions'
import { chordOf, pageKey } from '../../components/app/keyGroups'
import type { PostingChange } from '../../components/app/editors/postingForm'
import type { CellEdit, PageKey, RowMenuItem } from '../../components/app/table/types'
import { showToast } from '../../components/app/useToasts'
import { transactionColumns, type TxnLine, type TxnRow } from './columns'
import { addHandStep, twinKeys } from './draft/draft'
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
import { checkInputs } from './draft/encode'
import { hiddenCount } from './draft/saveWords'
import { useDraftSave } from './draft/useDraftSave'
import { closedMark, draftTargets, lockedRows, rowMaker } from './rows'
import { blockId } from './view'

const OF_TARGETS = '/api/w/{ws}/ops/transactions.of_targets' as const
const CHECK = '/api/w/{ws}/ops/transactions.check_steps' as const

/** What the page's table offers the draft's menu items. */
interface TableFocus {
  activeId(): string | null
  activeLine(): number | null
  /** Whether a cell's editor is open (S1074 fix round 1). */
  editing(): boolean
}

/** The page's table as the page reads it (`DataTable`'s exposed handle; moved here by S1074 fix round 1, the page's
 * script at its cap). */
export interface PageTable extends TableFocus {
  activeCell(): HTMLElement | null
  activateBlock(id: string): Promise<boolean>
  selectAll(): void
  clearSelection(): void
  copy(): Promise<void>
  keepLoaded(loaded: readonly string[]): void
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
    settleEdit: () => settleEdit(),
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
    checkPosting,
  })

  /** The posting editor's kept change, asked of the server (S1074, BL-1178; the owner's OQ-1 "C"): its refusal's words,
   * or null to keep. The window's own refusals of the act (a row being saved, a plugin's line) are said when the edit
   * is kept, so they are not asked; an answer that is not a refusal (the row changed elsewhere, the engine busy, no
   * answer) keeps the edit, and the save checks it again. */
  /** The posting editor's check in flight, settled once the editor took its answer (kept the step, or stayed open). */
  let pendingKeep: Promise<void> | null = null
  async function checkPosting(row: TxnRow, line: number, change: PostingChange): Promise<string | null> {
    const asked = askCheck(row, line, change)
    // the editor takes the answer in the promise's next turn (keeping the step, or staying open with the words): the
    // pending keep settles one task later, so a save waiting on it sees the step made or the editor still open
    const settled = asked.then(
      () =>
        new Promise<void>((done) => {
          setTimeout(done, 0)
        }),
    )
    pendingKeep = settled
    void settled.then(() => {
      if (pendingKeep === settled) pendingKeep = null
    })
    return asked
  }
  /** R2-T8 (S1074 fix round 1, RT1-1): a save or a review waits for the posting editor's check in flight; it goes on
   * only when the editor then closed (its edit kept as a step, or cancelled), never past an editor the server's
   * refusal keeps open. With no check in flight it goes on at once (the other editors keep at once, on the press). */
  async function settleEdit(): Promise<boolean> {
    const pending = pendingKeep
    if (pending === null) return true
    await pending
    return page.table()?.editing() !== true
  }
  async function askCheck(row: TxnRow, line: number, change: PostingChange): Promise<string | null> {
    const entry = entryOf(row)
    if (entry === undefined) return null
    const acts = actsOfEdit(row, entry.lines, {
      blockId: entry.id,
      line,
      columnId: 'amount',
      value: '',
      posting: change,
    })
    if (!acts.ok) return null
    const steps = checkInputs(draft.value, row.item, row.view, acts.acts)
    if (steps === null) return null
    try {
      return (await api.post(CHECK, { path: { ws } }, { steps })).data.refused?.message ?? null
    } catch {
      return null // not checked: the save checks it
    }
  }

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
