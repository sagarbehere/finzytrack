<!--
  The type gate's must-pass and must-refuse cases for attributes on vendored components (BL-0326; ADR-0035
  amendment of 2026-11-29). `vue-tsc` checks this file (tsconfig includes tests): the first block must pass, and each
  `@vue-expect-error` line must still be refused, or the gate fails with an unused directive. ui.test.ts mounts it.
  A misspelt ARIA name is refused by lint as well (vuejs-accessibility/aria-props), so it is not repeated here.
-->
<script setup lang="ts">
import { Button } from '../../../../src/components/ui/button'
import { Input } from '../../../../src/components/ui/input'
</script>

<template>
  <Button disabled aria-label="Back" aria-pressed="true">Back</Button>
  <Input id="q" type="search" placeholder="Search" aria-describedby="q-help" aria-invalid="true" disabled />
  <!-- @vue-expect-error a misspelt prop of a vendored component is refused -->
  <Button varient="ghost">Misspelt</Button>
  <!-- @vue-expect-error an attribute outside the listed names is refused on a button -->
  <Button title="Unlisted">Unlisted</Button>
  <!-- @vue-expect-error an attribute outside the listed names is refused on an input -->
  <Input name="q" />
</template>
