// S0194 (BL-0115; ADR-0040 amendment of 2026-11-30): the window's shell token comes from the global its host sets
// before the page's scripts run (the Tauri window's initialization script, BL-0095; the acceptance harness's
// addInitScript): `window.__FT_SHELL__ = {token}`. Anything else is no token (the sidecar then refuses every call).
import { describe, expect, it } from 'vitest'

import { shellToken } from '../../../src/platform/shellToken'

describe('[S0194] the shell token', () => {
  it('is read from __FT_SHELL__.token', () => {
    expect(shellToken({ __FT_SHELL__: { token: 'abc' } })).toBe('abc')
  })

  it('is null when the host set none, or set something else', () => {
    for (const host of [
      {},
      { __FT_SHELL__: null },
      { __FT_SHELL__: 'abc' },
      { __FT_SHELL__: { token: '' } },
      { __FT_SHELL__: { token: 7 } },
    ]) {
      expect(shellToken(host), JSON.stringify(host)).toBeNull()
    }
  })
})
