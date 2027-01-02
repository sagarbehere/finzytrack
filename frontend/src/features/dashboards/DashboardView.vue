<script setup lang="ts">
// One open dashboard (S2538; B-boards "The dashboards page"): its header, and its cards' places. It reads the recipe,
// then runs it with the address's choices; one run at a time (`lane.ts`), the dashboard's first and then each card's
// with a choice of its own. A change of a choice is a new question: the old run's request is aborted and its answer
// never drawn (`reads.ts`); leaving the page or the tab ends every run of it, as this component goes.
// A choice is one Back step. What an answer could not take, and a name the recipe does not declare, leaves the address
// in place ([T4-T21]); that is asked only of the answer to this very address.
import { computed, shallowRef, useTemplateRef, watch } from 'vue'

import { KEYS } from '../../components/app/keyActions'
import { keysText, useKeyGroup } from '../../components/app/keyGroups'
import { usePageKeys } from '../../components/app/pageKeys'
import QueryState from '../../components/app/QueryState.vue'
import { useTablePort } from '../../components/app/table/tablePort'
import { useQueryState } from '../../components/app/useQueryState'
import { chooseForCard, chooseParams, readChoices, sameQuery, writeChoices, type Choices, type Query } from './address'
import CardPlace from './CardPlace.vue'
import { defaultUnknown, hear, hearDefaults, NOTHING_TOLD, type Told } from './controls'
import DashboardHeader from './DashboardHeader.vue'
import { createLane } from './lane'
import { titleOf, useRecipe, useRun, type OpenItem } from './reads'
import { readRecipe } from './recipe'
import { firstError } from './words'

const props = defineProps<{ ws: string; item: OpenItem; query: Query }>()
/** The day the page asks its runs on. */
const day = defineModel<string>('day', { required: true })
const emit = defineEmits<{ choose: [query: Query, how: 'push' | 'replace'] }>()

const file = useRecipe(props.ws, props.item.id)
const fileState = useQueryState(file)
const recipe = computed(() => readRecipe(file.data.value?.document ?? null))
const choices = computed((): Choices =>
  recipe.value === null ? { params: new Map(), cards: new Map() } : readChoices(props.query, recipe.value),
)
const given = computed(() => choices.value.params)

const lane = createLane()
const { query: run, answer } = useRun(props.ws, lane, day, () =>
  recipe.value === null ? null : { id: props.item.id, params: Object.fromEntries(given.value) },
)
const runState = useQueryState(run)
/** The dashboard's run has answered the choices on screen: a card's own run may begin. */
const answered = computed(() => answer.value !== null)

const told = shallowRef<Told>(NOTHING_TOLD)
watch(
  answer,
  (a) => {
    if (a !== null) told.value = hear(told.value, a, given.value)
  },
  { immediate: true },
)
// A default the address never let a run say (the Currency of a bookmark): asked for once, by the check of one card, so
// the list offers it with its value, and not at all where the ledger has none.
const { answer: defaults } = useRun(props.ws, lane, day, () => {
  const one = recipe.value?.cards.find((c) => c.id !== null)?.id
  const unknown = recipe.value?.params.some((p) => given.value.has(p.name) && defaultUnknown(p, told.value))
  return answer.value !== null && unknown && one ? { id: props.item.id, params: {}, check: one } : null
})
watch(
  defaults,
  (a) => {
    if (a !== null) told.value = hearDefaults(told.value, a)
  },
  { immediate: true },
)
/** The address as it should read. */
const corrected = computed(() => {
  const rejected = new Set<string>((answer.value?.params ?? []).filter((p) => p.rejected).map((p) => p.name))
  return writeChoices({ ...choices.value, params: new Map([...given.value].filter(([name]) => !rejected.has(name))) })
})
watch(
  [recipe, corrected],
  () => {
    if (recipe.value !== null && !sameQuery(corrected.value, props.query)) emit('choose', corrected.value, 'replace')
  },
  { immediate: true },
)

function choose(changes: ReadonlyMap<string, string | null>): void {
  if (recipe.value !== null) emit('choose', writeChoices(chooseParams(choices.value, recipe.value, changes)), 'push')
}
function chooseOn(card: string | null, name: string, value: string | null, how: 'push' | 'replace' = 'push'): void {
  if (card !== null) emit('choose', writeChoices(chooseForCard(choices.value, card, name, value)), how)
}
function dropFrom(card: string | null, names: readonly string[]): void {
  const first = names[0]
  // one at a time: the next answer says whether another is left
  if (first !== undefined) chooseOn(card, first, null, 'replace')
}

/** The cards with what the run said of each; the ones without an id are answered in their order (B-core B.11). */
const cards = computed(() => {
  const nameless = answer.value?.widgets.filter((w) => w.id === null) ?? []
  let n = 0
  return (recipe.value?.cards ?? []).map((card) => ({
    card,
    told: (card.id === null ? nameless[n++] : answer.value?.widgets.find((w) => w.id === card.id)) ?? null,
    own: (card.id === null ? undefined : choices.value.cards.get(card.id)) ?? new Map<string, string>(),
  }))
})
const broken = computed(() => file.data.value !== undefined && recipe.value === null)
const why = computed(() => firstError(file.data.value?.issues ?? []))

// --- Keys (INV-33) --------------------------------------------------------------------------------------------------
const root = useTemplateRef<HTMLElement>('root')
const header = useTemplateRef<{ step(by: 1 | -1): void }>('header')
const { apple } = useTablePort()
const PERIOD_KEYS = [KEYS.dashboards.previous_period, KEYS.dashboards.next_period]
const TAB_KEYS = [KEYS.tabs.move_left, KEYS.tabs.move_right, KEYS.tabs.menu]
useKeyGroup(() => ({
  name: 'This page',
  rows: [...(recipe.value?.period ? PERIOD_KEYS : []), ...TAB_KEYS].map((a) => ({
    what: a.words,
    keys: keysText(a, apple),
  })),
}))
usePageKeys(
  PERIOD_KEYS,
  (action) => {
    header.value?.step(action === KEYS.dashboards.next_period ? 1 : -1)
  },
  root,
)
</script>

<template>
  <div ref="root" class="flex flex-col gap-4">
    <DashboardHeader
      ref="header"
      :title="titleOf(props.item)"
      :description="props.item.description"
      :updating="runState.updating.value"
      :recipe="recipe"
      :given="given"
      :told="told"
      @choose="choose"
    />
    <QueryState :state="fileState" noun="dashboard" :columns="1" table>
      <template #table>
        <div v-if="broken" class="bg-card shadow-card rounded-xl p-5">
          <p class="font-semibold">This dashboard cannot run: its recipe has a mistake.</p>
          <p v-if="why" class="mt-0.5 [overflow-wrap:anywhere]">{{ why }}</p>
          <p v-if="props.item.path" class="text-muted-foreground mt-0.5 [overflow-wrap:anywhere]">
            To fix it, edit dashboards/{{ props.item.path }} and read it again.
          </p>
        </div>
        <QueryState v-else :state="runState" noun="dashboard" :columns="1" table>
          <template #table>
            <div class="flex flex-col gap-4">
              <CardPlace
                v-for="(c, i) in cards"
                :key="`${c.card.id ?? ''}:${String(i)}`"
                v-model:day="day"
                :ws="props.ws"
                :lane="lane"
                :dashboard="props.item.id"
                :card="c.card"
                :told="c.told"
                :answered="answered"
                :given="given"
                :own="c.own"
                :header="told"
                @choose="(name, value) => chooseOn(c.card.id, name, value)"
                @rejected="dropFrom(c.card.id, $event)"
              />
            </div>
          </template>
        </QueryState>
      </template>
    </QueryState>
  </div>
</template>
