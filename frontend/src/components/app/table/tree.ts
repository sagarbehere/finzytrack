// The DataTable's tree rows, the pure half (S0312; A-accounts.md B.7 "Shared", B.10 UI0a; Part A §1 "The Accounts
// page", MR9; INV-12). A page gives its rows as a tree of nodes (an id, the row's block, the children in their order);
// the table draws the **shown** rows: every root, and the children of each expanded row, depth first. Each node,
// shown or not, has its treegrid facts (level from 1, its place among its siblings and their count, its parent, and on
// a node with children whether it is expanded).
//
// Which rows are expanded is the page's **default depth** (a row of level ≤ depth is expanded: Accounts' 1 opens the
// roots, Flow 1) with the user's **overrides** over it: the rows they opened that the default keeps closed, and the rows
// they closed that the default opens. An override that equals the default is dropped, so a row put back as it was
// leaves nothing stored. Overrides are kept by id, also for ids not in the tree now (a filter must not forget them),
// at most `MAX_CHOICES` per side, the oldest dropped first (INV-10). The stored form is `{v: 1, open, closed}`; any
// other value reads as no overrides (EP-06). Stated limit (S0312 verifier V3): the cap holds for the live overrides
// too, so Expand all on a tree with more than 1,000 parents its default keeps closed leaves the oldest of them closed
// (in a personal ledger's account tree, not expected).
import type { TableBlock } from './types'

export interface TreeNode<B> {
  /** Stable for the same row across reads (Accounts: the account's full name). Unique in the tree. */
  readonly id: string
  readonly block: B
  readonly children: readonly TreeNode<B>[]
}

/** A row's treegrid facts (`aria-level`, `aria-posinset`, `aria-setsize`, `aria-expanded`). */
export interface TreeRowFacts {
  /** 1 for a root. */
  readonly level: number
  /** Its place among its siblings, from 1. */
  readonly posInSet: number
  readonly setSize: number
  readonly parentId: string | null
  /** Whether its children are shown; null on a row with no children. */
  readonly expanded: boolean | null
}

/** The user's overrides over the default depth, each list oldest first. */
export interface TreeChoices {
  readonly open: readonly string[]
  readonly closed: readonly string[]
}

export const NO_CHOICES: TreeChoices = { open: [], closed: [] }
/** The most overrides kept on each side. */
export const MAX_CHOICES = 1000

/** The default for a row of `level`: expanded when level ≤ depth. */
export const openByDefault = (level: number, depth: number): boolean => level <= depth

export interface FlatTree<B> {
  /** The shown rows, depth first: the table's blocks (a tree row is one line, so no lines). */
  readonly blocks: readonly TableBlock<B, never>[]
  /** Every node's facts, shown or not. */
  readonly facts: ReadonlyMap<string, TreeRowFacts>
  /** A page's misuse (an id seen twice), refused by the table as a page key is. */
  readonly problems: readonly string[]
}

/** The tree's shown rows and every node's facts. `blockOf` makes a node's block (a page keeps one per node, so a
 * toggle gives the table the same objects and redraws no row that did not change, P3). Iterative, so any depth. */
export function flattenTree<B>(
  roots: readonly TreeNode<B>[],
  choices: TreeChoices,
  depth: number,
  blockOf: (node: TreeNode<B>) => TableBlock<B, never> = (node) => ({ id: node.id, block: node.block, lines: [] }),
): FlatTree<B> {
  const open = new Set(choices.open)
  const closed = new Set(choices.closed)
  const blocks: TableBlock<B, never>[] = []
  const facts = new Map<string, TreeRowFacts>()
  const problems: string[] = []
  // a stack of [node, level, place, siblings, parent id, shown]; pushed in reverse so the first child comes out first
  type Item = readonly [TreeNode<B>, number, number, number, string | null, boolean]
  const stack: Item[] = []
  const pushAll = (nodes: readonly TreeNode<B>[], level: number, parent: string | null, shown: boolean) => {
    for (let i = nodes.length - 1; i >= 0; i--) {
      const node = nodes[i]
      if (node !== undefined) stack.push([node, level, i + 1, nodes.length, parent, shown])
    }
  }
  pushAll(roots, 1, null, true)
  for (let item = stack.pop(); item !== undefined; item = stack.pop()) {
    const [node, level, posInSet, setSize, parentId, shown] = item
    if (facts.has(node.id)) {
      problems.push(`the tree has the row id "${node.id}" twice; every row needs its own id`)
      continue
    }
    const parent = node.children.length > 0
    const expanded = !parent ? null : closed.has(node.id) ? false : open.has(node.id) || openByDefault(level, depth)
    facts.set(node.id, { level, posInSet, setSize, parentId, expanded })
    if (shown) blocks.push(blockOf(node))
    if (parent) pushAll(node.children, level + 1, node.id, shown && expanded === true)
  }
  return { blocks, facts, problems }
}

const without = (list: readonly string[], id: string) => list.filter((x) => x !== id)
const newest = (list: readonly string[]) => (list.length > MAX_CHOICES ? list.slice(list.length - MAX_CHOICES) : list)

/** The overrides after the user opens (or closes) row `id`, whose default is `defaultOpen`. */
export function setExpanded(choices: TreeChoices, id: string, open: boolean, defaultOpen: boolean): TreeChoices {
  const base = { open: without(choices.open, id), closed: without(choices.closed, id) }
  if (open === defaultOpen) return base
  return open ? { ...base, open: newest([...base.open, id]) } : { ...base, closed: newest([...base.closed, id]) }
}

/** Every row with children in `facts` opened (Expand all), or closed (Collapse all); overrides of ids not in the tree
 * stay. */
function setAll(choices: TreeChoices, facts: ReadonlyMap<string, TreeRowFacts>, depth: number, open: boolean) {
  let out = choices
  for (const [id, f] of facts) if (f.expanded !== null) out = setExpanded(out, id, open, openByDefault(f.level, depth))
  return out
}
export const expandAll = (c: TreeChoices, facts: ReadonlyMap<string, TreeRowFacts>, depth: number): TreeChoices =>
  setAll(c, facts, depth, true)
export const collapseAll = (c: TreeChoices, facts: ReadonlyMap<string, TreeRowFacts>, depth: number): TreeChoices =>
  setAll(c, facts, depth, false)

/** The closest ancestor of row `id` among `shown`, or null (a root, or an id not in the tree). */
export function shownAncestor(
  id: string,
  factsOf: (id: string) => TreeRowFacts | undefined,
  shown: ReadonlySet<string>,
): string | null {
  let parent = factsOf(id)?.parentId ?? null
  while (parent !== null) {
    if (shown.has(parent)) return parent
    parent = factsOf(parent)?.parentId ?? null
  }
  return null
}

/** The rows with the same parent as row `id`, in the tree's order (S0313: `*`); none for an id not in the tree. */
export function siblingsOf(id: string, facts: ReadonlyMap<string, TreeRowFacts>): string[] {
  const own = facts.get(id)
  if (own === undefined) return []
  const out: string[] = []
  for (const [other, f] of facts) if (f.parentId === own.parentId) out.push(other)
  return out
}

/** Type-ahead (S0313): the index of the next name after `from` (wrapping round, `from` itself last) that starts with
 * `text`, case-insensitive; null when none does. `from` null searches from the first. */
export function nextMatch(names: readonly string[], from: number | null, text: string): number | null {
  const want = text.toLocaleLowerCase()
  const n = names.length
  const start = from === null ? 0 : from + 1
  for (let k = 0; k < n; k++) {
    const i = (start + k) % n
    if ((names[i] ?? '').toLocaleLowerCase().startsWith(want)) return i
  }
  return null
}

/** The stored form (version 1). */
export interface StoredChoices {
  v: 1
  open: string[]
  closed: string[]
}
export const storedChoices = (c: TreeChoices): StoredChoices => ({ v: 1, open: [...c.open], closed: [...c.closed] })

/** A stored value read back: ids only, each once (a later copy wins), an id on both sides kept as open only, the
 * newest `MAX_CHOICES` per side; anything else is no overrides. */
export function parseChoices(raw: unknown): TreeChoices {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return NO_CHOICES
  const r = raw as Record<string, unknown>
  if (r['v'] !== 1 || !Array.isArray(r['open']) || !Array.isArray(r['closed'])) return NO_CHOICES
  const ids = (list: readonly unknown[]) => {
    const out: string[] = []
    const seen = new Set<string>()
    for (let i = list.length - 1; i >= 0; i--) {
      const x = list[i]
      if (typeof x === 'string' && x !== '' && !seen.has(x)) {
        seen.add(x)
        out.push(x)
      }
    }
    return out.reverse()
  }
  const open = ids(r['open'] as unknown[])
  const opened = new Set(open)
  return { open: newest(open), closed: newest(ids(r['closed'] as unknown[]).filter((x) => !opened.has(x))) }
}
