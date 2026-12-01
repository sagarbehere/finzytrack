// CAP-UI-THEME's toggle (S0175): system → light → dark → system, stored as the pre-paint script reads it
// (`ft/v1/app/theme`, JSON; index.html), and with "system" the page follows an OS switch live, without a reload.
import { describe, expect, it } from 'vitest'

import { createTheme, nextTheme, parseTheme, themeLabel } from '../../../src/app/shell/theme'
import type { Storage } from '../../../src/platform/storage'

function fakeStorage(initial: Record<string, string> = {}): Storage & { data: Record<string, string> } {
  const data = { ...initial }
  return {
    data,
    read: (key) => (key in data ? (JSON.parse(data[key] ?? 'null') as unknown) : undefined),
    write: (key, value) => {
      data[key] = JSON.stringify(value)
    },
    remove: (key) => {
      Reflect.deleteProperty(data, key)
    },
  }
}

function fakeOs(dark: boolean) {
  const listeners = new Set<(e: { matches: boolean }) => void>()
  const query = {
    matches: dark,
    addEventListener: (_: 'change', l: (e: { matches: boolean }) => void) => listeners.add(l),
    removeEventListener: (_: 'change', l: (e: { matches: boolean }) => void) => listeners.delete(l),
  }
  return {
    query,
    flip(to: boolean) {
      query.matches = to
      for (const l of listeners) l({ matches: to })
    },
    listeners,
  }
}

describe('[CAP-UI-THEME] the theme toggle', () => {
  it('cycles system → light → dark → system', () => {
    expect(nextTheme('system')).toBe('light')
    expect(nextTheme('light')).toBe('dark')
    expect(nextTheme('dark')).toBe('system')
  })

  it('reads what the pre-paint script reads, and anything else as system', () => {
    expect(parseTheme('light')).toBe('light')
    expect(parseTheme('dark')).toBe('dark')
    for (const v of ['system', undefined, null, 'Dark', 3, {}]) expect(parseTheme(v)).toBe('system')
  })

  it('names the current choice and the next one, as the board does', () => {
    expect(themeLabel('system')).toBe('Theme: system. Switch to light')
    expect(themeLabel('light')).toBe('Theme: light. Switch to dark')
    expect(themeLabel('dark')).toBe('Theme: dark. Switch to system')
  })

  it('sets .dark from the choice, stores each choice, and follows an OS switch live only under system', () => {
    const storage = fakeStorage()
    const os = fakeOs(false)
    const root = document.createElement('html')
    const theme = createTheme({ storage, media: os.query, root })
    expect(theme.choice.value).toBe('system')
    expect(root.classList.contains('dark')).toBe(false)
    os.flip(true)
    expect(root.classList.contains('dark')).toBe(true) // live, no reload
    theme.cycle() // light
    expect(storage.data['theme']).toBe('"light"')
    expect(root.classList.contains('dark')).toBe(false)
    os.flip(false)
    os.flip(true)
    expect(root.classList.contains('dark')).toBe(false) // a stored choice wins over the OS
    theme.cycle() // dark
    expect(root.classList.contains('dark')).toBe(true)
    expect(storage.data['theme']).toBe('"dark"')
    theme.cycle() // system, and the OS is dark now
    expect(storage.data['theme']).toBe('"system"')
    expect(root.classList.contains('dark')).toBe(true)
    theme.stop()
    expect(os.listeners.size).toBe(0)
  })

  it('starts from the stored choice', () => {
    const theme = createTheme({
      storage: fakeStorage({ theme: '"dark"' }),
      media: fakeOs(false).query,
      root: document.createElement('html'),
    })
    expect(theme.choice.value).toBe('dark')
  })
})
