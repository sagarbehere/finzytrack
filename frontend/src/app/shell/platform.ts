// The platform facts the shell's parts read (S0175): whether shortcuts use ⌘ or Ctrl. Provided once per app.
import { inject, type App, type InjectionKey } from 'vue'

import { ariaKeys, keysText, type KeyAction } from '../../components/app/keyGroups'

export interface ShellPlatform {
  readonly apple: boolean
}

const platformKey: InjectionKey<ShellPlatform> = Symbol('ft-shell-platform')

export function installPlatform(app: App, platform: ShellPlatform): void {
  app.provide(platformKey, platform)
}

export interface ShellPlatformTools extends ShellPlatform {
  /** The action's shortcut as the UI shows it: `⌘1` or `Ctrl+1` (the key registry's, S0295). */
  readonly hint: (action: KeyAction) => string
  /** The action's shortcut as `aria-keyshortcuts` names it: `Meta+1` or `Control+1`. */
  readonly keys: (action: KeyAction) => string
}

export function usePlatform(): ShellPlatformTools {
  const platform = inject(platformKey)
  if (platform === undefined) throw new Error('usePlatform: no platform installed')
  return {
    ...platform,
    hint: (action) => keysText(action, platform.apple),
    keys: (action) => ariaKeys(action, platform.apple),
  }
}
