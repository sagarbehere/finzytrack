// [L9-15] The DataTable's group header rows, pure (S0249; S-U2 B.4, Part A "ChangeView" item 5; shared-layer §6:
// "the group header is a row, not a stop of its own"): a head at the start of each run of a group's loaded blocks,
// with the page's count ("Added · 3", read as "Added, 3 transactions"); none for a block with no group or a group with
// no loaded block; the rows numbered with the headers counted; a group id seen in two runs is refused.
import { describe, expect, it } from 'vitest'

import { firstRowIndexes, groupHeads } from '../../../../src/components/app/table/groups'
import type { TableGroup } from '../../../../src/components/app/table/types'

const NOUN = { one: 'transaction', other: 'transactions' }
interface Row {
  g: string | null
  lines: number
}
const ADDED: TableGroup = { id: 'added', label: 'Added', count: 3 }
const CHANGED: TableGroup = { id: 'changed', label: 'Changed', count: 1410 }
const REMOVED: TableGroup = { id: 'removed', label: 'Removed', count: 1 }
const BY_ID: Record<string, TableGroup> = { added: ADDED, changed: CHANGED, removed: REMOVED }
const groupOf = (r: Row): TableGroup | null => (r.g === null ? null : (BY_ID[r.g] ?? null))
const blocks = (rows: readonly Row[]) =>
  rows.map((r) => ({ block: r, lines: Array.from({ length: r.lines }, (_, i) => i) }))

describe('groupHeads', () => {
  it('heads the first block of each run with the page’s count, shown and spoken', () => {
    const rows = blocks([
      { g: 'added', lines: 2 },
      { g: 'added', lines: 1 },
      { g: 'changed', lines: 2 },
      { g: 'removed', lines: 1 },
    ])
    const { heads, problems } = groupHeads(rows, groupOf, NOUN)
    expect(problems).toEqual([])
    expect(heads).toEqual([
      { text: 'Added · 3', spoken: 'Added, 3 transactions' },
      null,
      // the page's count (the whole read), grouped as every count (ADR-0023), never the loaded rows counted
      { text: 'Changed · 1,410', spoken: 'Changed, 1,410 transactions' },
      { text: 'Removed · 1', spoken: 'Removed, 1 transaction' },
    ])
  })

  it('a null count shows the label alone', () => {
    const { heads } = groupHeads(blocks([{ g: 'x', lines: 1 }]), () => ({ id: 'x', label: 'Later', count: null }), NOUN)
    expect(heads).toEqual([{ text: 'Later', spoken: 'Later' }])
  })

  it('no group function, or a block with no group, gives no head; a group with no loaded block has none', () => {
    expect(groupHeads(blocks([{ g: 'added', lines: 1 }]), null, NOUN).heads).toEqual([null])
    const { heads } = groupHeads(
      blocks([
        { g: null, lines: 1 },
        { g: 'removed', lines: 1 },
        { g: null, lines: 1 },
      ]),
      groupOf,
      NOUN,
    )
    expect(heads).toEqual([null, { text: 'Removed · 1', spoken: 'Removed, 1 transaction' }, null])
  })

  it('a loaded run that starts inside a group (a page left above) is headed again, with the whole count', () => {
    const { heads } = groupHeads(
      blocks([
        { g: 'changed', lines: 1 },
        { g: 'changed', lines: 1 },
      ]),
      groupOf,
      NOUN,
    )
    expect(heads[0]).toEqual({ text: 'Changed · 1,410', spoken: 'Changed, 1,410 transactions' })
    expect(heads[1]).toBeNull()
  })

  it('must not pass: a group id in two runs is a problem (its header would show twice, its count wrong twice)', () => {
    const { problems } = groupHeads(
      blocks([
        { g: 'added', lines: 1 },
        { g: 'changed', lines: 1 },
        { g: 'added', lines: 1 },
      ]),
      groupOf,
      NOUN,
    )
    expect(problems).toEqual(['the group "added" has blocks in two runs (block 3); a group’s blocks must be together'])
  })

  it('must not pass: a block with no group ends a run, so A, none, A is a group in two runs (verifier F3)', () => {
    const { heads, problems } = groupHeads(
      blocks([
        { g: 'added', lines: 1 },
        { g: null, lines: 1 },
        { g: 'added', lines: 1 },
      ]),
      groupOf,
      NOUN,
    )
    expect(problems).toEqual(['the group "added" has blocks in two runs (block 3); a group’s blocks must be together'])
    expect(heads.map((h) => h?.text ?? null)).toEqual(['Added · 3', null, 'Added · 3'])
  })
})

describe('firstRowIndexes', () => {
  it('numbers each block’s first line after the header row and every group header before it', () => {
    const rows = blocks([
      { g: 'added', lines: 2 },
      { g: 'added', lines: 1 },
      { g: 'changed', lines: 3 },
      { g: 'changed', lines: 1 },
    ])
    const { heads } = groupHeads(rows, groupOf, NOUN)
    // header row 1; "Added" row 2; block 0 rows 3-4; block 1 row 5; "Changed" row 6; block 2 rows 7-9; block 3 row 10
    expect(firstRowIndexes(rows, heads)).toEqual([3, 5, 7, 10])
  })

  it('with no groups, as before: the header row is 1, then the lines in order (a block draws at least one)', () => {
    const rows = blocks([
      { g: null, lines: 2 },
      { g: null, lines: 0 },
      { g: null, lines: 1 },
    ])
    expect(firstRowIndexes(rows, [null, null, null])).toEqual([2, 4, 5])
  })

  // BL-0427 (S0249 verifier F1; S0252): card mode draws no column header row and one row per block, so a card is
  // numbered by its block, from 1. Must not pass: the fifth card read as "row 11" (lines counted, header row counted).
  it('[BL-0427] in card mode, one row per block from 1, a group header counted where it is drawn', () => {
    const rows = blocks([
      { g: null, lines: 2 },
      { g: null, lines: 3 },
      { g: null, lines: 1 },
      { g: null, lines: 2 },
      { g: null, lines: 2 },
    ])
    expect(firstRowIndexes(rows, [null, null, null, null, null], true)).toEqual([1, 2, 3, 4, 5])
    const grouped = blocks([
      { g: 'added', lines: 2 },
      { g: 'added', lines: 1 },
      { g: 'changed', lines: 3 },
    ])
    // "Added" row 1, cards 2 and 3, "Changed" row 4, card 5
    expect(firstRowIndexes(grouped, groupHeads(grouped, groupOf, NOUN).heads, true)).toEqual([2, 3, 5])
  })
})
