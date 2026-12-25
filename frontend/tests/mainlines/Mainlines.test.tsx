import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchAPI } from '@panwatch/api/client'
import MainlinesPage from '@/pages/Mainlines'
import type { MainlineItem, MainlineMonthPayload, MainlineRebuildStatus } from '@panwatch/api/mainlines'

vi.mock('@panwatch/api/client', () => ({ fetchAPI: vi.fn() }))

const mockedFetchAPI = vi.mocked(fetchAPI)

const currentMonth = (() => {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
})()

function previousMonth(month: string): string {
  const [year, mon] = month.split('-').map(Number)
  const date = new Date(year, mon - 2, 1)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`
}

const mainlineItem: MainlineItem = {
  rank: 1,
  code: 'BK1158',
  name: '减速器',
  score: 98.2,
  ret1: 4.52,
  ret3: 8.3,
  ret5: 12.1,
  amount_ratio: 2.1,
  turnover: 5.4,
  rank_pct: 99.1,
  close: 1200.5,
  amount: 123456789,
}

const candidateItem: MainlineItem = {
  code: 'BK0689',
  name: '阿里概念',
  score: 71.5,
  ret1: 2.1,
  ret3: 1.2,
  ret5: 0.4,
  amount_ratio: 1.3,
  turnover: 3.2,
  rank_pct: 90.5,
  close: 980.2,
  amount: 98765432,
}

function makePayload(overrides: Partial<MainlineMonthPayload> = {}): MainlineMonthPayload {
  return {
    month: currentMonth,
    trading_days: 3,
    covered_days: 2,
    mainline_days: 1,
    needs_backfill: false,
    days: [
      {
        date: `${currentMonth}-01`,
        weekday: 2,
        covered: true,
        has_mainline: true,
        items: [mainlineItem],
        candidates: [mainlineItem],
      },
      {
        date: `${currentMonth}-02`,
        weekday: 3,
        covered: true,
        has_mainline: false,
        items: [],
        candidates: [candidateItem],
      },
      {
        date: `${currentMonth}-03`,
        weekday: 4,
        covered: false,
        has_mainline: false,
        items: [],
        candidates: [],
      },
    ],
    ...overrides,
  }
}

const idleStatus: MainlineRebuildStatus = {
  id: null,
  status: 'idle',
  progress: 0,
  total: 0,
  boards_ok: 0,
  errors: 0,
  days_written: 0,
  message: '',
  error: '',
  started_at: null,
  finished_at: null,
  range: { start: null, end: null },
}

function mockMonth(payload: MainlineMonthPayload, status: MainlineRebuildStatus = idleStatus) {
  mockedFetchAPI.mockImplementation((path: string) => {
    if (path.startsWith('/market-mainlines/month')) return Promise.resolve(payload)
    if (path === '/market-mainlines/rebuild/status') return Promise.resolve(status)
    if (path === '/market-mainlines/rebuild') return Promise.resolve({ ...status, status: 'running' })
    return Promise.reject(new Error('unexpected request'))
  })
}

describe('MainlinesPage', () => {
  beforeEach(() => {
    mockedFetchAPI.mockReset()
  })

  afterEach(() => {
    cleanup()
  })

  it('渲染月份、主线与无主线/待更新状态', async () => {
    mockMonth(makePayload())
    const user = userEvent.setup()

    render(<MainlinesPage />)

    expect(await screen.findByText('主线日历')).toBeTruthy()
    expect(await screen.findByText('减速器')).toBeTruthy()
    expect(screen.getByText('无主线')).toBeTruthy()
    expect(screen.getByText('待更新')).toBeTruthy()
    expect(screen.getByText('3 个交易日 · 1 天有主线')).toBeTruthy()
    expect((screen.getByRole('button', { name: '下个月' }) as HTMLButtonElement).disabled).toBe(true)

    await user.click(screen.getByRole('button', { name: /减速器/ }))

    expect(await screen.findByText('当日主线')).toBeTruthy()
    expect(screen.getByText('候选板块（综合分前 5）')).toBeTruthy()
    expect(screen.getAllByText('98.20').length).toBeGreaterThan(0)

    await user.click(screen.getByRole('button', { name: '关闭' }))
    await waitFor(() => {
      expect(screen.queryByText('当日主线')).toBeNull()
    })
  })

  it('无主线日点击回看显示候选板块与阈值提示', async () => {
    mockMonth(makePayload())
    const user = userEvent.setup()

    render(<MainlinesPage />)

    await screen.findByText('无主线')
    await user.click(screen.getByRole('button', { name: /回看/ }))

    expect(await screen.findByText('当日没有板块达到主线门槛')).toBeTruthy()
    expect(screen.getByText('阿里概念')).toBeTruthy()
  })

  it('切换上个月时按月份参数重新请求', async () => {
    mockMonth(makePayload())
    const user = userEvent.setup()

    render(<MainlinesPage />)

    await screen.findByText('减速器')
    await user.click(screen.getByRole('button', { name: '上个月' }))

    await waitFor(() => {
      expect(mockedFetchAPI).toHaveBeenCalledWith(
        `/market-mainlines/month?month=${previousMonth(currentMonth)}`,
        expect.objectContaining({ signal: expect.any(AbortSignal) }),
      )
    })
  })

  it('空库时自动触发近 6 个月回填并展示进度', async () => {
    const running: MainlineRebuildStatus = {
      ...idleStatus,
      id: 'job1',
      status: 'running',
      total: 0,
      message: '正在获取东财概念板块列表',
    }
    mockMonth(makePayload({ needs_backfill: true }), idleStatus)
    mockedFetchAPI.mockImplementation((path: string) => {
      if (path.startsWith('/market-mainlines/month')) return Promise.resolve(makePayload({ needs_backfill: true }))
      if (path === '/market-mainlines/rebuild/status') return Promise.resolve(idleStatus)
      if (path === '/market-mainlines/rebuild') return Promise.resolve(running)
      return Promise.reject(new Error('unexpected request'))
    })

    render(<MainlinesPage />)

    await waitFor(() => {
      expect(mockedFetchAPI).toHaveBeenCalledWith(
        '/market-mainlines/rebuild',
        expect.objectContaining({ method: 'POST', body: JSON.stringify({ months: 6 }) }),
      )
    })
    expect(await screen.findByText('正在获取东财概念板块列表…')).toBeTruthy()
  })
})
