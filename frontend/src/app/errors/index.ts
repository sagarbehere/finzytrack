// The one handler of errors the user sees (ARCHITECTURE.md §6.4; ADR-0039; L2-05, L8-30; S0166). `presentError`
// records each failure once, with its presentation, in the app's error sink; the query and mutation caches call it
// (src/app/queryClient.ts), and so may a composable or a machine's error state. Its visual design (toasts, modals,
// history) comes with the notification primitives (L9-13, L8.M-15); this is the path they will read.
// One sink per app (`createErrorSink`, provided by `installErrors`), never a module-level store (EP-04).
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
}

interface PresentContext {
  /** The form the failed request was sent from (`useFieldErrors(...).target(attempt)`). */
  readonly form?: FormTarget
}

export function createErrorSink(limit = NOTICE_HISTORY): ErrorSink {
  const notices = shallowRef<readonly ErrorNotice[]>([])
  const seen = new WeakSet()
  return {
    notices: readonly(notices),
    present(thrown, context) {
      if (typeof thrown === 'object' && thrown !== null) {
        if (seen.has(thrown)) return
        seen.add(thrown)
      }
      // Only src/api knows that a throw was a failed request (and turns it into its AppError there); anything else
      // that reaches here unconverted is a bug, never "no answer from the server" (S0166 verifier F2).
      const error = thrown instanceof AppError ? thrown : clientError('CLIENT_UNEXPECTED')
      seen.add(error)
      if (error.errorClass === 'invalid' && context?.form?.place(error.issues) === true) return
      const presentation = presentationOf(error)
      if (presentation === 'none') return
      notices.value = [...notices.value, { error, presentation }].slice(-limit)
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
