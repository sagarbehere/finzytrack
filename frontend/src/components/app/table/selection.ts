// The DataTable's selection (CAP-TXN-SELECT's shared half; A-transactions.md Part B, B.1.4 "Selection"), pure. By
// block: Space toggles the active block, Shift+↑/↓ (or a Shift-click on the checkbox) selects the range from the anchor
// to the block reached, on top of what was selected when the anchor was set; Esc clears. `{all, except}` stands for
// "Select all N matching" (S.7), which the page offers (lane A).
//
// A selection is bound to the read it was made in (technical review T2): it carries the read's key (the op input it
// was taken under: the filters and the sort). `rebind` against another key clears it, and says so, so a selection
// taken under one filter is never acted on under another.

export type Selection =
  | {
      readonly readKey: string
      readonly all: false
      readonly ids: ReadonlySet<string>
      /** The block a range starts from (the last one toggled), and what was selected before the range. */
      readonly anchor: string | null
      readonly base: ReadonlySet<string>
    }
  | { readonly readKey: string; readonly all: true; readonly except: ReadonlySet<string> }

const NONE: ReadonlySet<string> = new Set()

export function emptySelection(readKey: string): Selection {
  return { readKey, all: false, ids: NONE, anchor: null, base: NONE }
}

export function selectAllMatching(readKey: string): Selection {
  return { readKey, all: true, except: NONE }
}

export function isSelected(s: Selection, id: string): boolean {
  return s.all ? !s.except.has(id) : s.ids.has(id)
}

export function isEmpty(s: Selection, total: number | null): boolean {
  return s.all ? total !== null && s.except.size >= total : s.ids.size === 0
}

/** How many blocks are selected: under "all matching", the read's total less the exceptions (null when unknown). */
export function selectedCount(s: Selection, total: number | null): number | null {
  if (!s.all) return s.ids.size
  return total === null ? null : Math.max(0, total - s.except.size)
}

export function toggle(s: Selection, id: string): Selection {
  if (s.all) {
    const except = new Set(s.except)
    if (!except.delete(id)) except.add(id)
    return { ...s, except }
  }
  const ids = new Set(s.ids)
  if (!ids.delete(id)) ids.add(id)
  return { ...s, ids, anchor: id, base: ids }
}

/** Selects the range from the anchor (else from `from`, the block the move starts at) to `to`, over the loaded
 * blocks' order, on top of what was selected when the anchor was set. */
export function extend(s: Selection, order: readonly string[], from: string, to: string): Selection {
  const anchor = s.all ? from : (s.anchor ?? from)
  const a = order.indexOf(anchor)
  const b = order.indexOf(to)
  if (a < 0 || b < 0) return s
  const range = order.slice(Math.min(a, b), Math.max(a, b) + 1)
  if (s.all) {
    const except = new Set(s.except)
    for (const id of range) except.delete(id)
    return { ...s, except }
  }
  const base = s.anchor === null ? s.ids : s.base
  const ids = new Set(base)
  for (const id of range) ids.add(id)
  return { ...s, ids, anchor, base }
}

export function clear(s: Selection): Selection {
  return emptySelection(s.readKey)
}

/** The selection for the read `readKey`: unchanged for the same read; cleared for another, with `cleared` true when
 * something had been selected (the table then says "Selection cleared: the filter changed."). */
export function rebind(s: Selection, readKey: string): { selection: Selection; cleared: boolean } {
  if (s.readKey === readKey) return { selection: s, cleared: false }
  const had = s.all || s.ids.size > 0
  return { selection: emptySelection(readKey), cleared: had }
}
