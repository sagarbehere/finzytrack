<script setup lang="ts">
// "Open a dashboard" (S2538; B-boards "Picker", board 1; CAP-DASH-PICKER): every dashboard with its description, the
// shipped ones and then the person's own; one already in a tab says "Open" after it, and an edited shipped one
// "edited". Typing narrows the list, Enter opens or switches to the dashboard, Esc closes. It changes nothing.
import { computed } from 'vue'

import DialogShell from '../../components/app/DialogShell.vue'
import ChoiceList from './ChoiceList.vue'
import { titleOf, type OpenItem } from './reads'

const props = defineProps<{ items: readonly OpenItem[]; openIds: readonly string[] }>()
const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ pick: [id: string] }>()

const lineOf = (i: OpenItem) => ({
  key: i.id,
  label: titleOf(i),
  detail: [i.description, i.source === 'edited' ? 'edited' : null].filter((t) => t !== null).join(' · '),
  ...(props.openIds.includes(i.id) ? { mark: 'Open' } : {}),
})
const groups = computed(() =>
  [
    { name: 'Shipped with Finzytrack', lines: props.items.filter((i) => i.source !== 'yours').map(lineOf) },
    { name: 'Yours', lines: props.items.filter((i) => i.source === 'yours').map(lineOf) },
  ].filter((g) => g.lines.length > 0),
)
</script>

<template>
  <DialogShell v-model:open="open" title="Open a dashboard">
    <ChoiceList label="Dashboards" :groups="groups" none="No dashboard matches." @pick="emit('pick', $event)" />
  </DialogShell>
</template>
