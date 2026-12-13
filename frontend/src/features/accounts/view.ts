// What the Accounts page gives its cells (S0329): the "incl." notes of the drawn rows, which change with what is drawn
// (the expansion, the toggle, the search), so they are not part of a row's block (a toggle redraws only the cells
// whose note changed, never every row), and the list's "Show closed accounts".
import type { ComputedRef, InjectionKey } from 'vue'

import type { InclNote } from './tree'

export interface AccountsView {
  readonly notes: ComputedRef<ReadonlyMap<string, InclNote>>
  showClosed(): void
}

export const ACCOUNTS_VIEW: InjectionKey<AccountsView> = Symbol('ft-accounts-view')
