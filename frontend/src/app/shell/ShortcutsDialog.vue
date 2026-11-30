<script setup lang="ts">
// The shortcut list `?` opens (INV-33; S0175; the board `Shortcuts.dc.html`). It takes focus when it opens and gives
// it back when it closes (Reka's dialog); Esc or its Close button closes it. Drawn by the one dialog shell (S0197).
import DialogShell from '../../components/app/DialogShell.vue'
import { Kbd } from '../../components/ui/kbd'
import { SHORTCUT_GROUPS } from './keymap'
import { usePlatform } from './platform'

const open = defineModel<boolean>('open', { default: false })
const { apple, hint } = usePlatform()
</script>

<template>
  <DialogShell
    v-model:open="open"
    title="Keyboard shortcuts"
    :description="apple ? 'On Windows and Linux, Ctrl instead of ⌘.' : 'On a Mac, ⌘ instead of Ctrl.'"
    wide
  >
    <div class="grid gap-x-9 gap-y-4 sm:grid-cols-2">
      <section v-for="group in SHORTCUT_GROUPS" :key="group.name" :aria-label="group.name">
        <h3 class="text-muted-foreground mb-1 text-sm font-semibold">{{ group.name }}</h3>
        <dl>
          <div
            v-for="row in group.rows"
            :key="row.key"
            class="border-hairline flex items-center justify-between gap-3 border-t py-1.5 text-sm"
          >
            <dt>{{ row.what }}</dt>
            <dd>
              <Kbd>{{ hint(row.key) }}</Kbd>
            </dd>
          </div>
        </dl>
      </section>
    </div>
    <p class="text-muted-foreground border-hairline border-t pt-2.5 text-sm">
      Tab moves through the sidebar, then the top bar, then the page. In the sidebar, ↑ and ↓ move between the pages.
      Shortcuts do nothing while you type in a field, except {{ hint('K') }} and Esc. While Finzytrack switches
      workspaces or quits, page shortcuts do nothing.
    </p>
  </DialogShell>
</template>
