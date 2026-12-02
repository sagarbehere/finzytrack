// How the error path's errors are shown (ARCHITECTURE.md §6.4; L9-13, L8.M-15, S0198; BL-0352, S0203). Every error the
// app's sink records is shown once, in its own words: what happened (the message), then what to do (the next step);
// nothing here adds an outcome. A notice is shown once, by identity, never by the list's length (the history is a
// ring that stops growing at its limit; L8.M-15).
// - `toast`-class: an error toast that stays until dismissed (D4b); the same code again is the same toast, counted.
//   A retryable query's error carries Try again (BL-0352): the press closes the toast and reads the query again,
//   joining a read already running; failing again shows a new toast.
// - `modal`-class (internal, conflict, forbidden, contract refused): the error dialog (the owner's pick E8a,
//   2026-12-01), with Reload for a conflict (`reload`: the page's data read again, as ⌘R). When the dialog cannot show
//   it (no host, or another error is open), a sticky error toast, so no error is silent and dialogs never stack.
// - The bell (S0207): an error toast carries its code and reference for its entry's details; an error the dialog
//   showed is told to `shownInDialog` (the shell records it read).
import { watch } from 'vue'

import type { AppError } from '../../api/errors'
import { showErrorDialog } from '../../components/app/useErrorDialog'
import { showToast } from '../../components/app/useToasts'
import type { ErrorSink } from './index'

export interface ShowErrorsOptions {
  /** A conflict's Reload: the page's data read again. */
  reload?: () => void
  /** The error dialog showed `error` (S0207: its bell entry, recorded read). A toast's entry is the toasts'
   * recorder's. */
  shownInDialog?: (error: AppError) => void
}

export function showErrors(sink: ErrorSink, options: ShowErrorsOptions = {}): void {
  const shown = new WeakSet(sink.notices.value)
  watch(sink.notices, (notices) => {
    for (const notice of notices) {
      if (shown.has(notice)) continue
      shown.add(notice)
      const { error, retry } = notice
      if (notice.presentation === 'modal') {
        const reload = error.errorClass === 'conflict' ? (options.reload ?? null) : null
        if (showErrorDialog(error, { at: notice.at, reload })) {
          options.shownInDialog?.(error)
          continue
        }
      }
      showToast({
        tone: 'error',
        title: error.message,
        body: error.nextStep,
        key: error.code,
        facts: { code: error.code, reference: error.correlationId },
        ...(retry === null ? {} : { action: { label: 'Try again', run: retry } }),
      })
    }
  })
}
