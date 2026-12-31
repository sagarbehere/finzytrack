// The details panel's words, pure (S2007, A-accounts UI1c; A-accounts.md Part A §1 "The details panel" with MR11-MR13,
// MR2-7, MR2-10, MR2-13, MR3-7, MR3-9, MR4-3, MR5-1, UX-D8, UX-D14, D10; board 2; INV-02, INV-12).
// Every figure, verdict, date and count is a server's: `accounts.get` (the open and close, the checks with Beancount's
// verdict and difference, notes, documents, the recognised keys), `accounts.balances` (the figure, its cleared and
// pending parts, the own postings and the closed accounts), `reconcile.status` (the reconciliation lines, as the marker
// reads them), `metadata.vocabulary` (labels) and `transactions.list` (the count and span). Nothing is summed here.
// - **The sections** (MR11): each a heading and label-value rows; a section with nothing to show is left out unless it
//   offers an add (Balance checks on an account a statement reconciles, Notes, Documents).
// - **One currency** (MR2-3): when a section lists one commodity, its heading names it once ("(EUR)") and its figures
//   carry no code; with several, every figure carries its code.
// - **The ledger's figure on a failing check** is not shown: it would be the check's amount plus Beancount's difference,
//   a sum the window may not make (S2007 I2). "Your check says" and "To agree, your ledger needs" are served facts.
// - **Metadata** (MR13, ADR-0026): the keys the server recognises (`recognised`: the investment keys, by the spelling
//   the ledger wrote) under "Investment details" with the vocabulary's labels; every other key under "Other details"
//   as written. The window groups no key by its name (EP-23; S2007 I3): bank details and the description
//   join their own groups when the vocabulary serves them. "Held at" (`institution`) is served since S3001 and shows
//   under "Investment details" until it has its own group (BL-2005). A list value is labelled only when it equals a
//   known value exactly (S2007 I4).
import type {
  AccountBalance,
  AccountDetails,
  AccountItem,
  AccountMark,
  CommodityMark,
  Vocabulary,
} from '../../api/schemas'
import type { CivilDate } from '../../domain/brands'
import { formatCount } from '../../domain/format'
import { signOf, type Money } from '../../domain/money'
import { accountWords, needs, pastWords } from './marker'
import { amountText, bareAmount, closedWords, commodityOrder, ownOf, unitsText, type ClosedItem } from './tree'

/** A label and its value; `tone` `fails` draws the value as what fails (red words, never an amount's colour). */
interface Row {
  readonly label: string
  readonly value: string
  readonly tone?: 'fails' | 'muted'
}

export interface DetailsFacts {
  /** Every account `accounts.list` answers, by name. */
  readonly accounts: ReadonlyMap<string, AccountItem>
  readonly precision: ReadonlyMap<string, number>
  readonly operating: readonly string[]
  /** The period's end and start (the start undefined: all time). */
  readonly asOf: CivilDate
  readonly periodFrom: CivilDate | undefined
  readonly today: CivilDate
  /** "Show closed accounts" is on: closed accounts are rows, not hidden money. */
  readonly showClosed: boolean
  /** Every name the tree holds (a closed account drawn because an open one sits under it is no hidden money). */
  readonly inTree: ReadonlySet<string>
}

const plural = (n: number, one: string, many: string): string => `${formatCount(n)} ${n === 1 ? one : many}`

/** An amount at its display precision, with its code unless a heading names the one currency. */
function money(units: Money, commodity: string, facts: Pick<DetailsFacts, 'precision'>, code: boolean): string {
  return code ? amountText(units, commodity, facts.precision) : bareAmount(units, commodity, facts.precision)
}

/** " (EUR)" when there is one commodity, else nothing. */
const once = (commodities: readonly string[]): string => {
  const distinct = [...new Set(commodities)]
  return distinct.length === 1 ? ` (${distinct[0] ?? ''})` : ''
}

// --- The header ------------------------------------------------------------------------------------------------------

/** "Assets · open since 2019-01-01", "Liabilities · closed on 2024-03-01 (card cancelled)", "Assets · a parent with no
 * open line". */
export function headerLine(d: AccountDetails): string {
  const kind = d.account_kind === null ? [] : [d.account_kind]
  if (d.close !== null) {
    const reason = d.close.reason === null || d.close.reason === '' ? '' : ` (${d.close.reason})`
    return [...kind, `closed on ${d.close.date}${reason}`].join(' · ')
  }
  if (d.open !== null) return [...kind, `open since ${d.open.date}`].join(' · ')
  return [...kind, 'a parent with no open line'].join(' · ')
}

// --- Balance -------------------------------------------------------------------------------------------------------

export interface BalanceSection {
  readonly heading: string
  readonly rows: readonly Row[]
  /** MR2-7: "Includes 5.00 EUR posted to Assets:Bank itself." and the hidden closed accounts. */
  readonly includes: readonly string[]
  /** The closed accounts line is there: the section offers "Show closed accounts". */
  readonly closed: boolean
}

/** The Balance section from the account's figure (null: no posting in scope, or not read). `basis` is the account's
 * from an earlier read when this figure is not read (S2007 round 2, V9); null with neither: a neutral heading. */
export function balanceSection(
  name: string,
  f: AccountBalance | null,
  facts: DetailsFacts,
  basis: 'balance' | 'period' | null = null,
): BalanceSection {
  const known = f?.basis ?? basis
  const period = known === 'period'
  const rows = f?.commodities ?? []
  const order = commodityOrder(
    rows.map((c) => c.commodity),
    facts.operating,
  )
  const code = order.length !== 1
  const span =
    known === null
      ? 'Balance or total'
      : period
        ? facts.periodFrom === undefined
          ? `Total up to ${facts.asOf}`
          : `Total from ${facts.periodFrom} to ${facts.asOf}`
        : `Balance at the end of ${facts.asOf}`
  const label = period ? 'Total' : 'Balance'
  const out: Row[] = []
  for (const commodity of order) {
    const c = rows.find((r) => r.commodity === commodity)
    if (c === undefined) continue
    const pending = signOf(c.pending_units) !== 0
    if (!code) {
      out.push({ label, value: money(c.units, commodity, facts, false) })
      if (pending) {
        out.push({ label: 'Cleared', value: money(c.cleared_units, commodity, facts, false) })
        out.push({ label: 'Pending', value: money(c.pending_units, commodity, facts, false) })
      }
    } else {
      // D10: "6,835.00 EUR · cleared 6,880.00 EUR · pending −45.00 EUR"
      const parts = [money(c.units, commodity, facts, true)]
      if (pending)
        parts.push(
          `cleared ${money(c.cleared_units, commodity, facts, true)}`,
          `pending ${money(c.pending_units, commodity, facts, true)}`,
        )
      out.push({ label: out.length === 0 ? label : '', value: parts.join(' · ') })
    }
  }
  // read, and nothing in it (S2007 fix round 1, V1: never said of a figure not read, which the panel says itself)
  if (out.length === 0)
    out.push({
      label,
      value: f === null ? 'Nothing to show' : period ? 'Nothing in this period' : 'Nothing held',
      tone: 'muted',
    })
  const includes: string[] = []
  const own = f === null ? [] : ownOf(f)
  if (own.length > 0)
    includes.push(`Includes ${unitsText(own, facts.precision, facts.operating)} posted to ${name} itself.`)
  const hidden: readonly ClosedItem[] =
    f === null || facts.showClosed ? [] : (f.in_closed?.items ?? []).filter((i) => !facts.inTree.has(i.account))
  if (f !== null && hidden.length > 0) {
    const words = closedWords(hidden, f, facts.precision, facts.operating)
    const list =
      hidden.length === 1
        ? (hidden[0]?.account ?? '')
        : hidden.map((i) => `${i.account} (${unitsText(i.units, facts.precision, facts.operating)})`).join(', ')
    includes.push(`Includes ${words}: ${list}.`)
  }
  return { heading: `${span}${code ? '' : once(order)}`, rows: out, includes, closed: hidden.length > 0 }
}

/** What Show Transactions lists for the row (S2007 I1): its count and its first and last dates, as served. */
export interface Span {
  readonly total: number | null
  readonly first: CivilDate | null
  readonly last: CivilDate | null
}

/** "298 transactions, 2019-01-02 to 2026-11-29" (MR2-10, MR3-9); "1 transaction, on 2026-03-01"; none: "No
 * transactions up to 2026-12-11" or "… from 2026-01-01 to 2026-12-11". */
export function spanLine(s: Span, from: CivilDate | null, to: CivilDate): string {
  if (s.total === 0 || s.first === null || s.last === null)
    return from === null ? `No transactions up to ${to}` : `No transactions from ${from} to ${to}`
  const dates = s.first === s.last ? `on ${s.first}` : `${s.first} to ${s.last}`
  if (s.total === null) return `Transactions ${dates.startsWith('on') ? dates : `from ${dates}`}`
  return `${plural(s.total, 'transaction', 'transactions')}, ${dates}`
}

// --- Reconciliation --------------------------------------------------------------------------------------------------

interface ReconEntry {
  readonly state: 'fails' | 'reconciled' | 'unreconciled'
  /** "The check at the end of 2026-11-30 fails", "Reconciled through 2026-11-30", "Never reconciled"; with several
   * commodities, prefixed by the commodity ("VTI: no check"). */
  readonly title: string
  readonly rows: readonly Row[]
  /** Lines under the rows ("1 older check also fails."). */
  readonly notes: readonly string[]
  /** MR3-7: a difference shows, so the next step is offered ("Find the difference: Reconcile…"). */
  readonly difference: boolean
}

/** Where a read stands: answered, still reading, or failed (S2007 fix round 1, V1, V2). */
export type ReadState = 'read' | 'reading' | 'failed'

export interface ReconSection {
  readonly heading: string
  /** The marks not read: "Reading the reconciliation status…" or "Could not read the reconciliation status."
   * (with Try again); null once read (V2: never "Never reconciled" from marks that were not read). */
  readonly status: string | null
  readonly failed: boolean
  readonly entries: readonly ReconEntry[]
  /** A past period's "As at the end of 2026-06-30." (Finance meaning 7). */
  readonly past: readonly string[]
}

function failingEntry(account: string, c: CommodityMark, facts: DetailsFacts, code: boolean): ReconEntry {
  const rows: Row[] = []
  const notes: string[] = []
  const f = c.newest_failing
  let title: string
  if (f !== null) {
    title = `The check at the end of ${f.day_end} fails`
    rows.push({ label: 'Your check says', value: money(f.expected, c.commodity, facts, code) })
    if (signOf(f.off_by) === 0)
      notes.push('The amounts agree, but the ledger’s tolerance option is negative, so Beancount fails it.')
    else
      rows.push({
        label: 'To agree, your ledger needs',
        value: needs(f.off_by, c.commodity, facts, code),
        tone: 'fails',
      })
    if (c.reconciled_through !== null) {
      const on =
        c.through_account !== null && c.through_account !== account
          ? `, on ${accountWords(c.through_account, facts)}`
          : ''
      const pad = c.through_check?.pad ?? null
      const padWords =
        pad === null
          ? ''
          : pad.units === null
            ? `, with a pad from ${pad.source}`
            : `, with a pad of ${money(pad.units, c.commodity, facts, code)}`
      rows.push({ label: 'Last agreed', value: `at the end of ${c.reconciled_through}${on}${padWords}` })
    }
    if (c.older_failing > 0)
      notes.push(`${plural(c.older_failing, 'older check also fails', 'older checks also fail')}.`)
  } else title = 'A check fails below this account'
  if (c.failing_below > 0)
    notes.push(
      `A check ${f === null ? '' : 'also '}fails on ${plural(c.failing_below, 'account', 'accounts')} below this one: see the ledger errors.`,
    )
  return { state: 'fails', title, rows, notes, difference: f !== null && signOf(f.off_by) !== 0 }
}

function reconciledEntry(account: string, c: CommodityMark, facts: DetailsFacts, code: boolean): ReconEntry {
  if (c.reconciled_through === null || c.transactions_since === null)
    return {
      state: 'unreconciled',
      title: 'Reconciled, but the date of its check could not be read',
      rows: [],
      notes: [],
      difference: false,
    }
  const rows: Row[] = []
  const check = c.through_check
  if (check !== null)
    rows.push({ label: 'Your check says', value: `${money(check.amount, c.commodity, facts, code)} · agrees` })
  if (c.through_account !== null && c.through_account !== account)
    rows.push({ label: 'Checked on', value: accountWords(c.through_account, facts) })
  rows.push({ label: 'Since then', value: `${formatCount(c.transactions_since)} not yet checked` })
  const pending = c.pending_after_through ?? 0
  if (pending > 0) rows.push({ label: 'Pending after it', value: plural(pending, 'transaction', 'transactions') })
  const pad = check?.pad ?? null
  if (pad !== null)
    rows.push({
      label: 'Padded',
      value:
        pad.units === null ? `from ${pad.source}` : `${money(pad.units, c.commodity, facts, code)} from ${pad.source}`,
    })
  return {
    state: 'reconciled',
    title: `Reconciled through ${c.reconciled_through}`,
    rows,
    notes: [],
    difference: false,
  }
}

/** The Reconciliation section (Assets and Liabilities: `reconciled_kind`), or null where none shows. */
export function reconSection(
  account: AccountItem | undefined,
  mark: AccountMark | undefined,
  facts: DetailsFacts,
  state: ReadState = 'read',
): ReconSection | null {
  if (account === undefined || !account.reconciled_kind) return null
  const past = pastWords(facts)
  if (state !== 'read')
    return {
      heading: 'Reconciliation',
      status: state === 'failed' ? 'Could not read the reconciliation status.' : 'Reading the reconciliation status…',
      failed: state === 'failed',
      entries: [],
      past: [],
    }
  if (mark === undefined) {
    if (account.bank_ids.length === 0) return null
    return {
      heading: 'Reconciliation',
      status: null,
      failed: false,
      entries: [{ state: 'unreconciled', title: 'Never reconciled', rows: [], notes: [], difference: false }],
      past,
    }
  }
  const commodities = mark.commodities.map((c) => c.commodity)
  const code = new Set(commodities).size !== 1
  const prefixed = mark.commodities.length > 1
  const entries = mark.commodities.map((c): ReconEntry => {
    const e =
      c.state === 'fails'
        ? failingEntry(mark.account, c, facts, code)
        : c.state === 'never_checked'
          ? {
              state: 'unreconciled' as const,
              title: prefixed ? 'no check' : `No check in ${c.commodity}`,
              rows: [],
              notes: [],
              difference: false,
            }
          : reconciledEntry(mark.account, c, facts, code)
    if (!prefixed) return e
    const t = e.title
    return { ...e, title: `${c.commodity}: ${t.charAt(0).toLowerCase()}${t.slice(1)}` }
  })
  return { heading: `Reconciliation${once(commodities)}`, status: null, failed: false, entries, past }
}

// --- Balance checks --------------------------------------------------------------------------------------------------

export interface CheckLine {
  /** "End of 2026-11-30". */
  readonly day: string
  readonly amount: string
  /** "agrees", "needs +157.00", "fails". */
  readonly verdict: string
  readonly failing: boolean
  /** "padded 12.00 from Equity:Adjustments" (MR2-13, MR4-3: always with its amount when served), or null. */
  readonly pad: string | null
}

type Check = AccountDetails['checks']['items'][number]

/** The checks' heading ("Balance checks (EUR)" with one commodity) and lines, newest first as served. */
export function checkLines(
  checks: readonly Check[],
  facts: Pick<DetailsFacts, 'precision'>,
): { heading: string; lines: CheckLine[] } {
  const commodities = checks.map((c) => c.commodity)
  const code = new Set(commodities).size > 1
  const lines = checks.map((c): CheckLine => {
    const verdict = c.passes
      ? 'agrees'
      : c.off_by === null || signOf(c.off_by) === 0
        ? 'fails'
        : `needs ${needs(c.off_by, c.commodity, facts, code)}`
    const pad =
      c.pad === null
        ? null
        : c.pad.units === null
          ? `padded from ${c.pad.source}`
          : `padded ${money(c.pad.units, c.commodity, facts, code)} from ${c.pad.source}`
    return {
      day: `End of ${c.day_end}`,
      amount: money(c.amount, c.commodity, facts, code),
      verdict,
      failing: !c.passes,
      pad,
    }
  })
  return { heading: `Balance checks${code ? '' : once(commodities)}`, lines }
}

// --- Details (MR13) ----------------------------------------------------------------------------------------------------

export interface DetailsSection {
  readonly rows: readonly Row[]
  readonly investment: readonly Row[]
  readonly other: readonly Row[]
}

/** The Details section from the account's `open` (null: a parent with no open line, which has none). */
export function detailsSection(d: AccountDetails, vocabulary: Vocabulary | null): DetailsSection | null {
  const open = d.open
  if (open === null) return null
  const currencies = open.currencies === null ? 'Any currency' : open.currencies.join(', ')
  const booking =
    open.booking === null
      ? vocabulary === null
        ? 'The ledger’s default'
        : `The ledger’s default (${labelOf(vocabulary, vocabulary.default_booking)})`
      : vocabulary === null
        ? open.booking
        : labelOf(vocabulary, open.booking)
  const rows: Row[] = [
    { label: 'Allowed currencies', value: currencies },
    { label: 'Booking method', value: booking },
  ]
  const recognised = new Map(d.recognised.map((r) => [r.spelling_found as string, r]))
  const investment: Row[] = []
  const other: Row[] = []
  for (const m of open.meta) {
    const r = recognised.get(m.key)
    const field = r === undefined || vocabulary === null ? undefined : vocabulary.fields.find((f) => f.key === r.key)
    const written = m.value === null ? '(no value)' : (m.value as string)
    if (r === undefined || field === undefined) {
      other.push({ label: m.key, value: written })
      continue
    }
    let value = written
    if (field.values !== null && m.value !== null) {
      const known = field.values.find((v) => v.value === m.value)
      value = known === undefined ? `${written} (not one of Finzytrack’s values)` : known.label
    }
    if (!r.applies) value = `${value} (not used for this account)`
    investment.push({ label: field.label, value })
  }
  return { rows, investment, other }
}

function labelOf(v: Vocabulary, method: string): string {
  return v.booking.find((b) => b.method === method)?.label ?? method
}

// --- Notes and documents ---------------------------------------------------------------------------------------------

type Doc = AccountDetails['documents']['items'][number]

/** A document's file name (the part after the last folder separator, as written) and where it comes from. */
export function documentWords(doc: Doc): { name: string; source: string | null } {
  const path = doc.path as string
  const cut = Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\'))
  const name = cut < 0 ? path : path.slice(cut + 1)
  return { name, source: doc.source === 'folder' ? 'found in the documents folder' : null }
}

/** How many of a list's items show before "Show all": the newest five. */
export const SHOWN_ITEMS = 5

/** "Show all 14" (the items read so far; "Show all 100+" when the server has more pages). */
export function showAllWords(count: number, more: boolean): string {
  return `Show all ${formatCount(count)}${more ? '+' : ''}`
}
