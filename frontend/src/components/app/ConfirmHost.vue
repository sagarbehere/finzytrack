<script setup lang="ts">
// The one place questions asked through `useConfirm()` are shown (ADR-0035; S0197): mounted once in the app shell
// (and once in the dev gallery, a separate app). It draws the open question with ConfirmDialog; the action's press
// answers true, every other close (Esc, an outside click, the safe button) false. A second host mounted at the same
// time renders nothing until the first one unmounts.
import { computed, onBeforeUnmount, shallowRef, watch } from 'vue'

import ConfirmDialog from './ConfirmDialog.vue'
import { answerQuestion, claimHost, isShowingHost, openQuestion, releaseHost, type ConfirmOptions } from './useConfirm'

const id = Symbol('ConfirmHost')
claimHost(id)
const owner = computed(() => isShowingHost(id))
onBeforeUnmount(() => {
  releaseHost(id)
})

const question = computed(() => (owner.value ? openQuestion.value : null))
/** The words on screen: the last question's, kept while the dialog closes so it never shows empty. */
const words = shallowRef<ConfirmOptions | null>(null)
watch(question, (q) => {
  if (q !== null) words.value = q.options
})

function setOpen(open: boolean): void {
  const q = question.value
  if (!open && q !== null) answerQuestion(q, false)
}

function confirm(): void {
  const q = question.value
  if (q !== null) answerQuestion(q, true)
}
</script>

<template>
  <ConfirmDialog
    v-if="owner"
    :open="question !== null"
    :title="words?.title ?? ''"
    :body="words?.body ?? ''"
    :safe="words?.safe ?? 'Cancel'"
    :action="words?.action ?? ''"
    :destructive="words?.destructive ?? false"
    @update:open="setOpen"
    @confirm="confirm"
  />
</template>
