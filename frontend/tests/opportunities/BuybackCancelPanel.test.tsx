import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { recommendationsApi, type BuybackCancelPayload } from '@panwatch/api'
import BuybackCancelPanel from '@/components/BuybackCancelPanel'

vi.mock('@panwatch/api', () => ({
  recommendationsApi: {
    getBuybackCancellations: vi.fn(),
    refreshBuybackCancellations: vi.fn(),
  },
}))

const payload: BuybackCancelPayload = {
  as_of: '2026-11-28 12:00',
  days: 30,
  count: 2,
  summary: { implementing: 1, pending_agm: 1, board: 0, announced: 0 },
  items: [
    {
      art_code: 'A1',
      code: '002669',
      name: '康达新材',
      title: '关于部分回购股份注销完成暨股份变动的公告',
      notice_date: '2026-11-28',
      ratio_pct: 0.64,
      amount_yuan: 23668633.73,
      progress_pct: 66.68,
      progress: 'implementing',
      url: 'https://data.eastmoney.com/notices/detail/002669/A1.html',
    },
    {
      art_code: 'A2',
      code: '300109',
      name: '新开源',
      title: '关于变更回购股份用途并注销的公告',
      notice_date: '2026-11-27',
      ratio_pct: 2.77,
      amount_yuan: 298720000,
      progress_pct: 99.57,
      progress: 'pending_agm',
      url: 'https://data.eastmoney.com/notices/detail/300109/A2.html',
    },
  ],
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('BuybackCancelPanel', () => {
  it('展示公司、比例、金额、回购进度与当前进度', async () => {
    vi.mocked(recommendationsApi.getBuybackCancellations).mockResolvedValue(payload)

    render(<BuybackCancelPanel />)

    expect(await screen.findByText('康达新材')).toBeTruthy()
    expect(screen.getByText('新开源')).toBeTruthy()
    expect(screen.getByText('002669')).toBeTruthy()
    expect(screen.getByText('回购进度')).toBeTruthy()
    expect(screen.getByText('0.64%')).toBeTruthy()
    expect(screen.getByText('2.77%')).toBeTruthy()
    expect(screen.getByText('2366.86 万')).toBeTruthy()
    expect(screen.getByText('2.99 亿')).toBeTruthy()
    expect(screen.getByText('66.7%')).toBeTruthy()
    expect(screen.getByText('99.6%')).toBeTruthy()
    expect(screen.getAllByText('实施中').length).toBeGreaterThan(0)
    expect(screen.getAllByText('待股东会').length).toBeGreaterThan(0)
    expect(screen.getByText('已审议')).toBeTruthy()
    expect(screen.getByText('截至 2026-11-28 12:00')).toBeTruthy()

    const link = screen.getByTitle('关于部分回购股份注销完成暨股份变动的公告')
    expect(link.getAttribute('href')).toBe('https://data.eastmoney.com/notices/detail/002669/A1.html')
    expect(link.getAttribute('target')).toBe('_blank')
  })

  it('无数据时展示空状态', async () => {
    vi.mocked(recommendationsApi.getBuybackCancellations).mockResolvedValue({
      ...payload,
      count: 0,
      summary: { implementing: 0, pending_agm: 0, board: 0, announced: 0 },
      items: [],
    })

    render(<BuybackCancelPanel />)

    expect(await screen.findByText('近 30 天没有回购注销公告')).toBeTruthy()
  })

  it('刷新按钮走刷新接口', async () => {
    vi.mocked(recommendationsApi.getBuybackCancellations).mockResolvedValue(payload)
    vi.mocked(recommendationsApi.refreshBuybackCancellations).mockResolvedValue(payload)

    render(<BuybackCancelPanel />)
    await screen.findByText('康达新材')

    await userEvent.click(screen.getByRole('button', { name: '刷新公告' }))

    await waitFor(() => {
      expect(recommendationsApi.refreshBuybackCancellations).toHaveBeenCalledWith(30)
    })
    expect(recommendationsApi.getBuybackCancellations).toHaveBeenCalledWith(30)
  })
})