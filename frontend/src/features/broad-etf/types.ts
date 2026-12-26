import type {
  FlowAttributionItem,
  FlowCluster,
  FlowIndex,
  FlowPayload,
  FlowSeriesPoint,
  FlowSummary,
} from '@/components/IntradayFlowMonitor'

export interface BroadMeta {
  group_id: string
  date: string
  dates: string[]
  market_status: string
  is_live: boolean
  updated_at: string
  categories: Array<{ id: string; label: string }>
  method_versions: Record<string, string>
}

export interface BroadIntradayPayload extends Omit<FlowPayload, 'group'> {
  group: string
}

export interface BroadLiveFund {
  code: string
  name: string
  category: string
  category_label: string
  is_core?: boolean
  price: number | null
  change_pct: number | null
  high: number | null
  low: number | null
  volume_ratio: number | null
  turnover_yi: number | null
  turnover_rate: number | null
  iopv: number | null
  premium_pct: number | null
  quote_time: string | null
  anomaly: string | null
  reasons: string[]
  shares_yi: number | null
  shares_delta_yi: number | null
  nav: number | null
  scale_yi: number | null
  shares_date: string | null
}

export interface BroadAlertRow {
  id: number
  alert_date: string
  triggered_at: string
  code: string
  name: string
  kind: string
  message: string
  notified: boolean
  notify_error: string
}

export interface BroadLivePayload {
  updated_at?: string
  as_of: string
  market_status: string
  is_trading_day: boolean
  funds: BroadLiveFund[]
  anomaly_count?: number
  alerts: BroadAlertRow[]
  config?: BroadConfig
}

export interface BroadConfig {
  enabled: boolean
  intraday_alerts: boolean
  post_close_alerts: boolean
  volume_ratio_threshold: number
  premium_threshold_pct: number
  min_turnover_yi: number
  daily_net_buy_threshold_yi: number
  cooldown_minutes: number
}

export interface BroadScopeFund {
  code: string
  name: string
  category: string
  category_label: string
  is_core: boolean
  latest: number | null
  latest_date: string | null
  delta: number | null
  delta_pct: number | null
  nav: number | null
  scale_yi: number | null
  net_buy_yi: number | null
  net_buy_5d_yi: number | null
  net_buy_20d_yi: number | null
  values: Array<number | null>
}

export interface BroadMetric {
  id: string
  label: string
  unit: string
  latest: number | null
  latest_date: string | null
  delta: number | null
  delta_pct: number | null
}

export interface BroadScope {
  fund_count: number
  valid_fund_count: number
  missing_codes: string[]
  as_of: string | null
  dates: string[]
  metrics: BroadMetric[]
  series: Record<string, Array<number | null>>
  funds: BroadScopeFund[]
  categories: Array<{ id: string; label: string }>
  coverage: {
    trading_days: number
    target: number
    complete: boolean
  }
}

export interface BroadSource {
  name: string
  url: string
  cadence: string
}

export interface BroadPostClose {
  as_of: string | null
  dates: string[]
  sources: BroadSource[]
  scopes: {
    all: BroadScope
    core: BroadScope
  }
}

export interface BroadShareSync {
  running: boolean
  state: string
  started_at?: string | null
  finished_at?: string | null
  error?: string
}

export interface BroadCoverage {
  complete: boolean
  missing_indices: Array<{ code: string; name: string }>
  missing_funds: string[]
  share_sync: BroadShareSync
  errors?: string[]
}

export interface BroadDashboard {
  group: string
  meta?: BroadMeta
  intraday?: BroadIntradayPayload
  live?: BroadLivePayload
  post_close?: BroadPostClose
  config?: BroadConfig
  coverage?: BroadCoverage
}

export type LiveFilter = 'all' | 'core' | 'anomaly'

export type BroadScopeKey = 'all' | 'core'

export type {
  FlowAttributionItem,
  FlowCluster,
  FlowIndex,
  FlowPayload,
  FlowSeriesPoint,
  FlowSummary,
}
