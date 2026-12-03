<script setup lang="ts">
// The workspace card (S0221; ADR-0018; design/specs/verticals/A-transactions.md Part B, B.1.3): shown for an address
// that names another workspace than the open one, instead of a page. The open workspace's page is never shown under
// it, and nothing of the other workspace is read (only the app-scoped workspace list, for its name). Open <it> is the
// switcher's own press (the unsaved-edits question first, then the switch; the page at this address opens after it);
// a link never switches by itself. Go to <page> in <open workspace> leaves the card. What it says is `workspaceCard.ts`.
// The heading takes focus on mount only when focus is nowhere in particular (the body or the main region), so the
// shell's own hand-off after a switch or a page change is never overridden (the technical review's O7); it is no Tab
// stop (`tabindex="-1"`). A refused press shows its strip here in the switch's words (S0196's refusal path).
import { computed, nextTick, onMounted, ref } from 'vue'

import { Button } from '../../components/ui/button'
import type { Strip } from '../switch/view'
import { workspaceCardView, type WorkspaceCardView } from './workspaceCard'
import type { WorkspacesData } from '../../api/schemas'

const props = defineProps<{
  /** The key the address names. */
  target: string
  /** The page's name ("Accounts"). */
  page: string
  /** The open workspace's display name. */
  workspace: string
  /** The workspace list's last answer, whether it is being read, whether its read failed. */
  list: WorkspacesData | undefined
  fetching: boolean
  failed: boolean
  /** A refused Open press, in the switch's words. */
  refusal: Strip | null
}>()
const emit = defineEmits<{ open: [key: string]; go: [] }>()

const view = computed((): WorkspaceCardView =>
  workspaceCardView(props.target, props.list, props.fetching, props.failed),
)
const heading = ref<HTMLElement | null>(null)

onMounted(() => {
  void nextTick(() => {
    const active = document.activeElement
    if (active === null || active === document.body || active.id === 'main') heading.value?.focus()
  })
})
</script>

<template>
  <div class="flex flex-col items-start gap-3">
    <h1 ref="heading" tabindex="-1" class="text-page-title tracking-title font-bold focus-visible:outline-2">
      <template v-if="view.kind === 'registered'">
        This page belongs to the workspace “{{ view.name }}”, which is not open.
      </template>
      <template v-else-if="view.kind === 'unregistered'">
        This link names a workspace that is not on this computer.
      </template>
      <template v-else>This page belongs to another workspace.</template>
    </h1>
    <p class="text-muted-foreground">The workspace open now is {{ props.workspace }}.</p>
    <p
      v-if="props.refusal"
      role="alert"
      class="bg-notice-warning text-notice-warning-foreground rounded-md p-2 text-sm"
    >
      <strong class="font-semibold">{{ props.refusal.title }}</strong>
      {{ props.refusal.body }}
    </p>
    <div class="flex flex-wrap gap-2">
      <Button v-if="view.kind === 'registered'" @click="emit('open', props.target)">Open {{ view.name }}</Button>
      <Button variant="outline" @click="emit('go')">Go to {{ props.page }} in {{ props.workspace }}</Button>
    </div>
  </div>
</template>
