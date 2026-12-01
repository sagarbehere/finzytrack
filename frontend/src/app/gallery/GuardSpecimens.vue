<script setup lang="ts">
// The gallery's unsaved-change guards (S0202; the owner's answers of 2026-12-01: "Two buttons everywhere
// (Recommended)" and "Name the workspace"): one question, "Discard unsaved changes?" with Cancel focused, before a tab
// switch (PageTabs over a guarded editor), and before a page leave, a workspace switch and the window's close request
// (BL-0095), which the buttons below stand in for (the gallery has no router, switcher or window to close: each asks
// through `confirmLeaveAll` as the shell does, and says what would have happened); and the notice band's lost-edits
// notice as the next start shows it. ⌘R asks nothing since S0203 (E10a: it reads the data again and keeps the edits).
// Every word and name is invented (INV-23).
import { ref } from 'vue'

import PageTabs from '../../components/app/PageTabs.vue'
import { confirmLeaveAll } from '../../components/app/useUnsavedGuard'
import { Button } from '../../components/ui/button'
import { createNotices, provideNotices } from '../notices'
import NoticeBand from '../shell/NoticeBand.vue'
import { lostEditsNotice } from '../shell/unsavedFlag'
import GuardedNote from './GuardedNote.vue'

const TABS = [
  { id: 'rules', label: 'Import rules' },
  { id: 'general', label: 'General' },
]
const tab = ref('rules')
const status = ref('Nothing left yet.')

async function leave(what: string): Promise<void> {
  status.value = (await confirmLeaveAll()) ? what : 'Stayed: the edits are kept.'
}

const notices = createNotices()
provideNotices(notices)
const notice = lostEditsNotice({ workspace: 'Home Books' })
if (notice !== null) notices.show(notice)
</script>

<template>
  <section aria-labelledby="g-guards" class="flex flex-col gap-4 rounded-xl bg-card p-5 shadow-card md:col-span-2">
    <h3 id="g-guards" class="font-semibold">Unsaved changes</h3>
    <PageTabs v-model="tab" :tabs="TABS" label="Settings">
      <GuardedNote v-if="tab === 'rules'" label="Rule for Grocery Mart" initial="Expenses:Groceries" />
      <p v-else class="text-muted-foreground">No general settings to change here.</p>
    </PageTabs>
    <div class="flex flex-wrap items-center gap-2 border-t border-border pt-4">
      <Button variant="outline" @click="leave('Left for Budgets.')">Open Budgets</Button>
      <Button variant="outline" @click="leave('Switched to Business.')">Switch to Business</Button>
      <Button variant="outline" @click="leave('Closed the window.')">Close the window</Button>
      <p role="status" class="text-sm text-muted-foreground">{{ status }}</p>
    </div>
    <div class="overflow-hidden rounded-lg border border-border">
      <p class="px-3 py-1.5 text-xs font-semibold text-muted-foreground">The next start, after edits were lost</p>
      <NoticeBand />
    </div>
  </section>
</template>
