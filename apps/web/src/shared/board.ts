import type { BoardItem, Bug, Sprint, Swimlane } from '@/api/types'
import { getBeijingToday, type DeadlinePeakHours } from './deadline'

export type BoardStatus = 'todo' | 'doing' | 'done'

export const BOARD_HIDE_COMPLETED_STORAGE_KEY = 'pongcode:board:hide-completed'
export const BOARD_COLLAPSED_SWIMLANES_STORAGE_PREFIX = 'pongcode:board:collapsed-swimlanes:v1'

/** 缺陷状态 → 看板列（桶）：待处理→左；处理中/已修复→中；已拒绝/已验证→右 */
export function bugStatusBucket(status: string): BoardStatus {
  if (status === 'in_progress' || status === 'fixed')
    return 'doing'
  if (status === 'rejected' || status === 'closed')
    return 'done'
  return 'todo'
}

/** 拖拽/菜单落到某列时缺陷的默认状态（列内排序、同桶移动时保留原状态） */
export const boardBugDefaultStatus: Record<BoardStatus, Bug['status']> = {
  todo: 'open',
  doing: 'in_progress',
  done: 'closed',
}

export function boardItemKey(item: Pick<BoardItem, 'item_type' | 'id'>) {
  return `${item.item_type}:${item.id}`
}

/** 收集「隐藏已完成」打开瞬间已在「已完成」列的工作项键。 */
export function collectCompletedItemKeys(swimlanes: Swimlane[]) {
  return new Set(swimlanes.flatMap(lane => lane.done.map(boardItemKey)))
}

/**
 * 隐藏已完成时：只藏开关打开瞬间的快照卡片；之后新拖入已完成的仍可见，方便拖回。
 * 进页时开关已开，视为同一次「打开」。
 */
export function filterHiddenCompletedItems(
  items: BoardItem[],
  hideCompleted: boolean,
  hiddenCompletedKeys: ReadonlySet<string>,
) {
  if (!hideCompleted)
    return items
  return items.filter(item => !hiddenCompletedKeys.has(boardItemKey(item)))
}

export function countHiddenCompletedItems(
  items: BoardItem[],
  hideCompleted: boolean,
  hiddenCompletedKeys: ReadonlySet<string>,
) {
  if (!hideCompleted)
    return 0
  return items.filter(item => hiddenCompletedKeys.has(boardItemKey(item))).length
}

export function boardLaneId(lane: Swimlane) {
  return lane.requirement ? `req-${lane.requirement.id}` : 'unassigned'
}

export function boardRequirementId(laneId: string) {
  return laneId.startsWith('req-') ? Number(laneId.slice(4)) : null
}

export function boardCollapsedStorageKey(
  userId: number | 'anonymous',
  projectId: number,
  sprintId: number,
) {
  return `${BOARD_COLLAPSED_SWIMLANES_STORAGE_PREFIX}:${userId}:${projectId}:${sprintId}`
}

/** 泳道没有待处理、进行中工作项时视为非活跃，默认折叠。 */
export function isSwimlaneInactive(lane: Swimlane) {
  return lane.todo.length === 0 && lane.doing.length === 0
}

export function calculateSwimlaneProgress(lane: Swimlane) {
  const items = lane.todo.length + lane.doing.length + lane.done.length
  return items ? Math.round(lane.done.length / items * 100) : 0
}

export function calculateBoardTotals(
  swimlanes: Swimlane[],
  sprint?: Pick<Sprint, 'status' | 'development_deadline' | 'testing_deadline'> | null,
  today = getBeijingToday(),
) {
  const items: BoardItem[] = swimlanes.flatMap(lane => [...lane.todo, ...lane.doing, ...lane.done])
  const activeItems: BoardItem[] = swimlanes.flatMap(lane => [...lane.todo, ...lane.doing])
  const done = swimlanes.reduce((sum, lane) => sum + lane.done.length, 0)
  const remainingHours = {
    iteration: new Map<string, number>(),
    development: new Map<string, number>(),
    testing: new Map<string, number>(),
  }
  // null 表示没有未完成项，0 表示仍有未完成项但没有剩余预估工时。
  const peakHours: DeadlinePeakHours = { iteration: null, development: null, testing: null }
  function addHours(scope: keyof typeof remainingHours, assignee: string, hours: number) {
    const estimates = remainingHours[scope]
    const total = Number(((estimates.get(assignee) ?? 0) + hours).toFixed(1))
    estimates.set(assignee, total)
    peakHours[scope] = Math.max(peakHours[scope] ?? 0, total)
  }
  const overdueTaskIds = new Set<number>()
  const overdueTaskCounts = { development: 0, testing: 0 }
  let activeBugCount = 0

  for (const item of activeItems) {
    const assignee = item.assignee_name || '未分配'
    const remaining = Math.max(Number(item.time_estimate || 0) - Number(item.time_spent || 0), 0)
    addHours('iteration', assignee, remaining)
    if (item.item_type === 'bug')
      activeBugCount += 1
    if (item.item_type === 'task') {
      const type = item.task_type
      if (type === 'development' || type === 'testing') {
        addHours(type, assignee, remaining)
        const deadline = type === 'development' ? sprint?.development_deadline : sprint?.testing_deadline
        if (sprint?.status !== 'closed' && deadline && today > deadline) {
          overdueTaskIds.add(item.id)
          overdueTaskCounts[type] += 1
        }
      }
    }
  }

  const remainingEstimateByAssignee = sprint?.development_deadline ? remainingHours.development : remainingHours.iteration
  return {
    items: items.length,
    done,
    hours: Number(
      items.reduce((sum, item) => sum + Number(item.time_spent || 0), 0).toFixed(1),
    ),
    remainingEstimateByAssignee: [...remainingEstimateByAssignee.entries()]
      .map(([name, hours]) => ({ name, hours }))
      .sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0)),
    activeBugCount,
    peakHours,
    overdueTaskIds,
    overdueTaskCounts,
    progress: items.length ? Math.round(done / items.length * 100) : 0,
  }
}

export function formatHours(value: number) {
  if (!Number.isFinite(value))
    return '0'
  return Number.isInteger(value) ? String(value) : String(Number(value.toFixed(1)))
}
