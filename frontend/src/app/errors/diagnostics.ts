// What Copy diagnostics copies (ARCHITECTURE.md §6.6; S0203, the owner's pick E9a on the batch 5 mock-up,
// 2026-12-01): a short summary built in the window from fixed fields only, each from a closed list or checked to a
// safe shape: the app's version, the system's family and the window's engine, when the error happened (UTC), the
// error's code, class and HTTP status, its correlation id, the page's name, the app's phase and whether a workspace is
// open. Never the error's message or details, a path, a workspace's name, an amount or any ledger content: a details
// field can hold a home path (`LEDGER_UNAVAILABLE {path}`), which INV-23's spirit and §6A.3 keep out of anything that
// leaves the app. The log lines join with Report a problem's route (§6A.4, BL-0093).
import type { DiagnosticsPort } from '../../components/app/diagnostics'
import type { ErrorFacts } from '../../components/app/errorFacts'
import { copyText } from '../../platform/clipboard'
import { systemName, windowEngine } from '../../platform/os'
import { utcStamp } from '../../platform/time'
import { ALL_PAGES } from '../shell/pages'

export interface DiagnosticsFacts {
  /** The app's version (the boot's answer), or null before it answered. */
  readonly appVersion: string | null
  /** The page's route name (`PageId`, a closed list), or null outside a page. Never a title text (S0203 V5). */
  readonly page: string | null
  /** The app's phase (the boot's answer), or null before it answered. */
  readonly appPhase: string | null
  readonly workspaceOpen: boolean
}

/** A server's word in the summary only when it has a plain shape (letters, digits, `.`, `-`, `_`, `+`); else a marker,
 * so no text the server or a bug put there can carry a path or a name out. */
const plain = (v: string | null, shape = /^[\w.+-]{1,80}$/): string | null =>
  v === null ? null : shape.test(v) ? v : '(not shown)'
/** The correlation id as the sidecar issues it: a uuid7 in its canonical lower-case form (`Uuid7Ids`), or the
 * edge's fixed `unassigned` (a request answered before it had a container). */
const CORRELATION = /^(?:[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}|unassigned)$/
/** The page's route name from the app's closed list of pages. */
const PAGE_IDS: ReadonlySet<string> = new Set(ALL_PAGES.map((p) => p.id))

export function diagnosticsText(
  error: ErrorFacts,
  at: number | null,
  facts: DiagnosticsFacts,
  nav?: Navigator,
): string {
  const status =
    typeof error.status === 'number' && Number.isSafeInteger(error.status) ? ` · HTTP ${String(error.status)}` : ''
  return [
    `Finzytrack ${plain(facts.appVersion) ?? '(version not known)'} · ${systemName(nav)} · ${windowEngine(nav)}`,
    `Time: ${at === null || !Number.isFinite(at) ? 'not known' : utcStamp(at)}`,
    `Error: ${plain(error.code) ?? ''} (${plain(error.errorClass) ?? ''})${status}`,
    `Correlation id: ${plain(error.correlationId, CORRELATION) ?? 'none'}`,
    `Page: ${facts.page === null ? 'none' : PAGE_IDS.has(facts.page) ? facts.page : '(not shown)'}`,
    `App: ${plain(facts.appPhase) ?? 'not known'} · Workspace: ${facts.workspaceOpen ? 'open' : 'none open'}`,
    'Log lines: added with Report a problem',
  ].join('\n')
}

/** The port the state parts and the error dialog copy through: the summary with the facts `facts()` gives when it is
 * built, the platform's clipboard. */
export function diagnosticsPort(facts: () => DiagnosticsFacts, apple: boolean): DiagnosticsPort {
  return {
    text: (error, at) => diagnosticsText(error, at, facts()),
    copy: copyText,
    copyKey: apple ? '⌘C' : 'Ctrl+C',
  }
}
