<!-- A component of ours that emits `click` with its own payload (S0175 verifier F3): `VendoredAttrs.vue` listens with
     a handler of that payload's type, which the listed `onClick` must not refuse. -->
<script setup lang="ts">
const emit = defineEmits<{ click: [id: string] }>()
</script>

<template>
  <span role="presentation" @keydown.enter="emit('click', 'row-1')">x</span>
</template>
