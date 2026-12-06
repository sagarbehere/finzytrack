// The Activity list's rows as DataTable blocks (S0252), pure (INV-12): each row with its time as the app shows it
// (`2026-12-02 14:32` in the computer's zone, ADR-0023) and, for an outside row, its sentence and, once opened by Enter,
// its details (board 7). A block object is kept while its row and what it shows stay the same (the table's input
// contract, O3: a changed row is a new block; an unchanged one the same object, so nothing redraws for nothing, P3).
import type { ActivityRow } from '../../api/schemas'
import { localMinute } from '../../domain/dates'
import { outsideDetails, outsideText, type Neighbour } from './rows'

export interface RowView {
  readonly row: ActivityRow
  /** The row's time as the app shows it. */
  readonly when: string
  /** An outside row's sentence and its details (null until opened); null for a change. */
  readonly outside: { readonly text: string; readonly details: readonly string[] | null } | null
}

export interface ActivityBlock {
  readonly id: string
  readonly block: RowView
  readonly lines: readonly [null]
}

export type BlockCache = WeakMap<ActivityRow, { readonly key: string; readonly block: ActivityBlock }>

/** The blocks of `rows`, reusing a cached block whose row and words did not change. */
export function activityBlocks(
  rows: readonly ActivityRow[],
  timeZone: string,
  opened: ReadonlySet<string>,
  cache: BlockCache,
): ActivityBlock[] {
  const found = new Map<string, Neighbour>()
  for (const r of rows)
    if (r.change !== null)
      found.set(r.change.change_id, { when: localMinute(r.at, timeZone) ?? r.at, summary: r.change.summary })
  const find = (id: string) => found.get(id) ?? null
  return rows.map((row) => {
    const when = localMinute(row.at, timeZone) ?? row.at
    const o = row.outside
    const outside =
      o === null ? null : { text: outsideText(o, find), details: opened.has(row.id) ? outsideDetails(o, find) : null }
    const key = JSON.stringify([when, outside])
    const held = cache.get(row)
    if (held?.key === key) return held.block
    const block: ActivityBlock = { id: row.id, block: { row, when, outside }, lines: [null] }
    cache.set(row, { key, block })
    return block
  })
}
