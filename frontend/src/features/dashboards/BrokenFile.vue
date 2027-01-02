<script setup lang="ts">
// A dashboard in the tabs whose file cannot be shown now (S2538 fix round 1, F4): a mistake in a file edited by hand, or
// one the system would not read. The tab stays with its choices and says why, in the backend's words; read again once
// the file is mended, it is the dashboard again.
import type { DashboardItem } from '../../api/schemas'
import { filled } from './words'

const props = defineProps<{ title: string; file: DashboardItem }>()
</script>

<template>
  <div class="flex flex-col gap-4">
    <h1 tabindex="-1" class="text-page-title tracking-title font-bold [overflow-wrap:anywhere] focus-visible:outline-2">
      {{ props.title }}
    </h1>
    <div class="bg-card shadow-card rounded-xl p-5 [overflow-wrap:anywhere]">
      <p class="font-semibold">This dashboard cannot be shown: its file has a mistake or cannot be read.</p>
      <p v-if="props.file.not_shown" class="mt-0.5">
        {{ filled(props.file.not_shown.template, props.file.not_shown.args) }}
      </p>
      <p class="text-muted-foreground mt-0.5">
        Correct dashboards/{{ props.file.path }} and read it again. Your choices for this dashboard are kept.
      </p>
    </div>
  </div>
</template>
