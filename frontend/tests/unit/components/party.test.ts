// S1048 (BL-1138): an outside AI app over MCP is `isAiApp`, the one reading of the kind 'agent' in src: the "as
// claimed" note, the Undo chain by key and the agent mark follow it; the window and the built-in assistant never do.
import { describe, expect, it } from 'vitest'

import { isAiApp } from '../../../src/components/app/party'

describe('isAiApp', () => {
  it.each([
    ['window', false],
    ['agent', true],
    ['assistant', false],
  ] as const)('%s → %s', (kind, app) => {
    expect(isAiApp({ kind })).toBe(app)
  })
})
