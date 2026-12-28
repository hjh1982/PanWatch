import { fetchAPI } from './client'

type QueryValue = string | number | boolean | null | undefined

function withQuery(path: string, params: Record<string, QueryValue>): string {
  const q = new URLSearchParams()
  Object.entries(params || {}).forEach(([k, v]) => {
    if (v === undefined || v === null) return
    const sv = String(v).trim()
    if (!sv) return
    q.set(k, sv)
  })
  const s = q.toString()
  return s ? `${path}?${s}` : path
}

export interface HotStockItem {
  symbol: string
  market: string
  name: string
  price: number | null
  change_pct: number | null
  turnover: number | null
  volume?: number | null
}

export interface HotBoardItem {
  code: string
  name: string
  change_pct: number | null
  turnover: number | null
}

export interface MarketBreadthBucket {
  /** 涨跌幅百分点：-11 跌停、-10..-1 跌幅档、0 平盘、1..10 涨幅档、11 涨停 */
  pct: number
  count: number
}

export interface MarketBreadthSnapshot {
  /** 数据所属交易日（东财 qdate），如 2026-12-28 */
  as_of: string
  updated_at: number
  total: number
  up: number
  down: number
  flat: number
  limit_up: number
  limit_down: number
  /** 单档最大成交家数，用于柱状图归一 */
  max_count: number
  buckets: MarketBreadthBucket[]
}

export interface EtfIndexRankItem {
  index: string
  change_pct: number
  etf_count: number
  url: string
}

export interface EtfIndexRankSnapshot {
  gainers: EtfIndexRankItem[]
  losers: EtfIndexRankItem[]
  index_count: number
  etf_count: number
}

export interface EtfIndexFund {
  code: string
  name: string
  change_pct: number | null
}

export interface EtfIndexEtfsSnapshot {
  index: string
  items: EtfIndexFund[]
  count: number
}

export const discoveryApi = {
  marketBreadth: () => fetchAPI<MarketBreadthSnapshot>('/discovery/market-breadth'),

  etfIndexRank: (params?: { limit?: number }) =>
    fetchAPI<EtfIndexRankSnapshot>(
      withQuery('/discovery/etf-index-rank', {
        limit: params?.limit,
      })
    ),

  etfIndexEtfs: (params: { index: string }) =>
    fetchAPI<EtfIndexEtfsSnapshot>(
      withQuery('/discovery/etf-index-rank/etfs', { index: params.index })
    ),

  listHotStocks: (params?: {
    market?: 'CN' | 'HK' | 'US'
    mode?: 'turnover' | 'gainers' | 'for_you'
    limit?: number
  }) =>
    fetchAPI<HotStockItem[]>(
      withQuery('/discovery/stocks', {
        market: params?.market,
        mode: params?.mode,
        limit: params?.limit,
      })
    ),

  listHotBoards: (params?: {
    market?: 'CN' | 'HK' | 'US'
    mode?: 'gainers' | 'turnover' | 'hot'
    limit?: number
  }) =>
    fetchAPI<HotBoardItem[]>(
      withQuery('/discovery/boards', {
        market: params?.market,
        mode: params?.mode,
        limit: params?.limit,
      })
    ),

  listBoardStocks: (
    boardCode: string,
    params?: {
      mode?: 'gainers' | 'turnover' | 'hot'
      limit?: number
    }
  ) =>
    fetchAPI<HotStockItem[]>(
      withQuery(`/discovery/boards/${encodeURIComponent(boardCode)}/stocks`, {
        mode: params?.mode,
        limit: params?.limit,
      })
    ),
}

