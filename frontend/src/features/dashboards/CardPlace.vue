<script setup lang="ts">
// A card's place on the page (S2538, BB1a): its title and, in one plain line, how its run ended; the card itself, its
// grid and its chart or table are BB1b's and BB2a's. Here because the header's choice and the card's own belong
// together ([UX4-D5]; part 2's A.0): a card that follows a header parameter offers its own choice of it in its ⋯, and
// while that differs from the header's it shows a chip with a × that goes back. A card with its own choice has a run of
// its own, for it alone, which starts once the dashboard's has answered and never ends it; what the dashboard's run
// said of the card is then not shown.
import { Ellipsis, X } from '@lucide/vue'
import { computed, nextTick, ref, shallowRef, useId, watch } from 'vue'

import type { DashboardCard } from '../../api/schemas'
import DialogShell from '../../components/app/DialogShell.vue'
import { factsOf } from '../../components/app/errorFacts'
import IconButton from '../../components/app/IconButton.vue'
import { KEYS } from '../../components/app/keyActions'
import { pressIs } from '../../components/app/keyGroups'
import RowMenu from '../../components/app/table/RowMenu.vue'
import { useTablePort } from '../../components/app/table/tablePort'
import { useLoadingLook } from '../../components/app/useLoadingLook'
import { Button } from '../../components/ui/button'
import type { Query } from './address'
import ChoiceList from './ChoiceList.vue'
import { listedFor, valueOf, type Told } from './controls'
import type { Lane } from './lane'
import { useRun } from './reads'
import type { RecipeCard } from './recipe'
import { firstError } from './words'

const props = defineProps<{
  ws: string
  lane: Lane
  dashboard: string
  card: RecipeCard
  /** What the dashboard's run answered for this card; null while it has not. */
  told: DashboardCard | null
  /** The dashboard's run has answered the choices on screen. */
  answered: boolean
  given: ReadonlyMap<string, string>
  own: ReadonlyMap<string, string>
  header: Told
}>()
/** The day the page asks its runs on. */
const day = defineModel<string>('day', { required: true })
const emit = defineEmits<{
  choose: [name: string, value: string | null]
  /** Own choices the card cannot take: they leave the address. */
  rejected: [names: readonly string[]]
}>()

const overridden = computed(() => props.own.size > 0)
const { query: run, answer } = useRun(props.ws, props.lane, day, () => {
  if (!overridden.value || !props.answered || props.card.id === null) return null
  const plain = (values: ReadonlyMap<string, string>): Query => Object.fromEntries(values)
  return { id: props.dashboard, params: plain(props.given), card: { id: props.card.id, params: plain(props.own) } }
})
const ownResult = computed(() => answer.value?.widgets.find((w) => w.id === props.card.id) ?? null)
watch(
  ownResult,
  (result) => {
    const names = (result?.params ?? []).filter((p) => p.rejected && props.own.has(p.name)).map((p) => p.name)
    if (names.length > 0) emit('rejected', names)
  },
  { immediate: true },
)

const result = computed(() => (overridden.value ? ownResult.value : props.told))
const failure = computed(() =>
  overridden.value && answer.value === null && run.error.value !== null ? factsOf(run.error.value) : null,
)
const waiting = useLoadingLook(
  () => result.value === null && failure.value === null && !(props.answered && !overridden.value),
)
const line = computed(() => {
  if (failure.value !== null) return `${failure.value.message} ${failure.value.nextStep}`
  const r = result.value
  if (r === null)
    return waiting.shown.value ? 'Reading…' : props.answered && !overridden.value ? 'Not in the answer.' : ''
  if (r.status === 'error') return `This card cannot be shown. ${firstError(r.issues) ?? ''}`
  return r.status === 'empty' ? 'Nothing to show for these choices.' : 'Ready. Its figures cannot be drawn yet.'
})

// --- The card's own choice ------------------------------------------------------------------------------------------
const follows = computed(() => props.card.params.filter((p) => p.inherits && !p.hidden && p.type === 'select'))
/** The lists the newest answer gave for this card's parameters. */
const choicesFor = (name: string) => listedFor(props.header.last, props.card.id, name)
const headerValue = (name: string) => valueOf(name, props.given, props.header)
const chips = computed(() =>
  follows.value.flatMap((p) => {
    const value = props.own.get(p.name)
    if (value === undefined || value === headerValue(p.name)) return []
    return [{ param: p, text: choicesFor(p.name).find((c) => c.value === value)?.label ?? value }]
  }),
)
const { apple } = useTablePort()
const id = useId()
const menuOpen = ref(false)
const menuAt = shallowRef<HTMLElement | null>(null)
const dots = () => document.getElementById(`${id}-menu`)
function openMenu(): void {
  menuAt.value = dots()
  menuOpen.value = menuAt.value !== null
}
/** Shift+F10 anywhere inside the card opens its ⋯ (conventions §5). */
function onKeydown(event: KeyboardEvent): void {
  if (event.defaultPrevented || dots() === null || !pressIs(KEYS.tabs.menu, event, apple)) return
  event.preventDefault()
  openMenu()
}
/** The chip's ×: the chip goes, and focus to the card's ⋯, where the choice was made ([UX4-D12]). */
function backToHeader(name: string): void {
  emit('choose', name, null)
  void nextTick(() => dots()?.focus())
}
const choosing = ref<string | null>(null)
const items = computed(() =>
  follows.value.map((p) => ({
    label: `${p.label}…`,
    run: () => {
      choosing.value = p.name
    },
  })),
)
const chosen = computed(() => follows.value.find((p) => p.name === choosing.value) ?? null)
const lines = computed(() =>
  chosen.value === null ? [] : choicesFor(chosen.value.name).map((c) => ({ key: c.value ?? '', label: c.label })),
)
function pick(value: string): void {
  const name = choosing.value
  choosing.value = null
  if (name !== null) emit('choose', name, value === headerValue(name) ? null : value)
}
</script>

<template>
  <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -- delegated: a key pressed on a control inside -->
  <section
    :aria-labelledby="`${id}-title`"
    class="bg-card shadow-card flex flex-col gap-2 rounded-xl p-5"
    @keydown="onKeydown"
  >
    <div class="flex flex-wrap items-center gap-2">
      <h2 :id="`${id}-title`" class="min-w-0 font-semibold [overflow-wrap:anywhere]">{{ props.card.title }}</h2>
      <span
        v-for="c in chips"
        :key="c.param.name"
        class="bg-muted flex items-center gap-1 rounded-full py-0.5 pr-1 pl-2.5 text-xs"
        >{{ c.text
        }}<IconButton
          size="icon-sm"
          class="size-5 rounded-full"
          :label="`${c.param.label} ${c.text} on this card only: show the dashboard’s again`"
          @click="backToHeader(c.param.name)"
          ><X /></IconButton
      ></span>
      <IconButton
        v-if="items.length > 0 && props.header.last"
        :id="`${id}-menu`"
        size="icon-sm"
        class="ml-auto"
        :label="`Menu for ${props.card.title}`"
        @click="openMenu"
        ><Ellipsis
      /></IconButton>
    </div>
    <p class="text-muted-foreground text-sm [overflow-wrap:anywhere]" :aria-busy="waiting.shown.value">{{ line }}</p>
    <Button
      v-if="failure?.retryable"
      variant="outline"
      size="sm"
      class="self-start"
      @click="void run.refetch({ cancelRefetch: false })"
      >Try again</Button
    >
    <RowMenu
      v-model:open="menuOpen"
      :items="items"
      :reference="menuAt"
      :label="`Menu for ${props.card.title}`"
      :apple="apple"
      @closed="menuAt?.focus()"
    />
    <DialogShell
      :open="chosen !== null"
      :title="`${chosen?.label ?? ''} for ${props.card.title}`"
      :return-focus="dots"
      @update:open="choosing = null"
    >
      <ChoiceList
        :label="chosen?.label ?? ''"
        :groups="[{ name: null, lines }]"
        :chosen="chosen === null ? null : (props.own.get(chosen.name) ?? headerValue(chosen.name))"
        none="Nothing matches."
        @pick="pick"
      />
    </DialogShell>
  </section>
</template>
