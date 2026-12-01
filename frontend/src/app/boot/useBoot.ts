// The boot's state for the shell (CAP-DATA-BOOT; S0175): `GET /api/boot` through Vue Query (ADR-0037), asked again
// every BOOT_POLL_MS while the boot recovers or opens its workspace (S0184) and never after it has ended (the boot's
// state does not change then: a Retry or a blocked screen's action from the boot screen is a switch, S0195, and the
// switch's answer takes over the shell). Before the first answer the shell says it is starting; a request that
// fails is shown with the API layer's own message and a way to ask again.
import { useQuery } from '@tanstack/vue-query'
import { computed, type ComputedRef } from 'vue'

import { readQuery, useApi } from '../../api/client'
import { bootProblemScreen, type ProblemScreen } from '../switch/view'
import { bootNotices, bootPollMs, bootView, type BootView } from './view'

export type ShellBoot = BootView | { kind: 'starting' } | { kind: 'unreachable'; message: string }

export interface UseBoot {
  readonly view: ComputedRef<ShellBoot>
  /** The notices the server asks the band to show (S0184: interrupted saves it undid), in its words. */
  readonly notices: ComputedRef<readonly string[]>
  /** The boot's problem with its ways out (S0195: Retry, and Keep on the blocked screen), or null. */
  readonly problem: ComputedRef<ProblemScreen | null>
  /** The boot's facts for Copy diagnostics and the error path (S0203): the app's version and phase, and the registry
   * key of the workspace the boot opened (null until known). */
  readonly facts: ComputedRef<{ version: string | null; phase: string | null; workspaceKey: string | null }>
  /** Asks the server again (after a failed request). */
  retry(): void
}

export function useBoot(): UseBoot {
  const query = useQuery({
    ...readQuery(useApi(), '/api/boot', {}),
    refetchInterval: (q) => bootPollMs(q.state.data),
    meta: { errors: 'state' }, // the boot's screen shows a failed read (S0198: never also as a toast)
  })
  const view = computed((): ShellBoot => {
    if (query.data.value !== undefined) return bootView(query.data.value)
    if (query.error.value !== null) return { kind: 'unreachable', message: query.error.value.message }
    return { kind: 'starting' }
  })
  return {
    view,
    notices: computed(() => bootNotices(query.data.value)),
    problem: computed(() => (query.data.value === undefined ? null : bootProblemScreen(query.data.value))),
    facts: computed(() => {
      const data = query.data.value
      return {
        version: data?.app.version ?? null,
        phase: data?.app.phase ?? null,
        workspaceKey: data?.workspace?.key ?? null,
      }
    }),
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
