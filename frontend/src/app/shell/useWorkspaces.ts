// The switcher's list for the shell (CAP-WS-SWITCH; S0196): `GET /api/workspaces` through Vue Query (ADR-0037), read
// each time the list opens (`open` true) and never while it is closed; no poll, and no press writes it (the press is
// the switch's own, `useSwitch.open`, behind S0195's fence), so it adds no order between a read and a press. A failed
// read is shown in the list, in the error's words.
import { useQuery } from '@tanstack/vue-query'
import { computed, type ComputedRef, type Ref } from 'vue'

import { readQuery, useApi } from '../../api/client'
import { switcherView, type SwitcherView } from './switcher'

export function useWorkspaces(open: Ref<boolean>): { view: ComputedRef<SwitcherView> } {
  const query = useQuery({
    ...readQuery(useApi(), '/api/workspaces', {}),
    enabled: open,
    staleTime: 0, // the statuses change (a drive plugged in, a switch): read again at every opening
    meta: { errors: 'state' }, // shown in the list, not the app's error path
  })
  return {
    view: computed(() => switcherView(query.data.value, query.error.value?.message ?? null, query.isFetching.value)),
  }
}
