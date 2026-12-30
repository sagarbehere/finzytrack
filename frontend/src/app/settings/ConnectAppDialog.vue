<script setup lang="ts">
// "Connect an AI app", minimal (S0323, BL-0518 K1a; `design/specs/verticals/S-K-ai-app-keys.md` §9 boards 4 and 5):
// the form (the app's name, its level, its changes per hour), then the new key shown once with Claude Desktop's config
// holding it. The key lives only in this dialog's memory: every close drops it (Done, Esc, Cancel: `open` turning false
// resets the dialog, whoever closed it), and so does leaving the page (design §3); no read keeps it (the answer is
// `no-store`). Every close takes DialogShell's one path (ADR-0035; the footer's `close`): while the create is in flight
// it is ignored (Cancel is disabled too), so a key the server made is always shown; a filled form asks "Discard unsaved
// changes?" first (S0323 round 1, verifier V-1, V-2). Settings → AI apps (K3a) replaces this with the list and every
// state. Keyboard (INV-33): focus starts on the name; Tab moves through the fields, the level's box, then Cancel and
// "Create key"; Enter in a field (the form's submit; `create` refuses a second one while busy) or on "Create key"
// creates; then focus is on "Copy key"; Done returns focus to the
// opener (DialogShell).
import { computed, nextTick, reactive, ref, useTemplateRef, watch } from 'vue'

import type { CreatedAgentKey } from '../../api/schemas'
import { useAfterWrite } from '../../api/afterWrite'
import { useApi } from '../../api/client'
import { AppError } from '../../api/errors'
import { newRequestId } from '../../api/requestId'
import DialogShell from '../../components/app/DialogShell.vue'
import FormField from '../../components/app/FormField.vue'
import { useFieldErrors } from '../../components/app/useFieldErrors'
import { Button } from '../../components/ui/button'
import { Checkbox } from '../../components/ui/checkbox'
import { Input } from '../../components/ui/input'
import { useClipboard } from '../../components/app/clipboard'
import { useErrors } from '../errors'
import { INITIAL, keyProblems, keyRequest, LEVELS, PER_HOUR_MOST, type KeyValues } from './keys'
import { copyNote } from './view'

const copyText = useClipboard()
const open = defineModel<boolean>('open', { default: false })

const FIELDS: readonly (keyof KeyValues)[] = ['name', 'may', 'perHour']
const [READ, CHANGE] = LEVELS as readonly [(typeof LEVELS)[number], (typeof LEVELS)[number]]
const values = reactive<KeyValues>({ ...INITIAL })
const form = useFieldErrors({
  fields: FIELDS,
  values: () => values,
  validate: keyProblems,
  paths: { perHour: '/per_hour' },
})
const errors = useErrors()
const CREATE = '/api/ops/agents.keys.create' as const
const api = useApi()
const afterWrite = useAfterWrite()
const busy = ref(false)
const shown = ref<CreatedAgentKey | null>(null)
const note = ref<string | null>(null)
const copyKey = useTemplateRef<InstanceType<typeof Button>>('copyKey')
const dirty = computed(
  () =>
    shown.value === null &&
    (values.name !== INITIAL.name || values.may !== INITIAL.may || values.perHour !== INITIAL.perHour),
)

/** Ready for a new app: the form empty, no key kept. */
function reset(): void {
  Object.assign(values, INITIAL)
  form.reset()
  shown.value = null
  note.value = null
}

defineExpose({ reset })

// Every close drops the key and the form, whichever path closed the dialog (V-1: Done set `open` here, so a listener
// on the shell's `update:open` never ran).
watch(open, (now) => {
  if (!now) reset()
})

async function create(): Promise<void> {
  if (busy.value) return
  const attempt = form.submit()
  if (attempt === null) return
  busy.value = true
  try {
    const answer = await api.post(CREATE, {}, keyRequest(attempt.values, newRequestId()))
    shown.value = answer.data
    void afterWrite(CREATE, null) // a config write: the answer is the new key (S1057)
    await nextTick()
    const el = copyKey.value?.$el as HTMLElement | undefined
    el?.focus()
  } catch (thrown) {
    // A name another key has is the name field's error (the server's words), so the form stays as typed.
    if (thrown instanceof AppError && thrown.code === 'AGENT_KEY_NAME_TAKEN') {
      form.target(attempt).place([{ path: '/name', message: thrown.message }])
      return
    }
    errors.present(thrown, { form: form.target(attempt) })
  } finally {
    busy.value = false
  }
}

async function copy(text: string): Promise<void> {
  note.value = copyNote(await copyText(text))
}
</script>

<template>
  <DialogShell
    v-model:open="open"
    :title="shown === null ? 'Connect an AI app' : `Key for ${shown.entry.name}`"
    :description="shown === null ? 'Each AI app gets its own key.' : 'Finzytrack shows this key only now.'"
    :dirty="dirty"
    :busy="busy"
  >
    <form v-if="shown === null" novalidate class="flex flex-col gap-4" @submit.prevent="create" @keydown="form.onEnter">
      <FormField
        :id="form.id('name')"
        label="Name"
        help="A name you choose, such as the app's name. Finzytrack shows it in Activity."
        :error="form.error('name')"
        @leave="form.leave('name')"
      >
        <template #default="{ attrs }">
          <Input
            v-bind="{ ...attrs, autocomplete: 'off', maxlength: 60 }"
            :model-value="values.name"
            @update:model-value="values.name = String($event)"
          />
        </template>
      </FormField>
      <div class="flex flex-col gap-0.5">
        <label :for="form.id('may')" class="flex items-center gap-2 text-sm font-medium">
          <Checkbox
            :id="form.id('may')"
            :model-value="values.may === 'change'"
            :aria-describedby="`${form.id('may')}-help`"
            @update:model-value="values.may = $event === true ? 'change' : 'read'"
          />
          It may also save changes
        </label>
        <p :id="`${form.id('may')}-help`" class="text-muted-foreground pl-6 text-sm">
          {{ values.may === 'change' ? `${CHANGE.label}: ${CHANGE.help}` : `${READ.label}: ${READ.help}` }}
        </p>
      </div>
      <FormField
        :id="form.id('perHour')"
        label="Changes per hour"
        :help="`At most this many saves in any hour, from 1 to ${String(PER_HOUR_MOST)}.`"
        :error="form.error('perHour')"
        @leave="form.leave('perHour')"
      >
        <template #default="{ attrs }">
          <Input
            v-bind="{ ...attrs, inputmode: 'numeric', autocomplete: 'off' }"
            class="w-28 tabular-nums"
            :model-value="values.perHour"
            @update:model-value="values.perHour = String($event)"
          />
        </template>
      </FormField>
    </form>
    <div v-else class="flex flex-col gap-3">
      <p class="text-sm">Copy it now. If you lose it, revoke it and connect the app again.</p>
      <pre
        tabindex="0"
        role="region"
        aria-label="The key"
        class="bg-background max-w-full overflow-x-auto rounded-md border p-2 font-mono text-xs whitespace-pre"
        >{{ shown.key }}</pre>
      <h3 class="font-medium">An app on this computer (Claude Desktop)</h3>
      <ol class="list-decimal pl-5 text-sm">
        <li>In Claude Desktop, open Settings, then Developer, then Edit Config.</li>
        <li>Paste this into the file. If it already has "mcpServers", add only the "finzytrack" part inside it.</li>
        <li>Save the file, then quit and open Claude Desktop again.</li>
      </ol>
      <pre
        tabindex="0"
        role="region"
        aria-label="Claude Desktop config with the key"
        class="bg-background max-w-full overflow-x-auto rounded-md border p-2 font-mono text-xs whitespace-pre"
        >{{ shown.desktop_config }}</pre>
      <div class="flex flex-wrap items-center gap-2">
        <Button ref="copyKey" type="button" variant="outline" @click="copy(shown.key)">Copy key</Button>
        <Button type="button" variant="outline" @click="copy(shown.desktop_config)">Copy config</Button>
        <p role="status" class="text-muted-foreground text-sm">{{ note ?? '' }}</p>
      </div>
    </div>
    <template #footer="{ close }">
      <template v-if="shown === null">
        <Button type="button" variant="outline" :disabled="busy" @click="close">Cancel</Button>
        <Button type="button" :disabled="busy" @click="create">Create key</Button>
      </template>
      <Button v-else type="button" @click="close">Done</Button>
    </template>
  </DialogShell>
</template>
