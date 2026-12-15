// What the Accounts page gives its cells (S0329): the "incl." notes of the drawn rows, which change with what is drawn
// (the expansion, the toggle, the search), so they are not part of a row's block (a toggle redraws only the cells
// whose note changed, never every row), and the list's "Show closed accounts". S0329 fix round 1 (INV-33): which
// row's "incl." list is open (a press on the words, or ⌥I on the row), and the row to give focus back to when it closes.
// S0337 (A-accounts UI1b): the drawn rows' reconciliation markers (a collapse changes a parent's), which row's marker
// detail is open and how (a press, or keyboard focus on its row), and which row's breakdown ("+3 more", ⌥E) is open.
// One popup of a row is open at a time: opening one closes the others (`openPopup`).
import type { ComputedRef, InjectionKey, Ref } from 'vue'

import type { Marker } from './marker'
import type { InclNote } from './tree'

/** A row's popup: its "incl." list, its marker's detail, or its breakdown. */
export type RowPopup = 'incl' | 'marker' | 'breakdown'

export interface OpenPopup {
  readonly kind: RowPopup
  readonly name: string
  /** The marker's detail shown because keyboard focus came to its row: focus stays on the row. */
  readonly byFocus: boolean
}

export interface AccountsView {
  readonly notes: ComputedRef<ReadonlyMap<string, InclNote>>
  readonly markers: ComputedRef<ReadonlyMap<string, Marker>>
  showClosed(): void
  /** The row popup that is open, or null. */
  readonly open: Ref<OpenPopup | null>
  /** Focus the account's row (its Tab stop), as Esc on a popup does. */
  focusRow(name: string): void
}

export const ACCOUNTS_VIEW: InjectionKey<AccountsView> = Symbol('ft-accounts-view')
