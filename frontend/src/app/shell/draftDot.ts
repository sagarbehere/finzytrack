// The sidebar's kept-draft dot (S1066; `components/app/draftDot.ts`): for the open workspace, once, the shell asks
// `transactions.drafts.get` (the window's own draft, one step) when the page has not said yet, so a draft kept from an
// earlier run shows its dot before the Transactions page is opened. A read that fails shows no dot (the page's own
// read says it when opened).
import { computed, watch, type ComputedRef } from 'vue'

import { useApi } from '../../api/client'
import { draftDotOf, setDraftDot } from '../../components/app/draftDot'

const DRAFT = '/api/w/{ws}/ops/transactions.drafts.get' as const

export function useDraftDot(ws: () => string | null): ComputedRef<boolean> {
  const api = useApi()
  watch(
    ws,
    (key) => {
      if (key === null || draftDotOf(key) !== undefined) return
      api.get(DRAFT, { path: { ws: key }, query: { limit: 1 } }).then(
        (answer) => {
          if (draftDotOf(key) !== undefined) return
          const draft = answer.data.draft
          setDraftDot(key, draft !== null && (draft.steps.total ?? draft.steps.items.length) > 0)
        },
        () => undefined,
      )
    },
    { immediate: true },
  )
  return computed(() => {
    const key = ws()
    return key !== null && draftDotOf(key) === true
  })
}
