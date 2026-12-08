<script setup lang="ts">
// A change's file diff (S0263, S-U2 U2-6; Part A "ChangeView" item 6, T1; board 3): per file its path, then each hunk
// as the proposal showed it (three lines of context, lines removed `-` and added `+`, each also named for a screen
// reader), monospace. Long lines wrap (Part A item 6), so nothing scrolls sideways, at 400 px too; each file's lines are
// one region, a Tab stop that scrolls up and down when long. Every line is ledger text, drawn as text (INV-09). A record from before
// Finzytrack kept diffs (format 1) says so; an agent's answer may leave out files (`truncated`, never the window's).
import { computed } from 'vue'

import type { ShownDiff } from './types'

const props = defineProps<{ diff: readonly ShownDiff[] | null; truncated: boolean }>()

type Kind = 'add' | 'del' | 'hunk' | 'same'
interface Line {
  readonly text: string
  readonly kind: Kind
}
const kindOf = (line: string): Kind =>
  line.startsWith('@@') ? 'hunk' : line.startsWith('+') ? 'add' : line.startsWith('-') ? 'del' : 'same'
const SPOKEN: Readonly<Record<Kind, string>> = { add: 'added: ', del: 'removed: ', hunk: '', same: '' }

const files = computed(() =>
  (props.diff ?? []).map((f) => ({
    path: f.path,
    lines: f.hunks.flatMap((h) =>
      h
        .replace(/\n$/, '')
        .split('\n')
        .map((text): Line => ({ text, kind: kindOf(text) })),
    ),
  })),
)
</script>

<template>
  <div class="flex flex-col gap-4">
    <p v-if="props.diff === null" class="text-muted-foreground text-sm">
      This change was recorded before Finzytrack kept its diff.
    </p>
    <p v-else-if="props.diff.length === 0" class="text-muted-foreground text-sm">This change changed no file.</p>
    <section v-for="(f, i) in files" :key="i" class="flex min-w-0 flex-col gap-1.5">
      <h2 class="text-sm font-semibold [overflow-wrap:anywhere]">{{ f.path }}</h2>
      <div
        role="region"
        tabindex="0"
        :aria-label="`Changes to ${f.path}`"
        class="bg-card shadow-card max-h-[32rem] overflow-auto rounded-lg focus-visible:outline-2"
      >
        <pre class="m-0 px-3 py-2 font-mono text-xs leading-relaxed"><span
          v-for="(l, j) in f.lines"
          :key="j"
          class="block whitespace-pre-wrap [overflow-wrap:anywhere]"
          :class="l.kind === 'add' ? 'text-amount-positive' : l.kind === 'del' ? 'text-amount-negative' : l.kind === 'hunk' ? 'text-muted-foreground' : ''"
        ><span v-if="SPOKEN[l.kind] !== ''" class="sr-only">{{ SPOKEN[l.kind] }}</span>{{ l.text }}</span></pre>
      </div>
    </section>
    <p v-if="props.truncated" class="text-muted-foreground text-sm">Some files of this change are not shown here.</p>
  </div>
</template>
