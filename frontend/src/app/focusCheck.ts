// The focus check's client (BL-0323's obligation from S0205; ADR-0037's "cheap focus-time version check"; the owner's
// "F2: on focus and ⌘R (Recommended)", 2026-12-01; engine-jobs §2, §4, §11). `run` asks `GET /api/w/{ws}/ops/workspace.version`
// whether the ledger on disk is still the one the screens show; the API layer hands its `meta.ledger_version` to the
// version tracker (`api/versions.ts`), so a changed ledger invalidates the workspace's ledger queries and an unchanged
// one reads nothing more. The shell calls it when the window gains focus and before ⌘R's and Refresh's re-read.
// - One check per open at a time: a call while one runs joins it (no second request). Nothing aborts a check (no
//   signal is passed): the server runs an abandoned check to its end (engine-jobs §4, S0205 D9), and cancelling on
//   every refocus would restart a long load again and again.
// - `checking` is true while the open's check waits: the pages show S0203's E3 "Updating…" and bar
//   (`components/app/ledgerChecking.ts`), with E2's delay, so a quick answer shows nothing.
// - `setOpen` (the shell, as the workspace open changes): the open's running check is dropped: `checking` goes false,
//   the next call starts a new check, and the dropped one's answer is ignored (the tracker's ticket names its open;
//   its failure is never shown). No thread or request is waited for: the browser's one fetch runs on to its end.
// - A failed check (S0207; the owner's pick P5a, 2026-12-02): the screens keep what they show. A failure that is not
//   retryable is a band notice in the server's words (its message, then its next step, which carries the reason's
//   cause), on focus and on ⌘R alike, never the error dialog (no dialog opens because the window got focus); it
//   stays until a check succeeds (withdrawn, its dismissal forgotten) or the user dismisses it, and a dismissed one
//   comes back only on ⌘R or Refresh (the press asked) or with other words. A retryable failure shows nothing on focus
//   (the next focus or ⌘R tries again) and a toast on ⌘R, whatever its class, through the sink (so it is also a bell
//   entry), once per press: joined callers share one AppError, which the sink records once. A new open withdraws the
//   notice (it was about the workspace before).
import { inject, readonly, shallowRef, type App, type InjectionKey, type Ref } from 'vue'

import type { Api } from '../api/client'
import { AppError, clientError } from '../api/errors'
import type { VersionTracker } from '../api/versions'
import type { ErrorSink } from './errors'
import type { Notices } from './notices'

/** The band notice of a failed check: one per app (about the open workspace). */
const NOTICE_ID = 'focus-check'

type CheckTrigger = 'focus' | 'refresh'

export interface FocusCheck {
  /** The open's check is waiting for its answer. */
  readonly checking: Readonly<Ref<boolean>>
  /** The workspace open now (its registry key), or null. */
  setOpen(ws: string | null): void
  /** Asks whether the ledger changed (joining a running check); resolves when the check has ended. */
  run(trigger: CheckTrigger): Promise<void>
}

interface Running {
  readonly ws: string
  /** The open it was started in (`setOpen` counts the opens). */
  readonly open: number
  readonly done: Promise<AppError | null>
}

export function createFocusCheck(deps: {
  api: Api
  versions: VersionTracker
  errors: ErrorSink
  notices: Notices
}): FocusCheck {
  const checking = shallowRef(false)
  let open: string | null = null
  let opens = 0
  let running: Running | null = null

  function start(ws: string): Running {
    const done = deps.api.get('/api/w/{ws}/ops/workspace.version', { path: { ws } }).then(
      () => null,
      (thrown: unknown) => (thrown instanceof AppError ? thrown : clientError('CLIENT_UNEXPECTED')),
    )
    const r: Running = { ws, open: opens, done }
    void done.then(() => {
      if (running !== r) return
      running = null
      checking.value = false
    })
    return r
  }

  return {
    checking: readonly(checking),
    setOpen(ws) {
      if (ws === open) return
      deps.versions.setOpen(ws)
      open = ws
      opens += 1
      running = null
      checking.value = false
      deps.notices.withdraw(NOTICE_ID, { forget: true })
    },
    async run(trigger) {
      const ws = open
      if (ws === null) return
      if (running === null) {
        running = start(ws)
        checking.value = true
      }
      const r = running
      const error = await r.done
      if (r.open !== opens) return // a check of an earlier open: never shown
      if (error === null) {
        deps.notices.withdraw(NOTICE_ID, { forget: true })
        return
      }
      if (error.retryable) {
        if (trigger === 'refresh') deps.errors.present(error, { workspace: r.ws, as: 'toast' })
        return
      }
      deps.notices.show(
        {
          id: NOTICE_ID,
          tone: 'warning',
          rank: 'data',
          title: error.message,
          body: error.nextStep,
          signature: `${error.code}\n${error.message}\n${error.nextStep}`,
        },
        { again: trigger === 'refresh' },
      )
    },
  }
}

const focusCheckKey: InjectionKey<FocusCheck> = Symbol('ft-focus-check')

export function installFocusCheck(app: App, check: FocusCheck): void {
  app.provide(focusCheckKey, check)
}

/** The app's focus check, inside a component or composable of an app that installed one. */
export function useFocusCheck(): FocusCheck {
  const check = inject(focusCheckKey)
  if (check === undefined) throw new Error('useFocusCheck: no focus check installed')
  return check
}
