<script setup lang="ts" generic="B, L">
// The editor of the cell being edited (S1055, A-transactions TS15; B.2.3 "Editors in cells"), chosen by its column's
// `editor.kind`: the plain text editor (`CellEditor`, S0237), the flag, the tags and links as chips, and the account
// and commodity pickers (`../editors/`). Each starts from the same facts (the start text, whether it is selected, the
// column's header as its name) and ends through the table's one `done`, giving back text. S1058 (TS16): the posting
// editor of an amount cell (`../editors/PostingEditor.vue`), which also gives its change.
import AccountCellEditor from '../editors/AccountCellEditor.vue'
import ChipsCellEditor from '../editors/ChipsCellEditor.vue'
import CommodityCellEditor from '../editors/CommodityCellEditor.vue'
import FlagCellEditor from '../editors/FlagCellEditor.vue'
import type { PostingChange } from '../editors/postingForm'
import PostingEditor from '../editors/PostingEditor.vue'
import CellEditor from './CellEditor.vue'
import type { EditorExit } from './gridKeys'
import type { CellEditor as CellEditorOf } from './types'

const props = defineProps<{
  editor: CellEditorOf<B, L>
  block: B
  // eslint-disable-next-line @typescript-eslint/no-redundant-type-constituents -- L is the table's generic line type; a block column passes none
  line: L | undefined
  /** S1058: the block's lines and the edited line's index (the posting editor reads the booked rows). */
  lines: readonly L[]
  lineIndex: number
  start: string
  selectAll: boolean
  label: string
  done: (how: EditorExit | 'blur', value: string, posting?: PostingChange) => void
}>()

const original = props.editor.value(props.block, props.line)
/** The posting editor's server check, bound to this cell (S1074); none when the column gives none. */
const check = (() => {
  const editor = props.editor
  if (editor.kind !== 'posting' || editor.check === undefined) return undefined
  const ask = editor.check
  return (change: PostingChange) => ask(props.block, props.lines, props.lineIndex, change)
})()
</script>

<template>
  <FlagCellEditor
    v-if="props.editor.kind === 'flag'"
    :start="props.start"
    :select-all="props.selectAll"
    :label="props.label"
    :original="original"
    :done="props.done"
  />
  <ChipsCellEditor
    v-else-if="props.editor.kind === 'chips'"
    :start="props.start"
    :select-all="props.selectAll"
    :label="props.label"
    :original="original"
    :done="props.done"
  />
  <AccountCellEditor
    v-else-if="props.editor.kind === 'account'"
    :ws="props.editor.ws"
    :open-on="props.editor.openOn(props.block, props.line)"
    :start="props.start"
    :select-all="props.selectAll"
    :label="props.label"
    :held="original"
    :done="props.done"
  />
  <CommodityCellEditor
    v-else-if="props.editor.kind === 'commodity'"
    :ws="props.editor.ws"
    :start="props.start"
    :select-all="props.selectAll"
    :label="props.label"
    :held="original"
    :done="props.done"
  />
  <PostingEditor
    v-else-if="props.editor.kind === 'posting'"
    :ws="props.editor.ws"
    :read="props.editor.posting(props.block, props.lines, props.lineIndex)"
    :start="props.start"
    :select-all="props.selectAll"
    :label="props.label"
    :original="original"
    :done="props.done"
    :check="check"
  />
  <CellEditor v-else :start="props.start" :select-all="props.selectAll" :label="props.label" :done="props.done" />
</template>
