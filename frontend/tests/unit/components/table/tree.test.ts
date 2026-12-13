// [CAP-ACCT-TREE] The DataTable's tree rows, the pure half (S0312; A-accounts.md B.7 "Shared", B.10 UI0a; Part A §1
// "The Accounts page", MR9; Flow 1 "the roots expanded one level"): the shown rows of a tree in depth-first order with
// their treegrid facts, the page's default depth and the user's overrides over it, Expand all and Collapse all, the
// stored form, and the nearest shown ancestor (where focus goes when a row's ancestor closes).
import { describe, expect, it } from 'vitest'

import {
  collapseAll,
  expandAll,
  flattenTree,
  MAX_CHOICES,
  nextMatch,
  NO_CHOICES,
  parseChoices,
  setExpanded,
  shownAncestor,
  siblingsOf,
  storedChoices,
  type TreeChoices,
  type TreeNode,
} from '../../../../src/components/app/table/tree'

/** A node named by its id (invented accounts; INV-23). */
const n = (id: string, ...children: TreeNode<string>[]): TreeNode<string> => ({ id, block: id, children })

// Assets > Bank > (Checking, Savings), Assets > Cash; Expenses > Food > Groceries; Income (a root with no child)
const TREE = [
  n('Assets', n('Assets:Bank', n('Assets:Bank:Checking'), n('Assets:Bank:Savings')), n('Assets:Cash')),
  n('Expenses', n('Expenses:Food', n('Expenses:Food:Groceries'))),
  n('Income'),
]
const shown = (choices: TreeChoices, depth = 1) => flattenTree(TREE, choices, depth).blocks.map((b) => b.id)

describe('[CAP-ACCT-TREE] the shown rows', () => {
  it('shows every root and the children of each expanded row, depth first; depth 1 expands the roots', () => {
    expect(shown(NO_CHOICES)).toEqual(['Assets', 'Assets:Bank', 'Assets:Cash', 'Expenses', 'Expenses:Food', 'Income'])
  })

  it('depth 0 shows the roots only; depth 2 the roots and their children expanded', () => {
    expect(shown(NO_CHOICES, 0)).toEqual(['Assets', 'Expenses', 'Income'])
    expect(shown(NO_CHOICES, 2)).toEqual([
      'Assets',
      'Assets:Bank',
      'Assets:Bank:Checking',
      'Assets:Bank:Savings',
      'Assets:Cash',
      'Expenses',
      'Expenses:Food',
      'Expenses:Food:Groceries',
      'Income',
    ])
  })

  it('gives each row its level (from 1), its place among its siblings and their count, and its parent', () => {
    const { facts } = flattenTree(TREE, NO_CHOICES, 1)
    expect(facts.get('Assets')).toEqual({ level: 1, posInSet: 1, setSize: 3, parentId: null, expanded: true })
    expect(facts.get('Income')).toEqual({ level: 1, posInSet: 3, setSize: 3, parentId: null, expanded: null })
    expect(facts.get('Assets:Cash')).toEqual({
      level: 2,
      posInSet: 2,
      setSize: 2,
      parentId: 'Assets',
      expanded: null,
    })
    // a row that is not shown still has its facts (a collapsed branch keeps its ancestors known)
    expect(facts.get('Assets:Bank:Savings')).toEqual({
      level: 3,
      posInSet: 2,
      setSize: 2,
      parentId: 'Assets:Bank',
      expanded: null,
    })
    expect(facts.get('Assets:Bank')?.expanded).toBe(false)
  })

  it('a block is the node’s id and block, with no lines (a tree row is one line)', () => {
    const [first] = flattenTree(TREE, NO_CHOICES, 1).blocks
    expect(first).toEqual({ id: 'Assets', block: 'Assets', lines: [] })
  })

  it('reuses the block the page’s maker gives for a node (a toggle redraws no row that did not change, P3)', () => {
    const made = new Map<TreeNode<string>, { id: string; block: string; lines: readonly never[] }>()
    const make = (node: TreeNode<string>) => {
      const b = made.get(node) ?? { id: node.id, block: node.block, lines: [] }
      made.set(node, b)
      return b
    }
    const a = flattenTree(TREE, NO_CHOICES, 1, make).blocks
    const b = flattenTree(TREE, setExpanded(NO_CHOICES, 'Assets:Bank', true, false), 1, make).blocks
    expect(b[0]).toBe(a[0])
    expect(b.find((x) => x.id === 'Assets:Cash')).toBe(a.find((x) => x.id === 'Assets:Cash'))
  })

  it('refuses an id seen twice (focus and expansion follow ids), naming it', () => {
    const { problems } = flattenTree([n('A', n('A:B')), n('A:B')], NO_CHOICES, 1)
    expect(problems).toEqual(['the tree has the row id "A:B" twice; every row needs its own id'])
  })

  it('walks a deep tree without recursion limits (a 20,000-level chain)', () => {
    let node = n('x0')
    for (let i = 1; i < 20_000; i++) node = n(`x${String(i)}`, node)
    const { blocks, facts } = flattenTree([node], NO_CHOICES, 100_000)
    expect(blocks).toHaveLength(20_000)
    expect(facts.get('x0')?.level).toBe(20_000)
  })
})

describe('[CAP-ACCT-TREE] the user’s overrides over the default depth', () => {
  it('opening a row the default keeps closed shows its children; closing it again forgets the override', () => {
    const opened = setExpanded(NO_CHOICES, 'Assets:Bank', true, false)
    expect(opened).toEqual({ open: ['Assets:Bank'], closed: [] })
    expect(shown(opened)).toContain('Assets:Bank:Checking')
    expect(setExpanded(opened, 'Assets:Bank', false, false)).toEqual(NO_CHOICES)
  })

  it('closing a row the default opens records it closed; its whole branch is hidden', () => {
    const closed = setExpanded(NO_CHOICES, 'Assets', false, true)
    expect(closed).toEqual({ open: [], closed: ['Assets'] })
    expect(shown(closed)).toEqual(['Assets', 'Expenses', 'Expenses:Food', 'Income'])
  })

  it('a row opened under a closed parent stays opened for when the parent opens again', () => {
    const c = setExpanded(setExpanded(NO_CHOICES, 'Assets:Bank', true, false), 'Assets', false, true)
    expect(shown(c)).not.toContain('Assets:Bank:Checking')
    expect(shown(setExpanded(c, 'Assets', true, true))).toContain('Assets:Bank:Checking')
  })

  it('the newest override moves to the end; at most MAX_CHOICES are kept per side, the oldest dropped', () => {
    let c: TreeChoices = NO_CHOICES
    for (let i = 0; i < MAX_CHOICES + 5; i++) c = setExpanded(c, `r${String(i)}`, true, false)
    expect(c.open).toHaveLength(MAX_CHOICES)
    expect(c.open[0]).toBe('r5')
    c = setExpanded(c, 'r5', true, false)
    expect(c.open.at(-1)).toBe('r5')
  })

  it('Expand all opens every row with children; Collapse all closes them; overrides of rows not in the tree stay', () => {
    const before: TreeChoices = { open: ['Gone:Open'], closed: ['Gone:Closed'] }
    const { facts } = flattenTree(TREE, before, 1)
    const all = expandAll(before, facts, 1)
    expect(shown(all)).toEqual(flattenTree(TREE, NO_CHOICES, 99).blocks.map((b) => b.id))
    expect(all.open).toContain('Gone:Open')
    expect(all.closed).toEqual(['Gone:Closed'])
    const none = collapseAll(all, facts, 1)
    expect(shown(none)).toEqual(['Assets', 'Expenses', 'Income'])
    expect(none.open).toEqual(['Gone:Open'])
    expect(none.closed).toContain('Gone:Closed')
  })
})

describe('[CAP-ACCT-TREE] the stored form', () => {
  it('round-trips', () => {
    const c: TreeChoices = { open: ['a', 'b'], closed: ['c'] }
    expect(parseChoices(storedChoices(c))).toEqual(c)
    expect(storedChoices(c)).toEqual({ v: 1, open: ['a', 'b'], closed: ['c'] })
  })

  it('reads a missing, foreign or damaged value as no overrides, and drops what is not an id', () => {
    for (const raw of [undefined, null, 3, 'x', [], { v: 2, open: ['a'], closed: [] }, { v: 1, open: 'a' }])
      expect(parseChoices(raw)).toEqual(NO_CHOICES)
    expect(parseChoices({ v: 1, open: ['a', 7, '', 'a'], closed: [null, 'b', 'a'] })).toEqual({
      open: ['a'],
      closed: ['b'],
    })
  })

  it('keeps the newest MAX_CHOICES per side of a longer stored list', () => {
    const many = Array.from({ length: MAX_CHOICES + 3 }, (_, i) => `r${String(i)}`)
    const c = parseChoices({ v: 1, open: many, closed: [] })
    expect(c.open).toHaveLength(MAX_CHOICES)
    expect(c.open[0]).toBe('r3')
  })
})

describe('[CAP-ACCT-TREE] the nearest shown ancestor', () => {
  it('is the closest ancestor among the shown rows, or null', () => {
    const { facts: map } = flattenTree(TREE, NO_CHOICES, 1)
    const facts = (id: string) => map.get(id)
    const shownIds = new Set(['Assets', 'Expenses'])
    expect(shownAncestor('Assets:Bank:Checking', facts, shownIds)).toBe('Assets')
    expect(shownAncestor('Assets:Bank:Checking', facts, new Set(['Assets', 'Assets:Bank']))).toBe('Assets:Bank')
    expect(shownAncestor('Income', facts, shownIds)).toBeNull()
    expect(shownAncestor('Not:There', facts, shownIds)).toBeNull()
  })
})

describe('[CAP-ACCT-KEYBOARD] type-ahead and siblings (S0313)', () => {
  const names = ['Assets', 'Bank', 'Cash', 'Liabilities', 'Card', 'Expenses', 'Food']
  it('finds the next shown row after the active one whose name starts with the text, case-insensitive', () => {
    expect(nextMatch(names, 0, 'c')).toBe(2)
    expect(nextMatch(names, 2, 'c')).toBe(4)
    expect(nextMatch(names, 1, 'C')).toBe(2)
  })
  it('wraps round, includes the active row last, and finds nothing for no match', () => {
    expect(nextMatch(names, 4, 'c')).toBe(2)
    expect(nextMatch(names, 5, 'e')).toBe(5)
    expect(nextMatch(names, 3, 'z')).toBeNull()
    expect(nextMatch(names, null, 'a')).toBe(0)
  })
  it('the siblings of a row are the rows with its parent (the roots for a root)', () => {
    const { facts } = flattenTree(TREE, NO_CHOICES, 1)
    expect(siblingsOf('Assets:Bank', facts)).toEqual(['Assets:Bank', 'Assets:Cash'])
    expect(siblingsOf('Income', facts)).toEqual(['Assets', 'Expenses', 'Income'])
  })
})
