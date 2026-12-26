import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { dashboardApi, discoveryApi, fetchAPI, homeApi, portfolioApi } from '@panwatch/api'
import DashboardPage from '@/pages/Dashboard'
import { MarketColorProvider } from '@/hooks/use-market-colors'
import { DASHBOARD_SECTIONS_STORAGE_KEY } from '@/lib/dashboard-sections'

vi.mock('@panwatch/api', () => ({
  dashboardApi: {
    indices: vi.fn(), commodities: vi.fn(), defensiveTop: vi.fn(), intradaySnapshot: vi.fn(),
    watchlist: vi.fn(), portfolioSummary: vi.fn(), marketStatus: vi.fn(), brief: vi.fn(),
  },
  portfolioApi: { diagnostics: vi.fn(), benchmark: vi.fn() },
  discoveryApi: { anomalyBoards: vi.fn(), etfIndexRank: vi.fn() },
  homeApi: { alertHitsToday: vi.fn(), todos: vi.fn() },
  fetchAPI: vi.fn(),
}))
vi.mock('@/components/DiscoveryPanel', () => ({ default: () => null }))
vi.mock('@panwatch/biz-ui/components/onboarding', () => ({ Onboarding: () => null }))

const snapshot = {
  groups: [
    {
      code: 'BK1127', name: 'AI芯片', change_pct: 4.2, speed: 1.5, amount: 12e9,
      float_market_value: 300e9, total_market_value: 320e9, main_inflow: 1.5e9, main_ratio: 12.5,
      up: 60, down: 8, lead_stock: '寒武纪-U', lead_pct: 12.34, score: 78.5,
      parts: { pct: 0.1575, speed: 0.1, main: 0.125, breadth: 0.02 }, stock_total: 120,
      stocks: [
        {
          symbol: '688256', market: 'CN', name: '寒武纪-U', price: 588.0, change_pct: 12.34,
          change_amount: 64.6, amount: 3.2e9, turnover_rate: 2.8,
          total_market_value: 250e9, float_market_value: 240e9, main_inflow: 5e8,
        },
      ],
    },
    {
      code: 'BK0010', name: '白酒Ⅱ', change_pct: -1.8, speed: -0.4, amount: 5e9,
      float_market_value: 200e9, total_market_value: 210e9, main_inflow: -3e8, main_ratio: 6,
      up: 4, down: 30, lead_stock: '贵州茅台', lead_pct: 0.2, score: 41.2,
      parts: { pct: 0.0675, speed: 0.0267, main: 0.06, breadth: 0.0687 }, stock_total: 20,
      stocks: [
        {
          symbol: '600519', market: 'CN', name: '贵州茅台', price: 1453, change_pct: -1.8,
          change_amount: -26.6, amount: 2e9, turnover_rate: 0.3,
          total_market_value: 1800e9, float_market_value: 1750e9, main_inflow: -1e8,
        },
      ],
    },
  ],
  stats: {
    direction: 'all', limit: 16, as_of: 1798186311, min_amount: 3e8, stocks_per_board: 60,
    total_boards: 576, theme_boards: 438, eligible: 312, matched: 180, selected: 2,
    up_boards: 200, down_boards: 112,
  },
}

const indexRank = {
  gainers: [
    {
      index: '半导体材料设备指数', change_pct: 10.1, etf_count: 5,
      url: 'https://quote.eastmoney.com/unify/r/2.931743',
    },
    {
      index: '国证芯片指数', change_pct: 10.05, etf_count: 4,
      url: 'https://quote.eastmoney.com/unify/r/0.980017',
    },
  ],
  losers: [
    {
      index: '中证银行指数', change_pct: -1.42, etf_count: 12,
      url: 'https://quote.eastmoney.com/unify/r/0.399986',
    },
  ],
  index_count: 468,
  etf_count: 1598,
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, get: () => 1400 })
  Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, get: () => 700 })
  localStorage.setItem('panwatch_onboarding_completed', 'true')
  localStorage.setItem(DASHBOARD_SECTIONS_STORAGE_KEY, JSON.stringify(['marketMap', 'etfIndexRank']))
  for (const api of [dashboardApi, discoveryApi, homeApi, portfolioApi]) {
    for (const method of Object.values(api)) vi.mocked(method).mockReturnValue(new Promise(() => {}))
  }
  vi.mocked(fetchAPI).mockReturnValue(new Promise(() => {}))
  vi.mocked(discoveryApi.anomalyBoards).mockResolvedValue(snapshot)
  vi.mocked(discoveryApi.etfIndexRank).mockResolvedValue(indexRank)
})

afterEach(() => {
  cleanup()
  localStorage.clear()
  delete (HTMLElement.prototype as { clientWidth?: number }).clientWidth
  delete (HTMLElement.prototype as { clientHeight?: number }).clientHeight
  vi.unstubAllGlobals()
})

it('renders the anomaly board map and ETF index ranks as homepage sections', async () => {
  render(
    <MarketColorProvider>
      <MemoryRouter><DashboardPage /></MemoryRouter>
    </MarketColorProvider>,
  )

  expect(await screen.findByText('AI芯片')).toBeTruthy()
  expect(screen.getByText('寒武纪-U')).toBeTruthy()
  expect(screen.getByText('白酒Ⅱ')).toBeTruthy()
  expect(screen.getByText('贵州茅台')).toBeTruthy()
  expect(screen.getByRole('heading', { name: '异动板块' })).toBeTruthy()
  expect(discoveryApi.anomalyBoards).toHaveBeenCalledWith({ direction: 'all', limit: 16 })

  expect(await screen.findByText('半导体材料设备指数')).toBeTruthy()
  expect(screen.getByText('中证银行指数')).toBeTruthy()
  expect(screen.getByText('涨幅前十')).toBeTruthy()
  expect(screen.getByText('跌幅前十')).toBeTruthy()
  expect(discoveryApi.etfIndexRank).toHaveBeenCalledWith({ limit: 10 })

  const link = screen.getByRole('link', { name: '半导体材料设备指数' })
  expect(link.getAttribute('href')).toBe('https://quote.eastmoney.com/unify/r/2.931743')
  expect(link.getAttribute('target')).toBe('_blank')
  expect(link.getAttribute('rel')).toBe('noopener noreferrer')
})

it('switches size mode and anomaly direction from the map header', async () => {
  render(
    <MarketColorProvider>
      <MemoryRouter><DashboardPage /></MemoryRouter>
    </MarketColorProvider>,
  )

  expect(await screen.findByText('AI芯片')).toBeTruthy()
  const capButton = screen.getByRole('button', { name: '流通市值' })
  const amountButton = screen.getByRole('button', { name: '成交额' })
  expect(capButton.getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(amountButton)
  expect(amountButton.getAttribute('aria-pressed')).toBe('true')
  expect(capButton.getAttribute('aria-pressed')).toBe('false')

  const directionGroup = screen.getByRole('group', { name: '异动方向' })
  fireEvent.click(within(directionGroup).getByRole('button', { name: '拉升' }))
  await waitFor(() =>
    expect(discoveryApi.anomalyBoards).toHaveBeenLastCalledWith({ direction: 'up', limit: 16 }),
  )
})
