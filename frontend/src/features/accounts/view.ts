// What the Accounts page gives its cells (S0329): the "incl." notes of the drawn rows, which change with what is drawn
// (the expansion, the toggle, the search), so they are not part of a row's block (a toggle redraws only the cells
// whose note changed, never every row), and the list's "Show closed accounts". S0329 fix round 1 (INV-33): which
// row's "incl." list is open (a press on the words, or ⌥I on the row), and the row to give focus back to when it closes.
import type { ComputedRef, InjectionKey, Ref } from 'vue'

import type { InclNote } from './tree'

export interface AccountsView {
  readonly notes: ComputedRef<ReadonlyMap<string, InclNote>>
  showClosed(): void
  /** The account whose "incl." list is open, or null. */
  readonly openNote: Ref<string | null>
  /** Focus the account's row (its Tab stop), as Esc on the list does. */
  focusRow(name: string): void
}

export const ACCOUNTS_VIEW: InjectionKey<AccountsView> = Symbol('ft-accounts-view')
