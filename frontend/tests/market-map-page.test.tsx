import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { discoveryApi } from '@panwatch/api'
import MarketMapPage from '@/pages/MarketMap'
import { MarketColorProvider } from '@/hooks/use-market-colors'

vi.mock('@panwatch/api', () => ({
  discoveryApi: { marketMap: vi.fn(), marketMapSector: vi.fn() },
}))
vi.mock('@panwatch/biz-ui/components/stock-insight-modal', () => ({ default: () => null }))

const snapshot = {
  items: [
    {
      symbol: '601939', market: 'CN', name: '建设银行', price: 11.91, change_pct: 2.14,
      change_amount: 0.25, total_market_value: 3115660543177, industry: '银行Ⅱ',
    },
    {
      symbol: '600519', market: 'CN', name: '贵州茅台', price: 1453, change_pct: 0.07,
      change_amount: 1.0, total_market_value: 1816369000000, industry: '白酒Ⅱ',
    },
  ],
  stats: { total: 5304, up: 726, flat: 73, down: 4505, amount: 1_593_981_035_794.96, as_of: 1793950482 },
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, get: () => 900 })
  Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, get: () => 500 })
  vi.mocked(discoveryApi.marketMap).mockResolvedValue(snapshot)
  vi.mocked(discoveryApi.marketMapSector).mockResolvedValue({ items: [], count: 0 })
})

afterEach(() => {
  cleanup()
  delete (HTMLElement.prototype as { clientWidth?: number }).clientWidth
  delete (HTMLElement.prototype as { clientHeight?: number }).clientHeight
  vi.unstubAllGlobals()
})

it('loads the CN market snapshot and renders it', async () => {
  render(
    <MarketColorProvider>
      <MarketMapPage />
    </MarketColorProvider>,
  )

  expect(await screen.findByText('建设银行')).toBeTruthy()
  expect(screen.getByText('贵州茅台')).toBeTruthy()
  expect(discoveryApi.marketMap).toHaveBeenCalledWith({ market: 'CN', limit: 400 })
})