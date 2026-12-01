<script setup lang="ts">
// "Updating…" beside a page's title while its data is read again (S0203, the owner's "E3a plus a bar"; the bar runs
// across the top of the table's card, QueryState). A status: read aloud once when it appears, never takes focus.
const props = defineProps<{ updating: boolean }>()
</script>

<template>
  <span role="status" class="text-muted-foreground text-sm font-normal tracking-normal">
    {{ props.updating ? 'Updating…' : '' }}
  </span>
</template>
