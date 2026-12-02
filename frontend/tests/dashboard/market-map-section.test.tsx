import { cleanup, fireEvent, render, screen } from '@testing-library/react'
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
  discoveryApi: {
    marketMap: vi.fn(), marketMapSector: vi.fn(), etfIndexRank: vi.fn(),
  },
  homeApi: { alertHitsToday: vi.fn(), todos: vi.fn() },
  fetchAPI: vi.fn(),
}))
vi.mock('@/components/DiscoveryPanel', () => ({ default: () => null }))
vi.mock('@panwatch/biz-ui/components/onboarding', () => ({ Onboarding: () => null }))

const snapshot = {
  items: [
    {
      symbol: '601939', market: 'CN', name: '建设银行', price: 11.91, change_pct: 2.14,
      change_amount: 0.25, total_market_value: 3115660543177, industry: '银行Ⅱ',
      amount: 5_000_000_000,
    },
    {
      symbol: '600519', market: 'CN', name: '贵州茅台', price: 1453, change_pct: 0.07,
      change_amount: 1.0, total_market_value: 1816369000000, industry: '白酒Ⅱ',
      amount: 2_000_000_000,
    },
  ],
  stats: { total: 5304, up: 726, flat: 73, down: 4505, amount: 1_593_981_035_794.96, market_value: 8_000_000_000_000, as_of: 1793950482 },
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
  vi.mocked(discoveryApi.marketMap).mockResolvedValue(snapshot)
  vi.mocked(discoveryApi.marketMapSector).mockResolvedValue({ items: [], count: 0 })
  vi.mocked(discoveryApi.etfIndexRank).mockResolvedValue(indexRank)
})

afterEach(() => {
  cleanup()
  localStorage.clear()
  delete (HTMLElement.prototype as { clientWidth?: number }).clientWidth
  delete (HTMLElement.prototype as { clientHeight?: number }).clientHeight
  vi.unstubAllGlobals()
})

it('renders the market cloud map and ETF index ranks as homepage sections', async () => {
  render(
    <MarketColorProvider>
      <MemoryRouter><DashboardPage /></MemoryRouter>
    </MarketColorProvider>,
  )

  expect(await screen.findByText('建设银行')).toBeTruthy()
  expect(screen.getByText('贵州茅台')).toBeTruthy()
  expect(discoveryApi.marketMap).toHaveBeenCalledWith({ market: 'CN', limit: 400 })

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

it('shows each sector share of the market under both size modes', async () => {
  render(
    <MarketColorProvider>
      <MemoryRouter><DashboardPage /></MemoryRouter>
    </MarketColorProvider>,
  )

  expect(await screen.findByText('建设银行')).toBeTruthy()
  const capButton = screen.getByRole('button', { name: '总市值' })
  const amountButton = screen.getByRole('button', { name: '成交额' })
  expect(capButton.getAttribute('aria-pressed')).toBe('true')
  // 每个板块标题栏后面显示该板块占全市场的比例（当前口径）。
  expect(screen.getByText('38.9%')).toBeTruthy()
  expect(screen.getByText('22.7%')).toBeTruthy()
  fireEvent.click(amountButton)
  expect(amountButton.getAttribute('aria-pressed')).toBe('true')
  expect(capButton.getAttribute('aria-pressed')).toBe('false')
  expect(screen.getByText('0.3%')).toBeTruthy()
  expect(screen.getByText('0.1%')).toBeTruthy()
})
