import { fetchAPI } from './client'

export interface MainlineItem {
  rank?: number
  code: string
  name: string
  score: number
  ret1: number
  ret3: number
  ret5: number
  amount_ratio: number
  turnover: number
  rank_pct: number
  close: number
  amount: number
}

export interface MainlineDay {
  date: string
  weekday: number
  covered: boolean
  has_mainline: boolean
  items: MainlineItem[]
  candidates: MainlineItem[]
}

export interface MainlineMonthPayload {
  month: string
  trading_days: number
  covered_days: number
  mainline_days: number
  needs_backfill: boolean
  days: MainlineDay[]
}

export interface MainlineRebuildStatus {
  id: string | null
  status: 'idle' | 'running' | 'done' | 'failed'
  progress: number
  total: number
  boards_ok: number
  errors: number
  days_written: number
  message: string
  error: string
  started_at: string | null
  finished_at: string | null
  range: { start: string | null; end: string | null }
}

export const mainlinesApi = {
  month: (month: string, signal?: AbortSignal) =>
    fetchAPI<MainlineMonthPayload>(`/market-mainlines/month?month=${encodeURIComponent(month)}`, { signal }),
  rebuild: (months = 6) =>
    fetchAPI<MainlineRebuildStatus>('/market-mainlines/rebuild', {
      method: 'POST',
      body: JSON.stringify({ months }),
    }),
  rebuildStatus: (signal?: AbortSignal) =>
    fetchAPI<MainlineRebuildStatus>('/market-mainlines/rebuild/status', { signal }),
}
