<script setup lang="ts">
// A money field (BL-0360's money half, S1051; visual-language §9 "Money in fields (F5c)"; ADR-0023 and its amendment
// of 2026-12-01; INV-06): right-aligned tabular figures. While the user edits, the box shows exactly what was typed
// (`edit` tells the page each text, so a form can check it live once its error shows, F2). On leaving the box or on
// Enter the text is read by the one parser (`parseTypedAmount`: `.` is the decimal mark, a comma only a separator in
// well-formed groups, a pasted grouped number accepted) and reported once: `commit` with the exact Money (a decimal
// string, never a float; null for an empty box), then the box shows it grouped; or `invalid` with the text, which stays
// in the box so the user can correct it. When the box holds no text of the user's it shows `value` through the one formatter,
// grouped by `currency` (lakh and crore for INR, NPR, PKR, BDT, LKR, thousands for the rest; a quantity by its
// `priceCurrency` when given), with no grouping while no currency is chosen; the digits after the point as written. A
// new value or currency from the page shows unless the box holds the user's own text; `revision` always shows it.
// The page keeps the value and the message. In a `FormField` bind the slot's `attrs`: the id, description, invalid and
// required marks, `readonly` and `disabled` go to the box, its look class merged over the box's own. No `maxlength`: a browser cuts
// a pasted text silently, and a cut number is another number; the parser's cap refuses a long text instead. Stated
// limit (S1051 V6): the cap counts the shown separators too, so a value of more than about 48 integer digits is shown
// but cannot be edited (its grouped text is over 64 characters, refused when read back).
import { cn } from 'cn'
import { computed, ref, useAttrs, useTemplateRef, watch } from 'vue'

import { formatAmount, groupingFor } from '../../domain/format'
import { parseTypedAmount, type Money } from '../../domain/money'

defineOptions({ inheritAttrs: false })

const props = withDefaults(
  defineProps<{
    /** The amount shown; null for an empty box. */
    value: Money | null
    /** The box's accessible name when no FormField's label names it (a cell's editor names its column). */
    label?: string | null
    /** The amount's currency or commodity: how it is grouped. Null before one is chosen: no grouping. */
    currency: string | null
    /** For a quantity (a share count, fund units): the currency its price is in, which groups it (ADR-0023). */
    priceCurrency?: string | null
    /** The page found the last entry wrong: the box is marked (`aria-invalid`, a red edge). */
    invalid?: boolean
    /** The id of the element that says why (the page's message), for `aria-describedby`. */
    describedBy?: string | null
    /** Bumped by the page whenever it applies or chooses something: the box shows `value` again, whatever it holds. */
    revision?: number
  }>(),
  { label: null, priceCurrency: null, invalid: false, describedBy: null, revision: 0 },
)
const emit = defineEmits<{ commit: [value: Money | null]; invalid: [text: string]; edit: [text: string] }>()

const attrs = useAttrs()
const box = useTemplateRef<HTMLInputElement>('box')

function shown(value: Money | null): string {
  if (value === null) return ''
  const grouping = props.currency === null ? 'none' : groupingFor(props.currency, props.priceCurrency ?? undefined)
  return formatAmount(value, grouping)
}

// The box owns its text (S1051 fix round 2: one rule in place of two flags). `lastShown` is the text it last took from
// the page or wrote after a good read; the box is dirty while its text differs from it. A new value or currency from
// the page replaces the text only when the box is clean, so a typed or refused entry is never wiped by it; a
// `revision` bump always replaces it. `lastRead` is the text last read, so Enter and the `change` a browser may send
// after it read one entry once.
const text = ref(shown(props.value))
let lastShown = text.value
let lastRead = text.value
/** The value `lastShown` shows: what Enter on a clean box reports, exactly (S1051 round 3: never the shown text read
 * again, which would drop a written `-0.00` sign or refuse a value longer than the cap). */
let lastValue = props.value
/** A value settled in the box (the page's, or one read): its text becomes clean. */
function show(value: Money | null): void {
  text.value = shown(value)
  lastShown = text.value
  lastRead = text.value
  lastValue = value
}
watch([() => props.value, () => props.currency, () => props.priceCurrency], () => {
  if (text.value === lastShown) show(props.value)
})
watch(
  () => props.revision,
  () => {
    show(props.value)
  },
)

/** A FormField's look (read-only, disabled), merged over the box's own. */
const lookClass = computed(() => (typeof attrs['class'] === 'string' ? attrs['class'] : undefined))
/** The box's attributes: a FormField's id, description, marks, `readonly` and `disabled`. */
const boxAttrs = computed((): Record<string, unknown> => {
  const rest = Object.fromEntries(Object.entries(attrs).filter(([key]) => key !== 'class'))
  const described = [rest['aria-describedby'], props.describedBy].filter((v) => typeof v === 'string' && v !== '')
  return {
    ...rest,
    'aria-invalid':
      props.invalid || rest['aria-invalid'] === 'true' || rest['aria-invalid'] === true ? 'true' : undefined,
    'aria-describedby': described.length > 0 ? described.join(' ') : undefined,
  }
})

function onInput(): void {
  emit('edit', text.value)
}

/** Reads the box: an empty box is null, else the parser's Money (the text then shows it, clean), or the text is
 * refused and kept as typed (dirty, so the page does not replace it). */
function read(): void {
  if (text.value === lastShown) {
    // a clean box: the value it shows, as it was given
    lastRead = text.value
    emit('commit', lastValue)
    return
  }
  lastRead = text.value
  if (text.value.trim() === '') {
    show(null)
    emit('commit', null)
    return
  }
  const amount = parseTypedAmount(text.value)
  if (amount === null) {
    emit('invalid', text.value)
    return
  }
  show(amount)
  emit('commit', amount)
}
/** The browser's `change` (on leaving the box with a changed text): read it, unless Enter already read this text. */
function onChange(): void {
  if (text.value !== lastRead) read()
}

function onKey(e: KeyboardEvent): void {
  // eslint-disable-next-line ft/keys-through-registry -- native: Enter in a one-line field submits it
  if (e.key !== 'Enter' || e.isComposing) return
  // in a form the form's own Enter submits it after this (F9a); alone, the field takes the key
  if (box.value?.form === null) e.preventDefault()
  read()
}
</script>

<template>
  <input
    ref="box"
    v-model="text"
    v-bind="boxAttrs"
    type="text"
    autocomplete="off"
    spellcheck="false"
    data-slot="ft-money-input"
    :aria-label="props.label ?? undefined"
    :class="
      cn(
        'border-input bg-card placeholder:text-muted-foreground h-9 w-full min-w-0 rounded-md border px-3 py-1 text-right text-sm tabular-nums shadow-xs outline-none disabled:cursor-not-allowed',
        'focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:ring-3',
        'aria-invalid:border-destructive aria-invalid:ring-destructive/20 dark:aria-invalid:ring-destructive/40',
        lookClass,
      )
    "
    @input="onInput"
    @change="onChange"
    @keydown="onKey"
  />
</template>
