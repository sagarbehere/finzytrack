// @vitest-environment node
// [CAP-ACT-PAGE] S1030 (BL-1075; owner, 2026-12-20: "Preload the font (Rec.)"): the app asks the font set for the face
// the theme names first, with a Latin letter, so that face's Latin file is fetched at the start; a failed load is
// quiet; no font set, nothing; both entry points call it. Must not pass: another family than the theme's first (the
// two drifted apart); a rejected load that escapes; an entry point that no longer calls it.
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

  it('a load that fails is quiet: no unhandled rejection, and with no font set nothing is asked', async () => {
    // A plain function, not vi.fn (which settles what it returns), and no catch of the test's own on the promise, so
    // only preloadFont's own catch can keep the rejection from being unhandled (S1030 verifier F-1).
    const seen: unknown[] = []
    const onUnhandled = (reason: unknown): void => {
      seen.push(reason)
    }
    process.on('unhandledRejection', onUnhandled)
    try {
      expect(() => {
        preloadFont({ load: () => Promise.reject(new Error('no file')) })
      }).not.toThrow()
      await new Promise((resolve) => setTimeout(resolve, 20))
      expect(seen).toEqual([])
    } finally {
      process.off('unhandledRejection', onUnhandled)
    }
    expect(() => {
      preloadFont(null)
    }).not.toThrow()
  })

  it.each(['../../../src/main.ts', '../../../src/app/perf/main.ts'])(
    '%s calls preloadFont() at its top level (S1030 verifier F-2)',
    (path) => {
      const source = readFileSync(new URL(path, import.meta.url), 'utf8')
      expect(source).toMatch(/^preloadFont\(\)$/m)
    },
  )
})
