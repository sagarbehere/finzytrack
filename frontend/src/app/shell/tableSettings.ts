// The DataTable's column settings for one workspace (S0225; A-transactions.md Part B, B.1.4 "Per-table settings in
// scoped storage"; fixes S.6): the table port's store, over that workspace's browser storage, one key per table,
// `ft/v1/ws/<workspace key>/table/<tableId>`. The bytes it protects (O2): only those keys.
import type { TableSettingsStore } from '../../components/app/table/tablePort'
import type { WorkspaceStorage } from '../../platform/storage'

export function tableSettingsStore(storage: WorkspaceStorage): TableSettingsStore {
  return {
    read: (tableId) => storage.read(`table/${tableId}`),
    write: (tableId, value) => {
      storage.write(`table/${tableId}`, value)
    },
    remove: (tableId) => {
      storage.remove(`table/${tableId}`)
    },
  }
}
