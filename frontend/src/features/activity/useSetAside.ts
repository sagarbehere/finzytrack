// Set aside damaged records (S0252, board 8; S-U2 Part A "States"; B.5 row "Set aside"), moved out of the page's view
// in S1057 (BL-1043). It asks first ("Set aside the damaged change records?", focus on Cancel; Cancel sends nothing),
// then sends one `changes.set_aside_damaged` with its request id, says the server's count, and, answered or refused,
// calls the one refresh of a change-log write (`afterWrite`: the operation declares `x-ft-writes: trail`), so every read
// of the change log reads again: the list on screen and the alert band's (before S1057 only the list did, and the band
// kept its answer until the next ledger change). Either way: the records moved stay moved (`TRAIL_SET_ASIDE_FAILED`),
// and a log that cannot be read shows its own card. A refusal goes to the app's error path (it is a mutation).
import { useMutation } from '@tanstack/vue-query'
import type { ComputedRef } from 'vue'
import { computed } from 'vue'

import { useAfterWrite } from '../../api/afterWrite'
import { useApi } from '../../api/client'
import { newRequestId } from '../../api/requestId'
import { useConfirm } from '../../components/app/useConfirm'
import { showToast } from '../../components/app/useToasts'
import { formatCount } from '../../domain/format'

const SET_ASIDE = '/api/w/{ws}/ops/changes.set_aside_damaged' as const

export interface SetAside {
  /** A set-aside is being sent. */
  readonly busy: ComputedRef<boolean>
  /** Asks first, then sets the damaged records aside (nothing while one runs). */
  start(): Promise<void>
}

export function useSetAside(ws: string): SetAside {
  const api = useApi()
  const afterWrite = useAfterWrite()
  const confirm = useConfirm()
  const op = useMutation({
    mutationFn: (requestId: string) => api.post(SET_ASIDE, { path: { ws } }, { request_id: requestId }),
    onSuccess: (answer) => {
      const n = answer.data.moved
      showToast({ tone: 'success', title: `Set aside ${formatCount(n)} damaged ${n === 1 ? 'change' : 'changes'}.` })
    },
    onSettled: () => {
      void afterWrite(SET_ASIDE, ws)
    },
  })
  return {
    busy: computed(() => op.isPending.value),
    async start() {
      if (op.isPending.value) return
      const yes = await confirm({
        title: 'Set aside the damaged change records?',
        body: 'Finzytrack moves them out of the activity list into a folder beside it. Nothing is deleted, and nothing in your ledger changes. The changes they belong to can no longer be undone.',
        action: 'Set aside',
      })
      if (yes) op.mutate(newRequestId())
    },
  }
}
