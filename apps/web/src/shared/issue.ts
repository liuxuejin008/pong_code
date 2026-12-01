import type { Issue, TaskType } from '@/api/types'

export const taskTypeLabels: Record<TaskType, string> = {
  development: '研发',
  testing: '测试',
  other: '其他',
}

export function taskLateCreationLabel(issue: Pick<Issue, 'task_type' | 'after_development_deadline' | 'after_testing_deadline'>) {
  if (issue.task_type === 'development' && issue.after_development_deadline)
    return '研发后创建'
  if (issue.task_type === 'testing' && issue.after_testing_deadline)
    return '测试后创建'
  return ''
}
