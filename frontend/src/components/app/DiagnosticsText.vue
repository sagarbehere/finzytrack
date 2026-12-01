<script setup lang="ts">
// The diagnostics text, shown selected for the user to copy when the system refused the copy (S0203): no "copied"
// claim then. Focus moves to it (`select()`), so the copy key copies it at once.
import { nextTick, onMounted, ref } from 'vue'

const props = defineProps<{ text: string; copyKey: string; id: string }>()
const area = ref<HTMLTextAreaElement | null>(null)
onMounted(() => {
  void nextTick(() => {
    area.value?.focus()
    area.value?.select()
  })
})
</script>

<template>
  <div class="flex flex-col gap-1">
    <p :id="`${props.id}-hint`" role="status" class="text-sm">
      Finzytrack could not copy the text. Press {{ props.copyKey }} to copy it.
    </p>
    <textarea
      ref="area"
      readonly
      rows="7"
      aria-label="Diagnostics"
      :aria-describedby="`${props.id}-hint`"
      class="border-input bg-background w-full resize-none rounded-md border p-2 font-mono text-xs"
      :value="props.text"
    />
  </div>
</template>
