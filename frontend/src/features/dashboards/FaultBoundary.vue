<script setup lang="ts">
// Keeps a fault in one tab's dashboard to itself (S2538; the owner, 2026-12-31: "one broke dashboard or widget should
// never take down the rest"). A component inside that throws while it is set up, drawn or updated, or in a watcher,
// gives way to an error in its place; the tabs, the picker and every other dashboard are outside, and go on. Each fault
// is in the window's log. Try again draws the content anew, and so does a change of what it draws (`of`: Back to choices
// that drew well). An error of a press (an event handler's) drew nothing wrong, so the dashboard stays; the error goes
// on to the window's log and no further, since the app has no handler of its own for it yet (BL-1121).
import { onErrorCaptured, ref, shallowRef, watch } from 'vue'

import { UNEXPECTED } from '../../components/app/errorFacts'
import ErrorState from '../../components/app/ErrorState.vue'
import { nowMs } from '../../platform/clock'
import { ofAPress } from './press'

const props = defineProps<{ of: readonly unknown[] }>()

const fault = shallowRef<{ readonly at: number } | null>(null)
const turn = ref(0)
onErrorCaptured((thrown, _instance, info) => {
  if (ofAPress(info)) return undefined
  console.error('A dashboard could not be drawn.', thrown)
  fault.value = { at: nowMs() }
  return false
})
function again(): void {
  turn.value += 1
  fault.value = null
}
watch(
  () => props.of,
  (now, before) => {
    if (fault.value !== null && now.some((v, i) => v !== before[i])) again()
  },
)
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
