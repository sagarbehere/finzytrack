<script setup lang="ts">
// A guarded editor for the gallery's "Unsaved changes" section (S0202): one field whose text differs from the saved
// text is an unsaved edit, registered with `useUnsavedGuard` as every editor's will be. Save keeps the text (nothing is
// written anywhere). Every word is invented (INV-23).
import { computed, ref, useId } from 'vue'

import FormField from '../../components/app/FormField.vue'
import { useUnsavedGuard } from '../../components/app/useUnsavedGuard'
import { Button } from '../../components/ui/button'
import { Input } from '../../components/ui/input'

const props = defineProps<{ label: string; initial: string }>()
const saved = ref(props.initial)
const text = ref(props.initial)
const dirty = computed(() => text.value !== saved.value)
useUnsavedGuard(dirty)
const id = `g-guarded-${useId()}`
</script>

<template>
  <div class="flex max-w-md flex-col gap-3">
    <FormField :id="id" :label="props.label" help="Change it, then try to leave.">
      <template #default="{ attrs }">
        <Input v-bind="attrs" :model-value="text" @update:model-value="text = String($event)" />
      </template>
    </FormField>
    <div class="flex items-center gap-3">
      <Button variant="outline" :disabled="!dirty" @click="saved = text">Save</Button>
      <p class="text-muted-foreground text-sm">{{ dirty ? 'Not saved yet.' : 'Saved.' }}</p>
    </div>
  </div>
</template>
