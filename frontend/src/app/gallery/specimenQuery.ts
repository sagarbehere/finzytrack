// A read the gallery drives by hand (S0203): what a Vue Query result has (`QueryLike`), with no server. Every figure
// is invented (INV-23). `read(answer, ms)` runs a read that ends after `ms` with the answer (data, or an error);
// `ms` null never ends (the loading look and "Still working…"); a press while one runs joins it, as Vue Query's
// `cancelRefetch: false` does.
import { shallowRef } from 'vue'

import type { ErrorFacts } from '../../components/app/errorFacts'
import type { QueryLike } from '../../components/app/useQueryState'

export interface SpecimenRow {
  readonly name: string
  readonly balance: string
}

/** 2026-12-01 14:32 UTC: when the gallery's data was "read". */
const READ_AT = 1_796_135_520_000

export const ROWS: readonly SpecimenRow[] = [
  { name: 'Assets:Bank:Checking', balance: '4,210.50 EUR' },
  { name: 'Assets:Bank:Savings', balance: '12,800.00 EUR' },
  { name: 'Liabilities:CreditCard', balance: '−615.20 EUR' },
  { name: 'Income:Salary', balance: '−3,400.00 EUR' },
  { name: 'Expenses:Groceries', balance: '286.40 EUR' },
]

export const ENGINE_STOPPED: ErrorFacts = {
  code: 'ENGINE_STOPPED',
  errorClass: 'unavailable',
  message: 'The ledger engine stopped while working on this.',
  nextStep: 'Try again. If it happens again, copy the diagnostics and report a problem.',
  dataSafe: true,
  retryable: true,
  correlationId: '019ad7a2-3f10-7c4e-9b21-5e8f0a6d4c13',
  status: 503,
}

/** A read error Try again cannot mend (CLIENT_DECODE's own words, S0203 V3): the strip offers Copy diagnostics. */
export const UNREADABLE: ErrorFacts = {
  code: 'CLIENT_DECODE',
  errorClass: 'internal',
  message: 'Finzytrack received an answer it could not read.',
  nextStep: 'Quit Finzytrack and open it again. If it happens again, report a problem.',
  dataSafe: false,
  retryable: false,
  correlationId: null,
  status: 200,
}

type Answer = { data: readonly SpecimenRow[] } | { error: ErrorFacts }

export function specimenQuery(start: { data?: readonly SpecimenRow[]; error?: ErrorFacts; fetching?: boolean }) {
  const data = shallowRef(start.data)
  const error = shallowRef<unknown>(start.error ?? null)
  const isFetching = shallowRef(start.fetching ?? false)
  const dataUpdatedAt = shallowRef(start.data === undefined ? 0 : READ_AT)
  const errorUpdatedAt = shallowRef(start.error === undefined ? 0 : READ_AT + 60_000)
  let timer: ReturnType<typeof setTimeout> | undefined
  /** What the next read answers, and after how long (null: never). */
  let next: { answer: Answer; ms: number | null } = { answer: { error: ENGINE_STOPPED }, ms: 800 }

  function run(): void {
    isFetching.value = true
    clearTimeout(timer)
    const { answer, ms } = next
    if (ms === null) return
    timer = setTimeout(() => {
      isFetching.value = false
      if ('data' in answer) {
        data.value = answer.data
        dataUpdatedAt.value += 60_000
        error.value = null
      } else {
        error.value = answer.error
        errorUpdatedAt.value += 60_000
      }
    }, ms)
  }
  const query: QueryLike<readonly SpecimenRow[]> = {
    data,
    error,
    isFetching,
    dataUpdatedAt,
    errorUpdatedAt,
    refetch(options) {
      if (!(isFetching.value && options?.cancelRefetch === false)) run()
      return Promise.resolve()
    },
  }
  return {
    query,
    /** The next read's answer and length. */
    answers(answer: Answer, ms: number | null): void {
      next = { answer, ms }
    },
    /** Starts a read now (the loading look's specimen). */
    start(): void {
      data.value = undefined
      error.value = null
      run()
    },
  }
}
