<script setup lang="ts">
// A page address that names another workspace than the open one (S0220; ADR-0018; design/specs/verticals/
// A-transactions.md Part B, B.1.3): the open workspace's page is never shown under it, and nothing of the other
// workspace is read. The smallest truthful state: a heading and one way back, "Go to <page> in <open workspace>".
// The workspace card proper (its name, Open <it>, the unregistered key's words, the focus hand-off) is S0221's.
// The heading takes focus from the shell like a page's (`tabindex="-1"`: focusable by the shell, no Tab stop).
import { Button } from '../../components/ui/button'

const props = defineProps<{
  /** The page's name ("Accounts"). */
  page: string
  /** The open workspace's display name. */
  workspace: string
}>()
const emit = defineEmits<{ go: [] }>()
</script>

<template>
  <div class="flex flex-col items-start gap-3">
    <h1 tabindex="-1" class="text-page-title tracking-title font-bold focus-visible:outline-2">
      This page belongs to another workspace.
    </h1>
    <p class="text-muted-foreground">The workspace open now is {{ props.workspace }}.</p>
    <Button variant="outline" @click="emit('go')">Go to {{ props.page }} in {{ props.workspace }}</Button>
  </div>
</template>
