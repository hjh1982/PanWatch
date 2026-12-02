import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { dashboardApi, homeApi, portfolioApi } from '@panwatch/api'
import PortfolioImportantCard from '@/components/PortfolioImportantCard'

vi.mock('@panwatch/api', () => ({
  dashboardApi: { intradaySnapshot: vi.fn(), curate: vi.fn() },
  homeApi: { alertHitsToday: vi.fn(), todos: vi.fn() },
  portfolioApi: { diagnostics: vi.fn() },
}))
vi.mock('@panwatch/biz-ui/components/stock-insight-modal', () => ({ default: () => null }))
vi.mock('@/components/DigestShareCard', () => ({ default: () => null }))

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(dashboardApi.intradaySnapshot).mockResolvedValue({ stocks: [
    { symbol: '600519', name: '贵州茅台', market: 'CN', has_position: true, change_pct: 2.1 },
    { symbol: '000001', name: '平安银行', market: 'CN', has_position: false, change_pct: -1.2, alert_type: 'surge' },
  ] } as never)
  vi.mocked(homeApi.alertHitsToday).mockResolvedValue([
    { rule_id: 1, rule_name: '突破提醒', symbol: '600036', name: '招商银行', market: 'CN', trigger_time: '2026-10-24 10:00', snapshot: {} },
  ] as never)
  vi.mocked(homeApi.todos).mockResolvedValue({ todos: [] } as never)
  vi.mocked(portfolioApi.diagnostics).mockResolvedValue({ position_count: 1, alerts: [] } as never)
  vi.mocked(dashboardApi.curate).mockResolvedValue({ items: [] } as never)
})
afterEach(() => { cleanup() })

it('merges holdings moves, alerts and todos into one AI-curated feed', async () => {
  render(<PortfolioImportantCard />)

  expect(await screen.findByText('贵州茅台')).toBeTruthy()
  expect(screen.getByText('招商银行')).toBeTruthy()
  expect(screen.getByText('平安银行')).toBeTruthy()
  expect(screen.getAllByText('持仓').length).toBeGreaterThan(0)
  expect(screen.getByText('提醒命中')).toBeTruthy()
  expect(dashboardApi.curate).toHaveBeenCalledTimes(1)
})

it('shows a calm empty state when nothing needs attention', async () => {
  vi.mocked(dashboardApi.intradaySnapshot).mockResolvedValue({ stocks: [] } as never)
  vi.mocked(homeApi.alertHitsToday).mockResolvedValue([] as never)
  render(<PortfolioImportantCard />)

  expect(await screen.findByText('今日暂无明显异动或触发信号 ✓')).toBeTruthy()
})
