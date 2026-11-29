// The theme toggle (CAP-UI-THEME; S0175): the user picks system, light or dark, in that cycle (the board's button
// says "Theme: system. Switch to light"). The choice is stored where the pre-paint script reads it (`ft/v1/app/theme`,
// index.html), so the next start paints its first frame right; under "system" the page follows an OS switch live.
// One theme per app (`createTheme`, provided by `installTheme`), never a module-level store (EP-04).
import { inject, readonly, ref, type App, type InjectionKey, type Ref } from 'vue'

import type { Storage } from '../../platform/storage'

export type ThemeChoice = 'system' | 'light' | 'dark'

const CYCLE: Record<ThemeChoice, ThemeChoice> = { system: 'light', light: 'dark', dark: 'system' }

export function nextTheme(choice: ThemeChoice): ThemeChoice {
  return CYCLE[choice]
}

/** The stored value as the pre-paint script reads it: "light" or "dark", anything else is "system". */
export function parseTheme(value: unknown): ThemeChoice {
  return value === 'light' || value === 'dark' ? value : 'system'
}

export function themeLabel(choice: ThemeChoice): string {
  return `Theme: ${choice}. Switch to ${nextTheme(choice)}`
}

/** The OS's colour-scheme query: `matchMedia('(prefers-color-scheme: dark)')` in the browser. */
export interface DarkQuery {
  readonly matches: boolean
  addEventListener(type: 'change', listener: (e: { matches: boolean }) => void): void
  removeEventListener(type: 'change', listener: (e: { matches: boolean }) => void): void
}

export interface Theme {
  readonly choice: Readonly<Ref<ThemeChoice>>
  /** The next choice of the cycle, stored and applied at once. */
  cycle(): void
  /** Stops following the OS (for tests and app teardown). */
  stop(): void
}

export function createTheme(deps: { storage: Storage; media: DarkQuery; root: HTMLElement }): Theme {
  const { storage, media, root } = deps
  const choice = ref<ThemeChoice>(parseTheme(storage.read('theme')))
  const apply = (osDark: boolean) => {
    root.classList.toggle('dark', choice.value === 'dark' || (choice.value === 'system' && osDark))
  }
  const onOs = (e: { matches: boolean }) => {
    apply(e.matches)
  }
  media.addEventListener('change', onOs)
  apply(media.matches)
  return {
    choice: readonly(choice),
    cycle() {
      choice.value = nextTheme(choice.value)
      storage.write('theme', choice.value)
      apply(media.matches)
    },
    stop() {
      media.removeEventListener('change', onOs)
    },
  }
}

const themeKey: InjectionKey<Theme> = Symbol('ft-theme')

export function installTheme(app: App, theme: Theme): void {
  app.provide(themeKey, theme)
}

export function useTheme(): Theme {
  const theme = inject(themeKey)
  if (theme === undefined) throw new Error('useTheme: no theme installed')
  return theme
}
