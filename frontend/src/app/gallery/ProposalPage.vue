<script setup lang="ts">
// The gallery's add form for the window save (S0264, S-U2 U2-8; B.5 "the gallery's add form"; board 4): a stand-in for
// lane A's draft, with Save (⌘S, the caller's key) and Review…, over `useProposal` and ProposalReview and the invented
// server (`proposalServer.ts`: `transactions.add` and `changes.apply`). Every value is invented (INV-23); nothing is
// saved anywhere. `?case=plain|breaks|error|offscreen|unlisted` picks the plan the server proposes; with `offscreen` the
// page holds one of its three changed rows (`k-seen`), so two are not on screen. The last outcome is written under the
// buttons, for the tests. Review… is disabled while a plan is held (`flow.held`; S0264 fix round 2).
import { onBeforeUnmount, onMounted, shallowRef } from 'vue'

import { useApi } from '../../api/client'
import { pressIs } from '../../components/app/keyGroups'
import { useTablePort } from '../../components/app/table/tablePort'
import { Button } from '../../components/ui/button'
import { ProposalReview, useProposal, type ApplyOutcome } from '../../features/changes'
import { GALLERY_KEYS } from './galleryKeys'
import { HARNESS_WORKSPACE } from './tableSpecimen'

const api = useApi()
const apple = useTablePort().apple
const last = shallowRef<ApplyOutcome['kind'] | 'none'>('none')
const BODY = {
  date: '2026-12-02',
  flag: '*' as const,
  payee: 'Market Hall',
  narration: 'Weekly shop',
  postings: [
    { account: 'Expenses:Food:Groceries', amount: '70.00', commodity: 'EUR' },
    { account: 'Liabilities:Card', amount: null, commodity: null },
  ],
}
const flow = useProposal(HARNESS_WORKSPACE, {
  propose: async () =>
    (await api.post('/api/w/{ws}/ops/transactions.add', { path: { ws: HARNESS_WORKSPACE } }, BODY)).data,
  screen: () => ({ reachedOffScreen: false, heldKeys: new Set(['k-seen']) }),
  settled: (o) => {
    last.value = o.kind
  },
})

function onKey(e: KeyboardEvent): void {
  if (e.defaultPrevented || !pressIs(GALLERY_KEYS.proposal.save, e, apple)) return
  e.preventDefault()
  flow.save()
}
onMounted(() => {
  window.addEventListener('keydown', onKey)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey)
})
</script>

<template>
  <div class="flex flex-col gap-4 px-8 py-6">
    <h1 tabindex="-1" class="text-page-title font-bold">Transactions</h1>
    <p class="text-muted-foreground text-sm">
      A stand-in for the transaction draft: Save proposes one invented transaction and saves it at once when nothing
      needs a look; otherwise the review opens.
    </p>
    <div class="flex flex-wrap gap-2">
      <Button @click="flow.save()">
        Save <span class="text-xs opacity-80">{{ apple ? '⌘S' : 'Ctrl+S' }}</span>
      </Button>
      <!-- while a save's outcome is unknown, only Save is offered: it checks that save first (owner, 2026-12-08) -->
      <Button variant="outline" :disabled="flow.held.value" @click="flow.review()">Review…</Button>
    </div>
    <p class="text-muted-foreground text-sm">Last outcome: {{ last }}</p>
    <ProposalReview :flow="flow" />
  </div>
</template>
