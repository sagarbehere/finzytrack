// ⌘C in the DataTable (A-transactions.md Part B, B.1.4 "⌘C"), pure: which blocks are copied, the TSV text, and what
// the toast says. The selected blocks, else the active block; only blocks that are loaded (the rows are never read for
// a copy). A header line of the visible columns, then one line per block line with the block's own values repeated,
// so a spreadsheet gets whole rows. Each column gives its plain text (`copyText`: amounts as the plain decimal the
// server sent, `-` and no grouping, so a spreadsheet reads numbers); tabs and line breaks inside a value become spaces,
// and a text value that a spreadsheet would run as a formula is written as text (`cellText`).
//
// What the toast claims is exactly what was written (technical review T3): under "Select all N matching" only the
// loaded selected blocks are copied, and the toast says "Copied 100 of 4,213 selected transactions (only the loaded
// rows)."; it never claims the rows that were not loaded.
import { formatCount } from '../../../domain/format'
import type { TableBlock, TableColumn } from './types'
import { isSelected, selectedCount, type Selection } from './selection'

export interface Noun {
  one: string
  other: string
}

const clean = (text: string) => text.replace(/[\t\r\n]+/g, ' ')

/** A text value a spreadsheet would read as a formula (it starts with `=`, `+`, `-`, `@`, a tab or a carriage return)
 * gets a leading apostrophe, so it pastes as text (the untrusted-text stance, INV-09; orchestrator's ruling on the
 * S0223 verifier's V2). A payee such as `=HYPERLINK(…)` from an imported statement then never runs. Number columns
 * are written unchanged, so a negative amount keeps its `-`. */
const FORMULA_START = /^[=+\-@\t\r]/
function cellText(kind: 'text' | 'number', value: string): string {
  return clean(kind === 'text' && FORMULA_START.test(value) ? `'${value}` : value)
}

/** The TSV text of `blocks` under `columns` (the visible ones, in order). */
export function tsv<B, L>(columns: readonly TableColumn<B, L>[], blocks: readonly TableBlock<B, L>[]): string {
  const lines = [columns.map((c) => clean(c.header)).join('\t')]
  for (const b of blocks) {
    const count = Math.max(1, b.lines.length)
    for (let i = 0; i < count; i++) {
      const line = b.lines[i]
      lines.push(columns.map((c) => cellText(c.kind, c.copyText(b.block, line))).join('\t'))
    }
  }
  return `${lines.join('\n')}\n`
}

export interface CopyPlan<B, L> {
  blocks: readonly TableBlock<B, L>[]
  /** The toast's title once the system took the text. */
  copied: string
}

const counted = (n: number, noun: Noun) => `${formatCount(n)} ${n === 1 ? noun.one : noun.other}`

/** What ⌘C copies: the loaded selected blocks, else the active block; null when there is nothing to copy (no toast
 * then, and nothing is written). */
export function copyPlan<B, L>(
  loaded: readonly TableBlock<B, L>[],
  selection: Selection,
  activeId: string | null,
  total: number | null,
  noun: Noun,
): CopyPlan<B, L> | null {
  const selected = loaded.filter((b) => isSelected(selection, b.id))
  if (selected.length > 0) {
    // Selected blocks that are not loaded (pages the cache let go, or "all matching") are named, never claimed (T3;
    // S0233, the S0223 verifier's Q1: ids that leave the loaded rows under the same read stay selected).
    const all = selectedCount(selection, total)
    if (all !== null && all > selected.length)
      return {
        blocks: selected,
        copied: `Copied ${formatCount(selected.length)} of ${counted(all, { one: `selected ${noun.one}`, other: `selected ${noun.other}` })} (only the loaded rows).`,
      }
    return { blocks: selected, copied: `Copied ${counted(selected.length, noun)}.` }
  }
  // Something is selected, but none of it is loaded: nothing is copied and nothing is claimed (never the active block
  // instead of the selection).
  if (selection.all || selection.ids.size > 0) return null
  const active = activeId === null ? undefined : loaded.find((b) => b.id === activeId)
  return active === undefined ? null : { blocks: [active], copied: `Copied ${counted(1, noun)}.` }
}

export const COPY_REFUSED = 'The system did not allow copying.'
