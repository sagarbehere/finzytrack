<script setup lang="ts">
// "Allow AI agents" (S0248, BL-0392; shared-layer §4.2; CAP-MCP-AGENT-SWITCH): one box, off by default, and, while it
// is on, the one-time setup for Claude Desktop: its config for this install and Copy. Minimal on purpose: the Settings
// vertical's design pass may restyle or move it. Keyboard (INV-33): Tab reaches the box (Space turns it), the config
// (a focusable region) and Copy (Enter); focus stays where it was after a press.
import { ref, useId } from 'vue'

import { Button } from '../../components/ui/button'
import { Checkbox } from '../../components/ui/checkbox'
import { useClipboard } from '../../components/app/clipboard'
import { useAgents } from './useAgents'
import { copyNote } from './view'

const copyText = useClipboard()
const { view, failure, turn } = useAgents()
const boxId = useId()
const helpId = useId()
const configId = useId()
const note = ref<string | null>(null)

function changed(value: boolean | 'indeterminate'): void {
  note.value = null
  void turn(value === true)
}

async function copy(text: string): Promise<void> {
  note.value = copyNote(await copyText(text))
}
</script>

<template>
  <section aria-labelledby="agents-heading" class="mt-6 flex max-w-2xl flex-col gap-3">
    <h2 id="agents-heading" class="text-lg font-semibold">AI agents</h2>
    <p v-if="failure !== null" role="alert" class="text-destructive text-sm">{{ failure }}</p>
    <div class="flex flex-col gap-0.5">
      <label :for="boxId" class="flex items-center gap-2 font-medium">
        <Checkbox
          :id="boxId"
          :model-value="view.checked"
          :disabled="view.waiting"
          :aria-busy="view.busy"
          :aria-describedby="helpId"
          @update:model-value="changed"
        />
        Allow AI agents
      </label>
      <p :id="helpId" class="text-muted-foreground pl-6 text-sm">
        Lets an AI app on this computer, such as Claude Desktop, read your ledger through Finzytrack. Off by default.
      </p>
    </div>
    <div v-if="view.config !== null" class="bg-card flex flex-col gap-2 rounded-md border p-3">
      <h3 class="font-medium">Connect Claude Desktop (once)</h3>
      <ol class="list-decimal pl-5 text-sm">
        <li>In Claude Desktop, open Settings, then Developer, then Edit Config.</li>
        <li>Paste this into the file. If it already has "mcpServers", add only the "finzytrack" part inside it.</li>
        <li>Save the file, then quit and open Claude Desktop again.</li>
      </ol>
      <pre
        :id="configId"
        tabindex="0"
        role="region"
        aria-label="Claude Desktop config"
        class="bg-background max-w-full overflow-x-auto rounded-md border p-2 font-mono text-xs whitespace-pre"
        >{{ view.config }}</pre>
      <div class="flex items-center gap-3">
        <Button type="button" variant="outline" :aria-describedby="configId" @click="copy(view.config)">Copy</Button>
        <p role="status" class="text-muted-foreground text-sm">{{ note ?? '' }}</p>
      </div>
      <p class="text-muted-foreground text-sm">Finzytrack must be open while Claude uses it.</p>
    </div>
  </section>
</template>
