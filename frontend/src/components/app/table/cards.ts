// The DataTable's card layout options (S0249; S-U2 D7, EP-31, board 3), pure (INV-12): the problems a page's layout
// has. A card line names the page's columns (an unknown id would drop content silently); the card layout is a
// row-mode table's (cell mode edits cells, which a card does not draw one by one).
import type { TableCards } from './types'

export function cardProblems(
  cards: TableCards | null,
  columns: readonly { readonly id: string }[],
  mode: 'row' | 'cell',
): string[] {
  if (cards === null) return []
  const problems: string[] = []
  if (mode === 'cell') problems.push('the card layout is for row mode only')
  if (!(cards.below > 0)) problems.push('the card width must be a positive number of pixels')
  if (cards.lines.length === 0) problems.push('a card needs at least one line')
  const ids = new Set(columns.map((c) => c.id))
  for (const line of cards.lines)
    for (const id of line.columns)
      if (!ids.has(id)) problems.push(`a card line names the column "${id}", which the table does not have`)
  return problems
}
