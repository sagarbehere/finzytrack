// The posting editor's state (S1058, A-transactions TS16; split from `PostingEditor.vue` under the script cap): the
// form as read, the fields whose text was refused, the lines the editor shows, and its end. The rules are pure in
// `postingForm.ts`; this binds them to the editor's boxes.
// - **As you type** (Q4: "the posting editor shows the new price per unit (460.00) as you type"): each text a money box
//   reports that reads as an amount goes into the form at once, so the per-unit lines follow; a text that does not read
//   is only marked when the box is left or Enter read it (MoneyInput's `invalid`), and nothing is kept while one stands.
// - **The end:** Enter and Done keep (`changeOf`): an unchanged posting ends with no change, a refused part stays open
//   with its line; a press outside keeps the same way, but with a refused part or field it ends keeping nothing (as a
//   cell's press elsewhere does, S1055). Esc, Cancel and Close end with nothing.
import { computed, reactive, ref } from 'vue'

import type { CivilDate } from '../../../domain/brands'
import { formatAmount, groupingFor } from '../../../domain/format'
import { parseTypedAmount, type Money } from '../../../domain/money'
import type { EditorExit } from '../table/gridKeys'
import {
  autoLine,
  changeOf,
  costEachLine,
  formOf,
  priceEachLine,
  readsAs,
  type CostForm,
  type PostingChange,
  type PostingForm,
  type PostingRead,
  type PriceForm,
} from './postingForm'

export const COSTS: readonly { value: CostForm['form']; label: string }[] = [
  { value: 'none', label: 'None' },
  { value: '{}', label: 'Per unit {}' },
  { value: '{{}}', label: 'Total {{}}' },
]
export const PRICES: readonly { value: PriceForm['form']; label: string }[] = [
  { value: 'none', label: 'None' },
  { value: '@', label: 'Per unit @' },
  { value: '@@', label: 'Total @@' },
]
const FIX_FIRST = 'Correct the marked field first.'

/** The one line a line that cannot be opened shows. */
function blockedText(read: PostingRead): string | null {
  if (read.kind === 'split')
    return `This line was booked as ${String(read.count)} lots, so its amount as written is not known here. Change it in the ledger file.`
  return read.kind === 'not_written'
    ? 'This line is not in the ledger text: it was added when the ledger was read.'
    : null
}

type Mutable<T> = { -readonly [K in keyof T]: T[K] }
const EMPTY: PostingForm = {
  units: null,
  commodity: null,
  cost: { form: 'none', amount: null, total: null, currency: null, date: null, label: '' },
  price: { form: 'none', amount: null, currency: null },
}

export function usePostingEditor(props: {
  readonly read: PostingRead
  readonly label: string
  readonly original: string
  readonly done: (how: EditorExit | 'blur', value: string, posting?: PostingChange) => void
}) {
  const facts = props.read.kind === 'ok' ? props.read.facts : null
  const form = reactive<Mutable<PostingForm>>({ ...(facts === null ? EMPTY : formOf(facts)) })
  /** The fields whose text was refused (MoneyInput's and DateField's `invalid`). */
  const invalid = reactive(new Set<string>())
  const refusal = ref<string | null>(null)
  /** Bumped when a choice changes which fields show, so each box shows the form's value again. */
  const revision = ref(0)

  const quoted = computed(() => form.cost.currency ?? form.price.currency)
  /** A money box's handlers (the module's comment: as you type). */
  function money(name: string, set: (value: Money | null) => void) {
    return {
      edit(text: string): void {
        const value = text.trim() === '' ? null : parseTypedAmount(text)
        if (text.trim() === '' || value !== null) set(value)
      },
      commit(value: Money | null): void {
        invalid.delete(name)
        set(value)
      },
      invalid(): void {
        invalid.add(name)
      },
    }
  }

  let ended = false
  function end(how: EditorExit | 'blur', value: string, posting?: PostingChange): void {
    if (ended) return
    ended = true
    props.done(how, value, posting)
  }
  function keep(how: EditorExit | 'blur'): void {
    if (facts === null) {
      end('cancel', props.original)
      return
    }
    const outcome = invalid.size > 0 ? ({ kind: 'refused', message: FIX_FIRST } as const) : changeOf(facts, form)
    if (outcome.kind === 'refused') {
      if (how === 'blur') end('blur', props.original)
      else refusal.value = outcome.message
    } else if (outcome.kind === 'unchanged') end(how, props.original)
    else end(how, readsAs(form), outcome.change)
  }

  return {
    form,
    invalid,
    refusal,
    revision,
    quoted,
    title: facts === null ? props.label : `Posting: ${facts.account}`,
    blocked: blockedText(props.read),
    priceEach: computed(() => priceEachLine(form)),
    costEach: computed(() => (facts === null ? null : costEachLine(facts, form))),
    auto: computed(() => (facts === null ? null : autoLine(facts, form))),
    reads: computed(() => readsAs(form)),
    /** What the cell shows while the editor is open: the units as they stand. */
    cellText: computed(() =>
      form.units === null
        ? ''
        : formatAmount(
            form.units,
            form.commodity === null ? 'thousands' : groupingFor(form.commodity, quoted.value ?? undefined),
          ),
    ),
    /** A `{per # total}` keeps its total part as a field of its own (only when the cost was written so). */
    showTotal: computed(() => form.cost.form === '{}' && facts?.cost?.form === '{}' && facts.cost.total !== null),
    units: money('units', (v) => (form.units = v)),
    costAmount: money('cost', (v) => (form.cost = { ...form.cost, amount: v })),
    costTotal: money('costTotal', (v) => (form.cost = { ...form.cost, total: v })),
    priceAmount: money('price', (v) => (form.price = { ...form.price, amount: v })),
    costDate: (value: CivilDate | null): void => {
      invalid.delete('date')
      form.cost = { ...form.cost, date: value }
    },
    chooseCost: (value: CostForm['form']): void => {
      form.cost = { ...form.cost, form: value }
      revision.value += 1
    },
    choosePrice: (value: PriceForm['form']): void => {
      form.price = { ...form.price, form: value }
      revision.value += 1
    },
    end,
    keep,
  }
}
