// The app's per-viewer settings in the browser's storage, under scoped keys `ft/v1/app/<name>` (ARCHITECTURE.md §3.1;
// the key the pre-paint script in index.html reads for the theme). Values are JSON. Storage can be missing, full or
// refused (a private window, blocked site data): a read then gives `undefined` and a write is dropped, so the app
// works the same without it, only forgetting the setting. `unsaved` is the lost-edits flag (BL-0097, S0202): the open
// workspace's display name while the page holds unsaved edits, never any edit content.

/** The settings kept in storage; one closed list, so a key cannot be misspelt. */
type AppSetting = 'theme' | 'sidebar-width' | 'unsaved'

export interface Storage {
  read(key: AppSetting): unknown
  write(key: AppSetting, value: unknown): void
  remove(key: AppSetting): void
}

const PREFIX = 'ft/v1/app/'

/** The browser's local storage, or none: every access is guarded. */
export function browserStorage(): Storage {
  return {
    read(key) {
      try {
        const raw = window.localStorage.getItem(PREFIX + key)
        return raw === null ? undefined : (JSON.parse(raw) as unknown)
      } catch {
        return undefined
      }
    },
    write(key, value) {
      try {
        window.localStorage.setItem(PREFIX + key, JSON.stringify(value))
      } catch {
        // storage refused: the setting lasts until the page closes
      }
    },
    remove(key) {
      try {
        window.localStorage.removeItem(PREFIX + key)
      } catch {
        // storage refused: nothing was kept
      }
    },
  }
}
