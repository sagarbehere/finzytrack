// "Allow AI agents" for the Settings page (S0248, BL-0392; shared-layer §4.2): `agents.get` through Vue Query, and a
// press that turns it on or off with `agents.allow` (S1038: the window's operations; sent once with its request id, a
// second press waits for the first). The
// box follows the server's answer: a refusal (AGENT_SWITCH_NOT_SAVED: agents are off) goes to the app's error path and
// the switch is read again, so the box never shows a state the server does not hold. The answer is the new state (a
// config write's one refresh, `afterWrite`, reads nothing for an app write; S1057).
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, ref, type ComputedRef } from 'vue'

import { useAfterWrite } from '../../api/afterWrite'
import { readQuery, useApi } from '../../api/client'
import { newRequestId } from '../../api/requestId'
import { useErrors } from '../errors'
import { agentsView, type AgentsView } from './view'

const ALLOW = '/api/ops/agents.allow' as const

export interface UseAgents {
  readonly view: ComputedRef<AgentsView>
  /** The first read failed, in the error's words (the page shows it). */
  readonly failure: ComputedRef<string | null>
  readonly turn: (on: boolean) => Promise<void>
}

export function useAgents(): UseAgents {
  const api = useApi()
  const client = useQueryClient()
  const afterWrite = useAfterWrite()
  const errors = useErrors()
  const read = readQuery(api, '/api/ops/agents.get', {})
  // The read is never aborted: a page left at once (⌘, then ⌘1) would otherwise cancel it mid-flight, a failed
  // request for nothing; it is one small answer, and the cache keeps it.
  const query = useQuery({
    queryKey: read.queryKey,
    queryFn: async () => (await api.get('/api/ops/agents.get', {})).data,
    meta: { errors: 'state' },
  })
  const pressing = ref(false)

  async function turn(on: boolean): Promise<void> {
    if (pressing.value) return
    pressing.value = true
    try {
      const answer = await api.post(ALLOW, {}, { request_id: newRequestId(), allowed: on })
      client.setQueryData(read.queryKey, answer.data)
      await afterWrite(ALLOW, null)
    } catch (thrown) {
      errors.present(thrown)
      await client.invalidateQueries({ queryKey: read.queryKey })
    } finally {
      pressing.value = false
    }
  }

  return {
    view: computed(() => agentsView(query.data.value, pressing.value)),
    failure: computed(() => (query.data.value === undefined && query.error.value ? query.error.value.message : null)),
    turn,
  }
}
