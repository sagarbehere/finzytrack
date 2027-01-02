// "Read the data again" for a page's own button (S2538, the dashboards page's ↻): the shell's Refresh (⌘R), which a
// feature cannot reach by itself (INV-12's layer map). The shell provides it (`app/shell/useShellActions.ts`).
import { inject, provide, type InjectionKey } from 'vue'

const key: InjectionKey<() => void> = Symbol('ft-read-again')

export function provideReadAgain(run: () => void): void {
  provide(key, run)
}

/** The shell's Refresh, or null where there is no shell (a button that would do nothing is then not drawn). */
export function useReadAgain(): (() => void) | null {
  return inject(key, null)
}
