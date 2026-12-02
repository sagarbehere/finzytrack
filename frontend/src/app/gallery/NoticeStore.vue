<script setup lang="ts">
// One specimen's own notices store (S0207): the band and the bell inside it read `notices`, not the gallery app's.
import type { Notices } from '../notices'
import { provideNotices } from '../notices'

const props = defineProps<{ notices: Notices }>()
provideNotices(props.notices)
</script>

<template>
  <slot />
</template>
