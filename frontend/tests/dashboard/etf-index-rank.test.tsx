import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { discoveryApi } from '@panwatch/api'
import EtfIndexRank from '@/components/EtfIndexRank'
import { MarketColorProvider } from '@/hooks/use-market-colors'

vi.mock('@panwatch/api', () => ({
  discoveryApi: { etfIndexRank: vi.fn(), etfIndexEtfs: vi.fn() },
}))

const rank = {
  gainers: [{ index: '芯片指数', change_pct: 1.2, etf_count: 2, url: 'https://x/1' }],
  losers: [],
  index_count: 1,
  etf_count: 2,
}

function renderRank() {
  return render(
    <MarketColorProvider>
      <EtfIndexRank />
    </MarketColorProvider>,
  )
}

beforeEach(() => {
  vi.mocked(discoveryApi.etfIndexRank).mockResolvedValue(rank)
  vi.mocked(discoveryApi.etfIndexEtfs).mockResolvedValue({
    index: '芯片指数',
    items: [
      { code: '159995', name: '芯片ETF华夏', change_pct: 1.3 },
      { code: '512760', name: '芯片ETF国泰', change_pct: -0.2 },
    ],
    count: 2,
  })
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('EtfIndexRank', () => {
  it('opens the tracking ETF list with code, name and change on click', async () => {
    renderRank()
    const trigger = await screen.findByRole('button', { name: '2 只ETF' })
    expect(discoveryApi.etfIndexEtfs).not.toHaveBeenCalled()

    await userEvent.click(trigger)

    const gain = (await screen.findByText('159995')).closest('li') as HTMLElement
    expect(gain.textContent).toContain('芯片ETF华夏')
    expect(gain.textContent).toContain('+1.30%')
    const loss = (screen.getByText('512760')).closest('li') as HTMLElement
    expect(loss.textContent).toContain('芯片ETF国泰')
    expect(loss.textContent).toContain('-0.20%')
    expect(discoveryApi.etfIndexEtfs).toHaveBeenCalledWith({ index: '芯片指数' })
  })

  it('fetches the ETF list only once per index', async () => {
    renderRank()
    const trigger = await screen.findByRole('button', { name: '2 只ETF' })

    await userEvent.click(trigger)
    await screen.findByText('159995')
    await userEvent.keyboard('{Escape}')
    await userEvent.click(trigger)
    await screen.findByText('159995')

    expect(discoveryApi.etfIndexEtfs).toHaveBeenCalledTimes(1)
  })
})
