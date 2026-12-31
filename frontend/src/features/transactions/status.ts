// The Status column's kinds and words, pure (S1046, A-transactions TS12; Part A "Layout and columns": "Status column,
// problems first"; "States": "Unbalanced, said exactly"; INV-12). Only what the server states is shown, never a guess:
// - **Unbalanced** (A-J17, conventions §3): Beancount's own report (`unbalanced`, its residual and tolerance per
//   commodity), said in words in place of a sign: "Unbalanced: the postings miss zero by 0.10 INR (Beancount allows
//   0.005 INR)". The residual's magnitude only (the words carry the direction); digits as sent, grouped by the currency
//   (`formatAmount`, never rounded: INV-06). An empty list (Beancount reports it and no commodity is past its tolerance
//   here) says Beancount's report and no figure.
// - **Pending**: the transaction's flag `!` ("! Pending", the page's one wording for flags).
// - **Documents**: the count of the transaction's `document*` keys. Whether a file is there needs its state, which no
//   read gives yet (`transactions.get`'s document states, BL-1018, TS24): until then the count only, never "present"
//   or "missing".
// **The kinds and their order** are one registry (problems first): unbalanced, then (TS20) changed elsewhere, pending,
// documents, (TS34) reconciled, (TS19) changed, (TS36) a category confidence below 95%; each later kind is added here
// by the slice that gives the page its facts, and Import's mode registers its own beside them (TS37, J-D4). "Possible
// duplicate" is Import's only: this page never marks a saved transaction as a duplicate (A-J21).
// - **S1067 (TS19a): the draft's kinds**, last: "changed" (a row with steps in the draft, not saved yet) and
//   "deleted" (marked for deletion in the draft). An edited row states no "unbalanced": its balance is Beancount's to
//   work out when you save (the view's written parts only, S1059), so the list's mark of the version before the edit is
//   not shown on it.
import type { TransactionItem } from '../../api/schemas'
import { formatAmount, formatCount, groupingFor } from '../../domain/format'
import type { TxnRow } from './rows'

export type StatusKind = 'unbalanced' | 'pending' | 'documents' | 'changed' | 'deleted'

/** The kinds this page shows, in the order the cell draws them; `legend` is the legend line's word (board 1). */
export const STATUS_KINDS: readonly { readonly kind: StatusKind; readonly legend: string }[] = [
  { kind: 'unbalanced', legend: 'unbalanced' },
  { kind: 'pending', legend: 'pending' },
  { kind: 'documents', legend: 'documents' },
  { kind: 'changed', legend: 'changed in your draft' },
]

/** One status of a transaction: its kind, its words (the icon's accessible name and the focused row's tooltip), and
 * the count drawn beside the icon (documents), else null. */
export interface StatusMark {
  readonly kind: StatusKind
  readonly words: string
  readonly count: number | null
}

/** What the Status column reads of a transaction. */
export type StatusFacts = Pick<TransactionItem, 'flag' | 'document_count' | 'unbalanced'>
type Off = NonNullable<TransactionItem['unbalanced']>[number]

/** A-J17's words for Beancount's unbalanced report. */
export function unbalancedWords(off: readonly Off[]): string {
  if (off.length === 0) return 'Unbalanced: Beancount reports that the postings do not add up to zero.'
  const each = off.map((o) => {
    const grouping = groupingFor(o.commodity)
    const by = formatAmount(o.residual, grouping, { magnitude: true })
    const allows = formatAmount(o.tolerance, grouping, { magnitude: true })
    return `by ${by} ${o.commodity} (Beancount allows ${allows} ${o.commodity})`
  })
  return `Unbalanced: the postings miss zero ${each.join(' and ')}`
}

/** The draft's words on a row (S1067). */
const CHANGED_WORDS = 'Changed in your draft, not saved yet'
const DELETED_WORDS = 'Will be deleted when you save'

/** A row's statuses (S1067): the transaction's as the row shows it, then the draft's kind. */
export function rowMarks(row: Pick<TxnRow, 'item' | 'view'>): StatusMark[] {
  const v = row.view
  if (v.kind === 'deleted') return [...statusMarks(row.item), { kind: 'deleted', words: DELETED_WORDS, count: null }]
  if (v.kind === 'edited') {
    // a row whose steps leave it as it was (a delete then Keep, a value set back) is not marked changed
    const changed = v.old.size > 0 || v.added.length > 0 || v.meta.length > 0
    return [
      ...statusMarks({ flag: v.row.flag, document_count: v.row.document_count, unbalanced: null }),
      ...(changed ? [{ kind: 'changed' as const, words: CHANGED_WORDS, count: null }] : []),
    ]
  }
  return statusMarks(row.item)
}

/** The transaction's statuses, in the registry's order; none for a balanced, cleared transaction with no documents. */
export function statusMarks(t: StatusFacts): StatusMark[] {
  const marks: StatusMark[] = []
  if (t.unbalanced !== null) marks.push({ kind: 'unbalanced', words: unbalancedWords(t.unbalanced), count: null })
  if (t.flag === '!') marks.push({ kind: 'pending', words: 'Pending (flag !)', count: null })
  if (t.document_count > 0) {
    const n = t.document_count
    marks.push({ kind: 'documents', words: `${formatCount(n)} ${n === 1 ? 'document' : 'documents'}`, count: n })
  }
  return marks
}

/** Every status's words in one line (the copy's cell, the focused row's tooltip); empty with none. */
export function statusText(t: StatusFacts): string {
  return statusMarks(t)
    .map((m) => m.words)
    .join('. ')
}

/** A row's statuses in one line, the draft's kind included (S1067; the Status column's ⌘C). */
export function rowStatusText(row: Pick<TxnRow, 'item' | 'view'>): string {
  return rowMarks(row)
    .map((m) => m.words)
    .join('. ')
}
