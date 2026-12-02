import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { dashboardApi, discoveryApi, fetchAPI, homeApi, portfolioApi } from '@panwatch/api'
import DashboardPage from '@/pages/Dashboard'
import { MarketColorProvider } from '@/hooks/use-market-colors'
import { DASHBOARD_SECTIONS_MIGRATION_KEY, DASHBOARD_SECTIONS_STORAGE_KEY } from '@/lib/dashboard-sections'

vi.mock('@panwatch/api', () => ({
  dashboardApi: {
    indices: vi.fn(), commodities: vi.fn(), fearGreed: vi.fn(), defensiveTop: vi.fn(),
    intradaySnapshot: vi.fn(), watchlist: vi.fn(), portfolioSummary: vi.fn(), marketStatus: vi.fn(),
    brief: vi.fn(), curate: vi.fn(),
  },
  portfolioApi: { diagnostics: vi.fn(), benchmark: vi.fn(), attribution: vi.fn() },
  discoveryApi: { marketMap: vi.fn(), marketMapSector: vi.fn() },
  homeApi: { alertHitsToday: vi.fn(), todos: vi.fn() },
  fetchAPI: vi.fn(),
}))
vi.mock('@/components/DiscoveryPanel', () => ({ default: () => null }))
vi.mock('@panwatch/biz-ui/components/onboarding', () => ({ Onboarding: () => null }))

const defensiveTop = {
  as_of: '2026-11-20',
  stocks: [
    { symbol: '601088', name: '中国神华', available: true, close: 45.5, change_pct: -2.1, high60: 52, high60_date: '2026-11-03', drawdown_pct: -12.5, vs_ma20_pct: -3.2, vs_ma60_pct: -1.1, ma20_slope_pct: -0.6, ma60_slope_pct: 0.1, spark: [50, 49, 48] },
  ],
  collective: { warning: false, triggered: 0, total: 3, threshold: 2, drawdown_pct: 8, symbols: [] },
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  localStorage.setItem('panwatch_onboarding_completed', 'true')
  localStorage.setItem(DASHBOARD_SECTIONS_STORAGE_KEY, JSON.stringify(['defensiveTop']))
  localStorage.setItem(DASHBOARD_SECTIONS_MIGRATION_KEY, '1')
  for (const api of [dashboardApi, discoveryApi, homeApi, portfolioApi]) {
    for (const method of Object.values(api)) vi.mocked(method).mockReturnValue(new Promise(() => {}))
  }
  vi.mocked(fetchAPI).mockReturnValue(new Promise(() => {}))
  vi.mocked(dashboardApi.curate).mockResolvedValue({ items: [] })
  vi.mocked(dashboardApi.defensiveTop).mockResolvedValue(defensiveTop)
})
afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals() })

it('only renders the homepage sections enabled in settings', async () => {
  render(
    <MarketColorProvider>
      <MemoryRouter><DashboardPage /></MemoryRouter>
    </MarketColorProvider>,
  )

  expect(await screen.findByText('高股息三巨头 · 做头观察')).toBeTruthy()
  expect(screen.getByRole('button', { name: '首页配置' })).toBeTruthy()
  expect(screen.queryByText('今日要紧事')).toBeNull()
  expect(screen.queryByText('组合体检')).toBeNull()
  expect(screen.queryByText('大盘云图')).toBeNull()
  expect(screen.queryByText('跟踪指数涨跌榜')).toBeNull()
})
