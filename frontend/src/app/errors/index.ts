// The one handler of errors the user sees (ARCHITECTURE.md §6.4; ADR-0039; L2-05, L8-30; S0166). `presentError`
// records each failure once, with its presentation, in the app's error sink; the query and mutation caches call it
// (src/app/queryClient.ts), and so may a composable or a machine's error state. Its visual design (toasts, modals,
// history) comes with the notification primitives (L9-13, L8.M-15); this is the path they will read.
// One sink per app (`createErrorSink`, provided by `installErrors`), never a module-level store (EP-04).
// S0203 (BL-0352): a failed query's entry carries its Retry (`retry`: the query read again, joining a read already
// running) and when it failed (`at`); an error of a workspace that is not the open one is not recorded, so a read of
// the workspace switched away that fails afterwards never shows in the new one (S0198 verifier Q4; INV-28). The shell
// says which workspace is open (`setOpenWorkspace`); with none open, no workspace's error is shown.
import { inject, readonly, shallowRef, type App, type InjectionKey, type Ref } from 'vue'

import { AppError, clientError, type ErrorClass } from '../../api/errors'
import type { FormTarget } from '../../components/app/useFieldErrors'

export type Presentation = 'toast' | 'modal' | 'none'

// ARCHITECTURE.md §6.1's default presentation per class. An `invalid` answer presented with a form's context goes to
// that form's fields when the form places every located issue (`useFieldErrors`, L9-06, S0200); otherwise, and
// without a form, a toast. A cancelled request is never shown.
const byClass: Record<ErrorClass, Presentation> = {
  invalid: 'toast',
  not_found: 'toast',
  conflict: 'modal',
  contract_refused: 'modal',
  forbidden: 'modal',
  unavailable: 'toast',
  internal: 'modal',
  aborted: 'none',
}

export function presentationOf(error: AppError): Presentation {
  return byClass[error.errorClass]
}

interface ErrorNotice {
  readonly error: AppError
  readonly presentation: Exclude<Presentation, 'none'>
  /** Reads the failed query again (only for a retryable error of a query). */
  readonly retry: (() => void) | null
  /** When it failed (ms since the epoch), when known: for the diagnostics. */
  readonly at: number | null
}

/** The most recent notices kept: a fixed-size history ring (INV-10's diagnostic-buffer clause). */
export const NOTICE_HISTORY = 50

export interface ErrorSink {
  readonly notices: Readonly<Ref<readonly ErrorNotice[]>>
  /** Records `thrown` once (as its AppError, or CLIENT_UNEXPECTED if it is none); a cancelled request or an error
   * already recorded adds nothing. With `context.form`, an `invalid` answer the form places whole (every issue on a
   * field of its current submit, whose value is still the one sent) is shown on the fields and not recorded; any
   * other answer is recorded as without a form, so a failed save is never silent (S0200). */
  present(thrown: unknown, context?: PresentContext): void
  /** The workspace now open (its registry key), or null; an error of any other workspace is not recorded. */
  setOpenWorkspace(key: string | null): void
}

interface PresentContext {
  /** The form the failed request was sent from (`useFieldErrors(...).target(attempt)`). */
  readonly form?: FormTarget
  /** The workspace whose request failed (a `['ws', ws, …]` query's `ws`); none for an app request. */
  readonly workspace?: string
  /** Reads the failed request again; offered only when the error is retryable. */
  readonly retry?: () => void
  /** When it failed (ms since the epoch). */
  readonly at?: number
  /** Shown as a toast whatever its class (S0207: a retryable focus check that failed on ⌘R, P5a). */
  readonly as?: 'toast'
}

export function createErrorSink(limit = NOTICE_HISTORY): ErrorSink {
  const notices = shallowRef<readonly ErrorNotice[]>([])
  const seen = new WeakSet()
  let open: string | null = null
  return {
    notices: readonly(notices),
    setOpenWorkspace(key) {
      open = key
    },
    present(thrown, context) {
      if (context?.workspace !== undefined && context.workspace !== open) return
      if (typeof thrown === 'object' && thrown !== null) {
        if (seen.has(thrown)) return
        seen.add(thrown)
      }
      // Only src/api knows that a throw was a failed request (and turns it into its AppError there); anything else
      // that reaches here unconverted is a bug, never "no answer from the server" (S0166 verifier F2).
      const error = thrown instanceof AppError ? thrown : clientError('CLIENT_UNEXPECTED')
      seen.add(error)
      if (error.errorClass === 'invalid' && context?.form?.place(error.issues) === true) return
      const presentation = context?.as ?? presentationOf(error)
      if (presentation === 'none') return
      const retry = error.retryable && context?.retry !== undefined ? context.retry : null
      notices.value = [...notices.value, { error, presentation, retry, at: context?.at ?? null }].slice(-limit)
    },
  }
}

const sinkKey: InjectionKey<ErrorSink> = Symbol('ft-error-sink')

export function installErrors(app: App, sink: ErrorSink): void {
  app.provide(sinkKey, sink)
}

/** The app's error sink, inside a component or composable of an app that installed one. */
export function useErrors(): ErrorSink {
  const sink = inject(sinkKey)
  if (sink === undefined) throw new Error('useErrors: no error sink installed')
  return sink
}
