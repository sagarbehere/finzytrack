// When a wait is shown (S0203; E2a): nothing for LOADING_DELAY_MS, then the look for at least LOADING_MIN_MS, and
// `slow` after DISPLAY_DELAY_MS of one unbroken wait. The timers live as long as the calling scope.
import { getCurrentScope, onScopeDispose, readonly, shallowRef, watch, type Ref } from 'vue'

import { DISPLAY_DELAY_MS, LOADING_DELAY_MS, LOADING_MIN_MS } from './timing'

export interface LoadingLook {
  /** The loading look is on screen. */
  readonly shown: Readonly<Ref<boolean>>
  /** The wait has lasted the display delay ("Still working…"). */
  readonly slow: Readonly<Ref<boolean>>
}

export function useLoadingLook(waiting: () => boolean): LoadingLook {
  const shown = shallowRef(false)
  const slow = shallowRef(false)
  let delay: ReturnType<typeof setTimeout> | undefined
  let still: ReturnType<typeof setTimeout> | undefined
  let hold: ReturnType<typeof setTimeout> | undefined
  /** The minimum has not passed since the look appeared. */
  let holding = false

  const stop = () => {
    clearTimeout(delay)
    clearTimeout(still)
    delay = still = undefined
  }
  watch(
    waiting,
    (now) => {
      if (now) {
        if (delay !== undefined || still !== undefined) return
        if (!shown.value) {
          delay = setTimeout(() => {
            delay = undefined
            shown.value = true
            holding = true
            hold = setTimeout(() => {
              holding = false
              hold = undefined
              if (!waiting()) shown.value = false
            }, LOADING_MIN_MS)
          }, LOADING_DELAY_MS)
        }
        still = setTimeout(() => {
          still = undefined
          slow.value = true
        }, DISPLAY_DELAY_MS)
        return
      }
      stop()
      slow.value = false
      if (!holding) shown.value = false
    },
    { immediate: true },
  )
  if (getCurrentScope()) {
    onScopeDispose(() => {
      stop()
      clearTimeout(hold)
    })
  }
  return { shown: readonly(shown), slow: readonly(slow) }
}
