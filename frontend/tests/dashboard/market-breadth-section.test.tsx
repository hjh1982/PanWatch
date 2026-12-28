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
    curate: vi.fn(),
  },
  portfolioApi: { diagnostics: vi.fn(), benchmark: vi.fn() },
  discoveryApi: { marketBreadth: vi.fn(), etfIndexRank: vi.fn() },
  homeApi: { alertHitsToday: vi.fn(), todos: vi.fn() },
  fetchAPI: vi.fn(),
}))
vi.mock('@/components/DiscoveryPanel', () => ({ default: () => null }))
vi.mock('@panwatch/biz-ui/components/onboarding', () => ({ Onboarding: () => null }))

const COUNTS = [
  46, 9, 9, 14, 37, 51, 87, 211, 532, 1065, 1211,
  180,
  988, 477, 185, 104, 47, 29, 21, 15, 7, 15, 44,
]

const breadth = {
  as_of: '2026-12-28',
  updated_at: 1798456256,
  total: 5384,
  up: 1932,
  down: 3272,
  flat: 180,
  limit_up: 44,
  limit_down: 46,
  max_count: 1211,
  buckets: COUNTS.map((count, index) => ({ pct: index - 11, count })),
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  localStorage.setItem('panwatch_onboarding_completed', 'true')
  localStorage.setItem(DASHBOARD_SECTIONS_STORAGE_KEY, JSON.stringify(['marketBreadth']))
  for (const api of [dashboardApi, discoveryApi, homeApi, portfolioApi]) {
    for (const method of Object.values(api)) vi.mocked(method).mockReturnValue(new Promise(() => {}))
  }
  vi.mocked(fetchAPI).mockReturnValue(new Promise(() => {}))
  vi.mocked(dashboardApi.curate).mockResolvedValue({ items: [] })
})

afterEach(() => {
  cleanup()
  localStorage.clear()
  vi.unstubAllGlobals()
})

function renderDashboard() {
  return render(
    <MarketColorProvider>
      <MemoryRouter><DashboardPage /></MemoryRouter>
    </MarketColorProvider>,
  )
}

it('renders the EastMoney market breadth section with one bar per change bucket', async () => {
  vi.mocked(discoveryApi.marketBreadth).mockResolvedValue(breadth)

  renderDashboard()

  expect(await screen.findByRole('heading', { name: '涨跌统计' })).toBeTruthy()
  expect(discoveryApi.marketBreadth).toHaveBeenCalledTimes(1)
  expect(screen.getByText('2026-12-28 收盘')).toBeTruthy()
  expect(screen.getAllByText('1932').length).toBeGreaterThan(0)
  expect(screen.getByText(/总数\s*5384/)).toBeTruthy()

  const chart = screen.getByRole('group', { name: '涨跌幅分布' })
  expect(within(chart).getAllByRole('button')).toHaveLength(23)
  expect(within(chart).getByRole('button', { name: '涨停 44' })).toBeTruthy()
  expect(within(chart).getByRole('button', { name: '跌停 46' })).toBeTruthy()
  expect(within(chart).getByRole('button', { name: '+1% 988' })).toBeTruthy()

  expect(screen.getByText('悬停柱体查看该档家数与占比')).toBeTruthy()
  fireEvent.mouseEnter(within(chart).getByRole('button', { name: '涨停 44' }))
  expect(screen.getByText(/涨停 · 44 家 · 占 0\.8%/)).toBeTruthy()
})

it('refetches the snapshot when refresh is clicked', async () => {
  vi.mocked(discoveryApi.marketBreadth).mockResolvedValue(breadth)

  renderDashboard()

  expect(await screen.findByRole('heading', { name: '涨跌统计' })).toBeTruthy()
  const section = screen.getByRole('heading', { name: '涨跌统计' }).closest('section') as HTMLElement
  fireEvent.click(within(section).getByRole('button', { name: '刷新' }))

  await waitFor(() => expect(discoveryApi.marketBreadth).toHaveBeenCalledTimes(2))
})

it('shows the unavailable state with a retry button when the source fails', async () => {
  vi.mocked(discoveryApi.marketBreadth).mockRejectedValue(new Error('boom'))

  renderDashboard()

  expect(await screen.findByText('涨跌统计数据暂不可用')).toBeTruthy()
  expect(screen.getByRole('button', { name: '重试' })).toBeTruthy()
})
