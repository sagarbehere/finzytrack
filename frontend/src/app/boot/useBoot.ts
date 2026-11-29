// The boot's state for the shell (CAP-DATA-BOOT; S0175): `GET /api/boot` through Vue Query (ADR-0037), asked again
// every BOOT_POLL_MS while the boot recovers or opens its workspace (S0184) and never after it has ended (the server's state does not change then
// until a later slice adds Retry, BL-0154). Before the first answer the shell says it is starting; a request that
// fails is shown with the API layer's own message and a way to ask again.
import { useQuery } from '@tanstack/vue-query'
import { computed, type ComputedRef } from 'vue'

import { readQuery, useApi } from '../../api/client'
import { bootNotices, bootPollMs, bootView, type BootView } from './view'

export type ShellBoot = BootView | { kind: 'starting' } | { kind: 'unreachable'; message: string }

export interface UseBoot {
  readonly view: ComputedRef<ShellBoot>
  /** The notices the server asks the band to show (S0184: interrupted saves it undid), in its words. */
  readonly notices: ComputedRef<readonly string[]>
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
    notices: computed(() => bootNotices(query.data.value)),
    retry() {
      void query.refetch()
    },
  }
}

/** The heading of a boot screen, which is also the window's title while it shows (S0175 verifier F7). A problem's
 * heading is the server's message; the others are the shell's own short texts. */
export function bootHeading(view: Exclude<ShellBoot, { kind: 'ready' }>): string {
  switch (view.kind) {
    case 'starting':
      return 'Starting Finzytrack…'
    case 'recovering':
      return 'Checking for unfinished saves…'
    case 'opening':
      return `Opening ${view.workspace.name}…`
    case 'welcome':
      return 'Welcome to Finzytrack'
    case 'problem':
    case 'unreachable':
      return view.message
  }
}
