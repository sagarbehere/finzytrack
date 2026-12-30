// An open cell editor's key press, read once for every editor (S0237 `CellEditor`; S1055: the typed editors): the
// exit it asks for (`editorKey`: Enter, Tab, Shift+Tab, Esc, and ⌘F on the platform, R2-D1), or null, when the key
// stays in the editor's field (its text keys, ⌘A ⌘C ⌘X ⌘V ⌘Z among them, as in any text field). S1066: and the page's
// save keys the table is given (⌘S, ⌘↵: keep the edit, then save; R2-T8).
import { inject, type InjectionKey } from 'vue'

import { pressFacts, type KeyAction } from '../keyGroups'
import { imeKey } from '../typing'
import { editorKey, type EditorExit } from './gridKeys'
import { useTablePort } from './tablePort'

/** The page's save keys the table hands its open cell (S1066, R2-T8; `DataTable`'s `saveActions`). */
export const SAVE_ACTIONS: InjectionKey<() => readonly KeyAction[]> = Symbol('ft-table-save-actions')

/** A reader of the editor's key presses, for the platform of the table's port (⌘ on Apple, else Ctrl). */
export function useEditorExit(): (e: KeyboardEvent) => EditorExit | null {
  const { apple } = useTablePort()
  const save = inject(SAVE_ACTIONS, () => [])
  return (e) => editorKey({ ...pressFacts(e), isComposing: e.isComposing || imeKey(e), inField: true }, apple, save())
}
