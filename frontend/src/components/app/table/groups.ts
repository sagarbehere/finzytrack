// The DataTable's group header rows (S0249; S-U2 B.4, Part A "ChangeView" item 5; shared-layer §6: "the group header
// is a row, not a stop of its own"), pure (INV-12). A header heads each run of a group's loaded blocks: the table
// draws it as the first row of that run's first block (`DataTableBlock`), so it is measured with its block and no
// block index changes (the keys, the paging, the pinned block). A group with no loaded block has no header; a run that
// starts inside a group (a page left above) is headed again. The count is the page's, never the loaded blocks counted.
import { formatCount } from '../../../domain/format'
import type { Noun } from './copy'
import type { TableGroup } from './types'

/** A header's text: shown ("Added · 3") and read by a screen reader ("Added, 3 transactions"). */
export interface GroupHead {
  readonly text: string
  readonly spoken: string
}

/** The head of each block that starts a run of its group (null for the others), and the problems: a group id seen
 * in two runs (its header and count would show twice). */
export function groupHeads<B>(
  blocks: readonly { readonly block: B }[],
  groupOf: ((block: B) => TableGroup | null) | null,
  noun: Noun,
): { heads: (GroupHead | null)[]; problems: string[] } {
  const heads: (GroupHead | null)[] = []
  const problems: string[] = []
  if (groupOf === null) return { heads: blocks.map(() => null), problems }
  const ended = new Set<string>()
  let current: string | null = null
  blocks.forEach((b, i) => {
    const group = groupOf(b.block)
    const id = group?.id ?? null
    if (id === current || group === null) {
      if (group === null && current !== null) ended.add(current)
      current = id
      heads.push(null)
      return
    }
    if (current !== null) ended.add(current)
    if (ended.has(group.id))
      problems.push(
        `the group "${group.id}" has blocks in two runs (block ${String(i + 1)}); a group’s blocks must be together`,
      )
    current = group.id
    heads.push(headOf(group, noun))
  })
  return { heads, problems }
}

function headOf(group: TableGroup, noun: Noun): GroupHead {
  if (group.count === null) return { text: group.label, spoken: group.label }
  const count = formatCount(group.count)
  return {
    text: `${group.label} · ${count}`,
    spoken: `${group.label}, ${count} ${group.count === 1 ? noun.one : noun.other}`,
  }
}

/** `aria-rowindex` of each block's first line: the column header row is 1, then every group header and line in
 * order (a block draws at least one line). In card mode (BL-0427, S0252) there is no column header row and a block is
 * one row (its card), so the rows are numbered from 1: each group header, then each card. */
export function firstRowIndexes(
  blocks: readonly { readonly lines: readonly unknown[] }[],
  heads: readonly (GroupHead | null)[],
  cards = false,
): number[] {
  const out: number[] = []
  let next = cards ? 1 : 2
  blocks.forEach((b, i) => {
    if (heads[i] != null) next += 1
    out.push(next)
    next += cards ? 1 : Math.max(1, b.lines.length)
  })
  return out
}
