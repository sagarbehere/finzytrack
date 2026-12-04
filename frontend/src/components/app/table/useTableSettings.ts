// A table's column settings, live (S0225; A-transactions.md Part B, B.1.4 "Per-table settings in scoped storage"; fixes
// S.6): read once at mount from the store the app's port gives for the workspace open then (so a late write never
// lands in another workspace), parsed against the page's columns (`tableSettings.ts`), and written back only when a
// setting changed: a press at once, a drag once at its end (`preview` while it moves, `commit` when it ends). "Reset
// this table" removes the key and says "Table settings reset." with Undo, which puts back and writes the settings in
// force before the reset (overflow O8). The bytes it protects (O2): only that one key. Missing or refused storage leaves
// the defaults and says nothing (the store never throws); without a store the settings last for this visit.
import { shallowRef, watch, type ShallowRef } from 'vue'

import { showToast } from '../useToasts'
import {
  defaultSettings,
  parseSettings,
  sameSettings,
  storedSettings,
  type SettingsColumn,
  type TableSettings,
} from './tableSettings'
import type { TableSettingsStore } from './tablePort'

const RESET_TEXT = 'Table settings reset.'

export interface LiveTableSettings {
  readonly settings: Readonly<ShallowRef<TableSettings>>
  /** Sets and stores `next` (null: nothing changed, nothing written). */
  apply(next: TableSettings | null): void
  /** Shows `next` without storing it (a drag that moves). */
  preview(next: TableSettings | null): void
  /** Stores what is shown, if it differs from what was stored (a drag's end). */
  commit(): void
  /** Back to the page's defaults, with the Undo toast. */
  reset(): void
}

export function useTableSettings(
  tableId: string | null,
  columns: () => readonly SettingsColumn[],
  store: TableSettingsStore | null,
): LiveTableSettings {
  const kept = tableId === null ? null : store
  const settings = shallowRef(
    parseSettings(kept === null || tableId === null ? undefined : kept.read(tableId), columns()),
  )
  /** What storage holds now (as read, or as last written), so an unchanged setting writes nothing. */
  let stored = settings.value

  function write(next: TableSettings): void {
    stored = next
    if (kept !== null && tableId !== null) kept.write(tableId, storedSettings(next))
  }
  function commit(): void {
    if (!sameSettings(settings.value, stored)) write(settings.value)
  }

  // A page that changes its columns (a release adding one, a mode): the settings are read again against them.
  watch(
    () =>
      columns()
        .map((c) => c.id)
        .join('\u0000'),
    () => {
      settings.value = parseSettings(storedSettings(settings.value), columns())
      stored = parseSettings(storedSettings(stored), columns())
    },
  )

  return {
    settings,
    apply(next) {
      if (next === null) return
      settings.value = next
      commit()
    },
    preview(next) {
      if (next !== null) settings.value = next
    },
    commit,
    reset() {
      const before = settings.value
      const defaults = defaultSettings(columns())
      settings.value = defaults
      stored = defaults
      if (kept !== null && tableId !== null) kept.remove(tableId)
      showToast({
        tone: 'info',
        title: RESET_TEXT,
        action: {
          label: 'Undo',
          run: () => {
            settings.value = before
            write(before)
          },
        },
      })
    },
  }
}
