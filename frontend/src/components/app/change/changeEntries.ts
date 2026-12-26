// A change's transactions as DataTable blocks (S0263, S-U2 U2-6; Part A "ChangeView" item 5; B.4 `ChangeEntries.ts`;
// boards 2, 4, 6), pure (INV-12): one block per transaction, one line per posting, in groups **Added**, **Changed**,
// **Removed** (only groups with entries), each group's entries in the server's order. The groups are together because
// the table refuses a group in two runs (S0249); no other order is made and the table offers no sort (B.5: "ChangeView
// sorts within its groups or offers no sort").
// - **A changed field** holds its earlier value (`old`, BL-0401: only the fields `old.changed` names): the cell draws
//   the old value struck through before the new one, and a screen reader hears "was 45.00, now 105.00".
// - **Changed postings** are paired by their place: line i shows the posting now at i, and the one that was at i
//   struck through where its text differs; a posting that is gone is a struck line of its own. Amounts are compared as
//   the server wrote them (text), never as numbers (EP-23): a reformatted amount reads as changed (stated).
// - **A removed transaction** is struck through whole.
// - Tags, links and a flag other than `*` are drawn under the narration (`meta`).
import type { Money } from '../../../domain/money'
import type { TableBlock, TableGroup } from '../table/types'
import type { OldField, ShownEntry, ShownPosting } from './types'

export type EntryGroup = 'added' | 'changed' | 'removed'

/** A cell's value now, and its earlier value when the change changed it (`old` null: unchanged). */
export interface Shown<T> {
  readonly now: T
  readonly old: { readonly value: T } | null
}

export interface EntryRow {
  /** Its place in the table, from 1 ("#"). */
  readonly n: number
  readonly group: EntryGroup
  readonly date: Shown<string>
  readonly payee: Shown<string>
  readonly narration: Shown<string>
  /** The flag (when not `*`), the tags (`#tag`) and the links (`^link`), as now. */
  readonly meta: Shown<string>
  /** The whole transaction is struck through. */
  readonly removed: boolean
}

export interface PostingLine {
  readonly account: Shown<string>
  readonly amount: Shown<Money | null>
  readonly commodity: Shown<string>
  /** A posting the change took away: the line is struck through whole. */
  readonly gone: boolean
}

export type EntryBlock = TableBlock<EntryRow, PostingLine>

const ORDER: readonly EntryGroup[] = ['added', 'changed', 'removed']
const LABEL: Readonly<Record<EntryGroup, string>> = { added: 'Added', changed: 'Changed', removed: 'Removed' }
/** A change that was not saved (S1027, the UX red team's UX-3): what it would have done, never "Added". */
const WOULD: Readonly<Record<EntryGroup, string>> = {
  added: 'Would add',
  changed: 'Would change',
  removed: 'Would remove',
}
/** A change whose save cannot be told (S1027 verifier round 1, F-2): the pills' "If saved:" on its groups too. */
const IF_SAVED: Readonly<Record<EntryGroup, string>> = {
  added: 'If saved, adds',
  changed: 'If saved, changes',
  removed: 'If saved, removes',
}

const same = <T>(now: T): Shown<T> => ({ now, old: null })
const shown = <T>(now: T, was: T, changed: boolean): Shown<T> =>
  changed && was !== now ? { now, old: { value: was } } : same(now)

function metaText(flag: string, tags: readonly string[], links: readonly string[]): string {
  return [flag === '*' ? '' : flag, ...tags.map((t) => `#${t}`), ...links.map((l) => `^${l}`)]
    .filter((s) => s !== '')
    .join(' ')
}

function postingLines(e: ShownEntry): PostingLine[] {
  const old = e.old
  const before = old !== null && old.changed.includes('postings') ? old.postings : null
  if (before === null)
    return e.postings.map((p) => ({
      account: same(p.account),
      amount: same(p.amount),
      commodity: same(p.commodity ?? ''),
      gone: false,
    }))
  const lines: PostingLine[] = []
  for (let i = 0; i < Math.max(e.postings.length, before.length); i++) {
    const p: ShownPosting | undefined = e.postings[i]
    const q: ShownPosting | undefined = before[i]
    if (p === undefined) {
      if (q !== undefined)
        lines.push({ account: same(q.account), amount: same(q.amount), commodity: same(q.commodity ?? ''), gone: true })
      continue
    }
    lines.push({
      account: shown(p.account, q?.account ?? '', q !== undefined),
      amount: shown(p.amount, q?.amount ?? null, q !== undefined),
      commodity: shown(p.commodity ?? '', q?.commodity ?? '', q !== undefined),
      gone: false,
    })
  }
  return lines
}

function rowOf(e: ShownEntry, n: number): EntryRow {
  const old = e.old
  const changed = (f: OldField) => old !== null && old.changed.includes(f)
  const metaChanged = changed('flag') || changed('tags') || changed('links')
  const nowMeta = metaText(e.flag, e.tags, e.links)
  const wasMeta =
    old === null
      ? nowMeta
      : metaText(
          changed('flag') ? (old.flag ?? '*') : e.flag,
          changed('tags') ? (old.tags ?? []) : e.tags,
          changed('links') ? (old.links ?? []) : e.links,
        )
  return {
    n,
    group: e.change,
    date: shown(e.date, old?.date ?? '', changed('date')),
    payee: shown(e.payee ?? '', old?.payee ?? '', changed('payee')),
    narration: shown(e.narration, old?.narration ?? '', changed('narration')),
    meta: shown(nowMeta, wasMeta, metaChanged),
    removed: e.change === 'removed',
  }
}

/** The blocks of `entries`: grouped Added, Changed, Removed, each in the server's order, numbered from 1. */
export function entryBlocks(entries: readonly ShownEntry[]): EntryBlock[] {
  const out: EntryBlock[] = []
  for (const group of ORDER)
    entries.forEach((e, i) => {
      if (e.change !== group) return
      out.push({ id: `e${String(i)}`, block: rowOf(e, out.length + 1), lines: postingLines(e) })
    })
  return out
}

/** How many entries each group holds. */
export function groupCounts(entries: readonly ShownEntry[]): Readonly<Record<EntryGroup, number>> {
  const counts = { added: 0, changed: 0, removed: 0 }
  for (const e of entries) counts[e.change] += 1
  return counts
}

/** The table's group for a block ("Added · 3"): the counts of the whole change; for a change that was not saved, what
 * it would have done ("Would add · 3"; S1027, UX-3), and for one whose save cannot be told, "If saved, adds · 3"
 * (verifier round 1, F-2). */
export function groupOfRow(
  counts: Readonly<Record<EntryGroup, number>>,
  outcome: 'done' | 'not-saved' | 'unknown' = 'done',
): (row: EntryRow) => TableGroup {
  const words = outcome === 'not-saved' ? WOULD : outcome === 'unknown' ? IF_SAVED : LABEL
  return (row) => ({ id: row.group, label: words[row.group], count: counts[row.group] })
}

/** The currency of every posting of `entries` when there is exactly one (the table then names it in its header and
 * its cells carry no code; conventions §3, MR2-3; S1027, UX-17), else null. An old posting counts too. */
export function soleCommodity(entries: readonly ShownEntry[]): string | null {
  const seen = new Set<string>()
  for (const e of entries)
    for (const p of [...e.postings, ...(e.old?.postings ?? [])]) if (p.commodity !== null) seen.add(p.commodity)
  return seen.size === 1 ? ([...seen][0] ?? null) : null
}
