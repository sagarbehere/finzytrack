// A table's column settings (S0225; A-transactions.md Part B, B.1.4 "Per-table settings in scoped storage", "Resize",
// "Column menu", "Density"; fixes S.6), pure: which columns show, in which order, how wide, and the density. Kept per
// table and per workspace as `{v: 1, order, hidden, widths, density}` (the app's storage port, `tablePort.ts`), and read
// back through `parseSettings` against the page's columns (EP-06): an unknown column id is dropped; a column the value
// does not name (one a later release added) takes its default place and visibility; a width below the column's minimum
// is raised to it, above `MAX_WIDTH` lowered to it, and one that is not a number dropped; a value that is not version 1
// reads as the defaults. Each act gives the next settings, or null when nothing changes (no write follows):
// - a column that cannot be hidden (`hideable: false`, "always" in the menu) is never hidden, and the last visible
//   column cannot be hidden (a table with no column has no Tab stop);
// - pinned columns stay first, in the page's order: a reorder moves a column one place among the unpinned ones;
// - a width is a whole number of CSS px between the column's minimum and `MAX_WIDTH`.

export type Density = 'comfortable' | 'compact'

/** What the settings read of a column (`TableColumn` has these). */
export interface SettingsColumn {
  readonly id: string
  readonly width: { readonly initial: number; readonly min: number }
  readonly pinned?: boolean
  /** False: always shown ("always" in the menu). Default true. */
  readonly hideable?: boolean
  /** Hidden until the user shows it. Default false. */
  readonly hidden?: boolean
  /** False: no grip and no width keys. Default true. */
  readonly resizable?: boolean
}

export interface TableSettings {
  /** Every column's id, pinned first. */
  readonly order: readonly string[]
  /** The hidden columns' ids, in `order`'s order. */
  readonly hidden: readonly string[]
  /** Widths the user set, by column id. */
  readonly widths: Readonly<Record<string, number>>
  readonly density: Density
}

/** The stored form (version 1). */
export interface StoredSettings {
  v: 1
  order: string[]
  hidden: string[]
  widths: Record<string, number>
  density: Density
}

/** The widest a column may be made, in CSS px. */
export const MAX_WIDTH = 2000
/** ⌥← and ⌥→ in the column menu: the sidebar edge's step (S0175). */
export const WIDTH_STEP = 16

const canHide = (c: SettingsColumn) => c.hideable !== false
const canResize = (c: SettingsColumn) => c.resizable !== false
const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

function byId(columns: readonly SettingsColumn[]): Map<string, SettingsColumn> {
  return new Map(columns.map((c) => [c.id, c]))
}

/** `order` with the pinned columns moved to the front, in the page's order. */
function pinnedFirst(order: readonly string[], columns: readonly SettingsColumn[]): string[] {
  const pinned = columns.filter((c) => c.pinned === true).map((c) => c.id)
  const set = new Set(pinned)
  return [...pinned, ...order.filter((id) => !set.has(id))]
}

/** `hidden` reduced to known columns that can be hidden, in `order`'s order; null when it hides every column. */
function cleanHidden(hidden: ReadonlySet<string>, order: readonly string[], columns: readonly SettingsColumn[]) {
  const cols = byId(columns)
  const out = order.filter((id) => {
    const c = cols.get(id)
    return c !== undefined && canHide(c) && hidden.has(id)
  })
  return out.length >= order.length ? null : out
}

export function defaultSettings(columns: readonly SettingsColumn[]): TableSettings {
  const order = pinnedFirst(
    columns.map((c) => c.id),
    columns,
  )
  const hidden = new Set(columns.filter((c) => c.hidden === true).map((c) => c.id))
  return { order, hidden: cleanHidden(hidden, order, columns) ?? [], widths: {}, density: 'comfortable' }
}

function clampWidth(px: number, column: SettingsColumn): number {
  return Math.min(MAX_WIDTH, Math.max(column.width.min, Math.round(px)))
}

/** The stored value read against the page's columns; anything it cannot use takes its default. */
export function parseSettings(raw: unknown, columns: readonly SettingsColumn[]): TableSettings {
  const defaults = defaultSettings(columns)
  if (!isRecord(raw) || raw['v'] !== 1) return defaults
  const cols = byId(columns)
  const defaultOrder = columns.map((c) => c.id)

  // order: the known ids it names, once each; every other column at its default place (after the column before it in
  // the page's order)
  let order = defaults.order
  let named: ReadonlySet<string> = new Set(defaultOrder)
  const storedOrder = raw['order']
  if (Array.isArray(storedOrder)) {
    const seen = new Set<string>()
    const out: string[] = []
    for (const id of storedOrder)
      if (typeof id === 'string' && cols.has(id) && !seen.has(id)) {
        seen.add(id)
        out.push(id)
      }
    named = new Set(out)
    defaultOrder.forEach((id, i) => {
      if (seen.has(id)) return
      let at = 0
      for (let j = i - 1; j >= 0; j--) {
        const before = out.indexOf(defaultOrder[j] ?? '')
        if (before >= 0) {
          at = before + 1
          break
        }
      }
      out.splice(at, 0, id)
      seen.add(id)
    })
    order = pinnedFirst(out, columns)
  }

  // hidden: what it hides among the columns it names; a column it does not name keeps its default visibility
  let hidden = defaults.hidden
  const storedHidden = raw['hidden']
  if (Array.isArray(storedHidden)) {
    const set = new Set<string>()
    for (const id of storedHidden) if (typeof id === 'string' && named.has(id)) set.add(id)
    for (const id of defaults.hidden) if (!named.has(id)) set.add(id)
    hidden = cleanHidden(set, order, columns) ?? cleanHidden(new Set(defaults.hidden), order, columns) ?? []
  }

  const widths: Record<string, number> = {}
  const storedWidths = raw['widths']
  if (isRecord(storedWidths))
    for (const [id, px] of Object.entries(storedWidths)) {
      const c = cols.get(id)
      if (c !== undefined && canResize(c) && typeof px === 'number' && Number.isFinite(px))
        widths[id] = clampWidth(px, c)
    }

  const density: Density = raw['density'] === 'compact' ? 'compact' : 'comfortable'
  return { order, hidden, widths, density }
}

export function storedSettings(s: TableSettings): StoredSettings {
  return { v: 1, order: [...s.order], hidden: [...s.hidden], widths: { ...s.widths }, density: s.density }
}

export function sameSettings(a: TableSettings, b: TableSettings): boolean {
  const same = (x: readonly string[], y: readonly string[]) => x.length === y.length && x.every((v, i) => v === y[i])
  const wa = Object.entries(a.widths)
  return (
    a.density === b.density &&
    same(a.order, b.order) &&
    same(a.hidden, b.hidden) &&
    wa.length === Object.keys(b.widths).length &&
    wa.every(([id, px]) => b.widths[id] === px)
  )
}

/** The column's width in CSS px: the user's, else its initial width. */
export function widthOf(s: TableSettings, column: SettingsColumn): number {
  return s.widths[column.id] ?? column.width.initial
}

/** The visible columns' ids, in order. */
export function visibleIds(s: TableSettings, columns: readonly SettingsColumn[]): string[] {
  const known = byId(columns)
  const hidden = new Set(s.hidden)
  return s.order.filter((id) => known.has(id) && !hidden.has(id))
}

/** Space in the menu: shows a hidden column or hides a shown one; null for a column that is always shown, the last
 * visible column, or an unknown id. */
export function toggleColumn(s: TableSettings, columns: readonly SettingsColumn[], id: string): TableSettings | null {
  const c = byId(columns).get(id)
  if (c === undefined || !canHide(c)) return null
  const set = new Set(s.hidden)
  if (set.has(id)) set.delete(id)
  else set.add(id)
  const hidden = cleanHidden(set, s.order, columns)
  return hidden === null ? null : { ...s, hidden }
}

/** ⌥↑ (−1) and ⌥↓ (+1) in the menu: one place among the unpinned columns; null at an end or for a pinned column. */
export function moveColumn(
  s: TableSettings,
  columns: readonly SettingsColumn[],
  id: string,
  delta: -1 | 1,
): TableSettings | null {
  const cols = byId(columns)
  const pinned = (x: string | undefined) => x === undefined || cols.get(x)?.pinned === true
  const c = cols.get(id)
  const from = s.order.indexOf(id)
  const to = from + delta
  if (c === undefined || c.pinned === true || from < 0 || to < 0 || to >= s.order.length || pinned(s.order[to]))
    return null
  const order = [...s.order]
  order[from] = order[to] ?? id
  order[to] = id
  const set = new Set(s.hidden)
  return { ...s, order, hidden: order.filter((x) => set.has(x)) }
}

/** The grip, and ⌥← ⌥→ in the menu: the column's width, a whole number between its minimum and `MAX_WIDTH`; null when
 * it is unchanged, not a number, or the column is not resizable. */
export function resizeColumn(
  s: TableSettings,
  columns: readonly SettingsColumn[],
  id: string,
  px: number,
): TableSettings | null {
  const c = byId(columns).get(id)
  if (c === undefined || !canResize(c) || !Number.isFinite(px)) return null
  const width = clampWidth(px, c)
  if (width === widthOf(s, c)) return null
  return { ...s, widths: { ...s.widths, [id]: width } }
}

export function setDensity(s: TableSettings, density: Density): TableSettings | null {
  return s.density === density ? null : { ...s, density }
}
