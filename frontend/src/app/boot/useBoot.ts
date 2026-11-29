// The boot's state for the shell (CAP-DATA-BOOT; S0175): `GET /api/boot` through Vue Query (ADR-0037), asked again
// every BOOT_POLL_MS while the boot recovers and never after it has ended (the server's state does not change then
// until a later slice adds Retry, BL-0154). Before the first answer the shell says it is starting; a request that
// fails is shown with the API layer's own message and a way to ask again.
import { useQuery } from '@tanstack/vue-query'
import { computed, type ComputedRef } from 'vue'

import { readQuery, useApi } from '../../api/client'
import { bootPollMs, bootView, type BootView } from './view'

export type ShellBoot = BootView | { kind: 'starting' } | { kind: 'unreachable'; message: string }

export interface UseBoot {
  readonly view: ComputedRef<ShellBoot>
  /** Asks the server again (after a failed request). */
  retry(): void
}

export function useBoot(): UseBoot {
  const query = useQuery({
    ...readQuery(useApi(), '/api/boot', {}),
    refetchInterval: (q) => bootPollMs(q.state.data),
  })
  const view = computed((): ShellBoot => {
    if (query.data.value !== undefined) return bootView(query.data.value)
    if (query.error.value !== null) return { kind: 'unreachable', message: query.error.value.message }
    return { kind: 'starting' }
  })
  return {
    view,
    retry() {
      void query.refetch()
    },
  }
}
