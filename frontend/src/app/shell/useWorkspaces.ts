// The switcher's list for the shell (CAP-WS-SWITCH; S0196): `GET /api/workspaces` through Vue Query (ADR-0037), read
// each time the list opens (`open` true) and never while it is closed; no poll, and no press writes it (the press is
// the switch's own, `useSwitch.open`, behind S0195's fence), so it adds no order between a read and a press. A failed
// read is shown in the list, in the error's words: what happened and what to do (EP-27; round 1, V2).
import { useQuery } from '@tanstack/vue-query'
import { computed, type ComputedRef, type Ref } from 'vue'

import type { WorkspacesData } from '../../api/schemas'

import { readQuery, useApi } from '../../api/client'
import { AppError, clientError } from '../../api/errors'
import { switcherView, type SwitcherView } from './switcher'

/** `view`: the switcher list's view. `data`, `fetching`, `failed`: the raw read, for the workspace card (S0221). */
export function useWorkspaces(open: Ref<boolean>): {
  view: ComputedRef<SwitcherView>
  data: ComputedRef<WorkspacesData | undefined>
  fetching: ComputedRef<boolean>
  failed: ComputedRef<boolean>
} {
  const query = useQuery({
    ...readQuery(useApi(), '/api/workspaces', {}),
    enabled: open,
    staleTime: 0, // the statuses change (a drive plugged in, a switch): read again at every opening
    meta: { errors: 'state' }, // shown in the list, not the app's error path
  })
  const failure = computed(() => {
    const e = query.error.value
    if (e === null) return null
    return e instanceof AppError ? e : clientError('CLIENT_UNEXPECTED') // the API layer throws only AppError
  })
  return {
    view: computed(() => switcherView(query.data.value, failure.value, query.isFetching.value)),
    data: computed(() => query.data.value),
    fetching: computed(() => query.isFetching.value),
    failed: computed(() => failure.value !== null),
  }
}
