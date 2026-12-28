// One frontend error path: each error reaches the user once (L2-05, L8-30; ARCHITECTURE.md §6.4; ADR-0039). The
// default presentation per class is ARCHITECTURE.md §6.1's table; a cancelled request is never shown.
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'

import { clientError, decodeError } from '../../../src/api/errors'
import { createErrorSink, installErrors, NOTICE_HISTORY, presentationOf, useErrors } from '../../../src/app/errors'
import { outcomeOf } from '../../../src/app/gallery/errorOutcome'

const meta = { request_id: 'r', workspace_id: null, ledger_version: null, config_version: null }
const serverError = (code: string, klass: string) =>
  decodeError(409, {
    error: {
      code,
      class: klass,
      message: 'm',
      data_safe: true,
      next_step: 'n',
      issues: [],
      retryable: false,
      retry_after_ms: null,
      details: null,
      correlation_id: 'r',
      outcome: outcomeOf(code), // S1052: the server's outcome for the code
    },
    meta,
  })

describe('[L2-05] presentError records each error once', () => {
  it('records an error presented twice once', () => {
    const sink = createErrorSink()
    const e = clientError('CLIENT_NETWORK')
    sink.present(e)
    sink.present(e)
    expect(sink.notices.value).toHaveLength(1)
    expect(sink.notices.value[0]?.error).toBe(e)
  })

  it('records two failures of the same kind twice (each is a new event)', () => {
    const sink = createErrorSink()
    sink.present(clientError('CLIENT_NETWORK'))
    sink.present(clientError('CLIENT_NETWORK'))
    expect(sink.notices.value).toHaveLength(2)
  })

  it('never records a cancelled request', () => {
    const sink = createErrorSink()
    sink.present(clientError('CLIENT_ABORTED'))
    expect(sink.notices.value).toEqual([])
  })

  // S0166 verifier F2: only the API layer knows a failed fetch (and maps it there); anything else thrown is a bug.
  it.each([
    ['a TypeError', new TypeError("Cannot read properties of undefined (reading 'x')")],
    ['a SyntaxError', new SyntaxError('Unexpected token')],
  ])('records %s from a bug as CLIENT_UNEXPECTED, never as a network failure', (_label, thrown) => {
    const sink = createErrorSink()
    sink.present(thrown)
    expect(sink.notices.value[0]?.error.code).toBe('CLIENT_UNEXPECTED')
  })

  it('records a thrown value that is not an AppError once, in our own words', () => {
    const sink = createErrorSink()
    const thrown = new Error('private detail')
    sink.present(thrown)
    sink.present(thrown)
    expect(sink.notices.value).toHaveLength(1)
    expect(sink.notices.value[0]?.error.code).toBe('CLIENT_UNEXPECTED')
    expect(sink.notices.value[0]?.error.message).not.toContain('private')
  })

  it('keeps only the most recent notices', () => {
    const sink = createErrorSink(3)
    for (let i = 0; i < 5; i++) sink.present(clientError('CLIENT_NETWORK'))
    expect(sink.notices.value).toHaveLength(3)
    expect(NOTICE_HISTORY).toBeGreaterThan(0)
    expect(Number.isFinite(NOTICE_HISTORY)).toBe(true)
  })
})

describe('[L2-05] the default presentation follows the class (ARCHITECTURE.md §6.1)', () => {
  it.each([
    ['VALIDATION_FAILED', 'invalid', 'toast'],
    ['WORKSPACE_UNKNOWN', 'not_found', 'toast'],
    ['WORKSPACE_NOT_OPEN', 'conflict', 'modal'],
    ['ACK_REQUIRED', 'contract_refused', 'modal'],
    ['UNPROMOTED_MUTATOR_ON_REAL_LEDGER', 'forbidden', 'modal'],
    ['ENGINE_QUEUE_FULL', 'unavailable', 'toast'],
    ['INTERNAL', 'internal', 'modal'],
  ])('%s (%s) is a %s', (code, klass, presentation) => {
    expect(presentationOf(serverError(code, klass))).toBe(presentation)
  })

  it.each([
    ['CLIENT_NETWORK', 'toast'],
    ['CLIENT_DECODE', 'modal'],
    ['CLIENT_WRONG_WORKSPACE', 'modal'],
    ['CLIENT_UNEXPECTED', 'modal'],
    ['CLIENT_ABORTED', 'none'],
  ] as const)('%s is a %s', (code, presentation) => {
    expect(presentationOf(clientError(code))).toBe(presentation)
  })
})

let seen: unknown
const Probe = defineComponent({
  setup() {
    seen = useErrors()
    return () => h('p')
  },
})

describe('[L2-05] one sink per app', () => {
  it('is what components of that app read', () => {
    const sink = createErrorSink()
    mount(Probe, {
      global: {
        plugins: [
          (app: Parameters<typeof installErrors>[0]) => {
            installErrors(app, sink)
          },
        ],
      },
    })
    expect(seen).toBe(sink)
  })

  it('is refused when none is installed', () => {
    expect(() => mount(Probe)).toThrow('no error sink installed')
  })
})

// [L9-06] ARCHITECTURE.md §6.4 (S0200): with a form, an `invalid` answer's located issues go to the form's fields
// (`useFieldErrors`) and only the rest is toasted; an answer the form cannot place whole is toasted as before, so a
// failed save is never silent.
const invalid = (issues: { path: string; message: string }[]) =>
  decodeError(422, {
    error: {
      code: 'VALIDATION_FAILED',
      class: 'invalid',
      message: 'm',
      data_safe: true,
      next_step: 'n',
      issues,
      retryable: false,
      retry_after_ms: null,
      details: null,
      correlation_id: 'r',
      outcome: 'not_saved', // S1052: the server's outcome for the code
    },
    meta,
  })
const formTarget = (placesAll: boolean) => {
  const seenIssues: unknown[] = []
  return {
    seenIssues,
    form: {
      place: (issues: readonly unknown[]) => {
        seenIssues.push(...issues)
        return placesAll
      },
    },
  }
}

describe('[L9-06] an invalid answer goes to its form', () => {
  it('records nothing for a toast when the form places every issue', () => {
    const sink = createErrorSink()
    const { form, seenIssues } = formTarget(true)
    const error = invalid([{ path: '/price', message: 'A price must be above zero.' }])
    sink.present(error, { form })
    expect(seenIssues).toEqual([{ path: '/price', message: 'A price must be above zero.' }])
    expect(sink.notices.value).toEqual([])
    sink.present(error) // the same answer again is not a new event
    expect(sink.notices.value).toEqual([])
  })

  it('toasts the answer when the form cannot place it whole (stale, closed, edited, or no field claims it) @regression-guard', () => {
    const sink = createErrorSink()
    sink.present(invalid([{ path: '/postings/1/amount', message: 'x' }]), formTarget(false))
    expect(sink.notices.value.map((n) => n.presentation)).toEqual(['toast'])
  })

  it('never offers another class to the form, and toasts it as before @regression-guard', () => {
    const sink = createErrorSink()
    const { form, seenIssues } = formTarget(true)
    sink.present(serverError('INTERNAL', 'internal'), { form })
    sink.present(clientError('CLIENT_NETWORK'), { form })
    expect(seenIssues).toEqual([])
    expect(sink.notices.value.map((n) => n.error.code)).toEqual(['INTERNAL', 'CLIENT_NETWORK'])
  })

  it('toasts an invalid answer without a form, as before @regression-guard', () => {
    const sink = createErrorSink()
    sink.present(invalid([{ path: '/price', message: 'x' }]))
    expect(sink.notices.value.map((n) => n.presentation)).toEqual(['toast'])
  })
})
