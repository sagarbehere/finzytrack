<script setup lang="ts">
// An empty page template (S0175): the page's title as its heading. Each vertical fills its page in its own slice,
// after its design step (roadmap §3.3).
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()
const title = computed(() => route.meta.title ?? '')
</script>

<template>
  <h1 class="text-page-title tracking-title font-bold">{{ title }}</h1>
</template>
