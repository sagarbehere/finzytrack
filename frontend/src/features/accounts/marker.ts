// The reconciliation marker, pure (S0337, A-accounts UI1b; A-accounts.md Part A §1 "The reconciliation marker" with
// MR5, MR6, MR2-1, MR2-5, MR3-4, MR5-1, UX-D8, JA-7; Finance meaning 7; B.10 row UI1b with S0328's and S0334's notes;
// board 1; INV-12).
// - **Which rows:** an account of a kind a statement reconciles (`reconciled_kind`, the server's: Assets and
//   Liabilities, MR6; the window never compares a kind's name, EP-23) that `reconcile.status` lists (it has a check) or
//   that has bank ids (Import knows it). The signal is a check or bank ids, never a name (INV-15).
// - **The state is the server's** (`AccountMark.state`; MR3-4, the subtree rule, S0334's dates): `fails` is ✕ Check
//   fails, `reconciled` ✓, `not_reconciled` ○; an account with bank ids and no check is ○ "Never reconciled". Nothing
//   of the subtree rule is worked out here (S0328 V2-3). One guard of RF-7: a commodity the server calls reconciled
//   with no date is never drawn as ✓ (the account reads ○ and the line says the date could not be read).
// - **The detail's words**, a line per commodity (with its code when there are several): "Reconciled through
//   2026-11-30 · 4 not yet checked since" (RF-7: the date and the count always together; the count is what no check has
//   confirmed, so it says "not yet checked", never "N transactions since": S0334 V3-3, RT2-5); "checked on its
//   sub-accounts" and "on <account>" when the dating check is on another account, with "(closed)" or "(not opened: see
//   ledger errors)" after a name the tree has no open row for (S0334 V1-3, RT-5), as text; "· 1 pending transaction
//   after it" (D20); "· padded 12.00 EUR from Equity:Adjustments" (MR5-1, MR4-3; MR2-3 the code). A failing check:
//   "The check at the end of 2026-11-30 fails: to agree, your ledger needs +157.00 EUR. Last agreed at the end of
//   2026-10-31." (UX-D8, JA-7; the server's `off_by` is the ledger less the check, so the ledger needs its opposite;
//   nothing is computed, the sign is written the other way), "2 older checks also fail.", the accounts below with a
//   failing check pointed to the ledger errors (S0328 V2-5), and a check that agrees in amount yet fails (a negative
//   tolerance option, RF-6). "VTI: no check" (MR3-4). A past period ends with "As at the end of <as of>." (Finance
//   meaning 7).
// - **A collapsed parent** shows "Check fails" when an account hidden under it fails, naming it ("Check fails ·
//   Checking") or counting them ("Check fails · 2 accounts"), never a calm state from below (MR2-6; board 1). Its own
//   failing words follow, and a past period's date. A closed account the page hides is no node of the tree, so it is
//   never counted; a row failing only by a check below it counts only when no row under it does (fix round 1, V1).
// - **⌥J** (conventions §5, "next needing you"): the next row in the tree's order (collapsed rows included) whose own
//   marker is Check fails, after the active one, wrapping; none other: null. "Reconciling" joins it with RC2a
//   (BL-0601).
import type { AccountItem, AccountMark, CommodityMark } from '../../api/schemas'
import type { TreeNode } from '../../components/app/table/tree'
import type { CivilDate } from '../../domain/brands'
import { formatAmount, formatCount, groupingFor, MINUS } from '../../domain/format'
import { signOf, type Money } from '../../domain/money'

type MarkerState = 'fails' | 'reconciled' | 'unreconciled'

export interface Marker {
  readonly state: MarkerState
  /** The marker's name and its detail's title: "Check fails", "Reconciled", "Not reconciled yet". */
  readonly title: string
  /** On a collapsed parent: which account under it fails ("Checking", "2 accounts"); null otherwise. */
  readonly below: string | null
  /** A check of the row's own fails (`newest_failing`), not only one below it (`failing_below`, the subtree rule). */
  readonly checkFails: boolean
  /** The detail, a line per commodity. */
  readonly lines: readonly string[]
}

export interface MarkerFacts {
  /** Every account `accounts.list` answers, by name (to say a dating account is closed or not opened). */
  readonly accounts: ReadonlyMap<string, AccountItem>
  /** Display precision by commodity (`accounts.balances`). */
  readonly precision: ReadonlyMap<string, number>
  /** The day the marks are read at (the period's end). */
  readonly asOf: CivilDate
  readonly today: CivilDate
}

const TITLE: Readonly<Record<MarkerState, string>> = {
  fails: 'Check fails',
  reconciled: 'Reconciled',
  unreconciled: 'Not reconciled yet',
}

const plural = (n: number, one: string, many: string): string => `${formatCount(n)} ${n === 1 ? one : many}`

/** "12.00 EUR" at the commodity's display precision (padded, never rounded). */
function amount(units: Money, commodity: string, facts: MarkerFacts, signed = false): string {
  const digits = facts.precision.get(commodity) ?? 0
  return `${formatAmount(units, groupingFor(commodity), { minDecimals: digits, signed })} ${commodity}`
}

/** What the ledger needs to agree: the opposite of the server's `off_by` (the ledger less the check), as written; the
 * code left out where a heading names the one currency (S2007, the details panel). */
export function needs(offBy: Money, commodity: string, facts: Pick<MarkerFacts, 'precision'>, withCode = true): string {
  const sign = signOf(offBy)
  const digits = facts.precision.get(commodity) ?? 0
  const magnitude = formatAmount(offBy, groupingFor(commodity), { minDecimals: digits, magnitude: true })
  return `${sign < 0 ? '+' : MINUS}${magnitude}${withCode ? ` ${commodity}` : ''}`
}

/** "Assets:Broker:Old (closed)", "Assets:Typo (not opened: see ledger errors)". */
export function accountWords(name: string, facts: Pick<MarkerFacts, 'accounts'>): string {
  const a = facts.accounts.get(name)
  if (a === undefined || !a.declared) return `${name} (not opened: see ledger errors)`
  return a.close_date === null ? name : `${name} (closed)`
}

/** "Reconciled through 2026-11-30 · on X · 4 not yet checked since · …", or null with no date. */
function throughWords(account: string, c: CommodityMark, facts: MarkerFacts): string | null {
  if (c.reconciled_through === null || c.transactions_since === null) return null
  const below = c.through_account !== null && c.through_account !== account
  const parts = [
    ...(below ? ['Checked on its sub-accounts'] : []),
    `Reconciled through ${c.reconciled_through}`,
    ...(below && c.through_account !== null ? [`on ${accountWords(c.through_account, facts)}`] : []),
    `${formatCount(c.transactions_since)} not yet checked since`,
  ]
  const pending = c.pending_after_through ?? 0
  if (pending > 0) parts.push(`${plural(pending, 'pending transaction', 'pending transactions')} after it`)
  const pad = c.through_check?.pad ?? null
  if (pad !== null)
    parts.push(
      pad.units === null
        ? `padded from ${pad.source}`
        : `padded ${amount(pad.units, c.commodity, facts)} from ${pad.source}`,
    )
  return parts.join(' · ')
}

function failingWords(account: string, c: CommodityMark, facts: MarkerFacts): string {
  const out: string[] = []
  const f = c.newest_failing
  if (f !== null) {
    out.push(
      signOf(f.off_by) === 0
        ? `The check at the end of ${f.day_end} fails though the amounts agree: the ledger’s tolerance option is negative, so Beancount fails it.`
        : `The check at the end of ${f.day_end} fails: to agree, your ledger needs ${needs(f.off_by, c.commodity, facts)}.`,
    )
    if (c.reconciled_through !== null) {
      const on =
        c.through_account !== null && c.through_account !== account
          ? `, on ${accountWords(c.through_account, facts)}`
          : ''
      out.push(`Last agreed at the end of ${c.reconciled_through}${on}.`)
    }
    if (c.older_failing > 0) out.push(`${plural(c.older_failing, 'older check also fails', 'older checks also fail')}.`)
  }
  if (c.failing_below > 0)
    out.push(
      `A check ${f === null ? '' : 'also '}fails on ${plural(c.failing_below, 'account', 'accounts')} below this one: see the ledger errors.`,
    )
  return out.join(' ')
}

/** One commodity's line, and whether it reads as reconciled (✓ needs its date: RF-7). */
function commodityLine(account: string, c: CommodityMark, facts: MarkerFacts, prefixed: boolean): [string, boolean] {
  let body: string
  let dated = true
  if (c.state === 'fails') body = failingWords(account, c, facts)
  else if (c.state === 'never_checked') body = prefixed ? 'no check' : `No check in ${c.commodity}`
  else {
    const through = throughWords(account, c, facts)
    dated = through !== null
    body = through ?? 'Reconciled, but the date of its check could not be read'
  }
  if (!prefixed || c.state === 'never_checked') return [prefixed ? `${c.commodity}: ${body}` : body, dated]
  return [`${c.commodity}: ${body.charAt(0).toLowerCase()}${body.slice(1)}`, dated]
}

/** A past period's last line: "As at the end of 2026-06-30." (Finance meaning 7); none for today. */
export function pastWords(facts: Pick<MarkerFacts, 'asOf' | 'today'>): string[] {
  return facts.asOf !== facts.today ? [`As at the end of ${facts.asOf}.`] : []
}

/** The row's own marker, or null when it shows none. */
export function markerOf(account: AccountItem, mark: AccountMark | undefined, facts: MarkerFacts): Marker | null {
  if (!account.reconciled_kind) return null
  const past = pastWords(facts)
  if (mark === undefined) {
    if (account.bank_ids.length === 0) return null
    return {
      state: 'unreconciled',
      title: TITLE.unreconciled,
      below: null,
      checkFails: false,
      lines: ['Never reconciled', ...past],
    }
  }
  const prefixed = mark.commodities.length > 1
  const lines: string[] = []
  let allDated = true
  for (const c of mark.commodities) {
    const [line, dated] = commodityLine(mark.account, c, facts, prefixed)
    lines.push(line)
    allDated &&= dated
  }
  const state: MarkerState =
    mark.state === 'fails' ? 'fails' : mark.state === 'reconciled' && allDated ? 'reconciled' : 'unreconciled'
  const checkFails = mark.commodities.some((c) => c.state === 'fails' && c.newest_failing !== null)
  return { state, title: TITLE[state], below: null, checkFails, lines: [...lines, ...past] }
}

/** A row the collapsed rule names: its full name and the part of it its row shows. */
export interface Named {
  readonly name: string
  readonly segment: string
}

/** For each row, the rows under it (not itself) where a check fails, in the tree's order: a row whose own check
 * fails, and a row that fails by the subtree rule when no row under it in the tree is counted (its failing account is
 * not drawn: a closed one), so nothing failing hides. A row failing only because of a counted row below it is not
 * counted again (S0337 fix round 1, V1). */
export function failingUnder<B extends Named>(
  roots: readonly TreeNode<B>[],
  own: ReadonlyMap<string, Marker | null>,
): Map<string, Named[]> {
  const out = new Map<string, Named[]>()
  const visit = (n: TreeNode<B>): Named[] => {
    const found: Named[] = []
    for (const c of n.children) {
      const below = visit(c)
      const m = own.get(c.id)
      if (m?.checkFails === true || (m?.state === 'fails' && below.length === 0))
        found.push({ name: c.block.name, segment: c.block.segment })
      found.push(...below)
    }
    out.set(n.id, found)
    return found
  }
  roots.forEach(visit)
  return out
}

/** A collapsed row's marker: Check fails naming what fails under it, else its own (never a calm state from below);
 * a past period's date stays (S0337 fix round 1, V2). */
export function collapsedMarker(own: Marker | null, failing: readonly Named[], facts: MarkerFacts): Marker | null {
  const first = failing[0]
  if (first === undefined) return own
  const line =
    failing.length === 1
      ? `A check fails on ${first.name}.`
      : `Checks fail on ${formatCount(failing.length)} accounts under it: ${failing.map((f) => f.name).join(', ')}.`
  const below = failing.length === 1 ? first.segment : `${formatCount(failing.length)} accounts`
  return {
    state: 'fails',
    title: TITLE.fails,
    below,
    checkFails: own?.checkFails ?? false,
    // an own failing marker's lines already end with the past period's date
    lines: [line, ...(own?.state === 'fails' ? own.lines : pastWords(facts))],
  }
}

/** Every row of the tree, depth first (collapsed rows' children included). */
export function treeOrder<B>(roots: readonly TreeNode<B>[]): string[] {
  const out: string[] = []
  const visit = (n: TreeNode<B>): void => {
    out.push(n.id)
    n.children.forEach(visit)
  }
  roots.forEach(visit)
  return out
}

/** ⌥J: the next row after `from` (wrapping) that needs you; null when no other does. */
export function nextNeedingYou(
  order: readonly string[],
  from: string | null,
  needs: ReadonlySet<string>,
): string | null {
  const start = from === null ? -1 : order.indexOf(from)
  for (let step = 1; step <= order.length; step += 1) {
    const id = order[(((start + step) % order.length) + order.length) % order.length]
    if (id !== undefined && id !== from && needs.has(id)) return id
  }
  return null
}
