import { mount } from '@vue/test-utils'
import { ElProgress } from 'element-plus'
import { describe, expect, it } from 'vitest'
import { calculateBoardDeadlines, type WorkloadEstimate } from '@/shared/deadline'
import BoardDeadline from './board-deadline.vue'
import BoardDeadlineText from './board-deadline-text.vue'

interface Scenario {
  startDate?: string | null
  endDate?: string | null
  developmentDeadline?: string | null
  status?: 'open' | 'active' | 'closed'
  remainingEstimates?: WorkloadEstimate[]
  today?: string
}

function deadlineProps({
  startDate = '2026-08-01', endDate = '2026-08-14', developmentDeadline = null,
  status = 'active', today = '2026-08-10', remainingEstimates = [{ name: 'A', hours: 24 }, { name: 'B', hours: 8 }],
}: Scenario = {}) {
  const peak = remainingEstimates.length ? Math.max(...remainingEstimates.map(member => member.hours)) : null
  const deadlines = calculateBoardDeadlines(
    { start_date: startDate, end_date: endDate, development_deadline: developmentDeadline, status },
    { iteration: peak, development: peak, testing: null }, today,
  )
  return { deadlines, remainingEstimates, bugCount: 1 }
}

function mountDeadline(scenario: Scenario = {}) {
  return mount(BoardDeadline, { global: { components: { ElProgress } }, props: deadlineProps(scenario) })
}

describe('看板日期与剩余人员工时', () => {
  it.each([
    [12, '有风险', 'var(--pc-warning)'],
    [15, '逾期', 'var(--pc-danger)'],
  ] as const)('研发还剩两天、剩余 %ih 时，直接标出研发日期的风险', (hours, label, color) => {
    const wrapper = mountDeadline({
      developmentDeadline: '2026-08-12', remainingEstimates: [{ name: '甲', hours }],
    })
    const [iteration, development] = wrapper.findAllComponents(BoardDeadlineText)
    expect(iteration?.text()).toBe('距迭代结束 4 天')
    expect(development?.text()).toContain('研发截止 2026-08-12（距离结束剩余 2 天）')
    expect(development?.get('small').text()).toBe(label)
    expect(development?.attributes('style')).toBeUndefined()
    const highlighted = development?.findAll('[style]').filter(node => node.attributes('style')?.includes(color))
    expect(highlighted?.map(node => node.text())).toEqual(['2026-08-12', '2', label])
    const member = wrapper.get('li')
    expect(member.get('strong').text()).toBe(`${hours}h`)
    expect(member.get('strong').attributes('style')).toContain(color)
    expect(member.get('small').text()).toBe(label)
    expect(member.get('small').attributes('style')).toContain(color)
  })

  it('时间圆环随最高工时风险变色，仍按迭代周期显示百分比', async () => {
    const wrapper = mountDeadline({
      today: '2026-08-15',
      developmentDeadline: '2026-08-11',
      remainingEstimates: [{ name: '陈晨', hours: 9 }],
    })
    const ring = wrapper.getComponent(ElProgress)
    expect(wrapper.text()).toContain('迭代已结束 1 天')
    expect(ring.attributes('aria-valuenow')).toBe('100')
    expect(ring.props('color')).toBe('var(--pc-danger)')
    const percentage = wrapper.findAll('span').find(node => node.text() === '100%')
    expect(percentage?.attributes('style')).toContain('var(--pc-danger)')

    await wrapper.setProps(deadlineProps({
      today: '2026-08-10', developmentDeadline: null,
      remainingEstimates: [{ name: '甲', hours: 24 }, { name: '乙', hours: 30 }],
    }))
    expect(ring.props('color')).toBe('var(--pc-danger)')
    await wrapper.setProps(deadlineProps({ remainingEstimates: [{ name: '甲', hours: 24 }] }))
    expect(ring.props('color')).toBe('var(--pc-warning)')
    await wrapper.setProps(deadlineProps({ remainingEstimates: [{ name: '甲', hours: 6 }] }))
    expect(ring.props('color')).toBe('var(--pc-action)')
    expect(ring.attributes('aria-valuenow')).toBe('69')
  })

  it('工时风险按研发截止日计算，迭代倒计时和圆环按迭代结束日计算', () => {
    const wrapper = mountDeadline({ developmentDeadline: '2026-08-12' })
    expect(wrapper.text()).toContain('距迭代结束 4 天')
    expect(wrapper.text()).toContain('研发截止 2026-08-12（距离结束剩余 2 天）')
    expect(wrapper.get('li[data-risk="overdue"]').text()).toBe('A24h逾期')
    const ring = wrapper.getComponent(ElProgress)
    expect(ring.props('type')).toBe('circle')
    expect(ring.attributes('aria-valuenow')).toBe('69')
    expect(ring.attributes('aria-valuetext')).toContain('距离结束剩余 4 天')
    expect(wrapper.text().match(/69%/g)).toHaveLength(1)
  })

  it('默认使用迭代结束日，所有成员按风险和工时排列并计入合计', () => {
    const wrapper = mountDeadline({
      remainingEstimates: [
        { name: '零工时', hours: 0 }, { name: '满负荷', hours: 24 },
        { name: '忙碌', hours: 30.5 }, { name: '甲', hours: 6.1 }, { name: '乙', hours: 6.4 },
      ],
    })
    const members = wrapper.findAll('li')
    expect(members.map(member => member.text())).toEqual(['忙碌30.5h逾期', '满负荷24h有风险', '乙6.4h', '甲6.1h', '零工时0h'])
    expect(members.map(member => member.attributes('data-risk'))).toEqual(['overdue', 'risk', 'normal', 'normal', 'normal'])
    expect(wrapper.text()).toContain('5 人 · 合计 67h')
    expect(wrapper.text()).toContain('缺陷 1')
    expect(wrapper.text()).toContain('研发截止未设置')
  })

  it('关闭迭代时仍展示人员工时但清除风险', async () => {
    const wrapper = mountDeadline()
    expect(wrapper.get('li[data-risk="risk"]').text()).toContain('有风险')
    await wrapper.setProps(deadlineProps({ status: 'closed' }))
    expect(wrapper.text()).toContain('迭代已截止')
    expect(wrapper.findAll('li[data-risk="normal"]')).toHaveLength(2)
    expect(wrapper.getComponent(ElProgress).props('color')).toBe('var(--pc-success)')
  })

  it('迭代尚未开始时仍按独立的研发截止日判断风险', () => {
    const wrapper = mountDeadline({
      startDate: '2026-08-20', endDate: '2026-08-24', developmentDeadline: '2026-08-12',
    })
    expect(wrapper.getComponent(ElProgress).attributes('aria-valuenow')).toBe('0')
    expect(wrapper.text()).toContain('研发截止 2026-08-12（距离结束剩余 2 天）')
    expect(wrapper.get('li[data-risk="overdue"]').text()).toContain('A24h')
  })

  it('缺少开始日或日期无效时隐藏时间圆环', async () => {
    const wrapper = mountDeadline({ startDate: null })
    expect(wrapper.text()).toContain('距迭代结束 4 天')
    expect(wrapper.find('[role="progressbar"]').exists()).toBe(false)
    await wrapper.setProps(deadlineProps({ endDate: '2026-02-30' }))
    expect(wrapper.text()).toContain('日期无效')
    expect(wrapper.find('[role="progressbar"]').exists()).toBe(false)
    expect(wrapper.findAll('li[data-risk="normal"]')).toHaveLength(2)
  })

  it('空列表展示零工时，未分配的工时计入合计', async () => {
    const wrapper = mountDeadline({ remainingEstimates: [] })
    expect(wrapper.text()).toContain('合计 0h')
    expect(wrapper.find('ul').exists()).toBe(false)
    await wrapper.setProps(deadlineProps({ remainingEstimates: [{ name: 'A', hours: 3 }, { name: '未分配', hours: 2 }] }))
    expect(wrapper.text()).toContain('1 人 · 合计 5h')
    expect(wrapper.text()).toContain('未分配2h')
  })
})
