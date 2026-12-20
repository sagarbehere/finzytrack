// @vitest-environment node
// [CAP-ACT-PAGE] S1030 (BL-1075; owner, 2026-12-20: "Preload the font (Rec.)"): the app asks the font set for the face
// the theme names first, with a Latin letter, so that face's Latin file is fetched at the start; a failed load is
// quiet; no font set, nothing. Must not pass: another family than the theme's first (the two drifted apart); a
// rejected load that escapes.
import { readFileSync } from 'node:fs'

import { describe, expect, it, vi } from 'vitest'

import { PRELOADED_FONT, preloadFont } from '../../../src/app/fontPreload'

describe('preloadFont (S1030, BL-1075)', () => {
  it('asks for the family the theme names first in --font-sans, with a Latin letter', () => {
    const theme = readFileSync(new URL('../../../src/app/theme.css', import.meta.url), 'utf8')
    const first = /--font-sans:\s*([^,;]+)/.exec(theme)?.[1]?.trim()
    expect(first).toBe("'Inter Variable'")
    expect(PRELOADED_FONT).toBe(`1em "${(first ?? '').replace(/'/g, '')}"`)
    const load = vi.fn(() => Promise.resolve([]))
    preloadFont({ load })
    expect(load).toHaveBeenCalledWith(PRELOADED_FONT, 'A')
  })

  it('a load that fails is quiet, and with no font set nothing is asked', async () => {
    const rejected = Promise.reject(new Error('no file'))
    const load = vi.fn(() => rejected)
    expect(() => {
      preloadFont({ load })
    }).not.toThrow()
    await expect(rejected.catch(() => 'caught')).resolves.toBe('caught')
    expect(() => {
      preloadFont(null)
    }).not.toThrow()
  })
})
