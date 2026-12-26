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

export type AnomalyBoardDirection = 'all' | 'up' | 'down'

export interface AnomalyBoardStock {
  symbol: string
  market: string
  name: string
  price: number | null
  change_pct: number | null
  change_amount?: number | null
  amount?: number | null
  turnover_rate?: number | null
  total_market_value: number | null
  float_market_value?: number | null
  main_inflow?: number | null
}

/** 异动分四个分项（归一后按权重加权，合计 0-1）。 */
export interface AnomalyBoardScoreParts {
  pct: number
  speed: number
  main: number
  breadth: number
}

export interface AnomalyBoardGroup {
  code: string
  name: string
  change_pct: number | null
  speed?: number | null
  amount: number | null
  float_market_value?: number | null
  total_market_value?: number | null
  main_inflow?: number | null
  /** 主力净占比（%）：主力净流入 / 成交额 */
  main_ratio?: number | null
  up: number
  down: number
  lead_stock?: string | null
  lead_pct?: number | null
  score: number
  parts?: AnomalyBoardScoreParts | null
  stock_total: number
  stocks: AnomalyBoardStock[]
}

export interface AnomalyBoardStats {
  direction: AnomalyBoardDirection
  limit: number
  as_of: number | null
  min_amount: number
  stocks_per_board: number
  total_boards: number
  theme_boards: number
  eligible: number
  matched: number
  selected: number
  up_boards: number
  down_boards: number
}

export interface AnomalyBoardSnapshot {
  groups: AnomalyBoardGroup[]
  stats: AnomalyBoardStats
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
  anomalyBoards: (params?: { direction?: AnomalyBoardDirection; limit?: number }) =>
    fetchAPI<AnomalyBoardSnapshot>(
      withQuery('/discovery/anomaly-boards', {
        direction: params?.direction,
        limit: params?.limit,
      })
    ),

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

