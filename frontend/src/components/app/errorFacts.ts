// What the state and error parts show of an error (S0203). The app's `AppError` (src/api) has these fields; the
// components take them as plain facts, since src/components does not depend on src/api (INV-12's layer map).
// The words are the server's own (or the client code's): the message, then "Your ledger files are safe." only when
// the server said `dataSafe`, then the next step (ADR-0039; the batch 5 mock-up's "Already decided").

export interface ErrorFacts {
  readonly code: string
  readonly errorClass: string
  readonly message: string
  readonly nextStep: string
  readonly dataSafe: boolean
  readonly retryable: boolean
  readonly correlationId: string | null
  /** The HTTP status of the answer, or null when there was none. */
  readonly status: number | null
}

/** The sentence added when the server said the user's data is safe (engine-jobs §11, "a read job's engine stopped"). */
export const DATA_SAFE = 'Your ledger files are safe.'

/** What comes after the message on every screen that shows a server's error or problem (S0203 round 1, V1): "Your
 * ledger files are safe." exactly when the server said `data_safe` (its texts never say it), then the next step. One
 * rule for the boot and switch screens, the switch's strips, the toasts, ErrorState and the error dialog. */
export function afterMessage(dataSafe: boolean, nextStep: string): string {
  return dataSafe ? `${DATA_SAFE} ${nextStep}` : nextStep
}

/** The facts shown for a thrown value that is not an error of the app (a bug): CLIENT_UNEXPECTED's own words
 * (src/api/errors.ts; held equal by tests/unit/components/queryState.test.ts). */
export const UNEXPECTED: ErrorFacts = Object.freeze({
  code: 'CLIENT_UNEXPECTED',
  errorClass: 'internal',
  message: 'Something went wrong in Finzytrack.',
  nextStep: 'Quit Finzytrack and open it again. If it happens again, report a problem.',
  dataSafe: false,
  retryable: false,
  correlationId: null,
  status: null,
})

const text = (v: unknown): v is string => typeof v === 'string'

/** `thrown` as error facts: an app error's own, else UNEXPECTED's. */
export function factsOf(thrown: unknown): ErrorFacts {
  if (typeof thrown !== 'object' || thrown === null) return UNEXPECTED
  const e = thrown as Record<string, unknown>
  const ok =
    text(e['code']) &&
    text(e['errorClass']) &&
    text(e['message']) &&
    text(e['nextStep']) &&
    typeof e['dataSafe'] === 'boolean' &&
    typeof e['retryable'] === 'boolean' &&
    (e['correlationId'] === null || text(e['correlationId'])) &&
    (e['status'] === null || typeof e['status'] === 'number')
  return ok ? (thrown as ErrorFacts) : UNEXPECTED
}
