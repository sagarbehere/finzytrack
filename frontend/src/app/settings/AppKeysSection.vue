<script setup lang="ts">
// "AI apps" on the placeholder Settings page, minimal (S0323, BL-0518 K1a): one button that gives a new AI app its own
// key (ConnectAppDialog). The list of keys, rename, revoke and the other states of
// `design/specs/verticals/S-K-ai-app-keys.md` §9 are Settings → AI apps (K3a), which replaces this section.
// Keyboard (INV-33): Tab reaches "Connect an AI app…", Enter or Space opens the dialog; focus comes back here on close.
import { ref, useTemplateRef } from 'vue'

import { Button } from '../../components/ui/button'
import ConnectAppDialog from './ConnectAppDialog.vue'

const open = ref(false)
const dialog = useTemplateRef<InstanceType<typeof ConnectAppDialog>>('dialog')

function connect(): void {
  dialog.value?.reset()
  open.value = true
}
</script>

<template>
  <section aria-labelledby="app-keys-heading" class="mt-6 flex max-w-2xl flex-col gap-3">
    <h2 id="app-keys-heading" class="text-lg font-semibold">AI apps</h2>
    <p class="text-muted-foreground text-sm">
      Each AI app gets its own key, so Activity shows which app made each change.
    </p>
    <div>
      <Button type="button" variant="outline" @click="connect">Connect an AI app…</Button>
    </div>
    <ConnectAppDialog ref="dialog" v-model:open="open" />
  </section>
</template>
