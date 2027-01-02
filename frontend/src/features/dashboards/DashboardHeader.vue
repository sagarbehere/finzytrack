<script setup lang="ts">
// A dashboard's header (S2538; B-boards "Header", boards 1 and 2; part 2's A.0): its title and description, and at the
// right its parameters, the period's first with ‹ and ›, the Currency last; on a narrow window they wrap under the
// title. ‹ and › step a month, or a year where the dashboard has no month; at an end of the Year list the button keeps
// focus and does nothing (`aria-disabled`, [UX4-D4]). It only asks (`choose`): the address is the page's.
// Not offered: `All in <default currency> (converted)` (BL-2557: nothing converts yet).
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { computed } from 'vue'

import { KEYS } from '../../components/app/keyActions'
import { ariaKeys, keysText, type KeyAction } from '../../components/app/keyGroups'
import { useTablePort } from '../../components/app/table/tablePort'
import UpdatingNote from '../../components/app/UpdatingNote.vue'
import { Button } from '../../components/ui/button'
import type { CivilDate } from '../../domain/brands'
import { drawnParams, stepOf, type Told } from './controls'
import ParamControl from './ParamControl.vue'
import type { Recipe } from './recipe'

type Changes = ReadonlyMap<string, string | null>
const props = defineProps<{
  title: string
  description: string | null
  updating: boolean
  recipe: Recipe | null
  given: ReadonlyMap<string, string>
  told: Told
}>()
const emit = defineEmits<{ choose: [changes: Changes] }>()

const { apple } = useTablePort()
const drawn = computed(() => (props.recipe === null ? [] : drawnParams(props.recipe, props.given, props.told)))
const last = computed(() => props.recipe?.period?.month ?? props.recipe?.period?.year ?? null)
const unit = computed(() => (props.recipe?.period?.month == null ? 'year' : 'month'))
const today = computed(() => props.told.last?.today as CivilDate | undefined)

function changesOf(by: 1 | -1): Changes | null {
  return props.recipe === null ? null : stepOf(props.recipe, props.given, props.told, by)
}
function step(by: 1 | -1): void {
  const changes = changesOf(by)
  if (changes !== null) emit('choose', changes)
}
defineExpose({ step })
const arrow = (name: string, action: KeyAction, by: 1 | -1) => ({
  'aria-label': `${name} ${unit.value} (${keysText(action, apple)})`,
  'aria-keyshortcuts': ariaKeys(action, apple),
  'aria-disabled': changesOf(by) === null,
})
</script>

<template>
  <div>
    <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
      <div class="flex min-w-0 items-baseline gap-3">
        <h1
          tabindex="-1"
          class="text-page-title tracking-title font-bold [overflow-wrap:anywhere] focus-visible:outline-2"
        >
          {{ props.title }}
        </h1>
        <UpdatingNote :updating="props.updating" />
      </div>
      <div
        v-if="drawn.length > 0 && today"
        role="group"
        aria-label="Choices for this dashboard"
        class="ml-auto flex min-w-0 max-w-full flex-wrap items-center justify-end gap-x-4 gap-y-2"
      >
        <template v-for="p in drawn" :key="p.name">
          <ParamControl
            :param="p"
            :given="props.given"
            :told="props.told"
            :today="today"
            @choose="emit('choose', new Map([[p.name, $event]]))"
          />
          <div v-if="p.name === last" class="flex gap-1">
            <Button
              variant="outline"
              class="size-9 p-0 aria-disabled:opacity-50"
              v-bind="arrow('Previous', KEYS.dashboards.previous_period, -1)"
              @click="step(-1)"
              ><ChevronLeft aria-hidden="true"
            /></Button>
            <Button
              variant="outline"
              class="size-9 p-0 aria-disabled:opacity-50"
              v-bind="arrow('Next', KEYS.dashboards.next_period, 1)"
              @click="step(1)"
              ><ChevronRight aria-hidden="true"
            /></Button>
          </div>
        </template>
      </div>
    </div>
    <p v-if="props.description" class="text-muted-foreground mt-0.5">{{ props.description }}</p>
  </div>
</template>
