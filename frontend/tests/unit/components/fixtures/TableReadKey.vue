<!--
  The type gate's case for S0233 (the S0223 verifier's Q2): every DataTable names the read it shows (`read-key`), so
  a selection is always bound to it (T2). `vue-tsc` checks this file (tsconfig includes tests): the first table must
  pass, and the `@vue-expect-error` line must still be refused, or the gate fails with an unused directive.
-->
<script setup lang="ts">
import { COLUMNS, makeBlocks } from '../../../../src/app/gallery/tableSpecimen'
import DataTable from '../../../../src/components/app/table/DataTable.vue'

const blocks = makeBlocks(2)
const noun = { one: 'transaction', other: 'transactions' }
</script>

<template>
  <DataTable label="With" :columns="COLUMNS" :blocks="blocks" :noun="noun" read-key="transactions.list" selectable />
  <!-- @vue-expect-error a table without its read key is refused -->
  <DataTable label="Without" :columns="COLUMNS" :blocks="blocks" :noun="noun" selectable />
</template>
