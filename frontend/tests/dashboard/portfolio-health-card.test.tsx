import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { portfolioApi } from '@panwatch/api'
import PortfolioHealthCard from '@/components/PortfolioHealthCard'

vi.mock('@panwatch/api', () => ({
  portfolioApi: { diagnostics: vi.fn(), benchmark: vi.fn(), attribution: vi.fn(), aiReview: vi.fn() },
}))

const diagnostics = {
  position_count: 3, total_market_value: 10000, total_unrealized_pnl: 1000,
  hhi: 0.4, max_weight: 0.3, by_market: { CN: 8000, HK: 2000 }, by_strategy: {}, alerts: [],
}
const benchmark = {
  excess_return: 1.25, portfolio_return: 2, benchmark_return: 0.75,
  curve: [{ date: '2026-10-01', portfolio: 100, benchmark: 100 }, { date: '2026-10-02', portfolio: 102, benchmark: 100.75 }],
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  vi.mocked(portfolioApi.diagnostics).mockResolvedValue(diagnostics as never)
  vi.mocked(portfolioApi.benchmark).mockResolvedValue(benchmark as never)
  vi.mocked(portfolioApi.attribution).mockResolvedValue({ items: [] } as never)
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('expands all attribution rows', async () => {
  vi.mocked(portfolioApi.attribution).mockResolvedValue({ items: [
    { symbol: '600150', name: '中国船舶', market: 'CN', return_pct: 7.69, weight_pct: 7.7, contribution_pct: 0.59 },
    { symbol: '000933', name: '神火股份', market: 'CN', return_pct: 1.08, weight_pct: 13.3, contribution_pct: 0.14 },
    { symbol: '01898', name: '中煤能源', market: 'HK', return_pct: -13.73, weight_pct: 5.6, contribution_pct: -0.76 },
  ] } as never)
  render(<PortfolioHealthCard />)

  const toggle = await screen.findByRole('button', { name: /查看全部贡献度/ })
  expect(screen.queryByText('区间涨跌')).toBeNull()
  await userEvent.click(toggle)
  expect(screen.getByText('区间涨跌')).toBeTruthy()
  expect(screen.getByText('神火股份')).toBeTruthy()
  expect(screen.getByText('+0.14%')).toBeTruthy()
  await userEvent.click(screen.getByRole('button', { name: /收起/ }))
  expect(screen.queryByText('区间涨跌')).toBeNull()
})

it('shows an empty state without holdings', async () => {
  vi.mocked(portfolioApi.diagnostics).mockResolvedValue({ ...diagnostics, position_count: 0 } as never)
  render(<PortfolioHealthCard />)

  expect(await screen.findByText('暂无持仓，添加持仓后这里给风险与相对大盘表现')).toBeTruthy()
})
