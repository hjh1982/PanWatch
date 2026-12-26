import { cleanup, render, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AnomalyBoardSnapshot } from '@panwatch/api'
import { discoveryApi } from '@panwatch/api'
import AnomalyBoardMap from '@/components/AnomalyBoardMap'
import { MarketColorProvider } from '@/hooks/use-market-colors'

vi.mock('@panwatch/api', () => ({
  discoveryApi: { anomalyBoards: vi.fn() },
}))

const snapshot: AnomalyBoardSnapshot = {
  groups: [
    {
      code: 'BK1127',
      name: 'AI芯片',
      change_pct: 4.2,
      speed: 1.5,
      amount: 12e9,
      float_market_value: 300e9,
      total_market_value: 320e9,
      main_inflow: 1.5e9,
      main_ratio: 12.5,
      up: 60,
      down: 8,
      lead_stock: '寒武纪-U',
      lead_pct: 12.34,
      score: 78.5,
      parts: { pct: 0.1575, speed: 0.1, main: 0.125, breadth: 0.02 },
      stock_total: 120,
      stocks: [
        {
          symbol: '688256', market: 'CN', name: '寒武纪-U', price: 588.0, change_pct: 12.34,
          change_amount: 64.6, amount: 3.2e9, turnover_rate: 2.8,
          total_market_value: 250e9, float_market_value: 240e9, main_inflow: 5e8,
        },
        {
          symbol: '688041', market: 'CN', name: '海光信息', price: 130.0, change_pct: -1.2,
          change_amount: -1.58, amount: 1.8e9, turnover_rate: 1.5,
          total_market_value: 300e9, float_market_value: 280e9, main_inflow: -5e7,
        },
      ],
    },
    {
      code: 'BK0005',
      name: '光伏设备',
      change_pct: -2.4,
      speed: -0.8,
      amount: 8e9,
      float_market_value: 100e9,
      total_market_value: 110e9,
      main_inflow: -6e8,
      main_ratio: 7.5,
      up: 6,
      down: 40,
      lead_stock: '隆基绿能',
      lead_pct: 1.2,
      score: 52.3,
      parts: { pct: 0.09, speed: 0.0533, main: 0.075, breadth: 0.0741 },
      stock_total: 80,
      stocks: [
        {
          symbol: '601012', market: 'CN', name: '隆基绿能', price: 18.2, change_pct: -2.4,
          change_amount: -0.45, amount: 1.2e9, turnover_rate: 1.1,
          total_market_value: 90e9, float_market_value: 85e9, main_inflow: -2e7,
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

/** 个股方块（aria-label 以涨跌幅结尾，区别于头部带 aria-label 的控件）。 */
function tilesOf(container: HTMLElement): HTMLElement[] {
  return Array.from(container.querySelectorAll<HTMLElement>('button[aria-label$="%"]'))
}

function tileOf(container: HTMLElement, name: string): HTMLElement {
  const found = tilesOf(container).find((tile) => (tile.getAttribute('aria-label') || '').includes(name))
  if (!found) throw new Error(`tile not found: ${name}`)
  return found
}

function renderMap(props: Partial<React.ComponentProps<typeof AnomalyBoardMap>> = {}) {
  return render(
    <MarketColorProvider>
      <AnomalyBoardMap onSelectStock={vi.fn()} {...props} />
    </MarketColorProvider>,
  )
}

beforeEach(() => {
  vi.mocked(discoveryApi.anomalyBoards).mockReset()
  vi.mocked(discoveryApi.anomalyBoards).mockResolvedValue(snapshot)
  // jsdom 不做布局，容器测量恒为 0；这里给出固定视口尺寸让云图铺满。
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, get: () => 900 })
  Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, get: () => 300 })
})

afterEach(() => {
  cleanup()
  delete (HTMLElement.prototype as { clientWidth?: number }).clientWidth
  delete (HTMLElement.prototype as { clientHeight?: number }).clientHeight
  localStorage.clear()
})

describe('AnomalyBoardMap', () => {
  it('draws one tile per stock grouped by anomaly board and loads with default params', async () => {
    const { container, getAllByText } = renderMap()

    await waitFor(() => expect(tilesOf(container)).toHaveLength(3))
    expect(discoveryApi.anomalyBoards).toHaveBeenCalledWith({ direction: 'all', limit: 16 })

    const cnn = tileOf(container, '寒武纪-U')
    expect(cnn.textContent).toContain('寒武纪-U')
    expect(cnn.textContent).toContain('+12.34%')
    expect(cnn.getAttribute('aria-label')).toBe('AI芯片 寒武纪-U +12.34%')
    const hyg = tileOf(container, '海光信息')
    expect(hyg.textContent).toContain('海光信息')
    expect(hyg.textContent).toContain('-1.20%')
    const lj = tileOf(container, '隆基绿能')
    expect(lj.textContent).toContain('隆基绿能')
    expect(lj.textContent).toContain('-2.40%')

    expect(getAllByText('AI芯片').length).toBeGreaterThan(0)
    expect(getAllByText('光伏设备').length).toBeGreaterThan(0)
    // 板块标题条：异动分与板块涨跌幅
    expect(getAllByText('异动 79').length).toBeGreaterThan(0)
    expect(getAllByText('异动 52').length).toBeGreaterThan(0)
    expect(getAllByText('+4.20%').length).toBeGreaterThan(0)
    for (const tile of tilesOf(container)) {
      expect(Number.parseFloat(tile.style.width)).toBeGreaterThan(0)
      expect(Number.parseFloat(tile.style.height)).toBeGreaterThan(0)
    }
    // 头部统计：候选 / 展示 与 拉升 / 跳水 板块数
    expect(container.textContent).toContain('候选 180 · 展示 2')
    expect(container.textContent).toContain('拉升 200 · 跳水 112')
    expect(container.textContent).toContain('数据')
  })

  it('colors gains with the up palette and losses with the down palette', async () => {
    const { container } = renderMap()
    await waitFor(() => expect(tilesOf(container)).toHaveLength(3))

    const gain = tileOf(container, '寒武纪-U')
    const loss = tileOf(container, '海光信息')
    expect(gain.style.backgroundColor).toMatch(/^rgb\(/)
    expect(loss.style.backgroundColor).toMatch(/^rgb\(/)
    expect(gain.style.backgroundColor).not.toBe(loss.style.backgroundColor)
  })

  it('shows board metrics, hovered stock and the full board list on hover', async () => {
    const { container, getByRole, queryByRole } = renderMap()
    await waitFor(() => expect(tilesOf(container)).toHaveLength(3))
    const cnn = tileOf(container, '寒武纪-U')

    await userEvent.hover(cnn)
    const tip = getByRole('tooltip')
    expect(tip.textContent).toContain('AI芯片')
    expect(tip.textContent).toContain('异动 79')
    expect(tip.textContent).toContain('涨速')
    expect(tip.textContent).toContain('+1.50%')
    expect(tip.textContent).toContain('主力净占比')
    expect(tip.textContent).toContain('+12.5%')
    expect(tip.textContent).toContain('涨跌家数')
    expect(tip.textContent).toContain('领涨股')
    expect(tip.textContent).toContain('前 2 / 120 只')
    // 悬停个股
    expect(tip.textContent).toContain('寒武纪-U')
    expect(tip.textContent).toContain('688256')
    expect(tip.textContent).toContain('588.00')
    expect(tip.textContent).toContain('+64.60')
    expect(tip.textContent).toContain('+12.34%')
    // 板块成分股列表
    const list = within(tip.querySelector('.scrollbar') as HTMLElement)
    expect(list.getAllByRole('button')).toHaveLength(2)
    expect(tip.textContent).toContain('海光信息')
    expect(tip.textContent).toContain('-1.20%')

    // 悬停时整块板块高亮（黄色描边），其他板块不受影响。
    await waitFor(() => expect(cnn.style.outline).toContain('255, 214, 20'))
    expect(tileOf(container, '隆基绿能').style.outline).toBe('')

    await userEvent.unhover(cnn)
    await waitFor(() => expect(queryByRole('tooltip')).toBeNull())
  })

  it('sorts the board list by change percent and toggles direction', async () => {
    const { container, getByRole } = renderMap()
    await waitFor(() => expect(tilesOf(container)).toHaveLength(3))

    await userEvent.hover(tileOf(container, '寒武纪-U'))
    const tip = getByRole('tooltip')
    const list = within(tip.querySelector('.scrollbar') as HTMLElement)
    const names = () => list.getAllByRole('button').map((row) => row.textContent || '')
    expect(names()[0]).toContain('寒武纪-U')
    expect(names()[1]).toContain('海光信息')

    await userEvent.click(within(tip).getByRole('button', { name: '涨跌幅 ↓' }))
    await waitFor(() => expect(names()[0]).toContain('海光信息'))
    expect(names()[1]).toContain('寒武纪-U')
  })

  it('opens the requested stock when a tile is clicked', async () => {
    const onSelectStock = vi.fn()
    const { container } = renderMap({ onSelectStock })
    await waitFor(() => expect(tilesOf(container)).toHaveLength(3))

    await userEvent.click(tileOf(container, '隆基绿能'))
    expect(onSelectStock).toHaveBeenCalledWith('601012', 'CN', '隆基绿能')
  })

  it('requests a new snapshot when direction or board count changes, not on size mode', async () => {
    const { container, getByRole } = renderMap()
    await waitFor(() => expect(tilesOf(container)).toHaveLength(3))

    const directionGroup = getByRole('group', { name: '异动方向' })
    await userEvent.click(within(directionGroup).getByRole('button', { name: '拉升' }))
    await waitFor(() =>
      expect(discoveryApi.anomalyBoards).toHaveBeenLastCalledWith({ direction: 'up', limit: 16 }),
    )

    const limitGroup = getByRole('group', { name: '板块数' })
    await userEvent.click(within(limitGroup).getByRole('button', { name: '24' }))
    await waitFor(() =>
      expect(discoveryApi.anomalyBoards).toHaveBeenLastCalledWith({ direction: 'up', limit: 24 }),
    )
    expect(discoveryApi.anomalyBoards).toHaveBeenCalledTimes(3)

    const sizeGroup = getByRole('group', { name: '面积口径' })
    const capButton = within(sizeGroup).getByRole('button', { name: '流通市值' })
    const amountButton = within(sizeGroup).getByRole('button', { name: '成交额' })
    expect(capButton.getAttribute('aria-pressed')).toBe('true')
    await userEvent.click(amountButton)
    expect(amountButton.getAttribute('aria-pressed')).toBe('true')
    expect(capButton.getAttribute('aria-pressed')).toBe('false')
    // 切面积口径只是本地换算法，不重新拉数
    expect(discoveryApi.anomalyBoards).toHaveBeenCalledTimes(3)
    // 成交额口径下仍按成交额给出正面积
    for (const tile of tilesOf(container)) {
      expect(Number.parseFloat(tile.style.width)).toBeGreaterThan(0)
    }
  })

  it('shows loading, error with retry and empty states', async () => {
    vi.mocked(discoveryApi.anomalyBoards).mockReturnValueOnce(new Promise(() => {}))
    const loading = renderMap()
    expect(loading.getByText('异动板块加载中…')).toBeTruthy()
    loading.unmount()
    cleanup()

    vi.mocked(discoveryApi.anomalyBoards).mockRejectedValueOnce(new Error('down'))
    const failed = renderMap()
    expect(await failed.findByText('异动板块数据暂不可用')).toBeTruthy()
    vi.mocked(discoveryApi.anomalyBoards).mockResolvedValueOnce(snapshot)
    await userEvent.click(failed.getByRole('button', { name: '重试' }))
    await waitFor(() => expect(tilesOf(failed.container)).toHaveLength(3))
    failed.unmount()
    cleanup()

    vi.mocked(discoveryApi.anomalyBoards).mockResolvedValueOnce({ groups: [], stats: snapshot.stats })
    const empty = renderMap()
    expect(await empty.findByText('当前方向暂无符合条件的异动板块')).toBeTruthy()
  })
})
