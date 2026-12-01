<script setup lang="ts">
// The empty state (ADR-0035; L9-14; S0203, the owner's pick E4a): inside the table's card, under its kept header, a
// short title, one line that says why it is empty and what to do (visual-language §12), and at most one button for
// that next step. The same look serves "nothing matches this filter" and "nothing here yet", each with its own words.
import { Button } from '../ui/button'

const props = defineProps<{
  title: string
  body: string
  /** The one next step's label; the press emits `action`. */
  action?: string
}>()
const emit = defineEmits<{ action: [] }>()
</script>

<template>
  <div class="flex flex-col items-center gap-1 px-5 py-10 text-center">
    <p class="font-semibold">{{ props.title }}</p>
    <p class="text-muted-foreground text-sm">{{ props.body }}</p>
    <Button v-if="props.action" variant="outline" size="sm" class="mt-2" @click="emit('action')">
      {{ props.action }}
    </Button>
  </div>
</template>
