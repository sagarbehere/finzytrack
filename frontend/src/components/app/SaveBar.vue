<script setup lang="ts">
// The bottom bar of a draft (S1066, A-transactions TS18; Δ1, R2-D16, R2-D37, R2-T6, J-D6; boards 4, 5, 9; B.2.6: built
// once here and used by Transactions and by Import's I10, its words passed in). Pinned to the window's bottom by its
// page (the page keeps its height free, so it never covers the last row or the footer), shown only while the draft
// has steps. In board 4's order: the draft's one line ("Draft: 3 steps · 42 transactions changed · nothing is saved
// yet", with "3 steps" a button whose popover lists the steps newest first, each with its own Undo, R2-D16), then
// Show changes (when the page offers it), Discard…, Review… and Save with its keys ("Save 42 transactions ⌘S", the
// label the page gives). One status line under it ("Saving…", "Checking the last save…", the unknown outcome's words,
// R2-D21) with an optional action (Open in Activity; a refused save's "Show it", S1074 fix round 5). A control
// that cannot act now is disabled with its reason said on screen (never hover-only, R2-D26) and named by
// `aria-describedby`. S1073: an optional line about the whole draft
// (`notice`, R2-D11's "cannot be saved to this ledger yet"), under the draft's line.
// S1074 fix round 6 (RT6-3, V6-F3; INV-33): the status line holds still while its action is pressed, so the press
// lands on what was pressed even when the press itself changed the words (a press outside an open cell keeps its edit
// first, which changes the draft, and a refused save's words go with a changed draft); and when the action goes while
// it holds the focus, or at the end of a press on it that left the focus on nothing, the focus goes to Save.
import { computed, nextTick, onBeforeUnmount, onMounted, shallowRef, useId, useTemplateRef, watch } from 'vue'

import { Button } from '../ui/button'
import { rovingIndex } from './roving'
import { Popover, PopoverContent, PopoverTrigger } from '../ui/popover'

export interface SaveBarStep {
  readonly id: string
  readonly label: string
  /** Why its Undo is refused now (a later step changed its cells, it is being saved), or null. */
  readonly undo: string | null
}

const props = withDefaults(
  defineProps<{
    /** "Draft" (the bar's name). */
    name?: string
    /** "3 steps" (the Steps button). */
    stepsLabel: string
    /** "42 transactions changed · nothing is saved yet". */
    summary: string
    /** The steps, newest first. */
    steps: readonly SaveBarStep[]
    /** "Save 42 transactions" (J-D6). */
    saveLabel: string
    saveKeys: { readonly text: string; readonly aria: string }
    /** Reasons a control cannot act now (null: it can). */
    saveDisabled?: string | null
    reviewDisabled?: string | null
    discardDisabled?: string | null
    /** The one status line, or null. */
    status?: string | null
    statusTone?: 'muted' | 'warning'
    action?: { readonly label: string; readonly run: () => void } | null
    /** Show changes' state; undefined: the page does not offer it. */
    showChanges?: boolean | undefined
    /** S1067 (A-transactions R2-D8): Show draft only's state; undefined: not offered now (no draft row is hidden). */
    draftOnly?: boolean | undefined
    /** S1073 (A-transactions R2-D11): a line the page says about the whole draft, under the draft's line; or null. */
    notice?: string | null
  }>(),
  {
    name: 'Draft',
    saveDisabled: null,
    reviewDisabled: null,
    discardDisabled: null,
    status: null,
    statusTone: 'muted',
    action: null,
    showChanges: undefined,
    draftOnly: undefined,
    notice: null,
  },
)
const emit = defineEmits<{
  save: []
  review: []
  discard: []
  undo: [id: string]
  toggleChanges: []
  toggleDraftOnly: []
}>()

const uid = useId()
const reasonId = `${uid}-reason`
/** The reasons on screen, once each, after the status. */
const reasons = computed(() => [
  ...new Set([props.saveDisabled, props.reviewDisabled, props.discardDisabled].filter((r) => r !== null)),
])
const describedBy = (reason: string | null) => (reason === null ? undefined : reasonId)
/** ↑ ↓ (and Home, End) move between the steps' Undo buttons (INV-33; round 1, V8): roving focus, one copy. */
function moveInSteps(e: KeyboardEvent): void {
  const list = e.currentTarget instanceof HTMLElement ? e.currentTarget : null
  const items = [...(list?.querySelectorAll<HTMLElement>('button') ?? [])]
  const at = items.findIndex((el) => el === document.activeElement)
  // eslint-disable-next-line ft/keys-through-registry -- native: a list moves on ↑ ↓ Home End (as AddFilter's)
  const to = rovingIndex(at, e.key, items.length)
  const next = to === null ? undefined : items[to]
  if (next === undefined) return
  e.preventDefault()
  next.focus()
}
function act(reason: string | null, run: () => void): void {
  if (reason === null) run()
}

/** The status line as it was when the press on its action began, until the press is over. */
const held = shallowRef<{
  readonly status: string | null
  readonly statusTone: 'muted' | 'warning'
  readonly action: { readonly label: string; readonly run: () => void } | null
} | null>(null)
const line = computed(() => held.value ?? props)
const actionEl = useTemplateRef<{ $el: HTMLElement }>('action')
const saveEl = useTemplateRef<{ $el: HTMLElement }>('save')
let releaseTimer: ReturnType<typeof setTimeout> | undefined
/** A press that begins on the action (seen first, before an open editor's own press-outside rule keeps its edit). */
function onPress(e: PointerEvent): void {
  const el = actionEl.value?.$el
  if (el === undefined || !(e.target instanceof Node) || !el.contains(e.target)) return
  held.value = { status: props.status, statusTone: props.statusTone, action: props.action }
  window.addEventListener('pointerup', release, { capture: true, once: true })
  window.addEventListener('pointercancel', release, { capture: true, once: true })
}
/** After the press's click (a task later), the line as the page says it now. */
function release(): void {
  window.removeEventListener('pointerup', release, { capture: true })
  window.removeEventListener('pointercancel', release, { capture: true })
  clearTimeout(releaseTimer)
  releaseTimer = setTimeout(() => {
    const lost = onAction() || document.activeElement === document.body
    held.value = null
    if (lost) void keepFocus()
  }, 0)
}
const onAction = () => {
  const el = actionEl.value?.$el
  return el !== undefined && el.contains(document.activeElement)
}
/** The action gone from under the focus: the focus goes to Save (INV-33: never on nothing). */
async function keepFocus(): Promise<void> {
  await nextTick()
  const el = actionEl.value?.$el
  if (el !== undefined && document.contains(el)) return
  if (document.activeElement === document.body || document.activeElement === null) saveEl.value?.$el.focus()
}
watch(
  () => line.value.action,
  (now, before) => {
    if (held.value === null && before !== null && now !== before && onAction()) void keepFocus()
  },
  { flush: 'pre' },
)
onMounted(() => {
  window.addEventListener('pointerdown', onPress, true)
})
onBeforeUnmount(() => {
  window.removeEventListener('pointerdown', onPress, true)
  clearTimeout(releaseTimer)
  window.removeEventListener('pointerup', release, { capture: true })
  window.removeEventListener('pointercancel', release, { capture: true })
})
</script>

<template>
  <section
    :aria-label="`${props.name}: ${props.stepsLabel}`"
    class="bg-card shadow-card sticky bottom-0 z-10 flex flex-col gap-1 rounded-t-lg border-t px-3.5 py-2 text-sm"
  >
    <div class="flex flex-wrap items-center gap-2">
      <span class="font-semibold">{{ props.name }}:</span>
      <Popover>
        <PopoverTrigger as-child>
          <Button variant="ghost" size="sm" class="px-1.5 font-medium underline-offset-2 hover:underline">
            {{ props.stepsLabel }}
          </Button>
        </PopoverTrigger>
        <PopoverContent align="start" aria-label="Steps" class="w-96 p-1">
          <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -- delegated: ↑/↓ between the Undo buttons inside -->
          <ol class="flex flex-col" @keydown="moveInSteps">
            <li v-for="s in props.steps" :key="s.id" class="flex items-center gap-2 px-2 py-1">
              <span class="flex-1">{{ s.label }}</span>
              <Button
                variant="outline"
                size="sm"
                :aria-label="`Undo ${s.label}`"
                :aria-disabled="s.undo === null ? undefined : 'true'"
                :aria-describedby="s.undo === null ? undefined : `${uid}-step-${s.id}`"
                class="aria-disabled:opacity-50"
                @click="act(s.undo, () => emit('undo', s.id))"
              >
                Undo
              </Button>
              <span v-if="s.undo !== null" :id="`${uid}-step-${s.id}`" class="sr-only">{{ s.undo }}</span>
            </li>
          </ol>
          <p
            v-for="s in props.steps.filter((x) => x.undo !== null).slice(0, 1)"
            :key="s.id"
            class="text-muted-foreground px-2 py-1 text-xs"
          >
            {{ s.undo }}
          </p>
        </PopoverContent>
      </Popover>
      <span>· {{ props.summary }}</span>
      <span class="ml-auto flex flex-wrap items-center gap-2">
        <Button
          v-if="props.draftOnly !== undefined"
          variant="outline"
          size="sm"
          :aria-pressed="props.draftOnly"
          @click="emit('toggleDraftOnly')"
        >
          Show draft only
        </Button>
        <Button
          v-if="props.showChanges !== undefined"
          variant="outline"
          size="sm"
          :aria-pressed="props.showChanges"
          @click="emit('toggleChanges')"
        >
          Show changes
        </Button>
        <Button
          variant="outline"
          size="sm"
          :aria-disabled="props.discardDisabled === null ? undefined : 'true'"
          :aria-describedby="describedBy(props.discardDisabled)"
          class="aria-disabled:opacity-50"
          @click="act(props.discardDisabled, () => emit('discard'))"
        >
          Discard…
        </Button>
        <Button
          variant="outline"
          size="sm"
          :aria-disabled="props.reviewDisabled === null ? undefined : 'true'"
          :aria-describedby="describedBy(props.reviewDisabled)"
          class="aria-disabled:opacity-50"
          @click="act(props.reviewDisabled, () => emit('review'))"
        >
          Review…
        </Button>
        <Button
          ref="save"
          size="sm"
          :aria-keyshortcuts="props.saveKeys.aria"
          :aria-disabled="props.saveDisabled === null ? undefined : 'true'"
          :aria-describedby="describedBy(props.saveDisabled)"
          class="aria-disabled:opacity-50"
          @click="act(props.saveDisabled, () => emit('save'))"
        >
          {{ props.saveLabel }} <span class="text-xs opacity-80">{{ props.saveKeys.text }}</span>
        </Button>
      </span>
    </div>
    <p v-if="props.notice !== null" data-slot="notice" class="text-muted-foreground">{{ props.notice }}</p>
    <div v-if="line.status !== null || reasons.length > 0" class="flex flex-wrap items-center gap-2">
      <p
        v-if="line.status !== null"
        role="status"
        :class="line.statusTone === 'warning' ? 'text-notice-warning-foreground font-medium' : 'text-muted-foreground'"
      >
        {{ line.status }}
      </p>
      <p v-if="reasons.length > 0" :id="reasonId" class="text-muted-foreground">{{ reasons.join(' ') }}</p>
      <Button v-if="line.action !== null" ref="action" variant="link" size="sm" class="px-0" @click="line.action.run()">
        {{ line.action.label }}
      </Button>
    </div>
  </section>
</template>
