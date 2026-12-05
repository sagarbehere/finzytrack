// The account combobox's choices (S0241; A-transactions.md Part B, B.1.9; INV-15). Pure.
// - **Existing accounts only**: the choices are the catalog's declared accounts; the typed text filters them and is
//   never a choice itself. A match is any part of the name with case ignored, both sides in Unicode's composed form
//   (NFC), so a typed "é" finds a name written with a combining accent. The search text is used as typed (a space
//   counts).
// - **`openOn`** (a posting's date, D15): only the accounts open on that date, by Beancount 3.2.0's rule
//   (`ops/validation.validate_active_accounts` walks the entries in its sort order, where an `open` comes before the
//   day's transactions and a `close` after them): open from the open date through the close date. The value already
//   held stays, marked "closed" (closed before that date) or "not open yet". This narrows the choices only; the
//   backend still refuses a posting to an inactive account.
// - **No `openOn`** (a filter, which reaches old transactions): every declared account, a closed one marked "closed".
import type { CatalogAccount } from '../../../catalog/accounts'
import type { CivilDate } from '../../../domain/brands'
import { compareDates } from '../../../domain/dates'

export type ChoiceMark = 'closed' | 'not open yet'

export interface AccountChoice {
  readonly name: string
  readonly mark: ChoiceMark | null
}

export interface ChoiceOptions {
  readonly search: string
  readonly openOn?: CivilDate | undefined
  /** The value the field holds, kept when it is not open on `openOn`. */
  readonly held?: string | null | undefined
}

/** Whether `account` is open on `date` (Beancount 3.2.0; see the module's comment). */
export function isOpenOn(account: CatalogAccount, date: CivilDate): boolean {
  if (compareDates(account.open_date, date) > 0) return false
  return account.close_date === null || compareDates(date, account.close_date) <= 0
}

const folded = (text: string) => text.normalize('NFC').toLowerCase()

/** The choices for `accounts` (the catalog's order) under `options`. */
export function accountChoices(accounts: readonly CatalogAccount[], options: ChoiceOptions): AccountChoice[] {
  const needle = folded(options.search)
  const out: AccountChoice[] = []
  for (const a of accounts) {
    if (needle !== '' && !folded(a.name).includes(needle)) continue
    const date = options.openOn
    if (date === undefined) {
      out.push({ name: a.name, mark: a.close_date === null ? null : 'closed' })
    } else if (isOpenOn(a, date)) {
      out.push({ name: a.name, mark: null })
    } else if (a.name === options.held) {
      const closed = a.close_date !== null && compareDates(a.close_date, date) < 0
      out.push({ name: a.name, mark: closed ? 'closed' : 'not open yet' })
    }
  }
  return out
}

/** The list's words when nothing matches what was typed. */
export function noMatchText(search: string): string {
  return `No account matches “${search}”.`
}
