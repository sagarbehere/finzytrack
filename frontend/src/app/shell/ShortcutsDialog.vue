<script setup lang="ts">
// The shortcut list `?` opens (INV-33; S0175; the board `Shortcuts.dc.html`). It takes focus when it opens and gives
// it back when it closes (Reka's dialog); Esc or its Close button closes it. Drawn by the one dialog shell (S0197).
// S0233: it lists the key registry's groups (`components/app/keyGroups.ts`): the shell's, then "This table" while a
// DataTable is on the page; without a registry, the shell's groups.
import { computed } from 'vue'

import DialogShell from '../../components/app/DialogShell.vue'
import { chordText, useKeyRegistry } from '../../components/app/keyGroups'
import { Kbd } from '../../components/ui/kbd'
import { KEYS } from '../../components/app/keyActions'
import { usePlatform } from './platform'
import { shellKeyRegistry } from './shellKeys'

const open = defineModel<boolean>('open', { default: false })
const { apple, hint } = usePlatform()
const registry = useKeyRegistry() ?? shellKeyRegistry(apple)
const groups = computed(() => registry.groups.value)
/** S1027 (the UX red team's UX-13; conventions §5): the keys that act from a field as built, in the platform's words:
 * the shell's ⌘K, ⌘/ (S1046, R2-D1: the key list; `?` types there) and ⌘R (`keymap.ts`), Esc, and a dialog's ⌘↵ (the
 * review's, `KEYS.review.confirm`). Conventions §5's ⌘S and ⌘F from a field join this sentence when a page builds
 * them. */
const listChord = KEYS.shell.help.chords
  .filter((c) => c.mod === true)
  .map((c) => chordText(c, apple))
  .join(' ')
const typingRule = computed(
  () =>
    `While you type in a field, ${hint(KEYS.shell.search)}, ${listChord}, ${hint(KEYS.shell.refresh)} and Esc ` +
    `still act, and ${hint(KEYS.review.confirm)} in a dialog; other shortcuts do nothing.`,
)
</script>

<template>
  <DialogShell
    v-model:open="open"
    title="Keyboard shortcuts"
    :description="apple ? 'On Windows and Linux, Ctrl instead of ⌘.' : 'On a Mac, ⌘ instead of Ctrl.'"
    wide
  >
    <div class="grid gap-x-9 gap-y-4 sm:grid-cols-2">
      <section v-for="group in groups" :key="group.name" :aria-label="group.name">
        <h3 class="text-muted-foreground mb-1 text-sm font-semibold">{{ group.name }}</h3>
        <dl>
          <div
            v-for="row in group.rows"
            :key="`${row.what} ${row.keys}`"
            class="border-hairline flex items-center justify-between gap-3 border-t py-1.5 text-sm"
          >
            <dt>{{ row.what }}</dt>
            <dd>
              <Kbd>{{ row.keys }}</Kbd>
            </dd>
          </div>
        </dl>
      </section>
    </div>
    <p class="text-muted-foreground border-hairline border-t pt-2.5 text-sm">
      Tab moves through the sidebar, then the top bar, then the page. In the sidebar, ↑ and ↓ move between the pages.
      {{ typingRule }} While Finzytrack switches workspaces or quits, page shortcuts do nothing.
    </p>
  </DialogShell>
</template>
