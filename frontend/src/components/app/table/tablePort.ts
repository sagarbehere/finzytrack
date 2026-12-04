// What the DataTable needs from the app (A-transactions.md Part B, B.1.4 "Files"): components/app reaches neither the
// platform nor the app, so the app provides a port, as `diagnostics.ts` does: the clipboard (`platform/clipboard.ts`)
// and whether ⌘ or Ctrl is the command key. AppShell provides it; so does the gallery's table page. Without a port the
// table copies nothing and says "The system did not allow copying." (it never claims a copy).
import { inject, provide, type InjectionKey } from 'vue'

export interface TablePort {
  /** Puts `text` on the clipboard; false when the system refused. */
  copy(text: string): Promise<boolean>
  /** ⌘ is the command key (macOS), else Ctrl. */
  readonly apple: boolean
}

const key: InjectionKey<TablePort> = Symbol('ft-table')

export function provideTablePort(port: TablePort): void {
  provide(key, port)
}

const NO_PORT: TablePort = { copy: () => Promise.resolve(false), apple: false }

export function useTablePort(): TablePort {
  return inject(key, NO_PORT)
}
