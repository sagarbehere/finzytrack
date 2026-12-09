<script setup lang="ts">
// The one undo flow of the open workspace (S0280, S-U2 U2-10): the shell mounts it once per open workspace (keyed by
// it, so a switch ends it), and every Undo press reaches it through `requestUndo` (`undoRequests.ts`). It draws the
// Undo preview: ProposalReview in Undo's words, with the line naming the change it undoes (board 5).
import { onBeforeUnmount } from 'vue'

import ProposalReview from './ProposalReview.vue'
import { registerUndoHost } from './undoRequests'
import { useUndo } from './useUndo'

const props = defineProps<{ ws: string }>()

const undo = useUndo(props.ws)
const release = registerUndoHost(undo.port)
onBeforeUnmount(release)
</script>

<template>
  <ProposalReview :flow="undo.flow" :undoing="undo.undoing.value" />
</template>
