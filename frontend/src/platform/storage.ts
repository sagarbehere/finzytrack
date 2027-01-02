// The app's per-viewer settings in the browser's storage, under scoped keys `ft/v1/app/<name>` (ARCHITECTURE.md §3.1;
// the key the pre-paint script in index.html reads for the theme), and a workspace's under
// `ft/v1/ws/<workspace key>/<name>` (S0225: a table's column settings, `table/<tableId>`, one key per table per
// workspace; fixes S.6). Values are JSON. Storage can be missing, full or refused (a private window, blocked site
// data): a read then gives `undefined` and a write is dropped, so the app works the same without it, only forgetting
// the setting. `unsaved` is the lost-edits flag (BL-0097, S0202): the open workspace's display name while the page
// holds unsaved edits (S1066: the names of every workspace with steps not kept yet), never any edit content.
import type { WorkspaceKey } from '../domain/brands'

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

/** A workspace's settings: `table/<tableId>` (S0225, the DataTable's column settings); `dashboards.tabs` (S2538: the
 * open dashboards, each with its choices). */
type WorkspaceSetting = `table/${string}` | 'dashboards.tabs'

export interface WorkspaceStorage {
  read(name: WorkspaceSetting): unknown
  write(name: WorkspaceSetting, value: unknown): void
  remove(name: WorkspaceSetting): void
}

/** One workspace's settings in the browser's local storage, guarded as `browserStorage` is; it never reads or writes
 * another workspace's keys or the app's. */
export function workspaceStorage(key: WorkspaceKey): WorkspaceStorage {
  const prefix = `ft/v1/ws/${key}/`
  return {
    read(name) {
      try {
        const raw = window.localStorage.getItem(prefix + name)
        return raw === null ? undefined : (JSON.parse(raw) as unknown)
      } catch {
        return undefined
      }
    },
    write(name, value) {
      try {
        window.localStorage.setItem(prefix + name, JSON.stringify(value))
      } catch {
        // storage refused: the setting lasts until the page closes
      }
    },
    remove(name) {
      try {
        window.localStorage.removeItem(prefix + name)
      } catch {
        // storage refused: nothing was kept
      }
    },
  }
}
