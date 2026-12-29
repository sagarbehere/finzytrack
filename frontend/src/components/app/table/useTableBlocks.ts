// The DataTable's blocks: its input contract and what it derives from them (S1049, BL-1046: split from `DataTable.vue`,
// unchanged).
// - **The read's states** (QueryState's table mode, S0233): no block is drawn while the read loads or is empty.
// - **The input contract (O3):** development and test builds freeze every block given, deeply, so a change made in place
//   anywhere throws instead of leaving a stale row on screen.
// - **Group header rows** (S0249): the header of each block that starts a run of its group (`groups.ts`).
// - **A page's misuse** (a group id in two runs, a card layout naming unknown columns, a tree combined with cell mode,
//   groups, cards or paging; the tree's own problems) is refused as a page key is: in development and tests it throws;
//   a shipped build says so in the console and draws what it was given.
// - **Element ids:** each block's `<tbody>` is `<prefix><encoded block id>`, unique when two tables share a page.
// - "Showing X of Y" (Y the read's total when known; S0310: only the blocks `counted` takes, with its noun).
import { computed, toRaw, useId, watch, type ComputedRef } from 'vue'

import { formatCount } from '../../../domain/format'
import type { QueryKind } from '../useQueryState'
import { cardProblems } from './cards'
import { groupHeads, type GroupHead } from './groups'
import type { TableProps } from './props'
import type { TreeRowFacts } from './tree'
import type { TableBlock } from './types'

export interface TableBlocks<B, L> {
  readonly kind: ComputedRef<QueryKind>
  readonly slow: ComputedRef<boolean>
  readonly updating: ComputedRef<boolean>
  /** The blocks drawn: none while the read loads or is empty (its skeleton or message is drawn instead). */
  readonly shown: ComputedRef<readonly TableBlock<B, L>[]>
  readonly indexById: ComputedRef<Map<string, number>>
  /** The loaded blocks' ids, in order. */
  readonly order: ComputedRef<string[]>
  /** The header of each block that starts a run of its group (null for the others), by block index. */
  readonly heads: ComputedRef<readonly (GroupHead | null)[]>
  /** A row's tree facts for its block (S0312); primitives, so a toggle redraws only the rows whose facts changed (P3). */
  readonly treeFacts: (id: string) => TreeRowFacts | null
  /** Block `id`'s `<tbody>` id. */
  readonly domId: (id: string) => string
  /** The prefix of every block's `<tbody>` id in this table. */
  readonly prefix: string
  /** The id of the block an event happened in, if it is one of this table's loaded blocks. */
  readonly blockOf: (target: EventTarget | null) => string | null
  /** "Showing X of Y". */
  readonly showing: ComputedRef<string>
}

/** Freezes a block's whole tree (its lines and every nested object), so a change made in place anywhere throws. */
function deepFreeze(value: unknown): void {
  if (typeof value !== 'object' || value === null) return
  const raw: object = toRaw(value)
  if (Object.isFrozen(raw)) return
  Object.freeze(raw)
  for (const child of Object.values(raw)) deepFreeze(child)
}

/** A page's misuse, refused as a page key is: in development and tests it throws; a shipped build says so in the
 * console and draws what it was given. */
function refuse(problems: readonly string[]): void {
  if (problems.length === 0) return
  const text = `DataTable: ${problems.join('; ')}`
  if (import.meta.env.DEV) throw new Error(text)
  console.error(text)
}

export function useTableBlocks<B, L>(props: TableProps<B, L>): TableBlocks<B, L> {
  const kind = computed(() => props.state?.kind.value ?? 'data')
  const slow = computed(() => props.state?.slow.value ?? false)
  const updating = computed(() => props.state?.updating.value ?? false)
  if (import.meta.env.DEV)
    watch(
      () => props.blocks,
      (blocks) => {
        for (const b of blocks) deepFreeze(b)
      },
      { immediate: true },
    )
  const shown = computed(() => (kind.value === 'data' ? props.blocks : []))
  const indexById = computed(() => new Map(props.blocks.map((b, i) => [b.id, i])))
  const order = computed(() => props.blocks.map((b) => b.id))

  const groups = computed(() => groupHeads(props.blocks, props.groupOf, props.noun))
  const heads = computed(() => groups.value.heads)
  watch(
    () => groups.value.problems,
    (problems) => {
      refuse(problems)
    },
    { immediate: true },
  )
  watch(
    () => props.cards,
    (cards) => {
      refuse(cardProblems(cards, props.columns, props.mode))
    },
    { immediate: true },
  )
  /** S0312: what a tree may not be combined with (no page needs it), and the page's own tree problems. */
  watch(
    () => {
      const tree = props.tree
      if (tree === null) return []
      const out = [...tree.problems()]
      const misuse = (what: string) => out.push(`tree rows cannot be combined with ${what}`)
      if (props.mode === 'cell') misuse('cell mode')
      if (props.groupOf !== null) misuse('groups (groupOf)')
      if (props.cards !== null) misuse('cards')
      if (props.paging !== null) misuse('paging')
      return out
    },
    (problems) => {
      refuse(problems)
    },
    { immediate: true },
  )
  const treeFacts = (id: string) => props.tree?.facts(id) ?? null

  const prefix = `${useId()}-b-`
  const domId = (id: string) => `${prefix}${encodeURIComponent(id)}`
  function blockOf(target: EventTarget | null): string | null {
    // a group header row belongs to no block: a press, a right-click or focus there does nothing (S0249)
    if (target instanceof Element && target.closest('tr.ft-group') !== null) return null
    const body = target instanceof Element ? target.closest('tbody') : null
    if (body === null || !body.id.startsWith(prefix)) return null
    const id = decodeURIComponent(body.id.slice(prefix.length))
    return indexById.value.has(id) ? id : null
  }

  const showing = computed(() => {
    const c = props.counted
    if (c === null) {
      const x = formatCount(props.blocks.length)
      return props.total === null ? `Showing ${x}` : `Showing ${x} of ${formatCount(props.total)}`
    }
    const counted = props.blocks.filter((b) => c.counts(b.block)).length
    const noun = (c.total ?? counted) === 1 ? c.noun.one : c.noun.other
    const x = formatCount(counted)
    return c.total === null ? `Showing ${x} ${noun}` : `Showing ${x} of ${formatCount(c.total)} ${noun}`
  })

  return { kind, slow, updating, shown, indexById, order, heads, treeFacts, domId, prefix, blockOf, showing }
}
