import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { dashboardApi, discoveryApi, fetchAPI, portfolioApi } from '@panwatch/api'
import DashboardPage from '@/pages/Dashboard'
import { MarketColorProvider } from '@/hooks/use-market-colors'

vi.mock('@panwatch/api', () => ({
  dashboardApi: {
    indices: vi.fn(), commodities: vi.fn(), defensiveTop: vi.fn(), watchlist: vi.fn(), portfolioSummary: vi.fn(),
    marketStatus: vi.fn(), brief: vi.fn(),
  },
  portfolioApi: { diagnostics: vi.fn(), benchmark: vi.fn() },
  discoveryApi: { marketMap: vi.fn(), marketMapSector: vi.fn(), etfIndexRank: vi.fn() },
  fetchAPI: vi.fn(),
}))
vi.mock('@panwatch/biz-ui/components/onboarding', () => ({ Onboarding: () => null }))

const renderDashboard = () => render(
  <MarketColorProvider>
    <MemoryRouter><DashboardPage /></MemoryRouter>
  </MarketColorProvider>,
)

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: Error) => void
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no })
  return { promise, resolve, reject }
}

const diagnostics = {
  position_count: 2, total_market_value: 10000, total_unrealized_pnl: 1000,
  hhi: 0.5, max_weight: 0.5, by_market: { CN: 10000 }, by_strategy: {}, alerts: [],
}
const summary = { accounts: [], total: {
  total_market_value: 10000, total_cost: 9000, total_pnl: 1000, total_pnl_pct: 11,
  total_daily_pnl: 321, available_funds: 2000, total_assets: 12000,
} }
const benchmark = { excess_return: 1.25, portfolio_return: 2, benchmark_return: 0.75,
  curve: [{ date: '2026-10-01', portfolio: 100, benchmark: 100 }, { date: '2026-10-02', portfolio: 102, benchmark: 100.75 }] }

beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  localStorage.setItem('panwatch_onboarding_completed', 'true')
  for (const api of [dashboardApi, discoveryApi, portfolioApi]) {
    for (const method of Object.values(api)) vi.mocked(method).mockReturnValue(new Promise(() => {}))
  }
  vi.mocked(fetchAPI).mockReturnValue(new Promise(() => {}))
})
afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals() })

describe('dashboard progressive loading', () => {
  it('renders fast data before slow portfolio data, then fills each section independently', async () => {
    const diag = deferred<typeof diagnostics>()
    const ps = deferred<typeof summary>()
    const bn = deferred<typeof benchmark>()
    vi.mocked(portfolioApi.diagnostics).mockReturnValue(diag.promise)
    vi.mocked(dashboardApi.portfolioSummary).mockReturnValue(ps.promise)
    vi.mocked(portfolioApi.benchmark).mockReturnValue(bn.promise)
    vi.mocked(dashboardApi.marketStatus).mockResolvedValue([{ code: 'HK', is_trading: false }])
    vi.mocked(dashboardApi.brief).mockImplementation(type => type === 'premarket'
      ? Promise.resolve({ type, title: '快速简报', content: '已保存的报告', updated_at: '2026-10-03' })
      : new Promise(() => {}))
    renderDashboard()
    expect(await screen.findByText('快速简报')).toBeTruthy()
    expect(screen.getByText('港股')).toBeTruthy()
    expect(portfolioApi.benchmark).toHaveBeenCalledTimes(1)

    // 其余数据逐个回填，不等待整组完成。
    await act(async () => { diag.resolve(diagnostics); ps.resolve(summary); bn.resolve(benchmark) })
    expect(await screen.findByText('+¥321')).toBeTruthy()
    expect(screen.getAllByText(/\+1.25%/).length).toBeGreaterThan(0)
  })

  it('enables scheduled refresh by default', async () => {
    renderDashboard()

    const autoSwitch = await screen.findByRole('switch')
    expect(autoSwitch.getAttribute('data-state')).toBe('checked')
    // 持久化发生在 useEffect 中，开关渲染可能先于落盘。
    await waitFor(() => expect(localStorage.getItem('panwatch_dashboard_autoRefresh')).toBe('true'))
  })

  it('ignores the old benchmark response after a newer refresh finishes', async () => {
    const oldBenchmark = deferred<typeof benchmark>()
    vi.mocked(portfolioApi.benchmark).mockReturnValueOnce(oldBenchmark.promise)
      .mockResolvedValue({ ...benchmark, excess_return: 9 })
    vi.mocked(portfolioApi.diagnostics).mockResolvedValue(diagnostics)
    vi.mocked(dashboardApi.portfolioSummary).mockResolvedValue(summary)
    vi.mocked(dashboardApi.marketStatus).mockResolvedValue([])
    localStorage.setItem('panwatch_dashboard_autoRefresh', 'false')
    renderDashboard()
    const autoSwitch = screen.getByRole('switch')
    // 打开定时刷新开关：开启时立即触发一次加载
    await userEvent.click(autoSwitch)
    await waitFor(() => expect(screen.getAllByText(/\+9.00%/).length).toBeGreaterThan(0))
    await act(async () => { oldBenchmark.resolve({ ...benchmark, excess_return: -9 }) })
    expect(screen.queryByText(/-9.00%/)).toBeNull()
    expect(screen.getAllByText(/\+9.00%/).length).toBeGreaterThan(0)
  })
})
