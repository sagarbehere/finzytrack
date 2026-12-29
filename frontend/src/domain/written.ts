// A posting's cost and price as written (S1058, A-transactions TS16; Part A "A posting with a cost or a price shows it
// under its amount in Beancount's terms, as written": "−10 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD"; B.2.2 "As
// written", TS1's columns; board 3; conventions "Screens name no tool": the grid and the posting editor show ledger
// notation as written, a stated exception). Drawn from the parts in Beancount's order: a cost `{…}` (per unit) or
// `{{…}}` (the lot's total), its number or numbers (`per # total`), currency, date and label, each only when written;
// a price `@` (per unit) or `@@` (the total). Numbers go through the one formatter (grouped by their currency, a
// quantity by its cost or price currency, the real minus sign, the digits after the point as written). A display only:
// nothing here is parsed from ledger text or written to it (ADR-0024); a label is drawn in quotes as given (INV-09:
// the caller draws the text as text).
import type { CivilDate } from './brands'
import { formatAmount, groupingFor } from './format'
import type { Money } from './money'

/** A cost as written (TS1's `cost_written`): `{}` per unit or `{{}}` the lot's total, each part null when left out. */
export interface WrittenCost {
  readonly form: '{}' | '{{}}'
  readonly per: Money | null
  readonly total: Money | null
  readonly commodity: string | null
  readonly date: CivilDate | null
  readonly label: string | null
}

/** A price as written: `@` per unit or `@@` the total, its number and currency (null when left out). */
export interface WrittenPrice {
  readonly form: '@' | '@@'
  readonly amount: Money | null
  readonly commodity: string | null
}

function number(value: Money, commodity: string | null): string {
  return formatAmount(value, commodity === null ? 'thousands' : groupingFor(commodity))
}

/** A cost as written: `{210.00 USD, 2024-01-03}`, `{{2,100.00 USD}}`, `{502.12 # 9.95 USD}`, `{}`. */
export function costText(cost: WrittenCost): string {
  const c = cost.commodity
  const numbers = [
    cost.per === null ? null : number(cost.per, c),
    cost.total === null ? null : `${cost.form === '{}' ? '# ' : ''}${number(cost.total, c)}`,
  ]
    .filter((n) => n !== null)
    .join(' ')
  const amount = [numbers, c].filter((s) => s !== null && s !== '').join(' ')
  const parts = [amount, cost.date ?? '', cost.label === null ? '' : `"${cost.label}"`].filter((s) => s !== '')
  const [open, close] = cost.form === '{{}}' ? ['{{', '}}'] : ['{', '}']
  return `${open}${parts.join(', ')}${close}`
}

/** A price as written: `@ 1.08 USD`, `@@ 2,300.00 USD`. */
export function priceText(price: WrittenPrice): string {
  const c = price.commodity
  return [price.form, price.amount === null ? null : number(price.amount, c), c].filter((s) => s !== null).join(' ')
}

/** The amount part of a posting as it reads: `−10 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD`; units are grouped
 * by their cost's or price's currency (a quantity, ADR-0023). Empty when nothing is written. */
export function postingText(p: {
  readonly units: Money | null
  readonly commodity: string | null
  readonly cost: WrittenCost | null
  readonly price: WrittenPrice | null
}): string {
  const quoted = p.cost?.commodity ?? p.price?.commodity ?? undefined
  const grouping = p.commodity === null ? 'thousands' : groupingFor(p.commodity, quoted)
  return [
    p.units === null ? null : formatAmount(p.units, grouping),
    p.commodity,
    p.cost === null ? null : costText(p.cost),
    p.price === null ? null : priceText(p.price),
  ]
    .filter((s) => s !== null)
    .join(' ')
}
