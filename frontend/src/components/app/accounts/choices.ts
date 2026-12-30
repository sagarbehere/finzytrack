// The account combobox's choices (S0241; A-transactions.md Part B, B.1.9; INV-15). Pure.
// - **The use is chosen, typed and required** (S0245; owner, 2026-12-05: "Parents in the list (Recommended)"):
//   `use: 'filter'` lists every declared account and every parent `accounts.list` answers (`declared: false`: a name
//   no `open` names, such as every root), so a filter can name "Expenses (and sub-accounts)"; `use: 'posting'` lists
//   declared accounts only: a parent is never a posting's account (INV-15), not when typed exactly, not when held.
//   A parent has no dates and is never marked. One name answered both as a parent and declared (which the backend's
//   contract rules out) gives one declared choice.
// - **Existing accounts only**: the choices are the catalog's accounts; the typed text filters them and is never a
//   choice itself. A match is any part of the name with case ignored, both sides in Unicode's composed form (NFC), so a
//   typed "é" finds a name written with a combining accent. The search text is used as typed (a space counts).
// - **`openOn`** (a posting's date, D15): only the accounts open on that date, by Beancount 3.2.0's rule
//   (`ops/validation.validate_active_accounts` walks the entries in its sort order, where an `open` comes before the
//   day's transactions and a `close` after them): open from the open date through the close date; an account with no
//   open date is never open. The value already held stays, marked "closed" (closed before that date) or "not open
//   yet". This narrows the choices only; the backend still refuses a posting to an inactive account.
// - **A posting with no `openOn`**, and **a filter** (which reaches old transactions): every declared account, a closed
//   one marked "closed".
import type { CatalogAccount } from '../../../catalog/accounts'
import type { CivilDate } from '../../../domain/brands'
import { compareDates } from '../../../domain/dates'

export type ChoiceMark = 'closed' | 'not open yet'

export interface AccountChoice {
  readonly name: string
  readonly mark: ChoiceMark | null
  /** A parent no `open` names (a filter's choice only): drawn as "Expenses (and sub-accounts)". */
  readonly parent: boolean
}

/** A filter's choices: declared accounts and parents. */
interface FilterChoiceOptions {
  readonly use: 'filter'
  readonly search: string
}

/** A posting's choices: declared accounts only, never a parent (INV-15). */
interface PostingChoiceOptions {
  readonly use: 'posting'
  readonly search: string
  readonly openOn?: CivilDate | undefined
  /** The value the field holds, kept when it is not open on `openOn` (never when it is a parent). */
  readonly held?: string | null | undefined
}

export type ChoiceOptions = FilterChoiceOptions | PostingChoiceOptions

/** Whether `account` is open on `date` (Beancount 3.2.0; see the module's comment); no open date: never. */
export function isOpenOn(account: CatalogAccount, date: CivilDate): boolean {
  if (account.open_date === null || compareDates(account.open_date, date) > 0) return false
  return account.close_date === null || compareDates(date, account.close_date) <= 0
}

const folded = (text: string) => text.normalize('NFC').toLowerCase()

/** The choices for `accounts` (the catalog's order) under `options`. */
export function accountChoices(accounts: readonly CatalogAccount[], options: ChoiceOptions): AccountChoice[] {
  const needle = folded(options.search)
  const declared = new Set<string>()
  for (const a of accounts) if (a.declared) declared.add(a.name)
  const out: AccountChoice[] = []
  for (const a of accounts) {
    if (needle !== '' && !folded(a.name).includes(needle)) continue
    if (!a.declared) {
      // a parent: a filter's choice only, and never beside a declared account of the same name
      if (options.use === 'filter' && !declared.has(a.name)) out.push({ name: a.name, mark: null, parent: true })
      continue
    }
    const date = options.use === 'posting' ? options.openOn : undefined
    if (date === undefined) {
      out.push({ name: a.name, mark: a.close_date === null ? null : 'closed', parent: false })
    } else if (isOpenOn(a, date)) {
      out.push({ name: a.name, mark: null, parent: false })
    } else if (options.use === 'posting' && a.name === options.held) {
      const closed = a.close_date !== null && compareDates(a.close_date, date) < 0
      out.push({ name: a.name, mark: closed ? 'closed' : 'not open yet', parent: false })
    }
  }
  return out
}

/** The list's words when nothing matches what was typed (a filter's field). */
export function noMatchText(search: string): string {
  return `No account matches “${search}”.`
}

/** A posting's field with nothing matching (S1055, A-transactions R2-D10; owner: "Neither for now"): accounts are
 * opened on the Accounts page before categorising. JA-2/JB-19's link to New account, filled in, comes with the form it
 * opens (A-accounts UI2a), which changes these words once. */
export const NO_ACCOUNT_MATCHES = 'No account matches. Open new accounts before categorising (Accounts page).'

/** A posting's field with nothing matching `search` on `openOn` (S1055): when `search` is exactly the name of a
 * declared account (NFC on both sides, case kept, as Beancount's names are compared) that is not open on that date,
 * when it opens or closed (JA-2's second case, without its link); else R2-D10's words. Never a near name. */
export function postingNoMatch(
  search: string,
  accounts: readonly CatalogAccount[],
  openOn: CivilDate | undefined,
): string {
  const typed = search.normalize('NFC')
  const named = accounts.find((a) => a.declared && a.name.normalize('NFC') === typed)
  if (openOn === undefined || named === undefined || isOpenOn(named, openOn)) return NO_ACCOUNT_MATCHES
  if (named.open_date !== null && compareDates(named.open_date, openOn) > 0)
    return `${named.name} opens on ${named.open_date}, after this line.`
  if (named.close_date !== null) return `${named.name} closed on ${named.close_date}, before this line.`
  return NO_ACCOUNT_MATCHES
}
