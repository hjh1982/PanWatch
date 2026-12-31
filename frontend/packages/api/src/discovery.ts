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

export interface IndustryBubbleLeader {
  symbol: string | null
  name: string | null
  change_pct: number | null
}

export interface IndustryBubbleItem {
  name: string
  total_market_value: number | null
  change_pct: number | null
  amount: number | null
  count: number
  up: number
  down: number
  flat: number
  leaders: IndustryBubbleLeader[]
  laggards: IndustryBubbleLeader[]
}

export interface BubbleStats {
  total: number
  up: number
  flat: number
  down: number
  amount: number | null
  market_value: number | null
  amount_change: number | null
  as_of: number | null
}

export interface IndustryBubbleSnapshot {
  industries: IndustryBubbleItem[]
  stats: BubbleStats
}

export interface MarketMapItem {
  symbol: string
  market: string
  name: string
  price: number | null
  change_pct: number | null
  total_market_value: number | null
  industry: string | null
  change_amount: number | null
  amount: number | null
}

export interface MarketMapSnapshot {
  items: MarketMapItem[]
  stats: BubbleStats
}

export interface MarketBreadthBucket {
  /** 涨跌幅百分点：-11 跌停、-10..-1 跌幅档、0 平盘、1..10 涨幅档、11 涨停 */
  pct: number
  count: number
}

export interface MarketBreadthPoint {
  /** 采样时刻 HH:MM（北京时间） */
  t: string
  up: number
  down: number
  flat: number
  limit_up: number
  limit_down: number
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
  /** 单档最大成交家数 */
  max_count: number
  buckets: MarketBreadthBucket[]
  /** 当日盘中每分钟采样序列（本地累积，东财无历史） */
  series?: MarketBreadthPoint[]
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

  industryBubbles: (params?: { market?: 'CN' }) =>
    fetchAPI<IndustryBubbleSnapshot>(
      withQuery('/discovery/industry-bubbles', { market: params?.market })
    ),

  marketMap: (params?: { market?: 'CN'; limit?: number }) =>
    fetchAPI<MarketMapSnapshot>(
      withQuery('/discovery/market-map', { market: params?.market, limit: params?.limit })
    ),

  sectorStocks: (industry: string, params?: { market?: 'CN' }) =>
    fetchAPI<{ items: MarketMapItem[]; count: number }>(
      withQuery('/discovery/market-map/sector', {
        industry,
        market: params?.market,
      })
    ),
}

