<script setup lang="ts">
// A civil date as ISO `YYYY-MM-DD`, as the server wrote it (ADR-0023: dates display as ISO in tables; INV-07; S0222),
// in a `time` element so assistive technology reads it as a date.
import type { CivilDate } from '../../domain/brands'

const props = defineProps<{ date: CivilDate }>()
</script>

<template>
  <time class="whitespace-nowrap tabular-nums" :datetime="props.date">{{ props.date }}</time>
</template>
