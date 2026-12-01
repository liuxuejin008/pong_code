<script setup lang="ts">
import { computed } from 'vue'
import { formatHours } from '@/shared/board'
import { calculateWorkloadRisk, riskDisplay, type BoardDeadlines, type WorkloadEstimate } from '@/shared/deadline'
import BoardDeadlineText from './board-deadline-text.vue'
import BoardRiskTag from './board-risk-tag.vue'

const props = defineProps<{
  deadlines: BoardDeadlines
  remainingEstimates?: WorkloadEstimate[]
  bugCount?: number
}>()

const iteration = computed(() => props.deadlines.iteration)
const development = computed(() => props.deadlines.development)
const iterationLabel = computed(() => {
  const { remainingDays, label } = iteration.value
  if (props.deadlines.status !== 'closed' && remainingDays !== null && remainingDays > 0)
    return `距迭代结束 ${remainingDays} 天`
  return `迭代${label}`
})
const members = computed(() => {
  const deadline = development.value ?? iteration.value
  // 同一截止日下，每人的剩余产能相同，工时降序也就是逾期、有风险、正常的顺序。
  return (props.remainingEstimates ?? [])
    .map(({ name, hours }) => ({ name, hours, risk: calculateWorkloadRisk(hours, deadline.remainingDays, props.deadlines.status) }))
    .sort((a, b) => b.hours - a.hours)
})
const totalHours = computed(() => formatHours(members.value.reduce((sum, member) => sum + member.hours, 0)))
const assigneeCount = computed(() => members.value.filter(member => member.name !== '未分配').length)
const compact = computed(() => members.value.length <= 4)
const timeRingColor = computed(() => iteration.value.tone === 'success'
  ? 'var(--pc-success)'
  : riskDisplay[props.deadlines.highestRisk].color)
</script>

<template>
  <div data-testid="board-deadline" class="@container">
    <div
      class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 rounded-[var(--pc-radius-card)] border border-[color-mix(in_srgb,var(--pc-action)_16%,var(--pc-surface))] bg-[color-mix(in_srgb,var(--pc-action)_5%,var(--pc-surface))] px-3.5 py-2.5 text-sm"
      :class="{ '@min-[60rem]:grid-cols-[auto_minmax(0,1fr)_auto]': compact }"
    >
      <div
        class="col-start-1 row-start-1 flex min-w-0 flex-col items-start gap-y-1"
        :class="{ '@min-[40rem]:flex-row @min-[40rem]:flex-wrap @min-[40rem]:items-center @min-[40rem]:gap-x-4': !compact }"
      >
        <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
          <strong class="font-semibold">
            <BoardDeadlineText :text="iterationLabel" :risk="iteration.risk" />
          </strong>
          <span
            v-if="iteration.percent !== null"
            class="inline-flex items-center gap-1.5 whitespace-nowrap text-xs text-[var(--pc-text-secondary)]"
          >
            <el-progress
              type="circle" :percentage="iteration.percent" :width="18" :stroke-width="3" :show-text="false"
              :color="timeRingColor"
              aria-label="迭代时间进度" :aria-valuetext="`时间已过 ${iteration.percent}%，${iteration.label}`"
            />
            <span>时间已过 <span :style="{ color: deadlines.highestRisk === 'normal' ? undefined : timeRingColor }">{{ iteration.percent }}%</span></span>
          </span>
        </div>
        <div class="flex flex-wrap gap-x-2 text-xs text-[var(--pc-text-secondary)]">
          <span v-if="iteration.date">
            迭代结束 <span class="whitespace-nowrap" :style="{ color: iteration.risk === 'normal' ? undefined : riskDisplay[iteration.risk].color }">{{ iteration.date }}</span>
          </span>
          <BoardDeadlineText v-if="development" :text="`研发截止 ${development.date}（${development.label}）`" :risk="development.risk" />
          <span v-else>研发截止未设置</span>
        </div>
      </div>

      <div
        class="col-span-full row-start-2 min-w-0 border-t border-[var(--pc-border)] pt-2"
        :class="{ '@min-[60rem]:col-span-1 @min-[60rem]:col-start-2 @min-[60rem]:row-start-1 @min-[60rem]:border-t-0 @min-[60rem]:border-l @min-[60rem]:pt-0 @min-[60rem]:pl-4': compact }"
      >
        <div class="flex flex-wrap items-baseline gap-x-2">
          <strong class="font-semibold">{{ development ? '研发预估剩余人员工时' : '预估剩余人员工时' }}</strong>
          <span class="text-xs text-[var(--pc-text-secondary)]">
            <template v-if="assigneeCount">{{ assigneeCount }} 人 · </template>合计 {{ totalHours }}h
          </span>
        </div>
        <ul
          v-if="members.length"
          aria-label="成员剩余工时"
          class="mt-1.5 grid list-none grid-cols-1 gap-x-3 gap-y-1.5 p-0 @min-[18rem]:grid-cols-2 @min-[36rem]:grid-cols-3 @min-[48rem]:grid-cols-4"
        >
          <li
            v-for="member in members" :key="member.name"
            class="flex min-w-0 items-baseline gap-1.5"
            :data-risk="member.risk"
          >
            <span class="min-w-0 wrap-anywhere text-[var(--pc-text)]">{{ member.name }}</span>
            <strong class="shrink-0 whitespace-nowrap font-semibold tabular-nums" :style="{ color: riskDisplay[member.risk].color }">{{ formatHours(member.hours) }}h</strong>
            <BoardRiskTag :risk="member.risk" />
          </li>
        </ul>
      </div>

      <span
        class="col-start-2 row-start-1 inline-flex items-baseline gap-1.5 whitespace-nowrap font-medium"
        :class="{ '@min-[60rem]:col-start-3 @min-[60rem]:border-l @min-[60rem]:border-[var(--pc-border)] @min-[60rem]:pl-4': compact }"
      >
        缺陷 <strong class="text-[var(--pc-action)] tabular-nums">{{ bugCount ?? 0 }}</strong>
      </span>
    </div>
  </div>
</template>
