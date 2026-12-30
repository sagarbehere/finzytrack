// The Accounts page's tree, pure (S0329; A-accounts.md Part A §1 "The Accounts page", B.7 `tree.ts`; INV-12).
// - **The tree** comes from `accounts.list` as the server answers it: each account under the `parent` it names, the
//   roots in the order `accounts.balances` gives them (the kinds' order, ADR-0024; the window never lists root names),
//   children in the list's name order. The window never takes a name apart (EP-23; B.5's must-not-pass "a parent built
//   by the window"): a row shows the `segment` the server names. A row whose parent the list does not hold (two
//   generations met) is drawn as a root rather than lost.
// - **Closed accounts** (a `close` at any date: closed now, as `accounts.balances` counts them) are hidden unless
//   shown; a parent no `open` names is drawn only while something under it is (MR2-6: "a parent whose children are all
//   closed hides with them"). An open account is never hidden: Beancount lets an account stay open under a closed one
//   (a `close` leaves the children open unless the close_tree plugin runs), so a closed account with something open
//   under it stays drawn, marked closed, and no money sits on no row (S0329 fix round 1, V1). A declared open account
//   is drawn whatever its children are.
// - **The search** (the server's `text`, `accounts.list`): a match is drawn with its ancestors and everything under it;
//   matches hidden as closed are counted, so the page can say "No open account matches. 1 closed account does".
// - **The "incl." words** (MR3-1, MR4-6, MR4-25; conventions §3): on a row on screen, what its figure holds that the
//   rows on screen do not show: its own postings ("5.00 EUR on Bank itself": `own_units`); the own postings of each
//   row a collapse hides whose nearest row on screen it is (board 1: "Collapse Assets and its row says the same", that
//   is "5.00 EUR on Bank itself, 12.40 EUR in 1 closed account"); and, while closed accounts are hidden, the money of
//   each hidden closed account whose nearest row on screen it is (MR4-25). No figure is added up here (B.5's
//   must-not-pass "a balance summed in the window"): a row's share of closed money is the server's `in_closed` sum
//   when its share is every closed account below it, the one account's own figure when it is one account, and
//   otherwise the count alone ("money in 2 closed accounts"); hidden rows' own postings are one account's served
//   `own_units`, or for several the count alone ("money posted directly on 2 parent accounts"); the list names each
//   with its amount. A sum of zero is said as accounts still holding money, never "0.00 EUR in 2 closed accounts"
//   (S0324 finance red team F4).
// - **The Balance cell's words** (Finance meaning 1-5, 14; UX-D29, MR2-3, MR3-23; parity S.7, 2.10): up to two
//   commodities, the ledger's operating currencies first in its order, then by code; each amount with its code, at the
//   commodity's display precision (padded, never rounded); its pending part "incl. −45.00 EUR pending"; then "+3 more".
//   Amounts as stored, no colour, no meaning from a kind's sign (MR14).
import type { AccountBalance, AccountItem } from '../../api/schemas'
import type { TreeNode } from '../../components/app/table/tree'
import type { CivilDate } from '../../domain/brands'
import { formatAmount, groupingFor } from '../../domain/format'
import { signOf, type Money } from '../../domain/money'

/** How many commodities the Balance cell shows before "+N more" (parity 2.10). */
const SHOWN_COMMODITIES = 2

/** One commodity's words in the Balance cell. */
export interface FigureWords {
  readonly commodity: string
  /** "6,835.00 EUR". */
  readonly text: string
  /** "6,835.00": the amount alone, for the breakdown's Balance column beside its Commodity column (S0337). */
  readonly units: string
  /** The amount as served (the breakdown's Balance sort, S0337). */
  readonly value: Money
  /** "incl. −45.00 EUR pending", or null with nothing pending. */
  readonly pending: string | null
}

/** The Balance cell of one account, before the "incl." words (which depend on what is drawn). */
export interface BalanceWords {
  readonly shown: readonly FigureWords[]
  /** "+3 more", or null. */
  readonly more: string | null
  /** Every commodity, in order, as plain text (the copy and the row's accessible name). */
  readonly all: readonly FigureWords[]
}

/** One row of the tree: what its cells draw. */
export interface AccountRow {
  readonly name: string
  readonly segment: string
  readonly kind: string | null
  readonly root: boolean
  readonly declared: boolean
  readonly openDate: CivilDate | null
  readonly closeDate: CivilDate | null
  readonly currencies: readonly string[] | null
  readonly lastLine: CivilDate | null
  /** The account's own `document` entries (null: the balances are not read). */
  readonly documents: number | null
  /** The figure's basis: a balance at the as-of day, or a total over the period (null: not read). */
  readonly basis: 'balance' | 'period' | null
  /** Null: the balances are not read (yet, or they failed). */
  readonly balance: BalanceWords | null
}

/** What a page's reads give the tree. */
export interface TreeInput {
  readonly accounts: readonly AccountItem[]
  /** `accounts.balances`' items by name, or null while not read. */
  readonly balances: ReadonlyMap<string, AccountBalance> | null
  /** The roots in the server's order (`accounts.balances`' `roots`); empty: the list's order. */
  readonly rootOrder: readonly string[]
  readonly precision: ReadonlyMap<string, number>
  readonly operating: readonly string[]
  readonly showClosed: boolean
  /** The names the search found, or null with no search. */
  readonly matches: ReadonlySet<string> | null
}

export interface AccountTree {
  readonly roots: readonly TreeNode<AccountRow>[]
  /** Accounts with a `close` (the toggle's count). */
  readonly closedCount: number
  /** Matches hidden because they are closed (0 with no search or with closed accounts shown). */
  readonly hiddenClosedMatches: number
  /** Every name the tree holds, on screen or hidden by a collapse (the closed rule and the search applied). */
  readonly inTree: ReadonlySet<string>
  /** The parent of each listed name (null: a root, or a parent the list does not hold). */
  readonly parentOf: ReadonlyMap<string, string | null>
}

const isClosed = (a: AccountItem): boolean => a.close_date !== null

/** The tree the page draws (see the module's comment). */
export function buildTree(input: TreeInput): AccountTree {
  const byName = new Map(input.accounts.map((a) => [a.name as string, a]))
  const parentOf = new Map<string, string | null>()
  const children = new Map<string | null, AccountItem[]>()
  for (const a of input.accounts) {
    const up = a.parent !== null && byName.has(a.parent) ? (a.parent as string) : null
    parentOf.set(a.name, up)
    const list = children.get(up) ?? []
    list.push(a)
    children.set(up, list)
  }
  const matches = input.matches
  // alive: drawn as far as the closed rule goes; a parent no `open` names, or a closed one, lives while something
  // under it does (an open account under a closed one is drawn, V1)
  const alive = new Map<string, boolean>()
  const isAlive = (a: AccountItem): boolean => {
    const known = alive.get(a.name)
    if (known !== undefined) return known
    const itself = a.declared && (input.showClosed || !isClosed(a))
    const out = itself || (children.get(a.name) ?? []).some(isAlive)
    alive.set(a.name, out)
    return out
  }
  const matchedAbove = (name: string): boolean => {
    for (let up = parentOf.get(name) ?? null; up !== null; up = parentOf.get(up) ?? null)
      if (matches?.has(up) === true) return true
    return false
  }
  const memo = new Map<string, boolean>()
  const drawn = (a: AccountItem): boolean => {
    const known = memo.get(a.name)
    if (known !== undefined) return known
    let out = isAlive(a)
    if (out && matches !== null)
      out = matches.has(a.name) || matchedAbove(a.name) || (children.get(a.name) ?? []).some(drawn)
    memo.set(a.name, out)
    return out
  }
  const inTree = new Set<string>()
  const node = (a: AccountItem): TreeNode<AccountRow> => {
    inTree.add(a.name)
    return { id: a.name, block: rowOf(a, input), children: (children.get(a.name) ?? []).filter(drawn).map(node) }
  }
  const rank = new Map(input.rootOrder.map((n, i) => [n, i]))
  const roots = (children.get(null) ?? [])
    .filter(drawn)
    .map((a, i) => ({ a, i }))
    .sort((x, y) => (rank.get(x.a.name) ?? rank.size + x.i) - (rank.get(y.a.name) ?? rank.size + y.i))
    .map(({ a }) => node(a))
  const hiddenClosedMatches =
    matches === null || input.showClosed
      ? 0
      : input.accounts.filter((a) => matches.has(a.name) && a.declared && isClosed(a) && !isAlive(a)).length
  return {
    roots,
    closedCount: input.accounts.filter((a) => a.declared && isClosed(a)).length,
    hiddenClosedMatches,
    inTree,
    parentOf,
  }
}

function rowOf(a: AccountItem, input: TreeInput): AccountRow {
  const figure = input.balances?.get(a.name) ?? null
  return {
    name: a.name,
    segment: a.segment,
    kind: a.account_kind,
    root: a.parent === null,
    declared: a.declared,
    openDate: a.open_date,
    closeDate: a.close_date,
    currencies: a.currencies,
    lastLine: a.last_line,
    documents: figure?.document_count ?? null,
    basis: figure?.basis ?? null,
    balance: input.balances === null ? null : balanceWords(figure, input.precision, input.operating),
  }
}

/** An amount at the commodity's display precision with no code ("1,234.50"; INR in lakh). */
export function bareAmount(units: Money, commodity: string, precision: ReadonlyMap<string, number>): string {
  const digits = precision.get(commodity) ?? 0
  return formatAmount(units, groupingFor(commodity), { minDecimals: digits })
}

/** An amount with its code at the commodity's display precision ("1,234.50 EUR"; INR in lakh). */
export function amountText(units: Money, commodity: string, precision: ReadonlyMap<string, number>): string {
  return `${bareAmount(units, commodity, precision)} ${commodity}`
}

/** The commodities in the cell's order: the operating currencies in the ledger's order, then the rest by code. */
export function commodityOrder(commodities: readonly string[], operating: readonly string[]): string[] {
  const rank = (c: string) => {
    const i = operating.indexOf(c)
    return i === -1 ? operating.length : i
  }
  return [...commodities].sort((a, b) => rank(a) - rank(b) || (a < b ? -1 : a > b ? 1 : 0))
}

/** The Balance cell's words for an account's figure (none: an account with no posting in scope). */
export function balanceWords(
  figure: AccountBalance | null,
  precision: ReadonlyMap<string, number>,
  operating: readonly string[],
): BalanceWords {
  const rows = figure?.commodities ?? []
  const order = commodityOrder(
    rows.map((c) => c.commodity),
    operating,
  )
  const all = order.map((code): FigureWords => {
    const c = rows.find((r) => r.commodity === code)
    if (c === undefined) throw new Error('unreachable: a commodity of the order is the figure’s')
    const pending =
      signOf(c.pending_units) === 0 ? null : `incl. ${amountText(c.pending_units, code, precision)} pending`
    return {
      commodity: code,
      text: amountText(c.units, code, precision),
      units: bareAmount(c.units, code, precision),
      value: c.units,
      pending,
    }
  })
  const rest = all.length - SHOWN_COMMODITIES
  return { shown: all.slice(0, SHOWN_COMMODITIES), more: rest > 0 ? `+${String(rest)} more` : null, all }
}

// --- The "incl." words ------------------------------------------------------------------------------------------

/** One line of the "incl." list (board 1, "Bank's "incl. …", opened by a tap"). */
interface InclLine {
  /** "Posted on Bank itself", or the closed account's full name. */
  readonly label: string
  /** "closed 2025-06-30", or null for the own postings. */
  readonly closed: string | null
  /** "12.40 EUR", several joined with " and ". */
  readonly amount: string
}

/** What a drawn row's figure holds that its drawn rows do not show. */
export interface InclNote {
  /** "incl. 5.00 EUR on Bank itself, 12.40 EUR in 1 closed account". */
  readonly words: string
  readonly lines: readonly InclLine[]
  /** The note names hidden closed accounts (the list offers "Show closed accounts"). */
  readonly closed: boolean
}

/** What the notes are made from. */
export interface NotesInput {
  /** The rows on screen, in order (a collapse hides the rows under it). */
  readonly shown: readonly string[]
  /** Every name the tree holds (`buildTree`'s `inTree`): a name in it but not shown is hidden by a collapse. */
  readonly inTree: ReadonlySet<string>
  /** `accounts.balances`' items by name (every listed account). */
  readonly figures: ReadonlyMap<string, AccountBalance>
  /** From `buildTree`. */
  readonly parentOf: ReadonlyMap<string, string | null>
  readonly segmentOf: (name: string) => string
  /** Closed accounts are rows (their money is on them), not hidden. */
  readonly showClosed: boolean
  readonly precision: ReadonlyMap<string, number>
  readonly operating: readonly string[]
}

/** The notes of the rows on screen (see the module's comment). */
export function inclNotes(input: NotesInput): Map<string, InclNote> {
  const { figures, parentOf, precision, operating } = input
  const shown = new Set(input.shown)
  const host = (name: string) => nearestDrawn(name, shown, parentOf)
  const add = <T>(into: Map<string, T[]>, at: string | null, value: T) => {
    if (at !== null) into.set(at, [...(into.get(at) ?? []), value])
  }
  // every closed account holding money, with its own figure and date: the roots' lists cover every one (a closed
  // account is never a root: Beancount refuses `open` on a root). One the tree holds (shown, or a closed parent of an
  // open account that a collapse hides) is no hidden closed money: its own part is said as a row's own postings.
  const closedShare = new Map<string, ClosedItem[]>()
  if (!input.showClosed) {
    const seen = new Set<string>()
    for (const [name, f] of figures) {
      if (parentOf.get(name) !== null) continue
      for (const item of f.in_closed?.items ?? []) {
        if (seen.has(item.account) || input.inTree.has(item.account)) continue
        seen.add(item.account)
        add(closedShare, host(item.account), item)
      }
    }
  }
  // the own postings of each row a collapse hides, on its nearest row on screen
  const hiddenOwn = new Map<string, { name: string; own: OwnUnits }[]>()
  for (const [name, f] of figures) {
    if (shown.has(name) || !input.inTree.has(name)) continue
    const own = ownOf(f)
    if (own.length > 0) add(hiddenOwn, host(name), { name, own })
  }
  const out = new Map<string, InclNote>()
  for (const name of input.shown) {
    const f = figures.get(name)
    if (f === undefined) continue
    const parts: string[] = []
    const lines: InclLine[] = []
    const own = ownOf(f)
    if (own.length > 0) {
      const amount = unitsText(own, precision, operating)
      parts.push(`${amount} on ${input.segmentOf(name)} itself`)
      lines.push({ label: `Posted on ${input.segmentOf(name)} itself`, closed: null, amount })
    }
    const below = hiddenOwn.get(name) ?? []
    const one = below.length === 1 ? below[0] : undefined
    if (one !== undefined)
      parts.push(`${unitsText(one.own, precision, operating)} on ${input.segmentOf(one.name)} itself`)
    else if (below.length > 1) parts.push(`money posted directly on ${String(below.length)} parent accounts`)
    for (const b of below)
      lines.push({ label: `Posted on ${b.name} itself`, closed: null, amount: unitsText(b.own, precision, operating) })
    const items = closedShare.get(name) ?? []
    if (items.length > 0) {
      parts.push(closedWords(items, f, precision, operating))
      for (const item of items)
        lines.push({
          label: item.account,
          closed: `closed ${item.close_date}`,
          amount: unitsText(item.units, precision, operating),
        })
    }
    if (parts.length > 0) out.set(name, { words: `incl. ${parts.join(', ')}`, lines, closed: items.length > 0 })
  }
  return out
}

/** Amounts by commodity: an account's own postings, or a closed account's money. */
export type OwnUnits = readonly { readonly commodity: string; readonly units: Money }[]

/** An account's own postings in each commodity where they are not zero (none on an account with no sub-accounts). */
export function ownOf(f: AccountBalance): OwnUnits {
  return f.commodities.flatMap((c) =>
    c.own_units === null || signOf(c.own_units) === 0 ? [] : [{ commodity: c.commodity, units: c.own_units }],
  )
}

export type ClosedItem = NonNullable<AccountBalance['in_closed']>['items'][number]
type Units = ClosedItem['units']

function nearestDrawn(
  name: string,
  shown: ReadonlySet<string>,
  parentOf: ReadonlyMap<string, string | null>,
): string | null {
  for (let up = parentOf.get(name) ?? null; up !== null; up = parentOf.get(up) ?? null) if (shown.has(up)) return up
  return null
}

export function unitsText(
  units: OwnUnits,
  precision: ReadonlyMap<string, number>,
  operating: readonly string[],
): string {
  return commodityOrder(
    units.map((u) => u.commodity),
    operating,
  )
    .map((code) => {
      const u = units.find((x) => x.commodity === code)
      return u === undefined ? '' : amountText(u.units, code, precision)
    })
    .join(' and ')
}

const accountsWord = (n: number) => (n === 1 ? '1 closed account' : `${String(n)} closed accounts`)

/** The closed part of a row's words: the server's sum when the row's share is every closed account below it, one
 * account's own figure, else the count alone; a sum that is all zero is said as accounts still holding money. */
export function closedWords(
  items: readonly ClosedItem[],
  figure: AccountBalance,
  precision: ReadonlyMap<string, number>,
  operating: readonly string[],
): string {
  const below = figure.in_closed?.items ?? []
  const whole = below.length === items.length && items.every((i) => below.some((b) => b.account === i.account))
  const one = items.length === 1 ? items[0] : undefined
  const units: Units | null = whole ? (figure.in_closed?.units ?? null) : one !== undefined ? one.units : null
  if (units === null) return `money in ${accountsWord(items.length)}`
  const nonZero = units.filter((u) => signOf(u.units) !== 0)
  if (nonZero.length === 0) return `${accountsWord(items.length)} still holding money`
  return `${unitsText(nonZero, precision, operating)} in ${accountsWord(items.length)}`
}
