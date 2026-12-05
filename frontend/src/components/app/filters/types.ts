// The filter bar's types (S0227): one entry of "+ Filter" (a field's id and its form, `domain/filters.ts`'s
// `MenuSpec`), and the values the bar itself draws besides the chips.
import type { Period } from '../../../domain/dates'
import type { MenuSpec } from '../../../domain/filters'

/** What the bar itself draws besides the chips: the period, the text field and the drill-down's label. */
export interface BarValues {
  period: Period
  search?: string | undefined
  from?: string | undefined
}

export interface MenuEntry {
  readonly id: string
  readonly menu: MenuSpec<unknown>
}

/** The values the bar's account field reads and sets (S0241): an account and its match. */
export interface AccountValues {
  account?: { readonly name: string; readonly match: 'exact' | 'subtree' } | undefined
}
