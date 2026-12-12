<script setup lang="ts">
// The account field (S0241, BL-0420; A-transactions.md Part B, B.1.9; L9-08, L9-09, CAP-UI-PICKERS; INV-15): the
// vendored shadcn-vue `combobox` (components/ui/combobox) on Reka's Combobox, over the accounts catalog
// (`catalog/accounts.ts`). A button shows the account held (else the placeholder); it opens a popup with a search box
// and the list, virtualized (Reka's `ComboboxVirtualizer`, TanStack Virtual) inside a plain scroll element: Reka's
// `ComboboxViewport` adds an inline `<style>`, which the CSP refuses.
// - **Existing accounts only** (INV-15): typing filters the declared accounts (`choices.ts`); the typed text is never
//   the value, and a pick is accepted only when it is one of the options shown. With no match the list says "No account
//   matches “xyz”." and Enter picks nothing. The first match is highlighted as one types, so Enter picks it.
// - `use` (required, S0245): `filter` offers every declared account, a closed one marked "closed", and every parent
//   `accounts.list` answers (`declared: false`), drawn "Expenses (and sub-accounts)"; the popup says a pick includes
//   sub-accounts. `posting` never offers a parent (INV-15); its `openOn` (a posting's date) keeps only the accounts
//   open then, plus the value held, marked. The owner's decision (2026-12-05): "Parents in the list (Recommended)".
// - Keys (B.1.9, INV-33): Enter, Space, ↓ or Alt+↓ on the button opens it with focus in the search box; ↑/↓ move; Home
//   and End go to the list's ends (ours, S0245: Reka's stop at the last option drawn in a long list). ↑/↓ are Reka's:
//   they move among the options drawn (the visible ones and 12 beyond each edge), so a press that comes before the
//   list has drawn the next option does nothing: faster than a person types or a key repeats while the page draws,
//   but on a page stalled about 350 ms or more a held ↑ or ↓ can lose presses (only the press is lost) (S0285);
//   Nothing is highlighted until the user moves or types, however the popup was opened; the option a key moved to is
//   held until the user's next act, so a highlight Reka or we ask for a frame later never undoes it (S0287);
//   the search box names only an option drawn and highlighted: a scroll that takes the highlighted option out of
//   the drawn window leaves it naming none (`drawnHighlight.ts`, S0302, BL-0506);
//   Enter picks; Esc closes and focus returns to the button; Tab and Shift+Tab move between the popup's own controls
//   (the search box, "Try again"), and past them close it and move on from the button, as if it had never opened
//   (the popup is drawn in the popup layer, elsewhere in the page).
// - The catalog's read is the field's: "Loading accounts…", or "Could not read the accounts." with Try again (the
//   query keeps its error as state, never a toast); opening the field again after a failed read reads again.
// - Drawn in the popup layer of its landmark or dialog (`popupLayer.ts`, L9.M-6), in place when there is none.
// Names are ledger text, drawn as text; a long one is cut short with the whole name as the option's title.
import { ChevronDown } from '@lucide/vue'
import { ComboboxContent, ComboboxPortal, ComboboxVirtualizer, type AcceptableValue } from 'reka-ui'
import { computed, nextTick, ref, shallowRef, useId } from 'vue'

import { useAccounts } from '../../../catalog/accounts'
import type { CivilDate } from '../../../domain/brands'
import { Button } from '../../ui/button'
import {
  Combobox,
  ComboboxAnchor,
  ComboboxEmpty,
  ComboboxInput,
  ComboboxItem,
  ComboboxTrigger,
} from '../../ui/combobox'
import { usePopupLayer } from '../popupLayer'
import { accountChoices, noMatchText, type ChoiceMark } from './choices'
import { useDrawnHighlight } from './drawnHighlight'
import { tabbableBeside, tabbableWithin } from './focusOrder'
import HighlightFirst from './HighlightFirst.vue'

const props = defineProps<{
  /** The workspace whose accounts are offered (the route's `ws`). */
  ws: string
  modelValue: string | null
  /** What the field is for, in the button's name: "Account". */
  label: string
  /** The button's text while no account is held. */
  placeholder?: string
  /** What a pick sets: a filter (with sub-accounts; parents offered) or a posting's account (never a parent, INV-15). */
  use: 'filter' | 'posting'
  /** A posting's date: only the accounts open then (ignored by a filter's field). */
  openOn?: CivilDate
}>()
const emit = defineEmits<{ 'update:modelValue': [name: string] }>()

const accounts = useAccounts(() => props.ws)
const open = ref(false)
const search = ref('')
const scroller = shallowRef<HTMLElement | null>(null)
const trigger = shallowRef<HTMLElement | null>(null)
const content = shallowRef<HTMLElement | null>(null)
const ends = shallowRef<InstanceType<typeof HighlightFirst> | null>(null)
/** The search box names only an option drawn and highlighted (S0302, BL-0506: never one scrolled out of the page). */
const active = useDrawnHighlight(scroller)
const uid = useId()
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)

const choices = computed(() =>
  accountChoices(
    accounts.data.value ?? [],
    props.use === 'filter'
      ? { use: 'filter', search: search.value }
      : { use: 'posting', search: search.value, openOn: props.openOn, held: props.modelValue },
  ),
)
const names = computed(() => choices.value.map((c) => c.name))
/** The list is drawn (the accounts are read): the search box controls it. */
const listShown = computed(() => !accounts.isPending.value && !accounts.isError.value)
const marks = computed(() => new Map<string, ChoiceMark | null>(choices.value.map((c) => [c.name, c.mark])))
const parents = computed(() => new Set(choices.value.filter((c) => c.parent).map((c) => c.name)))
const text = computed(() => props.modelValue ?? props.placeholder ?? 'Choose an account')
/** The popup is a dialog (it holds the search box and the list; the list inside is the listbox): Reka's listbox role
 * and its listbox-only attributes are replaced (the content passes these on to the element it draws). */
const AS_DIALOG = { role: 'dialog', 'aria-orientation': undefined, 'aria-multiselectable': undefined } as object

function setOpen(next: boolean): void {
  open.value = next
  // each opening starts from an empty search
  if (next) search.value = ''
  // opening the field after a failed read reads again (fix round 1, F1): the user asks for the list, as Try again does
  if (next && accounts.isError.value) void accounts.refetch()
}
function onPick(value: AcceptableValue): void {
  // only an option shown is a value: never the typed text, never a name the list no longer has (INV-15)
  if (typeof value !== 'string' || !names.value.includes(value)) return
  emit('update:modelValue', value)
}
function onTriggerKey(e: KeyboardEvent): void {
  // eslint-disable-next-line ft/keys-through-registry -- native: a combobox opens on ↓
  if (e.key !== 'ArrowDown' || e.ctrlKey || e.metaKey || e.shiftKey) return
  e.preventDefault()
  setOpen(true)
}
/** Try again: the read again, and focus back in the search box (the button leaves once the list is read). */
function retry(): void {
  void accounts.refetch()
  content.value?.querySelector<HTMLElement>('input[role="combobox"]')?.focus()
}
/** Tab and Shift+Tab move between the popup's own controls (the search box, "Try again"); from its last (first)
 * one they leave the popup as if it had never opened: focus moves on from the button (fix round 1, F1). */
function onContentKey(e: KeyboardEvent): void {
  // S0287: after Reka has moved the highlight on ↑ or ↓, it is held until the user's next act (`HighlightFirst`)
  // eslint-disable-next-line ft/keys-through-registry -- native: a combobox’s list moves on ↑ ↓
  if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && !e.isComposing) ends.value?.holdCurrent()
  // eslint-disable-next-line ft/keys-through-registry -- native: Tab leaves a combobox’s popup
  if (e.key !== 'Tab' || e.altKey || e.ctrlKey || e.metaKey) return
  // eslint-disable-next-line ft/keys-through-registry -- native: Shift+Tab leaves it backwards
  const side = e.shiftKey ? 'before' : 'after'
  const at = e.target instanceof HTMLElement ? e.target : null
  const box = content.value
  // inside the popup: the browser's own Tab (the popup's controls are in its order)
  if (box !== null && at !== null && tabbableWithin(box, at, side) !== null) return
  e.preventDefault()
  const from = trigger.value
  const next = from === null ? null : tabbableBeside(from, side)
  setOpen(false)
  void nextTick(() => {
    ;(next ?? from)?.focus()
  })
}
/** Home and End go to the list's ends (`HighlightFirst.toEnd`), before Reka's own handling sees them (S0245). Any
 * other key ends a Home or End still holding its end, so the later key is never undone by it (fix round 1). While the
 * accounts load, or when nothing matches, the keys are not taken (there is no list to go through). Every key first
 * ends the highlight's hold (S0287): what the key does is the user's act. */
function onEndsKey(e: KeyboardEvent): void {
  ends.value?.release()
  // eslint-disable-next-line ft/keys-through-registry -- native: Home and End go to a combobox list’s ends
  const end = (e.key === 'Home' || e.key === 'End') && !e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey
  const shown = e.target instanceof HTMLInputElement && listShown.value && names.value.length > 0
  const list = scroller.value
  const highlighter = ends.value
  if (!end || !shown || list === null || highlighter === null) {
    ends.value?.cancelEnd()
    return
  }
  e.preventDefault()
  e.stopPropagation()
  // eslint-disable-next-line ft/keys-through-registry -- native: Home or End
  highlighter.toEnd(e.key === 'Home' ? 'first' : 'last', list)
}
function onTriggerRef(el: unknown): void {
  // the button the trigger renders (as-child): Vue gives the component; its root element is the button
  const node = (el as { $el?: unknown } | null)?.$el ?? el
  trigger.value = node instanceof HTMLElement ? node : null
}
</script>

<template>
  <Combobox
    :model-value="props.modelValue"
    :open="open"
    ignore-filter
    :reset-search-term-on-blur="false"
    :reset-search-term-on-select="false"
    @update:model-value="onPick"
    @update:open="setOpen"
  >
    <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -- delegated: ↓ on the button inside -->
    <span class="contents" @keydown="onTriggerKey">
      <ComboboxAnchor as-child class="w-auto">
        <ComboboxTrigger as-child>
          <Button
            :ref="onTriggerRef"
            variant="outline"
            size="sm"
            class="max-w-full justify-between font-normal"
            :aria-label="`${props.label}: ${text}`"
            aria-haspopup="dialog"
          >
            <span class="truncate">{{ text }}</span>
            <ChevronDown aria-hidden="true" class="opacity-60" />
          </Button>
        </ComboboxTrigger>
      </ComboboxAnchor>
    </span>
    <ComboboxPortal v-bind="target === null ? { disabled: true } : { to: target }">
      <!-- A dialog that holds the search box and the list (role="listbox" on the list itself: a listbox may hold only
           options, so Reka's role on the popup, with its listbox-only attributes, is replaced) -->
      <ComboboxContent
        position="popper"
        align="start"
        :side-offset="4"
        :aria-label="`Choose an account (${props.label})`"
        v-bind="AS_DIALOG"
        class="bg-popover text-popover-foreground z-50 w-96 max-w-[calc(100vw-2rem)] overflow-hidden rounded-md border shadow-md outline-none"
      >
        <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -- delegated: Tab from inside -->
        <div ref="content" class="contents" @keydown="onContentKey" @keydown.capture="onEndsKey">
          <ComboboxInput
            v-model="search"
            :aria-label="`Search accounts (${props.label})`"
            :aria-controls="listShown ? `${uid}-list` : `${uid}-state`"
            :aria-activedescendant="active"
            placeholder="Search accounts…"
            :aria-describedby="props.use === 'filter' ? `${uid}-subtree` : undefined"
          />
          <p v-if="props.use === 'filter'" :id="`${uid}-subtree`" class="text-muted-foreground px-3 pt-2 text-xs">
            Includes sub-accounts.
          </p>
          <p v-if="!listShown && !accounts.isError.value" :id="`${uid}-state`" role="status" class="px-3 py-4 text-sm">
            Loading accounts…
          </p>
          <div
            v-else-if="accounts.isError.value"
            :id="`${uid}-state`"
            role="alert"
            class="flex flex-col items-start gap-2 px-3 py-3 text-sm"
          >
            Could not read the accounts.
            <Button variant="outline" size="sm" @click="retry">Try again</Button>
          </div>
          <template v-else>
            <ComboboxEmpty v-if="names.length === 0" class="px-3 py-4 text-left">
              {{ search === '' ? 'There are no accounts to choose.' : noMatchText(search) }}
            </ComboboxEmpty>
            <div
              :id="`${uid}-list`"
              ref="scroller"
              role="listbox"
              aria-label="Accounts"
              class="relative max-h-[300px] scroll-py-1 overflow-x-hidden overflow-y-auto p-1"
            >
              <HighlightFirst ref="ends" :watch-key="search" :count="names.length" :scroller="scroller">
                <ComboboxVirtualizer
                  v-slot="{ option }"
                  :options="names"
                  :estimate-size="32"
                  :text-content="(name: AcceptableValue) => String(name).toLowerCase()"
                >
                  <ComboboxItem :value="option" class="w-full">
                    <!-- a parent: its name cut short when long, the words kept whole ("Expenses (and sub-accounts)") -->
                    <span
                      class="min-w-0 truncate"
                      :class="{ 'flex-1': !parents.has(String(option)) }"
                      :title="String(option)"
                      >{{ option }}</span
                    >
                    <span
                      v-if="parents.has(String(option))"
                      class="text-muted-foreground flex-1 shrink-0 whitespace-pre"
                      >{{ ' (and sub-accounts)' }}</span
                    >
                    <template v-if="marks.get(String(option))">
                      <!-- read as "Assets:Old Savings, closed" -->
                      <span class="sr-only">, </span>
                      <span class="text-muted-foreground shrink-0 rounded border px-1 text-[11px] leading-4">{{
                        marks.get(String(option))
                      }}</span>
                    </template>
                  </ComboboxItem>
                </ComboboxVirtualizer>
              </HighlightFirst>
            </div>
          </template>
        </div>
      </ComboboxContent>
    </ComboboxPortal>
  </Combobox>
</template>
