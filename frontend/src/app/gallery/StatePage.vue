<script setup lang="ts">
// One state specimen (S0203): the batch 5 mock-up's Accounts page in small, its title with "Updating…", a filter
// field and the read's region (QueryState). The heading takes focus after Try again (`tabindex="-1"`), as a page's.
import { Search } from '@lucide/vue'
import { useId, useTemplateRef } from 'vue'

import EmptyState from '../../components/app/EmptyState.vue'
import QueryState from '../../components/app/QueryState.vue'
import UpdatingNote from '../../components/app/UpdatingNote.vue'
import { useQueryState, type QueryLike } from '../../components/app/useQueryState'
import { Input } from '../../components/ui/input'
import type { SpecimenRow } from './specimenQuery'

const props = defineProps<{ label: string; query: QueryLike<readonly SpecimenRow[]> }>()
const filter = defineModel<string>('filter', { default: '' })
const emit = defineEmits<{ clear: [] }>()

const id = useId()
const heading = useTemplateRef<HTMLElement>('heading')
const state = useQueryState(props.query, { isEmpty: (rows) => rows.length === 0 })
</script>

<template>
  <section :aria-labelledby="`${id}-label`" class="border-border flex flex-col gap-3 rounded-xl border p-4">
    <p :id="`${id}-label`" class="text-muted-foreground text-xs font-semibold tracking-wide uppercase">
      {{ props.label }}
    </p>
    <div class="flex flex-wrap items-baseline gap-x-3">
      <h4 ref="heading" tabindex="-1" class="tracking-title text-xl font-bold focus-visible:outline-2">Accounts</h4>
      <UpdatingNote :updating="state.updating.value" />
    </div>
    <div class="relative w-60 max-w-full">
      <Search class="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
      <Input
        :model-value="filter"
        type="search"
        :aria-label="`Filter accounts (${props.label})`"
        placeholder="Filter accounts"
        class="bg-card dark:bg-card rounded-lg pl-9"
        @update:model-value="filter = String($event)"
      />
    </div>
    <QueryState :state="state" noun="accounts" :columns="2" :heading="() => heading">
      <template #head>
        <tr class="text-table-head text-muted-foreground text-left">
          <th class="py-3 pr-3 pl-5.5 font-medium">Account</th>
          <th class="py-3 pr-5.5 pl-3 text-right font-medium">Balance</th>
        </tr>
      </template>
      <template #empty>
        <EmptyState
          title="No accounts match this filter."
          body="Clear the filter to see all accounts."
          action="Clear filter"
          @action="emit('clear')"
        />
      </template>
      <template #default="{ data }">
        <tr v-for="row in data" :key="row.name" class="border-hairline border-t">
          <td class="py-cell-y pr-3 pl-5.5 font-medium">{{ row.name }}</td>
          <td class="py-cell-y pr-5.5 pl-3 text-right whitespace-nowrap">{{ row.balance }}</td>
        </tr>
      </template>
    </QueryState>
  </section>
</template>
