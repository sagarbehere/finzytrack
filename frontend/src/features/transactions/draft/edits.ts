// The page's acts on the draft (S1067, A-transactions TS19a; Part A "Editing", "The draft and saving"; B.2.3 "The
// model"). Pure (INV-12): each act gives the steps to make, each one user act (conventions §6, "one draft step is one
// user act"), or why it cannot be made now; the page makes them through the kept draft (`keptStore.make`).
// - **A kept cell edit** (R2-D22) is one step on its transaction: `set` for Date, Flag, Payee (empty: no payee) and
//   Narration; Tags and links as their whole sets (`set tags`, `set links`: one step each that changed); a line's
//   Account and Currency, and the posting editor's change on Amount (units, commodity, cost, price; S1058), as a
//   `posting` step at the line's place as written (`source_index`). A line no file holds (a plugin's), a line a step
//   added and a line a step removed take no edit, each with its words; so does a deleted row (Keep it first) and a row
//   being saved (BL-1165).
// - **Delete** (⌘⌫, R2-D32: one verb; no confirm, INV-16: it only marks the row in the draft) and **Keep** (⌥K, R2-D15:
//   reverses the delete, as a step, so ⌘Z brings the delete back).
// - **Add posting** (⌥A, the ⋯ menu; Part A's words, fix round 1, V6; Part A: "uses the transaction's currency", S.5): one `posting_add` with an account
//   the ledger declares (picked, INV-15), units as typed (or left out for Beancount to fill in) and the currency; the
//   transaction's currency is offered first when its lines have exactly one. **Remove posting** (the ⋯ menu): a written
//   line by its place (`posting_remove`); a line a step added by taking that step back; never the last line ("A
//   transaction needs at least one posting.", D19).
// - **⌘Z** (J-D4) undoes the draft's last step; with none, R2-D17's words say where a saved change is undone.
// No sign is assumed for any account: an amount is sent as typed.
import type { PostingSpec, StepAction } from '../../../api/schemas'
import { parseCivilDate } from '../../../domain/brands'
import { parseTypedAmount } from '../../../domain/money'
import { chipsOf, readWord } from '../../../domain/tagsLinks'
import type { CellEdit } from '../../../components/app/table/types'
import { fieldsOf, type ShownLine, type TxnRow } from '../rows'
import { handStepsOn, NOT_EDITABLE, type Draft } from './draft'
import { blockId } from '../view'

type HandAction = Exclude<StepAction, { kind: 'add' }>

/** A step to make: its label for the Steps list ("Payee · 1 txn") and its action. */
interface Act {
  readonly label: string
  readonly action: HandAction
}

export type Acts = { readonly ok: true; readonly acts: readonly Act[] } | { readonly ok: false; readonly why: string }

export const DELETED_ROW = 'This transaction will be deleted when you save. Keep it first (⌥K) to edit it.'
export const ALREADY_DELETED = 'This transaction is already marked for deletion. Keep brings it back (⌥K).'
export const NOT_DELETED = 'This transaction is not marked for deletion.'
export const PLUGIN_LINE = 'This line is made by a plugin, not written in a file, so it cannot be edited here.'
export const ADDED_LINE = 'This line is added in your draft. Remove it and add it again to change it.'
export const REMOVED_LINE = 'This line is removed in your draft. Undo that step to bring it back.'
export const ONE_LINE = 'A transaction needs at least one posting.'
export const NEEDS_ACCOUNT = 'A posting needs an account.'
export const PICK_ACCOUNT = 'Pick an account for the posting.'
export const AMOUNT_FORM = 'Type the amount as a number, for example 12.50 or -12.50.'
export const AMOUNT_CURRENCY = 'Pick a currency for the amount.'
export const DATE_FORM = 'Type the date as year-month-day, for example 2026-12-30.'
/** R2-D17: ⌘Z with an empty draft. */
export const NOTHING_TO_UNDO =
  'Nothing to undo in the draft. To undo the last save, use Undo on its message (⌥T) or in Activity.'

const one = (field: string): string => `${field} · 1 txn`
const done = (acts: readonly Act[]): Acts => ({ ok: true, acts })
const no = (why: string): Acts => ({ ok: false, why })

/** Why a row takes no step now, or null. */
function rowRefusal(row: TxnRow): string | null {
  if (row.locked !== null) return row.locked
  if (row.item.key_digest === null || row.item.key_digest === '') return NOT_EDITABLE
  return null
}

/** Why a line takes no edit, or null. */
function lineRefusal(line: ShownLine | undefined): string | null {
  if (line === undefined) return PLUGIN_LINE
  if (line.removed) return REMOVED_LINE
  if (line.added !== null) return ADDED_LINE
  if (line.source_index === null) return PLUGIN_LINE
  return null
}

/** Why a cell takes no edit now (the table's `readOnly`; BL-1165): its row is being saved, deleted in the draft, or
 * held by no file, or its line is a plugin's, added or removed; null when it can be edited. */
export function cellRefusal(row: TxnRow, line: ShownLine | undefined, column: string): string | null {
  const refused = rowRefusal(row)
  if (refused !== null) return refused
  if (row.view.kind === 'deleted') return DELETED_ROW
  return LINE_COLUMNS.has(column) ? lineRefusal(line) : null
}
const LINE_COLUMNS: ReadonlySet<string> = new Set(['account', 'amount', 'currency'])

/** The steps a kept cell edit makes (the module's comment). `lines` are the row's lines as the grid drew them. */
export function actsOfEdit(row: TxnRow, lines: readonly ShownLine[], edit: CellEdit): Acts {
  const refused = rowRefusal(row)
  if (refused !== null) return no(refused)
  if (row.view.kind === 'deleted') return no(DELETED_ROW)
  const value = edit.value
  switch (edit.columnId) {
    case 'date':
      // the one reader of a civil date (`parseCivilDate`, INV-07): a real day, written year-month-day
      return parseCivilDate(value.trim()) !== null
        ? done([{ label: one('Date'), action: { kind: 'set', field: 'date', value: value.trim() } }])
        : no(DATE_FORM)
    case 'flag':
      return done([{ label: one('Flag'), action: { kind: 'set', field: 'flag', value } }])
    case 'payee':
      return done([
        { label: one('Payee'), action: { kind: 'set', field: 'payee', value: value === '' ? null : value } },
      ])
    case 'narration':
      return done([{ label: one('Narration'), action: { kind: 'set', field: 'narration', value } }])
    case 'tags':
      return tagsActs(row, value)
    default:
      break
  }
  const line = edit.line === null ? undefined : lines[edit.line]
  const lineRefused = lineRefusal(line)
  if (lineRefused !== null || line === undefined || line.source_index === null) return no(lineRefused ?? PLUGIN_LINE)
  const at = line.source_index
  switch (edit.columnId) {
    case 'account':
      return value === ''
        ? no(NEEDS_ACCOUNT)
        : done([{ label: one('Account'), action: { kind: 'posting', source_index: at, set: { account: value } } }])
    case 'currency':
      return done([
        {
          label: one('Currency'),
          action:
            value === ''
              ? { kind: 'posting', source_index: at, set: {}, clear: ['commodity'] }
              : { kind: 'posting', source_index: at, set: { commodity: value } },
        },
      ])
    case 'amount': {
      const change = edit.posting
      if (change === undefined) return no(AMOUNT_FORM)
      return done([
        {
          label: one('Amount'),
          action: { kind: 'posting', source_index: at, set: { ...change.set }, clear: [...change.clear] },
        },
      ])
    }
    default:
      return no(PLUGIN_LINE)
  }
}

/** Tags and links typed in one cell: one step for each set that changed. */
function tagsActs(row: TxnRow, text: string): Acts {
  const tags: string[] = []
  const links: string[] = []
  for (const word of chipsOf(text)) {
    const read = readWord(word)
    if ('refused' in read) return no(read.refused)
    const name = read.chip.slice(1)
    const into = read.chip.startsWith('#') ? tags : links
    if (!into.includes(name)) into.push(name)
  }
  const now = fieldsOf(row)
  const same = (a: readonly string[], b: readonly string[]) => a.length === b.length && a.every((x) => b.includes(x))
  const acts: Act[] = []
  if (!same(tags, now.tags)) acts.push({ label: one('Tags'), action: { kind: 'set', field: 'tags', value: tags } })
  if (!same(links, now.links)) acts.push({ label: one('Links'), action: { kind: 'set', field: 'links', value: links } })
  return done(acts)
}

/** ⌘⌫ (R2-D32). */
export function deleteAct(row: TxnRow): Acts {
  const refused = rowRefusal(row)
  if (refused !== null) return no(refused)
  if (row.view.kind === 'deleted') return no(ALREADY_DELETED)
  return done([{ label: one('Delete'), action: { kind: 'delete' } }])
}

/** ⌥K (R2-D15). */
export function keepAct(row: TxnRow): Acts {
  const refused = rowRefusal(row)
  if (refused !== null) return no(refused)
  if (row.view.kind !== 'deleted') return no(NOT_DELETED)
  return done([{ label: one('Keep'), action: { kind: 'keep' } }])
}

/** The transaction's currency for a new line (S.5): the one commodity its lines are in, else null (never invented). */
export function currencyOf(lines: readonly ShownLine[]): string | null {
  const all = new Set(lines.filter((l) => !l.removed && l.commodity !== null).map((l) => l.commodity))
  return all.size === 1 ? ([...all][0] ?? null) : null
}

/** Add posting (⌥A): the line the user filled in, checked for what the step needs. */
export function addLineAct(
  row: TxnRow,
  line: { readonly account: string; readonly units: string; readonly commodity: string },
): Acts {
  const refused = rowRefusal(row)
  if (refused !== null) return no(refused)
  if (row.view.kind === 'deleted') return no(DELETED_ROW)
  if (line.account === '') return no(PICK_ACCOUNT)
  // the amount as typed or pasted, read by the one reader of typed amounts (`parseTypedAmount`, EP-23), its sign kept
  const typed = line.units.trim()
  const units = typed === '' ? '' : parseTypedAmount(typed)
  if (units === null) return no(AMOUNT_FORM)
  if (units !== '' && line.commodity === '') return no(AMOUNT_CURRENCY)
  const posting: PostingSpec = {
    account: line.account,
    ...(units === '' ? {} : { units }),
    ...(line.commodity === '' ? {} : { commodity: line.commodity }),
  }
  return done([{ label: one('Add posting'), action: { kind: 'posting_add', posting } }])
}

/** What Remove posting does to `line`: a step to make, the id of the step that added it (taken back), or why not. */
export type LineRemoval =
  | { readonly kind: 'step'; readonly act: Act }
  | { readonly kind: 'undo'; readonly stepId: string }
  | { readonly kind: 'refused'; readonly why: string }

export function removeLine(draft: Draft, row: TxnRow, lines: readonly ShownLine[], index: number): LineRemoval {
  const refused = rowRefusal(row) ?? (row.view.kind === 'deleted' ? DELETED_ROW : null)
  if (refused !== null) return { kind: 'refused', why: refused }
  const line = lines[index]
  if (line === undefined || line.removed) return { kind: 'refused', why: REMOVED_LINE }
  const places = new Set(lines.filter((l) => !l.removed && l.source_index !== null).map((l) => l.source_index))
  const kept = places.size + lines.filter((l) => !l.removed && l.added !== null).length
  if (kept <= 1) return { kind: 'refused', why: ONE_LINE }
  if (line.added !== null) {
    const applied = new Set(row.view.steps)
    const adds = handStepsOn(draft, blockId(row.item)).filter(
      (e) => e.step.action.kind === 'posting_add' && applied.has(e.step.id),
    )
    const step = adds[line.added]
    return step === undefined ? { kind: 'refused', why: ADDED_LINE } : { kind: 'undo', stepId: step.step.id }
  }
  if (line.source_index === null) return { kind: 'refused', why: PLUGIN_LINE }
  return {
    kind: 'step',
    act: { label: one('Remove posting'), action: { kind: 'posting_remove', source_index: line.source_index } },
  }
}

/** ⌘Z (J-D4, R2-D17): the last step's id, or the words for an empty draft. */
export function lastStep(draft: Draft): { readonly id: string; readonly label: string } | { readonly why: string } {
  const last = draft.steps.at(-1)
  return last === undefined ? { why: NOTHING_TO_UNDO } : { id: last.id, label: last.label }
}
