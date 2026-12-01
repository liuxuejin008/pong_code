<script setup lang="ts">
import { riskDisplay, type WorkloadRisk } from '@/shared/deadline'

defineProps<{ risk: WorkloadRisk }>()
</script>

<template>
  <small
    v-if="risk !== 'normal'"
    class="inline-block shrink-0 whitespace-nowrap rounded bg-[color-mix(in_srgb,currentColor_9%,transparent)] px-1 text-xs font-medium"
    :style="{ color: riskDisplay[risk].color }"
  >
    {{ riskDisplay[risk].label }}
  </small>
</template>
