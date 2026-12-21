import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fetchAPI, stocksApi } from '@panwatch/api'
import { PortfolioIntradayChart } from '@/components/PortfolioIntradayChart'
import { MarketColorProvider } from '@/hooks/use-market-colors'
import StocksPage from '@/pages/Stocks'

vi.mock('@panwatch/api', async importOriginal => ({
  ...await importOriginal<typeof import('@panwatch/api')>(),
  fetchAPI: vi.fn(),
  stocksApi: { create: vi.fn() },
}))
vi.mock('@panwatch/api/klines', () => ({ klinesApi: { summaryBatch: vi.fn().mockResolvedValue({}) } }))

afterEach(() => { cleanup(); vi.clearAllMocks(); localStorage.clear() })

const baseline = 1_000_000
const points = [
  { time: '09:30', market_value: 1_000_000, total_assets: 1_000_000 },
  { time: '10:30', market_value: 1_020_000, total_assets: 1_020_000 },
  { time: '14:00', market_value: 990_000, total_assets: 990_000 },
  { time: '15:00', market_value: 1_010_000, total_assets: 1_010_000 },
]
const total = { total_market_value: 0, total_cost: 0, total_pnl: 0, total_pnl_pct: 0, total_daily_pnl: 0, available_funds: 0, total_assets: 0 }
const curve = {
  empty: false,
  session_date: '2026-12-18',
  points,
  summary: {
    current_market_value: 1_010_000, baseline_market_value: baseline,
    change: 10_000, change_pct: 1, high: 1_020_000, high_time: '10:30',
    low: 990_000, low_time: '14:00', cash: 0,
  },
  coverage: { positions: 2, intraday: 2, flat: [], markets: ['CN'] },
}

function renderChart(mode?: 'value' | 'pct', base = baseline) {
  return render(
    <MarketColorProvider>
      <PortfolioIntradayChart points={points} baseline={base} emptyText="暂无分时数据" mode={mode} />
    </MarketColorProvider>,
  )
}

const svgTexts = () => {
  const svg = screen.getByRole('img', { name: '日内市值' })
  return Array.from(svg.querySelectorAll('text')).map(node => node.textContent)
}

const renderPage = () => render(
  <MemoryRouter><MarketColorProvider><StocksPage /></MarketColorProvider></MemoryRouter>,
)

function mockPageApi() {
  vi.mocked(fetchAPI).mockImplementation(async path => {
    if (path.startsWith('/portfolio/intraday-curve')) return curve
    if (path === '/stocks') return []
    if (path.startsWith('/portfolio/summary')) return { accounts: [], total }
    if (path === '/quotes/batch') return []
    if (path.startsWith('/suggestions')) return {}
    return []
  })
}

describe('PortfolioIntradayChart display modes', () => {
  it('defaults to market value mode with amount ticks and baseline', () => {
    renderChart()
    const texts = svgTexts()
    expect(texts).toContain('昨收 100万')
    expect(texts).toEqual(expect.arrayContaining(['99万', '100万', '101万', '102万']))
    expect(texts.some(text => text?.includes('%'))).toBe(false)
    expect(screen.getByText('最高').textContent).toBe('最高102万')
    expect(screen.getByText('最低').textContent).toBe('最低99万')
  })

  it('renders return ticks, extremes and baseline label in percent mode', () => {
    renderChart('pct')
    const texts = svgTexts()
    expect(texts).toContain('昨收 0.00%')
    expect(texts).toEqual(expect.arrayContaining(['-1.36%', '-0.12%', '+1.12%', '+2.36%']))
    expect(screen.getByText('最高').textContent).toBe('最高+2.00%')
    expect(screen.getByText('最低').textContent).toBe('最低-1.00%')
    expect(screen.getByText('101万')).toBeTruthy()
  })

  it('falls back to market value mode when the baseline is not positive', () => {
    renderChart('pct', 0)
    const texts = svgTexts()
    expect(texts).toContain('昨收 0万')
    expect(texts.some(text => text?.includes('%'))).toBe(false)
    expect(screen.getByText('最高').textContent).toBe('最高102万')
  })

  it('shows return in the hover tooltip with the amount as secondary detail', () => {
    renderChart('pct')
    const wrapper = screen.getByRole('img', { name: '日内市值' }).parentElement as HTMLDivElement
    wrapper.getBoundingClientRect = () => ({
      left: 0, top: 0, right: 720, bottom: 130, width: 720, height: 130, x: 0, y: 0, toJSON: () => ({}),
    })
    fireEvent.pointerMove(wrapper, { clientX: 720 })
    expect(screen.getByText('+1.00%')).toBeTruthy()
    expect(screen.getByText('1,010,000').parentElement?.textContent).toContain('+10,000')
    fireEvent.pointerLeave(wrapper)
    expect(screen.queryByText('1,010,000')).toBeNull()
  })
})

describe('Stocks page intraday display mode', () => {
  it('switches modes from the toggle and restores the choice after remount', async () => {
    mockPageApi()
    const user = userEvent.setup()
    const view = renderPage()
    const group = await screen.findByRole('group', { name: '显示方式' })
    expect(group.querySelector('[aria-pressed="true"]')?.textContent).toBe('市值')
    expect(await screen.findByText('昨收 100万')).toBeTruthy()

    await user.click(screen.getByRole('button', { name: '收益率' }))
    expect(screen.getByRole('button', { name: '收益率' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByRole('button', { name: '市值' }).getAttribute('aria-pressed')).toBe('false')
    expect(await screen.findByText('昨收 0.00%')).toBeTruthy()
    expect(localStorage.getItem('panwatch_stocks_intradayMode')).toBe('"pct"')

    view.unmount()
    mockPageApi()
    renderPage()
    expect((await screen.findByRole('button', { name: '收益率' })).getAttribute('aria-pressed')).toBe('true')
    expect(await screen.findByText('昨收 0.00%')).toBeTruthy()
  })

  it('resets an unknown persisted mode back to market value', async () => {
    localStorage.setItem('panwatch_stocks_intradayMode', '"bogus"')
    mockPageApi()
    renderPage()
    await waitFor(() => expect(localStorage.getItem('panwatch_stocks_intradayMode')).toBe('"value"'))
    expect((await screen.findByRole('button', { name: '市值' })).getAttribute('aria-pressed')).toBe('true')
    expect(await screen.findByText('昨收 100万')).toBeTruthy()
  })
})
