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

/** Adds every loaded block to the selection (⌘A, the header checkbox): under "all matching", takes them out of the
 * exceptions. What was selected elsewhere stays. */
export function selectLoaded(s: Selection, loaded: readonly string[]): Selection {
  if (s.all) {
    const except = new Set(s.except)
    for (const id of loaded) except.delete(id)
    return { ...s, except }
  }
  const ids = new Set(s.ids)
  for (const id of loaded) ids.add(id)
  return { ...s, ids, anchor: null, base: ids }
}

/** The header checkbox (v0.3 inventory 5.2): `all` when every loaded block is selected (an empty table never is),
 * `some` (a dash) when anything is selected, loaded or not, else `none`. Under "all matching", the rows not loaded
 * are selected, so it is `some` while any row is loaded; with none loaded, nothing matches. */
export function headerState(s: Selection, loaded: readonly string[]): 'all' | 'some' | 'none' {
  if (loaded.length > 0 && loaded.every((id) => isSelected(s, id))) return 'all'
  const any = s.all ? loaded.length > 0 : s.ids.size > 0
  return any ? 'some' : 'none'
}

/** A press on the header checkbox: clears the selection when every loaded block is selected, else selects them all. */
export function headerPress(s: Selection, loaded: readonly string[]): Selection {
  return headerState(s, loaded) === 'all' ? clear(s) : selectLoaded(s, loaded)
}

export function clear(s: Selection): Selection {
  return emptySelection(s.readKey)
}

/** The selection after the ledger changed and every held page was read again (S1045 verifier V1): only the blocks in
 * `loaded` stay selected, so a selected block that was deleted or rewritten (its id names its content) is let go and
 * never counted as "not on screen"; `dropped` counts them. Under "all matching", a row taken out of it that is not
 * loaded may be gone or merely past the held pages: keeping it would undercount, letting it go would select again a
 * row the person took out, so the whole selection is cleared (`dropped` 1). Stated limit: a selected block the pages
 * had let go (past their bound) is let go too, since no read says whether it still matches. */
export function keepLoaded(
  s: Selection,
  loaded: readonly string[],
  remap: ((oldId: string) => string | null) | null = null,
): { selection: Selection; dropped: number } {
  const here = new Set(loaded)
  // S1066 round 1 (RT-K): a block a save rewrote follows its new id (the page's remap, the server's pairs only)
  const follow = (id: string): string | null => {
    if (here.has(id)) return id
    const to = remap?.(id) ?? null
    return to !== null && here.has(to) ? to : null
  }
  if (s.all) {
    const except = [...s.except].map(follow)
    if (except.some((id) => id === null)) return { selection: emptySelection(s.readKey), dropped: 1 }
    const moved = except.some((id, i) => id !== [...s.except][i])
    return moved
      ? { selection: { ...s, except: new Set(except as string[]) }, dropped: 0 }
      : { selection: s, dropped: 0 }
  }
  const kept = (ids: ReadonlySet<string>) => new Set([...ids].map(follow).filter((id): id is string => id !== null))
  const ids = kept(s.ids)
  const dropped = s.ids.size - ids.size
  const moved = [...s.ids].some((id) => !here.has(id))
  if (!moved) return { selection: s, dropped }
  const anchor = s.anchor === null ? null : follow(s.anchor)
  return { selection: { ...s, ids, anchor, base: anchor === null ? ids : kept(s.base) }, dropped }
}

/** The selection for the read `readKey`: unchanged for the same read; cleared for another, with `cleared` true when
 * something had been selected (the table then says "Selection cleared: the filter changed."). */
export function rebind(s: Selection, readKey: string): { selection: Selection; cleared: boolean } {
  if (s.readKey === readKey) return { selection: s, cleared: false }
  const had = s.all || s.ids.size > 0
  return { selection: emptySelection(readKey), cleared: had }
}
