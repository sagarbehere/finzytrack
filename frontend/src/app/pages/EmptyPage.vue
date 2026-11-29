<script setup lang="ts">
// An empty page template (S0175): the page header (visual-language §5): the page's title as its heading and its one
// line of description under it. Each vertical fills its page in its own slice, after its design step (roadmap §3.3).
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()
const title = computed(() => route.meta.title ?? '')
const description = computed(() => route.meta.description ?? '')
</script>

<template>
  <div>
    <h1 class="text-page-title tracking-title font-bold">{{ title }}</h1>
    <p class="text-muted-foreground mt-0.5">{{ description }}</p>
  </div>
</template>
