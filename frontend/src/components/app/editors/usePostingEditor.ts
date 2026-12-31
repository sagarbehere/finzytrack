// The posting editor's state (S1058, A-transactions TS16; split from `PostingEditor.vue` under the script cap): the
// form as read, the text each box holds, the lines the editor shows, and its end. The rules are pure in
// `postingForm.ts`; this binds them to the editor's boxes.
// - **The boxes' texts** (fix round 1, V1 and V2): each money and date box reports its text as typed (`edit`); the
//   text stays the box's own until the box reads it (`commit`). The lines the editor shows follow the texts that read
//   (Q4: "the posting editor shows the new price per unit (460.00) as you type", `shownForm`), but **a kept edit reads
//   every box's text whole, as the box itself would** (`readBoxes`): a text that does not read (`1,5`, `23x`, a date
//   that is no date) is never kept as the prefix that read before it. One such box keeps the editor open with its
//   reason and nothing kept, whichever way the user tried to leave (Enter, Done, a press outside).
// - **A switch of form** (per unit ↔ total, owner 2026-12-29: "Clear the number (Rec.)") empties the number boxes of
//   that part (`switchCost`, `switchPrice`), so the figure is typed again in the new form.
// - **The end:** Enter, Done and a press outside keep (`changeOf`): an unchanged posting ends with no change; a refused
//   box or part stays open with its line (a press outside then gives focus back to the editor). Esc, Cancel and Close
//   end with nothing.
// - **The server's say** (S1074, BL-1178; the owner's OQ-1 "C", 2026-12-31): with a `check` (the Transactions page's,
//   `transactions.check_steps`), a change is kept only once the server answers: "Checking…" meanwhile, one check at a
//   time (another Enter, Done or press waits for it); its refusal keeps the editor open with the server's words (focus
//   back in the editor if it had left); no refusal ends the edit with the change, unless the boxes changed while it
//   checked (then the user keeps again, and the new change is checked). An answer after Esc, Cancel or the editor's
//   end changes nothing. Without a `check` (the gallery's table) a change is kept at once.
import { computed, onBeforeUnmount, reactive, ref } from 'vue'

import type { CivilDate } from '../../../domain/brands'
import { formatAmount, groupingFor } from '../../../domain/format'
import type { Money } from '../../../domain/money'
import type { EditorExit } from '../table/gridKeys'
import {
  autoLine,
  changeOf,
  costEachLine,
  formOf,
  labelOf,
  priceEachLine,
  readBoxes,
  readsAs,
  shownForm,
  switchCost,
  switchPrice,
  type BoxName,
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
export const CHECKING = 'Checking…'

/** How a kept edit ended its try: kept, refused here (the editor open with the reason), or asked of the server. */
export type KeepTry = 'kept' | 'refused' | 'checking'

/** The one line a line that cannot be opened shows. */
function blockedText(read: PostingRead): string | null {
  // RT1-6: several rows stand for one written line: booked as lots, or copied by a rule when the ledger was read
  if (read.kind === 'split')
    return `This line was read as ${String(read.count)} rows, so its amount as written is not known here. Change it in the ledger file.`
  return read.kind === 'not_written'
    ? 'This line is not in the ledger text: it was added when the ledger was read.'
    : null
}

type Mutable<T> = { -readonly [K in keyof T]: T[K] }
const EMPTY: PostingForm = {
  units: null,
  commodity: null,
  cost: { form: 'none', amount: null, total: null, currency: null, date: null, label: null },
  price: { form: 'none', amount: null, currency: null },
}

export function usePostingEditor(
  props: {
    readonly read: PostingRead
    readonly label: string
    readonly original: string
    readonly done: (how: EditorExit | 'blur', value: string, posting?: PostingChange) => void
    /** The server's refusal of the change, or null to keep it (S1074); none: kept at once. */
    readonly check?: ((change: PostingChange) => Promise<string | null>) | undefined
  },
  hooks: {
    /** Called when the server refused: brings focus back into the editor if it left (a press outside). */
    readonly refocus?: () => void
  } = {},
) {
  const facts = props.read.kind === 'ok' ? props.read.facts : null
  const form = reactive<Mutable<PostingForm>>({ ...(facts === null ? EMPTY : formOf(facts)) })
  /** The text each box holds that it has not read yet (its `edit`s since its last `commit`). */
  const texts = reactive(new Map<BoxName, string>())
  /** The boxes whose text was refused. */
  const invalid = reactive(new Set<BoxName>())
  const refusal = ref<string | null>(null)
  /** Bumped when a choice changes which fields show, so each box shows the form's value again. */
  const revision = ref(0)
  /** The form with every box's text that reads: what the lines show while typing. */
  const shownNow = computed(() => shownForm(form, texts))

  function box(name: BoxName, set: (value: Money | null) => void) {
    return {
      edit(text: string): void {
        texts.set(name, text)
      },
      commit(value: Money | null): void {
        texts.delete(name)
        invalid.delete(name)
        set(value)
      },
      invalid(): void {
        invalid.add(name)
      },
    }
  }

  let ended = false
  /** The server is checking a change: no other keep starts meanwhile. */
  const checking = ref(false)
  onBeforeUnmount(() => {
    ended = true // an answer that comes after the editor went changes nothing
  })
  function end(how: EditorExit | 'blur', value: string, posting?: PostingChange): void {
    if (ended) return
    ended = true
    props.done(how, value, posting)
  }
  /** The change the boxes hold now, or why not (`refused`), or that nothing changed. */
  function outcomeNow():
    { kind: 'refused' } | { kind: 'unchanged' } | { kind: 'change'; form: PostingForm; change: PostingChange } {
    if (facts === null) return { kind: 'unchanged' }
    const read = readBoxes(form, texts)
    if (read.kind === 'refused') {
      for (const name of read.boxes) invalid.add(name)
      refusal.value = FIX_FIRST
      return { kind: 'refused' }
    }
    const outcome = changeOf(facts, read.form)
    if (outcome.kind === 'refused') {
      refusal.value = outcome.message
      return { kind: 'refused' }
    }
    if (outcome.kind === 'unchanged') return { kind: 'unchanged' }
    return { kind: 'change', form: read.form, change: outcome.change }
  }
  /** Keeps the edit (the module's comment): kept, refused here, or asked of the server. */
  function keep(how: EditorExit | 'blur'): KeepTry {
    if (checking.value) return 'checking'
    if (facts === null) {
      end('cancel', props.original)
      return 'kept'
    }
    const now = outcomeNow()
    if (now.kind === 'refused') return 'refused'
    if (now.kind === 'unchanged') {
      end(how, props.original)
      return 'kept'
    }
    const check = props.check
    if (check === undefined) {
      end(how, readsAs(now.form), now.change)
      return 'kept'
    }
    checking.value = true
    refusal.value = null
    const asked = JSON.stringify(now.change)
    const answered = (refused: string | null): void => {
      checking.value = false
      if (ended) return
      if (refused !== null) {
        refusal.value = refused
        hooks.refocus?.()
        return
      }
      const again = outcomeNow()
      // the boxes changed while the server checked: the user keeps again, and the new change is checked
      if (again.kind !== 'change' || JSON.stringify(again.change) !== asked) return
      end(how, readsAs(again.form), again.change)
    }
    check(now.change).then(answered, () => {
      answered(null)
    })
    return 'checking'
  }
  function forget(names: readonly BoxName[]): void {
    for (const name of names) {
      texts.delete(name)
      invalid.delete(name)
    }
    revision.value += 1
  }

  return {
    form,
    invalid,
    refusal,
    checking,
    revision,
    title: facts === null ? props.label : `Posting: ${facts.account}`,
    blocked: blockedText(props.read),
    priceEach: computed(() => priceEachLine(shownNow.value)),
    costEach: computed(() => (facts === null ? null : costEachLine(facts, shownNow.value))),
    auto: computed(() => (facts === null ? null : autoLine(facts, shownNow.value))),
    reads: computed(() => readsAs(shownNow.value)),
    /** What the cell shows while the editor is open: the units as they stand. */
    cellText: computed(() => {
      const units = shownNow.value.units
      return units === null
        ? ''
        : formatAmount(units, form.commodity === null ? 'thousands' : groupingFor(form.commodity))
    }),
    /** A `{per # total}` keeps its total part as a field of its own (only when the cost was written so). */
    showTotal: computed(() => form.cost.form === '{}' && facts?.cost?.form === '{}' && facts.cost.total !== null),
    units: box('units', (v) => (form.units = v)),
    costAmount: box('cost', (v) => (form.cost = { ...form.cost, amount: v })),
    costTotal: box('costTotal', (v) => (form.cost = { ...form.cost, total: v })),
    priceAmount: box('price', (v) => (form.price = { ...form.price, amount: v })),
    costDate: {
      edit(text: string): void {
        texts.set('date', text)
      },
      commit(value: CivilDate | null): void {
        texts.delete('date')
        invalid.delete('date')
        form.cost = { ...form.cost, date: value }
      },
      invalid(): void {
        invalid.add('date')
      },
    },
    /** The Label box's text (A8: compared with what was written). */
    setLabel: (text: string): void => {
      form.cost = { ...form.cost, label: labelOf(text, facts?.cost ?? null) }
    },
    /** Owner, 2026-12-29: "Clear the number (Rec.)": a switch of form empties that part's number boxes. */
    chooseCost: (value: CostForm['form']): void => {
      form.cost = switchCost(form.cost, value)
      forget(['cost', 'costTotal'])
    },
    choosePrice: (value: PriceForm['form']): void => {
      form.price = switchPrice(form.price, value)
      forget(['price'])
    },
    end,
    keep,
  }
}
