// Roving focus (INV-33; WAI-ARIA's roving tabindex; BL-1048, G2 broad review R-59: the one copy): a list of items
// is one Tab stop, and ↑/↓ move between them, wrapping at the ends; Home and End go to the first and the last. The
// sidebar, the workspace menu, the blocked choices and the filter bar's two menus use it.

/** The index focus moves to from `current` for `key` among `count` items, or null when the key is not a move. In a
 * field the user types in (`inField`), Home and End are the field's own (its caret), never a move. */
export function rovingIndex(current: number, key: string, count: number, inField = false): number | null {
  if (count <= 0) return null
  switch (key) {
    case 'ArrowDown':
      return (current + 1) % count
    case 'ArrowUp':
      return (current - 1 + count) % count
    case 'Home':
      return inField ? null : 0
    case 'End':
      return inField ? null : count - 1
    default:
      return null
  }
}
