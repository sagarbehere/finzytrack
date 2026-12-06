// [CAP-MCP-AGENT-SWITCH] The "Allow AI agents" section's state per answer of `GET /api/app/agents` (S0248, BL-0392;
// shared-layer §4.2: off by default; "turning it on shows the one-time setup for Claude Desktop"). The box shows the
// server's answer only, never a press before its answer.
import { describe, expect, it } from 'vitest'

import type { AgentsData } from '../../../../src/api/schemas'
import { agentsView, copyNote } from '../../../../src/app/settings/view'

const CONFIG = '{"mcpServers": {"finzytrack": {}}}'
const ON: AgentsData = { allowed: true, desktop_config: CONFIG }
const OFF: AgentsData = { allowed: false, desktop_config: CONFIG }

describe('[CAP-MCP-AGENT-SWITCH] the agents section', () => {
  // Must not pass: a box shown on (or pressable) before the server said anything
  it('before any answer: off and busy, no setup', () => {
    expect(agentsView(undefined, false)).toEqual({ checked: false, waiting: true, busy: true, config: null })
  })

  it('off: the box off, no setup', () => {
    expect(agentsView(OFF, false)).toEqual({ checked: false, waiting: false, busy: false, config: null })
  })

  it("on: the box on and the server's config to paste", () => {
    expect(agentsView(ON, false)).toEqual({ checked: true, waiting: false, busy: false, config: CONFIG })
  })

  it('a press in flight keeps the last answer, stays enabled (the focus stays) and is marked busy', () => {
    expect(agentsView(OFF, true)).toEqual({ checked: false, waiting: false, busy: true, config: null })
    expect(agentsView(ON, true)).toEqual({ checked: true, waiting: false, busy: true, config: CONFIG })
  })

  // Must not pass: "Copied." after a copy the system refused
  it('says copied only when the copy worked', () => {
    expect(copyNote(true)).toBe('Copied.')
    expect(copyNote(false)).not.toContain('Copied')
  })
})
