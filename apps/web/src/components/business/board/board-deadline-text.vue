<script setup lang="ts">
import { computed } from 'vue'
import { riskDisplay, type WorkloadRisk } from '@/shared/deadline'
import BoardRiskTag from './board-risk-tag.vue'

const props = defineProps<{ text: string, risk: WorkloadRisk }>()
// 捕获组让日期和天数留在奇数位，其余片段原样显示。
const parts = computed(() => props.text.split(/(\d{4}-\d{2}-\d{2}|\d+)/))
</script>

<template>
  <span>
    <template v-for="(part, index) in parts" :key="index">
      <span v-if="index % 2 === 1" class="whitespace-nowrap tabular-nums" :style="{ color: risk === 'normal' ? undefined : riskDisplay[risk].color }">{{ part }}</span>
      <template v-else>{{ part }}</template>
    </template>
    <BoardRiskTag :risk="risk" class="ms-1" />
  </span>
</template>
