// The list and totals inputs of the gallery's paged page from its filters (S0227): the Transactions schema's flat
// input (`useFilters`' `input`, which the totals take) and, for the list, the sort (`view`). Typed here, once, as the
// generated operations' query types: the schema's names are those of `transactions.list` and `transactions.totals`
// (tests/unit/domain/transactionFilters.test.ts pins each).
import type { ReadParams } from '../../api/keys'
import type { UseFilters } from '../../components/app/filters/useFilters'
import type { TxnFilters } from '../../domain/transactionFilters'

type ListQuery = NonNullable<ReadParams<'/api/w/{ws}/ops/transactions.list'>['query']>
type TotalsQuery = NonNullable<ReadParams<'/api/w/{ws}/ops/transactions.totals'>['query']>

export function listQuery(filters: UseFilters<TxnFilters>): ListQuery {
  return { ...filters.input.value, ...filters.view.value }
}

export function totalsQuery(filters: UseFilters<TxnFilters>): TotalsQuery {
  return filters.input.value
}
