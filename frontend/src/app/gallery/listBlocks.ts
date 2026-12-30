// The table block of a `transactions.list` item, for the gallery's paged page (S0226) and the perf specimen (S0242):
// one block per item object, made once (structural sharing keeps an unchanged item's object across a refetch, so its
// block, and its drawn row, are kept too: P3). Invented data only (INV-23).
import type { TableBlock } from '../../components/app/table/types'
import { parseMoney, type Money } from '../../domain/money'
import type { Posting, Txn } from './tableSpecimen'

/** The fields of a `transactions.list` item the block shows (the generated `TransactionBlock` has them). */
interface ListItem {
  readonly id: string
  readonly content_hash: string
  readonly date: string
  readonly flag: string | null
  readonly payee: string | null
  readonly narration: string
  readonly postings: readonly {
    readonly account: string
    readonly amount: Money | null
    readonly commodity: string | null
  }[]
}

const zero = parseMoney('0')
if (zero === null) throw new TypeError('0 is not Money')
/** A posting with no units (Beancount leaves one only on an error) is drawn as 0 in the specimens. */
const ZERO = zero

/** A maker of blocks for one page (its own cache). */
export function listBlockMaker(): (item: ListItem) => TableBlock<Txn, Posting> {
  const made = new WeakMap<ListItem, TableBlock<Txn, Posting>>()
  return (item) => {
    const kept = made.get(item)
    if (kept !== undefined) return kept
    const block: TableBlock<Txn, Posting> = {
      id: `${item.id}\u0000${item.content_hash}`,
      block: {
        n: Number(item.id.slice(1)) + 1,
        date: item.date,
        flag: item.flag ?? '',
        payee: item.payee ?? '',
        narration: item.narration,
        memo: '',
        tags: '',
      },
      lines: item.postings.map((p) => ({
        account: p.account,
        amount: p.amount ?? ZERO,
        currency: p.commodity ?? '',
      })),
    }
    made.set(item, block)
    return block
  }
}
