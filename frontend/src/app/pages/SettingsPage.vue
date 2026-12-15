<script setup lang="ts">
// The Settings page (S0248): the empty page template's header, and its sections so far, "Allow AI agents"
// (BL-0392) and "AI apps" (S0323, BL-0518). The Settings vertical (CAP-SET-TABS, its design pass)
// builds the rest and may restyle or move it.
import AgentsSection from '../settings/AgentsSection.vue'
import AppKeysSection from '../settings/AppKeysSection.vue'
import EmptyPage from './EmptyPage.vue'
</script>

<template>
  <div>
    <EmptyPage />
    <AgentsSection />
    <AppKeysSection />
  </div>
</template>
