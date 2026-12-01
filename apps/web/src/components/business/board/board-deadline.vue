<script setup lang="ts">
import { Clock } from '@element-plus/icons-vue'
import { computed } from 'vue'
import { formatHours } from '@/shared/board'
import { calculateSprintDeadline, calculateWorkloadRisk, type DeadlineTone } from '@/shared/deadline'

const props = defineProps<{
  startDate: string | null
  endDate: string | null
  developmentDeadline?: string | null
  testingDeadline?: string | null
  status: 'open' | 'active' | 'closed'
  remainingEstimates?: Array<{ name: string, hours: number }>
  bugCount?: number
  /** 仅供测试注入固定日期；业务代码使用北京时间的当天。 */
  today?: string
}>()

const iterationDeadline = computed(() => calculateSprintDeadline(
  {
    startDate: props.startDate,
    endDate: props.endDate,
    status: props.status,
  },
  props.today,
))
const deadline = computed(() => props.developmentDeadline
  ? calculateSprintDeadline({ endDate: props.developmentDeadline, status: props.status }, props.today)
  : iterationDeadline.value)
const testingDeadline = computed(() => calculateSprintDeadline({
  endDate: props.testingDeadline,
  status: 'active',
}, props.today))
const testingLabel = computed(() => props.testingDeadline
  ? `${props.testingDeadline}（${testingDeadline.value.label}）`
  : testingDeadline.value.label)

const toneColors: Record<DeadlineTone, string> = {
  action: 'var(--pc-action)',
  warning: 'var(--pc-warning)',
  danger: 'var(--pc-danger)',
  success: 'var(--pc-success)',
  muted: 'var(--pc-text-muted)',
}

const workloadRisk = computed(() => calculateWorkloadRisk(
  props.remainingEstimates || [],
  deadline.value.remainingDays,
  props.status,
))
const tone = computed(() => {
  if (workloadRisk.value.overdue.length)
    return 'danger' as const
  if (workloadRisk.value.risk.length)
    return 'warning' as const
  if (deadline.value.tone === 'muted')
    return 'muted' as const
  return props.status === 'closed' ? 'success' as const : 'action' as const
})
const toneColor = computed(() => toneColors[tone.value])
function estimatesLabel(estimates: Array<{ name: string, hours: number }>) {
  return estimates.map(({ name, hours }) => `${name}：${formatHours(hours)}h`).join('，')
}
const riskLabel = computed(() => {
  const labels: string[] = []
  if (workloadRisk.value.risk.length)
    labels.push(`有风险：${estimatesLabel(workloadRisk.value.risk)}`)
  if (workloadRisk.value.overdue.length)
    labels.push(`逾期：${estimatesLabel(workloadRisk.value.overdue)}`)
  return labels.join('，')
})
const remainingHoursLabel = computed(() => {
  const estimates = props.remainingEstimates || []
  if (riskLabel.value)
    return `（${riskLabel.value}，缺陷数量：${props.bugCount || 0}）`
  const estimateLabel = estimates.length
    ? estimatesLabel(estimates)
    : '0h'
  return `（预估剩余人员工时 ${estimateLabel}，缺陷数量：${props.bugCount || 0}）`
})
const displayLabel = computed(() => `${props.developmentDeadline ? '研发截止' : '迭代结束（研发截止未设置）'}：${deadline.value.label}${remainingHoursLabel.value}`)
const progressLabel = computed(() => `迭代时间进度 ${iterationDeadline.value.percent}%，${iterationDeadline.value.label}`)
</script>

<template>
  <div
    data-testid="board-deadline"
    class="flex flex-wrap items-center gap-x-3 gap-y-2"
  >
    <span
      class="inline-flex items-center gap-1.5 text-[13px] leading-none font-medium"
      :style="{ color: toneColor }"
    >
      <el-icon :size="15"><Clock /></el-icon>
      {{ displayLabel }}
    </span>
    <span class="text-[13px] text-[var(--pc-text-secondary)]">测试截止：{{ testingLabel }}</span>

    <div
      v-if="iterationDeadline.showProgress"
      class="h-1.5 min-w-[180px] max-w-[520px] flex-1 overflow-hidden rounded-full bg-[var(--pc-border-soft)]"
      role="progressbar"
      aria-label="迭代截止倒计时"
      aria-valuemin="0"
      aria-valuemax="100"
      :aria-valuenow="iterationDeadline.percent ?? 0"
      :aria-valuetext="progressLabel"
    >
      <div
        class="h-full rounded-full transition-[width] duration-[160ms] ease-out"
        :style="{ width: `${iterationDeadline.percent ?? 0}%`, backgroundColor: toneColors[iterationDeadline.tone] }"
      />
    </div>
  </div>
</template>
