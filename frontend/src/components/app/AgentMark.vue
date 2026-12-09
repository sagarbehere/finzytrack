<script setup lang="ts">
// The agent mark (S0269, BL-0444; owner, 2026-12-07: "Every agent's name gets the same small agent icon, which screen
// readers announce as "agent"."): drawn right after an agent's name, so it shows where the name the agent gave ends
// (a name cannot draw an icon: "Claude Desktop, saved by You" alone ends in the icon; Claude Desktop saved by the
// window draws it before ", saved by You"). The icon (Lucide `Bot`, visual-language §4: 14 px as the list's other
// inline icons, `muted-foreground`) is hidden from screen readers, which read the words "(agent)" that follow it,
// screen-reader only; `spoken: false` leaves them out where the words already say it ("An agent"). Not focusable.
import { Bot } from '@lucide/vue'

import { AGENT_WORDS } from './agentMark'

const props = withDefaults(defineProps<{ spoken?: boolean }>(), { spoken: true })
</script>

<template>
  <Bot
    v-bind="{ 'data-agent-mark': '' }"
    aria-hidden="true"
    class="text-muted-foreground ml-1 inline size-3.5 shrink-0 align-[-0.15em]"
  /><span v-if="props.spoken" class="sr-only">{{ AGENT_WORDS }}</span>
</template>
