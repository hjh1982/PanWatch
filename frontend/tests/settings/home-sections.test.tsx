import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it } from 'vitest'
import HomeSectionsSettings from '@/components/HomeSectionsSettings'
import { useDashboardSections } from '@/hooks/use-dashboard-sections'
import { DASHBOARD_SECTIONS_STORAGE_KEY } from '@/lib/dashboard-sections'

function Harness() {
  const { visible, toggle, showAll } = useDashboardSections()
  return (
    <HomeSectionsSettings
      visible={visible}
      onToggle={toggle}
      onShowAll={showAll}
    />
  )
}

beforeEach(() => localStorage.clear())
afterEach(() => { cleanup(); localStorage.clear() })

it('hides a homepage section and can restore all sections', async () => {
  render(<Harness />)

  expect(screen.getByText('已显示 11/11')).toBeTruthy()
  expect(screen.getByRole('switch', { name: '组合速览' }).getAttribute('aria-checked')).toBe('true')

  await userEvent.click(screen.getByRole('switch', { name: '组合速览' }))

  expect(JSON.parse(localStorage.getItem(DASHBOARD_SECTIONS_STORAGE_KEY) || '[]')).not.toContain('portfolio')
  expect(screen.getByText('已显示 10/11')).toBeTruthy()
  expect(screen.getByRole('switch', { name: '组合速览' }).getAttribute('aria-checked')).toBe('false')

  await userEvent.click(screen.getByRole('button', { name: '全部显示' }))

  expect(JSON.parse(localStorage.getItem(DASHBOARD_SECTIONS_STORAGE_KEY) || '[]')).toHaveLength(11)
  expect(screen.getByRole('switch', { name: '组合速览' }).getAttribute('aria-checked')).toBe('true')
})

it('allows hiding every section and shows the empty counter', async () => {
  render(<Harness />)

  for (const id of ['组合速览', '指数走势', '大宗商品与宏观', 'A股恐贪', '高股息三巨头', '大盘云图', '持仓公告', '事件日历', '今日要紧事', '组合体检', '盘前/盘后简报']) {
    await userEvent.click(screen.getByRole('switch', { name: id }))
  }

  expect(screen.getByText('已显示 0/11')).toBeTruthy()
  expect(JSON.parse(localStorage.getItem(DASHBOARD_SECTIONS_STORAGE_KEY) || 'null')).toEqual([])
})
