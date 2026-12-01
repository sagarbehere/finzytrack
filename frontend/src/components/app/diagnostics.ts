// Copy diagnostics in the state parts and the error dialog (S0203; the owner's pick E9a). The app provides the port
// (`app/errors/diagnostics.ts`: the summary's fixed fields and the platform's clipboard), since src/components reaches
// neither the platform nor the app's facts. The text is built once per error shown, so the text the user sees in
// Details, or selected after a refused copy, is exactly the text copied.
import { computed, inject, provide, shallowRef, watch, type InjectionKey, type Ref } from 'vue'

import type { ErrorFacts } from './errorFacts'
import { showToast } from './useToasts'

export interface DiagnosticsPort {
  /** The summary Copy diagnostics copies for `error`, which happened at `at` (ms since the epoch) if known. */
  text(error: ErrorFacts, at: number | null): string
  /** Puts `text` on the clipboard; false when the system refused (nothing is claimed then). */
  copy(text: string): Promise<boolean>
  /** The copy shortcut's name: "⌘C" or "Ctrl+C". */
  readonly copyKey: string
}

const portKey: InjectionKey<DiagnosticsPort> = Symbol('ft-diagnostics')

export function provideDiagnostics(port: DiagnosticsPort): void {
  provide(portKey, port)
}

export interface CopyDiagnostics {
  /** The text for the error shown, or null without a port or an error. */
  readonly text: Readonly<Ref<string | null>>
  /** The last copy was refused: show the text selected, with the copy key. */
  readonly refused: Readonly<Ref<boolean>>
  readonly copyKey: string
  copy(): Promise<void>
}

/** Copy diagnostics for the error `error()` gives (null: none). "Diagnostics copied" shows as an info toast (it never
 * takes focus); a refused copy sets `refused`. A new error clears `refused`. */
export function useCopyDiagnostics(error: () => { facts: ErrorFacts; at: number | null } | null): CopyDiagnostics {
  const port = inject(portKey, null)
  const refused = shallowRef(false)
  const shown = computed(error)
  watch(shown, () => {
    refused.value = false
  })
  const text = computed(() =>
    port === null || shown.value === null ? null : port.text(shown.value.facts, shown.value.at),
  )
  return {
    text,
    refused,
    copyKey: port?.copyKey ?? '',
    async copy() {
      const t = text.value
      if (port === null || t === null) return
      if (await port.copy(t)) {
        refused.value = false
        showToast({ tone: 'info', title: 'Diagnostics copied' })
      } else refused.value = true
    },
  }
}
