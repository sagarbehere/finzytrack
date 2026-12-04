// The open workspace's key, as the shell knows it (S0220; ADR-0018): from the boot's or the switch's answer, null while
// no workspace is shown. The shell provides it; its sidebar and top bar read it to build page links under
// `/w/<key>/` (app/routes.ts). Pages read their workspace from the route, never from here (ADR-0018).
import { computed, inject, provide, type ComputedRef, type InjectionKey } from 'vue'

const openKey: InjectionKey<ComputedRef<string | null>> = Symbol('ft-open-workspace')

export function provideOpenWorkspace(key: () => string | null): void {
  provide(openKey, computed(key))
}

/** The open workspace's key; null while none is shown, or outside the shell. */
export function useOpenWorkspace(): ComputedRef<string | null> {
  return inject(
    openKey,
    computed(() => null),
    true,
  )
}
