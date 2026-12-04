// What the DataTable needs from the app (A-transactions.md Part B, B.1.4 "Files"): components/app reaches neither the
// platform nor the app, so the app provides a port, as `diagnostics.ts` does: the clipboard (`platform/clipboard.ts`)
// and whether ⌘ or Ctrl is the command key; and (S0225) the open workspace's storage for each table's column settings,
// `ft/v1/ws/<workspace key>/table/<tableId>` (`platform/storage.ts`'s `workspaceStorage`). AppShell provides it; so
// does the gallery's shell harness. Without a port the table copies nothing and says "The system did not allow
// copying." (it never claims a copy), and keeps its column settings for the visit only.
import { inject, provide, type InjectionKey } from 'vue'

export interface TablePort {
  /** Puts `text` on the clipboard; false when the system refused. */
  copy(text: string): Promise<boolean>
  /** ⌘ is the command key (macOS), else Ctrl. */
  readonly apple: boolean
  /** The column settings of the workspace open now, one value per table id; a table takes it once, when it mounts, so
   * a late write (Reset's Undo after a switch) never lands in another workspace. Null with no workspace open. */
  readonly settings?: () => TableSettingsStore | null
}

/** One workspace's column settings; it never throws (refused storage reads nothing and keeps nothing). */
export interface TableSettingsStore {
  read(tableId: string): unknown
  write(tableId: string, value: unknown): void
  remove(tableId: string): void
}

const key: InjectionKey<TablePort> = Symbol('ft-table')

export function provideTablePort(port: TablePort): void {
  provide(key, port)
}

const NO_PORT: TablePort = { copy: () => Promise.resolve(false), apple: false }

export function useTablePort(): TablePort {
  return inject(key, NO_PORT)
}
