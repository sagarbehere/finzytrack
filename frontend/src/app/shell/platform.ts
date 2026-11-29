// The platform facts the shell's parts read (S0175): whether shortcuts use ⌘ or Ctrl. Provided once per app.
import { inject, type App, type InjectionKey } from 'vue'

import { keyHint } from './keymap'

export interface ShellPlatform {
  readonly apple: boolean
}

const platformKey: InjectionKey<ShellPlatform> = Symbol('ft-shell-platform')

export function installPlatform(app: App, platform: ShellPlatform): void {
  app.provide(platformKey, platform)
}

export interface ShellPlatformTools extends ShellPlatform {
  /** The shortcut as the UI shows it: `⌘1` or `Ctrl+1`. */
  readonly hint: (key: string) => string
  /** The shortcut as `aria-keyshortcuts` names it: `Meta+1` or `Control+1`. */
  readonly keys: (key: string) => string
}

export function usePlatform(): ShellPlatformTools {
  const platform = inject(platformKey)
  if (platform === undefined) throw new Error('usePlatform: no platform installed')
  return {
    ...platform,
    hint: (key) => keyHint(key, platform.apple),
    keys: (key) => `${platform.apple ? 'Meta' : 'Control'}+${key}`,
  }
}
