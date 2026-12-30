// [CAP-MCP-AGENT-SWITCH] The "Allow AI agents" switch's calls (S1038 fix round 1, the verifier's F5): `useAgents`
// reads the switch with `agents.get` and turns it with `agents.allow`, sending one new lower-case request id per press
// (shared-layer §2.8; the window's operations since S1038, BL-1036). Must not pass: the old route
// (`/api/app/agents`), a press without a request id, a reused id on a second press, a second post while one is pending.
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'

import { installApi } from '../../../../src/api/client'
import { installErrors } from '../../../../src/app/errors'
import { useAgents, type UseAgents } from '../../../../src/app/settings/useAgents'

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
const SWITCH = { allowed: false, desktop_config: '{}' }

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
})

async function rig(
  post: (body: Record<string, unknown>) => Promise<unknown> = (body) =>
    Promise.resolve({ data: { ...SWITCH, allowed: body['allowed'] } }),
) {
  const gets: unknown[][] = []
  const posts: unknown[][] = []
  const api = {
    get: (...a: unknown[]) => {
      gets.push(a)
      return Promise.resolve({ data: SWITCH })
    },
    post: (...a: unknown[]) => {
      posts.push(a)
      return post(a[2] as Record<string, unknown>)
    },
  }
  let agents: UseAgents | undefined
  const w = mount(
    defineComponent({
      setup() {
        agents = useAgents()
        return () => h('div')
      },
    }),
    {
      global: {
        plugins: [
          [VueQueryPlugin, { queryClient: new QueryClient() }],
          {
            install: (app) => {
              installApi(app, api as never)
              installErrors(app, { present: () => undefined } as never)
            },
          },
        ],
      },
    },
  )
  mounted.push(w)
  await flushPromises()
  if (agents === undefined) throw new Error('useAgents did not run')
  return { agents, gets, posts }
}

describe('[CAP-MCP-AGENT-SWITCH] useAgents calls the window operations', () => {
  it('reads the switch with agents.get', async () => {
    const { gets } = await rig()
    expect(gets.map((a) => a[0])).toEqual(['/api/ops/agents.get'])
  })

  it('posts agents.allow with a new request id for each press', async () => {
    const { agents, posts } = await rig()
    await agents.turn(true)
    await agents.turn(false)
    expect(posts.map((a) => a[0])).toEqual(['/api/ops/agents.allow', '/api/ops/agents.allow'])
    const bodies = posts.map((a) => a[2] as { request_id: string; allowed: boolean })
    expect(bodies.map((b) => b.allowed)).toEqual([true, false])
    for (const b of bodies) expect(b.request_id).toMatch(UUID)
    expect(bodies[0]?.request_id).not.toBe(bodies[1]?.request_id)
  })

  it('sends a second press while the first is pending not at all', async () => {
    let release: (v: unknown) => void = () => undefined
    const { agents, posts } = await rig(() => new Promise((resolve) => (release = resolve)))
    const first = agents.turn(true)
    await agents.turn(true)
    expect(posts).toHaveLength(1)
    release({ data: { ...SWITCH, allowed: true } })
    await first
  })
})
