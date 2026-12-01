<script setup lang="ts">
// A landmark's or a dialog's popup layer (L9.M-6; `popupLayer.ts`): its content, then the one element its popups are
// drawn in. The element is `display: contents`, so it adds no box (no gap in a flex or grid parent) and a popup's
// fixed position is measured as before.
import { useTemplateRef } from 'vue'

import { providePopupLayer } from './popupLayer'

providePopupLayer(useTemplateRef<HTMLElement>('layer'))
</script>

<template>
  <slot />
  <div ref="layer" data-slot="ft-popups" class="contents" />
</template>
