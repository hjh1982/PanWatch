import { cleanup, render, screen, waitFor } from '@testing-library/react'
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

  expect(screen.getByText('已显示 7/7')).toBeTruthy()
  expect(screen.getByRole('switch', { name: '组合速览' }).getAttribute('aria-checked')).toBe('true')

  await userEvent.click(screen.getByRole('switch', { name: '组合速览' }))

  expect(JSON.parse(localStorage.getItem(DASHBOARD_SECTIONS_STORAGE_KEY) || '[]')).not.toContain('portfolio')
  expect(screen.getByText('已显示 6/7')).toBeTruthy()
  expect(screen.getByRole('switch', { name: '组合速览' }).getAttribute('aria-checked')).toBe('false')

  await userEvent.click(screen.getByRole('button', { name: '全部显示' }))

  expect(JSON.parse(localStorage.getItem(DASHBOARD_SECTIONS_STORAGE_KEY) || '[]')).toHaveLength(7)
  expect(screen.getByRole('switch', { name: '组合速览' }).getAttribute('aria-checked')).toBe('true')
})

it('allows hiding every section and shows the empty counter', async () => {
  render(<Harness />)

  for (const id of ['组合速览', '指数走势', '大宗商品与宏观', '高股息三巨头', '涨跌统计', '跟踪指数涨跌榜', '盘前/盘后简报']) {
    await userEvent.click(screen.getByRole('switch', { name: id }))
  }

  expect(screen.getByText('已显示 0/7')).toBeTruthy()
  expect(JSON.parse(localStorage.getItem(DASHBOARD_SECTIONS_STORAGE_KEY) || 'null')).toEqual([])
})

it('shows newly merged sections for storage saved before the merge', async () => {
  localStorage.setItem(DASHBOARD_SECTIONS_STORAGE_KEY, JSON.stringify(['portfolio', 'brief']))

  render(<Harness />)

  await waitFor(() => {
    expect(JSON.parse(localStorage.getItem(DASHBOARD_SECTIONS_STORAGE_KEY) || '[]'))
      .toEqual(['portfolio', 'marketBreadth', 'etfIndexRank', 'brief'])
  })
  expect(screen.getByRole('switch', { name: '涨跌统计' }).getAttribute('aria-checked')).toBe('true')
  expect(screen.getByRole('switch', { name: '跟踪指数涨跌榜' }).getAttribute('aria-checked')).toBe('true')
})

it('keeps the renamed market breadth section visible for older storage', async () => {
  localStorage.setItem(DASHBOARD_SECTIONS_STORAGE_KEY, JSON.stringify(['portfolio', 'marketMap', 'brief']))

  render(<Harness />)

  await waitFor(() => {
    expect(JSON.parse(localStorage.getItem(DASHBOARD_SECTIONS_STORAGE_KEY) || '[]'))
      .toEqual(['portfolio', 'marketBreadth', 'etfIndexRank', 'brief'])
  })
  expect(screen.getByRole('switch', { name: '涨跌统计' }).getAttribute('aria-checked')).toBe('true')
})
