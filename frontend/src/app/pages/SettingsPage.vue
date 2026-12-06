<script setup lang="ts">
// The Settings page (S0248): the empty page template's header, and its one section so far, "Allow AI agents"
// (BL-0392). The Settings vertical (CAP-SET-TABS, its design pass) builds the rest and may restyle or move it.
import AgentsSection from '../settings/AgentsSection.vue'
import EmptyPage from './EmptyPage.vue'
</script>

<template>
  <div>
    <EmptyPage />
    <AgentsSection />
  </div>
</template>
