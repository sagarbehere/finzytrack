// Roving focus (INV-33; WAI-ARIA's roving tabindex): the sidebar's pages are one Tab stop, and ↑/↓ move between
// them, wrapping at the ends; Home and End go to the first and the last.

/** The index focus moves to from `current` for `key` among `count` items, or null when the key is not a move. */
export function rovingIndex(current: number, key: string, count: number): number | null {
  switch (key) {
    case 'ArrowDown':
      return (current + 1) % count
    case 'ArrowUp':
      return (current - 1 + count) % count
    case 'Home':
      return 0
    case 'End':
      return count - 1
    default:
      return null
  }
}
