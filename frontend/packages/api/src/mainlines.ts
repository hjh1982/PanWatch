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
  days: MainlineDay[]
}

export const mainlinesApi = {
  month: (month: string, signal?: AbortSignal) =>
    fetchAPI<MainlineMonthPayload>(`/market-mainlines/month?month=${encodeURIComponent(month)}`, { signal }),
}
