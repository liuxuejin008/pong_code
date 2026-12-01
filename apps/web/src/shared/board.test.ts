import { describe, expect, it } from 'vitest'
import type { BoardItem, Swimlane, TaskType } from '@/api/types'
import {
  boardBugDefaultStatus,
  boardCollapsedStorageKey,
  bugStatusBucket,
  boardItemKey,
  boardLaneId,
  boardRequirementId,
  calculateBoardTotals,
  calculateSwimlaneProgress,
  collectCompletedItemKeys,
  countHiddenCompletedItems,
  filterHiddenCompletedItems,
  isSwimlaneInactive,
} from './board'

function task(id: number, timeSpent = 0, timeEstimate = 0, assigneeName: string | null = null, taskType: TaskType | null = null): BoardItem {
  return {
    id,
    item_type: 'task',
    task_type: taskType,
    item_code: `TASK-${id}`,
    title: `任务 ${id}`,
    description: null,
    status: 'todo',
    priority: 3,
    time_estimate: timeEstimate,
    time_spent: timeSpent,
    assignee_id: null,
    assignee_name: assigneeName,
    project_id: 1,
    sprint_id: 1,
    requirement_id: null,
    requirement_title: null,
  }
}

function bug(id: number, timeSpent = 0, timeEstimate = 0, assigneeName: string | null = null): BoardItem {
  return {
    ...task(id, timeSpent, timeEstimate, assigneeName),
    item_type: 'bug',
  } as BoardItem
}

describe('看板共享规则', () => {
  it('沿用旧版泳道偏好键', () => {
    expect(boardCollapsedStorageKey(7, 11, 13))
      .toBe('pongcode:board:collapsed-swimlanes:v1:7:11:13')
  })

  it('在泳道标识和需求 ID 之间正确转换', () => {
    const lane = {
      requirement: { id: 9 },
    } as Swimlane
    expect(boardLaneId(lane)).toBe('req-9')
    expect(boardRequirementId('req-9')).toBe(9)
    expect(boardRequirementId('unassigned')).toBeNull()
  })

  it('缺陷 5 态归入 3 个看板列（桶）', () => {
    expect(bugStatusBucket('open')).toBe('todo')
    expect(bugStatusBucket('in_progress')).toBe('doing')
    expect(bugStatusBucket('fixed')).toBe('doing')
    expect(bugStatusBucket('closed')).toBe('done')
    expect(bugStatusBucket('rejected')).toBe('done')
    expect(boardBugDefaultStatus).toEqual({
      todo: 'open',
      doing: 'in_progress',
      done: 'closed',
    })
  })

  it('按所有泳道统计完成率与工时', () => {
    const lanes = [{
      requirement: null,
      todo: [task(1, 1.5)],
      doing: [task(2, 2)],
      done: [task(3, 0.5), task(4, 1)],
    }] as Swimlane[]
    expect(calculateBoardTotals(lanes)).toEqual({
      items: 4,
      done: 2,
      hours: 5,
      remainingEstimateByAssignee: [{ name: '未分配', hours: 0 }],
      activeBugCount: 0,
      overdueTaskIds: new Set(),
      overdueTaskCounts: { development: 0, testing: 0 },
      peakHours: { iteration: 0, development: null, testing: null },
      progress: 50,
    })
  })

  it('按负责人统计未完成剩余预估工时和缺陷数量', () => {
    const lanes = [{
      requirement: null,
      todo: [
        bug(1, 1, 4, 'A'),
        task(4, 1, 4, 'A'),
      ],
      doing: [
        bug(2, 0, 5, 'B'),
        task(7, 0, 2, null),
        task(8, 0, 3, 'B'),
      ],
      done: [bug(3, 0.5, 4, 'A')],
    }] as Swimlane[]

    expect(calculateBoardTotals(lanes)).toMatchObject({
      remainingEstimateByAssignee: [
        { name: 'A', hours: 6 },
        { name: 'B', hours: 8 },
        { name: '未分配', hours: 2 },
      ],
      activeBugCount: 2,
    })
  })

  it('只按对应截止日计超期，并只汇总研发风险工时', () => {
    const lanes: Swimlane[] = [{
      requirement: null,
      todo: [task(1, 0, 0, 'A', 'development'), task(2, 1, 7, 'A', 'development'), task(3, 0, 12, 'A', 'other')],
      doing: [task(4, 0, 8, 'A', 'testing'), task(5, 0, 3, 'A'), bug(1, 0, 5, 'A')],
      done: [task(6, 0, 9, 'A', 'development')],
    }]
    const sprint = { status: 'active', development_deadline: '2026-08-10', testing_deadline: '2026-08-11' } as const
    const testingDueToday = calculateBoardTotals(lanes, sprint, '2026-08-11')
    expect(testingDueToday.overdueTaskIds).toEqual(new Set([1, 2]))
    expect(testingDueToday.overdueTaskCounts).toEqual({ development: 2, testing: 0 })
    expect(testingDueToday.remainingEstimateByAssignee).toEqual([{ name: 'A', hours: 6 }])
    expect(testingDueToday.activeBugCount).toBe(1)
    expect(testingDueToday.peakHours).toEqual({ iteration: 34, development: 6, testing: 8 })
    expect(calculateBoardTotals(lanes, sprint, '2026-08-12').overdueTaskCounts).toEqual({ development: 2, testing: 1 })
    expect(calculateBoardTotals(lanes, { ...sprint, status: 'closed' }, '2026-08-12').overdueTaskIds.size).toBe(0)
    expect(calculateBoardTotals(lanes, { ...sprint, development_deadline: null }, '2026-08-12').remainingEstimateByAssignee)
      .toEqual([{ name: 'A', hours: 34 }])
  })

  it('按单条泳道统计完成率', () => {
    const lane = {
      requirement: null,
      todo: [task(1)],
      doing: [task(2)],
      done: [task(3), task(4)],
    } as Swimlane

    expect(calculateSwimlaneProgress(lane)).toBe(50)
    expect(calculateSwimlaneProgress({
      requirement: null,
      todo: [],
      doing: [],
      done: [],
    } as Swimlane)).toBe(0)
  })

  it('没有待处理或进行中工作项的泳道视为非活跃', () => {
    expect(isSwimlaneInactive({
      requirement: null,
      todo: [],
      doing: [],
      done: [task(1)],
    } as Swimlane)).toBe(true)

    expect(isSwimlaneInactive({
      requirement: null,
      todo: [task(1)],
      doing: [],
      done: [],
    } as Swimlane)).toBe(false)

    expect(isSwimlaneInactive({
      requirement: null,
      todo: [],
      doing: [task(2)],
      done: [task(3)],
    } as Swimlane)).toBe(false)
  })

  it('隐藏已完成按开关打开瞬间快照，之后新完成的仍可见', () => {
    const lanes = [{
      requirement: null,
      todo: [],
      doing: [],
      done: [task(1), task(2)],
    }] as Swimlane[]
    const snapshot = collectCompletedItemKeys(lanes)
    expect([...snapshot]).toEqual(['task:1', 'task:2'])
    expect(boardItemKey(task(3))).toBe('task:3')

    const afterMove = [task(1), task(2), task(3)]
    expect(filterHiddenCompletedItems(afterMove, true, snapshot).map(item => item.id)).toEqual([3])
    expect(countHiddenCompletedItems(afterMove, true, snapshot)).toBe(2)
    expect(filterHiddenCompletedItems(afterMove, false, snapshot).map(item => item.id)).toEqual([1, 2, 3])
    expect(countHiddenCompletedItems(afterMove, false, snapshot)).toBe(0)
  })

  it('再次打开隐藏时用当前已完成重拍快照，离开后再拖回的不隐藏', () => {
    const atFirstOpen = collectCompletedItemKeys([{
      requirement: null,
      todo: [],
      doing: [],
      done: [task(1)],
    }] as Swimlane[])
    expect([...atFirstOpen]).toEqual(['task:1'])

    // 关掉隐藏、拖出已完成后再打开：快照应是当时仍在已完成的卡片
    const atSecondOpen = collectCompletedItemKeys([{
      requirement: null,
      todo: [],
      doing: [task(1)],
      done: [task(2)],
    }] as Swimlane[])
    expect([...atSecondOpen]).toEqual(['task:2'])

    const doneAfterDragBack = [task(2), task(1)]
    expect(filterHiddenCompletedItems(doneAfterDragBack, true, atSecondOpen).map(item => item.id))
      .toEqual([1])
    expect(countHiddenCompletedItems(doneAfterDragBack, true, atSecondOpen)).toBe(1)
  })
})
