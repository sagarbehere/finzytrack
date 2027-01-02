<script setup lang="ts">
// Keeps a fault in one tab's dashboard to itself (S2538; the owner, 2026-12-31: "one broke dashboard or widget should
// never take down the rest"). A component inside that throws while it is set up, drawn or updated, or in a watcher,
// gives way to an error in its place; the tabs, the picker and every other dashboard are outside, and go on. Each fault
// is in the window's log. Try again draws the content anew. An error of a press (an event handler's) drew nothing
// wrong, so it goes on to the app's own error path and the dashboard stays.
import { onErrorCaptured, ref, shallowRef } from 'vue'

import { UNEXPECTED } from '../../components/app/errorFacts'
import ErrorState from '../../components/app/ErrorState.vue'
import { nowMs } from '../../platform/clock'

/** Vue's word for an event handler's error: in a shipped build, its number. */
const OF_A_PRESS = /event handler$|#runtime-[56]$/

const fault = shallowRef<{ readonly at: number } | null>(null)
const turn = ref(0)
onErrorCaptured((thrown, _instance, info) => {
  if (OF_A_PRESS.test(info)) return undefined
  console.error('A dashboard could not be drawn.', thrown)
  fault.value = { at: nowMs() }
  return false
})
function again(): void {
  turn.value += 1
  fault.value = null
}
const facts = {
  ...UNEXPECTED,
  message: 'This dashboard could not be drawn.',
  nextStep: 'Your other dashboards still work. Try again; if it happens again, copy the diagnostics to report it.',
  retryable: true,
}
</script>

<template>
  <ErrorState v-if="fault" :error="facts" :at="fault.at" @retry="again" />
  <div v-else :key="turn" class="contents"><slot /></div>
</template>
