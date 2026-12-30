// [BL-0352] [INV-23] What Copy diagnostics copies (ARCHITECTURE.md §6.6; S0203, the owner's pick E9a, 2026-12-01: a
// summary built in the window from fixed fields only: versions, time, code, class, status, correlation id, page,
// phases; never paths, names, amounts or ledger content). Must not leak: an error whose details hold a home path, whose
// message names a file and a person, never puts them in the summary. The home paths are built at run time, so this
// file holds none (the privacy scan, INV-23).
import { describe, expect, it } from 'vitest'

import { AppError } from '../../../../src/api/errors'
import { diagnosticsText, type DiagnosticsFacts } from '../../../../src/app/errors/diagnostics'

const MAC = {
  platform: 'MacIntel',
  userAgent: 'Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 (KHTML, like Gecko)',
} as Navigator
const facts: DiagnosticsFacts = { appVersion: '0.4.0', page: 'accounts', appPhase: 'APP_READY', workspaceOpen: true }
const AT = 1796135527000 // 2026-12-01 14:32:07 UTC

const user = ['an', 'na'].join('')
const unixHome = ['', 'Users', user, 'Money', 'main.beancount'].join('/')
const linuxHome = ['', 'home', user].join('/')
const windowsHome = ['C:', 'Users', user, 'Money'].join('\\')

function appError(fields: Partial<ConstructorParameters<typeof AppError>[0]> = {}): AppError {
  return new AppError({
    code: 'INTERNAL',
    errorClass: 'internal',
    message: 'Something went wrong inside Finzytrack.',
    dataSafe: false,
    nextStep: 'Copy the diagnostics and report a problem.',
    issues: [],
    retryable: false,
    retryAfterMs: null,
    details: null,
    correlationId: '019ad7a2-3f10-7c4e-9b21-5e8f0a6d4c13',
    status: 500,
    outcome: 'unknown',
    ...fields,
  })
}

describe('[BL-0352] the diagnostics summary', () => {
  it('holds exactly the fixed fields, in order', () => {
    expect(diagnosticsText(appError(), AT, facts, MAC).split('\n')).toEqual([
      'Finzytrack 0.4.0 · macOS · WebKit',
      'Time: 2026-12-01 14:32:07 UTC',
      'Error: INTERNAL (internal) · HTTP 500',
      'Correlation id: 019ad7a2-3f10-7c4e-9b21-5e8f0a6d4c13',
      'Page: accounts',
      'App: APP_READY · Workspace: open',
      'Log lines: added with Report a problem',
    ])
  })

  it('says what it does not know, and never invents it', () => {
    const text = diagnosticsText(
      appError({ correlationId: null, status: null }),
      null,
      { appVersion: null, page: null, appPhase: null, workspaceOpen: false },
      { userAgent: '' } as Navigator,
    )
    expect(text.split('\n')).toEqual([
      'Finzytrack (version not known) · another system · another engine',
      'Time: not known',
      'Error: INTERNAL (internal)',
      'Correlation id: none',
      'Page: none',
      'App: not known · Workspace: none open',
      'Log lines: added with Report a problem',
    ])
  })

  it('[INV-23] must not leak: no message, details, path or name reaches the summary', () => {
    const leaky = appError({
      code: 'LEDGER_UNAVAILABLE',
      errorClass: 'conflict',
      message: `Could not read ${unixHome} for Anna Kowalski.`,
      nextStep: `Check ${windowsHome} then try again.`,
      details: { path: unixHome, amount: '4,210.50 EUR' },
      correlationId: `${linuxHome}/x`, // a value no server sends: shown only when it has a plain shape
      status: 409,
    })
    const text = diagnosticsText(
      leaky,
      AT,
      {
        appVersion: `0.4.0 ${linuxHome}`,
        page: `Anna Kowalski ${linuxHome}`,
        appPhase: windowsHome,
        workspaceOpen: true,
      },
      MAC,
    )
    for (const secret of [user, 'Anna', 'Kowalski', 'Money', 'beancount', '4,210.50', 'EUR', 'Users', 'home', 'C:'])
      expect(text).not.toContain(secret)
    expect(text).toContain('Correlation id: (not shown)')
    expect(text).toContain('Page: (not shown)')
  })
})

describe('[INV-23] S0203 round 1, V5: the page and the correlation id have closed shapes', () => {
  it('a page that is not a route name of the app (a title, a name) is not shown', () => {
    for (const page of ['Anna Kowalski', 'Accounts', 'Groceries at Anna', 'accounts '])
      expect(diagnosticsText(appError(), AT, { ...facts, page }, MAC)).toContain('Page: (not shown)')
    expect(diagnosticsText(appError(), AT, { ...facts, page: 'settings' }, MAC)).toContain('Page: settings')
  })

  it('a correlation id is shown only as the sidecar issues it (a uuid7, or "unassigned")', () => {
    const shown = (correlationId: string) => diagnosticsText(appError({ correlationId }), AT, facts, MAC).split('\n')[3]
    expect(shown('unassigned')).toBe('Correlation id: unassigned')
    for (const id of [
      'anna-kowalski',
      'r1',
      '019ad7a2-3f10-4c4e-9b21-5e8f0a6d4c13',
      '019AD7A2-3F10-7C4E-9B21-5E8F0A6D4C13',
    ])
      expect(shown(id)).toBe('Correlation id: (not shown)')
  })
})
