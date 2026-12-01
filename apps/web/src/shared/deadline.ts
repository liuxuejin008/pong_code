import type { Sprint } from '@/api/types'

export type DeadlineTone = 'action' | 'warning' | 'danger' | 'success' | 'muted'

export interface SprintDeadlineInput {
  startDate?: string | null
  endDate?: string | null
  status: 'open' | 'active' | 'closed'
}

export interface SprintDeadline {
  label: string
  tone: DeadlineTone
  remainingDays: number | null
  percent: number | null
  showProgress: boolean
}

export interface WorkloadEstimate {
  name: string
  hours: number
}

export const riskDisplay = {
  normal: { label: '', color: 'var(--pc-action)' },
  risk: { label: '有风险', color: 'var(--pc-warning)' },
  overdue: { label: '逾期', color: 'var(--pc-danger)' },
} as const
export type WorkloadRisk = keyof typeof riskDisplay
export type DeadlinePeakHours = Record<'iteration' | 'development' | 'testing', number | null>

/** 一天按 6 小时计算每人的迭代剩余产能。 */
export const DAILY_CAPACITY_HOURS = 6

export function calculateWorkloadRisk(
  hours: number,
  remainingDays: number | null,
  status: SprintDeadlineInput['status'],
): WorkloadRisk {
  if (status === 'closed' || remainingDays === null || hours <= 0)
    return 'normal'

  const capacity = Math.max(remainingDays, 0) * DAILY_CAPACITY_HOURS
  if (hours > capacity)
    return 'overdue'
  return hours === capacity ? 'risk' : 'normal'
}

export function calculateBoardDeadlines(
  sprint: Pick<Sprint, 'start_date' | 'end_date' | 'development_deadline' | 'testing_deadline' | 'status'>,
  peakHours: DeadlinePeakHours,
  today = getBeijingToday(),
) {
  function milestone(date: string | null, hours: number | null, calendarStatus = sprint.status, startDate?: string | null) {
    const deadline = calculateSprintDeadline({ startDate, endDate: date, status: calendarStatus }, today)
    const days = deadline.remainingDays
    const unfinishedPastDeadline = sprint.status !== 'closed' && days !== null && days < 0 && hours !== null
    const risk = unfinishedPastDeadline ? 'overdue' : calculateWorkloadRisk(hours ?? 0, days, sprint.status)
    return { ...deadline, date, risk }
  }
  const iteration = milestone(sprint.end_date, peakHours.iteration, sprint.status, sprint.start_date)
  const development = sprint.development_deadline ? milestone(sprint.development_deadline, peakHours.development) : null
  // 测试截止一直按日历倒数；迭代关闭后，所有工时风险都会解除。
  const testing = sprint.testing_deadline ? milestone(sprint.testing_deadline, peakHours.testing, 'active') : null
  const risks = [iteration.risk, development?.risk, testing?.risk]
  const highestRisk = risks.includes('overdue') ? 'overdue' : risks.includes('risk') ? 'risk' : 'normal'
  return { status: sprint.status, iteration, development, testing, highestRisk } as const
}

export type BoardDeadlines = ReturnType<typeof calculateBoardDeadlines>

const ISO_DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/
const DAY_MS = 24 * 60 * 60 * 1000

/** 产品日期统一使用自然日；这里只接受 YYYY-MM-DD，避免浏览器时区改变日期。 */
function parseIsoDate(value: string | null | undefined) {
  if (!value || !ISO_DATE_PATTERN.test(value))
    return null

  const [yearText, monthText, dayText] = value.split('-')
  if (!yearText || !monthText || !dayText)
    return null

  const year = Number(yearText)
  const month = Number(monthText)
  const day = Number(dayText)
  const date = new Date(Date.UTC(year, month - 1, day))
  if (
    date.getUTCFullYear() !== year
    || date.getUTCMonth() !== month - 1
    || date.getUTCDate() !== day
  )
    return null

  return date.getTime()
}

export function getBeijingToday() {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date())
}

function calculateElapsedPercent(today: number, startDate: number, endDate: number) {
  if (today <= startDate)
    return 0
  if (today >= endDate)
    return 100

  const totalDays = endDate - startDate
  if (totalDays <= 0)
    return 100

  return Math.round((today - startDate) / totalDays * 100)
}

export function calculateSprintDeadline(
  { startDate, endDate, status }: SprintDeadlineInput,
  today: string = getBeijingToday(),
): SprintDeadline {
  if (!endDate) {
    return {
      label: '未设置截止',
      tone: 'muted',
      remainingDays: null,
      percent: null,
      showProgress: false,
    }
  }

  const start = parseIsoDate(startDate)
  const end = parseIsoDate(endDate)
  const current = parseIsoDate(today)

  if (!end || !current || (startDate && !start) || (start !== null && start > end)) {
    return {
      label: '日期无效',
      tone: 'muted',
      remainingDays: null,
      percent: null,
      showProgress: false,
    }
  }

  const remainingDays = Math.round((end - current) / DAY_MS)
  const percent = start === null ? null : calculateElapsedPercent(current, start, end)

  if (status === 'closed') {
    return {
      label: '已截止',
      tone: 'success',
      remainingDays,
      percent,
      showProgress: start !== null,
    }
  }

  if (remainingDays < 0) {
    return {
      label: `已结束 ${Math.abs(remainingDays)} 天`,
      tone: 'action',
      remainingDays,
      percent,
      showProgress: start !== null,
    }
  }

  if (remainingDays === 0) {
    return {
      label: '今天截止',
      tone: 'action',
      remainingDays,
      percent,
      showProgress: start !== null,
    }
  }

  return {
    label: `距离结束剩余 ${remainingDays} 天`,
    tone: 'action',
    remainingDays,
    percent,
    showProgress: start !== null,
  }
}
