<script setup lang="ts">
// ProposalReview (S0264, S-U2 U2-8; Part A "ProposalReview", D8; board 4; shared-layer §6): a save shown before it
// happens, when it needs a look, or on request (Review…). DialogShell over ChangeView (the proposal's look):
// - the title "Review before saving", then one line per reason it opened, then the plan's own warnings (a large file);
// - **focus starts on the transaction table** (or the open tab when the plan lists no entries), so a reflex Enter saves
//   nothing; **⌘S does nothing while it is open** (it is stopped before any page sees it, and the browser's own Save
//   too); only ⌘↵ or a press of the button saves;
// - the footer: the outcome when there is one, then Cancel (Esc), Preview again (stale, or after a refusal), and the
//   primary "Save ⌘↵" or "Save with N warnings ⌘↵" (one acknowledgement covers every warning, ADR-0067);
// - **Saving…**: the button disabled; Esc, Cancel and an outside click do nothing until the answer (ADR-0063); while
//   Preview again runs, Cancel closes the dialog and the late plan is dropped;
// - **Stale**: "The ledger changed since this preview. Nothing was saved." with Preview again (primary);
// - **Not saved**: the registry's reason and next step, "Your ledger files are safe." when the server says `data_safe`;
//   Save stays only when the refusal may pass (`retryable`), else it is disabled and the reason stands under it;
// - **Cannot tell**: "Finzytrack cannot tell whether this change was saved." with Open in Activity, and no Save (a retry
//   could save it twice). Never "Not saved" for an outcome not known (INV-22). The plan is held: the next Save opens
//   the dialog on it with "Checking the last save…", then tells Saved, Not saved or stale; while the server's last
//   word is that the first save still runs, "Your last save is still running." under it (the plan re-sent about every
//   second); while the last re-send had no answer about the plan, "Still checking your last save." with the refusal's
//   or failure's reason (fix round 4) and, in place of its next step, "Finzytrack keeps checking." (round 5); Close keeps the hold (fix round 2). When the server still cannot
//   tell, the review of the new plan opens with "Check Activity before saving again." and Open in Activity, and saves
//   only on a press (owner, 2026-12-08).
// After an answer, focus moves to the state's next step (Preview again, Open in Activity), since the button that had it
// is disabled; after Preview again, and after a refusal that may pass, to the table, so a reflex Enter never saves (fix
// round 1, verifier V6). Every ledger text is drawn as text (INV-09).
// S0280 (U2-10): an undo's flow draws the Undo preview in Undo's words (`flowWords`: "Undo preview", "Undo ⌘↵",
// "Undo with 1 warning ⌘↵", "Undoing…", "Not undone.", "Nothing was undone.", "Finzytrack cannot tell whether this
// change was undone."), with the line "Undo “<summary>” (<who>, <when>)" under the title (board 5).
// S1027 (the UX red team's UX-4, UX-7, UX-15, UX-17): once the outcome is known or lost the title says it ("Cannot
// tell whether it was saved", "Not saved", "Not undone"), never "Review before saving" or "Undo preview" after the act; the
// link to a change's own page reads "Open the change" ("Open in Activity" only for the list); the dialog widens on a
// wide window so the amounts show; ChangeView's strip names the flow's verb, with no heading when a why-line above says
// it breaks a balance; the button counts the plan's transactions ("Save 3 transactions, 1 warning ⌘↵").
import { computed, nextTick, onBeforeUnmount, useId, useTemplateRef, watch } from 'vue'

import ChangeView from '../../components/app/change/ChangeView.vue'
import DialogShell from '../../components/app/DialogShell.vue'
import { KEYS } from '../../components/app/keyActions'
import { pressIs } from '../../components/app/keyGroups'
import { Button } from '../../components/ui/button'
import type { UndoProposal } from '../../api/schemas'
import { useTimeZone } from '../../components/app/timeZone'
import {
  CHECK_ACTIVITY,
  FILES_SAFE,
  flowWords,
  KEEPS_CHECKING,
  LAST_CANNOT_TELL,
  STILL_CHECKING,
  STILL_RUNNING,
  saveKey,
  shownOfProposal,
  warningCount,
} from './reviewWords'
import { undoingLine } from './undoWords'
import type { Heard } from './proposalMachine'
import { activityLink, type ProposalFlow } from './useProposal'

const props = defineProps<{
  flow: ProposalFlow
  /** An undo's flow: the change its plan undoes (the line under the title). */
  undoing?: UndoProposal['undoing'] | null
}>()

const words = computed(() => flowWords(props.flow.kind))
const zone = useTimeZone()()
const undoLine = computed(() => (props.undoing == null ? null : undoingLine(props.undoing, zone)))

const state = computed(() => props.flow.state.value)
const open = computed(() => props.flow.open.value)
const shown = computed(() => (state.value.tag === 'idle' ? null : state.value.shown))
const change = computed(() => (shown.value === null ? null : shownOfProposal(shown.value.proposal)))
const reasons = computed(() => (shown.value?.reasons ?? []).map((r) => words.value.reason(r)))
/** A save in flight: Esc, Cancel and an outside click do nothing (Preview again may be cancelled). A check of a held
 * plan may be closed: the hold stays, and the next Save asks again (fix round 2, owner 2026-12-08). */
const busy = computed(() => state.value.tag === 'applying')
/** The held plan a review warns about (its last save cannot be told). */
const unsure = computed(() =>
  state.value.tag === 'proposing' || state.value.tag === 'reviewing' ? state.value.unsure : null,
)
const warnings = computed(() => (shown.value === null ? 0 : warningCount(shown.value.proposal)))
/** The plan's count of transactions (null: it lists none). */
const transactions = computed(() => shown.value?.proposal.entries?.length ?? null)
/** The dialog's title: the flow's while nothing has happened, the outcome's once it is known or lost (UX-4). */
const title = computed(() => {
  switch (state.value.tag) {
    case 'unknown':
      return words.value.outcomeTitle.unknown
    case 'notSaved':
    case 'stale':
      return words.value.outcomeTitle.notDone
    case 'checking':
      return words.value.outcomeTitle.checking
    default:
      return words.value.title
  }
})
/** A why-line above says the plan breaks a reconciled balance (the strip then needs no heading, UX-15). */
const breaksSaid = computed(() => (shown.value?.reasons ?? []).some((r) => r.kind === 'breaks'))
const key = computed(() => saveKey(props.flow.apple))

/** The lines under "Checking the last save…": what the check last heard (fix round 4, verifier round 4, F2). A lost
 * answer's or refusal's reason is said, never its next step: "Finzytrack keeps checking." stands in for every one,
 * client or server (round 5, V5-F1), since a restart or reload would drop the hold and the check re-sends by itself. */
function checkLines(heard: Heard | null): string[] {
  if (heard === null) return []
  if (heard.kind === 'running') return [STILL_RUNNING]
  return [STILL_CHECKING, ...(heard.error === null ? [] : [heard.error.message]), KEEPS_CHECKING]
}

/** The footer's outcome block: a title and its lines. */
const outcome = computed((): { title: string; lines: string[] } | null => {
  const s = state.value
  switch (s.tag) {
    case 'checking':
      return { title: 'Checking the last save…', lines: checkLines(s.heard) }
    case 'proposing':
    case 'reviewing':
      if (s.unsure !== null) return { title: LAST_CANNOT_TELL, lines: [CHECK_ACTIVITY] }
      return s.tag === 'proposing' && s.shown !== null ? { title: 'Previewing again…', lines: [] } : null
    case 'stale':
      return { title: words.value.stale(s.error), lines: [s.error.nextStep] }
    case 'notSaved':
      return {
        title: words.value.notDone,
        lines: [
          words.value.notDoneReason(s.error),
          ...(s.error?.dataSafe === true ? [FILES_SAFE] : []),
          ...(s.error === null ? [] : [s.error.nextStep]),
        ],
      }
    case 'unknown':
      return {
        title: words.value.cannotTell,
        lines: [words.value.cannotTellLine],
      }
    default:
      return null
  }
})
/** Where the outcome's link goes, and its words: the change's own page ("Open the change"), or the list. */
const unknownLink = computed(() => {
  const s = state.value
  // an undo whose own change is not named: the change it undoes, whose page says whether it is undone
  const undone = props.flow.kind === 'undo' ? (props.undoing?.change_id ?? null) : null
  const [ws, id] =
    s.tag === 'unknown'
      ? [s.shown.ws, s.changeId ?? undone]
      : unsure.value === null
        ? [null, null]
        : [unsure.value.shown.ws, unsure.value.changeId]
  if (ws === null) return null
  return { to: activityLink(ws, id), label: id === null ? 'Open in Activity' : 'Open the change' }
})
const offersSave = computed(() => ['reviewing', 'applying', 'notSaved', 'proposing'].includes(state.value.tag))
const canSave = computed(
  () => state.value.tag === 'reviewing' || (state.value.tag === 'notSaved' && state.value.canRetry),
)
const offersPreview = computed(() => state.value.tag === 'stale' || state.value.tag === 'notSaved')

const view = useTemplateRef<{ focusTarget: () => HTMLElement | null }>('view')
const footer = useTemplateRef<HTMLElement>('footer')
const nextId = `${useId()}-next`
const nextStep = () => footer.value?.querySelector<HTMLElement>(`[id="${nextId}"]`) ?? null
/** Where focus goes: the table while the plan is reviewed, else the state's next step (Preview again, Open in
 * Activity), else the table. Save is never a next step, so a refusal that may pass, which has none, puts focus on the
 * table: a reflex Enter never saves (fix round 1, verifier V6). */
const startFocus = () =>
  state.value.tag === 'reviewing' || state.value.tag === 'proposing'
    ? (view.value?.focusTarget() ?? null)
    : (nextStep() ?? view.value?.focusTarget() ?? null)

function onOpen(value: boolean): void {
  if (!value) props.flow.cancel()
}

// When the dialog opens, DialogShell puts focus at `startFocus` (its `initialFocus`). While it stays open, an answer
// disables or removes the button that had focus: focus moves to the state's next step (after Preview again, the table).
watch(
  () => [state.value.tag, open.value] as const,
  async ([tag, now], [, was]) => {
    if (!now || !was || tag === 'applying' || tag === 'checking') return
    await nextTick()
    startFocus()?.focus()
  },
)

/** ⌘S is swallowed while open; ⌘↵ saves (the machine decides whether it may). Caught before any page's listener.
 * Both are the key registry's (`KEYS.review`): the swallow takes what a page's ⌘S would run on. */
function onKey(e: KeyboardEvent): void {
  if (!open.value) return
  const apple = props.flow.apple
  if (pressIs(KEYS.review.hold_save, e, apple)) {
    e.preventDefault()
    e.stopPropagation()
  } else if (pressIs(KEYS.review.confirm, e, apple)) {
    e.preventDefault()
    e.stopPropagation()
    // a held key repeats: only a fresh press saves (fix round 1, red team RT-4)
    if (!e.repeat) props.flow.confirm()
  }
}
// Listening only while open (S0280): the shell mounts the Undo preview for good (`UndoHost`), and the shell keeps one
// window key listener while no dialog is open (L8-29).
watch(
  open,
  (now) => {
    if (now) window.addEventListener('keydown', onKey, true)
    else window.removeEventListener('keydown', onKey, true)
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey, true)
})
</script>

<template>
  <DialogShell :open="open" :title="title" wide="table" :busy="busy" :initial-focus="startFocus" @update:open="onOpen">
    <template v-if="shown !== null && change !== null">
      <p v-if="undoLine !== null" class="text-muted-foreground text-sm [overflow-wrap:anywhere]">{{ undoLine }}</p>
      <ul v-if="reasons.length > 0" class="flex flex-col gap-0.5 text-sm font-semibold">
        <li v-for="line in reasons" :key="line">{{ line }}</li>
      </ul>
      <p
        v-for="(w, i) in shown.proposal.warnings"
        :key="i"
        class="text-muted-foreground text-sm [overflow-wrap:anywhere]"
      >
        {{ w }}
      </p>
      <ChangeView
        ref="view"
        :change="change"
        outcome="proposed"
        :verb="props.flow.kind"
        :said-above="breaksSaid"
        :read-key="shown.proposal.plan_id"
      />
    </template>
    <template #footer>
      <div ref="footer" class="flex w-full flex-col gap-3">
        <div v-if="outcome !== null" role="status" aria-live="polite" class="flex flex-col gap-0.5 text-sm">
          <p class="font-semibold">{{ outcome.title }}</p>
          <p v-for="line in outcome.lines" :key="line" class="[overflow-wrap:anywhere]">{{ line }}</p>
          <p v-if="unknownLink !== null">
            <RouterLink
              :id="nextId"
              :to="unknownLink.to"
              tabindex="0"
              class="underline underline-offset-2"
              @click="props.flow.cancel()"
              >{{ unknownLink.label }}</RouterLink
            >
          </p>
        </div>
        <div class="flex flex-wrap justify-end gap-2">
          <Button variant="outline" :disabled="busy" @click="props.flow.cancel()">
            {{ state.tag === 'unknown' || state.tag === 'checking' ? 'Close' : 'Cancel' }}
          </Button>
          <Button
            v-if="offersPreview"
            :id="state.tag === 'stale' || !canSave ? nextId : undefined"
            :variant="state.tag === 'stale' || !canSave ? 'default' : 'outline'"
            @click="props.flow.previewAgain()"
          >
            Preview again
          </Button>
          <Button v-if="offersSave" :disabled="!canSave" @click="props.flow.confirm()">
            <template v-if="state.tag === 'applying'">{{ words.busy }}</template>
            <template v-else>
              {{ words.action(warnings, transactions) }} <span class="text-xs opacity-80">{{ key }}</span>
            </template>
          </Button>
        </div>
      </div>
    </template>
  </DialogShell>
</template>
