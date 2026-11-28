<script setup lang="ts">
// A component whose own props share names with the declared attributes but not their HTML types, as Reka's
// CalendarRoot and DateFieldRoot declare `placeholder?: DateValue` (S0171 verifier F1). Its own types must win.
defineProps<{ placeholder?: number; id?: number; type?: 'a' | 'b'; disabled?: 'never' | 'always' }>()
</script>

<template>
  <span />
</template>
