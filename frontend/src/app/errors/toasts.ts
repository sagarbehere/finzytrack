// The error path's toasts (ARCHITECTURE.md §6.4; L9-13, L8.M-15; S0198). Every error the app's sink records from
// now on shows as an error toast in the error's own words: what happened (the message), then what to do (the next
// step); the toast adds no outcome of its own. It stays until dismissed (errors stay, D4b). `modal`-class errors
// (internal, conflict, forbidden, contract refused) show the same way until the error modal exists (the owner,
// 2026-12-01: "confirmed"; BL-0352). The error's code tells apart two errors with the same words, so the same failure
// again is the same toast, counted. A notice is shown once, by identity, never by the list's length: the sink's
// history is a ring that stops growing at its limit (v0.3's toasts showed only when their list grew, L8.M-15).
import { watch } from 'vue'

import { showToast } from '../../components/app/useToasts'
import type { ErrorSink } from './index'

export function showErrorToasts(sink: ErrorSink): void {
  const shown = new WeakSet(sink.notices.value)
  watch(sink.notices, (notices) => {
    for (const notice of notices) {
      if (shown.has(notice)) continue
      shown.add(notice)
      const { error } = notice
      showToast({ tone: 'error', title: error.message, body: error.nextStep, key: error.code })
    }
  })
}
