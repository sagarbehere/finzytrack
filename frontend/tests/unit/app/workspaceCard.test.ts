// [CAP-UI-ROUTER] [ADR-0018] What the workspace card says (S0221; design/specs/verticals/A-transactions.md Part B,
// B.1.3), pure: an address naming another workspace than the open one names that workspace when the list has it, says
// the key is not on this computer only when the list answered without it, and claims neither before the list has
// answered or when the read failed. A re-read of the list keeps its last answer (S0221 verifier F1).
import { describe, expect, it } from 'vitest'

import { workspaceCardView } from '../../../src/app/pages/workspaceCard'
import { workspacesAnswers as W } from '../fixtures/workspaces'

const B = 'bbbbbbbbbbbbbbbb'

describe('[ADR-0018] workspaceCardView', () => {
  it('names a registered workspace and offers to open it', () => {
    expect(workspaceCardView(B, W.FOUR, false)).toEqual({ kind: 'registered', name: 'Business' })
  })

  it('says an unregistered key is not on this computer, only when the list answered', () => {
    expect(workspaceCardView('ffffffffffffffff', W.FOUR, false)).toEqual({ kind: 'unregistered' })
  })

  it('must not claim the key is unknown before the list has answered or when its read failed', () => {
    expect(workspaceCardView('ffffffffffffffff', undefined, false)).toEqual({ kind: 'unknown' })
    expect(workspaceCardView('ffffffffffffffff', undefined, true)).toEqual({ kind: 'unknown' })
    expect(workspaceCardView(B, W.FOUR, true)).toEqual({ kind: 'unknown' })
    // the app's own registry problem: the list holds nothing it can vouch for
    expect(workspaceCardView('ffffffffffffffff', W.APP_PROBLEM, false)).toEqual({ kind: 'unknown' })
  })
})
