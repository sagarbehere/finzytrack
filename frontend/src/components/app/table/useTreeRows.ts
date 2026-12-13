// A page's tree for the DataTable (S0312; A-accounts.md B.7 "Shared", B.10 UI0a): the page gives its rows as a tree
// (`tree.ts`' nodes) and its default depth; this gives the table its blocks (the shown rows, depth first) and its
// `tree` (the facts and the acts: open, close, toggle, Expand all, Collapse all). The expansion is kept per table and
// per workspace (A-accounts.md B.10 UI0a): read once at mount from the table port's store for the workspace open then
// (as the column settings are, S0225, so a late write never lands in another workspace), under the table's own name
// `<tableId>.tree` (Reset this table removes only the column key), and written on every change. Storage refused, or
// no workspace open, keeps the expansion for the visit; a stored value that does not read is the default, silently.
// One block object per node is kept (by the node object, so a refetch's new nodes make new blocks as a new read does),
// so a toggle hands the table the same objects for the rows that did not change and redraws none of them (P3).
import { computed, shallowRef, type ComputedRef } from 'vue'

import { useTablePort } from './tablePort'
import {
  collapseAll,
  expandAll,
  flattenTree,
  openByDefault,
  parseChoices,
  setExpanded,
  siblingsOf,
  storedChoices,
  type TreeChoices,
  type TreeNode,
} from './tree'
import type { TableBlock, TableTree } from './types'

export interface TreeRowsOptions<B> {
  /** The table's id (the DataTable's `tableId`): its expansion is kept under it; null keeps it for the visit. */
  readonly tableId: string | null
  /** Rows of this level or above are expanded until the user closes them (1: the roots open; 0: all closed). */
  readonly depth: number
  /** A row's name for type-ahead (S0313; Accounts: the account's last segment); without it, the row's id. */
  readonly name?: (block: B) => string
}

export interface TreeRows<B> {
  /** The shown rows: the table's `blocks`. */
  readonly blocks: ComputedRef<readonly TableBlock<B, never>[]>
  /** The table's `tree`. */
  readonly tree: TableTree
}

export function useTreeRows<B>(roots: () => readonly TreeNode<B>[], options: TreeRowsOptions<B>): TreeRows<B> {
  const { tableId, depth } = options
  const nameOf = options.name ?? null
  const port = useTablePort()
  const store = tableId === null ? null : (port.settings?.() ?? null)
  const name = `${tableId ?? ''}.tree`
  const choices = shallowRef<TreeChoices>(store === null ? parseChoices(undefined) : parseChoices(store.read(name)))

  const made = new WeakMap<TreeNode<B>, TableBlock<B, never>>()
  const blockOf = (node: TreeNode<B>): TableBlock<B, never> => {
    const kept = made.get(node)
    if (kept !== undefined) return kept
    const block: TableBlock<B, never> = { id: node.id, block: node.block, lines: [] }
    made.set(node, block)
    return block
  }
  const flat = computed(() => flattenTree(roots(), choices.value, depth, blockOf))
  /** The shown rows' names by id (type-ahead searches the shown rows). */
  const names = computed(() => new Map(flat.value.blocks.map((b) => [b.id, nameOf === null ? b.id : nameOf(b.block)])))

  function set(next: TreeChoices): void {
    if (next === choices.value) return
    choices.value = next
    store?.write(name, storedChoices(next))
  }
  function setOne(id: string, open: boolean): void {
    const f = flat.value.facts.get(id)
    if (f === undefined || f.expanded === null || f.expanded === open) return
    set(setExpanded(choices.value, id, open, openByDefault(f.level, depth)))
  }

  const tree: TableTree = {
    facts: (id) => flat.value.facts.get(id),
    problems: () => flat.value.problems,
    setExpanded: setOne,
    toggle(id) {
      const f = flat.value.facts.get(id)
      if (f?.expanded != null) setOne(id, !f.expanded)
    },
    expandAll: () => {
      set(expandAll(choices.value, flat.value.facts, depth))
    },
    collapseAll: () => {
      set(collapseAll(choices.value, flat.value.facts, depth))
    },
    expandSiblings(id) {
      let next = choices.value
      for (const s of siblingsOf(id, flat.value.facts)) {
        const f = flat.value.facts.get(s)
        if (f?.expanded === false) next = setExpanded(next, s, true, openByDefault(f.level, depth))
      }
      set(next)
    },
    name: (id) => names.value.get(id) ?? id,
  }
  return { blocks: computed(() => flat.value.blocks), tree }
}
