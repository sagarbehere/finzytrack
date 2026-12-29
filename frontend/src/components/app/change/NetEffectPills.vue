<script setup lang="ts">
// A change's net effect as pills (S0263, S-U2 U2-6; Part A "ChangeView" item 3, D3, D9, T7; boards 2, 3, 6): one pill
// per account and currency, in the server's order (the accounts of a broken reconciled balance first, then by kind,
// then by name), the amount as the server sent it (MoneyText, signed; EP-23: nothing added, compared or rounded).
// Up to four pills; the rest is a button "6 more" (a count of lines), which shows them all in place; "Show fewer"
// closes them and keeps focus on the button. Under the pills the sign key, the same for every account kind (S0306,
// BL-0520; owner, 2026-12-12: "One wording for all (Recommended)"; MR14: no meaning read from a kind's sign); a change
// that moves no balance says so.
// The pills wrap, one per line on a narrow window (board 3); an account name breaks anywhere rather than pushing the
// page sideways.
import { computed, shallowRef } from 'vue'

import { formatCount } from '../../../domain/format'
import { Button } from '../../ui/button'
import MoneyText from '../MoneyText.vue'
import type { ShownDelta } from './types'

const props = defineProps<{
  lines: readonly ShownDelta[]
  /** S1027 (the UX red team's UX-3): the words before the pills when the change's outcome is not "saved" ("Would have
   * changed:", "If saved:"); null for none. */
  lead?: string | null
}>()

/** How many pills show before "N more". */
const FIRST = 4
const open = shallowRef(false)
const shown = computed(() => (open.value ? props.lines : props.lines.slice(0, FIRST)))
const rest = computed(() => Math.max(0, props.lines.length - FIRST))
</script>

<template>
  <div class="flex flex-col gap-1.5">
    <p v-if="props.lines.length === 0" class="text-muted-foreground text-sm">
      No balance changes: only text, dates or tags changed.
    </p>
    <template v-else>
      <div class="flex flex-wrap items-center gap-2">
        <span v-if="props.lead != null" class="text-sm font-semibold">{{ props.lead }}</span>
        <ul class="flex flex-wrap items-center gap-2" aria-label="Net effect">
          <li
            v-for="(line, i) in shown"
            :key="i"
            class="border-block-line rounded-md border px-2 py-1 text-sm [overflow-wrap:anywhere]"
          >
            {{ line.account }} <MoneyText :amount="line.delta" :commodity="line.commodity" signed />
          </li>
          <li v-if="rest > 0">
            <Button variant="outline" size="sm" :aria-expanded="open ? 'true' : 'false'" @click="open = !open">
              {{ open ? 'Show fewer' : `${formatCount(rest)} more` }}
            </Button>
          </li>
        </ul>
      </div>
      <p class="text-muted-foreground text-sm">+ means the balance goes up, − means it goes down.</p>
    </template>
  </div>
</template>
