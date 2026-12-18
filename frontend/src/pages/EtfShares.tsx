import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react'
import { useTranslation } from 'react-i18next'
import { Check, Database, LineChart, Loader2, Pencil, Plus, RefreshCw, Search, Trash2, X } from 'lucide-react'
import { fetchAPI } from '@panwatch/api/client'
import { Badge } from '@panwatch/base-ui/components/ui/badge'
import { Button } from '@panwatch/base-ui/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@panwatch/base-ui/components/ui/dialog'
import { Input } from '@panwatch/base-ui/components/ui/input'
import { Label } from '@panwatch/base-ui/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@panwatch/base-ui/components/ui/select'
import { useToast } from '@panwatch/base-ui/components/ui/toast'
import { Switch } from '@panwatch/base-ui/components/ui/switch'
import { marketColorWithAlpha, marketSignTextClass } from '@/lib/market-colors'

interface FundMeta {
  code: string
  name: string
}

const CATEGORY_ORDER = [
  'market',
  'broad',
  'coal',
  'aluminum',
  'power',
  'hog',
  'other',
] as const
type GroupCategory = (typeof CATEGORY_ORDER)[number]

interface GroupMeta {
  id: string
  label: string
  category: GroupCategory
  available: boolean
  accent: string
  funds: FundMeta[]
}

interface Catalog {
  default_group: string
  default_days: number
  allowed_days: number[]
  groups: GroupMeta[]
}

interface Coverage {
  trading_days: number
  target: number
  complete: boolean
}

interface FundSeries extends FundMeta {
  latest: number | null
  latest_date: string | null
  delta: number | null
  delta_pct: number | null
  values: Array<number | null>
}

interface ShareCurvePayload {
  group: string
  group_label: string
  as_of: string | null
  dates: string[]
  funds: FundSeries[]
  coverage: Coverage
}

interface MarginMetric {
  id: string
  label?: string
  unit?: string
  axis?: 'left' | 'right'
  latest: number | null
  latest_date: string | null
  prior?: number | null
  delta: number | null
  delta_pct: number | null
  year_ago?: number | null
  yoy?: number | null
  yoy_pct?: number | null
  yoy_date?: string | null
  percentile?: number | null
}

interface DrawdownState {
  date: string
  value: number
  high_value: number
  high_date: string
  drawdown_pct: number
  velocity_slow: number | null
  velocity_fast: number | null
  days_since_high: number
  max_drawdown_pct: number
  max_drawdown_date: string
  rebound_needed_pct: number | null
  state: string
}

interface MarginDrawdown {
  metric: string
  window: number
  slow_days: number
  fast_days: number
  warmup_days: number
  history_days: number
  dates: string[]
  drawdown_pct: Array<number | null>
  velocity_slow: Array<number | null>
  velocity_fast: Array<number | null>
  latest: DrawdownState | null
}

interface CoalStorage {
  database: string
  table: string
  seed: string
}

interface MetricSource {
  id: string
  name: string
  url: string
  cadence: string
  start: string | null
  latest: string | null
}

interface MetricsPayload {
  group: string
  group_label: string
  scope: string
  as_of: string | null
  dates: string[]
  metrics: MarginMetric[]
  series: Record<string, Array<number | null>>
  drawdown?: MarginDrawdown
  overlay?: {
    dates: string[]
    values: Array<number | null>
  }
  quarterly?: {
    dates: string[]
    sow: Array<number | null>
    hog_stock: Array<number | null>
  }
  daily?: {
    dates: string[]
    ratio: Array<number | null>
    hog_price: Array<number | null>
    corn: Array<number | null>
  }
  policy?: {
    normal: number
    green_low: number
    green_high: number
  }
  coverage: Coverage
  storage?: CoalStorage
  source?: {
    name: string
    url: string
    cadence: string
  }
  sources?: MetricSource[]
}

interface NationalTeamFund {
  code: string
  name: string
  category: string
  category_label: string
  latest: number | null
  latest_date: string | null
  delta: number | null
  delta_pct: number | null
  nav: number | null
  scale_yi: number | null
  net_buy_yi: number | null
  net_buy_5d_yi: number | null
  net_buy_20d_yi: number | null
}

interface NationalTeamPayload extends MetricsPayload {
  funds: NationalTeamFund[]
  categories: Array<{ id: string; label: string }>
}

interface NationalTeamLiveFund {
  code: string
  name: string
  category: string
  category_label: string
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

interface NationalTeamAlertRow {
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

interface NationalTeamConfig {
  enabled: boolean
  intraday_alerts: boolean
  post_close_alerts: boolean
  volume_ratio_threshold: number
  premium_threshold_pct: number
  min_turnover_yi: number
  daily_net_buy_threshold_yi: number
  cooldown_minutes: number
}

interface NationalTeamLivePayload {
  as_of: string
  market_status: string
  is_trading_day: boolean
  funds: NationalTeamLiveFund[]
  alerts: NationalTeamAlertRow[]
  config: NationalTeamConfig
}

interface MemoryIndexSeries {
  dates: string[]
  values: number[]
  latest: number | null
  latest_date: string | null
  delta_pct: number | null
}

interface MemoryTableRow {
  name: string
  price: number
  change: number | null
  change_pct: number | null
  prev: number | null
  high: number | null
  low: number | null
}

interface MemoryTable {
  id: string
  as_of: string | null
  rows: MemoryTableRow[]
}

interface MemoryItemSeries {
  id: string
  name: string
  cadence: string
  unit: string
  dates: string[]
  values: number[]
  latest: number
  latest_date: string
  delta_pct: number | null
}

interface TrendForceRow {
  name: string
  avg: number
  change_pct: number | null
  high: number | null
  low: number | null
}

interface TrendForceTable {
  id: string
  rows: TrendForceRow[]
}

interface MemoryAuxStock {
  symbol: string
  latest_date: string
  change_20d_pct: number
}

interface MemorySource {
  id: string
  name: string
  url: string
  cadence: string
  latest: string | null
  status: string
}

interface MemoryGpuOverseasRow {
  model: string
  price: number
  currency: string
  vram?: string | null
  change_7d_pct: number | null
  change_30d_pct: number | null
}

interface MemoryGpuDomesticRow {
  id: string
  model: string
  spec: string
  gpu_count: number
  cpu_mem: string
  on_demand: number
  daily: number | null
  monthly: number | null
  preemptible: number | null
  preemptible_discount_pct: number | null
  change_7d_pct: number | null
  change_30d_pct: number | null
}

interface MemorySubscore {
  id: string
  weight: number
  score: number | null
  available: boolean
  value?: number | null
  window_days?: number | null
  sample_count?: number
  domestic_cny?: number | null
  domestic_usd?: number | null
  overseas_usd?: number | null
  fx_rate?: number | null
  model?: string
  rows?: Array<{
    symbol: string
    name: string
    change_20d_pct: number | null
    relative_20d_pct: number | null
  }>
  index?: { symbol: string; change_20d_pct: number | null } | null
  lookback_days?: number
  reason?: string
}

interface MemoryTightness {
  score: number | null
  level: string
  confidence: number
  available_weight: number
  total_weight: number
  subscores: MemorySubscore[]
  history: { dates: string[]; values: Array<number | null> }
}

interface MemoryComputePayload {
  group: string
  group_label: string
  scope: string
  as_of: string | null
  dates: string[]
  coverage: Coverage
  memory: {
    indices: { dram?: MemoryIndexSeries; nand?: MemoryIndexSeries }
    tables: MemoryTable[]
    items: MemoryItemSeries[]
    cross_check: {
      tables: TrendForceTable[]
      aux_stock: MemoryAuxStock | null
    }
  }
  gpu: {
    overseas: {
      runpod: MemoryGpuOverseasRow[]
      lambda: MemoryGpuOverseasRow[]
    }
    domestic: MemoryGpuDomesticRow[]
  }
  tightness: MemoryTightness
  sources: MemorySource[]
}

type CurveResponse =
  | ShareCurvePayload
  | MetricsPayload
  | WatchPayload
  | NationalTeamPayload
  | MemoryComputePayload

interface WatchRow {
  id: number
  symbol: string
  name: string
  market: string
  price: number | null
  dividend_per_share_ttm: number | null
  dividend_yield: number | null
  payout_ratio: number | null
  payout_year: number | null
  committed_payout_ratio: number | null
  committed_expiry_year: number | null
}

interface WatchPayload {
  group: string
  group_label: string
  scope: string
  as_of: string | null
  rows: WatchRow[]
  sources?: MetricSource[]
  coverage: Coverage
}

interface CompareItem {
  code: string
  label: string
  start_date: string | null
  latest_date: string
  latest: number
  points: number
}

interface ComparePayload {
  group: string
  group_label: string
  scope: string
  range: 'ytd' | '1y' | '3y'
  range_label: string
  metric: { id: string; label: string }
  as_of: string | null
  dates: string[]
  symbols: string[]
  missing: string[]
  items: CompareItem[]
  series: Record<string, Array<number | null>>
  coverage: Coverage
  sources: Array<{ id: string; name: string; url?: string; cadence?: string }>
}

interface CoalPoint {
  date: string
  price: number
}

function isMetricsPayload(
  payload: CurveResponse | null | undefined,
): payload is MetricsPayload {
  return Boolean(payload && 'metrics' in payload && 'series' in payload && !('funds' in payload))
}

function isNationalTeamPayload(
  payload: CurveResponse | null | undefined,
): payload is NationalTeamPayload {
  return Boolean(payload && 'funds' in payload && 'metrics' in payload && 'series' in payload)
}

function isWatchPayload(
  payload: CurveResponse | null | undefined,
): payload is WatchPayload {
  return Boolean(payload && 'rows' in payload)
}

function isMemoryComputePayload(
  payload: CurveResponse | null | undefined,
): payload is MemoryComputePayload {
  return Boolean(
    payload && 'memory' in payload && 'gpu' in payload && 'tightness' in payload,
  )
}

const etfSharesApi = {
  catalog: () => fetchAPI<Catalog>('/etf-shares/catalog'),
  curve: (group: string, days: number, full = false) =>
    fetchAPI<CurveResponse>(
      `/etf-shares/curve?group=${encodeURIComponent(group)}&days=${days}${full ? '&full=1' : ''}`,
      { timeoutMs: 90_000 },
    ),
  refresh: (group: string, days: number, full = false) =>
    fetchAPI<CurveResponse>(
      `/etf-shares/refresh?group=${encodeURIComponent(group)}&days=${days}${full ? '&full=1' : ''}`,
      { method: 'POST', timeoutMs: 120_000 },
    ),
  usCompare: (symbols: string[], range: string, force = false) =>
    fetchAPI<ComparePayload>(
      `/etf-shares/us-compare?symbols=${encodeURIComponent(symbols.join(','))}&range=${range}${force ? '&refresh=1' : ''}`,
      { timeoutMs: 90_000 },
    ),
  createCoalPoint: (point: CoalPoint) =>
    fetchAPI<CoalPoint>('/etf-shares/coal/points', {
      method: 'POST',
      body: JSON.stringify(point),
    }),
  updateCoalPoint: (originalDay: string, point: CoalPoint) =>
    fetchAPI<CoalPoint>(
      `/etf-shares/coal/points/${encodeURIComponent(originalDay)}`,
      { method: 'PUT', body: JSON.stringify(point) },
    ),
  addDividendWatch: (symbol: string, name: string) =>
    fetchAPI<{ id: number }>('/etf-shares/dividend-watch/items', {
      method: 'POST',
      body: JSON.stringify({ symbol, name, market: 'CN' }),
    }),
  updateDividendWatch: (id: number, committed: number | null, expiryYear: number | null) =>
    fetchAPI<{ id: number }>(`/etf-shares/dividend-watch/items/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({
        committed_payout_ratio: committed,
        committed_expiry_year: expiryYear,
      }),
    }),
  removeDividendWatch: (id: number) =>
    fetchAPI<{ ok: boolean }>(`/etf-shares/dividend-watch/items/${id}`, {
      method: 'DELETE',
    }),
  nationalTeamLive: () =>
    fetchAPI<NationalTeamLivePayload>('/etf-shares/national-team/live', {
      timeoutMs: 30_000,
    }),
  nationalTeamConfig: (config: NationalTeamConfig) =>
    fetchAPI<NationalTeamConfig>('/etf-shares/national-team/config', {
      method: 'PUT',
      body: JSON.stringify(config),
    }),
  nationalTeamTestNotify: () =>
    fetchAPI<{ success: boolean; error?: string; channels?: number }>(
      '/etf-shares/national-team/test-notify',
      { method: 'POST', timeoutMs: 30_000 },
    ),
}

function localDateString(): string {
  const now = new Date()
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 10)
}

const SERIES_COLORS = ['#e5484d', '#3b82f6', '#f59e0b', '#0ea5a4', '#a855f7']
const DEFAULT_FOCUS_GROUPS = new Set([
  'hs300',
  'sz50',
  'zz500',
  'cyb50',
  'kc50',
  'dividend',
  'nonferrous',
])
const MARGIN_METRIC_COLORS: Record<string, string> = {
  rz_balance: '#2563eb',
  rz_buy: '#0ea5e9',
  rz_repay: '#f59e0b',
  rq_volume: '#ef4444',
  rq_balance: '#f43f5e',
  total_balance: '#8b5cf6',
}
const MARGIN_METRIC_KEYS = {
  rz_balance: 'etfShares.margin.metrics.rz_balance',
  rz_buy: 'etfShares.margin.metrics.rz_buy',
  rz_repay: 'etfShares.margin.metrics.rz_repay',
  rq_volume: 'etfShares.margin.metrics.rq_volume',
  rq_balance: 'etfShares.margin.metrics.rq_balance',
  total_balance: 'etfShares.margin.metrics.total_balance',
} as const
const COAL_METRIC_COLORS: Record<string, string> = {
  cci_5500: '#059669',
}
const COAL_METRIC_KEYS = {
  cci_5500: 'etfShares.coal.metrics.cci_5500',
} as const
const COAL_MONTHLY_METRIC_COLORS: Record<string, string> = {
  coal_output: '#c2410c',
  coal_profit_per_ton: '#0ea5e9',
  coal_profit: '#f59e0b',
}
const COAL_MONTHLY_METRIC_KEYS = {
  coal_output: 'etfShares.coalMonthly.metrics.coal_output',
  coal_profit_per_ton: 'etfShares.coalMonthly.metrics.coal_profit_per_ton',
  coal_profit: 'etfShares.coalMonthly.metrics.coal_profit',
} as const
const COAL_POWER_METRIC_COLORS: Record<string, string> = {
  coal_profit: '#c2410c',
  power_profit: '#0ea5e9',
  industry_profit_total: '#7c3aed',
}
const COAL_POWER_METRIC_KEYS = {
  coal_profit: 'etfShares.coalPowerProfit.metrics.coal_profit',
  power_profit: 'etfShares.coalPowerProfit.metrics.power_profit',
  industry_profit_total: 'etfShares.coalPowerProfit.metrics.industry_profit_total',
} as const
const ALUMINUM_METRIC_COLORS: Record<string, string> = {
  a00_avg: '#e5484d',
  alumina_avg: '#0ea5e9',
  spread: '#f97316',
}
const ALUMINUM_METRIC_KEYS = {
  a00_avg: 'etfShares.aluminum.metrics.a00_avg',
  alumina_avg: 'etfShares.aluminum.metrics.alumina_avg',
  spread: 'etfShares.aluminum.metrics.spread',
} as const
const ALUMINUM_A00_COLORS = {
  avg: '#e5484d',
}
const ALUMINUM_INVENTORY_METRIC_COLORS: Record<string, string> = {
  social: '#0ea5e9',
  factory: '#f59e0b',
  total: '#059669',
}
const ALUMINUM_INVENTORY_METRIC_KEYS = {
  social: 'etfShares.aluminumInventory.metrics.social',
  factory: 'etfShares.aluminumInventory.metrics.factory',
  total: 'etfShares.aluminumInventory.metrics.total',
} as const
const THREE_GORGES_METRIC_COLORS: Record<string, string> = {
  level: '#0284c7',
  inflow: '#f59e0b',
  outflow: '#6366f1',
}
const THREE_GORGES_METRIC_KEYS = {
  level: 'etfShares.threeGorges.metrics.level',
  inflow: 'etfShares.threeGorges.metrics.inflow',
  outflow: 'etfShares.threeGorges.metrics.outflow',
} as const
const THREE_GORGES_METRIC_UNITS = {
  level: 'etfShares.threeGorges.units.level',
  inflow: 'etfShares.threeGorges.units.flow',
  outflow: 'etfShares.threeGorges.units.flow',
} as const
const GLOBAL_COAL_METRIC_COLORS: Record<string, string> = {
  newcastle: '#1d4ed8',
  rotterdam: '#0ea5e9',
  coking_coal: '#f97316',
}
const GLOBAL_COAL_METRIC_KEYS = {
  newcastle: 'etfShares.globalCoal.metrics.newcastle',
  rotterdam: 'etfShares.globalCoal.metrics.rotterdam',
  coking_coal: 'etfShares.globalCoal.metrics.coking_coal',
} as const
const COAL_PCI_METRIC_COLORS: Record<string, string> = {
  jincheng: '#b91c1c',
  changzhi: '#2563eb',
}
const COAL_PCI_METRIC_KEYS = {
  jincheng: 'etfShares.coalPci.metrics.jincheng',
  changzhi: 'etfShares.coalPci.metrics.changzhi',
} as const
const AUTO_SALES_METRIC_COLORS: Record<string, string> = {
  production: '#0ea5e9',
  wholesale: '#f97316',
  retail: '#8b5cf6',
  export: '#10b981',
}
const AUTO_SALES_METRIC_KEYS = {
  production: 'etfShares.autoSales.metrics.production',
  wholesale: 'etfShares.autoSales.metrics.wholesale',
  retail: 'etfShares.autoSales.metrics.retail',
  export: 'etfShares.autoSales.metrics.export',
} as const
const US_M2_GOLD_METRIC_COLORS: Record<string, string> = {
  m2: '#1d4ed8',
  gold: '#d97706',
}
const US_M2_GOLD_METRIC_KEYS = {
  m2: 'etfShares.usM2Gold.metrics.m2',
  gold: 'etfShares.usM2Gold.metrics.gold',
} as const
const GOLD_RESERVES_COLOR = '#eab308'
const GOLD_RESERVES_CHANGE_COLOR = '#b45309'
const SCFI_COLOR = '#14b8a6'
const SCFI_CHANGE_COLOR = '#0f766e'
const HOG_SOW_COLOR = '#dc2626'
const HOG_PRICE_COLOR = '#f97316'
const HOG_PIGLET_COLOR = '#0ea5e9'
const HOG_BBOAR_COLOR = '#7c3aed'
const HOG_RATIO_COLOR = '#0f766e'
const HOG_SLAUGHTER_COLOR = '#64748b'
const HOG_POLICY_COLOR = '#16a34a'
const DIVIDEND_YIELD_COLORS: Record<string, string> = {
  all: '#dc2626',
  large: '#2563eb',
  mid: '#f59e0b',
  small: '#8b5cf6',
  bond10y: '#64748b',
  spread: '#059669',
}
const DIVIDEND_YIELD_SERIES = ['all', 'large', 'mid', 'small'] as const
const SECTOR_DIVIDEND_DEFAULT_COUNT = 6
const SECTOR_DIVIDEND_COLOR_FALLBACK = '#64748b'
const DIVIDEND_YIELD_METRIC_KEYS = {
  all: 'etfShares.dividendYield.metrics.all',
  large: 'etfShares.dividendYield.metrics.large',
  mid: 'etfShares.dividendYield.metrics.mid',
  small: 'etfShares.dividendYield.metrics.small',
  bond10y: 'etfShares.dividendYield.metrics.bond10y',
  spread: 'etfShares.dividendYield.metrics.spread',
} as const
const HYDROPOWER_ACCENT = '#0ea5e9'
const HYDROPOWER_UDONGDE_COLOR = '#0284c7'
const HYDROPOWER_THREE_GORGES_COLOR = '#7c3aed'
const HYDROPOWER_STATIONS = [
  { key: 'udongde', color: '#0ea5e9', labelKey: 'etfShares.hydropower.metrics.udongde' },
  { key: 'baihetan', color: '#f97316', labelKey: 'etfShares.hydropower.metrics.baihetan' },
  { key: 'xiluodu', color: '#8b5cf6', labelKey: 'etfShares.hydropower.metrics.xiluodu' },
  { key: 'xiangjiaba', color: '#10b981', labelKey: 'etfShares.hydropower.metrics.xiangjiaba' },
  { key: 'three_gorges', color: '#eab308', labelKey: 'etfShares.hydropower.metrics.three_gorges' },
  { key: 'gezhouba', color: '#ef4444', labelKey: 'etfShares.hydropower.metrics.gezhouba' },
] as const
const US_COMPARE_DEFAULT_SYMBOLS = ['SCHD', 'SP500', 'DGRO', 'QQQ', 'VYM', 'SMH']
const US_COMPARE_MAX = 8
const US_COMPARE_RANGES = ['ytd', '1y', '3y'] as const
const US_COMPARE_COLORS = [
  '#0284c7',
  '#e5484d',
  '#059669',
  '#a855f7',
  '#f59e0b',
  '#0ea5a4',
  '#6366f1',
  '#db2777',
]
const YEAR_COLORS = ['#94a3b8', '#8b5cf6', '#3b82f6', '#f59e0b', '#059669']
const GROUP_LABEL_KEYS = {
  hs300: 'etfShares.groups.hs300',
  sz50: 'etfShares.groups.sz50',
  zz500: 'etfShares.groups.zz500',
  cyb50: 'etfShares.groups.cyb50',
  kc50: 'etfShares.groups.kc50',
  dividend: 'etfShares.groups.dividend',
  nonferrous: 'etfShares.groups.nonferrous',
  margin: 'etfShares.groups.margin',
  nationalTeam: 'etfShares.groups.nationalTeam',
  coalPrice: 'etfShares.groups.coalPrice',
  coalLtc: 'etfShares.groups.coalLtc',
  coalMonthly: 'etfShares.groups.coalMonthly',
  coalPowerProfit: 'etfShares.groups.coalPowerProfit',
  globalCoal: 'etfShares.groups.globalCoal',
  coalPci: 'etfShares.groups.coalPci',
  autoSales: 'etfShares.groups.autoSales',
  usM2Gold: 'etfShares.groups.usM2Gold',
  dividendYield: 'etfShares.groups.dividendYield',
  sectorDividendYield: 'etfShares.groups.sectorDividendYield',
  dividendWatch: 'etfShares.groups.dividendWatch',
  usCompare: 'etfShares.groups.usCompare',
  aluminum: 'etfShares.groups.aluminum',
  aluminumInventory: 'etfShares.groups.aluminumInventory',
  goldReserves: 'etfShares.groups.goldReserves',
  scfi: 'etfShares.groups.scfi',
  hydropower: 'etfShares.groups.hydropower',
  threeGorges: 'etfShares.groups.threeGorges',
  hogCycle: 'etfShares.groups.hogCycle',
  memoryCompute: 'etfShares.groups.memoryCompute',
} as const
const CHART_WIDTH = 880
const CHART_HEIGHT = 300
const CHART_PADDING = { top: 24, right: 18, bottom: 30, left: 56 }
const DETAIL_WIDTH = 560
const DETAIL_HEIGHT = 230
const DETAIL_PADDING = { top: 18, right: 16, bottom: 28, left: 52 }
const POLL_INTERVAL_MS = 1200
const FULL_HISTORY_GROUP_IDS = new Set([
  'coalPrice',
  'coalLtc',
  'coalMonthly',
  'coalPowerProfit',
  'aluminumInventory',
])

interface ChartSeries {
  code: string
  name: string
  color: string
  values: Array<number | null>
  dashed?: boolean
  filled?: boolean
}

function seriesColor(index: number): string {
  if (!Number.isFinite(index) || index < 0) return SERIES_COLORS[0]
  return SERIES_COLORS[Math.trunc(index) % SERIES_COLORS.length]
}

function sectorSeriesColor(index: number): string {
  if (!Number.isFinite(index) || index < 0) return SECTOR_DIVIDEND_COLOR_FALLBACK
  return `hsl(${(Math.trunc(index) * 137.508) % 360} 68% 45%)`
}

function focusAfterLoad(group: string, funds: FundSeries[], current: string | null): string | null {
  if (current && funds.some((fund) => fund.code === current)) return current
  return DEFAULT_FOCUS_GROUPS.has(group) ? funds[0]?.code ?? null : null
}

function formatValue(value: number | null, digits = 2): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '--'
  return value.toFixed(digits)
}

function formatDelta(value: number | null, digits = 2): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '--'
  const magnitude = Math.abs(value).toFixed(digits)
  return `${value < 0 ? '-' : '+'}${magnitude}`
}

function formatPercent(value: number | null, digits = 2): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '--'
  const magnitude = Math.abs(value).toFixed(digits)
  return `${value < 0 ? '-' : '+'}${magnitude}%`
}

function niceStep(raw: number): number {
  if (!Number.isFinite(raw) || raw <= 0) return 1
  const exponent = Math.floor(Math.log10(raw))
  const fraction = raw / 10 ** exponent
  const nice = fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 2.5 ? 2.5 : fraction <= 5 ? 5 : 10
  return nice * 10 ** exponent
}

function buildScale(values: Array<number | null>, targetTicks = 5, zeroFloor = false) {
  const finite = values.filter(
    (value): value is number => typeof value === 'number' && Number.isFinite(value),
  )
  if (finite.length === 0) return null
  const rawMin = Math.min(...finite)
  const max = Math.max(...finite)
  const clampToZero = zeroFloor && rawMin >= 0
  const min = clampToZero ? 0 : rawMin
  const span = max - min
  const pad = span > 0 ? span * 0.08 : Math.max(Math.abs(max) * 0.05, 0.5)
  const step = niceStep((span + pad * 2) / Math.max(2, targetTicks - 1))
  const lower = clampToZero ? 0 : Math.floor((min - pad) / step) * step
  const upper = Math.ceil((max + pad) / step) * step
  const ticks: number[] = []
  for (let tick = lower; tick <= upper + step / 2; tick += step) {
    ticks.push(Number(tick.toFixed(6)))
  }
  return { min: lower, max: upper, step, ticks }
}

function pickYearTicks(
  dates: string[],
  maxTicks: number,
): Array<{ index: number; label: string }> {
  if (dates.length === 0) return []
  const years = [...new Set(dates.map((date) => date.slice(0, 4)))]
  const limit = Math.max(2, Math.trunc(maxTicks))
  const step = Math.max(1, Math.ceil(years.length / limit))
  const chosen = new Set(
    years.filter((_, position) => (years.length - 1 - position) % step === 0),
  )
  const ticks: Array<{ index: number; label: string }> = []
  dates.forEach((date, index) => {
    const year = date.slice(0, 4)
    if (chosen.has(year) && ticks.every((tick) => tick.label !== year)) {
      ticks.push({ index, label: year })
    }
  })
  return ticks
}

function pickTickIndexes(total: number, maxTicks: number): number[] {
  if (!Number.isFinite(total) || total <= 0) return []
  if (total === 1) return [0]
  const count = Math.max(2, Math.trunc(maxTicks))
  if (total <= count) return Array.from({ length: total }, (_, index) => index)
  const indexes = new Set<number>([0, total - 1])
  const inner = count - 1
  for (let index = 1; index < inner; index += 1) {
    indexes.add(Math.round((index * (total - 1)) / inner))
  }
  return [...indexes].sort((left, right) => left - right)
}

function buildSegments(values: Array<number | null>): Array<Array<{ index: number; value: number }>> {
  const segments: Array<Array<{ index: number; value: number }>> = []
  let current: Array<{ index: number; value: number }> = []
  values.forEach((value, index) => {
    if (typeof value === 'number' && Number.isFinite(value)) {
      current.push({ index, value })
    } else if (current.length > 0) {
      segments.push(current)
      current = []
    }
  })
  if (current.length > 0) segments.push(current)
  return segments
}

function tickLabel(value: number, step: number): string {
  return value.toFixed(step < 1 ? 1 : 0)
}

function buildZeroScale(values: Array<number | null>, targetTicks = 5) {
  const finite = values.filter(
    (value): value is number => typeof value === 'number' && Number.isFinite(value),
  )
  if (finite.length === 0) return null
  const min = Math.min(0, ...finite)
  const max = Math.max(0, ...finite)
  const span = max - min
  const step = niceStep(span > 0 ? span / Math.max(2, targetTicks - 1) : 1)
  const lower = Math.floor(min / step) * step
  const upper = Math.ceil(max / step) * step
  const ticks: number[] = []
  for (let tick = lower; tick <= upper + step / 2; tick += step) {
    ticks.push(Number(tick.toFixed(6)))
  }
  return { min: lower, max: upper, step, ticks }
}

function buildCeilZeroScale(values: Array<number | null>, targetTicks = 5) {
  const finite = values.filter(
    (value): value is number => typeof value === 'number' && Number.isFinite(value),
  )
  if (finite.length === 0) return null
  const min = Math.min(0, ...finite)
  const step = niceStep(min < 0 ? -min / Math.max(2, targetTicks - 1) : 1)
  const lower = Math.floor(min / step) * step
  const ticks: number[] = []
  for (let tick = lower; tick <= step / 2; tick += step) {
    ticks.push(Number(tick.toFixed(6)))
  }
  return { min: lower, max: 0, step, ticks }
}

function buildDeltas(values: Array<number | null>): Array<number | null> {
  let previous: number | null = null
  return values.map((value) => {
    if (typeof value !== 'number' || !Number.isFinite(value)) return null
    const delta = previous == null ? null : value - previous
    previous = value
    return delta
  })
}

function ShareChart({
  dates,
  series,
  emptyText,
  unitLabel,
  ariaLabel,
  labelByName = false,
  valueUnit = '',
  valueDigits = 2,
  sortTooltip = true,
  zeroBased = false,
  xTickFormat,
  yTickFormat,
  referenceLines = [],
}: {
  dates: string[]
  series: ChartSeries[]
  emptyText: string
  unitLabel: string
  ariaLabel: string
  labelByName?: boolean
  valueUnit?: string
  valueDigits?: number
  sortTooltip?: boolean
  zeroBased?: boolean
  xTickFormat?: (date: string) => string
  yTickFormat?: (value: number, step: number) => string
  referenceLines?: Array<{ value: number; label?: string; color?: string }>
}) {
  const gradientId = useId()
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)

  const model = useMemo(() => {
    if (dates.length === 0 || series.length === 0) return null
    const values = [
      ...series.flatMap((item) => item.values),
      ...referenceLines.map((line) => line.value),
    ]
    const scale = zeroBased ? buildZeroScale(values, 5) : buildScale(values, 5)
    if (!scale) return null
    const innerWidth = CHART_WIDTH - CHART_PADDING.left - CHART_PADDING.right
    const innerHeight = CHART_HEIGHT - CHART_PADDING.top - CHART_PADDING.bottom
    const span = scale.max - scale.min || 1
    const bottom = CHART_PADDING.top + innerHeight
    const xOf = (index: number) =>
      dates.length === 1
        ? CHART_PADDING.left + innerWidth / 2
        : CHART_PADDING.left + (index / (dates.length - 1)) * innerWidth
    const yOf = (value: number) =>
      CHART_PADDING.top + innerHeight - ((value - scale.min) / span) * innerHeight
    const lines = series.map((item) => {
      const segments = buildSegments(item.values)
      const paths = segments.map((segment) =>
        segment
          .map((point, index) => {
            const command = index === 0 ? 'M' : 'L'
            return `${command}${xOf(point.index).toFixed(2)},${yOf(point.value).toFixed(2)}`
          })
          .join(' '),
      )
      const areaPaths = item.filled
        ? segments.map((segment, index) => {
            const first = segment[0]
            const last = segment[segment.length - 1]
            return `${paths[index]} L${xOf(last.index).toFixed(2)},${bottom.toFixed(2)} L${xOf(first.index).toFixed(2)},${bottom.toFixed(2)} Z`
          })
        : []
      const lastSegment = segments[segments.length - 1]
      const tailPoint = lastSegment ? lastSegment[lastSegment.length - 1] : null
      return {
        code: item.code,
        name: item.name,
        color: item.color,
        dashed: item.dashed,
        filled: item.filled,
        paths,
        areaPaths,
        tail: tailPoint ? { x: xOf(tailPoint.index), y: yOf(tailPoint.value) } : null,
      }
    })
    const xTicks = pickTickIndexes(dates.length, 7).map((index, position, all) => {
      const anchor: 'start' | 'middle' | 'end' =
        position === 0 ? 'start' : position === all.length - 1 ? 'end' : 'middle'
      return { x: xOf(index), index, anchor }
    })
    return { scale, innerHeight, xOf, yOf, lines, xTicks }
  }, [dates, series, zeroBased, referenceLines])

  if (!model) {
    return (
      <div className="h-[220px] flex items-center justify-center text-[13px] text-muted-foreground">
        {emptyText}
      </div>
    )
  }

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width || dates.length === 0) return
    const svgX = ((event.clientX - rect.left) / rect.width) * CHART_WIDTH
    const innerWidth = CHART_WIDTH - CHART_PADDING.left - CHART_PADDING.right
    if (svgX < CHART_PADDING.left - 8 || svgX > CHART_PADDING.left + innerWidth + 8) {
      setHoverIndex(null)
      return
    }
    const ratio = Math.min(1, Math.max(0, (svgX - CHART_PADDING.left) / innerWidth))
    setHoverIndex(Math.round(ratio * (dates.length - 1)))
  }

  const hoverX = hoverIndex == null ? null : model.xOf(hoverIndex)
  const tooltipLeft = hoverX == null ? 0 : (hoverX / CHART_WIDTH) * 100
  const alignLeft = hoverX != null && hoverX > CHART_WIDTH * 0.62
  const hoveredValues: Array<{ code: string; name: string; color: string; value: number }> =
    hoverIndex == null
      ? []
      : series
          .map((item) => ({
            code: item.code,
            name: item.name,
            color: item.color,
            value: item.values[hoverIndex],
          }))
          .filter(
            (item): item is { code: string; name: string; color: string; value: number } =>
              typeof item.value === 'number' && Number.isFinite(item.value),
          )
  if (sortTooltip) {
    hoveredValues.sort((left, right) => right.value - left.value)
  }

  return (
    <div
      className="relative"
      onPointerMove={handlePointerMove}
      onPointerLeave={() => setHoverIndex(null)}
    >
      <svg
        viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
        className="w-full h-auto select-none"
        role="img"
        aria-label={ariaLabel}
      >
        <defs>
          {model.lines
            .filter((line) => line.filled)
            .map((line) => (
              <linearGradient
                key={line.code}
                id={`${gradientId}-${line.code}`}
                x1="0"
                y1="0"
                x2="0"
                y2="1"
              >
                <stop offset="0%" stopColor={marketColorWithAlpha(line.color, 0.22)} />
                <stop offset="100%" stopColor={marketColorWithAlpha(line.color, 0.02)} />
              </linearGradient>
            ))}
        </defs>
        {referenceLines
          .filter(
            (line) =>
              line.value >= model.scale.min && line.value <= model.scale.max,
          )
          .map((line) => {
            const y = model.yOf(line.value)
            const color = line.color ?? 'hsl(var(--muted-foreground))'
            return (
              <g key={`ref-${line.value}-${line.label ?? ''}`}>
                <line
                  x1={CHART_PADDING.left}
                  x2={CHART_WIDTH - CHART_PADDING.right}
                  y1={y}
                  y2={y}
                  stroke={color}
                  strokeWidth={0.9}
                  strokeDasharray="5 4"
                  opacity={0.75}
                />
                {line.label && (
                  <text
                    x={CHART_WIDTH - CHART_PADDING.right - 2}
                    y={y - 3}
                    textAnchor="end"
                    fill={color}
                    fontSize={9}
                  >
                    {line.label}
                  </text>
                )}
              </g>
            )
          })}
        {model.scale.ticks.map((tick) => (
          <g key={tick}>
            <line
              x1={CHART_PADDING.left}
              x2={CHART_WIDTH - CHART_PADDING.right}
              y1={model.yOf(tick)}
              y2={model.yOf(tick)}
              stroke="hsl(var(--border))"
              strokeWidth={0.5}
              strokeDasharray="2 4"
            />
            <text
              x={CHART_PADDING.left - 8}
              y={model.yOf(tick) + 3.5}
              textAnchor="end"
              fill="hsl(var(--muted-foreground))"
              fontSize={10}
            >
              {yTickFormat ? yTickFormat(tick, model.scale.step) : tickLabel(tick, model.scale.step)}
            </text>
          </g>
        ))}
        <text
          x={4}
          y={10}
          textAnchor="start"
          fill="hsl(var(--muted-foreground))"
          fontSize={9}
        >
          {unitLabel}
        </text>
        {model.lines.map((line) => (
          <g key={line.code}>
            {line.areaPaths.map((path, index) => (
              <path
                key={`${line.code}-area-${index}`}
                d={path}
                fill={`url(#${gradientId}-${line.code})`}
              />
            ))}
            {line.paths.map((path, index) => (
              <path
                key={`${line.code}-${index}`}
                d={path}
                fill="none"
                stroke={line.color}
                strokeWidth={line.dashed ? 1.4 : 1.8}
                strokeDasharray={line.dashed ? '5 4' : undefined}
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            ))}
            {line.tail && !line.dashed && (
              <circle cx={line.tail.x} cy={line.tail.y} r={2.4} fill={line.color} />
            )}
          </g>
        ))}
        {model.xTicks.map((tick) => (
          <text
            key={tick.index}
            x={tick.x}
            y={CHART_HEIGHT - 10}
            textAnchor={tick.anchor}
            fill="hsl(var(--muted-foreground))"
            fontSize={10}
          >
            {xTickFormat ? xTickFormat(dates[tick.index]) : dates[tick.index]}
          </text>
        ))}
        {hoverIndex != null && hoverX != null && (
          <>
            <line
              x1={hoverX}
              x2={hoverX}
              y1={CHART_PADDING.top}
              y2={CHART_PADDING.top + model.innerHeight}
              stroke="hsl(var(--muted-foreground))"
              strokeWidth={0.8}
              strokeDasharray="3 3"
              opacity={0.6}
            />
            {hoveredValues.map((item) => (
              <circle
                key={item.code}
                cx={hoverX}
                cy={model.yOf(item.value)}
                r={2.8}
                fill={item.color}
                stroke="hsl(var(--background))"
                strokeWidth={1}
              />
            ))}
          </>
        )}
      </svg>
      {hoverIndex != null && hoveredValues.length > 0 && (
        <div
          className="pointer-events-none absolute top-1 z-10 min-w-[180px] max-w-[260px] rounded-md border border-border bg-popover px-2.5 py-2 shadow-sm"
          style={{
            left: `${tooltipLeft}%`,
            transform: alignLeft ? 'translateX(-100%)' : 'translateX(0)',
          }}
        >
          <div className="font-mono text-[11px] text-muted-foreground">{dates[hoverIndex]}</div>
          <div className="mt-1 space-y-0.5">
            {hoveredValues.map((item) => (
              <div key={item.code} className="flex items-center gap-1.5 text-[11px]">
                <span
                  className="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
                  style={{ backgroundColor: item.color }}
                />
                <span className="font-mono text-muted-foreground">
                  {labelByName ? item.name : item.code}
                </span>
                <span className="ml-auto whitespace-nowrap font-mono font-medium text-foreground">
                  {formatValue(item.value, valueDigits)}
                  {valueUnit ? ` ${valueUnit}` : ''}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function DailyChangeChart({
  dates,
  values,
  emptyText,
  unitLabel,
  valueUnit,
  ariaLabel,
  xTickFormat,
}: {
  dates: string[]
  values: Array<number | null>
  emptyText: string
  unitLabel: string
  valueUnit: string
  ariaLabel: string
  xTickFormat?: (date: string) => string
}) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)
  const deltas = useMemo(() => buildDeltas(values), [values])
  const model = useMemo(() => {
    if (dates.length === 0) return null
    const scale = buildZeroScale(deltas, 5)
    if (!scale) return null
    const innerWidth = DETAIL_WIDTH - DETAIL_PADDING.left - DETAIL_PADDING.right
    const innerHeight = DETAIL_HEIGHT - DETAIL_PADDING.top - DETAIL_PADDING.bottom
    const span = scale.max - scale.min || 1
    const slot = innerWidth / dates.length
    const barWidth = Math.max(1.5, Math.min(9, slot * 0.62))
    const xOf = (index: number) => DETAIL_PADDING.left + slot * (index + 0.5)
    const yOf = (value: number) =>
      DETAIL_PADDING.top + innerHeight - ((value - scale.min) / span) * innerHeight
    const yZero = yOf(0)
    const bars = deltas.flatMap((delta, index) => {
      if (typeof delta !== 'number' || !Number.isFinite(delta)) return []
      const y = yOf(delta)
      return [
        {
          index,
          x: xOf(index) - barWidth / 2,
          y: Math.min(y, yZero),
          height: Math.max(1, Math.abs(y - yZero)),
          width: barWidth,
          delta,
        },
      ]
    })
    const xTicks = pickTickIndexes(dates.length, 6).map((index, position, all) => {
      const anchor: 'start' | 'middle' | 'end' =
        position === 0 ? 'start' : position === all.length - 1 ? 'end' : 'middle'
      const label = xTickFormat
        ? xTickFormat(dates[index])
        : dates[index].slice(5)
      return { x: xOf(index), index, label, anchor }
    })
    return { scale, yOf, yZero, bars, xTicks, slot }
  }, [dates, deltas, xTickFormat])

  if (!model) {
    return (
      <div className="h-[200px] flex items-center justify-center text-[13px] text-muted-foreground">
        {emptyText}
      </div>
    )
  }

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width || dates.length === 0) return
    const svgX = ((event.clientX - rect.left) / rect.width) * DETAIL_WIDTH
    const innerWidth = DETAIL_WIDTH - DETAIL_PADDING.left - DETAIL_PADDING.right
    if (svgX < DETAIL_PADDING.left - 8 || svgX > DETAIL_PADDING.left + innerWidth + 8) {
      setHoverIndex(null)
      return
    }
    const ratio = Math.min(1, Math.max(0, (svgX - DETAIL_PADDING.left) / innerWidth))
    setHoverIndex(Math.min(dates.length - 1, Math.floor(ratio * dates.length)))
  }

  const hoverDelta = hoverIndex == null ? null : deltas[hoverIndex]
  const hoverX =
    hoverIndex == null ? null : DETAIL_PADDING.left + model.slot * (hoverIndex + 0.5)
  const tooltipLeft = hoverX == null ? 0 : (hoverX / DETAIL_WIDTH) * 100
  const alignLeft = hoverX != null && hoverX > DETAIL_WIDTH * 0.62

  return (
    <div
      className="relative"
      onPointerMove={handlePointerMove}
      onPointerLeave={() => setHoverIndex(null)}
    >
      <svg
        viewBox={`0 0 ${DETAIL_WIDTH} ${DETAIL_HEIGHT}`}
        className="w-full h-auto select-none"
        role="img"
        aria-label={ariaLabel}
      >
        {model.scale.ticks.map((tick) => (
          <g key={tick}>
            <line
              x1={DETAIL_PADDING.left}
              x2={DETAIL_WIDTH - DETAIL_PADDING.right}
              y1={model.yOf(tick)}
              y2={model.yOf(tick)}
              stroke="hsl(var(--border))"
              strokeWidth={0.5}
              strokeDasharray="2 4"
            />
            <text
              x={DETAIL_PADDING.left - 8}
              y={model.yOf(tick) + 3.5}
              textAnchor="end"
              fill="hsl(var(--muted-foreground))"
              fontSize={10}
            >
              {tickLabel(tick, model.scale.step)}
            </text>
          </g>
        ))}
        <line
          x1={DETAIL_PADDING.left}
          x2={DETAIL_WIDTH - DETAIL_PADDING.right}
          y1={model.yZero}
          y2={model.yZero}
          stroke="hsl(var(--border))"
          strokeWidth={0.9}
        />
        <text
          x={4}
          y={10}
          textAnchor="start"
          fill="hsl(var(--muted-foreground))"
          fontSize={9}
        >
          {unitLabel}
        </text>
        {model.bars.map((bar) => (
          <rect
            key={bar.index}
            x={bar.x}
            y={bar.y}
            width={bar.width}
            height={bar.height}
            rx={1}
            fill={
              bar.delta >= 0 ? 'hsl(var(--market-up))' : 'hsl(var(--market-down))'
            }
            opacity={hoverIndex == null || hoverIndex === bar.index ? 0.9 : 0.5}
          />
        ))}
        {model.xTicks.map((tick) => (
          <text
            key={tick.index}
            x={tick.x}
            y={DETAIL_HEIGHT - 10}
            textAnchor={tick.anchor}
            fill="hsl(var(--muted-foreground))"
            fontSize={10}
          >
            {tick.label}
          </text>
        ))}
        {hoverX != null && (
          <line
            x1={hoverX}
            x2={hoverX}
            y1={DETAIL_PADDING.top}
            y2={DETAIL_PADDING.top + (DETAIL_HEIGHT - DETAIL_PADDING.top - DETAIL_PADDING.bottom)}
            stroke="hsl(var(--muted-foreground))"
            strokeWidth={0.8}
            strokeDasharray="3 3"
            opacity={0.6}
          />
        )}
      </svg>
      {hoverIndex != null && (
        <div
          className="pointer-events-none absolute top-1 z-10 min-w-[140px] rounded-md border border-border bg-popover px-2.5 py-2 shadow-sm"
          style={{
            left: `${tooltipLeft}%`,
            transform: alignLeft ? 'translateX(-100%)' : 'translateX(0)',
          }}
        >
          <div className="font-mono text-[11px] text-muted-foreground">{dates[hoverIndex]}</div>
          <div className={`mt-1 font-mono text-[11px] font-medium ${marketSignTextClass(hoverDelta)}`}>
            {formatDelta(hoverDelta)}
            {valueUnit ? ` ${valueUnit}` : ''}
          </div>
        </div>
      )}
    </div>
  )
}

function RecentTrendChart({
  dates,
  values,
  color,
  emptyText,
  unitLabel,
  ariaLabel,
}: {
  dates: string[]
  values: Array<number | null>
  color: string
  emptyText: string
  unitLabel: string
  ariaLabel: string
}) {
  const gradientId = useId()
  const model = useMemo(() => {
    if (dates.length === 0) return null
    const scale = buildScale(values, 4)
    if (!scale) return null
    const innerWidth = DETAIL_WIDTH - DETAIL_PADDING.left - DETAIL_PADDING.right
    const innerHeight = DETAIL_HEIGHT - DETAIL_PADDING.top - DETAIL_PADDING.bottom
    const span = scale.max - scale.min || 1
    const xOf = (index: number) =>
      dates.length === 1
        ? DETAIL_PADDING.left + innerWidth / 2
        : DETAIL_PADDING.left + (index / (dates.length - 1)) * innerWidth
    const yOf = (value: number) =>
      DETAIL_PADDING.top + innerHeight - ((value - scale.min) / span) * innerHeight
    const bottom = DETAIL_PADDING.top + innerHeight
    const segments = buildSegments(values).map((segment) => {
      const line = segment
        .map((point, index) => {
          const command = index === 0 ? 'M' : 'L'
          return `${command}${xOf(point.index).toFixed(2)},${yOf(point.value).toFixed(2)}`
        })
        .join(' ')
      const first = segment[0]
      const last = segment[segment.length - 1]
      const area = `${line} L${xOf(last.index).toFixed(2)},${bottom.toFixed(2)} L${xOf(first.index).toFixed(2)},${bottom.toFixed(2)} Z`
      return { line, area }
    })
    const xTicks = pickTickIndexes(dates.length, 5).map((index, position, all) => {
      const anchor: 'start' | 'middle' | 'end' =
        position === 0 ? 'start' : position === all.length - 1 ? 'end' : 'middle'
      return { x: xOf(index), label: dates[index].slice(5), anchor }
    })
    return { scale, yOf, segments, xTicks }
  }, [dates, values])

  if (!model) {
    return (
      <div className="h-[200px] flex items-center justify-center text-[13px] text-muted-foreground">
        {emptyText}
      </div>
    )
  }

  return (
    <svg
      viewBox={`0 0 ${DETAIL_WIDTH} ${DETAIL_HEIGHT}`}
      className="w-full h-auto select-none"
      role="img"
      aria-label={ariaLabel}
    >
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={marketColorWithAlpha(color, 0.22)} />
          <stop offset="100%" stopColor={marketColorWithAlpha(color, 0.02)} />
        </linearGradient>
      </defs>
      {model.scale.ticks.map((tick) => (
        <g key={tick}>
          <line
            x1={DETAIL_PADDING.left}
            x2={DETAIL_WIDTH - DETAIL_PADDING.right}
            y1={model.yOf(tick)}
            y2={model.yOf(tick)}
            stroke="hsl(var(--border))"
            strokeWidth={0.5}
            strokeDasharray="2 4"
          />
          <text
            x={DETAIL_PADDING.left - 8}
            y={model.yOf(tick) + 3.5}
            textAnchor="end"
            fill="hsl(var(--muted-foreground))"
            fontSize={10}
          >
            {tickLabel(tick, model.scale.step)}
          </text>
        </g>
      ))}
      <text
        x={4}
        y={10}
        textAnchor="start"
        fill="hsl(var(--muted-foreground))"
        fontSize={9}
      >
        {unitLabel}
      </text>
      {model.segments.map((segment, index) => (
        <g key={index}>
          <path d={segment.area} fill={`url(#${gradientId})`} />
          <path
            d={segment.line}
            fill="none"
            stroke={color}
            strokeWidth={1.8}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </g>
      ))}
      {model.xTicks.map((tick) => (
        <text
          key={tick.label}
          x={tick.x}
          y={DETAIL_HEIGHT - 10}
          textAnchor={tick.anchor}
          fill="hsl(var(--muted-foreground))"
          fontSize={10}
        >
          {tick.label}
        </text>
      ))}
    </svg>
  )
}


function ChartLegend({
  items,
}: {
  items: Array<{ code: string; name: string; color: string; dashed?: boolean; bar?: boolean }>
}) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted-foreground">
      {items.map((item) => (
        <span key={item.code} className="flex items-center gap-1.5">
          {item.bar ? (
            <span
              className="h-2 w-2 shrink-0 rounded-sm"
              style={{ backgroundColor: item.color }}
            />
          ) : (
            <svg width="16" height="4" aria-hidden="true" className="shrink-0">
              <line
                x1="0"
                y1="2"
                x2="16"
                y2="2"
                stroke={item.color}
                strokeWidth="2"
                strokeDasharray={item.dashed ? '4 3' : undefined}
              />
            </svg>
          )}
          <span>{item.name}</span>
        </span>
      ))}
    </div>
  )
}

function MetricCard({
  metric,
  label,
  unit,
  color,
  digits = 2,
  deltaLabel,
  yoyLabel,
}: {
  metric: MarginMetric
  label: string
  unit: string
  color: string
  digits?: number
  deltaLabel?: string
  yoyLabel?: string
}) {
  return (
    <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
      <span
        className="absolute inset-y-0 left-0 w-0.5"
        style={{ backgroundColor: color }}
      />
      <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
        <span className="h-2.5 w-1 rounded-sm" style={{ backgroundColor: color }} />
        <span className="truncate">{label}</span>
      </div>
      <div className="mt-1.5 flex items-baseline gap-1">
        <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
          {formatValue(metric.latest, digits)}
        </span>
        <span className="shrink-0 text-[10px] text-muted-foreground">{unit}</span>
      </div>
      <div className={`mt-1.5 font-mono text-[11px] ${marketSignTextClass(metric.delta)}`}>
        {deltaLabel && (
          <span className="mr-1 font-sans text-muted-foreground">{deltaLabel}</span>
        )}
        {formatDelta(metric.delta, digits)}
        <span className="ml-1">({formatPercent(metric.delta_pct)})</span>
      </div>
      {yoyLabel && typeof metric.yoy_pct === 'number' && (
        <div className={`mt-1 font-mono text-[11px] ${marketSignTextClass(metric.yoy_pct)}`}>
          <span className="mr-1 font-sans text-muted-foreground">{yoyLabel}</span>
          {formatPercent(metric.yoy_pct)}
        </div>
      )}
    </div>
  )
}

function MarginFlowChart({
  dates,
  buy,
  repay,
  buyLabel,
  repayLabel,
  buyColor,
  repayColor,
  emptyText,
  unitLabel,
  valueUnit,
  ariaLabel,
}: {
  dates: string[]
  buy: Array<number | null>
  repay: Array<number | null>
  buyLabel: string
  repayLabel: string
  buyColor: string
  repayColor: string
  emptyText: string
  unitLabel: string
  valueUnit: string
  ariaLabel: string
}) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)
  const model = useMemo(() => {
    if (dates.length === 0) return null
    const scale = buildZeroScale([...buy, ...repay], 5)
    if (!scale) return null
    const innerWidth = DETAIL_WIDTH - DETAIL_PADDING.left - DETAIL_PADDING.right
    const innerHeight = DETAIL_HEIGHT - DETAIL_PADDING.top - DETAIL_PADDING.bottom
    const span = scale.max - scale.min || 1
    const slot = innerWidth / dates.length
    const barWidth = Math.max(1, Math.min(7, slot * 0.34))
    const gap = Math.max(0.6, Math.min(2.5, slot * 0.08))
    const xOf = (index: number) => DETAIL_PADDING.left + slot * (index + 0.5)
    const yOf = (value: number) =>
      DETAIL_PADDING.top + innerHeight - ((value - scale.min) / span) * innerHeight
    const yZero = yOf(0)
    const bars: Array<{
      index: number
      key: string
      x: number
      y: number
      height: number
      color: string
    }> = []
    dates.forEach((_, index) => {
      const buyValue = buy[index]
      const repayValue = repay[index]
      if (typeof buyValue === 'number' && Number.isFinite(buyValue)) {
        const y = yOf(buyValue)
        bars.push({
          index,
          key: `buy-${index}`,
          x: xOf(index) - gap / 2 - barWidth,
          y: Math.min(y, yZero),
          height: Math.max(0.8, Math.abs(y - yZero)),
          color: buyColor,
        })
      }
      if (typeof repayValue === 'number' && Number.isFinite(repayValue)) {
        const y = yOf(repayValue)
        bars.push({
          index,
          key: `repay-${index}`,
          x: xOf(index) + gap / 2,
          y: Math.min(y, yZero),
          height: Math.max(0.8, Math.abs(y - yZero)),
          color: repayColor,
        })
      }
    })
    const xTicks = pickTickIndexes(dates.length, 6).map((index, position, all) => {
      const anchor: 'start' | 'middle' | 'end' =
        position === 0 ? 'start' : position === all.length - 1 ? 'end' : 'middle'
      return { x: xOf(index), label: dates[index].slice(5), anchor }
    })
    return { scale, yOf, yZero, bars, xTicks, slot, barWidth }
  }, [dates, buy, repay, buyColor, repayColor])

  if (!model) {
    return (
      <div className="h-[200px] flex items-center justify-center text-[13px] text-muted-foreground">
        {emptyText}
      </div>
    )
  }

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width || dates.length === 0) return
    const svgX = ((event.clientX - rect.left) / rect.width) * DETAIL_WIDTH
    const innerWidth = DETAIL_WIDTH - DETAIL_PADDING.left - DETAIL_PADDING.right
    if (svgX < DETAIL_PADDING.left - 8 || svgX > DETAIL_PADDING.left + innerWidth + 8) {
      setHoverIndex(null)
      return
    }
    const ratio = Math.min(1, Math.max(0, (svgX - DETAIL_PADDING.left) / innerWidth))
    setHoverIndex(Math.min(dates.length - 1, Math.floor(ratio * dates.length)))
  }

  const hoverX =
    hoverIndex == null ? null : DETAIL_PADDING.left + model.slot * (hoverIndex + 0.5)
  const tooltipLeft = hoverX == null ? 0 : (hoverX / DETAIL_WIDTH) * 100
  const alignLeft = hoverX != null && hoverX > DETAIL_WIDTH * 0.62
  const hoverBuy = hoverIndex == null ? null : buy[hoverIndex]
  const hoverRepay = hoverIndex == null ? null : repay[hoverIndex]

  return (
    <div
      className="relative"
      onPointerMove={handlePointerMove}
      onPointerLeave={() => setHoverIndex(null)}
    >
      <svg
        viewBox={`0 0 ${DETAIL_WIDTH} ${DETAIL_HEIGHT}`}
        className="w-full h-auto select-none"
        role="img"
        aria-label={ariaLabel}
      >
        {model.scale.ticks.map((tick) => (
          <g key={tick}>
            <line
              x1={DETAIL_PADDING.left}
              x2={DETAIL_WIDTH - DETAIL_PADDING.right}
              y1={model.yOf(tick)}
              y2={model.yOf(tick)}
              stroke="hsl(var(--border))"
              strokeWidth={0.5}
              strokeDasharray="2 4"
            />
            <text
              x={DETAIL_PADDING.left - 8}
              y={model.yOf(tick) + 3.5}
              textAnchor="end"
              fill="hsl(var(--muted-foreground))"
              fontSize={10}
            >
              {tickLabel(tick, model.scale.step)}
            </text>
          </g>
        ))}
        <line
          x1={DETAIL_PADDING.left}
          x2={DETAIL_WIDTH - DETAIL_PADDING.right}
          y1={model.yZero}
          y2={model.yZero}
          stroke="hsl(var(--border))"
          strokeWidth={0.9}
        />
        <text
          x={4}
          y={10}
          textAnchor="start"
          fill="hsl(var(--muted-foreground))"
          fontSize={9}
        >
          {unitLabel}
        </text>
        {model.bars.map((bar) => (
          <rect
            key={bar.key}
            x={bar.x}
            y={bar.y}
            width={model.barWidth}
            height={bar.height}
            rx={0.8}
            fill={bar.color}
            opacity={hoverIndex == null || hoverIndex === bar.index ? 0.9 : 0.45}
          />
        ))}
        {model.xTicks.map((tick) => (
          <text
            key={tick.label}
            x={tick.x}
            y={DETAIL_HEIGHT - 10}
            textAnchor={tick.anchor}
            fill="hsl(var(--muted-foreground))"
            fontSize={10}
          >
            {tick.label}
          </text>
        ))}
        {hoverX != null && (
          <line
            x1={hoverX}
            x2={hoverX}
            y1={DETAIL_PADDING.top}
            y2={DETAIL_PADDING.top + (DETAIL_HEIGHT - DETAIL_PADDING.top - DETAIL_PADDING.bottom)}
            stroke="hsl(var(--muted-foreground))"
            strokeWidth={0.8}
            strokeDasharray="3 3"
            opacity={0.6}
          />
        )}
      </svg>
      {hoverIndex != null && hoverX != null && (
        <div
          className="pointer-events-none absolute top-1 z-10 min-w-[160px] rounded-md border border-border bg-popover px-2.5 py-2 shadow-sm"
          style={{
            left: `${tooltipLeft}%`,
            transform: alignLeft ? 'translateX(-100%)' : 'translateX(0)',
          }}
        >
          <div className="font-mono text-[11px] text-muted-foreground">{dates[hoverIndex]}</div>
          <div className="mt-1 space-y-0.5">
            <div className="flex items-center gap-1.5 text-[11px]">
              <span
                className="h-2 w-2 shrink-0 rounded-sm"
                style={{ backgroundColor: buyColor }}
              />
              <span className="text-muted-foreground">{buyLabel}</span>
              <span className="ml-auto whitespace-nowrap font-mono font-medium text-foreground">
                {formatValue(hoverBuy)}
                {valueUnit ? ` ${valueUnit}` : ''}
              </span>
            </div>
            <div className="flex items-center gap-1.5 text-[11px]">
              <span
                className="h-2 w-2 shrink-0 rounded-sm"
                style={{ backgroundColor: repayColor }}
              />
              <span className="text-muted-foreground">{repayLabel}</span>
              <span className="ml-auto whitespace-nowrap font-mono font-medium text-foreground">
                {formatValue(hoverRepay)}
                {valueUnit ? ` ${valueUnit}` : ''}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

const DRAWDOWN_COLOR = 'hsl(var(--destructive))'
const VELOCITY_SLOW_COLOR = '#ea580c'
const VELOCITY_FAST_COLOR = '#f59e0b'
const DRAWDOWN_CARD_WIDTH = 178
const DRAWDOWN_CARD_LINE_HEIGHT = 13

function MarginDrawdownChart({
  dates,
  drawdown,
  velocitySlow,
  velocityFast,
  warmupDays,
  drawdownLabel,
  slowLabel,
  fastLabel,
  percentUnit,
  velocityUnit,
  annotation,
  emptyText,
  ariaLabel,
}: {
  dates: string[]
  drawdown: Array<number | null>
  velocitySlow: Array<number | null>
  velocityFast: Array<number | null>
  warmupDays: number
  drawdownLabel: string
  slowLabel: string
  fastLabel: string
  percentUnit: string
  velocityUnit: string
  annotation: { title: string; lines: string[] }
  emptyText: string
  ariaLabel: string
}) {
  const gradientId = useId()
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)

  const model = useMemo(() => {
    if (dates.length === 0) return null
    const ddScale = buildCeilZeroScale(drawdown, 5)
    const speedScale = buildZeroScale([...velocitySlow, ...velocityFast], 5)
    if (!ddScale || !speedScale) return null
    const innerWidth = CHART_WIDTH - DUAL_PADDING.left - DUAL_PADDING.right
    const innerHeight = CHART_HEIGHT - DUAL_PADDING.top - DUAL_PADDING.bottom
    const ddSpan = ddScale.max - ddScale.min || 1
    const speedSpan = speedScale.max - speedScale.min || 1
    const xOf = (index: number) =>
      dates.length === 1
        ? DUAL_PADDING.left + innerWidth / 2
        : DUAL_PADDING.left + (index / (dates.length - 1)) * innerWidth
    const yDd = (value: number) =>
      DUAL_PADDING.top + innerHeight - ((value - ddScale.min) / ddSpan) * innerHeight
    const ySpeed = (value: number) =>
      DUAL_PADDING.top + innerHeight - ((value - speedScale.min) / speedSpan) * innerHeight
    const pointOf = (index: number, value: number, yOf: (value: number) => number) =>
      `${xOf(index).toFixed(2)},${yOf(value).toFixed(2)}`
    const lineFor = (
      segments: Array<Array<{ index: number; value: number }>>,
      yOf: (value: number) => number,
    ) =>
      segments.map((segment) =>
        segment.map((point, position) => `${position === 0 ? 'M' : 'L'}${pointOf(point.index, point.value, yOf)}`).join(' '),
      )
    const ddSegments = buildSegments(drawdown)
    const areaPaths = ddSegments
      .filter((segment) => segment.length > 1)
      .map((segment) => {
        const line = segment
          .map((point, position) => `${position === 0 ? 'M' : 'L'}${pointOf(point.index, point.value, yDd)}`)
          .join(' ')
        const first = segment[0]
        const last = segment[segment.length - 1]
        return `${line} L${pointOf(last.index, 0, yDd)} L${pointOf(first.index, 0, yDd)} Z`
      })
    const lastSegment = ddSegments[ddSegments.length - 1]
    const endpoint = lastSegment ? lastSegment[lastSegment.length - 1] : null
    const xTicks = pickYearTicks(dates, 7).map((tick, position, all) => ({
      x: xOf(tick.index),
      label: tick.label,
      anchor: (position === 0 ? 'start' : position === all.length - 1 ? 'end' : 'middle') as
        | 'start'
        | 'middle'
        | 'end',
    }))
    return {
      ddScale,
      speedScale,
      innerHeight,
      xOf,
      yDd,
      ySpeed,
      ddPaths: lineFor(ddSegments, yDd),
      areaPaths,
      slowPaths: lineFor(buildSegments(velocitySlow), ySpeed),
      fastPaths: lineFor(buildSegments(velocityFast), ySpeed),
      endpoint,
      warmupRight:
        warmupDays > 0 && warmupDays < dates.length ? xOf(warmupDays - 1) : null,
      xTicks,
    }
  }, [dates, drawdown, velocitySlow, velocityFast, warmupDays])

  if (!model) {
    return (
      <div className="flex h-[220px] items-center justify-center text-[13px] text-muted-foreground">
        {emptyText}
      </div>
    )
  }

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width || dates.length === 0) return
    const svgX = ((event.clientX - rect.left) / rect.width) * CHART_WIDTH
    const innerWidth = CHART_WIDTH - DUAL_PADDING.left - DUAL_PADDING.right
    if (svgX < DUAL_PADDING.left - 8 || svgX > DUAL_PADDING.left + innerWidth + 8) {
      setHoverIndex(null)
      return
    }
    const ratio = Math.min(1, Math.max(0, (svgX - DUAL_PADDING.left) / innerWidth))
    setHoverIndex(Math.round(ratio * (dates.length - 1)))
  }

  const cardHeight = 14 + (annotation.lines.length + 1) * DRAWDOWN_CARD_LINE_HEIGHT + 6
  const card = (() => {
    const endpoint = model.endpoint
    if (!endpoint) return null
    const pointX = model.xOf(endpoint.index)
    const pointY = model.yDd(endpoint.value)
    return {
      pointX,
      pointY,
      x: Math.max(DUAL_PADDING.left + 4, pointX - DRAWDOWN_CARD_WIDTH - 14),
      y: Math.min(
        Math.max(DUAL_PADDING.top + 4, pointY - cardHeight - 16),
        CHART_HEIGHT - DUAL_PADDING.bottom - cardHeight - 4,
      ),
    }
  })()
  const hoverX = hoverIndex == null ? null : model.xOf(hoverIndex)
  const tooltipLeft = hoverX == null ? 0 : (hoverX / CHART_WIDTH) * 100
  const alignLeft = hoverX != null && hoverX > CHART_WIDTH * 0.62
  const hoverRows: Array<{ label: string; color: string; value: number | null; unit: string }> = [
    {
      label: drawdownLabel,
      color: DRAWDOWN_COLOR,
      value: hoverIndex == null ? null : drawdown[hoverIndex],
      unit: percentUnit,
    },
    {
      label: slowLabel,
      color: VELOCITY_SLOW_COLOR,
      value: hoverIndex == null ? null : velocitySlow[hoverIndex],
      unit: velocityUnit,
    },
    {
      label: fastLabel,
      color: VELOCITY_FAST_COLOR,
      value: hoverIndex == null ? null : velocityFast[hoverIndex],
      unit: velocityUnit,
    },
  ]

  return (
    <div
      className="relative"
      onPointerMove={handlePointerMove}
      onPointerLeave={() => setHoverIndex(null)}
    >
      <svg
        viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
        className="h-auto w-full select-none"
        role="img"
        aria-label={ariaLabel}
      >
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={DRAWDOWN_COLOR} stopOpacity={0.32} />
            <stop offset="100%" stopColor={DRAWDOWN_COLOR} stopOpacity={0.06} />
          </linearGradient>
        </defs>
        {model.warmupRight != null && (
          <rect
            x={DUAL_PADDING.left}
            y={DUAL_PADDING.top}
            width={Math.max(0, model.warmupRight - DUAL_PADDING.left)}
            height={model.innerHeight}
            fill="hsl(var(--muted))"
            opacity={0.6}
          />
        )}
        {model.ddScale.ticks.map((tick) => (
          <g key={`dd-${tick}`}>
            <line
              x1={DUAL_PADDING.left}
              x2={CHART_WIDTH - DUAL_PADDING.right}
              y1={model.yDd(tick)}
              y2={model.yDd(tick)}
              stroke="hsl(var(--border))"
              strokeWidth={0.5}
              strokeDasharray="2 4"
            />
            <text
              x={DUAL_PADDING.left - 8}
              y={model.yDd(tick) + 3.5}
              textAnchor="end"
              fill="hsl(var(--muted-foreground))"
              fontSize={10}
            >
              {tickLabel(tick, model.ddScale.step)}
            </text>
          </g>
        ))}
        {model.speedScale.ticks.map((tick) => (
          <text
            key={`speed-${tick}`}
            x={CHART_WIDTH - DUAL_PADDING.right + 8}
            y={model.ySpeed(tick) + 3.5}
            textAnchor="start"
            fill="hsl(var(--muted-foreground))"
            fontSize={10}
          >
            {tickLabel(tick, model.speedScale.step)}
          </text>
        ))}
        <line
          x1={DUAL_PADDING.left}
          x2={CHART_WIDTH - DUAL_PADDING.right}
          y1={model.ySpeed(0)}
          y2={model.ySpeed(0)}
          stroke="hsl(var(--muted-foreground))"
          strokeWidth={0.7}
          strokeDasharray="4 3"
          opacity={0.55}
        />
        {model.areaPaths.map((path, index) => (
          <path key={`area-${index}`} d={path} fill={`url(#${gradientId})`} stroke="none" />
        ))}
        {model.ddPaths.map((path, index) => (
          <path
            key={`dd-path-${index}`}
            d={path}
            fill="none"
            stroke={DRAWDOWN_COLOR}
            strokeWidth={1.6}
            strokeLinejoin="round"
          />
        ))}
        {model.slowPaths.map((path, index) => (
          <path
            key={`slow-path-${index}`}
            d={path}
            fill="none"
            stroke={VELOCITY_SLOW_COLOR}
            strokeWidth={1}
            strokeLinejoin="round"
            opacity={0.9}
          />
        ))}
        {model.fastPaths.map((path, index) => (
          <path
            key={`fast-path-${index}`}
            d={path}
            fill="none"
            stroke={VELOCITY_FAST_COLOR}
            strokeWidth={0.8}
            strokeLinejoin="round"
            opacity={0.75}
          />
        ))}
        {model.xTicks.map((tick) => (
          <text
            key={`${tick.label}-${tick.x}`}
            x={tick.x}
            y={CHART_HEIGHT - 10}
            textAnchor={tick.anchor}
            fill="hsl(var(--muted-foreground))"
            fontSize={10}
          >
            {tick.label}
          </text>
        ))}
        {card && hoverIndex == null && (
          <g className="hidden sm:block">
            <path
              d={`M${(card.x + DRAWDOWN_CARD_WIDTH).toFixed(2)},${(card.y + cardHeight).toFixed(2)} L${card.pointX.toFixed(2)},${card.pointY.toFixed(2)}`}
              fill="none"
              stroke={DRAWDOWN_COLOR}
              strokeWidth={0.8}
              opacity={0.7}
            />
            <rect
              x={card.x}
              y={card.y}
              width={DRAWDOWN_CARD_WIDTH}
              height={cardHeight}
              rx={4}
              fill="hsl(var(--popover))"
              stroke="hsl(var(--border))"
              strokeWidth={0.8}
            />
            <text
              x={card.x + 8}
              y={card.y + 14}
              fill="hsl(var(--muted-foreground))"
              fontSize={9.5}
              fontFamily="ui-monospace, monospace"
            >
              {annotation.title}
            </text>
            {annotation.lines.map((line, index) => (
              <text
                key={line}
                x={card.x + 8}
                y={card.y + 14 + (index + 1) * DRAWDOWN_CARD_LINE_HEIGHT}
                fill="hsl(var(--foreground))"
                fontSize={10}
              >
                {line}
              </text>
            ))}
            <circle cx={card.pointX} cy={card.pointY} r={2.6} fill={DRAWDOWN_COLOR} />
          </g>
        )}
        {hoverX != null && (
          <line
            x1={hoverX}
            x2={hoverX}
            y1={DUAL_PADDING.top}
            y2={CHART_HEIGHT - DUAL_PADDING.bottom}
            stroke="hsl(var(--muted-foreground))"
            strokeWidth={0.8}
            strokeDasharray="3 3"
            opacity={0.6}
          />
        )}
      </svg>
      {hoverIndex != null && (
        <div
          className="pointer-events-none absolute top-1 z-10 min-w-[190px] rounded-md border border-border bg-card px-2.5 py-2 shadow-md"
          style={{
            left: `${tooltipLeft}%`,
            transform: alignLeft ? 'translateX(-100%)' : 'translateX(0)',
          }}
        >
          <div className="font-mono text-[11px] text-muted-foreground">{dates[hoverIndex]}</div>
          <div className="mt-1 space-y-0.5">
            {hoverRows.map((row) => (
              <div key={row.label} className="flex items-center gap-1.5 text-[11px]">
                <span
                  className="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
                  style={{ backgroundColor: row.color }}
                />
                <span className="text-muted-foreground">{row.label}</span>
                <span className="ml-auto whitespace-nowrap font-mono font-medium text-foreground">
                  {formatValue(row.value, 2)}
                  {row.unit}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

const MARGIN_STATE_KEYS = {
  accelerating: 'etfShares.margin.drawdown.status.states.accelerating',
  decelerating: 'etfShares.margin.drawdown.status.states.decelerating',
  recovering: 'etfShares.margin.drawdown.status.states.recovering',
  near_high: 'etfShares.margin.drawdown.status.states.nearHigh',
  unknown: 'etfShares.margin.drawdown.status.states.unknown',
  no_data: 'etfShares.margin.drawdown.status.states.noData',
} as const

type MarginStateKey = (typeof MARGIN_STATE_KEYS)[keyof typeof MARGIN_STATE_KEYS]

function marginStateKey(state: string | undefined): MarginStateKey {
  if (state && state in MARGIN_STATE_KEYS) {
    return MARGIN_STATE_KEYS[state as keyof typeof MARGIN_STATE_KEYS]
  }
  return MARGIN_STATE_KEYS.no_data
}

const MARGIN_STATE_VARIANTS: Record<
  string,
  'default' | 'secondary' | 'destructive' | 'outline' | 'success'
> = {
  accelerating: 'destructive',
  decelerating: 'default',
  recovering: 'success',
  near_high: 'secondary',
  unknown: 'outline',
  no_data: 'outline',
}

function MarginDrawdownStatus({ block }: { block: MarginDrawdown }) {
  const { t } = useTranslation('configuration')
  const latest = block.latest
  const stateKey = marginStateKey(latest?.state)
  const amountUnit = t('etfShares.margin.unit')
  const percentUnit = t('etfShares.margin.drawdown.percentUnit')
  const velocityUnit = t('etfShares.margin.drawdown.velocityUnit')
  const items = latest
    ? [
        {
          label: t('etfShares.margin.drawdown.status.drawdown'),
          value: formatValue(latest.drawdown_pct, 2),
          unit: percentUnit,
          sub: t('etfShares.margin.drawdown.status.drawdownSub', {
            date: latest.high_date,
            value: formatValue(latest.high_value, 0),
            unit: amountUnit,
          }),
          tone: latest.drawdown_pct < 0 ? 'text-destructive' : 'text-foreground',
        },
        {
          label: t('etfShares.margin.drawdown.status.velocity', { days: block.slow_days }),
          value: formatValue(latest.velocity_slow, 3),
          unit: velocityUnit,
          sub: t('etfShares.margin.drawdown.status.velocitySub', {
            fast: block.fast_days,
            value: formatValue(latest.velocity_fast, 3),
            unit: velocityUnit,
          }),
          tone:
            typeof latest.velocity_slow === 'number' && latest.velocity_slow < 0
              ? 'text-destructive'
              : 'text-foreground',
        },
        {
          label: t('etfShares.margin.drawdown.status.daysSinceHigh'),
          value: t('etfShares.margin.drawdown.status.days', { count: latest.days_since_high }),
          unit: '',
          sub: t('etfShares.margin.drawdown.status.daysSub', { date: latest.high_date }),
          tone: 'text-foreground',
        },
        {
          label: t('etfShares.margin.drawdown.status.maxDrawdown'),
          value: formatValue(latest.max_drawdown_pct, 2),
          unit: percentUnit,
          sub: t('etfShares.margin.drawdown.status.maxDrawdownSub', {
            date: latest.max_drawdown_date,
          }),
          tone: latest.max_drawdown_pct < 0 ? 'text-destructive' : 'text-foreground',
        },
        {
          label: t('etfShares.margin.drawdown.status.rebound'),
          value: formatValue(latest.rebound_needed_pct, 2),
          unit: percentUnit,
          sub: t('etfShares.margin.drawdown.status.reboundSub', {
            value: formatValue(latest.high_value, 0),
            unit: amountUnit,
          }),
          tone: 'text-foreground',
        },
      ]
    : []

  return (
    <div className="border-t border-border/60 px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-[12px] font-semibold text-foreground">
          {t('etfShares.margin.drawdown.status.title')}
        </h3>
        <Badge variant={MARGIN_STATE_VARIANTS[latest?.state ?? ''] ?? 'outline'}>
          {t(stateKey)}
        </Badge>
        <span className="ml-auto font-mono text-[11px] text-muted-foreground">
          {latest?.date ?? '--'}
        </span>
      </div>
      {latest ? (
        <div className="mt-2.5 grid grid-cols-2 gap-2.5 sm:grid-cols-3 xl:grid-cols-5">
          {items.map((item) => (
            <div key={item.label} className="rounded-xl border border-border/60 bg-card/60 p-3">
              <div className="truncate text-[11px] text-muted-foreground">{item.label}</div>
              <div className="mt-1.5 flex items-baseline gap-1">
                <span
                  className={`font-mono text-[17px] font-bold leading-none md:text-[19px] ${item.tone}`}
                >
                  {item.value}
                </span>
                {item.unit && (
                  <span className="shrink-0 text-[10px] text-muted-foreground">{item.unit}</span>
                )}
              </div>
              <div className="mt-1.5 truncate text-[10px] text-muted-foreground/80">
                {item.sub}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <p className="mt-2 text-[11px] text-muted-foreground">
          {t('etfShares.margin.drawdown.status.empty')}
        </p>
      )}
    </div>
  )
}

function MarginDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const amountUnit = t('etfShares.margin.unit')
  const volumeUnit = t('etfShares.margin.volumeUnit')
  const rzBalance = data.series.rz_balance ?? []
  const totalBalance = data.series.total_balance ?? []
  const rqVolume = data.series.rq_volume ?? []
  const rzBuy = data.series.rz_buy ?? []
  const rzRepay = data.series.rz_repay ?? []
  const rqMetric = data.metrics.find((metric) => metric.id === 'rq_volume') ?? null
  const balanceSeries: ChartSeries[] = [
    {
      code: 'rz_balance',
      name: t('etfShares.margin.charts.rzBalance'),
      color: MARGIN_METRIC_COLORS.rz_balance,
      values: rzBalance,
      filled: true,
    },
    {
      code: 'total_balance',
      name: t('etfShares.margin.charts.totalBalance'),
      color: MARGIN_METRIC_COLORS.total_balance,
      values: totalBalance,
      dashed: true,
    },
  ]

  const drawdownBlock = data.drawdown
  const drawdownLatest = drawdownBlock?.latest ?? null
  const drawdownPercentUnit = t('etfShares.margin.drawdown.percentUnit')
  const drawdownVelocityUnit = t('etfShares.margin.drawdown.velocityUnit')
  const drawdownAnnotation = drawdownLatest
    ? {
        title: drawdownLatest.date,
        lines: [
          `${t('etfShares.margin.drawdown.card.drawdown')} ${formatValue(drawdownLatest.drawdown_pct, 2)}${drawdownPercentUnit}`,
          `${t('etfShares.margin.drawdown.card.velocity', { days: drawdownBlock?.slow_days ?? 20 })} ${formatValue(drawdownLatest.velocity_slow, 3)}${drawdownVelocityUnit}`,
          `${t('etfShares.margin.drawdown.card.daysSinceHigh')} ${t('etfShares.margin.drawdown.card.days', { count: drawdownLatest.days_since_high })}`,
        ],
      }
    : { title: '', lines: [] }

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 xl:grid-cols-6">
        {data.metrics.map((metric) => {
          const key = MARGIN_METRIC_KEYS[metric.id as keyof typeof MARGIN_METRIC_KEYS]
          return (
            <MetricCard
              key={metric.id}
              metric={metric}
              label={key ? t(key) : metric.id}
              unit={metric.id === 'rq_volume' ? volumeUnit : amountUnit}
              color={MARGIN_METRIC_COLORS[metric.id] ?? '#64748b'}
            />
          )
        })}
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: MARGIN_METRIC_COLORS.rz_balance }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.margin.charts.balanceTitle')}
          </h2>
          <div className="ml-auto">
            <ChartLegend
              items={balanceSeries.map((item) => ({
                code: item.code,
                name: item.name,
                color: item.color,
                dashed: item.dashed,
              }))}
            />
          </div>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <ShareChart
            dates={data.dates}
            series={balanceSeries}
            emptyText={t('etfShares.margin.charts.empty')}
            unitLabel={t('etfShares.margin.charts.balanceYUnit')}
            ariaLabel={t('etfShares.margin.charts.balanceTitle')}
            labelByName
            valueUnit={amountUnit}
            sortTooltip={false}
          />
        </div>
      </section>

      {drawdownBlock && (
        <section className="card overflow-hidden">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
            <span className="h-4 w-1 rounded" style={{ backgroundColor: DRAWDOWN_COLOR }} />
            <h2 className="text-[13px] font-semibold">
              {t('etfShares.margin.drawdown.title')}
            </h2>
            <span className="text-[11px] text-muted-foreground">
              {t('etfShares.margin.drawdown.subtitle', {
                window: drawdownBlock.window,
                start: drawdownBlock.dates[0] ?? '--',
                end: drawdownBlock.dates[drawdownBlock.dates.length - 1] ?? '--',
              })}
            </span>
            <div className="ml-auto">
              <ChartLegend
                items={[
                  {
                    code: 'drawdown',
                    name: t('etfShares.margin.drawdown.legendDrawdown'),
                    color: DRAWDOWN_COLOR,
                  },
                  {
                    code: 'velocity_slow',
                    name: t('etfShares.margin.drawdown.legendVelocity', {
                      days: drawdownBlock.slow_days,
                    }),
                    color: VELOCITY_SLOW_COLOR,
                  },
                  {
                    code: 'velocity_fast',
                    name: t('etfShares.margin.drawdown.legendVelocity', {
                      days: drawdownBlock.fast_days,
                    }),
                    color: VELOCITY_FAST_COLOR,
                  },
                ]}
              />
            </div>
          </div>
          <div className="px-2 pb-2 pt-3 md:px-4">
            <MarginDrawdownChart
              dates={drawdownBlock.dates}
              drawdown={drawdownBlock.drawdown_pct}
              velocitySlow={drawdownBlock.velocity_slow}
              velocityFast={drawdownBlock.velocity_fast}
              warmupDays={drawdownBlock.warmup_days}
              drawdownLabel={t('etfShares.margin.drawdown.legendDrawdown')}
              slowLabel={t('etfShares.margin.drawdown.legendVelocity', {
                days: drawdownBlock.slow_days,
              })}
              fastLabel={t('etfShares.margin.drawdown.legendVelocity', {
                days: drawdownBlock.fast_days,
              })}
              percentUnit={t('etfShares.margin.drawdown.percentUnit')}
              velocityUnit={t('etfShares.margin.drawdown.velocityUnit')}
              annotation={drawdownAnnotation}
              emptyText={t('etfShares.margin.drawdown.empty')}
              ariaLabel={t('etfShares.margin.drawdown.title')}
            />
          </div>
          <MarginDrawdownStatus block={drawdownBlock} />
        </section>
      )}

      <div className="grid gap-4 xl:grid-cols-2">
        <section className="card overflow-hidden">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-border/60 px-4 py-2.5">
            <span
              className="h-4 w-1 rounded"
              style={{ backgroundColor: MARGIN_METRIC_COLORS.rq_volume }}
            />
            <h2 className="text-[13px] font-semibold">
              {t('etfShares.margin.charts.rqTitle')}
            </h2>
            {rqMetric && (
              <span className="ml-auto font-mono text-[11px] text-muted-foreground">
                {formatValue(rqMetric.latest)}
                <span className="ml-1 font-sans">{volumeUnit}</span>
              </span>
            )}
          </div>
          <div className="px-2 pb-2 pt-3 md:px-4">
            <RecentTrendChart
              dates={data.dates}
              values={rqVolume}
              color={MARGIN_METRIC_COLORS.rq_volume}
              emptyText={t('etfShares.margin.charts.empty')}
              unitLabel={t('etfShares.margin.charts.rqYUnit')}
              ariaLabel={t('etfShares.margin.charts.rqTitle')}
            />
          </div>
        </section>

        <section className="card overflow-hidden">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
            <span
              className="h-4 w-1 rounded"
              style={{ backgroundColor: MARGIN_METRIC_COLORS.rz_buy }}
            />
            <h2 className="text-[13px] font-semibold">
              {t('etfShares.margin.charts.flowTitle')}
            </h2>
            <div className="ml-auto">
              <ChartLegend
                items={[
                  {
                    code: 'rz_buy',
                    name: t('etfShares.margin.charts.flowBuy'),
                    color: MARGIN_METRIC_COLORS.rz_buy,
                    bar: true,
                  },
                  {
                    code: 'rz_repay',
                    name: t('etfShares.margin.charts.flowRepay'),
                    color: MARGIN_METRIC_COLORS.rz_repay,
                    bar: true,
                  },
                ]}
              />
            </div>
          </div>
          <div className="px-2 pb-2 pt-3 md:px-4">
            <MarginFlowChart
              dates={data.dates}
              buy={rzBuy}
              repay={rzRepay}
              buyLabel={t('etfShares.margin.charts.flowBuy')}
              repayLabel={t('etfShares.margin.charts.flowRepay')}
              buyColor={MARGIN_METRIC_COLORS.rz_buy}
              repayColor={MARGIN_METRIC_COLORS.rz_repay}
              emptyText={t('etfShares.margin.charts.empty')}
              unitLabel={t('etfShares.margin.charts.flowYUnit')}
              valueUnit={amountUnit}
              ariaLabel={t('etfShares.margin.charts.flowTitle')}
            />
          </div>
        </section>
      </div>

      <p className="px-1 text-[11px] text-muted-foreground/80">
        {t('etfShares.margin.caveat')}
      </p>
    </div>
  )
}

function PriceSpreadChart({
  dates,
  values,
  emptyText,
  unitLabel,
  valueUnit,
  valueDigits = 0,
  ariaLabel,
}: {
  dates: string[]
  values: Array<number | null>
  emptyText: string
  unitLabel: string
  valueUnit: string
  valueDigits?: number
  ariaLabel: string
}) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)
  const model = useMemo(() => {
    if (dates.length === 0) return null
    const scale = buildZeroScale(values, 5)
    if (!scale) return null
    const innerWidth = DETAIL_WIDTH - DETAIL_PADDING.left - DETAIL_PADDING.right
    const innerHeight = DETAIL_HEIGHT - DETAIL_PADDING.top - DETAIL_PADDING.bottom
    const span = scale.max - scale.min || 1
    const slot = innerWidth / dates.length
    const barWidth = Math.max(1.5, Math.min(10, slot * 0.62))
    const xOf = (index: number) => DETAIL_PADDING.left + slot * (index + 0.5)
    const yOf = (value: number) =>
      DETAIL_PADDING.top + innerHeight - ((value - scale.min) / span) * innerHeight
    const yZero = yOf(0)
    const bars = values.flatMap((value, index) => {
      if (typeof value !== 'number' || !Number.isFinite(value)) return []
      const y = yOf(value)
      return [
        {
          index,
          x: xOf(index) - barWidth / 2,
          y: Math.min(y, yZero),
          height: Math.max(1, Math.abs(y - yZero)),
          width: barWidth,
          value,
        },
      ]
    })
    const xTicks = pickTickIndexes(dates.length, 6).map((index, position, all) => {
      const anchor: 'start' | 'middle' | 'end' =
        position === 0 ? 'start' : position === all.length - 1 ? 'end' : 'middle'
      return { x: xOf(index), label: dates[index].slice(5), anchor }
    })
    return { scale, yOf, yZero, bars, xTicks, slot }
  }, [dates, values])

  if (!model) {
    return (
      <div className="h-[200px] flex items-center justify-center text-[13px] text-muted-foreground">
        {emptyText}
      </div>
    )
  }

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width || dates.length === 0) return
    const svgX = ((event.clientX - rect.left) / rect.width) * DETAIL_WIDTH
    const innerWidth = DETAIL_WIDTH - DETAIL_PADDING.left - DETAIL_PADDING.right
    if (svgX < DETAIL_PADDING.left - 8 || svgX > DETAIL_PADDING.left + innerWidth + 8) {
      setHoverIndex(null)
      return
    }
    const ratio = Math.min(1, Math.max(0, (svgX - DETAIL_PADDING.left) / innerWidth))
    setHoverIndex(Math.min(dates.length - 1, Math.floor(ratio * dates.length)))
  }

  const hoverValue = hoverIndex == null ? null : values[hoverIndex]
  const hoverX =
    hoverIndex == null ? null : DETAIL_PADDING.left + model.slot * (hoverIndex + 0.5)
  const tooltipLeft = hoverX == null ? 0 : (hoverX / DETAIL_WIDTH) * 100
  const alignLeft = hoverX != null && hoverX > DETAIL_WIDTH * 0.62

  return (
    <div
      className="relative"
      onPointerMove={handlePointerMove}
      onPointerLeave={() => setHoverIndex(null)}
    >
      <svg
        viewBox={`0 0 ${DETAIL_WIDTH} ${DETAIL_HEIGHT}`}
        className="w-full h-auto select-none"
        role="img"
        aria-label={ariaLabel}
      >
        {model.scale.ticks.map((tick) => (
          <g key={tick}>
            <line
              x1={DETAIL_PADDING.left}
              x2={DETAIL_WIDTH - DETAIL_PADDING.right}
              y1={model.yOf(tick)}
              y2={model.yOf(tick)}
              stroke="hsl(var(--border))"
              strokeWidth={0.5}
              strokeDasharray="2 4"
            />
            <text
              x={DETAIL_PADDING.left - 8}
              y={model.yOf(tick) + 3.5}
              textAnchor="end"
              fill="hsl(var(--muted-foreground))"
              fontSize={10}
            >
              {tickLabel(tick, model.scale.step)}
            </text>
          </g>
        ))}
        <line
          x1={DETAIL_PADDING.left}
          x2={DETAIL_WIDTH - DETAIL_PADDING.right}
          y1={model.yZero}
          y2={model.yZero}
          stroke="hsl(var(--border))"
          strokeWidth={0.9}
        />
        <text
          x={4}
          y={10}
          textAnchor="start"
          fill="hsl(var(--muted-foreground))"
          fontSize={9}
        >
          {unitLabel}
        </text>
        {model.bars.map((bar) => (
          <rect
            key={bar.index}
            x={bar.x}
            y={bar.y}
            width={bar.width}
            height={bar.height}
            rx={1}
            fill={
              bar.value >= 0 ? 'hsl(var(--market-up))' : 'hsl(var(--market-down))'
            }
            opacity={hoverIndex == null || hoverIndex === bar.index ? 0.9 : 0.5}
          />
        ))}
        {model.xTicks.map((tick) => (
          <text
            key={`${tick.label}-${tick.x}`}
            x={tick.x}
            y={DETAIL_HEIGHT - 10}
            textAnchor={tick.anchor}
            fill="hsl(var(--muted-foreground))"
            fontSize={10}
          >
            {tick.label}
          </text>
        ))}
        {hoverX != null && (
          <line
            x1={hoverX}
            x2={hoverX}
            y1={DETAIL_PADDING.top}
            y2={DETAIL_HEIGHT - DETAIL_PADDING.bottom}
            stroke="hsl(var(--muted-foreground))"
            strokeWidth={0.8}
            strokeDasharray="3 3"
            opacity={0.6}
          />
        )}
      </svg>
      {hoverIndex != null && (
        <div
          className="pointer-events-none absolute top-1 z-10 min-w-[150px] rounded-md border border-border bg-popover px-2.5 py-2 shadow-sm"
          style={{
            left: `${tooltipLeft}%`,
            transform: alignLeft ? 'translateX(-100%)' : 'translateX(0)',
          }}
        >
          <div className="font-mono text-[11px] text-muted-foreground">{dates[hoverIndex]}</div>
          <div className={`mt-1 font-mono text-[11px] font-medium ${marketSignTextClass(hoverValue)}`}>
            {formatValue(hoverValue, valueDigits)}
            {valueUnit ? ` ${valueUnit}` : ''}
          </div>
        </div>
      )}
    </div>
  )
}

const DUAL_PADDING = { top: 26, right: 58, bottom: 30, left: 58 }

function DualAxisChart({
  dates,
  leftValues,
  rightValues,
  leftLabel,
  rightLabel,
  leftColor,
  rightColor,
  emptyText,
  valueUnit,
  leftUnit,
  rightUnit,
  leftDigits = 0,
  rightDigits = 0,
  extraLeftValues,
  extraLeftLabel,
  extraLeftColor,
  extraLeftUnit,
  extraLeftDigits = 0,
  ariaLabel,
  tickFormat,
  zeroFloor,
}: {
  dates: string[]
  leftValues: Array<number | null>
  rightValues: Array<number | null>
  leftLabel: string
  rightLabel: string
  leftColor: string
  rightColor: string
  emptyText: string
  valueUnit: string
  leftUnit?: string
  rightUnit?: string
  leftDigits?: number
  rightDigits?: number
  extraLeftValues?: Array<number | null>
  extraLeftLabel?: string
  extraLeftColor?: string
  extraLeftUnit?: string
  extraLeftDigits?: number
  ariaLabel: string
  tickFormat?: (date: string) => string
  zeroFloor?: boolean
}) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)
  const model = useMemo(() => {
    if (dates.length === 0) return null
    const leftScale = buildScale(
      extraLeftValues ? [...leftValues, ...extraLeftValues] : leftValues,
      5,
      zeroFloor,
    )
    const rightScale = buildScale(rightValues, 5, zeroFloor)
    if (!leftScale || !rightScale) return null
    const innerWidth = CHART_WIDTH - DUAL_PADDING.left - DUAL_PADDING.right
    const innerHeight = CHART_HEIGHT - DUAL_PADDING.top - DUAL_PADDING.bottom
    const leftSpan = leftScale.max - leftScale.min || 1
    const rightSpan = rightScale.max - rightScale.min || 1
    const xOf = (index: number) =>
      dates.length === 1
        ? DUAL_PADDING.left + innerWidth / 2
        : DUAL_PADDING.left + (index / (dates.length - 1)) * innerWidth
    const yLeft = (value: number) =>
      DUAL_PADDING.top + innerHeight - ((value - leftScale.min) / leftSpan) * innerHeight
    const yRight = (value: number) =>
      DUAL_PADDING.top + innerHeight - ((value - rightScale.min) / rightSpan) * innerHeight
    const pathFor = (
      segments: Array<Array<{ index: number; value: number }>>,
      yOf: (value: number) => number,
    ) =>
      segments.map((segment) =>
        segment
          .map((point, index) => {
            const command = index === 0 ? 'M' : 'L'
            return `${command}${xOf(point.index).toFixed(2)},${yOf(point.value).toFixed(2)}`
          })
          .join(' '),
      )
    const leftPaths = pathFor(buildSegments(leftValues), yLeft)
    const extraLeftPaths = extraLeftValues
      ? pathFor(buildSegments(extraLeftValues), yLeft)
      : []
    const rightPaths = pathFor(buildSegments(rightValues), yRight)
    const xTicks = pickTickIndexes(dates.length, 7).map((index, position, all) => {
      const anchor: 'start' | 'middle' | 'end' =
        position === 0 ? 'start' : position === all.length - 1 ? 'end' : 'middle'
      return {
        x: xOf(index),
        label: tickFormat ? tickFormat(dates[index]) : dates[index].slice(5),
        anchor,
      }
    })
    return {
      leftScale,
      rightScale,
      yLeft,
      yRight,
      xOf,
      leftPaths,
      extraLeftPaths,
      rightPaths,
      xTicks,
    }
  }, [dates, leftValues, rightValues, extraLeftValues, tickFormat, zeroFloor])

  if (!model) {
    return (
      <div className="h-[220px] flex items-center justify-center text-[13px] text-muted-foreground">
        {emptyText}
      </div>
    )
  }

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width || dates.length === 0) return
    const svgX = ((event.clientX - rect.left) / rect.width) * CHART_WIDTH
    const innerWidth = CHART_WIDTH - DUAL_PADDING.left - DUAL_PADDING.right
    if (svgX < DUAL_PADDING.left - 8 || svgX > DUAL_PADDING.left + innerWidth + 8) {
      setHoverIndex(null)
      return
    }
    const ratio = Math.min(1, Math.max(0, (svgX - DUAL_PADDING.left) / innerWidth))
    setHoverIndex(Math.round(ratio * (dates.length - 1)))
  }

  const hoverX = hoverIndex == null ? null : model.xOf(hoverIndex)
  const tooltipLeft = hoverX == null ? 0 : (hoverX / CHART_WIDTH) * 100
  const alignLeft = hoverX != null && hoverX > CHART_WIDTH * 0.62
  const leftHover = hoverIndex == null ? null : leftValues[hoverIndex]
  const rightHover = hoverIndex == null ? null : rightValues[hoverIndex]
  const extraLeftHover =
    hoverIndex == null || !extraLeftValues ? null : extraLeftValues[hoverIndex]

  return (
    <div
      className="relative"
      onPointerMove={handlePointerMove}
      onPointerLeave={() => setHoverIndex(null)}
    >
      <svg
        viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
        className="w-full h-auto select-none"
        role="img"
        aria-label={ariaLabel}
      >
        {model.leftScale.ticks.map((tick) => (
          <g key={`left-${tick}`}>
            <line
              x1={DUAL_PADDING.left}
              x2={CHART_WIDTH - DUAL_PADDING.right}
              y1={model.yLeft(tick)}
              y2={model.yLeft(tick)}
              stroke="hsl(var(--border))"
              strokeWidth={0.5}
              strokeDasharray="2 4"
            />
            <text
              x={DUAL_PADDING.left - 8}
              y={model.yLeft(tick) + 3.5}
              textAnchor="end"
              fill="hsl(var(--muted-foreground))"
              fontSize={10}
            >
              {tickLabel(tick, model.leftScale.step)}
            </text>
          </g>
        ))}
        {model.rightScale.ticks.map((tick) => (
          <text
            key={`right-${tick}`}
            x={CHART_WIDTH - DUAL_PADDING.right + 8}
            y={model.yRight(tick) + 3.5}
            textAnchor="start"
            fill="hsl(var(--muted-foreground))"
            fontSize={10}
          >
            {tickLabel(tick, model.rightScale.step)}
          </text>
        ))}
        <text
          x={4}
          y={12}
          textAnchor="start"
          fill={leftColor}
          fontSize={9}
        >
          {leftLabel}
        </text>
        <text
          x={CHART_WIDTH - 4}
          y={12}
          textAnchor="end"
          fill={rightColor}
          fontSize={9}
        >
          {rightLabel}
        </text>
        {model.leftPaths.map((path, index) => (
          <path
            key={`left-path-${index}`}
            d={path}
            fill="none"
            stroke={leftColor}
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        ))}
        {model.extraLeftPaths.map((path, index) => (
          <path
            key={`extra-left-path-${index}`}
            d={path}
            fill="none"
            stroke={extraLeftColor ?? leftColor}
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        ))}
        {model.rightPaths.map((path, index) => (
          <path
            key={`right-path-${index}`}
            d={path}
            fill="none"
            stroke={rightColor}
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        ))}
        {model.xTicks.map((tick) => (
          <text
            key={`${tick.label}-${tick.x}`}
            x={tick.x}
            y={CHART_HEIGHT - 10}
            textAnchor={tick.anchor}
            fill="hsl(var(--muted-foreground))"
            fontSize={10}
          >
            {tick.label}
          </text>
        ))}
        {hoverX != null && (
          <line
            x1={hoverX}
            x2={hoverX}
            y1={DUAL_PADDING.top}
            y2={CHART_HEIGHT - DUAL_PADDING.bottom}
            stroke="hsl(var(--muted-foreground))"
            strokeWidth={0.8}
            strokeDasharray="3 3"
            opacity={0.6}
          />
        )}
      </svg>
      {hoverIndex != null && (
        <div
          className="pointer-events-none absolute top-1 z-10 min-w-[190px] rounded-md border border-border bg-popover px-2.5 py-2 shadow-sm"
          style={{
            left: `${tooltipLeft}%`,
            transform: alignLeft ? 'translateX(-100%)' : 'translateX(0)',
          }}
        >
          <div className="font-mono text-[11px] text-muted-foreground">{dates[hoverIndex]}</div>
          <div className="mt-1 space-y-0.5">
            <div className="flex items-center gap-1.5 text-[11px]">
              <span
                className="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
                style={{ backgroundColor: leftColor }}
              />
              <span className="text-muted-foreground">{leftLabel}</span>
              <span className="ml-auto whitespace-nowrap font-mono font-medium text-foreground">
                {formatValue(leftHover, leftDigits)}
                {(leftUnit ?? valueUnit) ? ` ${leftUnit ?? valueUnit}` : ''}
              </span>
            </div>
            {extraLeftLabel && extraLeftValues && (
              <div className="flex items-center gap-1.5 text-[11px]">
                <span
                  className="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
                  style={{ backgroundColor: extraLeftColor ?? leftColor }}
                />
                <span className="text-muted-foreground">{extraLeftLabel}</span>
                <span className="ml-auto whitespace-nowrap font-mono font-medium text-foreground">
                  {formatValue(extraLeftHover, extraLeftDigits)}
                  {(extraLeftUnit ?? leftUnit ?? valueUnit)
                    ? ` ${extraLeftUnit ?? leftUnit ?? valueUnit}`
                    : ''}
                </span>
              </div>
            )}
            <div className="flex items-center gap-1.5 text-[11px]">
              <span
                className="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
                style={{ backgroundColor: rightColor }}
              />
              <span className="text-muted-foreground">{rightLabel}</span>
              <span className="ml-auto whitespace-nowrap font-mono font-medium text-foreground">
                {formatValue(rightHover, rightDigits)}
                {(rightUnit ?? valueUnit) ? ` ${rightUnit ?? valueUnit}` : ''}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function AluminumDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const unit = t('etfShares.aluminum.unit')
  const a00Avg = data.series.a00_avg ?? []
  const aluminaAvg = data.series.alumina_avg ?? []
  const spread = data.series.spread ?? []
  const overlay = data.overlay
  const aluminaSeries: ChartSeries[] = [
    {
      code: 'alumina_avg',
      name: t('etfShares.aluminum.legend.aluminaAverage'),
      color: ALUMINUM_METRIC_COLORS.alumina_avg,
      values: aluminaAvg,
      filled: true,
    },
  ]
  const recentCount = Math.min(20, data.dates.length)
  const recentDates = data.dates.slice(-recentCount)
  const recentA00 = a00Avg.slice(-recentCount)
  const recentAlumina = aluminaAvg.slice(-recentCount)

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        {data.metrics.map((metric) => {
          const key = ALUMINUM_METRIC_KEYS[metric.id as keyof typeof ALUMINUM_METRIC_KEYS]
          return (
            <MetricCard
              key={metric.id}
              metric={metric}
              label={key ? t(key) : metric.id}
              unit={unit}
              color={ALUMINUM_METRIC_COLORS[metric.id] ?? '#64748b'}
              digits={0}
            />
          )
        })}
      </section>

      {overlay && overlay.dates.length > 0 && (
        <section className="card overflow-hidden">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
            <span
              className="h-4 w-1 rounded"
              style={{ backgroundColor: ALUMINUM_A00_COLORS.avg }}
            />
            <h2 className="text-[13px] font-semibold">
              {t('etfShares.aluminum.charts.overlayTitle')}
            </h2>
            <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
              {t('etfShares.aluminum.charts.daily')}
            </span>
            <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
              {t('etfShares.aluminum.charts.overlay')}
            </span>
            {data.as_of && (
              <span className="ml-auto font-mono text-[11px] text-muted-foreground">
                {data.as_of}
              </span>
            )}
          </div>
          <div className="px-2 pb-2 pt-3 md:px-4">
            <p className="mb-2 px-1 text-[11px] text-muted-foreground/80">
              {t('etfShares.aluminum.charts.overlayHint')}
            </p>
            <YearOverlayChart
              dates={overlay.dates}
              values={overlay.values}
              emptyText={t('etfShares.aluminum.charts.empty')}
              unitLabel={t('etfShares.aluminum.charts.a00YUnit')}
              valueUnit={unit}
              ariaLabel={t('etfShares.aluminum.charts.overlayAria')}
            />
          </div>
        </section>
      )}

      <div className="grid gap-4 xl:grid-cols-2">
        <section className="card overflow-hidden">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
            <span
              className="h-4 w-1 rounded"
              style={{ backgroundColor: ALUMINUM_METRIC_COLORS.alumina_avg }}
            />
            <h2 className="text-[13px] font-semibold">
              {t('etfShares.aluminum.charts.aluminaTitle')}
            </h2>
            <div className="ml-auto">
              <ChartLegend
                items={[
                  {
                    code: 'alumina_avg',
                    name: t('etfShares.aluminum.legend.aluminaAverage'),
                    color: ALUMINUM_METRIC_COLORS.alumina_avg,
                  },
                ]}
              />
            </div>
          </div>
          <div className="px-2 pb-2 pt-3 md:px-4">
            <p className="mb-1 text-[11px] text-muted-foreground">
              {t('etfShares.aluminum.charts.aluminaHint')}
            </p>
            <ShareChart
              dates={data.dates}
              series={aluminaSeries}
              emptyText={t('etfShares.aluminum.charts.empty')}
              unitLabel={t('etfShares.aluminum.charts.aluminaYUnit')}
              ariaLabel={t('etfShares.aluminum.charts.aluminaTitle')}
              labelByName
              valueUnit={unit}
              valueDigits={0}
            />
          </div>
        </section>

        <section className="card overflow-hidden">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
            <span
              className="h-4 w-1 rounded"
              style={{ backgroundColor: ALUMINUM_METRIC_COLORS.spread }}
            />
            <h2 className="text-[13px] font-semibold">
              {t('etfShares.aluminum.charts.spreadTitle')}
            </h2>
            <span className="ml-auto text-[11px] text-muted-foreground">
              {t('etfShares.aluminum.charts.spreadHint')}
            </span>
          </div>
          <div className="px-2 pb-2 pt-3 md:px-4">
            <PriceSpreadChart
              dates={data.dates}
              values={spread}
              emptyText={t('etfShares.aluminum.charts.empty')}
              unitLabel={t('etfShares.aluminum.charts.spreadYUnit')}
              valueUnit={unit}
              ariaLabel={t('etfShares.aluminum.charts.spreadTitle')}
            />
          </div>
        </section>
      </div>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: ALUMINUM_A00_COLORS.avg }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.aluminum.charts.compareTitle')}
          </h2>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.aluminum.charts.compareHint')}
          </span>
          <div className="ml-auto">
            <ChartLegend
              items={[
                {
                  code: 'a00',
                  name: t('etfShares.aluminum.legend.a00'),
                  color: ALUMINUM_A00_COLORS.avg,
                },
                {
                  code: 'alumina',
                  name: t('etfShares.aluminum.legend.alumina'),
                  color: ALUMINUM_METRIC_COLORS.alumina_avg,
                },
              ]}
            />
          </div>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <DualAxisChart
            dates={recentDates}
            leftValues={recentA00}
            rightValues={recentAlumina}
            leftLabel={t('etfShares.aluminum.legend.a00')}
            rightLabel={t('etfShares.aluminum.legend.alumina')}
            leftColor={ALUMINUM_A00_COLORS.avg}
            rightColor={ALUMINUM_METRIC_COLORS.alumina_avg}
            emptyText={t('etfShares.aluminum.charts.empty')}
            valueUnit={unit}
            ariaLabel={t('etfShares.aluminum.charts.compareTitle')}
          />
        </div>
      </section>

      <p className="px-1 text-[11px] text-muted-foreground/80">
        {t('etfShares.aluminum.caveat')}
      </p>
    </div>
  )
}

function AluminumInventoryDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const unit = t('etfShares.aluminumInventory.unit')
  const social = data.series.social ?? []
  const factory = data.series.factory ?? []
  const socialChange = data.series.social_change ?? []
  const factoryDates: string[] = []
  const factoryValues: Array<number | null> = []
  const socialDates: string[] = []
  const socialValues: Array<number | null> = []
  const socialChanges: Array<number | null> = []
  data.dates.forEach((day, index) => {
    const factoryValue = factory[index]
    if (typeof factoryValue === 'number') {
      factoryDates.push(day)
      factoryValues.push(factoryValue)
    }
    const socialValue = social[index]
    if (typeof socialValue === 'number') {
      socialDates.push(day)
      socialValues.push(socialValue)
      socialChanges.push(socialChange[index] ?? null)
    }
  })
  const socialSeries: ChartSeries[] = [
    {
      code: 'social',
      name: t('etfShares.aluminumInventory.metrics.social'),
      color: ALUMINUM_INVENTORY_METRIC_COLORS.social,
      values: socialValues,
      filled: true,
    },
  ]
  const factorySeries: ChartSeries[] = [
    {
      code: 'factory',
      name: t('etfShares.aluminumInventory.metrics.factory'),
      color: ALUMINUM_INVENTORY_METRIC_COLORS.factory,
      values: factoryValues,
      filled: true,
    },
  ]

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        {data.metrics.map((metric) => {
          const key =
            ALUMINUM_INVENTORY_METRIC_KEYS[
              metric.id as keyof typeof ALUMINUM_INVENTORY_METRIC_KEYS
            ]
          return (
            <MetricCard
              key={metric.id}
              metric={metric}
              label={key ? t(key) : metric.id}
              unit={unit}
              color={ALUMINUM_INVENTORY_METRIC_COLORS[metric.id] ?? '#64748b'}
              digits={1}
            />
          )
        })}
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: ALUMINUM_INVENTORY_METRIC_COLORS.social }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.aluminumInventory.charts.socialTitle')}
          </h2>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.aluminumInventory.charts.socialHint')}
          </span>
          <div className="ml-auto">
            <ChartLegend
              items={[
                {
                  code: 'social',
                  name: t('etfShares.aluminumInventory.metrics.social'),
                  color: ALUMINUM_INVENTORY_METRIC_COLORS.social,
                },
              ]}
            />
          </div>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <ShareChart
            dates={socialDates}
            series={socialSeries}
            emptyText={t('etfShares.aluminumInventory.charts.empty')}
            unitLabel={t('etfShares.aluminumInventory.charts.socialYUnit')}
            ariaLabel={t('etfShares.aluminumInventory.charts.socialTitle')}
            labelByName
            valueUnit={unit}
            valueDigits={1}
            sortTooltip={false}
          />
        </div>
      </section>

      <div className="grid gap-4 xl:grid-cols-2">
        <section className="card overflow-hidden">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
            <span
              className="h-4 w-1 rounded"
              style={{ backgroundColor: ALUMINUM_INVENTORY_METRIC_COLORS.factory }}
            />
            <h2 className="text-[13px] font-semibold">
              {t('etfShares.aluminumInventory.charts.factoryTitle')}
            </h2>
            <span className="ml-auto text-[11px] text-muted-foreground">
              {t('etfShares.aluminumInventory.charts.factoryHint')}
            </span>
          </div>
          <div className="px-2 pb-2 pt-3 md:px-4">
            <ShareChart
              dates={factoryDates}
              series={factorySeries}
              emptyText={t('etfShares.aluminumInventory.charts.empty')}
              unitLabel={t('etfShares.aluminumInventory.charts.factoryYUnit')}
              ariaLabel={t('etfShares.aluminumInventory.charts.factoryTitle')}
              labelByName
              valueUnit={unit}
              valueDigits={1}
            />
          </div>
        </section>

        <section className="card overflow-hidden">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
            <span
              className="h-4 w-1 rounded"
              style={{ backgroundColor: ALUMINUM_INVENTORY_METRIC_COLORS.total }}
            />
            <h2 className="text-[13px] font-semibold">
              {t('etfShares.aluminumInventory.charts.changeTitle')}
            </h2>
            <span className="ml-auto text-[11px] text-muted-foreground">
              {t('etfShares.aluminumInventory.charts.changeHint')}
            </span>
          </div>
          <div className="px-2 pb-2 pt-3 md:px-4">
            <PriceSpreadChart
              dates={socialDates}
              values={socialChanges}
              emptyText={t('etfShares.aluminumInventory.charts.empty')}
              unitLabel={t('etfShares.aluminumInventory.charts.changeYUnit')}
              valueUnit={unit}
              ariaLabel={t('etfShares.aluminumInventory.charts.changeTitle')}
            />
          </div>
        </section>
      </div>

      <p className="px-1 text-[11px] text-muted-foreground/80">
        {t('etfShares.aluminumInventory.caveat')}
      </p>
    </div>
  )
}

function ThreeGorgesDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const level = data.series.level ?? []
  const inflow = data.series.inflow ?? []
  const outflow = data.series.outflow ?? []
  const levelSeries: ChartSeries[] = [
    {
      code: 'level',
      name: t('etfShares.threeGorges.metrics.level'),
      color: THREE_GORGES_METRIC_COLORS.level,
      values: level,
      filled: true,
    },
  ]
  const flowSeries: ChartSeries[] = [
    {
      code: 'inflow',
      name: t('etfShares.threeGorges.metrics.inflow'),
      color: THREE_GORGES_METRIC_COLORS.inflow,
      values: inflow,
    },
    {
      code: 'outflow',
      name: t('etfShares.threeGorges.metrics.outflow'),
      color: THREE_GORGES_METRIC_COLORS.outflow,
      values: outflow,
    },
  ]

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        {data.metrics.map((metric) => {
          const key =
            THREE_GORGES_METRIC_KEYS[
              metric.id as keyof typeof THREE_GORGES_METRIC_KEYS
            ]
          const unitKey =
            THREE_GORGES_METRIC_UNITS[
              metric.id as keyof typeof THREE_GORGES_METRIC_UNITS
            ]
          const digits = metric.id === 'level' ? 2 : 0
          return (
            <MetricCard
              key={metric.id}
              metric={metric}
              label={key ? t(key) : metric.id}
              unit={unitKey ? t(unitKey) : ''}
              color={THREE_GORGES_METRIC_COLORS[metric.id] ?? '#64748b'}
              digits={digits}
            />
          )
        })}
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: THREE_GORGES_METRIC_COLORS.level }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.threeGorges.charts.levelTitle')}
          </h2>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.threeGorges.charts.levelHint')}
          </span>
          <div className="ml-auto">
            <ChartLegend
              items={[
                {
                  code: 'level',
                  name: t('etfShares.threeGorges.metrics.level'),
                  color: THREE_GORGES_METRIC_COLORS.level,
                },
              ]}
            />
          </div>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <ShareChart
            dates={data.dates}
            series={levelSeries}
            emptyText={t('etfShares.threeGorges.charts.empty')}
            unitLabel={t('etfShares.threeGorges.charts.levelYUnit')}
            ariaLabel={t('etfShares.threeGorges.charts.levelTitle')}
            labelByName
            valueUnit={t('etfShares.threeGorges.units.level')}
            valueDigits={2}
            sortTooltip={false}
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: THREE_GORGES_METRIC_COLORS.inflow }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.threeGorges.charts.flowTitle')}
          </h2>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.threeGorges.charts.flowHint')}
          </span>
          <div className="ml-auto">
            <ChartLegend
              items={flowSeries.map((item) => ({
                code: item.code,
                name: item.name,
                color: item.color,
              }))}
            />
          </div>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <ShareChart
            dates={data.dates}
            series={flowSeries}
            emptyText={t('etfShares.threeGorges.charts.empty')}
            unitLabel={t('etfShares.threeGorges.charts.flowYUnit')}
            ariaLabel={t('etfShares.threeGorges.charts.flowTitle')}
            labelByName
            valueUnit={t('etfShares.threeGorges.units.flow')}
            valueDigits={0}
          />
        </div>
      </section>

      <p className="px-1 text-[11px] text-muted-foreground/80">
        {t('etfShares.threeGorges.caveat')}
      </p>
    </div>
  )
}

function CoalPciDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const cnyUnit = t('etfShares.coalPci.units.price')
  const metricLabel = (metric: MarginMetric) => {
    const key =
      COAL_PCI_METRIC_KEYS[metric.id as keyof typeof COAL_PCI_METRIC_KEYS]
    return key ? t(key) : metric.label ?? metric.id
  }
  const chartSeries: ChartSeries[] = data.metrics.map((metric) => ({
    code: metric.id,
    name: metricLabel(metric),
    color: COAL_PCI_METRIC_COLORS[metric.id] ?? '#64748b',
    values: data.series[metric.id] ?? [],
  }))
  const legend = chartSeries.map((item) => ({
    code: item.code,
    name: item.name,
    color: item.color,
  }))
  const sources = data.sources ?? []
  const hasYoy = data.metrics.some((metric) => typeof metric.yoy_pct === 'number')

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5">
        {data.metrics.map((metric) => (
          <MetricCard
            key={metric.id}
            metric={metric}
            label={metricLabel(metric)}
            unit={cnyUnit}
            color={COAL_PCI_METRIC_COLORS[metric.id] ?? '#64748b'}
            digits={2}
            yoyLabel={t('etfShares.coalPci.yoyLabel')}
          />
        ))}
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: COAL_PCI_METRIC_COLORS.jincheng }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.coalPci.charts.title')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.coalPci.charts.daily')}
          </span>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
            <p className="text-[11px] text-muted-foreground/80">
              {t('etfShares.coalPci.charts.hint')}
            </p>
            <ChartLegend items={legend} />
          </div>
          <ShareChart
            dates={data.dates}
            series={chartSeries}
            emptyText={t('etfShares.coalPci.charts.empty')}
            unitLabel={t('etfShares.coalPci.charts.yUnit')}
            ariaLabel={t('etfShares.coalPci.charts.title')}
            valueUnit={cnyUnit}
            valueDigits={2}
          />
        </div>
        <div className="space-y-2 border-t border-border/60 px-4 py-3">
          <div className="text-[11px] font-medium text-muted-foreground">
            {t('etfShares.coalPci.sourcesTitle')}
          </div>
          <ul className="space-y-1 text-[11px] text-muted-foreground/80">
            {sources.map((source) => (
              <li key={source.id} className="flex flex-wrap gap-x-1.5">
                <span>{source.name}</span>
                <span>· {source.cadence}</span>
                {source.start && (
                  <span>
                    · {t('etfShares.coalPci.since', { date: source.start })}
                  </span>
                )}
                {source.latest && (
                  <span>
                    · {t('etfShares.coalPci.latest', { date: source.latest })}
                  </span>
                )}
                {!source.latest && (
                  <span>· {t('etfShares.coalPci.noSourceData')}</span>
                )}
              </li>
            ))}
          </ul>
          <p className="text-[11px] text-muted-foreground/80">
            {t('etfShares.coalPci.caveat')}
          </p>
          {hasYoy && (
            <p className="text-[11px] text-muted-foreground/80">
              {t('etfShares.coalPci.yoyNote')}
            </p>
          )}
        </div>
      </section>
    </div>
  )
}

function GlobalCoalDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const newcastle = data.series.newcastle ?? []
  const rotterdam = data.series.rotterdam ?? []
  const cokingCoal = data.series.coking_coal ?? []
  const usdUnit = t('etfShares.globalCoal.units.usd')
  const cnyUnit = t('etfShares.globalCoal.units.cny')
  const metricLabel = (metric: MarginMetric) => {
    const key =
      GLOBAL_COAL_METRIC_KEYS[metric.id as keyof typeof GLOBAL_COAL_METRIC_KEYS]
    return key ? t(key) : metric.label ?? metric.id
  }
  const legend = data.metrics.map((metric) => ({
    code: metric.id,
    name: `${metricLabel(metric)} ${metric.axis === 'right' ? '(R)' : '(L)'}`,
    color: GLOBAL_COAL_METRIC_COLORS[metric.id] ?? '#64748b',
  }))
  const sources = data.sources ?? []

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        {data.metrics.map((metric) => (
          <MetricCard
            key={metric.id}
            metric={metric}
            label={metricLabel(metric)}
            unit={metric.id === 'coking_coal' ? cnyUnit : usdUnit}
            color={GLOBAL_COAL_METRIC_COLORS[metric.id] ?? '#64748b'}
            digits={2}
          />
        ))}
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: GLOBAL_COAL_METRIC_COLORS.newcastle }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.globalCoal.charts.title')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.globalCoal.charts.daily')}
          </span>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.globalCoal.charts.mixed')}
          </span>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
            <p className="text-[11px] text-muted-foreground/80">
              {t('etfShares.globalCoal.charts.hint')}
            </p>
            <ChartLegend items={legend} />
          </div>
          <DualAxisChart
            dates={data.dates}
            leftValues={newcastle}
            extraLeftValues={rotterdam}
            extraLeftLabel={t('etfShares.globalCoal.metrics.rotterdam')}
            extraLeftColor={GLOBAL_COAL_METRIC_COLORS.rotterdam}
            extraLeftUnit={usdUnit}
            extraLeftDigits={2}
            rightValues={cokingCoal}
            leftLabel={t('etfShares.globalCoal.axes.left')}
            rightLabel={t('etfShares.globalCoal.axes.right')}
            leftColor={GLOBAL_COAL_METRIC_COLORS.newcastle}
            rightColor={GLOBAL_COAL_METRIC_COLORS.coking_coal}
            emptyText={t('etfShares.globalCoal.charts.empty')}
            valueUnit=""
            leftUnit={usdUnit}
            rightUnit={cnyUnit}
            leftDigits={2}
            rightDigits={2}
            ariaLabel={t('etfShares.globalCoal.charts.title')}
          />
        </div>
        <div className="space-y-2 border-t border-border/60 px-4 py-3">
          <div className="text-[11px] font-medium text-muted-foreground">
            {t('etfShares.globalCoal.sourcesTitle')}
          </div>
          <ul className="space-y-1 text-[11px] text-muted-foreground/80">
            {sources.map((source) => (
              <li key={source.id} className="flex flex-wrap gap-x-1.5">
                <span>{source.name}</span>
                <span>· {source.cadence}</span>
                {source.start && (
                  <span>
                    · {t('etfShares.globalCoal.since', { date: source.start })}
                  </span>
                )}
                {source.latest && (
                  <span>
                    · {t('etfShares.globalCoal.latest', { date: source.latest })}
                  </span>
                )}
                {!source.latest && (
                  <span>· {t('etfShares.globalCoal.noSourceData')}</span>
                )}
              </li>
            ))}
          </ul>
          <p className="text-[11px] text-muted-foreground/80">
            {t('etfShares.globalCoal.caveat')}
          </p>
        </div>
      </section>
    </div>
  )
}

type CoalEditor = { mode: 'create' } | { mode: 'edit'; original: string }
interface YearOverlayPoint {
  day: string
  value: number
  axisIndex: number
  x: number
  y: number
}

function yearOverlayColor(index: number, total: number): string {
  if (total <= 1) return COAL_METRIC_COLORS.cci_5500
  const latest = YEAR_COLORS[YEAR_COLORS.length - 1]
  const offset = Math.max(0, YEAR_COLORS.length - total)
  if (offset === 0) {
    return index === total - 1 ? latest : YEAR_COLORS[index % (YEAR_COLORS.length - 1)]
  }
  return YEAR_COLORS[Math.min(YEAR_COLORS.length - 1, offset + index)]
}

function YearOverlayChart({
  dates,
  values,
  emptyText,
  unitLabel,
  valueUnit,
  ariaLabel,
}: {
  dates: string[]
  values: Array<number | null>
  emptyText: string
  unitLabel: string
  valueUnit: string
  ariaLabel: string
}) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)
  const model = useMemo(() => {
    const byYear = new Map<string, Array<{ day: string; value: number }>>()
    const axisSet = new Set<string>()
    dates.forEach((date, index) => {
      const value = values[index]
      if (typeof value !== 'number' || !Number.isFinite(value)) return
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return
      const year = date.slice(0, 4)
      const day = date.slice(5)
      axisSet.add(day)
      const rows = byYear.get(year)
      if (rows) rows.push({ day, value })
      else byYear.set(year, [{ day, value }])
    })
    if (axisSet.size === 0 || byYear.size === 0) return null
    const axis = [...axisSet].sort()
    const scale = buildScale(
      [...byYear.values()].flatMap((rows) => rows.map((row) => row.value)),
      5,
    )
    if (!scale) return null
    const innerWidth = CHART_WIDTH - CHART_PADDING.left - CHART_PADDING.right
    const innerHeight = CHART_HEIGHT - CHART_PADDING.top - CHART_PADDING.bottom
    const span = scale.max - scale.min || 1
    const xOf = (index: number) =>
      axis.length === 1
        ? CHART_PADDING.left + innerWidth / 2
        : CHART_PADDING.left + (index / (axis.length - 1)) * innerWidth
    const yOf = (value: number) =>
      CHART_PADDING.top + innerHeight - ((value - scale.min) / span) * innerHeight
    const indexByDay = new Map(axis.map((day, index) => [day, index]))
    const years = [...byYear.keys()].sort()
    const lines = years.map((year, lineIndex) => {
      const points: YearOverlayPoint[] = (byYear.get(year) ?? [])
        .sort((left, right) => left.day.localeCompare(right.day))
        .map((row) => {
          const axisIndex = indexByDay.get(row.day) ?? 0
          return {
            ...row,
            axisIndex,
            x: xOf(axisIndex),
            y: yOf(row.value),
          }
        })
      const path = points
        .map((point, pointIndex) => {
          const command = pointIndex === 0 ? 'M' : 'L'
          return `${command}${point.x.toFixed(2)},${point.y.toFixed(2)}`
        })
        .join(' ')
      return {
        year,
        color: yearOverlayColor(lineIndex, years.length),
        path,
        points,
        tail: points.length > 0 ? points[points.length - 1] : null,
      }
    })
    const tickIndexes = new Set<number>()
    ;['01', '03', '05', '07', '09', '11'].forEach((month) => {
      const index = axis.findIndex((day) => day.startsWith(`${month}-`))
      if (index >= 0) tickIndexes.add(index)
    })
    tickIndexes.add(axis.length - 1)
    const xTicks = [...tickIndexes]
      .sort((left, right) => left - right)
      .map((index, position, all) => {
        const anchor: 'start' | 'middle' | 'end' =
          position === 0 ? 'start' : position === all.length - 1 ? 'end' : 'middle'
        return { x: xOf(index), label: axis[index], anchor }
      })
    return { axis, scale, innerHeight, xOf, yOf, lines, xTicks }
  }, [dates, values])

  if (!model) {
    return (
      <div className="flex h-[220px] items-center justify-center text-[13px] text-muted-foreground">
        {emptyText}
      </div>
    )
  }

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width || model.axis.length === 0) return
    const svgX = ((event.clientX - rect.left) / rect.width) * CHART_WIDTH
    const innerWidth = CHART_WIDTH - CHART_PADDING.left - CHART_PADDING.right
    if (svgX < CHART_PADDING.left - 8 || svgX > CHART_PADDING.left + innerWidth + 8) {
      setHoverIndex(null)
      return
    }
    const ratio = Math.min(1, Math.max(0, (svgX - CHART_PADDING.left) / innerWidth))
    setHoverIndex(Math.round(ratio * Math.max(0, model.axis.length - 1)))
  }

  const hoverDay = hoverIndex == null ? null : model.axis[hoverIndex]
  const hoverX = hoverIndex == null ? null : model.xOf(hoverIndex)
  const hoveredValues: Array<{
    year: string
    color: string
    point: YearOverlayPoint
  }> =
    hoverIndex == null
      ? []
      : model.lines
          .map((line) => {
            const nearest = line.points.reduce<YearOverlayPoint | null>(
              (best, point) => {
                if (!best) return point
                return Math.abs(point.axisIndex - hoverIndex) <
                  Math.abs(best.axisIndex - hoverIndex)
                  ? point
                  : best
              },
              null,
            )
            return nearest && Math.abs(nearest.axisIndex - hoverIndex) <= 4
              ? { year: line.year, color: line.color, point: nearest }
              : null
          })
          .filter(
            (
              item,
            ): item is { year: string; color: string; point: YearOverlayPoint } =>
              item !== null,
          )
          .sort((left, right) => right.year.localeCompare(left.year))

  return (
    <div>
      <div className="mb-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 px-1 text-[11px]">
        {model.lines.map((line) => (
          <span key={line.year} className="flex items-center gap-1.5">
            <span
              className="inline-block h-[2px] w-4 rounded-full"
              style={{ backgroundColor: line.color }}
            />
            <span className="font-mono text-muted-foreground">{line.year}</span>
          </span>
        ))}
      </div>
      <div
        className="relative"
        onPointerMove={handlePointerMove}
        onPointerLeave={() => setHoverIndex(null)}
      >
        <svg
          viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
          className="h-auto w-full select-none"
          role="img"
          aria-label={ariaLabel}
        >
          {model.scale.ticks.map((tick) => (
            <g key={tick}>
              <line
                x1={CHART_PADDING.left}
                x2={CHART_WIDTH - CHART_PADDING.right}
                y1={model.yOf(tick)}
                y2={model.yOf(tick)}
                stroke="hsl(var(--border))"
                strokeWidth={0.5}
                strokeDasharray="2 4"
              />
              <text
                x={CHART_PADDING.left - 8}
                y={model.yOf(tick) + 3.5}
                textAnchor="end"
                fill="hsl(var(--muted-foreground))"
                fontSize={10}
              >
                {tickLabel(tick, model.scale.step)}
              </text>
            </g>
          ))}
          <text
            x={4}
            y={10}
            textAnchor="start"
            fill="hsl(var(--muted-foreground))"
            fontSize={9}
          >
            {unitLabel}
          </text>
          {model.lines.map((line, index) => (
            <g key={line.year}>
              <path
                d={line.path}
                fill="none"
                stroke={line.color}
                strokeWidth={index === model.lines.length - 1 ? 2.2 : 1.6}
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              {line.tail && (
                <circle
                  cx={line.tail.x}
                  cy={line.tail.y}
                  r={index === model.lines.length - 1 ? 2.8 : 2.2}
                  fill={line.color}
                />
              )}
            </g>
          ))}
          {model.xTicks.map((tick) => (
            <text
              key={tick.label}
              x={tick.x}
              y={CHART_HEIGHT - 10}
              textAnchor={tick.anchor}
              fill="hsl(var(--muted-foreground))"
              fontSize={10}
            >
              {tick.label}
            </text>
          ))}
          {hoverIndex != null && hoverX != null && (
            <>
              <line
                x1={hoverX}
                x2={hoverX}
                y1={CHART_PADDING.top}
                y2={CHART_PADDING.top + model.innerHeight}
                stroke="hsl(var(--muted-foreground))"
                strokeWidth={0.8}
                strokeDasharray="3 3"
                opacity={0.6}
              />
              {hoveredValues.map((item) => (
                <circle
                  key={item.year}
                  cx={item.point.x}
                  cy={item.point.y}
                  r={2.8}
                  fill={item.color}
                  stroke="hsl(var(--background))"
                  strokeWidth={1}
                />
              ))}
            </>
          )}
        </svg>
        {hoverDay != null && hoveredValues.length > 0 && (
          <div
            className="pointer-events-none absolute top-1 z-10 min-w-[150px] max-w-[240px] rounded-md border border-border bg-popover px-2.5 py-2 shadow-sm"
            style={{
              left: `${((hoverX ?? 0) / CHART_WIDTH) * 100}%`,
              transform:
                hoverX != null && hoverX > CHART_WIDTH * 0.62
                  ? 'translateX(-100%)'
                  : 'translateX(0)',
            }}
          >
            <div className="font-mono text-[11px] text-muted-foreground">{hoverDay}</div>
            <div className="mt-1 space-y-0.5">
              {hoveredValues.map((item) => (
                <div key={item.year} className="flex items-center gap-1.5 text-[11px]">
                  <span
                    className="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
                    style={{ backgroundColor: item.color }}
                  />
                  <span className="font-mono text-muted-foreground">{item.year}</span>
                  {item.point.day !== hoverDay && (
                    <span className="font-mono text-[10px] text-muted-foreground/60">
                      {item.point.day}
                    </span>
                  )}
                  <span className="ml-auto whitespace-nowrap font-mono font-medium text-foreground">
                    {formatValue(item.point.value, 0)}
                    {valueUnit ? ` ${valueUnit}` : ''}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

function CoalDashboard({
  data,
  onChanged,
}: {
  data: MetricsPayload
  onChanged: () => void
}) {
  const { t } = useTranslation(['configuration', 'common'])
  const { toast } = useToast()
  const dateFieldId = useId()
  const priceFieldId = useId()
  const unit = t('etfShares.coal.unit')
  const points = useMemo<CoalPoint[]>(() => {
    const values = data.series.cci_5500 ?? []
    const rows: CoalPoint[] = []
    data.dates.forEach((day, index) => {
      const value = values[index]
      if (typeof value === 'number' && Number.isFinite(value)) {
        rows.push({ date: day, price: value })
      }
    })
    return rows.reverse()
  }, [data])
  const [editor, setEditor] = useState<CoalEditor | null>(null)
  const [formDate, setFormDate] = useState('')
  const [formPrice, setFormPrice] = useState('')
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)
  const isEditing = editor?.mode === 'edit'

  const openCreate = () => {
    setEditor({ mode: 'create' })
    setFormDate(localDateString())
    setFormPrice('')
    setFormError('')
  }

  const openEdit = (point: CoalPoint) => {
    setEditor({ mode: 'edit', original: point.date })
    setFormDate(point.date)
    setFormPrice(String(Math.round(point.price)))
    setFormError('')
  }

  const closeEditor = () => {
    if (saving) return
    setEditor(null)
    setFormError('')
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!editor) return
    if (!/^\d{4}-\d{2}-\d{2}$/.test(formDate)) {
      setFormError(t('etfShares.coal.data.invalidDate'))
      return
    }
    const price = Number(formPrice.trim())
    if (!/^\d+$/.test(formPrice.trim()) || !Number.isFinite(price) || price <= 0) {
      setFormError(t('etfShares.coal.data.invalidPrice'))
      return
    }
    const duplicate = points.some(
      (point) =>
        point.date === formDate &&
        !(editor.mode === 'edit' && editor.original === formDate),
    )
    if (duplicate) {
      setFormError(t('etfShares.coal.data.dateExists'))
      return
    }
    setSaving(true)
    setFormError('')
    try {
      if (editor.mode === 'edit') {
        await etfSharesApi.updateCoalPoint(editor.original, { date: formDate, price })
        toast(t('etfShares.coal.data.updated'), 'success')
      } else {
        await etfSharesApi.createCoalPoint({ date: formDate, price })
        toast(t('etfShares.coal.data.created'), 'success')
      }
      setSaving(false)
      setEditor(null)
      onChanged()
    } catch (error) {
      setSaving(false)
      setFormError(
        error instanceof Error
          ? error.message
          : t('etfShares.coal.data.saveFailed'),
      )
    }
  }

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-1 gap-2.5 sm:max-w-xs">
        {data.metrics.map((metric) => {
          const key = COAL_METRIC_KEYS[metric.id as keyof typeof COAL_METRIC_KEYS]
          return (
            <MetricCard
              key={metric.id}
              metric={metric}
              label={key ? t(key) : metric.id}
              unit={unit}
              color={COAL_METRIC_COLORS[metric.id] ?? COAL_METRIC_COLORS.cci_5500}
              digits={0}
            />
          )
        })}
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: COAL_METRIC_COLORS.cci_5500 }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.coal.charts.cciTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.coal.charts.daily')}
          </span>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.coal.charts.overlay')}
          </span>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <p className="mb-2 px-1 text-[11px] text-muted-foreground/80">
            {t('etfShares.coal.charts.overlayHint')}
          </p>
          <YearOverlayChart
            dates={data.dates}
            values={data.series.cci_5500 ?? []}
            emptyText={t('etfShares.coal.charts.empty')}
            unitLabel={t('etfShares.coal.charts.yUnit')}
            valueUnit={unit}
            ariaLabel={t('etfShares.coal.charts.overlayAria')}
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: COAL_METRIC_COLORS.cci_5500 }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.coal.data.title')}
          </h2>
          <Badge variant="secondary" className="text-[10px]">
            {t('etfShares.coal.data.count', { count: points.length })}
          </Badge>
          <Button
            variant="outline"
            size="sm"
            className="ml-auto h-7 px-2 text-[11px]"
            onClick={openCreate}
          >
            <Plus className="h-3.5 w-3.5" />
            {t('etfShares.coal.data.add')}
          </Button>
        </div>
        {points.length === 0 ? (
          <p className="px-4 py-6 text-center text-[12px] text-muted-foreground">
            {t('etfShares.coal.data.empty')}
          </p>
        ) : (
          <div className="max-h-[340px] overflow-auto scrollbar">
            <table className="w-full text-[12px]">
              <thead className="sticky top-0 z-10 bg-card text-left text-[11px] text-muted-foreground">
                <tr className="border-b border-border/60">
                  <th className="px-4 py-2 font-medium">
                    {t('etfShares.coal.data.date')}
                  </th>
                  <th className="px-4 py-2 text-right font-medium">
                    {t('etfShares.coal.data.price', { unit })}
                  </th>
                  <th className="w-20 px-3 py-2 text-right font-medium">
                    {t('etfShares.coal.data.actions')}
                  </th>
                </tr>
              </thead>
              <tbody>
                {points.map((point) => (
                  <tr
                    key={point.date}
                    className="border-b border-border/40 last:border-0 hover:bg-accent/20"
                  >
                    <td className="px-4 py-1.5 font-mono">{point.date}</td>
                    <td className="px-4 py-1.5 text-right font-mono">
                      {formatValue(point.price, 0)}
                    </td>
                    <td className="px-3 py-1.5 text-right">
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-7 px-2 text-[11px]"
                        onClick={() => openEdit(point)}
                      >
                        <Pencil className="h-3 w-3" />
                        {t('common:actions.edit')}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="space-y-1.5 border-t border-border/60 px-4 py-2.5 text-[11px] text-muted-foreground/80">
          <p>{t('etfShares.coal.data.hint')}</p>
          {data.storage && (
            <div className="space-y-1 rounded-lg bg-muted/40 px-2.5 py-2">
              <p className="flex items-start gap-1.5">
                <Database className="mt-0.5 h-3 w-3 shrink-0" />
                <span className="break-all">
                  {t('etfShares.coal.data.storage', {
                    database: data.storage.database,
                    table: data.storage.table,
                  })}
                </span>
              </p>
              <p className="break-all pl-[18px] text-muted-foreground/70">
                {t('etfShares.coal.data.seedFile', {
                  path: data.storage.seed,
                })}
              </p>
            </div>
          )}
        </div>
      </section>

      <p className="px-1 text-[11px] text-muted-foreground/80">
        {t('etfShares.coal.caveat')}
      </p>

      <Dialog
        open={editor !== null}
        onOpenChange={(open) => {
          if (!open) closeEditor()
        }}
      >
        <DialogContent className="sm:max-w-[420px]">
          <DialogHeader>
            <DialogTitle>
              {isEditing
                ? t('etfShares.coal.data.editTitle')
                : t('etfShares.coal.data.addTitle')}
            </DialogTitle>
            <DialogDescription>
              {isEditing
                ? t('etfShares.coal.data.editHint')
                : t('etfShares.coal.data.addHint')}
            </DialogDescription>
          </DialogHeader>
          <form
            className="space-y-3"
            onSubmit={(event) => {
              void submit(event)
            }}
          >
            <div className="space-y-1.5">
              <Label htmlFor={dateFieldId}>
                {t('etfShares.coal.data.dateLabel')}
              </Label>
              <Input
                id={dateFieldId}
                type="date"
                value={formDate}
                onChange={(event) => {
                  setFormDate(event.target.value)
                  setFormError('')
                }}
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor={priceFieldId}>
                {t('etfShares.coal.data.priceLabel', { unit })}
              </Label>
              <Input
                id={priceFieldId}
                type="number"
                min={1}
                step={1}
                inputMode="numeric"
                value={formPrice}
                onChange={(event) => {
                  setFormPrice(event.target.value)
                  setFormError('')
                }}
                required
              />
            </div>
            {formError && (
              <p role="alert" className="text-[12px] text-red-500">
                {formError}
              </p>
            )}
            <div className="flex justify-end gap-2 pt-1">
              <Button
                type="button"
                variant="outline"
                onClick={closeEditor}
                disabled={saving}
              >
                {t('common:actions.cancel')}
              </Button>
              <Button type="submit" disabled={saving}>
                {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                {saving
                  ? t('etfShares.coal.data.saving')
                  : t('common:actions.save')}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}

function CoalMonthlyDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const output = data.series.coal_output ?? []
  const profit = data.series.coal_profit ?? []
  const perTon = data.series.coal_profit_per_ton ?? []
  const perTonCum = data.series.coal_profit_per_ton_cum ?? []
  const outputUnit = t('etfShares.coalMonthly.units.output')
  const perTonUnit = t('etfShares.coalMonthly.units.perTon')
  const profitUnit = t('etfShares.coalMonthly.units.profit')
  const monthLabel = (month: string) =>
    month.endsWith('-02')
      ? t('etfShares.coalMonthly.combined', { month })
      : month
  const rows = data.dates
    .map((month, index) => ({
      month,
      output: output[index] ?? null,
      profit: profit[index] ?? null,
      perTon: perTon[index] ?? null,
      perTonCum: perTonCum[index] ?? null,
    }))
    .reverse()
  const unitByMetric: Record<string, string> = {
    coal_output: outputUnit,
    coal_profit_per_ton: perTonUnit,
    coal_profit: profitUnit,
  }
  const digitsByMetric: Record<string, number> = {
    coal_output: 0,
    coal_profit_per_ton: 1,
    coal_profit: 1,
  }
  const cumSeries: ChartSeries[] = [
    {
      code: 'coal_profit_per_ton_cum',
      name: t('etfShares.coalMonthly.legend.perTonCum'),
      color: COAL_MONTHLY_METRIC_COLORS.coal_profit_per_ton,
      values: perTonCum,
      filled: true,
    },
  ]

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        {data.metrics.map((metric) => {
          const key =
            COAL_MONTHLY_METRIC_KEYS[
              metric.id as keyof typeof COAL_MONTHLY_METRIC_KEYS
            ]
          return (
            <MetricCard
              key={metric.id}
              metric={metric}
              label={key ? t(key) : metric.id}
              unit={unitByMetric[metric.id] ?? ''}
              color={COAL_MONTHLY_METRIC_COLORS[metric.id] ?? '#64748b'}
              digits={digitsByMetric[metric.id] ?? 0}
            />
          )
        })}
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: COAL_MONTHLY_METRIC_COLORS.coal_output }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.coalMonthly.charts.title')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.coalMonthly.charts.monthly')}
          </span>
          <div className="ml-auto flex items-center gap-3 text-[11px] text-muted-foreground">
            <span className="flex items-center gap-1.5">
              <span
                className="inline-block h-1.5 w-1.5 rounded-full"
                style={{ backgroundColor: COAL_MONTHLY_METRIC_COLORS.coal_output }}
              />
              {t('etfShares.coalMonthly.legend.output')}
            </span>
            <span className="flex items-center gap-1.5">
              <span
                className="inline-block h-1.5 w-1.5 rounded-full"
                style={{
                  backgroundColor: COAL_MONTHLY_METRIC_COLORS.coal_profit_per_ton,
                }}
              />
              {t('etfShares.coalMonthly.legend.perTon')}
            </span>
          </div>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <p className="mb-2 px-1 text-[11px] text-muted-foreground/80">
            {t('etfShares.coalMonthly.charts.hint')}
          </p>
          <DualAxisChart
            dates={data.dates}
            leftValues={output}
            rightValues={perTon}
            leftLabel={t('etfShares.coalMonthly.legend.output')}
            rightLabel={t('etfShares.coalMonthly.legend.perTon')}
            leftColor={COAL_MONTHLY_METRIC_COLORS.coal_output}
            rightColor={COAL_MONTHLY_METRIC_COLORS.coal_profit_per_ton}
            emptyText={t('etfShares.coalMonthly.charts.empty')}
            valueUnit=""
            leftUnit={outputUnit}
            rightUnit={perTonUnit}
            leftDigits={0}
            rightDigits={1}
            ariaLabel={t('etfShares.coalMonthly.charts.title')}
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: COAL_MONTHLY_METRIC_COLORS.coal_profit_per_ton }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.coalMonthly.charts.cumTitle')}
          </h2>
          <span className="ml-auto text-[11px] text-muted-foreground">
            {t('etfShares.coalMonthly.charts.cumHint')}
          </span>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <ShareChart
            dates={data.dates}
            series={cumSeries}
            emptyText={t('etfShares.coalMonthly.charts.empty')}
            unitLabel={t('etfShares.coalMonthly.charts.cumYUnit')}
            valueUnit={perTonUnit}
            valueDigits={1}
            ariaLabel={t('etfShares.coalMonthly.charts.cumTitle')}
            labelByName
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.coalMonthly.data.title')}
          </h2>
          <Badge variant="secondary" className="text-[10px]">
            {t('etfShares.coalMonthly.data.count', { count: rows.length })}
          </Badge>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        {rows.length === 0 ? (
          <p className="px-4 py-6 text-center text-[12px] text-muted-foreground">
            {t('etfShares.coalMonthly.data.empty')}
          </p>
        ) : (
          <div className="max-h-[360px] overflow-auto scrollbar">
            <table className="w-full min-w-[560px] text-[12px]">
              <thead className="sticky top-0 z-10 bg-card text-left text-[11px] text-muted-foreground">
                <tr className="border-b border-border/60">
                  <th className="px-4 py-2 font-medium">
                    {t('etfShares.coalMonthly.data.month')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.coalMonthly.data.output')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.coalMonthly.data.profit')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.coalMonthly.data.perTon')}
                  </th>
                  <th className="px-4 py-2 text-right font-medium">
                    {t('etfShares.coalMonthly.data.perTonCum')}
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr
                    key={row.month}
                    className="border-b border-border/40 last:border-0 hover:bg-accent/20"
                  >
                    <td className="whitespace-nowrap px-4 py-1.5 font-mono">
                      {monthLabel(row.month)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono">
                      {formatValue(row.output, 0)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono">
                      {formatValue(row.profit, 1)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono">
                      {formatValue(row.perTon, 1)}
                    </td>
                    <td className="px-4 py-1.5 text-right font-mono">
                      {formatValue(row.perTonCum, 1)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data.storage && (
          <div className="space-y-1 border-t border-border/60 bg-muted/30 px-4 py-2.5 text-[11px] text-muted-foreground/80">
            <p className="flex items-start gap-1.5">
              <Database className="mt-0.5 h-3 w-3 shrink-0" />
              <span className="break-all">
                {t('etfShares.coalMonthly.data.storage', {
                  database: data.storage.database,
                  table: data.storage.table,
                })}
              </span>
            </p>
            <p className="break-all pl-[18px] text-muted-foreground/70">
              {t('etfShares.coalMonthly.data.seedFile', {
                path: data.storage.seed,
              })}
            </p>
          </div>
        )}
      </section>

      <p className="px-1 text-[11px] text-muted-foreground/80">
        {t('etfShares.coalMonthly.caveat')}
      </p>
    </div>
  )
}

function CoalPowerProfitDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const coal = data.series.coal_profit ?? []
  const power = data.series.power_profit ?? []
  const coalCum = data.series.coal_profit_cum ?? []
  const powerCum = data.series.power_profit_cum ?? []
  const profitUnit = t('etfShares.coalPowerProfit.units.profit')
  const monthLabel = (month: string) =>
    month.endsWith('-02')
      ? t('etfShares.coalPowerProfit.combined', { month })
      : month
  const rows = data.dates
    .map((month, index) => ({
      month,
      coal: coal[index] ?? null,
      power: power[index] ?? null,
      coalCum: coalCum[index] ?? null,
      powerCum: powerCum[index] ?? null,
    }))
    .reverse()
  const unitByMetric: Record<string, string> = {
    coal_profit: profitUnit,
    power_profit: profitUnit,
    industry_profit_total: profitUnit,
  }
  const latestYear = data.dates.length
    ? data.dates[data.dates.length - 1].slice(0, 4)
    : ''
  const priorYear = latestYear ? String(Number(latestYear) - 1) : ''
  const monthAxis = Array.from({ length: 12 }, (_, index) =>
    String(index + 1).padStart(2, '0'),
  )
  const byMonth = (values: Array<number | null>, year: string) => {
    const map = new Map<number, number>()
    data.dates.forEach((date, index) => {
      if (!date.startsWith(`${year}-`)) return
      const value = values[index]
      if (typeof value === 'number' && Number.isFinite(value)) {
        map.set(Number(date.slice(5, 7)), value)
      }
    })
    return monthAxis.map((month) => map.get(Number(month)) ?? null)
  }
  const monthlySeries: ChartSeries[] = [
    {
      code: `coal_${priorYear}`,
      name: `${t('etfShares.coalPowerProfit.legend.coalShort')} ${priorYear}`,
      color: COAL_POWER_METRIC_COLORS.coal_profit,
      dashed: true,
      values: byMonth(coal, priorYear),
    },
    {
      code: `coal_${latestYear}`,
      name: `${t('etfShares.coalPowerProfit.legend.coalShort')} ${latestYear}`,
      color: COAL_POWER_METRIC_COLORS.coal_profit,
      values: byMonth(coal, latestYear),
    },
    {
      code: `power_${priorYear}`,
      name: `${t('etfShares.coalPowerProfit.legend.powerShort')} ${priorYear}`,
      color: COAL_POWER_METRIC_COLORS.power_profit,
      dashed: true,
      values: byMonth(power, priorYear),
    },
    {
      code: `power_${latestYear}`,
      name: `${t('etfShares.coalPowerProfit.legend.powerShort')} ${latestYear}`,
      color: COAL_POWER_METRIC_COLORS.power_profit,
      values: byMonth(power, latestYear),
    },
  ]
  const chartHeader = (
    title: string,
    hint: string,
    accent: string,
    series: ChartSeries[],
  ) => (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
      <span className="h-4 w-1 rounded" style={{ backgroundColor: accent }} />
      <h2 className="text-[13px] font-semibold">{title}</h2>
      <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
        {t('etfShares.coalPowerProfit.charts.monthly')}
      </span>
      <div className="ml-auto flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted-foreground">
        {series.map((item) => (
          <span key={item.code} className="flex items-center gap-1.5">
            <span
              className="inline-block w-4 shrink-0"
              style={{
                borderTop: `2px ${item.dashed ? 'dashed' : 'solid'} ${item.color}`,
              }}
            />
            {item.name}
          </span>
        ))}
      </div>
      <p className="w-full text-[11px] text-muted-foreground/80">{hint}</p>
    </div>
  )

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        {data.metrics.map((metric) => {
          const key =
            COAL_POWER_METRIC_KEYS[
              metric.id as keyof typeof COAL_POWER_METRIC_KEYS
            ]
          return (
            <MetricCard
              key={metric.id}
              metric={metric}
              label={key ? t(key) : metric.id}
              unit={unitByMetric[metric.id] ?? ''}
              color={COAL_POWER_METRIC_COLORS[metric.id] ?? '#64748b'}
              digits={1}
            />
          )
        })}
      </section>

      <section className="card overflow-hidden">
        {chartHeader(
          t('etfShares.coalPowerProfit.charts.title'),
          t('etfShares.coalPowerProfit.charts.hint', {
            prior: priorYear,
            latest: latestYear,
          }),
          COAL_POWER_METRIC_COLORS.coal_profit,
          monthlySeries,
        )}
        <div className="px-2 pb-2 pt-3 md:px-4">
          <ShareChart
            dates={monthAxis}
            series={monthlySeries}
            emptyText={t('etfShares.coalPowerProfit.charts.empty')}
            unitLabel={t('etfShares.coalPowerProfit.charts.monthlyYUnit')}
            valueUnit={profitUnit}
            valueDigits={1}
            ariaLabel={t('etfShares.coalPowerProfit.charts.title')}
            labelByName
            zeroBased
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.coalPowerProfit.data.title')}
          </h2>
          <Badge variant="secondary" className="text-[10px]">
            {t('etfShares.coalPowerProfit.data.count', { count: rows.length })}
          </Badge>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        {rows.length === 0 ? (
          <p className="px-4 py-6 text-center text-[12px] text-muted-foreground">
            {t('etfShares.coalPowerProfit.data.empty')}
          </p>
        ) : (
          <div className="max-h-[360px] overflow-auto scrollbar">
            <table className="w-full min-w-[640px] text-[12px]">
              <thead className="sticky top-0 z-10 bg-card text-left text-[11px] text-muted-foreground">
                <tr className="border-b border-border/60">
                  <th className="px-4 py-2 font-medium">
                    {t('etfShares.coalPowerProfit.data.month')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.coalPowerProfit.data.coal')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.coalPowerProfit.data.power')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.coalPowerProfit.data.coalCum')}
                  </th>
                  <th className="px-4 py-2 text-right font-medium">
                    {t('etfShares.coalPowerProfit.data.powerCum')}
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr
                    key={row.month}
                    className="border-b border-border/40 last:border-0 hover:bg-accent/20"
                  >
                    <td className="whitespace-nowrap px-4 py-1.5 font-mono">
                      {monthLabel(row.month)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono">
                      {formatValue(row.coal, 1)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono">
                      {formatValue(row.power, 1)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono">
                      {formatValue(row.coalCum, 1)}
                    </td>
                    <td className="px-4 py-1.5 text-right font-mono">
                      {formatValue(row.powerCum, 1)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data.storage && (
          <div className="space-y-1 border-t border-border/60 bg-muted/30 px-4 py-2.5 text-[11px] text-muted-foreground/80">
            <p className="flex items-start gap-1.5">
              <Database className="mt-0.5 h-3 w-3 shrink-0" />
              <span className="break-all">
                {t('etfShares.coalPowerProfit.data.storage', {
                  database: data.storage.database,
                  table: data.storage.table,
                })}
              </span>
            </p>
            <p className="break-all pl-[18px] text-muted-foreground/70">
              {t('etfShares.coalPowerProfit.data.seedFile', {
                path: data.storage.seed,
              })}
            </p>
          </div>
        )}
      </section>

      <p className="px-1 text-[11px] text-muted-foreground/80">
        {t('etfShares.coalPowerProfit.caveat')}
      </p>
    </div>
  )
}

const COAL_LTC_METRIC_COLORS: Record<string, string> = {
  ltc_5500: '#9a3412',
  ltc_5000: '#0ea5e9',
  ltc_4500: '#f59e0b',
}
const COAL_LTC_METRIC_KEYS = {
  ltc_5500: 'etfShares.coalLtc.metrics.ltc_5500',
  ltc_5000: 'etfShares.coalLtc.metrics.ltc_5000',
  ltc_4500: 'etfShares.coalLtc.metrics.ltc_4500',
} as const
const COAL_LTC_CALORIFIC = ['ltc_5500', 'ltc_5000', 'ltc_4500'] as const
const COAL_LTC_CALORIFIC_KEYS = {
  ltc_5500: 'etfShares.coalLtc.calorific.ltc_5500',
  ltc_5000: 'etfShares.coalLtc.calorific.ltc_5000',
  ltc_4500: 'etfShares.coalLtc.calorific.ltc_4500',
} as const

function CoalLtcDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const [calorific, setCalorific] =
    useState<(typeof COAL_LTC_CALORIFIC)[number]>('ltc_5500')
  const priceUnit = t('etfShares.coalLtc.units.price')
  const monthAxis = Array.from({ length: 12 }, (_, index) =>
    String(index + 1).padStart(2, '0'),
  )
  const latestYear = data.dates.length
    ? data.dates[data.dates.length - 1].slice(0, 4)
    : ''
  const priorYear = latestYear ? String(Number(latestYear) - 1) : ''
  const selected = data.series[calorific] ?? []
  const byMonth = (year: string): Array<number | null> => {
    const map = new Map<number, number>()
    data.dates.forEach((month, index) => {
      if (!month.startsWith(`${year}-`)) return
      const value = selected[index]
      if (typeof value === 'number' && Number.isFinite(value)) {
        map.set(Number(month.slice(5, 7)), value)
      }
    })
    return monthAxis.map((month) => map.get(Number(month)) ?? null)
  }
  const calorificLabel = t(COAL_LTC_CALORIFIC_KEYS[calorific])
  const overlaySeries: ChartSeries[] = [
    {
      code: `prior_${priorYear}`,
      name: `${calorificLabel} ${priorYear}`,
      color: COAL_LTC_METRIC_COLORS[calorific],
      dashed: true,
      values: byMonth(priorYear),
    },
    {
      code: `latest_${latestYear}`,
      name: `${calorificLabel} ${latestYear}`,
      color: COAL_LTC_METRIC_COLORS[calorific],
      values: byMonth(latestYear),
    },
  ]
  const price5500 = data.series.ltc_5500 ?? []
  const rows = data.dates
    .map((month, index) => {
      const previous = index > 0 ? price5500[index - 1] : null
      const latest = price5500[index]
      return {
        month,
        price5500: latest ?? null,
        price5000: data.series.ltc_5000?.[index] ?? null,
        price4500: data.series.ltc_4500?.[index] ?? null,
        delta:
          typeof latest === 'number' && typeof previous === 'number'
            ? latest - previous
            : null,
      }
    })
    .reverse()
    .slice(0, 36)

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <div className="inline-flex items-center rounded-lg border border-border/60 p-0.5 text-[11px]">
          {COAL_LTC_CALORIFIC.map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => setCalorific(item)}
              className={`rounded-md px-2.5 py-1 transition-colors ${
                calorific === item
                  ? 'bg-accent/70 font-medium text-foreground'
                  : 'text-muted-foreground'
              }`}
            >
              {t(COAL_LTC_CALORIFIC_KEYS[item])}
            </button>
          ))}
        </div>
        <span className="text-[11px] text-muted-foreground/80">
          {t('etfShares.coalLtc.calorificHint')}
        </span>
      </div>

      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        {data.metrics.map((metric) => {
          const key =
            COAL_LTC_METRIC_KEYS[
              metric.id as keyof typeof COAL_LTC_METRIC_KEYS
            ]
          return (
            <MetricCard
              key={metric.id}
              metric={metric}
              label={key ? t(key) : metric.id}
              unit={priceUnit}
              color={COAL_LTC_METRIC_COLORS[metric.id] ?? '#64748b'}
              digits={0}
              deltaLabel={t('etfShares.coalLtc.deltaLabel')}
            />
          )
        })}
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: COAL_LTC_METRIC_COLORS[calorific] }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.coalLtc.charts.title')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.coalLtc.charts.monthly')}
          </span>
          <div className="ml-auto flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted-foreground">
            {overlaySeries.map((item) => (
              <span key={item.code} className="flex items-center gap-1.5">
                <span
                  className="inline-block w-4 shrink-0"
                  style={{
                    borderTop: `2px ${item.dashed ? 'dashed' : 'solid'} ${item.color}`,
                  }}
                />
                {item.name}
              </span>
            ))}
          </div>
          <p className="w-full text-[11px] text-muted-foreground/80">
            {t('etfShares.coalLtc.charts.hint', {
              latest: latestYear,
              prior: priorYear,
            })}
          </p>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <ShareChart
            dates={monthAxis}
            series={overlaySeries}
            emptyText={t('etfShares.coalLtc.charts.empty')}
            unitLabel={t('etfShares.coalLtc.charts.yUnit')}
            valueUnit={priceUnit}
            valueDigits={0}
            ariaLabel={t('etfShares.coalLtc.charts.title')}
            labelByName
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.coalLtc.data.title')}
          </h2>
          <Badge variant="secondary" className="text-[10px]">
            {t('etfShares.coalLtc.data.count', { count: data.dates.length })}
          </Badge>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        {rows.length === 0 ? (
          <p className="px-4 py-6 text-center text-[12px] text-muted-foreground">
            {t('etfShares.coalLtc.data.empty')}
          </p>
        ) : (
          <div className="max-h-[360px] overflow-auto scrollbar">
            <table className="w-full min-w-[560px] text-[12px]">
              <thead className="sticky top-0 z-10 bg-card text-left text-[11px] text-muted-foreground">
                <tr className="border-b border-border/60">
                  <th className="px-4 py-2 font-medium">
                    {t('etfShares.coalLtc.data.month')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.coalLtc.data.price5500')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.coalLtc.data.delta')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.coalLtc.data.price5000')}
                  </th>
                  <th className="px-4 py-2 text-right font-medium">
                    {t('etfShares.coalLtc.data.price4500')}
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr
                    key={row.month}
                    className="border-b border-border/40 last:border-0 hover:bg-accent/20"
                  >
                    <td className="whitespace-nowrap px-4 py-1.5 font-mono">
                      {row.month}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono">
                      {formatValue(row.price5500, 0)}
                    </td>
                    <td
                      className={`px-3 py-1.5 text-right font-mono ${marketSignTextClass(row.delta)}`}
                    >
                      {formatDelta(row.delta, 0)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono">
                      {formatValue(row.price5000, 0)}
                    </td>
                    <td className="px-4 py-1.5 text-right font-mono">
                      {formatValue(row.price4500, 0)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="space-y-1 border-t border-border/60 bg-muted/30 px-4 py-2.5 text-[11px] text-muted-foreground/80">
          {data.storage && (
            <>
              <p className="flex items-start gap-1.5">
                <Database className="mt-0.5 h-3 w-3 shrink-0" />
                <span className="break-all">
                  {t('etfShares.coalLtc.data.storage', {
                    database: data.storage.database,
                    table: data.storage.table,
                  })}
                </span>
              </p>
              <p className="break-all pl-[18px] text-muted-foreground/70">
                {t('etfShares.coalLtc.data.seedFile', {
                  path: data.storage.seed,
                })}
              </p>
            </>
          )}
        </div>
      </section>

      <p className="px-1 text-[11px] text-muted-foreground/80">
        {t('etfShares.coalLtc.sourceLabel')}：
        <a
          className="underline underline-offset-2 hover:text-foreground"
          href={data.source?.url}
          target="_blank"
          rel="noreferrer"
        >
          {data.source?.name}
        </a>
        {' · '}
        {data.source?.cadence}
      </p>

      <p className="px-1 text-[11px] text-muted-foreground/80">
        {t('etfShares.coalLtc.caveat')}
      </p>
    </div>
  )
}

function AutoSalesDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const [scope, setScope] = useState<'narrow' | 'wide'>('narrow')
  const volumeUnit = t('etfShares.autoSales.units.volume')
  const fields = ['production', 'wholesale', 'retail', 'export'] as const
  const monthAxis = Array.from({ length: 12 }, (_, index) =>
    String(index + 1).padStart(2, '0'),
  )
  const latestYear = data.dates.length
    ? data.dates[data.dates.length - 1].slice(0, 4)
    : ''
  const priorYear = latestYear ? String(Number(latestYear) - 1) : ''
  const currentMonths = data.dates.filter((date) =>
    date.startsWith(`${latestYear}-`),
  )
  const latestMonth = currentMonths.length
    ? currentMonths[currentMonths.length - 1]
    : null
  const seriesOf = (field: (typeof fields)[number]) =>
    data.series[`${scope}_${field}`] ?? []
  const valuesAt = (field: (typeof fields)[number], month: string | null) => {
    if (!month) return null
    const index = data.dates.indexOf(month)
    return index >= 0 ? seriesOf(field)[index] ?? null : null
  }
  const byMonth = (
    field: (typeof fields)[number],
    year: string,
  ): Array<number | null> => {
    const map = new Map<number, number>()
    const values = seriesOf(field)
    data.dates.forEach((date, index) => {
      if (!date.startsWith(`${year}-`)) return
      const value = values[index]
      if (typeof value === 'number' && Number.isFinite(value)) {
        map.set(Number(date.slice(5, 7)), value)
      }
    })
    return monthAxis.map((month) => map.get(Number(month)) ?? null)
  }
  const yoyOf = (field: (typeof fields)[number], month: string) => {
    const latest = valuesAt(field, month)
    const prior = valuesAt(field, `${priorYear}-${month.slice(5)}`)
    return latest !== null && prior !== null && prior !== 0
      ? ((latest - prior) / prior) * 100
      : null
  }
  const tableRows = currentMonths
    .slice()
    .reverse()
    .map((month) => ({
      month,
      production: valuesAt('production', month),
      wholesale: valuesAt('wholesale', month),
      retail: valuesAt('retail', month),
      export: valuesAt('export', month),
      productionYoy: yoyOf('production', month),
      wholesaleYoy: yoyOf('wholesale', month),
    }))
  const overlaySeries = (
    field: 'production' | 'wholesale',
  ): ChartSeries[] => {
    const color = AUTO_SALES_METRIC_COLORS[field]
    const label = t(AUTO_SALES_METRIC_KEYS[field])
    return [
      {
        code: `${field}_${priorYear}`,
        name: `${label} ${priorYear}`,
        color,
        dashed: true,
        values: byMonth(field, priorYear),
      },
      {
        code: `${field}_${latestYear}`,
        name: `${label} ${latestYear}`,
        color,
        values: byMonth(field, latestYear),
      },
    ]
  }
  const chartHeader = (
    title: string,
    accent: string,
    series: ChartSeries[],
  ) => (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
      <span className="h-4 w-1 rounded" style={{ backgroundColor: accent }} />
      <h2 className="text-[13px] font-semibold">{title}</h2>
      <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
        {t('etfShares.autoSales.charts.monthly')}
      </span>
      <div className="ml-auto flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted-foreground">
        {series.map((item) => (
          <span key={item.code} className="flex items-center gap-1.5">
            <span
              className="inline-block w-4 shrink-0"
              style={{
                borderTop: `2px ${item.dashed ? 'dashed' : 'solid'} ${item.color}`,
              }}
            />
            {item.name}
          </span>
        ))}
      </div>
      <p className="w-full text-[11px] text-muted-foreground/80">
        {t('etfShares.autoSales.charts.hint', {
          latest: latestYear,
          prior: priorYear,
        })}
      </p>
    </div>
  )

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <div className="inline-flex items-center rounded-lg border border-border/60 p-0.5 text-[11px]">
          {(['narrow', 'wide'] as const).map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => setScope(item)}
              className={`rounded-md px-2.5 py-1 transition-colors ${
                scope === item
                  ? 'bg-accent/70 font-medium text-foreground'
                  : 'text-muted-foreground'
              }`}
            >
              {t(`etfShares.autoSales.scopes.${item}`)}
            </button>
          ))}
        </div>
        <span className="text-[11px] text-muted-foreground/80">
          {t('etfShares.autoSales.scopeHint')}
        </span>
        {latestMonth && (
          <span className="ml-auto font-mono text-[11px] text-muted-foreground">
            {latestMonth}
          </span>
        )}
      </div>

      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {fields.map((field) => {
          const latest = valuesAt(field, latestMonth)
          const prior = valuesAt(
            field,
            latestMonth ? `${priorYear}-${latestMonth.slice(5)}` : null,
          )
          const yoy =
            latest !== null && prior !== null && prior !== 0
              ? ((latest - prior) / prior) * 100
              : null
          const color = AUTO_SALES_METRIC_COLORS[field]
          return (
            <div
              key={field}
              className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3"
            >
              <span
                className="absolute inset-y-0 left-0 w-0.5"
                style={{ backgroundColor: color }}
              />
              <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                <span
                  className="h-2.5 w-1 rounded-sm"
                  style={{ backgroundColor: color }}
                />
                <span className="truncate">
                  {t(AUTO_SALES_METRIC_KEYS[field])}
                </span>
              </div>
              <div className="mt-1.5 flex items-baseline gap-1">
                <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
                  {formatValue(latest, 1)}
                </span>
                <span className="shrink-0 text-[10px] text-muted-foreground">
                  {volumeUnit}
                </span>
              </div>
              <div className="mt-1.5 flex items-center justify-between gap-1 text-[10px] text-muted-foreground">
                <span className="truncate">
                  {t('etfShares.autoSales.priorLabel', {
                    value: formatValue(prior, 1),
                  })}
                </span>
                <span className={`font-mono ${marketSignTextClass(yoy)}`}>
                  {t('etfShares.autoSales.yoyLabel')} {formatPercent(yoy)}
                </span>
              </div>
            </div>
          )
        })}
      </section>

      {(['production', 'wholesale'] as const).map((field) => {
        const series = overlaySeries(field)
        const title = t(
          field === 'production'
            ? 'etfShares.autoSales.charts.productionTitle'
            : 'etfShares.autoSales.charts.wholesaleTitle',
        )
        return (
          <section key={field} className="card overflow-hidden">
            {chartHeader(title, AUTO_SALES_METRIC_COLORS[field], series)}
            <div className="px-2 pb-2 pt-3 md:px-4">
              <ShareChart
                dates={monthAxis}
                series={series}
                emptyText={t('etfShares.autoSales.charts.empty')}
                unitLabel={t('etfShares.autoSales.charts.yUnit')}
                valueUnit={volumeUnit}
                valueDigits={1}
                ariaLabel={title}
                labelByName
                zeroBased
              />
            </div>
          </section>
        )
      })}

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.autoSales.data.title', {
              scope: t(`etfShares.autoSales.scopes.${scope}`),
            })}
          </h2>
          <Badge variant="secondary" className="text-[10px]">
            {t('etfShares.autoSales.data.count', { count: tableRows.length })}
          </Badge>
          <span className="ml-auto text-[11px] text-muted-foreground/80">
            {t('etfShares.autoSales.data.hint')}
          </span>
        </div>
        {tableRows.length === 0 ? (
          <p className="px-4 py-6 text-center text-[12px] text-muted-foreground">
            {t('etfShares.autoSales.data.empty')}
          </p>
        ) : (
          <div className="max-h-[360px] overflow-auto scrollbar">
            <table className="w-full min-w-[760px] text-[12px]">
              <thead className="sticky top-0 z-10 bg-card text-left text-[11px] text-muted-foreground">
                <tr className="border-b border-border/60">
                  <th className="px-4 py-2 font-medium">
                    {t('etfShares.autoSales.data.month')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.autoSales.data.production')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.autoSales.data.wholesale')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.autoSales.data.retail')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.autoSales.data.export')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.autoSales.data.productionYoy')}
                  </th>
                  <th className="px-4 py-2 text-right font-medium">
                    {t('etfShares.autoSales.data.wholesaleYoy')}
                  </th>
                </tr>
              </thead>
              <tbody>
                {tableRows.map((row) => (
                  <tr
                    key={row.month}
                    className="border-b border-border/40 last:border-0 hover:bg-accent/20"
                  >
                    <td className="whitespace-nowrap px-4 py-1.5 font-mono">
                      {row.month}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono">
                      {formatValue(row.production, 1)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono">
                      {formatValue(row.wholesale, 1)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono">
                      {formatValue(row.retail, 1)}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono">
                      {formatValue(row.export, 1)}
                    </td>
                    <td
                      className={`px-3 py-1.5 text-right font-mono ${marketSignTextClass(row.productionYoy)}`}
                    >
                      {formatPercent(row.productionYoy)}
                    </td>
                    <td
                      className={`px-4 py-1.5 text-right font-mono ${marketSignTextClass(row.wholesaleYoy)}`}
                    >
                      {formatPercent(row.wholesaleYoy)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {data.source && (
        <p className="px-1 text-[11px] text-muted-foreground/80">
          {t('etfShares.autoSales.sourceLabel')}：
          <a
            className="underline underline-offset-2 hover:text-foreground"
            href={data.source.url}
            target="_blank"
            rel="noreferrer"
          >
            {data.source.name}
          </a>
          {' · '}
          {data.source.cadence}
        </p>
      )}
      <p className="px-1 text-[11px] text-muted-foreground/80">
        {t('etfShares.autoSales.caveat')}
      </p>
    </div>
  )
}

function UsM2GoldDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const m2 = data.series.m2 ?? []
  const gold = data.series.gold ?? []
  const m2Unit = t('etfShares.usM2Gold.units.m2')
  const goldUnit = t('etfShares.usM2Gold.units.gold')
  const metricLabel = (metric: MarginMetric) => {
    const key =
      US_M2_GOLD_METRIC_KEYS[metric.id as keyof typeof US_M2_GOLD_METRIC_KEYS]
    return key ? t(key) : metric.label ?? metric.id
  }
  const sources = data.sources ?? []
  const legend = data.metrics.map((metric) => ({
    code: metric.id,
    name: `${metricLabel(metric)} ${metric.axis === 'right' ? '(R)' : '(L)'}`,
    color: US_M2_GOLD_METRIC_COLORS[metric.id] ?? '#64748b',
  }))

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5">
        {data.metrics.map((metric) => (
          <MetricCard
            key={metric.id}
            metric={metric}
            label={metricLabel(metric)}
            unit={metric.id === 'm2' ? m2Unit : goldUnit}
            color={US_M2_GOLD_METRIC_COLORS[metric.id] ?? '#64748b'}
            digits={metric.id === 'm2' ? 2 : 0}
            deltaLabel={t('etfShares.usM2Gold.yoyLabel')}
          />
        ))}
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: US_M2_GOLD_METRIC_COLORS.m2 }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.usM2Gold.charts.title')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.usM2Gold.charts.monthly')}
          </span>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.usM2Gold.charts.coverage')}
          </span>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
            <p className="text-[11px] text-muted-foreground/80">
              {t('etfShares.usM2Gold.charts.hint')}
            </p>
            <ChartLegend items={legend} />
          </div>
          <DualAxisChart
            dates={data.dates}
            leftValues={m2}
            rightValues={gold}
            leftLabel={t('etfShares.usM2Gold.axes.left')}
            rightLabel={t('etfShares.usM2Gold.axes.right')}
            leftColor={US_M2_GOLD_METRIC_COLORS.m2}
            rightColor={US_M2_GOLD_METRIC_COLORS.gold}
            emptyText={t('etfShares.usM2Gold.charts.empty')}
            valueUnit=""
            leftUnit={m2Unit}
            rightUnit={goldUnit}
            leftDigits={2}
            rightDigits={0}
            tickFormat={(date) => date.slice(0, 4)}
            zeroFloor
            ariaLabel={t('etfShares.usM2Gold.charts.title')}
          />
        </div>
        <div className="space-y-2 border-t border-border/60 px-4 py-3">
          <div className="text-[11px] font-medium text-muted-foreground">
            {t('etfShares.usM2Gold.sourcesTitle')}
          </div>
          <ul className="space-y-1 text-[11px] text-muted-foreground/80">
            {sources.map((source) => (
              <li key={source.id} className="flex flex-wrap gap-x-1.5">
                <span>{source.name}</span>
                <span>· {source.cadence}</span>
                {source.start && (
                  <span>
                    · {t('etfShares.usM2Gold.since', { date: source.start })}
                  </span>
                )}
                {source.latest && (
                  <span>
                    · {t('etfShares.usM2Gold.latest', { date: source.latest })}
                  </span>
                )}
                {!source.latest && (
                  <span>· {t('etfShares.usM2Gold.noSourceData')}</span>
                )}
              </li>
            ))}
          </ul>
          <p className="text-[11px] text-muted-foreground/80">
            {t('etfShares.usM2Gold.caveat')}
          </p>
        </div>
      </section>
    </div>
  )
}

function GoldReservesDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const holdings = data.series.holdings ?? []
  const metric =
    data.metrics.find((item) => item.id === 'holdings') ?? data.metrics[0]
  const latestMonth = metric?.latest_date ?? data.as_of
  const priorYearMonth =
    latestMonth && latestMonth.length >= 7
      ? `${Number(latestMonth.slice(0, 4)) - 1}-${latestMonth.slice(5)}`
      : null
  const priorIndex = priorYearMonth ? data.dates.indexOf(priorYearMonth) : -1
  const yearAgo = priorIndex >= 0 ? holdings[priorIndex] ?? null : null
  const latestValue = metric?.latest ?? null
  const yoy =
    typeof latestValue === 'number' && typeof yearAgo === 'number'
      ? latestValue - yearAgo
      : null
  const yoyPct = typeof yoy === 'number' && yearAgo ? (yoy / yearAgo) * 100 : null
  let streak = 0
  for (let index = holdings.length - 1; index > 0; index -= 1) {
    const current = holdings[index]
    const previous = holdings[index - 1]
    if (
      typeof current !== 'number' ||
      typeof previous !== 'number' ||
      current <= previous
    ) {
      break
    }
    streak += 1
  }
  const streakSince =
    streak > 0 ? data.dates[data.dates.length - streak] ?? null : null
  const holdingsSeries: ChartSeries[] = [
    {
      code: 'holdings',
      name: t('etfShares.goldReserves.metrics.holdings'),
      color: GOLD_RESERVES_COLOR,
      values: holdings,
      filled: true,
    },
  ]
  const sources = data.sources ?? []
  const monthTick = (date: string) => date.slice(2)

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: GOLD_RESERVES_COLOR }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: GOLD_RESERVES_COLOR }}
            />
            <span className="truncate">
              {t('etfShares.goldReserves.stats.latest')}
            </span>
          </div>
          <div className="mt-1.5 flex items-baseline gap-1">
            <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
              {formatValue(latestValue, 2)}
            </span>
            <span className="shrink-0 text-[10px] text-muted-foreground">
              {t('etfShares.goldReserves.units.holdings')}
            </span>
          </div>
          <div className="mt-1.5 text-[10px] text-muted-foreground/80">
            {latestMonth
              ? t('etfShares.goldReserves.stats.latestSub', { date: latestMonth })
              : ''}
          </div>
        </div>

        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: GOLD_RESERVES_CHANGE_COLOR }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: GOLD_RESERVES_CHANGE_COLOR }}
            />
            <span className="truncate">
              {t('etfShares.goldReserves.stats.mom')}
            </span>
          </div>
          <div
            className={`mt-1.5 flex items-baseline gap-1 font-mono text-[19px] font-bold leading-none md:text-[21px] ${marketSignTextClass(metric?.delta ?? null)}`}
          >
            {formatDelta(metric?.delta ?? null, 2)}
            <span className="shrink-0 font-sans text-[10px] font-normal text-muted-foreground">
              {t('etfShares.goldReserves.units.change')}
            </span>
          </div>
          <div className="mt-1.5 font-mono text-[10px] text-muted-foreground/80">
            {formatPercent(metric?.delta_pct ?? null)}
          </div>
        </div>

        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: GOLD_RESERVES_CHANGE_COLOR }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: GOLD_RESERVES_CHANGE_COLOR }}
            />
            <span className="truncate">
              {t('etfShares.goldReserves.stats.yoy')}
            </span>
          </div>
          <div
            className={`mt-1.5 flex items-baseline gap-1 font-mono text-[19px] font-bold leading-none md:text-[21px] ${marketSignTextClass(yoy)}`}
          >
            {formatDelta(yoy, 2)}
            <span className="shrink-0 font-sans text-[10px] font-normal text-muted-foreground">
              {t('etfShares.goldReserves.units.change')}
            </span>
          </div>
          <div className="mt-1.5 font-mono text-[10px] text-muted-foreground/80">
            {formatPercent(yoyPct)}
          </div>
        </div>

        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: GOLD_RESERVES_COLOR }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: GOLD_RESERVES_COLOR }}
            />
            <span className="truncate">
              {t('etfShares.goldReserves.stats.streak')}
            </span>
          </div>
          <div className="mt-1.5 flex items-baseline gap-1">
            <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
              {streak}
            </span>
            <span className="shrink-0 text-[10px] text-muted-foreground">
              {t('etfShares.goldReserves.units.months')}
            </span>
          </div>
          <div className="mt-1.5 text-[10px] text-muted-foreground/80">
            {streakSince
              ? t('etfShares.goldReserves.stats.streakSub', { date: streakSince })
              : t('etfShares.goldReserves.stats.streakNone')}
          </div>
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: GOLD_RESERVES_COLOR }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.goldReserves.charts.holdingsTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.goldReserves.charts.monthly')}
          </span>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
            <p className="text-[11px] text-muted-foreground/80">
              {t('etfShares.goldReserves.charts.holdingsHint')}
            </p>
            <ChartLegend items={holdingsSeries} />
          </div>
          <ShareChart
            dates={data.dates}
            series={holdingsSeries}
            emptyText={t('etfShares.goldReserves.charts.empty')}
            unitLabel={t('etfShares.goldReserves.charts.yUnit')}
            ariaLabel={t('etfShares.goldReserves.charts.holdingsTitle')}
            labelByName
            valueUnit={t('etfShares.goldReserves.units.holdings')}
            valueDigits={2}
            sortTooltip={false}
            xTickFormat={monthTick}
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: GOLD_RESERVES_CHANGE_COLOR }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.goldReserves.charts.changeTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.goldReserves.charts.monthly')}
          </span>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.goldReserves.charts.changeHint')}
          </span>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <DailyChangeChart
            dates={data.dates}
            values={holdings}
            emptyText={t('etfShares.goldReserves.charts.empty')}
            unitLabel={t('etfShares.goldReserves.charts.yUnit')}
            valueUnit={t('etfShares.goldReserves.units.change')}
            ariaLabel={t('etfShares.goldReserves.charts.changeTitle')}
            xTickFormat={monthTick}
          />
        </div>
        <div className="space-y-2 border-t border-border/60 px-4 py-3">
          <div className="text-[11px] font-medium text-muted-foreground">
            {t('etfShares.goldReserves.sourcesTitle')}
          </div>
          <ul className="space-y-1 text-[11px] text-muted-foreground/80">
            {sources.map((source) => (
              <li key={source.id} className="flex flex-wrap gap-x-1.5">
                <span>{source.name}</span>
                <span>· {source.cadence}</span>
                {source.start && (
                  <span>
                    ·{' '}
                    {t('etfShares.goldReserves.since', { date: source.start })}
                  </span>
                )}
                {source.latest && (
                  <span>
                    ·{' '}
                    {t('etfShares.goldReserves.latest', { date: source.latest })}
                  </span>
                )}
                {!source.latest && (
                  <span>· {t('etfShares.goldReserves.noSourceData')}</span>
                )}
              </li>
            ))}
          </ul>
          <p className="text-[11px] text-muted-foreground/80">
            {t('etfShares.goldReserves.caveat')}
          </p>
        </div>
      </section>
    </div>
  )
}

function ScfiDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const values = data.series.scfi ?? []
  const metric = data.metrics.find((item) => item.id === 'scfi') ?? data.metrics[0]
  const latestValue = metric?.latest ?? null
  const latestWeek = metric?.latest_date ?? data.as_of
  const baseIndex = values.length - 5
  const fourWeekBase = baseIndex >= 0 ? values[baseIndex] ?? null : null
  const fourWeekChange =
    typeof latestValue === 'number' && typeof fourWeekBase === 'number'
      ? latestValue - fourWeekBase
      : null
  const fourWeekPct =
    typeof fourWeekChange === 'number' && fourWeekBase
      ? (fourWeekChange / fourWeekBase) * 100
      : null
  const lastDelta = metric?.delta ?? null
  const direction = typeof lastDelta === 'number' ? Math.sign(lastDelta) : 0
  let streak = 0
  if (direction !== 0) {
    for (let index = values.length - 1; index > 0; index -= 1) {
      const current = values[index]
      const previous = values[index - 1]
      if (
        typeof current !== 'number' ||
        typeof previous !== 'number' ||
        Math.sign(current - previous) !== direction
      ) {
        break
      }
      streak += 1
    }
  }
  const streakSince = streak > 0 ? data.dates[data.dates.length - streak] ?? null : null
  const streakLabel =
    direction > 0
      ? t('etfShares.scfi.stats.streakUp')
      : direction < 0
        ? t('etfShares.scfi.stats.streakDown')
        : t('etfShares.scfi.stats.streakFlat')
  const scfiSeries: ChartSeries[] = [
    {
      code: 'scfi',
      name: t('etfShares.scfi.metrics.scfi'),
      color: SCFI_COLOR,
      values,
      filled: true,
    },
  ]
  const sources = data.sources ?? []
  const weekTick = (date: string) => date.slice(2)

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: SCFI_COLOR }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: SCFI_COLOR }}
            />
            <span className="truncate">{t('etfShares.scfi.stats.latest')}</span>
          </div>
          <div className="mt-1.5 flex items-baseline gap-1">
            <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
              {formatValue(latestValue, 2)}
            </span>
            <span className="shrink-0 text-[10px] text-muted-foreground">
              {t('etfShares.scfi.units.index')}
            </span>
          </div>
          <div className="mt-1.5 text-[10px] text-muted-foreground/80">
            {latestWeek
              ? t('etfShares.scfi.stats.latestSub', { date: latestWeek })
              : ''}
          </div>
        </div>

        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: SCFI_CHANGE_COLOR }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: SCFI_CHANGE_COLOR }}
            />
            <span className="truncate">{t('etfShares.scfi.stats.wow')}</span>
          </div>
          <div
            className={`mt-1.5 flex items-baseline gap-1 font-mono text-[19px] font-bold leading-none md:text-[21px] ${marketSignTextClass(metric?.delta ?? null)}`}
          >
            {formatDelta(metric?.delta ?? null, 2)}
            <span className="shrink-0 font-sans text-[10px] font-normal text-muted-foreground">
              {t('etfShares.scfi.units.change')}
            </span>
          </div>
          <div className="mt-1.5 font-mono text-[10px] text-muted-foreground/80">
            {formatPercent(metric?.delta_pct ?? null)}
          </div>
        </div>

        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: SCFI_CHANGE_COLOR }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: SCFI_CHANGE_COLOR }}
            />
            <span className="truncate">{t('etfShares.scfi.stats.fourWeek')}</span>
          </div>
          <div
            className={`mt-1.5 flex items-baseline gap-1 font-mono text-[19px] font-bold leading-none md:text-[21px] ${marketSignTextClass(fourWeekChange)}`}
          >
            {formatDelta(fourWeekChange, 2)}
            <span className="shrink-0 font-sans text-[10px] font-normal text-muted-foreground">
              {t('etfShares.scfi.units.change')}
            </span>
          </div>
          <div className="mt-1.5 flex flex-wrap items-baseline gap-1.5 font-mono text-[10px] text-muted-foreground/80">
            <span>{formatPercent(fourWeekPct)}</span>
            {fourWeekBase !== null && (
              <span className="font-sans">
                {t('etfShares.scfi.stats.fourWeekSub', {
                  date: data.dates[baseIndex] ?? '',
                })}
              </span>
            )}
          </div>
        </div>

        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: SCFI_COLOR }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: SCFI_COLOR }}
            />
            <span className="truncate">{streakLabel}</span>
          </div>
          <div className="mt-1.5 flex items-baseline gap-1">
            <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
              {streak}
            </span>
            <span className="shrink-0 text-[10px] text-muted-foreground">
              {t('etfShares.scfi.units.weeks')}
            </span>
          </div>
          <div className="mt-1.5 text-[10px] text-muted-foreground/80">
            {streakSince
              ? t('etfShares.scfi.stats.streakSub', { date: streakSince })
              : t('etfShares.scfi.stats.streakNone')}
          </div>
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: SCFI_COLOR }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.scfi.charts.indexTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.scfi.charts.weekly')}
          </span>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
            <p className="text-[11px] text-muted-foreground/80">
              {t('etfShares.scfi.charts.indexHint')}
            </p>
            <ChartLegend items={scfiSeries} />
          </div>
          <ShareChart
            dates={data.dates}
            series={scfiSeries}
            emptyText={t('etfShares.scfi.charts.empty')}
            unitLabel={t('etfShares.scfi.charts.yUnit')}
            ariaLabel={t('etfShares.scfi.charts.indexTitle')}
            labelByName
            valueUnit={t('etfShares.scfi.units.index')}
            valueDigits={2}
            sortTooltip={false}
            xTickFormat={weekTick}
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: SCFI_CHANGE_COLOR }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.scfi.charts.changeTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.scfi.charts.weekly')}
          </span>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.scfi.charts.changeHint')}
          </span>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <DailyChangeChart
            dates={data.dates}
            values={values}
            emptyText={t('etfShares.scfi.charts.empty')}
            unitLabel={t('etfShares.scfi.charts.yUnit')}
            valueUnit={t('etfShares.scfi.units.change')}
            ariaLabel={t('etfShares.scfi.charts.changeTitle')}
            xTickFormat={weekTick}
          />
        </div>
        <div className="space-y-2 border-t border-border/60 px-4 py-3">
          <div className="text-[11px] font-medium text-muted-foreground">
            {t('etfShares.scfi.sourcesTitle')}
          </div>
          <ul className="space-y-1 text-[11px] text-muted-foreground/80">
            {sources.map((source) => (
              <li key={source.id} className="flex flex-wrap gap-x-1.5">
                <span>{source.name}</span>
                <span>· {source.cadence}</span>
                {source.start && (
                  <span>
                    · {t('etfShares.scfi.since', { date: source.start })}
                  </span>
                )}
                {source.latest && (
                  <span>
                    · {t('etfShares.scfi.latest', { date: source.latest })}
                  </span>
                )}
                {!source.latest && (
                  <span>· {t('etfShares.scfi.noSourceData')}</span>
                )}
              </li>
            ))}
          </ul>
          <p className="text-[11px] text-muted-foreground/80">
            {t('etfShares.scfi.caveat')}
          </p>
        </div>
      </section>
    </div>
  )
}

function HydropowerDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const generation = data.series.generation ?? []
  const inflowUdongde = data.series.inflow_udongde ?? []
  const inflowThreeGorges = data.series.inflow_three_gorges ?? []
  const generationMetric =
    data.metrics.find((item) => item.id === 'generation') ?? data.metrics[0]
  const udongdeMetric = data.metrics.find((item) => item.id === 'inflow_udongde')
  const threeGorgesMetric = data.metrics.find(
    (item) => item.id === 'inflow_three_gorges',
  )
  const lastValue = (values: Array<number | null>) => {
    for (let index = values.length - 1; index >= 0; index -= 1) {
      const value = values[index]
      if (typeof value === 'number' && Number.isFinite(value)) return value
    }
    return null
  }
  const latestGeneration = generationMetric?.latest ?? lastValue(generation)
  const latestUdongde = udongdeMetric?.latest ?? lastValue(inflowUdongde)
  const latestThreeGorges = threeGorgesMetric?.latest ?? lastValue(inflowThreeGorges)
  const latestPeriod =
    generationMetric?.latest_date ?? data.dates[data.dates.length - 1] ?? null
  const yearAgoPeriod =
    latestPeriod && latestPeriod.length >= 5
      ? `${Number(latestPeriod.slice(0, 4)) - 1}Q${latestPeriod.slice(-1)}`
      : null
  const yearAgoIndex = yearAgoPeriod ? data.dates.indexOf(yearAgoPeriod) : -1
  const yearAgoGeneration = yearAgoIndex >= 0 ? generation[yearAgoIndex] ?? null : null
  const yearAgoUdongde = yearAgoIndex >= 0 ? inflowUdongde[yearAgoIndex] ?? null : null
  const yearAgoThreeGorges =
    yearAgoIndex >= 0 ? inflowThreeGorges[yearAgoIndex] ?? null : null
  const percentChange = (current: number | null, base: number | null) =>
    typeof current === 'number' && typeof base === 'number' && base !== 0
      ? ((current - base) / base) * 100
      : null
  const generationYoy =
    typeof latestGeneration === 'number' && typeof yearAgoGeneration === 'number'
      ? latestGeneration - yearAgoGeneration
      : null
  const generationYoyPct = percentChange(latestGeneration, yearAgoGeneration)
  const udongdeYoyPct = percentChange(latestUdongde, yearAgoUdongde)
  const threeGorgesYoyPct = percentChange(latestThreeGorges, yearAgoThreeGorges)
  const quarterTick = (period: string) => period.slice(2)
  const stationSeries: ChartSeries[] = HYDROPOWER_STATIONS.map((station) => ({
    code: station.key,
    name: t(station.labelKey),
    color: station.color,
    values: data.series[station.key] ?? [],
  }))
  const latestYear = data.dates.length
    ? data.dates[data.dates.length - 1].slice(0, 4)
    : ''
  const priorYear = latestYear ? String(Number(latestYear) - 1) : ''
  const hasPriorYear = priorYear
    ? data.dates.some((date) => date.startsWith(priorYear))
    : false
  const quarterAxis = ['Q1', 'Q2', 'Q3', 'Q4']
  const byQuarter = (values: Array<number | null>, year: string) => {
    const map = new Map<number, number>()
    data.dates.forEach((date, index) => {
      if (!date.startsWith(year)) return
      const value = values[index]
      if (typeof value === 'number' && Number.isFinite(value)) {
        map.set(Number(date.slice(-1)), value)
      }
    })
    return quarterAxis.map((_, index) => map.get(index + 1) ?? null)
  }
  const generationOverlay: ChartSeries[] = [
    ...(hasPriorYear
      ? [
          {
            code: `generation_${priorYear}`,
            name: `${t('etfShares.hydropower.metrics.generation')} ${priorYear}`,
            color: HYDROPOWER_ACCENT,
            dashed: true,
            values: byQuarter(generation, priorYear),
          },
        ]
      : []),
    {
      code: `generation_${latestYear}`,
      name: `${t('etfShares.hydropower.metrics.generation')} ${latestYear}`,
      color: HYDROPOWER_ACCENT,
      values: byQuarter(generation, latestYear),
    },
  ]
  const inflowOverlay: ChartSeries[] = [
    ...(hasPriorYear
      ? [
          {
            code: `inflow_udongde_${priorYear}`,
            name: `${t('etfShares.hydropower.metrics.inflow_udongde')} ${priorYear}`,
            color: HYDROPOWER_UDONGDE_COLOR,
            dashed: true,
            values: byQuarter(inflowUdongde, priorYear),
          },
          {
            code: `inflow_three_gorges_${priorYear}`,
            name: `${t('etfShares.hydropower.metrics.inflow_three_gorges')} ${priorYear}`,
            color: HYDROPOWER_THREE_GORGES_COLOR,
            dashed: true,
            values: byQuarter(inflowThreeGorges, priorYear),
          },
        ]
      : []),
    {
      code: `inflow_udongde_${latestYear}`,
      name: `${t('etfShares.hydropower.metrics.inflow_udongde')} ${latestYear}`,
      color: HYDROPOWER_UDONGDE_COLOR,
      values: byQuarter(inflowUdongde, latestYear),
    },
    {
      code: `inflow_three_gorges_${latestYear}`,
      name: `${t('etfShares.hydropower.metrics.inflow_three_gorges')} ${latestYear}`,
      color: HYDROPOWER_THREE_GORGES_COLOR,
      values: byQuarter(inflowThreeGorges, latestYear),
    },
  ]
  const sources = data.sources ?? []

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: HYDROPOWER_ACCENT }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: HYDROPOWER_ACCENT }}
            />
            <span className="truncate">{t('etfShares.hydropower.stats.latest')}</span>
          </div>
          <div className="mt-1.5 flex items-baseline gap-1">
            <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
              {formatValue(latestGeneration, 2)}
            </span>
            <span className="shrink-0 text-[10px] text-muted-foreground">
              {t('etfShares.hydropower.units.generation')}
            </span>
          </div>
          <div className="mt-1.5 text-[10px] text-muted-foreground/80">
            {latestPeriod
              ? t('etfShares.hydropower.stats.latestSub', { period: latestPeriod })
              : ''}
          </div>
        </div>

        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: HYDROPOWER_UDONGDE_COLOR }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: HYDROPOWER_UDONGDE_COLOR }}
            />
            <span className="truncate">{t('etfShares.hydropower.stats.yoy')}</span>
          </div>
          <div
            className={`mt-1.5 flex items-baseline gap-1 font-mono text-[19px] font-bold leading-none md:text-[21px] ${marketSignTextClass(generationYoy)}`}
          >
            {formatDelta(generationYoy, 2)}
            <span className="shrink-0 font-sans text-[10px] font-normal text-muted-foreground">
              {t('etfShares.hydropower.units.generation')}
            </span>
          </div>
          <div className="mt-1.5 flex flex-wrap items-baseline gap-1.5 font-mono text-[10px] text-muted-foreground/80">
            {yearAgoPeriod ? (
              <>
                <span>{formatPercent(generationYoyPct)}</span>
                <span className="font-sans">
                  {t('etfShares.hydropower.stats.yoySub', { period: yearAgoPeriod })}
                </span>
              </>
            ) : (
              <span className="font-sans">{t('etfShares.hydropower.stats.noYoy')}</span>
            )}
          </div>
        </div>

        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: HYDROPOWER_UDONGDE_COLOR }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: HYDROPOWER_UDONGDE_COLOR }}
            />
            <span className="truncate">
              {t('etfShares.hydropower.stats.inflowU')}
            </span>
          </div>
          <div className="mt-1.5 flex items-baseline gap-1">
            <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
              {formatValue(latestUdongde, 2)}
            </span>
            <span className="shrink-0 text-[10px] text-muted-foreground">
              {t('etfShares.hydropower.units.inflow')}
            </span>
          </div>
          <div className="mt-1.5 text-[10px] text-muted-foreground/80">
            {udongdeYoyPct === null
              ? t('etfShares.hydropower.stats.noYoy')
              : t('etfShares.hydropower.stats.yoyInline', {
                  value: formatPercent(udongdeYoyPct),
                })}
          </div>
        </div>

        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: HYDROPOWER_THREE_GORGES_COLOR }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: HYDROPOWER_THREE_GORGES_COLOR }}
            />
            <span className="truncate">
              {t('etfShares.hydropower.stats.inflowT')}
            </span>
          </div>
          <div className="mt-1.5 flex items-baseline gap-1">
            <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
              {formatValue(latestThreeGorges, 2)}
            </span>
            <span className="shrink-0 text-[10px] text-muted-foreground">
              {t('etfShares.hydropower.units.inflow')}
            </span>
          </div>
          <div className="mt-1.5 text-[10px] text-muted-foreground/80">
            {threeGorgesYoyPct === null
              ? t('etfShares.hydropower.stats.noYoy')
              : t('etfShares.hydropower.stats.yoyInline', {
                  value: formatPercent(threeGorgesYoyPct),
                })}
          </div>
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: HYDROPOWER_ACCENT }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.hydropower.charts.generationTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.hydropower.charts.quarterly')}
          </span>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
            <p className="text-[11px] text-muted-foreground/80">
              {t('etfShares.hydropower.charts.generationHint')}
            </p>
            <ChartLegend items={stationSeries} />
          </div>
          <ShareChart
            dates={data.dates}
            series={stationSeries}
            emptyText={t('etfShares.hydropower.charts.empty')}
            unitLabel={t('etfShares.hydropower.charts.yUnit')}
            ariaLabel={t('etfShares.hydropower.charts.generationTitle')}
            labelByName
            valueUnit={t('etfShares.hydropower.units.generation')}
            valueDigits={2}
            sortTooltip={false}
            zeroBased
            xTickFormat={quarterTick}
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: HYDROPOWER_ACCENT }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.hydropower.charts.overlayGenerationTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.hydropower.charts.quarterly')}
          </span>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.hydropower.charts.overlayHint', {
              prior: priorYear,
              latest: latestYear,
            })}
          </span>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <div className="mb-2 flex justify-end px-1">
            <ChartLegend items={generationOverlay} />
          </div>
          <ShareChart
            dates={quarterAxis}
            series={generationOverlay}
            emptyText={t('etfShares.hydropower.charts.empty')}
            unitLabel={t('etfShares.hydropower.charts.yUnit')}
            ariaLabel={t('etfShares.hydropower.charts.overlayGenerationAria')}
            labelByName
            valueUnit={t('etfShares.hydropower.units.generation')}
            valueDigits={2}
            sortTooltip={false}
            zeroBased
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: HYDROPOWER_THREE_GORGES_COLOR }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.hydropower.charts.overlayInflowTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.hydropower.charts.quarterly')}
          </span>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.hydropower.charts.overlayHint', {
              prior: priorYear,
              latest: latestYear,
            })}
          </span>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <div className="mb-2 flex justify-end px-1">
            <ChartLegend items={inflowOverlay} />
          </div>
          <ShareChart
            dates={quarterAxis}
            series={inflowOverlay}
            emptyText={t('etfShares.hydropower.charts.empty')}
            unitLabel={t('etfShares.hydropower.charts.inflowYUnit')}
            ariaLabel={t('etfShares.hydropower.charts.overlayInflowAria')}
            labelByName
            valueUnit={t('etfShares.hydropower.units.inflow')}
            valueDigits={2}
            sortTooltip={false}
            zeroBased
          />
        </div>
        <div className="space-y-2 border-t border-border/60 px-4 py-3">
          <div className="text-[11px] font-medium text-muted-foreground">
            {t('etfShares.hydropower.sourcesTitle')}
          </div>
          <ul className="space-y-1 text-[11px] text-muted-foreground/80">
            {sources.map((source) => (
              <li key={source.id} className="flex flex-wrap gap-x-1.5">
                <span>{source.name}</span>
                <span>· {source.cadence}</span>
                {source.start && (
                  <span>
                    · {t('etfShares.hydropower.since', { date: source.start })}
                  </span>
                )}
                {source.latest && (
                  <span>
                    · {t('etfShares.hydropower.latest', { date: source.latest })}
                  </span>
                )}
                {!source.latest && (
                  <span>· {t('etfShares.hydropower.noSourceData')}</span>
                )}
              </li>
            ))}
          </ul>
          <p className="text-[11px] text-muted-foreground/80">
            {t('etfShares.hydropower.caveat')}
          </p>
        </div>
      </section>
    </div>
  )
}

function HogCycleDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const metricMap = useMemo(
    () => new Map(data.metrics.map((metric) => [metric.id, metric])),
    [data.metrics],
  )
  const sow = metricMap.get('sow')
  const hogPrice = metricMap.get('hog_price')
  const piglet = metricMap.get('piglet_price')
  const ratio = metricMap.get('corn_hog_ratio')
  const slaughter = metricMap.get('slaughter')
  const policy = data.policy
  const sowShare =
    typeof sow?.latest === 'number' && policy
      ? (sow.latest / policy.normal) * 100
      : null
  const sowZone =
    sowShare == null
      ? null
      : sowShare < 88 || sowShare > 106
        ? 'red'
        : sowShare >= 92 && sowShare <= 103
          ? 'green'
          : 'yellow'
  const zoneLabel =
    sowZone === 'green'
      ? t('etfShares.hogCycle.stats.zoneGreen')
      : sowZone === 'yellow'
        ? t('etfShares.hogCycle.stats.zoneYellow')
        : sowZone === 'red'
          ? t('etfShares.hogCycle.stats.zoneRed')
          : ''
  const zoneClass =
    sowZone === 'green'
      ? 'bg-emerald-500/10 text-emerald-600'
      : sowZone === 'yellow'
        ? 'bg-amber-500/10 text-amber-600'
        : 'bg-red-500/10 text-red-600'
  const ratioValue = ratio?.latest ?? null
  const ratioLevelKey =
    ratioValue == null
      ? null
      : ratioValue < 5 || ratioValue >= 12
        ? 'level1'
        : ratioValue < 6 || ratioValue >= 10
          ? 'level2'
          : ratioValue < 9
            ? 'normal'
            : 'level3'
  const ratioLevel =
    ratioLevelKey === 'level1'
      ? t('etfShares.hogCycle.stats.ratioLevel1')
      : ratioLevelKey === 'level2'
        ? t('etfShares.hogCycle.stats.ratioLevel2')
        : ratioLevelKey === 'level3'
          ? t('etfShares.hogCycle.stats.ratioLevel3')
          : ratioLevelKey === 'normal'
            ? t('etfShares.hogCycle.stats.ratioNormal')
            : ''
  const ratioAlert = ratioLevelKey === 'level1' || ratioLevelKey === 'level2' || ratioLevelKey === 'level3'

  const quarterly = data.quarterly
  const sowSeries: ChartSeries[] = quarterly
    ? [
        {
          code: 'sow',
          name: t('etfShares.hogCycle.metrics.sow'),
          color: HOG_SOW_COLOR,
          values: quarterly.sow,
          filled: true,
        },
      ]
    : []
  const sowReferences = policy
    ? [
        {
          value: policy.normal,
          label: t('etfShares.hogCycle.charts.sowNormal', {
            value: policy.normal,
          }),
          color: HOG_POLICY_COLOR,
        },
        { value: policy.green_low, label: String(policy.green_low), color: HOG_POLICY_COLOR },
        { value: policy.green_high, label: String(policy.green_high), color: HOG_POLICY_COLOR },
      ]
    : []
  const priceSeries: ChartSeries[] = [
    {
      code: 'hog_price',
      name: t('etfShares.hogCycle.metrics.hogPrice'),
      color: HOG_PRICE_COLOR,
      values: data.series.hog_price ?? [],
    },
    {
      code: 'piglet_price',
      name: t('etfShares.hogCycle.metrics.piglet'),
      color: HOG_PIGLET_COLOR,
      values: data.series.piglet_price ?? [],
    },
    {
      code: 'bboar_price',
      name: t('etfShares.hogCycle.metrics.bboar'),
      color: HOG_BBOAR_COLOR,
      values: data.series.bboar_price ?? [],
    },
  ].filter((item) => item.values.some((value) => typeof value === 'number')) as ChartSeries[]
  const daily = data.daily
  const ratioSeries: ChartSeries[] = daily
    ? [
        {
          code: 'ratio',
          name: t('etfShares.hogCycle.metrics.ratio'),
          color: HOG_RATIO_COLOR,
          values: daily.ratio,
          filled: true,
        },
      ]
    : []
  const ratioReferences = [5, 6, 9].map((value) => ({
    value,
    label: t('etfShares.hogCycle.charts.ratioLine', { value }),
    color: HOG_POLICY_COLOR,
  }))
  const slaughterSeries: ChartSeries[] = [
    {
      code: 'slaughter',
      name: t('etfShares.hogCycle.metrics.slaughter'),
      color: HOG_SLAUGHTER_COLOR,
      values: data.series.slaughter ?? [],
      filled: true,
    },
  ].filter((item) => item.values.some((value) => typeof value === 'number')) as ChartSeries[]
  const sources = data.sources ?? []
  const monthTick = (day: string) => day.slice(0, 7)
  const dayTick = (day: string) => day.slice(5)
  const liveDates = daily?.dates ?? []
  const liveHogValues = daily?.hog_price ?? []
  const liveHogLatest = liveHogValues.length
    ? liveHogValues[liveHogValues.length - 1]
    : null
  const liveHogPrev =
    liveHogValues.length > 1 ? liveHogValues[liveHogValues.length - 2] : null
  const liveHogDelta =
    typeof liveHogLatest === 'number' && typeof liveHogPrev === 'number'
      ? liveHogLatest - liveHogPrev
      : null
  const liveHogPct =
    typeof liveHogDelta === 'number' && typeof liveHogPrev === 'number' && liveHogPrev
      ? (liveHogDelta / liveHogPrev) * 100
      : null
  const liveHogSeries: ChartSeries[] = liveHogValues.some(
    (value) => typeof value === 'number',
  )
    ? [
        {
          code: 'hog_price_live',
          name: t('etfShares.hogCycle.charts.liveSeries'),
          color: HOG_PRICE_COLOR,
          values: liveHogValues,
          filled: true,
        },
      ]
    : []

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
          <span
            className="absolute inset-y-0 left-0 w-0.5"
            style={{ backgroundColor: HOG_SOW_COLOR }}
          />
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className="h-2.5 w-1 rounded-sm"
              style={{ backgroundColor: HOG_SOW_COLOR }}
            />
            <span className="truncate">{t('etfShares.hogCycle.metrics.sow')}</span>
          </div>
          <div className="mt-1.5 flex items-baseline gap-1">
            <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
              {formatValue(sow?.latest ?? null, 0)}
            </span>
            <span className="shrink-0 text-[10px] text-muted-foreground">
              {t('etfShares.hogCycle.units.sow')}
            </span>
          </div>
          <div className={`mt-1.5 font-mono text-[10px] ${marketSignTextClass(sow?.delta ?? null)}`}>
            {formatDelta(sow?.delta ?? null, 0)}
            <span className="ml-1">({formatPercent(sow?.delta_pct ?? null)})</span>
          </div>
          {sowShare != null && (
            <div className="mt-1 flex flex-wrap items-center gap-1 text-[10px] text-muted-foreground/80">
              <span>
                {t('etfShares.hogCycle.stats.targetShare', {
                  value: sowShare.toFixed(1),
                })}
              </span>
              <span className={`rounded px-1 py-0.5 text-[9px] ${zoneClass}`}>
                {zoneLabel}
              </span>
            </div>
          )}
        </div>

        {hogPrice && (
          <MetricCard
            metric={hogPrice}
            label={t('etfShares.hogCycle.metrics.hogPrice')}
            unit={t('etfShares.hogCycle.units.price')}
            color={HOG_PRICE_COLOR}
            deltaLabel={t('etfShares.hogCycle.stats.mom')}
          />
        )}
        {piglet && (
          <MetricCard
            metric={piglet}
            label={t('etfShares.hogCycle.metrics.piglet')}
            unit={t('etfShares.hogCycle.units.price')}
            color={HOG_PIGLET_COLOR}
            deltaLabel={t('etfShares.hogCycle.stats.mom')}
          />
        )}
        {ratio && (
          <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
            <span
              className="absolute inset-y-0 left-0 w-0.5"
              style={{ backgroundColor: HOG_RATIO_COLOR }}
            />
            <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <span
                className="h-2.5 w-1 rounded-sm"
                style={{ backgroundColor: HOG_RATIO_COLOR }}
              />
              <span className="truncate">{t('etfShares.hogCycle.metrics.ratio')}</span>
            </div>
            <div className="mt-1.5 flex items-baseline gap-1">
              <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
                {formatValue(ratioValue, 2)}
              </span>
              <span className="shrink-0 text-[10px] text-muted-foreground">
                {t('etfShares.hogCycle.units.ratio')}
              </span>
            </div>
            <div className={`mt-1.5 font-mono text-[10px] ${marketSignTextClass(ratio.delta)}`}>
              <span className="mr-1 font-sans text-muted-foreground">
                {t('etfShares.hogCycle.stats.dailyChange')}
              </span>
              {formatDelta(ratio.delta, 3)}
            </div>
            {ratioLevel && (
              <div className="mt-1 text-[10px]">
                <span
                  className={`rounded px-1 py-0.5 text-[9px] ${
                    ratioAlert
                      ? 'bg-red-500/10 text-red-600'
                      : 'bg-emerald-500/10 text-emerald-600'
                  }`}
                >
                  {ratioLevel}
                </span>
              </div>
            )}
          </div>
        )}
      </section>

      {liveHogSeries.length > 0 && (
        <section className="card overflow-hidden">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
            <span
              className="h-4 w-1 rounded"
              style={{ backgroundColor: HOG_PRICE_COLOR }}
            />
            <h2 className="text-[13px] font-semibold">
              {t('etfShares.hogCycle.charts.livePriceTitle')}
            </h2>
            <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
              {t('etfShares.hogCycle.charts.realtime')}
            </span>
            <span className="text-[11px] text-muted-foreground">
              {t('etfShares.hogCycle.charts.livePriceHint')}
            </span>
            {typeof liveHogLatest === 'number' && (
              <span className="ml-auto flex flex-wrap items-baseline gap-x-1.5 font-mono text-[11px] text-muted-foreground">
                <span className="text-[15px] font-bold text-foreground">
                  {formatValue(liveHogLatest, 2)}
                </span>
                <span>{t('etfShares.hogCycle.units.price')}</span>
                <span className={marketSignTextClass(liveHogDelta)}>
                  {formatDelta(liveHogDelta, 2)} ({formatPercent(liveHogPct)})
                </span>
                {liveDates.length > 0 && <span>{liveDates[liveDates.length - 1]}</span>}
              </span>
            )}
          </div>
          <div className="px-2 pb-2 pt-3 md:px-4">
            <div className="mb-2 flex justify-end px-1">
              <ChartLegend items={liveHogSeries} />
            </div>
            <ShareChart
              dates={liveDates}
              series={liveHogSeries}
              emptyText={t('etfShares.hogCycle.charts.empty')}
              unitLabel={t('etfShares.hogCycle.charts.yUnitPrice')}
              ariaLabel={t('etfShares.hogCycle.charts.livePriceTitle')}
              labelByName
              valueUnit={t('etfShares.hogCycle.units.price')}
              valueDigits={2}
              sortTooltip={false}
              xTickFormat={dayTick}
            />
          </div>
        </section>
      )}

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: HOG_SOW_COLOR }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.hogCycle.charts.sowTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.hogCycle.charts.quarterly')}
          </span>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
            <p className="text-[11px] text-muted-foreground/80">
              {policy
                ? t('etfShares.hogCycle.charts.sowHint', {
                    low: policy.green_low,
                    high: policy.green_high,
                    normal: policy.normal,
                  })
                : ''}
            </p>
            <ChartLegend items={sowSeries} />
          </div>
          <ShareChart
            dates={quarterly?.dates ?? []}
            series={sowSeries}
            emptyText={t('etfShares.hogCycle.charts.empty')}
            unitLabel={t('etfShares.hogCycle.charts.yUnitSow')}
            ariaLabel={t('etfShares.hogCycle.charts.sowTitle')}
            labelByName
            valueUnit={t('etfShares.hogCycle.units.sow')}
            valueDigits={0}
            sortTooltip={false}
            xTickFormat={monthTick}
            referenceLines={sowReferences}
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: HOG_PRICE_COLOR }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.hogCycle.charts.priceTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.hogCycle.charts.monthly')}
          </span>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.hogCycle.charts.priceHint')}
          </span>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <div className="mb-2 flex justify-end px-1">
            <ChartLegend items={priceSeries} />
          </div>
          <ShareChart
            dates={data.dates}
            series={priceSeries}
            emptyText={t('etfShares.hogCycle.charts.empty')}
            unitLabel={t('etfShares.hogCycle.charts.yUnitPrice')}
            ariaLabel={t('etfShares.hogCycle.charts.priceTitle')}
            labelByName
            valueUnit={t('etfShares.hogCycle.units.price')}
            valueDigits={2}
            sortTooltip={false}
            xTickFormat={monthTick}
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: HOG_RATIO_COLOR }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.hogCycle.charts.ratioTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.hogCycle.charts.daily')}
          </span>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.hogCycle.charts.ratioHint')}
          </span>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <ShareChart
            dates={daily?.dates ?? []}
            series={ratioSeries}
            emptyText={t('etfShares.hogCycle.charts.empty')}
            unitLabel={t('etfShares.hogCycle.charts.yUnitRatio')}
            ariaLabel={t('etfShares.hogCycle.charts.ratioTitle')}
            labelByName
            valueUnit={t('etfShares.hogCycle.units.ratio')}
            valueDigits={2}
            sortTooltip={false}
            xTickFormat={dayTick}
            referenceLines={ratioReferences}
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: HOG_SLAUGHTER_COLOR }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.hogCycle.charts.slaughterTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.hogCycle.charts.monthly')}
          </span>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.hogCycle.charts.slaughterHint')}
          </span>
          {slaughter && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {formatValue(slaughter.latest, 0)} {t('etfShares.hogCycle.units.slaughter')}
            </span>
          )}
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <ShareChart
            dates={data.dates}
            series={slaughterSeries}
            emptyText={t('etfShares.hogCycle.charts.empty')}
            unitLabel={t('etfShares.hogCycle.charts.yUnitSlaughter')}
            ariaLabel={t('etfShares.hogCycle.charts.slaughterTitle')}
            labelByName
            valueUnit={t('etfShares.hogCycle.units.slaughter')}
            valueDigits={0}
            sortTooltip={false}
            xTickFormat={monthTick}
          />
        </div>
        <div className="space-y-2 border-t border-border/60 px-4 py-3">
          <div className="text-[11px] font-medium text-muted-foreground">
            {t('etfShares.hogCycle.sourcesTitle')}
          </div>
          <ul className="space-y-1 text-[11px] text-muted-foreground/80">
            {sources.map((source) => (
              <li key={source.id} className="flex flex-wrap gap-x-1.5">
                <span>{source.name}</span>
                <span>· {source.cadence}</span>
                {source.start && (
                  <span>
                    · {t('etfShares.hogCycle.since', { date: source.start })}
                  </span>
                )}
                {source.latest && (
                  <span>
                    · {t('etfShares.hogCycle.latest', { date: source.latest })}
                  </span>
                )}
                {!source.latest && (
                  <span>· {t('etfShares.hogCycle.noSourceData')}</span>
                )}
              </li>
            ))}
          </ul>
          <p className="text-[11px] text-muted-foreground/80">
            {t('etfShares.hogCycle.caveat')}
          </p>
        </div>
      </section>
    </div>
  )
}

function DividendYieldDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const metricMap = useMemo(
    () => new Map(data.metrics.map((metric) => [metric.id, metric])),
    [data.metrics],
  )
  const yieldSeries: ChartSeries[] = DIVIDEND_YIELD_SERIES.filter((key) =>
    data.series[key]?.some((value) => typeof value === 'number'),
  ).map((key) => ({
    code: key,
    name: t(DIVIDEND_YIELD_METRIC_KEYS[key]),
    color: DIVIDEND_YIELD_COLORS[key],
    values: data.series[key] ?? [],
  }))
  if (data.series.bond10y?.some((value) => typeof value === 'number')) {
    yieldSeries.push({
      code: 'bond10y',
      name: t(DIVIDEND_YIELD_METRIC_KEYS.bond10y),
      color: DIVIDEND_YIELD_COLORS.bond10y,
      values: data.series.bond10y,
      dashed: true,
    })
  }
  const spreadSeries: ChartSeries[] = data.series.spread
    ? [
        {
          code: 'spread',
          name: t(DIVIDEND_YIELD_METRIC_KEYS.spread),
          color: DIVIDEND_YIELD_COLORS.spread,
          values: data.series.spread,
        },
      ]
    : []
  const cards = [
    { id: 'all', metric: metricMap.get('all'), unit: '%' },
    { id: 'large', metric: metricMap.get('large'), unit: '%' },
    { id: 'bond10y', metric: metricMap.get('bond10y'), unit: '%' },
    { id: 'spread', metric: metricMap.get('spread'), unit: 'pp' },
  ] as const
  const sources = data.sources ?? []
  const dateTick = (day: string) => day.slice(2, 7)
  const percentileText = (metric?: MarginMetric) =>
    typeof metric?.percentile === 'number'
      ? t('etfShares.dividendYield.stats.percentile', {
          value: Math.round(metric.percentile),
        })
      : ''

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {cards.map((card) => {
          const color = DIVIDEND_YIELD_COLORS[card.id]
          return (
            <div
              key={card.id}
              className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3"
            >
              <span
                className="absolute inset-y-0 left-0 w-0.5"
                style={{ backgroundColor: color }}
              />
              <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                <span
                  className="h-2.5 w-1 rounded-sm"
                  style={{ backgroundColor: color }}
                />
                <span className="truncate">
                  {t(DIVIDEND_YIELD_METRIC_KEYS[card.id])}
                </span>
              </div>
              <div className="mt-1.5 flex items-baseline gap-1">
                <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
                  {formatValue(card.metric?.latest ?? null, 2)}
                </span>
                <span className="shrink-0 text-[10px] text-muted-foreground">
                  {card.unit}
                </span>
              </div>
              <div className="mt-1.5 text-[10px] text-muted-foreground/80">
                {percentileText(card.metric)}
              </div>
              <div
                className={`mt-0.5 font-mono text-[10px] ${marketSignTextClass(card.metric?.delta ?? null)}`}
              >
                {t('etfShares.dividendYield.stats.thirtyDay')}{' '}
                {formatDelta(card.metric?.delta ?? null, 2)}
                {t('etfShares.dividendYield.units.pp')}
              </div>
            </div>
          )
        })}
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: DIVIDEND_YIELD_COLORS.all }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.dividendYield.charts.yieldTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.dividendYield.charts.daily')}
          </span>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
            <p className="text-[11px] text-muted-foreground/80">
              {t('etfShares.dividendYield.charts.yieldHint')}
            </p>
            <ChartLegend items={yieldSeries} />
          </div>
          <ShareChart
            dates={data.dates}
            series={yieldSeries}
            emptyText={t('etfShares.dividendYield.charts.empty')}
            unitLabel={t('etfShares.dividendYield.charts.yUnit')}
            ariaLabel={t('etfShares.dividendYield.charts.yieldTitle')}
            labelByName
            valueUnit="%"
            valueDigits={2}
            sortTooltip={false}
            xTickFormat={dateTick}
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{ backgroundColor: DIVIDEND_YIELD_COLORS.spread }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.dividendYield.charts.spreadTitle')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.dividendYield.charts.daily')}
          </span>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.dividendYield.charts.spreadHint')}
          </span>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <ShareChart
            dates={data.dates}
            series={spreadSeries}
            emptyText={t('etfShares.dividendYield.charts.empty')}
            unitLabel={t('etfShares.dividendYield.charts.spreadYUnit')}
            ariaLabel={t('etfShares.dividendYield.charts.spreadTitle')}
            labelByName
            valueUnit="pp"
            valueDigits={2}
            sortTooltip={false}
            zeroBased
            xTickFormat={dateTick}
          />
        </div>
        <div className="space-y-2 border-t border-border/60 px-4 py-3">
          <div className="text-[11px] font-medium text-muted-foreground">
            {t('etfShares.dividendYield.sourcesTitle')}
          </div>
          <ul className="space-y-1 text-[11px] text-muted-foreground/80">
            {sources.map((source) => (
              <li key={source.id} className="flex flex-wrap gap-x-1.5">
                <span>{source.name}</span>
                <span>· {source.cadence}</span>
                {source.start && (
                  <span>
                    · {t('etfShares.dividendYield.since', { date: source.start })}
                  </span>
                )}
                {source.latest && (
                  <span>
                    · {t('etfShares.dividendYield.latest', { date: source.latest })}
                  </span>
                )}
                {!source.latest && (
                  <span>· {t('etfShares.dividendYield.noSourceData')}</span>
                )}
              </li>
            ))}
          </ul>
          <p className="text-[11px] text-muted-foreground/80">
            {t('etfShares.dividendYield.caveat')}
          </p>
        </div>
      </section>
    </div>
  )
}

function SectorDividendYieldDashboard({ data }: { data: MetricsPayload }) {
  const { t } = useTranslation('configuration')
  const dateTick = (day: string) => day.slice(2, 7)
  const colorByCode = useMemo(
    () =>
      new Map(
        data.metrics.map((metric, index) => [metric.id, sectorSeriesColor(index)]),
      ),
    [data.metrics],
  )
  const sectors = useMemo(
    () =>
      [...data.metrics].sort(
        (left, right) =>
          (right.latest ?? Number.NEGATIVE_INFINITY) -
          (left.latest ?? Number.NEGATIVE_INFINITY),
      ),
    [data.metrics],
  )
  const [selected, setSelected] = useState<Set<string>>(
    () =>
      new Set(
        sectors
          .slice(0, SECTOR_DIVIDEND_DEFAULT_COUNT)
          .map((sector) => sector.id),
      ),
  )
  const toggleSector = (code: string) => {
    setSelected((current) => {
      const next = new Set(current)
      if (next.has(code)) {
        next.delete(code)
      } else {
        next.add(code)
      }
      return next
    })
  }
  const chartSeries: ChartSeries[] = sectors
    .filter((sector) => selected.has(sector.id))
    .map((sector) => ({
      code: sector.id,
      name: sector.label ?? sector.id,
      color: colorByCode.get(sector.id) ?? SECTOR_DIVIDEND_COLOR_FALLBACK,
      values: data.series[sector.id] ?? [],
    }))
  const sources = data.sources ?? []

  return (
    <div className="space-y-4">
      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span
            className="h-4 w-1 rounded"
            style={{
              backgroundColor:
                (sectors[0] && colorByCode.get(sectors[0].id)) ||
                SECTOR_DIVIDEND_COLOR_FALLBACK,
            }}
          />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.sectorDividendYield.charts.title')}
          </h2>
          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
            {t('etfShares.sectorDividendYield.charts.daily')}
          </span>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
            <p className="text-[11px] text-muted-foreground/80">
              {t('etfShares.sectorDividendYield.charts.hint')}
            </p>
            <ChartLegend items={chartSeries} />
          </div>
          <ShareChart
            dates={data.dates}
            series={chartSeries}
            emptyText={
              chartSeries.length > 0
                ? t('etfShares.sectorDividendYield.charts.empty')
                : t('etfShares.sectorDividendYield.charts.emptySelection')
            }
            unitLabel={t('etfShares.sectorDividendYield.charts.yUnit')}
            ariaLabel={t('etfShares.sectorDividendYield.charts.title')}
            labelByName
            valueUnit="%"
            valueDigits={2}
            sortTooltip={false}
            xTickFormat={dateTick}
          />
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.sectorDividendYield.rankingTitle')}
          </h2>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.sectorDividendYield.rankingHint')}
          </span>
        </div>
        <div className="grid grid-cols-2 gap-1.5 p-3 sm:grid-cols-3 md:p-4 lg:grid-cols-4">
          {sectors.map((sector) => {
            const active = selected.has(sector.id)
            const color =
              colorByCode.get(sector.id) ?? SECTOR_DIVIDEND_COLOR_FALLBACK
            return (
              <button
                key={sector.id}
                type="button"
                aria-pressed={active}
                onClick={() => toggleSector(sector.id)}
                className={`flex flex-col gap-0.5 rounded-lg border px-2 py-1.5 text-left transition-colors ${
                  active
                    ? 'border-transparent bg-accent/60'
                    : 'border-border/60 hover:bg-accent/30'
                }`}
              >
                <span className="flex items-center gap-1.5 text-[11px]">
                  <span
                    className="h-2 w-2 shrink-0 rounded-full"
                    style={{
                      backgroundColor: color,
                      opacity: active ? 1 : 0.35,
                    }}
                  />
                  <span className="truncate">{sector.label}</span>
                  <span className="ml-auto font-mono font-medium text-foreground">
                    {formatValue(sector.latest, 2)}
                    {t('etfShares.sectorDividendYield.units.percent')}
                  </span>
                </span>
                <span
                  className={`pl-3.5 font-mono text-[10px] ${marketSignTextClass(sector.delta)}`}
                >
                  {t('etfShares.sectorDividendYield.stats.thirtyDay')}{' '}
                  {formatDelta(sector.delta, 2)}
                  {t('etfShares.sectorDividendYield.units.pp')}
                </span>
              </button>
            )
          })}
        </div>
      </section>

      <section className="card space-y-2 px-4 py-3">
        <div className="text-[11px] font-medium text-muted-foreground">
          {t('etfShares.sectorDividendYield.sourcesTitle')}
        </div>
        <ul className="space-y-1 text-[11px] text-muted-foreground/80">
          {sources.map((source) => (
            <li key={source.id} className="flex flex-wrap gap-x-1.5">
              <span>{source.name}</span>
              <span>· {source.cadence}</span>
              {source.start && (
                <span>
                  · {t('etfShares.sectorDividendYield.since', { date: source.start })}
                </span>
              )}
              {source.latest && (
                <span>
                  · {t('etfShares.sectorDividendYield.latest', { date: source.latest })}
                </span>
              )}
              {!source.latest && (
                <span>· {t('etfShares.sectorDividendYield.noSourceData')}</span>
              )}
            </li>
          ))}
        </ul>
        <p className="text-[11px] text-muted-foreground/80">
          {t('etfShares.sectorDividendYield.caveat')}
        </p>
      </section>
    </div>
  )
}

function DividendWatchDashboard({
  data,
  onChanged,
}: {
  data: WatchPayload
  onChanged: () => void
}) {
  const { t } = useTranslation('configuration')
  const { toast } = useToast()
  const [query, setQuery] = useState('')
  const [searching, setSearching] = useState(false)
  const [candidates, setCandidates] = useState<
    Array<{ symbol: string; name: string; market: string }>
  >([])
  const [addingSymbol, setAddingSymbol] = useState<string | null>(null)
  const [editingCell, setEditingCell] = useState<{
    id: number
    field: 'ratio' | 'year'
  } | null>(null)
  const [editValue, setEditValue] = useState('')
  const [savingId, setSavingId] = useState<number | null>(null)
  const [pendingRemoveId, setPendingRemoveId] = useState<number | null>(null)
  const [removingId, setRemovingId] = useState<number | null>(null)

  const emptyValue = t('etfShares.dividendWatch.emptyValue')
  const formatPercent = (value: number | null, digits = 2) =>
    value == null ? emptyValue : `${value.toFixed(digits)}%`

  const addStock = async (item: { symbol: string; name: string }) => {
    if (addingSymbol) return
    setAddingSymbol(item.symbol)
    try {
      await etfSharesApi.addDividendWatch(item.symbol, item.name)
      toast(
        t('etfShares.dividendWatch.added', { name: item.name || item.symbol }),
        'success',
      )
      setQuery('')
      setCandidates([])
      onChanged()
    } catch (error) {
      toast(
        error instanceof Error
          ? error.message
          : t('etfShares.dividendWatch.addFailed'),
        'error',
      )
    } finally {
      setAddingSymbol(null)
    }
  }

  const runSearch = async () => {
    const keyword = query.trim()
    if (!keyword || searching) return
    setSearching(true)
    setCandidates([])
    setPendingRemoveId(null)
    try {
      const items = await fetchAPI<
        Array<{ symbol: string; name: string; market: string }>
      >(`/stocks/search?q=${encodeURIComponent(keyword)}&market=CN`)
      const rows = items.filter((item) => item.market === 'CN').slice(0, 8)
      if (rows.length === 0) {
        toast(t('etfShares.dividendWatch.searchEmpty'), 'error')
      } else if (rows.length === 1) {
        await addStock(rows[0])
      } else {
        setCandidates(rows)
      }
    } catch (error) {
      toast(
        error instanceof Error
          ? error.message
          : t('etfShares.dividendWatch.searchFailed'),
        'error',
      )
    } finally {
      setSearching(false)
    }
  }

  const startEdit = (row: WatchRow, field: 'ratio' | 'year') => {
    setEditingCell({ id: row.id, field })
    const current =
      field === 'ratio' ? row.committed_payout_ratio : row.committed_expiry_year
    setEditValue(current == null ? '' : String(current))
    setPendingRemoveId(null)
  }

  const persistCommitted = async (
    row: WatchRow,
    ratio: number | null,
    expiryYear: number | null,
  ) => {
    setSavingId(row.id)
    try {
      await etfSharesApi.updateDividendWatch(row.id, ratio, expiryYear)
      setEditingCell(null)
      toast(t('etfShares.dividendWatch.saved'), 'success')
      onChanged()
    } catch (error) {
      toast(
        error instanceof Error
          ? error.message
          : t('etfShares.dividendWatch.saveFailed'),
        'error',
      )
    } finally {
      setSavingId(null)
    }
  }

  const saveField = async (row: WatchRow, field: 'ratio' | 'year') => {
    const raw = editValue.trim()
    const value = raw === '' ? null : Number(raw)
    if (field === 'ratio') {
      if (value !== null && (!Number.isFinite(value) || value < 0 || value > 100)) {
        toast(t('etfShares.dividendWatch.committedInvalid'), 'error')
        return
      }
      if (value === row.committed_payout_ratio) {
        setEditingCell(null)
        return
      }
      await persistCommitted(row, value, row.committed_expiry_year)
      return
    }
    if (value !== null && (!Number.isInteger(value) || value < 2000 || value > 2100)) {
      toast(t('etfShares.dividendWatch.expiryInvalid'), 'error')
      return
    }
    if (value === row.committed_expiry_year) {
      setEditingCell(null)
      return
    }
    await persistCommitted(row, row.committed_payout_ratio, value)
  }

  const renderEditor = (row: WatchRow, field: 'ratio' | 'year') => (
    <span className="inline-flex items-center gap-1">
      <Input
        type="number"
        min={field === 'ratio' ? 0 : 2000}
        max={field === 'ratio' ? 100 : 2100}
        step={field === 'ratio' ? 0.1 : 1}
        value={editValue}
        autoFocus
        onChange={(event) => setEditValue(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault()
            void saveField(row, field)
          }
          if (event.key === 'Escape') setEditingCell(null)
        }}
        className="h-7 w-[76px] text-right text-[12px]"
      />
      <span className="text-[11px] text-muted-foreground">
        {field === 'ratio'
          ? '%'
          : t('etfShares.dividendWatch.yearUnit')}
      </span>
      <Button
        variant="ghost"
        size="sm"
        className="h-7 w-7 p-0"
        onClick={() => void saveField(row, field)}
        disabled={savingId === row.id}
        aria-label={t('etfShares.dividendWatch.save')}
      >
        {savingId === row.id ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
        ) : (
          <Check className="h-3.5 w-3.5" />
        )}
      </Button>
    </span>
  )

  const removeRow = async (row: WatchRow) => {
    if (removingId) return
    setRemovingId(row.id)
    try {
      await etfSharesApi.removeDividendWatch(row.id)
      toast(
        t('etfShares.dividendWatch.removed', { name: row.name || row.symbol }),
        'success',
      )
      setPendingRemoveId(null)
      onChanged()
    } catch (error) {
      toast(
        error instanceof Error
          ? error.message
          : t('etfShares.dividendWatch.removeFailed'),
        'error',
      )
    } finally {
      setRemovingId(null)
    }
  }

  return (
    <div className="space-y-4">
      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
          <span className="h-4 w-1 rounded bg-teal-600" />
          <h2 className="text-[13px] font-semibold">
            {t('etfShares.dividendWatch.tableTitle')}
          </h2>
          <Badge variant="secondary" className="text-[10px]">
            {t('etfShares.dividendWatch.count', { count: data.rows.length })}
          </Badge>
          {data.as_of && (
            <span className="ml-auto font-mono text-[11px] text-muted-foreground">
              {data.as_of}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 border-b border-border/60 px-4 py-3">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  event.preventDefault()
                  void runSearch()
                }
              }}
              placeholder={t('etfShares.dividendWatch.addPlaceholder')}
              className="h-8 pl-8 text-[12px]"
              aria-label={t('etfShares.dividendWatch.addPlaceholder')}
            />
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void runSearch()}
            disabled={searching || !query.trim()}
          >
            {searching ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Search className="h-3.5 w-3.5" />
            )}
            {t('etfShares.dividendWatch.search')}
          </Button>
        </div>

        {candidates.length > 0 && (
          <div className="flex flex-wrap gap-1.5 border-b border-border/60 bg-accent/20 px-4 py-2">
            {candidates.map((item) => (
              <button
                key={item.symbol}
                type="button"
                onClick={() => void addStock(item)}
                disabled={addingSymbol !== null}
                className="flex items-center gap-1.5 rounded-md border border-border/70 px-2 py-1 text-[11px] text-foreground/80 transition-colors hover:bg-accent/50 disabled:opacity-50"
              >
                <Plus className="h-3 w-3" />
                <span>{item.name || item.symbol}</span>
                <span className="font-mono text-[10px] text-muted-foreground">
                  {item.symbol}
                </span>
              </button>
            ))}
          </div>
        )}

        {data.rows.length === 0 ? (
          <div className="flex h-[240px] flex-col items-center justify-center gap-2 px-6 text-center">
            <p className="text-[13px] text-muted-foreground">
              {t('etfShares.dividendWatch.empty')}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto scrollbar-none">
            <table className="w-full min-w-[720px] text-[12px]">
              <thead className="sticky top-0 bg-card/95 backdrop-blur">
                <tr className="border-b border-border/60 text-left text-[11px] text-muted-foreground">
                  <th className="px-4 py-2 font-medium">
                    {t('etfShares.dividendWatch.columns.code')}
                  </th>
                  <th className="px-3 py-2 font-medium">
                    {t('etfShares.dividendWatch.columns.name')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.dividendWatch.columns.yield')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.dividendWatch.columns.payout')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.dividendWatch.columns.committed')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('etfShares.dividendWatch.columns.expiry')}
                  </th>
                  <th className="px-4 py-2 text-right font-medium">
                    {t('etfShares.dividendWatch.columns.actions')}
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row) => {
                  const editing = editingCell?.id === row.id
                  const editingField = editing ? editingCell?.field : null
                  const pending = pendingRemoveId === row.id
                  return (
                    <tr
                      key={row.id}
                      className="border-b border-border/40 last:border-0 hover:bg-accent/20"
                    >
                      <td className="px-4 py-2 font-mono text-[11px] text-muted-foreground">
                        {row.symbol}
                      </td>
                      <td className="px-3 py-2">
                        <span className="text-foreground">{row.name || row.symbol}</span>
                        {row.price != null && (
                          <span className="ml-1.5 font-mono text-[10px] text-muted-foreground">
                            {row.price.toFixed(2)}
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2 text-right font-mono">
                        <span
                          className={
                            row.dividend_yield == null
                              ? 'text-muted-foreground'
                              : 'font-semibold text-foreground'
                          }
                          title={t('etfShares.dividendWatch.yieldHint')}
                        >
                          {formatPercent(row.dividend_yield)}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right font-mono">
                        <span
                          className={
                            row.payout_ratio == null
                              ? 'text-muted-foreground'
                              : 'text-foreground'
                          }
                          title={t('etfShares.dividendWatch.payoutHint')}
                        >
                          {formatPercent(row.payout_ratio)}
                        </span>
                        {row.payout_year != null && (
                          <span className="ml-1 text-[10px] text-muted-foreground">
                            {t('etfShares.dividendWatch.payoutYear', {
                              year: row.payout_year,
                            })}
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2 text-right">
                        {editing && editingField === 'ratio' ? (
                          renderEditor(row, 'ratio')
                        ) : (
                          <button
                            type="button"
                            onClick={() => startEdit(row, 'ratio')}
                            className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-[12px] hover:bg-accent/50"
                            title={t('etfShares.dividendWatch.committedEdit')}
                          >
                            {formatPercent(row.committed_payout_ratio, 1)}
                            <Pencil className="h-3 w-3 text-muted-foreground" />
                          </button>
                        )}
                      </td>
                      <td className="px-3 py-2 text-right">
                        {editing && editingField === 'year' ? (
                          renderEditor(row, 'year')
                        ) : (
                          <button
                            type="button"
                            onClick={() => startEdit(row, 'year')}
                            className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-[12px] hover:bg-accent/50"
                            title={t('etfShares.dividendWatch.expiryEdit')}
                          >
                            {row.committed_expiry_year == null
                              ? emptyValue
                              : t('etfShares.dividendWatch.expiryValue', {
                                  year: row.committed_expiry_year,
                                })}
                            <Pencil className="h-3 w-3 text-muted-foreground" />
                          </button>
                        )}
                      </td>
                      <td className="px-4 py-2 text-right">
                        <Button
                          variant={pending ? 'destructive' : 'ghost'}
                          size="sm"
                          className="h-7 px-2 text-[11px]"
                          onClick={() => {
                            if (pending) {
                              void removeRow(row)
                            } else {
                              setPendingRemoveId(row.id)
                              setEditingCell(null)
                            }
                          }}
                          disabled={removingId === row.id}
                          aria-label={
                            pending
                              ? t('etfShares.dividendWatch.removeConfirm')
                              : t('etfShares.dividendWatch.remove')
                          }
                        >
                          {removingId === row.id ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <Trash2 className="h-3.5 w-3.5" />
                          )}
                          {pending && t('etfShares.dividendWatch.removeConfirm')}
                        </Button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}

        <div className="space-y-1.5 border-t border-border/60 px-4 py-3">
          <p className="text-[11px] text-muted-foreground/80">
            {t('etfShares.dividendWatch.caveat')}
          </p>
          {data.sources && data.sources.length > 0 && (
            <ul className="space-y-0.5 text-[11px] text-muted-foreground/70">
              {data.sources.map((source) => (
                <li key={source.id} className="flex flex-wrap gap-x-1.5">
                  <span>{source.name}</span>
                  <span>· {source.cadence}</span>
                  {source.latest && (
                    <span>
                      · {t('etfShares.dividendWatch.latest', { date: source.latest })}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
    </div>
  )
}

function UsCompareDashboard({ refreshSignal = 0 }: { refreshSignal?: number }) {
  const { t } = useTranslation('configuration')
  const { toast } = useToast()
  const [range, setRange] = useState<'ytd' | '1y' | '3y'>('ytd')
  const [symbols, setSymbols] = useState<string[]>(US_COMPARE_DEFAULT_SYMBOLS)
  const [input, setInput] = useState('')
  const [data, setData] = useState<ComparePayload | null>(null)
  const [loading, setLoading] = useState(true)
  const [reloadToken, setReloadToken] = useState(0)
  const handledSignal = useRef(0)

  useEffect(() => {
    if (refreshSignal <= handledSignal.current) return
    handledSignal.current = refreshSignal
    setReloadToken((current) => current + 1)
  }, [refreshSignal])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    etfSharesApi
      .usCompare(symbols, range, reloadToken > 0)
      .then((payload) => {
        if (cancelled) return
        setData(payload)
        setLoading(false)
      })
      .catch((error) => {
        if (cancelled) return
        setLoading(false)
        toast(
          error instanceof Error ? error.message : t('etfShares.usCompare.noData'),
          'error',
        )
      })
    return () => {
      cancelled = true
    }
  }, [symbols, range, reloadToken, toast, t])

  const colorFor = (code: string) => {
    const index = symbols.indexOf(code)
    return US_COMPARE_COLORS[(index < 0 ? 0 : index) % US_COMPARE_COLORS.length]
  }

  const addSymbol = (event: FormEvent) => {
    event.preventDefault()
    const code = input.trim().toUpperCase()
    if (!/^[A-Z][A-Z0-9]{0,9}$/.test(code)) {
      toast(t('etfShares.usCompare.invalidSymbol'), 'error')
      return
    }
    if (symbols.includes(code)) {
      setInput('')
      return
    }
    if (symbols.length >= US_COMPARE_MAX) {
      toast(t('etfShares.usCompare.limitNote', { count: US_COMPARE_MAX }), 'error')
      return
    }
    setSymbols([...symbols, code])
    setInput('')
  }

  const removeSymbol = (code: string) => {
    if (symbols.length <= 1) return
    setSymbols(symbols.filter((item) => item !== code))
  }

  const labelByCode = new Map(
    (data?.items ?? []).map((item) => [item.code, item.label]),
  )
  const chartSeries: ChartSeries[] = data
    ? data.symbols.map((code) => ({
        code,
        name: labelByCode.get(code) ?? code,
        color: colorFor(code),
        values: data.series[code] ?? [],
      }))
    : []

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <div className="inline-flex items-center rounded-lg border border-border/60 p-0.5 text-[11px]">
          {US_COMPARE_RANGES.map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => setRange(item)}
              aria-pressed={range === item}
              className={`rounded-md px-2.5 py-1 transition-colors ${
                range === item
                  ? 'bg-accent/70 font-medium text-foreground'
                  : 'text-muted-foreground'
              }`}
            >
              {t(`etfShares.usCompare.ranges.${item}`)}
            </button>
          ))}
        </div>
        <form onSubmit={addSymbol} className="flex items-center gap-1.5">
          <Input
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder={t('etfShares.usCompare.addPlaceholder')}
            aria-label={t('etfShares.usCompare.symbolsTitle')}
            className="h-8 w-[150px] font-mono text-[12px] uppercase"
          />
          <Button
            type="submit"
            variant="outline"
            size="sm"
            disabled={symbols.length >= US_COMPARE_MAX}
          >
            <Plus className="h-3.5 w-3.5" />
            {t('etfShares.usCompare.add')}
          </Button>
        </form>
        <span className="text-[11px] text-muted-foreground/80">
          {t('etfShares.usCompare.maxNote', { count: US_COMPARE_MAX })}
        </span>
        <div className="ml-auto flex items-center gap-2">
          {data?.as_of && (
            <span className="font-mono text-[11px] text-muted-foreground">{data.as_of}</span>
          )}
          <Button
            variant="outline"
            size="sm"
            onClick={() => setReloadToken((current) => current + 1)}
            disabled={loading}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            {t('etfShares.refresh')}
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {symbols.map((code) => {
          const label = labelByCode.get(code)
          return (
            <span
              key={code}
              className="flex items-center gap-1.5 rounded-md border border-border/70 px-2 py-1 text-[11px]"
            >
              <span
                className="h-2 w-2 shrink-0 rounded-sm"
                style={{ backgroundColor: colorFor(code) }}
              />
              <span className="max-w-[180px] truncate">{label ?? code}</span>
              {label && label !== code && (
                <span className="font-mono text-[10px] text-muted-foreground/70">
                  {code}
                </span>
              )}
              <button
                type="button"
                onClick={() => removeSymbol(code)}
                disabled={symbols.length <= 1}
                aria-label={t('etfShares.usCompare.remove', { code })}
                className="text-muted-foreground/70 transition-colors hover:text-foreground disabled:opacity-30"
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          )
        })}
      </div>

      {loading && !data ? (
        <section className="card flex h-[320px] items-center justify-center gap-2 text-[13px] text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" />
          {t('etfShares.usCompare.loading')}
        </section>
      ) : !data || data.items.length === 0 ? (
        <section className="card flex h-[320px] flex-col items-center justify-center gap-2 px-6 text-center">
          <p className="text-[13px] text-muted-foreground">
            {t('etfShares.usCompare.noData')}
          </p>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setReloadToken((current) => current + 1)}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            {t('etfShares.refresh')}
          </Button>
        </section>
      ) : (
        <>
          <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-5">
            {data.items.map((item) => (
              <div
                key={item.code}
                className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3"
              >
                <div className="flex items-center gap-1.5">
                  <span
                    className="h-2 w-2 shrink-0 rounded-sm"
                    style={{ backgroundColor: colorFor(item.code) }}
                  />
                  <span
                    className="truncate text-[11px] text-muted-foreground"
                    title={item.code}
                  >
                    {item.label}
                  </span>
                  <span className="ml-auto shrink-0 font-mono text-[10px] text-muted-foreground/70">
                    {item.latest_date}
                  </span>
                </div>
                <div
                  className={`mt-1.5 font-mono text-[22px] font-bold leading-none ${marketSignTextClass(item.latest)}`}
                >
                  {formatDelta(item.latest)}%
                </div>
                <div className="mt-1.5 text-[10px] text-muted-foreground/80">
                  <span className="font-mono">{item.code}</span>
                  {item.start_date && (
                    <>
                      {' · '}
                      {t('etfShares.usCompare.startDate', { date: item.start_date })}
                    </>
                  )}
                </div>
              </div>
            ))}
          </section>

          <section className="card overflow-hidden">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-border/60 px-4 py-2.5">
              <span
                className="h-4 w-1 rounded"
                style={{ backgroundColor: US_COMPARE_COLORS[0] }}
              />
              <h2 className="text-[13px] font-semibold">
                {t('etfShares.usCompare.charts.title')}
              </h2>
              <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                {data.range_label}
              </span>
              <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                {t('etfShares.usCompare.metricLabel')}
              </span>
              <span className="ml-auto font-mono text-[11px] text-muted-foreground">
                {t('etfShares.usCompare.updatedCount', {
                  count: data.coverage.trading_days,
                })}
              </span>
            </div>
            <div className="px-2 pb-2 pt-3 md:px-4">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
                <p className="text-[11px] text-muted-foreground/80">
                  {t('etfShares.usCompare.charts.hint')}
                </p>
                <ChartLegend
                  items={data.items.map((item) => ({
                    code: item.code,
                    name: `${item.label} ${formatDelta(item.latest)}%`,
                    color: colorFor(item.code),
                  }))}
                />
              </div>
              <ShareChart
                dates={data.dates}
                series={chartSeries}
                emptyText={t('etfShares.usCompare.charts.empty')}
                unitLabel={t('etfShares.usCompare.charts.yUnit')}
                ariaLabel={t('etfShares.usCompare.charts.title')}
                labelByName
                valueUnit="%"
                valueDigits={2}
                zeroBased
                xTickFormat={
                  range === 'ytd'
                    ? (date) => date.slice(5)
                    : (date) => date.slice(0, 7)
                }
                yTickFormat={(value, step) => `${tickLabel(value, step)}%`}
              />
            </div>
            {data.missing.length > 0 && (
              <p className="border-t border-border/60 px-4 py-2 text-[11px] text-amber-600 dark:text-amber-400">
                {t('etfShares.usCompare.missing', {
                  symbols: data.missing.join(', '),
                })}
              </p>
            )}
            <div className="space-y-2 border-t border-border/60 px-4 py-3">
              <div className="text-[11px] font-medium text-muted-foreground">
                {t('etfShares.usCompare.sourcesTitle')}
              </div>
              <ul className="space-y-1 text-[11px] text-muted-foreground/80">
                {data.sources.map((source) => (
                  <li key={source.id} className="flex flex-wrap gap-x-1.5">
                    <span>{source.name}</span>
                    {source.cadence && <span>· {source.cadence}</span>}
                  </li>
                ))}
              </ul>
              <p className="text-[11px] text-muted-foreground/80">
                {t('etfShares.usCompare.caveat')}
              </p>
            </div>
          </section>
        </>
      )}
    </div>
  )
}

function FundCard({
  fund,
  color,
  active,
  unit,
  onClick,
}: {
  fund: FundSeries
  color: string
  active: boolean
  unit: string
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`rounded-xl border p-3 text-left transition-colors ${
        active ? 'bg-accent/30' : 'border-border/60 bg-card/60 hover:bg-accent/20'
      }`}
      style={active ? { borderColor: color } : undefined}
      title={fund.latest_date ?? undefined}
    >
      <div className="flex items-center gap-1.5">
        <span className="h-1.5 w-1.5 shrink-0 rounded-full" style={{ backgroundColor: color }} />
        <span className="truncate text-[11px] text-muted-foreground">{fund.name}</span>
      </div>
      <div className="mt-0.5 font-mono text-[10px] text-muted-foreground/70">{fund.code}</div>
      <div className="mt-1.5 flex items-baseline gap-1">
        <span className="font-mono text-[17px] font-bold leading-none text-foreground">
          {formatValue(fund.latest)}
        </span>
        <span className="text-[10px] text-muted-foreground">{unit}</span>
      </div>
      <div className={`mt-1 font-mono text-[11px] ${marketSignTextClass(fund.delta)}`}>
        {formatDelta(fund.delta)}
        {unit}
        <span className="ml-1">({formatPercent(fund.delta_pct)})</span>
      </div>
    </button>
  )
}

const NATIONAL_TEAM_POLL_MS = 5000
const NATIONAL_TEAM_LIVE_POLL_MS = 30_000
const NATIONAL_TEAM_COLORS: Record<string, string> = {
  scale_total: '#d97706',
  net_buy_cumulative: '#0ea5e9',
  net_buy_daily: '#7c3aed',
  scale_hs300: '#e5484d',
  scale_sz50: '#f59e0b',
  scale_zz500: '#3b82f6',
  scale_zz1000: '#16a34a',
  scale_cyb: '#a855f7',
  scale_kc50: '#0891b2',
}
const NATIONAL_TEAM_NET_COLOR = '#0ea5e9'
const NATIONAL_TEAM_NUMBER_FIELDS: Array<{
  key: keyof NationalTeamConfig
  labelKey:
    | 'etfShares.nationalTeam.config.volumeRatioThreshold'
    | 'etfShares.nationalTeam.config.premiumThresholdPct'
    | 'etfShares.nationalTeam.config.minTurnoverYi'
    | 'etfShares.nationalTeam.config.dailyNetBuyThresholdYi'
    | 'etfShares.nationalTeam.config.cooldownMinutes'
  step: number
}> = [
  {
    key: 'volume_ratio_threshold',
    labelKey: 'etfShares.nationalTeam.config.volumeRatioThreshold',
    step: 0.1,
  },
  {
    key: 'premium_threshold_pct',
    labelKey: 'etfShares.nationalTeam.config.premiumThresholdPct',
    step: 0.05,
  },
  {
    key: 'min_turnover_yi',
    labelKey: 'etfShares.nationalTeam.config.minTurnoverYi',
    step: 1,
  },
  {
    key: 'daily_net_buy_threshold_yi',
    labelKey: 'etfShares.nationalTeam.config.dailyNetBuyThresholdYi',
    step: 5,
  },
  {
    key: 'cooldown_minutes',
    labelKey: 'etfShares.nationalTeam.config.cooldownMinutes',
    step: 5,
  },
]


const MEMORY_INDEX_COLORS = {
  dram: '#e5484d',
  nand: '#f59e0b',
  tightness: '#6366f1',
  item: '#0ea5e9',
}

function MemoryStatCard({
  label,
  value,
  unit,
  footnote,
  delta,
  color,
}: {
  label: string
  value: string
  unit?: string
  footnote?: string
  delta?: number | null
  color: string
}) {
  return (
    <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-3">
      <span
        className="absolute inset-y-0 left-0 w-0.5"
        style={{ backgroundColor: color }}
      />
      <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
        <span
          className="h-2.5 w-1 rounded-sm"
          style={{ backgroundColor: color }}
        />
        <span className="truncate">{label}</span>
      </div>
      <div className="mt-1.5 flex items-baseline gap-1">
        <span className="font-mono text-[19px] font-bold leading-none text-foreground md:text-[21px]">
          {value}
        </span>
        {unit && (
          <span className="shrink-0 text-[10px] text-muted-foreground">{unit}</span>
        )}
      </div>
      {typeof delta === 'number' && (
        <div className={`mt-1 font-mono text-[11px] ${marketSignTextClass(delta)}`}>
          {formatPercent(delta)}
        </div>
      )}
      {footnote && (
        <div className="mt-1 text-[10px] text-muted-foreground/80">{footnote}</div>
      )}
    </div>
  )
}

function MemoryComputeDashboard({ data }: { data: MemoryComputePayload }) {
  const { t } = useTranslation('configuration')
  const [tab, setTab] = useState<'memory' | 'gpu' | 'tightness' | 'sources'>('memory')
  const [itemId, setItemId] = useState(data.memory.items[0]?.id ?? '')

  const dram = data.memory.indices.dram
  const nand = data.memory.indices.nand
  const indexDates = useMemo(
    () => Array.from(new Set([...(dram?.dates ?? []), ...(nand?.dates ?? [])])).sort(),
    [dram, nand],
  )
  const alignValues = (series: MemoryIndexSeries | undefined) => {
    if (!series) return indexDates.map(() => null)
    const map = new Map(series.dates.map((day, index) => [day, series.values[index] ?? null]))
    return indexDates.map((day) => map.get(day) ?? null)
  }
  const selectedItem =
    data.memory.items.find((item) => item.id === itemId) ?? data.memory.items[0] ?? null
  const itemDdr5 = data.memory.items.find((item) => item.id === 'cfm_ddr5_16gb')
  const itemNand = data.memory.items.find((item) => item.id === 'cfm_nand_512gb')

  const cadenceLabel = (cadence: string) =>
    cadence === 'daily'
      ? t('etfShares.memoryCompute.cadence.daily')
      : cadence === 'weekly'
        ? t('etfShares.memoryCompute.cadence.weekly')
        : cadence === 'monthly'
          ? t('etfShares.memoryCompute.cadence.monthly')
          : cadence === 'intraday'
            ? t('etfShares.memoryCompute.cadence.intraday')
            : cadence === 'realtime'
              ? t('etfShares.memoryCompute.cadence.realtime')
              : cadence === 'daily/weekly/monthly'
                ? t('etfShares.memoryCompute.cadence.dailyWeeklyMonthly')
                : cadence === 'daily/weekly'
                  ? t('etfShares.memoryCompute.cadence.dailyWeekly')
                  : cadence
  const statusLabel = (status: string) =>
    status === 'fresh'
      ? t('etfShares.memoryCompute.sources.statusFresh')
      : status === 'cached'
        ? t('etfShares.memoryCompute.sources.statusCached')
        : status === 'stale'
          ? t('etfShares.memoryCompute.sources.statusStale')
          : t('etfShares.memoryCompute.sources.statusMissing')
  const tableLabel = (tableId: string) =>
    tableId === 'wafer_spot'
      ? t('etfShares.memoryCompute.memory.tables.wafer_spot')
      : tableId === 'dram_chip'
        ? t('etfShares.memoryCompute.memory.tables.dram_chip')
        : t('etfShares.memoryCompute.memory.tables.server_rdimm')
  const subscoreLabel = (id: string) =>
    id === 'rent_momentum'
      ? t('etfShares.memoryCompute.tightness.subscores.rent_momentum')
      : id === 'supply_discount'
        ? t('etfShares.memoryCompute.tightness.subscores.supply_discount')
        : id === 'domestic_spread'
          ? t('etfShares.memoryCompute.tightness.subscores.domestic_spread')
          : id === 'demand_proxy'
            ? t('etfShares.memoryCompute.tightness.subscores.demand_proxy')
            : t('etfShares.memoryCompute.tightness.subscores.inventory')
  const levelLabel = (level: string) =>
    level === 'loose'
      ? t('etfShares.memoryCompute.tightness.levelLoose')
      : level === 'balanced'
        ? t('etfShares.memoryCompute.tightness.levelBalanced')
        : level === 'tight'
          ? t('etfShares.memoryCompute.tightness.levelTight')
          : t('etfShares.memoryCompute.tightness.levelUnknown')

  const tabs: Array<{ id: typeof tab; label: string }> = [
    { id: 'memory', label: t('etfShares.memoryCompute.tabs.memory') },
    { id: 'gpu', label: t('etfShares.memoryCompute.tabs.gpu') },
    { id: 'tightness', label: t('etfShares.memoryCompute.tabs.tightness') },
    { id: 'sources', label: t('etfShares.memoryCompute.tabs.sources') },
  ]

  const renderHeadphonesNote = (text: string) => (
    <p className="text-[11px] leading-relaxed text-muted-foreground/80">{text}</p>
  )

  return (
    <div className="space-y-4">
      <section className="card overflow-hidden">
        <div className="flex flex-col gap-3 p-3 md:p-4">
          <div className="flex flex-wrap items-center gap-1.5">
            {tabs.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                aria-pressed={tab === item.id}
                className={`rounded-full border px-3 py-1 text-[11px] transition-colors ${
                  tab === item.id
                    ? 'border-transparent bg-accent/70 font-medium text-foreground'
                    : 'border-border/60 text-muted-foreground hover:bg-accent/30'
                }`}
              >
                {item.label}
              </button>
            ))}
            <span className="ml-auto flex flex-wrap items-center gap-1.5 text-[10px] text-muted-foreground/80">
              <Badge variant="secondary" className="text-[10px]">
                {t('etfShares.memoryCompute.asOf', {
                  date: data.as_of ?? '--',
                })}
              </Badge>
              <Badge variant="secondary" className="text-[10px]">
                {t('etfShares.memoryCompute.sourcesSummary', {
                  ready: data.coverage.trading_days,
                  total: data.coverage.target,
                })}
              </Badge>
            </span>
          </div>
          {renderHeadphonesNote(t('etfShares.memoryCompute.caveat'))}
        </div>
      </section>

      {tab === 'memory' && (
        <div className="space-y-4">
          <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            <MemoryStatCard
              label={t('etfShares.memoryCompute.memory.indexDram')}
              value={formatValue(dram?.latest ?? null, 2)}
              unit={t('etfShares.memoryCompute.memory.indexPoint')}
              delta={dram?.delta_pct ?? null}
              color={MEMORY_INDEX_COLORS.dram}
              footnote={t('etfShares.memoryCompute.memory.latestDate', {
                date: dram?.latest_date ?? '--',
              })}
            />
            <MemoryStatCard
              label={t('etfShares.memoryCompute.memory.indexNand')}
              value={formatValue(nand?.latest ?? null, 2)}
              unit={t('etfShares.memoryCompute.memory.indexPoint')}
              delta={nand?.delta_pct ?? null}
              color={MEMORY_INDEX_COLORS.nand}
              footnote={t('etfShares.memoryCompute.memory.latestDate', {
                date: nand?.latest_date ?? '--',
              })}
            />
            <MemoryStatCard
              label={itemDdr5?.name ?? t('etfShares.memoryCompute.memory.itemDdr5')}
              value={itemDdr5 ? formatValue(itemDdr5.latest, 2) : '--'}
              unit="USD"
              delta={itemDdr5?.delta_pct ?? null}
              color={MEMORY_INDEX_COLORS.item}
              footnote={t('etfShares.memoryCompute.memory.itemSourceLine', {
                cadence: cadenceLabel(itemDdr5?.cadence ?? 'weekly'),
                date: itemDdr5?.latest_date ?? '--',
              })}
            />
            <MemoryStatCard
              label={itemNand?.name ?? t('etfShares.memoryCompute.memory.itemNand512')}
              value={itemNand ? formatValue(itemNand.latest, 2) : '--'}
              unit="USD"
              delta={itemNand?.delta_pct ?? null}
              color={MEMORY_INDEX_COLORS.nand}
              footnote={t('etfShares.memoryCompute.memory.itemSourceLine', {
                cadence: cadenceLabel(itemNand?.cadence ?? 'daily'),
                date: itemNand?.latest_date ?? '--',
              })}
            />
          </section>

          <section className="card overflow-hidden">
            <div className="border-b border-border/60 px-4 py-3">
              <div className="text-[13px] font-semibold">
                {t('etfShares.memoryCompute.memory.indicesTitle')}
              </div>
              <p className="mt-0.5 text-[11px] text-muted-foreground/80">
                {t('etfShares.memoryCompute.memory.indicesHint', {
                  dramDate: dram?.latest_date ?? '--',
                  nandDate: nand?.latest_date ?? '--',
                })}
              </p>
            </div>
            <div className="px-2 pb-2 pt-3 md:px-4">
              <ShareChart
                dates={indexDates}
                series={[
                  {
                    code: 'dram',
                    name: t('etfShares.memoryCompute.memory.indexDram'),
                    color: MEMORY_INDEX_COLORS.dram,
                    values: alignValues(dram),
                  },
                  {
                    code: 'nand',
                    name: t('etfShares.memoryCompute.memory.indexNand'),
                    color: MEMORY_INDEX_COLORS.nand,
                    values: alignValues(nand),
                  },
                ]}
                emptyText={t('etfShares.memoryCompute.common.noData')}
                unitLabel={t('etfShares.memoryCompute.memory.indexPoint')}
                ariaLabel={t('etfShares.memoryCompute.memory.indicesTitle')}
                labelByName
                valueDigits={2}
              />
            </div>
            <div className="border-t border-border/60 px-4 py-2.5 text-[11px] text-muted-foreground/80">
              {t('etfShares.memoryCompute.memory.sourceNote')}
            </div>
          </section>

          <div className="grid gap-4 xl:grid-cols-2 min-[1840px]:grid-cols-3">
            {data.memory.tables.map((table) => (
              <section key={table.id} className="card overflow-hidden">
                <div className="border-b border-border/60 px-4 py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-[13px] font-semibold">{tableLabel(table.id)}</h3>
                    <Badge variant="secondary" className="text-[10px]">
                      {t('etfShares.memoryCompute.common.source')}: CFM
                    </Badge>
                    <Badge variant="secondary" className="text-[10px]">
                      {table.id === 'wafer_spot'
                        ? t('etfShares.memoryCompute.cadence.daily')
                        : table.id === 'dram_chip'
                          ? t('etfShares.memoryCompute.cadence.weekly')
                          : t('etfShares.memoryCompute.cadence.monthly')}
                    </Badge>
                    {table.as_of && (
                      <Badge variant="secondary" className="text-[10px]">
                        {t('etfShares.memoryCompute.memory.latestDate', {
                          date: table.as_of,
                        })}
                      </Badge>
                    )}
                  </div>
                  <p className="mt-1 text-[11px] text-muted-foreground/80">
                    {t('etfShares.memoryCompute.memory.tableUnitHint')}
                  </p>
                </div>
                <div className="overflow-x-auto scrollbar">
                  <table className="w-full min-w-[520px] text-left text-[11px]">
                    <thead>
                      <tr className="border-b border-border/60 text-[10px] text-muted-foreground">
                        <th className="px-3 py-1.5 font-medium">
                          {t('etfShares.memoryCompute.memory.table.product')}
                        </th>
                        <th className="px-3 py-1.5 text-right font-medium">
                          {t('etfShares.memoryCompute.memory.table.price')}
                        </th>
                        <th className="px-3 py-1.5 text-right font-medium">
                          {t('etfShares.memoryCompute.memory.table.changePct')}
                        </th>
                        <th className="px-3 py-1.5 text-right font-medium">
                          {t('etfShares.memoryCompute.memory.table.prev')}
                        </th>
                        <th className="px-3 py-1.5 text-right font-medium">
                          {t('etfShares.memoryCompute.memory.table.high')}
                        </th>
                        <th className="px-3 py-1.5 text-right font-medium">
                          {t('etfShares.memoryCompute.memory.table.low')}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {table.rows.map((row) => (
                        <tr
                          key={row.name}
                          className="border-b border-border/40 last:border-b-0"
                        >
                          <td className="px-3 py-1.5 text-foreground/90">{row.name}</td>
                          <td className="px-3 py-1.5 text-right font-mono text-foreground">
                            ${formatValue(row.price, 2)}
                          </td>
                          <td
                            className={`px-3 py-1.5 text-right font-mono ${marketSignTextClass(
                              row.change_pct,
                            )}`}
                          >
                            {formatPercent(row.change_pct)}
                          </td>
                          <td className="px-3 py-1.5 text-right font-mono text-muted-foreground">
                            {row.prev === null ? '--' : `$${formatValue(row.prev, 2)}`}
                          </td>
                          <td className="px-3 py-1.5 text-right font-mono text-muted-foreground">
                            {row.high === null ? '--' : `$${formatValue(row.high, 2)}`}
                          </td>
                          <td className="px-3 py-1.5 text-right font-mono text-muted-foreground">
                            {row.low === null ? '--' : `$${formatValue(row.low, 2)}`}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            ))}
          </div>

          <section className="card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 px-4 py-3">
              <div>
                <div className="text-[13px] font-semibold">
                  {t('etfShares.memoryCompute.memory.itemsTitle')}
                </div>
                <p className="mt-0.5 text-[11px] text-muted-foreground/80">
                  {t('etfShares.memoryCompute.memory.itemsHint')}
                </p>
              </div>
              {selectedItem && (
                <Badge variant="secondary" className="text-[10px]">
                  {t('etfShares.memoryCompute.common.source')}: CFM ·{' '}
                  {t('etfShares.memoryCompute.memory.itemSourceLine', {
                    cadence: cadenceLabel(selectedItem.cadence),
                    date: selectedItem.latest_date,
                  })}
                </Badge>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-1.5 px-4 pt-3">
              {data.memory.items.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setItemId(item.id)}
                  aria-pressed={selectedItem?.id === item.id}
                  className={`rounded-md border px-2 py-1 text-[11px] transition-colors ${
                    selectedItem?.id === item.id
                      ? 'border-transparent bg-accent/70 font-medium text-foreground'
                      : 'border-border/60 text-muted-foreground hover:bg-accent/30'
                  }`}
                >
                  {item.name}
                  <span className="ml-1 text-[10px] text-muted-foreground/70">
                    {cadenceLabel(item.cadence)}
                  </span>
                </button>
              ))}
            </div>
            <div className="px-2 pb-2 pt-3 md:px-4">
              {selectedItem ? (
                <ShareChart
                  dates={selectedItem.dates}
                  series={[
                    {
                      code: selectedItem.id,
                      name: selectedItem.name,
                      color: MEMORY_INDEX_COLORS.item,
                      values: selectedItem.values,
                    },
                  ]}
                  emptyText={t('etfShares.memoryCompute.common.noData')}
                  unitLabel="USD"
                  ariaLabel={selectedItem.name}
                  labelByName
                  valueUnit=" USD"
                  valueDigits={2}
                />
              ) : (
                <div className="flex h-[220px] items-center justify-center text-[13px] text-muted-foreground">
                  {t('etfShares.memoryCompute.common.noData')}
                </div>
              )}
            </div>
            <div className="border-t border-border/60 px-4 py-2.5 space-y-1">
              {renderHeadphonesNote(t('etfShares.memoryCompute.memory.sourceNote'))}
              {renderHeadphonesNote(t('etfShares.memoryCompute.memory.contractNote'))}
            </div>
          </section>

          <div className="grid gap-4 xl:grid-cols-3">
            <section className="card overflow-hidden xl:col-span-2">
              <div className="border-b border-border/60 px-4 py-3">
                <div className="text-[13px] font-semibold">
                  {t('etfShares.memoryCompute.memory.crossTitle')}
                </div>
                <p className="mt-0.5 text-[11px] text-muted-foreground/80">
                  {t('etfShares.memoryCompute.memory.crossHint')}
                </p>
              </div>
              <div className="space-y-3 p-3 md:p-4">
                {data.memory.cross_check.tables.map((table) => (
                  <div key={table.id} className="overflow-x-auto scrollbar">
                    <div className="mb-1.5 flex flex-wrap items-center gap-1.5 text-[11px] font-medium text-foreground/90">
                      <span>
                        {table.id === 'tf_dram_spot'
                          ? t('etfShares.memoryCompute.memory.crossDram')
                          : t('etfShares.memoryCompute.memory.crossWafer')}
                      </span>
                      <Badge variant="secondary" className="text-[10px]">
                        {t('etfShares.memoryCompute.memory.crossBadge')}
                      </Badge>
                      <Badge variant="secondary" className="text-[10px]">
                        {t('etfShares.memoryCompute.memory.crossAvgLabel')}
                      </Badge>
                    </div>
                    <table className="w-full min-w-[460px] text-left text-[11px]">
                      <thead>
                        <tr className="border-b border-border/60 text-[10px] text-muted-foreground">
                          <th className="px-2 py-1.5 font-medium">
                            {t('etfShares.memoryCompute.memory.table.product')}
                          </th>
                          <th className="px-2 py-1.5 text-right font-medium">
                            {t('etfShares.memoryCompute.memory.table.avg')}
                          </th>
                          <th className="px-2 py-1.5 text-right font-medium">
                            {t('etfShares.memoryCompute.memory.table.changePct')}
                          </th>
                          <th className="px-2 py-1.5 text-right font-medium">
                            {t('etfShares.memoryCompute.memory.table.high')}
                          </th>
                          <th className="px-2 py-1.5 text-right font-medium">
                            {t('etfShares.memoryCompute.memory.table.low')}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {table.rows.map((row) => (
                          <tr
                            key={`${table.id}-${row.name}`}
                            className="border-b border-border/40 last:border-b-0"
                          >
                            <td className="px-2 py-1.5 text-foreground/90">{row.name}</td>
                            <td className="px-2 py-1.5 text-right font-mono text-foreground">
                              ${formatValue(row.avg, 3)}
                            </td>
                            <td
                              className={`px-2 py-1.5 text-right font-mono ${marketSignTextClass(
                                row.change_pct,
                              )}`}
                            >
                              {formatPercent(row.change_pct)}
                            </td>
                            <td className="px-2 py-1.5 text-right font-mono text-muted-foreground">
                              {row.high === null ? '--' : `$${formatValue(row.high, 3)}`}
                            </td>
                            <td className="px-2 py-1.5 text-right font-mono text-muted-foreground">
                              {row.low === null ? '--' : `$${formatValue(row.low, 3)}`}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ))}
                {renderHeadphonesNote(t('etfShares.memoryCompute.memory.crossSource'))}
              </div>
            </section>

            <section className="card overflow-hidden">
              <div className="border-b border-border/60 px-4 py-3">
                <div className="text-[13px] font-semibold">
                  {t('etfShares.memoryCompute.memory.auxTitle')}
                </div>
                <p className="mt-0.5 text-[11px] text-muted-foreground/80">
                  {t('etfShares.memoryCompute.memory.auxHint')}
                </p>
              </div>
              <div className="p-3 md:p-4">
                {data.memory.cross_check.aux_stock ? (
                  <MemoryStatCard
                    label={`${data.memory.cross_check.aux_stock.symbol} · ${t(
                      'etfShares.memoryCompute.memory.auxStock',
                    )}`}
                    value={formatPercent(
                      data.memory.cross_check.aux_stock.change_20d_pct,
                    )}
                    color={MEMORY_INDEX_COLORS.item}
                    footnote={t('etfShares.memoryCompute.memory.latestDate', {
                      date: data.memory.cross_check.aux_stock.latest_date,
                    })}
                  />
                ) : (
                  <p className="text-[11px] text-muted-foreground/80">
                    {t('etfShares.memoryCompute.common.noData')}
                  </p>
                )}
                <div className="mt-2">
                  {renderHeadphonesNote(t('etfShares.memoryCompute.memory.auxCaveat'))}
                </div>
              </div>
            </section>
          </div>
        </div>
      )}

      {tab === 'gpu' && (
        <div className="space-y-4">
          <section className="card overflow-hidden">
            <div className="space-y-1.5 p-3 md:p-4">
              {renderHeadphonesNote(t('etfShares.memoryCompute.gpu.caveat'))}
              {renderHeadphonesNote(t('etfShares.memoryCompute.gpu.fallbackNote'))}
              {renderHeadphonesNote(t('etfShares.memoryCompute.gpu.accumulationNote'))}
            </div>
          </section>

          <div className="grid gap-4 xl:grid-cols-2">
            {(
              [
                {
                  id: 'runpod',
                  title: t('etfShares.memoryCompute.gpu.runpod'),
                  rows: data.gpu.overseas.runpod,
                },
                {
                  id: 'lambda',
                  title: t('etfShares.memoryCompute.gpu.lambda'),
                  rows: data.gpu.overseas.lambda,
                },
              ] as Array<{ id: string; title: string; rows: MemoryGpuOverseasRow[] }>
            ).map((provider) => (
              <section key={provider.id} className="card overflow-hidden">
                <div className="border-b border-border/60 px-4 py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-[13px] font-semibold">{provider.title}</h3>
                    <Badge variant="secondary" className="text-[10px]">
                      USD/GPU/h
                    </Badge>
                    <Badge variant="secondary" className="text-[10px]">
                      {t('etfShares.memoryCompute.gpu.overseasBadge')}
                    </Badge>
                  </div>
                  <p className="mt-1 text-[11px] text-muted-foreground/80">
                    {t('etfShares.memoryCompute.gpu.overseasHint')}
                  </p>
                </div>
                <div className="overflow-x-auto scrollbar">
                  <table className="w-full min-w-[460px] text-left text-[11px]">
                    <thead>
                      <tr className="border-b border-border/60 text-[10px] text-muted-foreground">
                        <th className="px-3 py-1.5 font-medium">
                          {t('etfShares.memoryCompute.gpu.table.model')}
                        </th>
                        <th className="px-3 py-1.5 text-right font-medium">
                          {t('etfShares.memoryCompute.gpu.table.onDemandUsd')}
                        </th>
                        <th className="px-3 py-1.5 text-right font-medium">
                          {t('etfShares.memoryCompute.gpu.table.change7d')}
                        </th>
                        <th className="px-3 py-1.5 text-right font-medium">
                          {t('etfShares.memoryCompute.gpu.table.change30d')}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {provider.rows.map((row) => (
                        <tr
                          key={`${provider.id}-${row.model}`}
                          className="border-b border-border/40 last:border-b-0"
                        >
                          <td className="px-3 py-1.5 text-foreground/90">{row.model}</td>
                          <td className="px-3 py-1.5 text-right font-mono text-foreground">
                            ${formatValue(row.price, 2)}
                          </td>
                          <td
                            className={`px-3 py-1.5 text-right font-mono ${marketSignTextClass(
                              row.change_7d_pct,
                            )}`}
                          >
                            {formatPercent(row.change_7d_pct)}
                          </td>
                          <td
                            className={`px-3 py-1.5 text-right font-mono ${marketSignTextClass(
                              row.change_30d_pct,
                            )}`}
                          >
                            {formatPercent(row.change_30d_pct)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            ))}
          </div>

          <section className="card overflow-hidden">
            <div className="border-b border-border/60 px-4 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-[13px] font-semibold">
                  {t('etfShares.memoryCompute.gpu.domesticTitle')}
                </h3>
                <Badge variant="secondary" className="text-[10px]">
                  CNY/GPU/h
                </Badge>
                <Badge variant="secondary" className="text-[10px]">
                  {t('etfShares.memoryCompute.gpu.compshareBadge')}
                </Badge>
              </div>
              <p className="mt-1 text-[11px] text-muted-foreground/80">
                {t('etfShares.memoryCompute.gpu.domesticHint')}
              </p>
            </div>
            <div className="overflow-x-auto scrollbar">
              <table className="w-full min-w-[820px] text-left text-[11px]">
                <thead>
                  <tr className="border-b border-border/60 text-[10px] text-muted-foreground">
                    <th className="px-3 py-1.5 font-medium">
                      {t('etfShares.memoryCompute.gpu.table.model')}
                    </th>
                    <th className="px-3 py-1.5 font-medium">
                      {t('etfShares.memoryCompute.gpu.table.spec')}
                    </th>
                    <th className="px-3 py-1.5 font-medium">
                      {t('etfShares.memoryCompute.gpu.table.cpuMem')}
                    </th>
                    <th className="px-3 py-1.5 text-right font-medium">
                      {t('etfShares.memoryCompute.gpu.table.onDemand')}
                    </th>
                    <th className="px-3 py-1.5 text-right font-medium">
                      {t('etfShares.memoryCompute.gpu.table.daily')}
                    </th>
                    <th className="px-3 py-1.5 text-right font-medium">
                      {t('etfShares.memoryCompute.gpu.table.monthly')}
                    </th>
                    <th className="px-3 py-1.5 text-right font-medium">
                      {t('etfShares.memoryCompute.gpu.table.preemptible')}
                    </th>
                    <th className="px-3 py-1.5 text-right font-medium">
                      {t('etfShares.memoryCompute.gpu.table.discount')}
                    </th>
                    <th className="px-3 py-1.5 text-right font-medium">
                      {t('etfShares.memoryCompute.gpu.table.change7d')}
                    </th>
                    <th className="px-3 py-1.5 text-right font-medium">
                      {t('etfShares.memoryCompute.gpu.table.change30d')}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {data.gpu.domestic.map((row) => (
                    <tr
                      key={row.id}
                      className="border-b border-border/40 last:border-b-0"
                    >
                      <td className="px-3 py-1.5 text-foreground/90">
                        {row.model}
                        {row.gpu_count > 1 && (
                          <span className="ml-1 text-[10px] text-muted-foreground/70">
                            {row.gpu_count}*
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-1.5 text-muted-foreground">{row.spec || '--'}</td>
                      <td className="px-3 py-1.5 text-muted-foreground">{row.cpu_mem}</td>
                      <td className="px-3 py-1.5 text-right font-mono text-foreground">
                        {formatValue(row.on_demand, 2)}
                      </td>
                      <td className="px-3 py-1.5 text-right font-mono text-muted-foreground">
                        {row.daily === null ? '--' : formatValue(row.daily, 2)}
                      </td>
                      <td className="px-3 py-1.5 text-right font-mono text-muted-foreground">
                        {row.monthly === null ? '--' : formatValue(row.monthly, 0)}
                      </td>
                      <td className="px-3 py-1.5 text-right font-mono text-muted-foreground">
                        {row.preemptible === null ? '--' : formatValue(row.preemptible, 2)}
                      </td>
                      <td className="px-3 py-1.5 text-right font-mono text-muted-foreground">
                        {row.preemptible_discount_pct === null
                          ? '--'
                          : `${formatValue(row.preemptible_discount_pct, 1)}%`}
                      </td>
                      <td
                        className={`px-3 py-1.5 text-right font-mono ${marketSignTextClass(
                          row.change_7d_pct,
                        )}`}
                      >
                        {formatPercent(row.change_7d_pct)}
                      </td>
                      <td
                        className={`px-3 py-1.5 text-right font-mono ${marketSignTextClass(
                          row.change_30d_pct,
                        )}`}
                      >
                        {formatPercent(row.change_30d_pct)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="border-t border-border/60 px-4 py-2.5">
              {renderHeadphonesNote(t('etfShares.memoryCompute.gpu.discountHint'))}
            </div>
          </section>
        </div>
      )}

      {tab === 'tightness' && (
        <div className="space-y-4">
          <section className="card overflow-hidden p-3 md:p-4">
            {renderHeadphonesNote(t('etfShares.memoryCompute.tightness.proxyNote'))}
          </section>

          <section className="grid gap-3 md:grid-cols-[minmax(0,320px)_minmax(0,1fr)]">
            <div className="relative overflow-hidden rounded-xl border border-border/60 bg-card/60 p-4">
              <span
                className="absolute inset-y-0 left-0 w-0.5"
                style={{ backgroundColor: MEMORY_INDEX_COLORS.tightness }}
              />
              <div className="text-[11px] text-muted-foreground">
                {t('etfShares.memoryCompute.tightness.scoreLabel')}
              </div>
              <div className="mt-1 flex items-baseline gap-2">
                <span className="font-mono text-[34px] font-bold leading-none text-foreground">
                  {formatValue(data.tightness.score, 1)}
                </span>
                <Badge variant="secondary" className="text-[11px]">
                  {levelLabel(data.tightness.level)}
                </Badge>
              </div>
              <div className="mt-2 h-2 overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full rounded-full"
                  style={{
                    width: `${Math.max(0, Math.min(100, data.tightness.score ?? 0))}%`,
                    backgroundColor: MEMORY_INDEX_COLORS.tightness,
                  }}
                />
              </div>
              <div className="mt-1.5 text-[10px] text-muted-foreground/80">
                {t('etfShares.memoryCompute.tightness.scaleHint')}
              </div>
              <div className="mt-2 text-[11px] text-muted-foreground">
                {t('etfShares.memoryCompute.tightness.confidence', {
                  confidence: formatValue(data.tightness.confidence, 1),
                  available: data.tightness.available_weight,
                  total: data.tightness.total_weight,
                })}
              </div>
              <div className="mt-1 text-[10px] text-muted-foreground/80">
                {t('etfShares.memoryCompute.tightness.weightsNote')}
              </div>
            </div>

            <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
              {data.tightness.subscores.map((item) => (
                <div
                  key={item.id}
                  className="rounded-xl border border-border/60 bg-card/60 p-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-[11px] font-medium text-foreground/90">
                      {subscoreLabel(item.id)}
                    </div>
                    <Badge variant="secondary" className="shrink-0 text-[10px]">
                      {t('etfShares.memoryCompute.tightness.weight', {
                        weight: item.weight,
                      })}
                    </Badge>
                  </div>
                  <div className="mt-1 flex items-baseline gap-1">
                    <span className="font-mono text-[18px] font-bold leading-none text-foreground">
                      {item.available && item.score !== null
                        ? formatValue(item.score, 1)
                        : '--'}
                    </span>
                    <span className="text-[10px] text-muted-foreground">/ 100</span>
                  </div>
                  <div className="mt-1.5 text-[10px] leading-relaxed text-muted-foreground/80">
                    {item.id === 'rent_momentum' ? (
                      item.available ? (
                        t('etfShares.memoryCompute.tightness.rentMomentumDetail', {
                          window: item.window_days ?? 7,
                          value: formatPercent(item.value ?? null),
                          count: item.sample_count ?? 0,
                        })
                      ) : (
                        t('etfShares.memoryCompute.tightness.rentMomentumUnavailable')
                      )
                    ) : item.id === 'supply_discount' ? (
                      item.available ? (
                        t('etfShares.memoryCompute.tightness.supplyDiscountDetail', {
                          value: formatValue(item.value ?? null, 1),
                          count: item.sample_count ?? 0,
                        })
                      ) : (
                        t('etfShares.memoryCompute.tightness.supplyDiscountUnavailable')
                      )
                    ) : item.id === 'domestic_spread' ? (
                      item.available ? (
                        <>
                          {t('etfShares.memoryCompute.tightness.domesticSpreadDetail', {
                            domesticCny: formatValue(item.domestic_cny ?? null, 2),
                            domesticUsd: formatValue(item.domestic_usd ?? null, 3),
                            overseasUsd: formatValue(item.overseas_usd ?? null, 2),
                            fx: formatValue(item.fx_rate ?? null, 4),
                            ratio: formatValue(item.value ?? null, 3),
                          })}
                          <div className="mt-1">
                            {t('etfShares.memoryCompute.tightness.domesticSpreadHint')}
                          </div>
                        </>
                      ) : (
                        t('etfShares.memoryCompute.tightness.domesticSpreadUnavailable')
                      )
                    ) : item.id === 'demand_proxy' ? (
                      item.available ? (
                        <>
                          {t('etfShares.memoryCompute.tightness.demandProxyDetail', {
                            value: formatPercent(item.value ?? null),
                            count: item.rows?.length ?? 0,
                          })}
                          <div className="mt-1">
                            {t('etfShares.memoryCompute.tightness.demandProxyHint')}
                          </div>
                          {(item.rows ?? []).length > 0 && (
                            <ul className="mt-1 space-y-0.5">
                              {(item.rows ?? []).map((row) => (
                                <li key={row.symbol} className="flex justify-between gap-2">
                                  <span>{row.name}</span>
                                  <span className="font-mono">
                                    {formatPercent(row.change_20d_pct)} /{' '}
                                    {formatPercent(row.relative_20d_pct)}
                                  </span>
                                </li>
                              ))}
                            </ul>
                          )}
                        </>
                      ) : (
                        t('etfShares.memoryCompute.tightness.demandProxyUnavailable')
                      )
                    ) : (
                      t('etfShares.memoryCompute.tightness.inventoryDetail')
                    )}
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="card overflow-hidden">
            <div className="border-b border-border/60 px-4 py-3">
              <div className="text-[13px] font-semibold">
                {t('etfShares.memoryCompute.tightness.historyTitle')}
              </div>
              <p className="mt-0.5 text-[11px] text-muted-foreground/80">
                {t('etfShares.memoryCompute.tightness.historyHint')}
              </p>
            </div>
            <div className="px-2 pb-2 pt-3 md:px-4">
              <ShareChart
                dates={data.tightness.history.dates}
                series={[
                  {
                    code: 'tightness',
                    name: t('etfShares.memoryCompute.tightness.historySeries'),
                    color: MEMORY_INDEX_COLORS.tightness,
                    values: data.tightness.history.values,
                    filled: true,
                  },
                ]}
                emptyText={t('etfShares.memoryCompute.tightness.historyAccumulating')}
                unitLabel={t('etfShares.memoryCompute.tightness.scoreLabel')}
                ariaLabel={t('etfShares.memoryCompute.tightness.historyTitle')}
                zeroBased
                referenceLines={[
                  { value: 35, label: '35' },
                  { value: 65, label: '65' },
                ]}
              />
            </div>
            <div className="border-t border-border/60 px-4 py-2.5">
              {renderHeadphonesNote(t('etfShares.memoryCompute.tightness.historyHint'))}
            </div>
          </section>
        </div>
      )}

      {tab === 'sources' && (
        <div className="space-y-4">
          <section className="card overflow-hidden">
            <div className="border-b border-border/60 px-4 py-3">
              <div className="text-[13px] font-semibold">
                {t('etfShares.memoryCompute.sources.title')}
              </div>
              <p className="mt-0.5 text-[11px] text-muted-foreground/80">
                {t('etfShares.memoryCompute.sources.hint')}
              </p>
            </div>
            <div className="overflow-x-auto scrollbar">
              <table className="w-full min-w-[720px] text-left text-[11px]">
                <thead>
                  <tr className="border-b border-border/60 text-[10px] text-muted-foreground">
                    <th className="px-3 py-1.5 font-medium">
                      {t('etfShares.memoryCompute.sources.sourceLabel')}
                    </th>
                    <th className="px-3 py-1.5 font-medium">
                      {t('etfShares.memoryCompute.sources.cadenceLabel')}
                    </th>
                    <th className="px-3 py-1.5 font-medium">
                      {t('etfShares.memoryCompute.sources.latestLabel')}
                    </th>
                    <th className="px-3 py-1.5 font-medium">
                      {t('etfShares.memoryCompute.sources.statusLabel')}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {data.sources.map((source) => (
                    <tr key={source.id} className="border-b border-border/40 last:border-b-0">
                      <td className="px-3 py-1.5">
                        <a
                          href={source.url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-foreground/90 underline decoration-border underline-offset-2 hover:text-foreground"
                        >
                          {source.name}
                        </a>
                        <div className="font-mono text-[10px] text-muted-foreground/70">
                          {source.url}
                        </div>
                      </td>
                      <td className="px-3 py-1.5 text-muted-foreground">
                        {cadenceLabel(source.cadence)}
                      </td>
                      <td className="px-3 py-1.5 font-mono text-muted-foreground">
                        {source.latest ?? '--'}
                      </td>
                      <td className="px-3 py-1.5">
                        <Badge
                          variant="secondary"
                          className={`text-[10px] ${
                            source.status === 'missing'
                              ? 'text-red-600 dark:text-red-400'
                              : source.status === 'stale'
                                ? 'text-amber-600 dark:text-amber-400'
                                : ''
                          }`}
                        >
                          {statusLabel(source.status)}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="card overflow-hidden p-3 md:p-4">
            <div className="text-[13px] font-semibold">
              {t('etfShares.memoryCompute.sources.methodologyTitle')}
            </div>
            <div className="mt-2 space-y-2">
              {renderHeadphonesNote(t('etfShares.memoryCompute.sources.methodologyMemory'))}
              {renderHeadphonesNote(t('etfShares.memoryCompute.sources.methodologyGpu'))}
              {renderHeadphonesNote(t('etfShares.memoryCompute.sources.methodologyTightness'))}
              {renderHeadphonesNote(t('etfShares.memoryCompute.sources.methodologyLimitations'))}
            </div>
          </section>
        </div>
      )}
    </div>
  )
}

function NationalTeamDashboard({ data }: { data: NationalTeamPayload }) {
  const { t } = useTranslation('configuration')
  const { toast } = useToast()
  const [live, setLive] = useState<NationalTeamLivePayload | null>(null)
  const [draft, setDraft] = useState<NationalTeamConfig | null>(null)
  const draftDirty = useRef(false)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [category, setCategory] = useState('total')

  const loadLive = useCallback(
    async (silent = false) => {
      try {
        const payload = await etfSharesApi.nationalTeamLive()
        setLive(payload)
        setDraft((current) => (draftDirty.current && current ? current : payload.config))
      } catch (error) {
        if (!silent) {
          toast(
            error instanceof Error ? error.message : t('etfShares.nationalTeam.live.loadFailed'),
            'error',
          )
        }
      }
    },
    [toast, t],
  )

  useEffect(() => {
    void loadLive()
    const timer = window.setInterval(() => void loadLive(true), NATIONAL_TEAM_LIVE_POLL_MS)
    return () => window.clearInterval(timer)
  }, [loadLive])

  const metricLabel = (metric: MarginMetric) => {
    switch (metric.id) {
      case 'scale_total':
        return t('etfShares.nationalTeam.metrics.scale_total')
      case 'net_buy_daily':
        return t('etfShares.nationalTeam.metrics.net_buy_daily')
      case 'net_buy_5d':
        return t('etfShares.nationalTeam.metrics.net_buy_5d')
      case 'net_buy_20d':
        return t('etfShares.nationalTeam.metrics.net_buy_20d')
      case 'net_buy_window':
        return t('etfShares.nationalTeam.metrics.net_buy_window', { count: data.dates.length })
      default:
        return metric.label ?? metric.id
    }
  }

  const metricColor = (id: string) =>
    NATIONAL_TEAM_COLORS[id] ?? (id.startsWith('net_buy') ? NATIONAL_TEAM_NET_COLOR : '#d97706')

  const categoryLabel = (id: string, fallback: string) => {
    switch (id) {
      case 'hs300':
        return t('etfShares.nationalTeam.categories.hs300')
      case 'sz50':
        return t('etfShares.nationalTeam.categories.sz50')
      case 'zz500':
        return t('etfShares.nationalTeam.categories.zz500')
      case 'zz1000':
        return t('etfShares.nationalTeam.categories.zz1000')
      case 'cyb':
        return t('etfShares.nationalTeam.categories.cyb')
      case 'kc50':
        return t('etfShares.nationalTeam.categories.kc50')
      default:
        return fallback
    }
  }

  const statusLabel = (status: string) => {
    switch (status) {
      case 'trading':
        return t('etfShares.nationalTeam.status.trading')
      case 'break':
        return t('etfShares.nationalTeam.status.break')
      case 'pre_market':
        return t('etfShares.nationalTeam.status.pre_market')
      case 'after_hours':
        return t('etfShares.nationalTeam.status.after_hours')
      case 'closed':
        return t('etfShares.nationalTeam.status.closed')
      default:
        return t('etfShares.nationalTeam.status.unknown')
    }
  }

  const alertKindLabel = (kind: string) => {
    switch (kind) {
      case 'volume':
        return t('etfShares.nationalTeam.alerts.kindVolume')
      case 'premium':
        return t('etfShares.nationalTeam.alerts.kindPremium')
      case 'volume+premium':
        return t('etfShares.nationalTeam.alerts.kindVolumePremium')
      case 'daily_share':
        return t('etfShares.nationalTeam.alerts.kindDailyShare')
      default:
        return kind
    }
  }

  const scaleSeries = useMemo<ChartSeries[]>(() => {
    if (category === 'total') {
      return [
        {
          code: 'scale_total',
          name: t('etfShares.nationalTeam.charts.scaleSeries'),
          color: NATIONAL_TEAM_COLORS.scale_total,
          values: data.series.scale_total ?? [],
          filled: true,
        },
      ]
    }
    const meta = data.categories.find((item) => item.id === category)
    return [
      {
        code: `scale_${category}`,
        name: t('etfShares.nationalTeam.charts.categorySeries', {
          name: categoryLabel(category, meta?.label ?? category),
        }),
        color: NATIONAL_TEAM_COLORS[`scale_${category}`] ?? NATIONAL_TEAM_COLORS.scale_total,
        values: data.series[`scale_${category}`] ?? [],
        filled: true,
      },
    ]
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [category, data, t])

  const cumulativeSeries: ChartSeries[] = [
    {
      code: 'net_buy_cumulative',
      name: t('etfShares.nationalTeam.charts.cumulative'),
      color: NATIONAL_TEAM_NET_COLOR,
      values: data.series.net_buy_cumulative ?? [],
      filled: true,
    },
  ]
  const dailySeries: ChartSeries[] = [
    {
      code: 'net_buy_daily',
      name: t('etfShares.nationalTeam.charts.daily'),
      color: NATIONAL_TEAM_COLORS.net_buy_daily,
      values: data.series.net_buy_daily ?? [],
    },
  ]
  const sortedFunds = useMemo(
    () => [...data.funds].sort((left, right) => (right.scale_yi ?? 0) - (left.scale_yi ?? 0)),
    [data.funds],
  )

  const categoryTabs = [
    { id: 'total', label: t('etfShares.nationalTeam.categories.total') },
    ...data.categories.map((item) => ({ id: item.id, label: categoryLabel(item.id, item.label) })),
  ]
  const chartUnit = t('etfShares.nationalTeam.charts.unit')

  const updateDraft = <K extends keyof NationalTeamConfig>(
    key: K,
    value: NationalTeamConfig[K],
  ) => {
    draftDirty.current = true
    setDraft((current) => (current ? { ...current, [key]: value } : current))
  }

  const updateNumber = (key: keyof NationalTeamConfig, raw: string) => {
    const value = Number(raw)
    if (!Number.isFinite(value)) return
    draftDirty.current = true
    setDraft((current) => (current ? { ...current, [key]: value } : current))
  }

  const saveConfig = async () => {
    if (!draft || saving) return
    setSaving(true)
    try {
      const saved = await etfSharesApi.nationalTeamConfig(draft)
      draftDirty.current = false
      setDraft(saved)
      setLive((current) => (current ? { ...current, config: saved } : current))
      toast(t('etfShares.nationalTeam.config.saved'), 'success')
    } catch (error) {
      toast(
        error instanceof Error ? error.message : t('etfShares.nationalTeam.config.saveFailed'),
        'error',
      )
    } finally {
      setSaving(false)
    }
  }

  const testNotify = async () => {
    if (testing) return
    setTesting(true)
    try {
      const result = await etfSharesApi.nationalTeamTestNotify()
      if (result.success) {
        toast(t('etfShares.nationalTeam.config.testSent', { channels: result.channels ?? 0 }), 'success')
      } else {
        toast(result.error || t('etfShares.nationalTeam.config.testFailed'), 'error')
      }
    } catch (error) {
      toast(
        error instanceof Error ? error.message : t('etfShares.nationalTeam.config.testFailed'),
        'error',
      )
    } finally {
      setTesting(false)
    }
  }

  const liveFunds = live?.funds ?? []
  const liveAlerts = live?.alerts ?? []

  return (
    <div className="space-y-4">
      <section className="card p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-[13px] font-semibold">{t('etfShares.nationalTeam.table.title')}</h2>
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant="secondary" className="text-[10px]">
              {t('etfShares.nationalTeam.fundCount', { count: data.funds.length })}
            </Badge>
            {data.as_of && (
              <Badge variant="secondary" className="text-[10px]">
                {data.as_of}
              </Badge>
            )}
          </div>
        </div>
        <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
          {t('etfShares.nationalTeam.caveat')}
        </p>
      </section>

      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-5">
        {data.metrics.map((metric) => (
          <MetricCard
            key={metric.id}
            metric={metric}
            label={metricLabel(metric)}
            unit={chartUnit}
            color={metricColor(metric.id)}
            digits={metric.id === 'scale_total' ? 0 : 1}
            deltaLabel={t('etfShares.nationalTeam.deltaLabel')}
          />
        ))}
      </div>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 px-4 py-2.5">
          <div className="flex items-center gap-2">
            <span
              className="h-4 w-1 rounded"
              style={{ backgroundColor: NATIONAL_TEAM_COLORS.scale_total }}
            />
            <h2 className="text-[13px] font-semibold">
              {t('etfShares.nationalTeam.charts.scaleTitle')}
            </h2>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {categoryTabs.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setCategory(item.id)}
                aria-pressed={category === item.id}
                className={`rounded-md border px-2 py-1 text-[11px] transition-colors ${
                  category === item.id
                    ? 'border-transparent bg-accent/70 font-medium text-foreground'
                    : 'border-border/60 text-muted-foreground hover:bg-accent/40'
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
        <div className="px-2 pb-2 pt-3 md:px-4">
          <ShareChart
            dates={data.dates}
            series={scaleSeries}
            emptyText={t('etfShares.nationalTeam.charts.empty')}
            unitLabel={chartUnit}
            valueUnit={chartUnit}
            valueDigits={0}
            ariaLabel={t('etfShares.nationalTeam.charts.scaleTitle')}
          />
        </div>
      </section>

      <div className="grid gap-4 xl:grid-cols-2">
        <section className="card overflow-hidden">
          <div className="flex items-center gap-2 border-b border-border/60 px-4 py-2.5">
            <span
              className="h-4 w-1 rounded"
              style={{ backgroundColor: NATIONAL_TEAM_NET_COLOR }}
            />
            <h2 className="text-[13px] font-semibold">
              {t('etfShares.nationalTeam.charts.cumulativeTitle')}
            </h2>
          </div>
          <div className="px-2 pb-2 pt-3 md:px-4">
            <ShareChart
              dates={data.dates}
              series={cumulativeSeries}
              emptyText={t('etfShares.nationalTeam.charts.empty')}
              unitLabel={chartUnit}
              valueUnit={chartUnit}
              valueDigits={1}
              zeroBased
              ariaLabel={t('etfShares.nationalTeam.charts.cumulativeTitle')}
            />
          </div>
        </section>
        <section className="card overflow-hidden">
          <div className="flex items-center gap-2 border-b border-border/60 px-4 py-2.5">
            <span
              className="h-4 w-1 rounded"
              style={{ backgroundColor: NATIONAL_TEAM_COLORS.net_buy_daily }}
            />
            <h2 className="text-[13px] font-semibold">
              {t('etfShares.nationalTeam.charts.dailyTitle')}
            </h2>
          </div>
          <div className="px-2 pb-2 pt-3 md:px-4">
            <ShareChart
              dates={data.dates}
              series={dailySeries}
              emptyText={t('etfShares.nationalTeam.charts.empty')}
              unitLabel={chartUnit}
              valueUnit={chartUnit}
              valueDigits={1}
              zeroBased
              ariaLabel={t('etfShares.nationalTeam.charts.dailyTitle')}
            />
          </div>
        </section>
      </div>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 px-4 py-2.5">
          <h2 className="text-[13px] font-semibold">{t('etfShares.nationalTeam.table.title')}</h2>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.nationalTeam.table.hint')}
          </span>
        </div>
        {sortedFunds.length === 0 ? (
          <div className="flex h-[120px] items-center justify-center text-[12px] text-muted-foreground">
            {t('etfShares.nationalTeam.table.empty')}
          </div>
        ) : (
          <div className="overflow-x-auto scrollbar">
            <table className="w-full min-w-[920px] text-[12px]">
              <thead>
                <tr className="border-b border-border/60 text-left text-[11px] text-muted-foreground">
                  <th className="px-3 py-2 font-medium">{t('etfShares.nationalTeam.table.fund')}</th>
                  <th className="px-3 py-2 font-medium">{t('etfShares.nationalTeam.table.category')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('etfShares.nationalTeam.table.shares')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('etfShares.nationalTeam.table.delta')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('etfShares.nationalTeam.table.deltaPct')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('etfShares.nationalTeam.table.nav')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('etfShares.nationalTeam.table.scale')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('etfShares.nationalTeam.table.netBuy')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('etfShares.nationalTeam.table.netBuy5d')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('etfShares.nationalTeam.table.netBuy20d')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('etfShares.nationalTeam.table.latestDate')}</th>
                </tr>
              </thead>
              <tbody>
                {sortedFunds.map((fund) => (
                  <tr key={fund.code} className="border-b border-border/40 last:border-0">
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-2">
                        <span
                          className="h-2 w-2 shrink-0 rounded-sm"
                          style={{
                            backgroundColor:
                              NATIONAL_TEAM_COLORS[`scale_${fund.category}`] ?? '#d97706',
                          }}
                        />
                        <span className="font-medium text-foreground">{fund.name}</span>
                        <span className="font-mono text-[10px] text-muted-foreground">
                          {fund.code}
                        </span>
                      </div>
                    </td>
                    <td className="px-3 py-2 text-muted-foreground">
                      {categoryLabel(fund.category, fund.category_label)}
                    </td>
                    <td className="px-3 py-2 text-right font-mono">{formatValue(fund.latest)}</td>
                    <td className={`px-3 py-2 text-right font-mono ${marketSignTextClass(fund.delta)}`}>
                      {formatDelta(fund.delta)}
                    </td>
                    <td className={`px-3 py-2 text-right font-mono ${marketSignTextClass(fund.delta_pct)}`}>
                      {formatPercent(fund.delta_pct)}
                    </td>
                    <td className="px-3 py-2 text-right font-mono">{formatValue(fund.nav, 3)}</td>
                    <td className="px-3 py-2 text-right font-mono">{formatValue(fund.scale_yi, 1)}</td>
                    <td className={`px-3 py-2 text-right font-mono ${marketSignTextClass(fund.net_buy_yi)}`}>
                      {formatDelta(fund.net_buy_yi, 1)}
                    </td>
                    <td className={`px-3 py-2 text-right font-mono ${marketSignTextClass(fund.net_buy_5d_yi)}`}>
                      {formatDelta(fund.net_buy_5d_yi, 1)}
                    </td>
                    <td className={`px-3 py-2 text-right font-mono ${marketSignTextClass(fund.net_buy_20d_yi)}`}>
                      {formatDelta(fund.net_buy_20d_yi, 1)}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-[11px] text-muted-foreground">
                      {fund.latest_date ?? '--'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 px-4 py-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[13px] font-semibold">{t('etfShares.nationalTeam.live.title')}</h2>
            {live && (
              <Badge variant="secondary" className="text-[10px]">
                {statusLabel(live.market_status)}
              </Badge>
            )}
            {live?.as_of && (
              <span className="text-[11px] text-muted-foreground">
                {t('etfShares.nationalTeam.live.updatedAt', {
                  time: live.as_of.slice(11, 19),
                })}
              </span>
            )}
          </div>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.nationalTeam.live.hint')}
          </span>
        </div>
        {liveFunds.length === 0 ? (
          <div className="flex h-[120px] items-center justify-center text-[12px] text-muted-foreground">
            {t('etfShares.nationalTeam.live.empty')}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-2.5 p-3 sm:grid-cols-2 md:p-4 xl:grid-cols-3">
            {liveFunds.map((fund) => {
              const anomaly = Boolean(fund.anomaly)
              return (
                <div
                  key={fund.code}
                  className={`rounded-xl border p-3 ${
                    anomaly
                      ? 'border-amber-500/70 bg-amber-500/10'
                      : 'border-border/60 bg-card/60'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="truncate text-[12px] font-medium text-foreground">
                        {fund.name}
                      </div>
                      <div className="font-mono text-[10px] text-muted-foreground">
                        {fund.code} · {categoryLabel(fund.category, fund.category_label)}
                      </div>
                    </div>
                    {anomaly && (
                      <Badge variant="secondary" className="shrink-0 text-[10px]">
                        {t('etfShares.nationalTeam.live.anomaly')}
                      </Badge>
                    )}
                  </div>
                  <div className="mt-2 flex items-baseline gap-2">
                    <span className="font-mono text-[18px] font-bold leading-none text-foreground">
                      {formatValue(fund.price, 3)}
                    </span>
                    <span className={`font-mono text-[12px] ${marketSignTextClass(fund.change_pct)}`}>
                      {formatPercent(fund.change_pct)}
                    </span>
                  </div>
                  <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 font-mono text-[11px]">
                    <div className="flex justify-between gap-1">
                      <span className="text-muted-foreground">{t('etfShares.nationalTeam.live.turnover')}</span>
                      <span>{formatValue(fund.turnover_yi, 1)}{chartUnit}</span>
                    </div>
                    <div className="flex justify-between gap-1">
                      <span className="text-muted-foreground">{t('etfShares.nationalTeam.live.volumeRatio')}</span>
                      <span>{formatValue(fund.volume_ratio, 2)}</span>
                    </div>
                    <div className="flex justify-between gap-1">
                      <span className="text-muted-foreground">{t('etfShares.nationalTeam.live.premium')}</span>
                      <span className={marketSignTextClass(fund.premium_pct)}>
                        {formatPercent(fund.premium_pct)}
                      </span>
                    </div>
                    <div className="flex justify-between gap-1">
                      <span className="text-muted-foreground">{t('etfShares.nationalTeam.live.scale')}</span>
                      <span>{formatValue(fund.scale_yi, 0)}{chartUnit}</span>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
        <div className="border-t border-border/60 px-4 py-3">
          <h3 className="text-[12px] font-semibold">{t('etfShares.nationalTeam.live.alertsTitle')}</h3>
          {liveAlerts.length === 0 ? (
            <p className="mt-2 text-[11px] text-muted-foreground">
              {t('etfShares.nationalTeam.live.alertsEmpty')}
            </p>
          ) : (
            <div className="mt-2 max-h-[220px] space-y-1.5 overflow-y-auto scrollbar">
              {liveAlerts.map((alert) => (
                <div
                  key={alert.id}
                  className="flex flex-wrap items-center gap-2 rounded-lg border border-border/50 px-2.5 py-1.5 text-[11px]"
                >
                  <span className="font-mono text-muted-foreground">{alert.triggered_at}</span>
                  <Badge variant="secondary" className="text-[10px]">
                    {alertKindLabel(alert.kind)}
                  </Badge>
                  <span className="min-w-0 flex-1 truncate text-foreground">{alert.message}</span>
                  <span
                    className={`shrink-0 ${alert.notified ? 'text-muted-foreground' : 'text-amber-600'}`}
                    title={alert.notify_error || undefined}
                  >
                    {alert.notified
                      ? t('etfShares.nationalTeam.live.notified')
                      : alert.notify_error
                        ? t('etfShares.nationalTeam.live.notifyFailed')
                        : t('etfShares.nationalTeam.live.notNotified')}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 px-4 py-2.5">
          <h2 className="text-[13px] font-semibold">{t('etfShares.nationalTeam.config.title')}</h2>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.nationalTeam.config.hint')}
          </span>
        </div>
        {draft ? (
          <div className="space-y-3 p-4">
            <div className="grid gap-3 sm:grid-cols-3">
              {(
                [
                  { key: 'enabled', labelKey: 'etfShares.nationalTeam.config.enabled' },
                  { key: 'intraday_alerts', labelKey: 'etfShares.nationalTeam.config.intradayAlerts' },
                  { key: 'post_close_alerts', labelKey: 'etfShares.nationalTeam.config.postCloseAlerts' },
                ] as const
              ).map((item) => (
                <div
                  key={item.key}
                  className="flex items-center justify-between gap-2 rounded-lg border border-border/60 px-3 py-2"
                >
                  <Label className="text-[12px]">{t(item.labelKey)}</Label>
                  <Switch
                    checked={draft[item.key]}
                    onCheckedChange={(checked) => updateDraft(item.key, checked)}
                    aria-label={t(item.labelKey)}
                  />
                </div>
              ))}
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              {NATIONAL_TEAM_NUMBER_FIELDS.map((field) => (
                <div key={field.key} className="space-y-1">
                  <Label className="text-[11px] text-muted-foreground">{t(field.labelKey)}</Label>
                  <Input
                    type="number"
                    step={field.step}
                    value={String(draft[field.key] ?? '')}
                    onChange={(event) => updateNumber(field.key, event.target.value)}
                    className="h-8 text-[12px]"
                  />
                </div>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" onClick={() => void saveConfig()} disabled={saving || testing}>
                {saving
                  ? t('etfShares.nationalTeam.config.saving')
                  : t('etfShares.nationalTeam.config.save')}
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => void testNotify()}
                disabled={saving || testing}
              >
                {testing
                  ? t('etfShares.nationalTeam.config.testing')
                  : t('etfShares.nationalTeam.config.test')}
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex h-[80px] items-center justify-center text-[12px] text-muted-foreground">
            {t('etfShares.nationalTeam.charts.empty')}
          </div>
        )}
      </section>
    </div>
  )
}

function PlannedGroup({ group, label }: { group: GroupMeta; label: string }) {
  const { t } = useTranslation('configuration')
  return (
    <section className="card overflow-hidden">
      <div className="flex items-center gap-2 border-b border-border/60 px-4 py-2.5">
        <span className="h-4 w-1 rounded" style={{ backgroundColor: group.accent }} />
        <h2 className="text-[13px] font-semibold">{label}</h2>
        <Badge variant="secondary" className="text-[10px]">
          {t('etfShares.planned')}
        </Badge>
      </div>
      <div className="space-y-3 p-3 md:p-4">
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-5">
          {[0, 1, 2, 3, 4].map((item) => (
            <div
              key={item}
              className="h-[88px] rounded-xl border border-dashed border-border/70 p-3"
            >
              <div className="h-2 w-16 rounded bg-muted/70" />
              <div className="mt-1.5 h-2 w-10 rounded bg-muted/50" />
              <div className="mt-2.5 h-4 w-20 rounded bg-muted/70" />
              <div className="mt-1.5 h-2 w-24 rounded bg-muted/50" />
            </div>
          ))}
        </div>
        <div className="flex h-[220px] flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-border/70 px-6 text-center">
          <p className="max-w-[440px] text-[12px] leading-relaxed text-muted-foreground">
            {t('etfShares.plannedHint')}
          </p>
        </div>
      </div>
    </section>
  )
}

function GroupNavItem({
  group,
  active,
  label,
  plannedLabel,
  onClick,
}: {
  group: GroupMeta
  active: boolean
  label: string
  plannedLabel: string
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`mt-0.5 flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[12px] transition-colors ${
        active
          ? 'bg-accent/60 font-medium text-foreground'
          : 'text-muted-foreground hover:bg-accent/30 hover:text-foreground'
      }`}
    >
      <span
        className="h-1.5 w-1.5 shrink-0 rounded-full"
        style={{
          backgroundColor: group.available ? group.accent : 'hsl(var(--muted-foreground))',
          opacity: group.available ? 1 : 0.75,
        }}
      />
      <span className="truncate">{label}</span>
      {!group.available && (
        <span className="ml-auto shrink-0 rounded bg-muted px-1 py-0.5 text-[9px] text-muted-foreground">
          {plannedLabel}
        </span>
      )}
    </button>
  )
}

function EtfSharesPage() {
  const { t } = useTranslation('configuration')
  const { toast } = useToast()
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [groupId, setGroupId] = useState('margin')
  const [days, setDays] = useState(90)
  const [curve, setCurve] = useState<CurveResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [filling, setFilling] = useState(false)
  const [hiddenCodes, setHiddenCodes] = useState<string[]>([])
  const [focusedCode, setFocusedCode] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)
  const [refreshingAll, setRefreshingAll] = useState(false)
  const [refreshAllProgress, setRefreshAllProgress] = useState<{
    done: number
    total: number
  } | null>(null)
  const [usCompareRefreshSignal, setUsCompareRefreshSignal] = useState(0)
  const refreshIntent = useRef(false)

  const groupLabel = useCallback(
    (group: GroupMeta | null | undefined) => {
      if (!group) return ''
      const key = GROUP_LABEL_KEYS[group.id as keyof typeof GROUP_LABEL_KEYS]
      return key ? t(key) : group.label
    },
    [t],
  )

  const categoryLabel = (category: GroupMeta['category']) =>
    category === 'market'
      ? t('etfShares.categories.market')
      : category === 'broad'
        ? t('etfShares.categories.broad')
        : category === 'coal'
          ? t('etfShares.categories.coal')
          : category === 'aluminum'
            ? t('etfShares.categories.aluminum')
            : category === 'power'
              ? t('etfShares.categories.power')
              : category === 'hog'
                ? t('etfShares.categories.hog')
                : t('etfShares.categories.other')

  useEffect(() => {
    let cancelled = false
    etfSharesApi
      .catalog()
      .then((data) => {
        if (cancelled) return
        setCatalog(data)
        setGroupId(data.default_group)
        setDays(data.default_days)
      })
      .catch(() => {
        if (cancelled) return
        toast(t('etfShares.errors.catalogFailed'), 'error')
      })
    return () => {
      cancelled = true
    }
  }, [toast, t])

  useEffect(() => {
    let cancelled = false
    let timer: number | undefined
    const initialAction = refreshIntent.current ? 'refresh' : 'curve'
    refreshIntent.current = false

    const planned = catalog?.groups.some((group) => group.id === groupId && !group.available)
    if (planned || groupId === 'usCompare') {
      setLoading(false)
      setFilling(false)
      setCurve(null)
      setFocusedCode(null)
      return
    }

    setLoading(true)
    setFilling(false)
    setCurve(null)

    const run = async (action: 'curve' | 'refresh') => {
      const full = FULL_HISTORY_GROUP_IDS.has(groupId)
      try {
        const data =
          action === 'refresh'
            ? await etfSharesApi.refresh(groupId, days, full)
            : await etfSharesApi.curve(groupId, days, full)
        if (cancelled) return
        setCurve(data)
        setLoading(false)
        if (isNationalTeamPayload(data)) {
          setFocusedCode(null)
          const pending = !data.coverage.complete
          setFilling(pending)
          if (pending) {
            timer = window.setTimeout(() => {
              if (!cancelled) void run('curve')
            }, NATIONAL_TEAM_POLL_MS)
          }
        } else if (
          isMetricsPayload(data) ||
          isWatchPayload(data) ||
          isMemoryComputePayload(data)
        ) {
          setFocusedCode(null)
          setFilling(false)
        } else {
          setFocusedCode((current) => focusAfterLoad(data.group, data.funds, current))
          const pending = !data.coverage.complete
          setFilling(pending)
          if (pending) {
            timer = window.setTimeout(() => {
              if (!cancelled) void run('curve')
            }, POLL_INTERVAL_MS)
          }
        }
      } catch (error) {
        if (cancelled) return
        setLoading(false)
        setFilling(false)
        toast(
          error instanceof Error ? error.message : t('etfShares.errors.loadFailed'),
          'error',
        )
      }
    }

    void run(initialAction)
    return () => {
      cancelled = true
      if (timer) window.clearTimeout(timer)
    }
  }, [groupId, days, reloadToken, toast, t])

  const groups = catalog?.groups ?? []
  const activeGroup = groups.find((group) => group.id === groupId) ?? null
  const isHs300Group = activeGroup?.id === 'hs300'
  const isSz50Group = activeGroup?.id === 'sz50'
  const isZz500Group = activeGroup?.id === 'zz500'
  const isCyb50Group = activeGroup?.id === 'cyb50'
  const isKc50Group = activeGroup?.id === 'kc50'
  const isDividendGroup = activeGroup?.id === 'dividend'
  const isNonferrousGroup = activeGroup?.id === 'nonferrous'
  const isMarginGroup = activeGroup?.id === 'margin'
  const isNationalTeamGroup = activeGroup?.id === 'nationalTeam'
  const isMemoryComputeGroup = activeGroup?.id === 'memoryCompute'
  const isCoalGroup = activeGroup?.id === 'coalPrice'
  const isCoalLtcGroup = activeGroup?.id === 'coalLtc'
  const isCoalMonthlyGroup = activeGroup?.id === 'coalMonthly'
  const isCoalPowerProfitGroup = activeGroup?.id === 'coalPowerProfit'
  const isAluminumGroup = activeGroup?.id === 'aluminum'
  const isInventoryGroup = activeGroup?.id === 'aluminumInventory'
  const isThreeGorgesGroup = activeGroup?.id === 'threeGorges'
  const isGlobalCoalGroup = activeGroup?.id === 'globalCoal'
  const isCoalPciGroup = activeGroup?.id === 'coalPci'
  const isAutoSalesGroup = activeGroup?.id === 'autoSales'
  const isUsM2GoldGroup = activeGroup?.id === 'usM2Gold'
  const isGoldReservesGroup = activeGroup?.id === 'goldReserves'
  const isScfiGroup = activeGroup?.id === 'scfi'
  const isHydropowerGroup = activeGroup?.id === 'hydropower'
  const isHogCycleGroup = activeGroup?.id === 'hogCycle'
  const isDividendYieldGroup = activeGroup?.id === 'dividendYield'
  const isSectorDividendYieldGroup = activeGroup?.id === 'sectorDividendYield'
  const isDividendWatchGroup = activeGroup?.id === 'dividendWatch'
  const isUsCompareGroup = activeGroup?.id === 'usCompare'
  const pageTitle = isMemoryComputeGroup
    ? t('etfShares.memoryCompute.title')
    : isNationalTeamGroup
    ? t('etfShares.nationalTeam.title')
    : isSz50Group
    ? t('etfShares.sz50.title')
    : isDividendGroup
    ? t('etfShares.dividend.title')
    : isNonferrousGroup
    ? t('etfShares.nonferrous.title')
    : isCyb50Group
    ? t('etfShares.cyb50.title')
    : isKc50Group
      ? t('etfShares.kc50.title')
      : isCoalLtcGroup
        ? t('etfShares.coalLtc.title')
        : isCoalGroup
    ? t('etfShares.coal.title')
    : isCoalMonthlyGroup
      ? t('etfShares.coalMonthly.title')
      : isCoalPowerProfitGroup
        ? t('etfShares.coalPowerProfit.title')
        : isGlobalCoalGroup
          ? t('etfShares.globalCoal.title')
          : isCoalPciGroup
            ? t('etfShares.coalPci.title')
          : isAutoSalesGroup
            ? t('etfShares.autoSales.title')
            : isUsM2GoldGroup
              ? t('etfShares.usM2Gold.title')
              : isDividendYieldGroup
                ? t('etfShares.dividendYield.title')
                : isSectorDividendYieldGroup
                  ? t('etfShares.sectorDividendYield.title')
                : isDividendWatchGroup
                  ? t('etfShares.dividendWatch.title')
              : isGoldReservesGroup
                ? t('etfShares.goldReserves.title')
                : isScfiGroup
                  ? t('etfShares.scfi.title')
                  : isHydropowerGroup
                    ? t('etfShares.hydropower.title')
                : isUsCompareGroup
                  ? t('etfShares.usCompare.title')
                : isInventoryGroup
              ? t('etfShares.aluminumInventory.title')
              : isAluminumGroup
                ? t('etfShares.aluminum.title')
                : isThreeGorgesGroup
                  ? t('etfShares.threeGorges.title')
                  : isHogCycleGroup
                    ? t('etfShares.hogCycle.title')
                  : isMarginGroup
                    ? t('etfShares.margin.title')
                    : t('etfShares.title')
  const pageBadge = isMemoryComputeGroup
    ? t('etfShares.memoryCompute.badge')
    : isNationalTeamGroup
    ? t('etfShares.nationalTeam.badge')
    : isSz50Group
    ? t('etfShares.sz50.badge')
    : isDividendGroup
    ? t('etfShares.dividend.badge')
    : isNonferrousGroup
    ? t('etfShares.nonferrous.badge')
    : isCyb50Group
    ? t('etfShares.cyb50.badge')
    : isKc50Group
      ? t('etfShares.kc50.badge')
      : isCoalLtcGroup
        ? t('etfShares.coalLtc.badge')
        : isCoalGroup
    ? t('etfShares.coal.badge')
    : isCoalMonthlyGroup
      ? t('etfShares.coalMonthly.badge')
      : isCoalPowerProfitGroup
        ? t('etfShares.coalPowerProfit.badge')
        : isGlobalCoalGroup
          ? t('etfShares.globalCoal.badge')
          : isCoalPciGroup
            ? t('etfShares.coalPci.badge')
          : isAutoSalesGroup
            ? t('etfShares.autoSales.badge')
            : isUsM2GoldGroup
              ? t('etfShares.usM2Gold.badge')
              : isDividendYieldGroup
                ? t('etfShares.dividendYield.badge')
                : isSectorDividendYieldGroup
                  ? t('etfShares.sectorDividendYield.badge')
                : isDividendWatchGroup
                  ? t('etfShares.dividendWatch.badge')
              : isGoldReservesGroup
                ? t('etfShares.goldReserves.badge')
                : isScfiGroup
                  ? t('etfShares.scfi.badge')
                  : isHydropowerGroup
                    ? t('etfShares.hydropower.badge')
                : isUsCompareGroup
                  ? t('etfShares.usCompare.badge')
                : isInventoryGroup
              ? t('etfShares.aluminumInventory.badge')
              : isAluminumGroup
                ? t('etfShares.aluminum.badge')
                : isThreeGorgesGroup
                  ? t('etfShares.threeGorges.badge')
                  : isHogCycleGroup
                    ? t('etfShares.hogCycle.badge')
                  : isMarginGroup
                    ? t('etfShares.margin.badge')
                    : t('etfShares.badge')
  const pageSubtitle = isMemoryComputeGroup
    ? t('etfShares.memoryCompute.subtitle')
    : isNationalTeamGroup
    ? t('etfShares.nationalTeam.subtitle')
    : isSz50Group
    ? t('etfShares.sz50.subtitle')
    : isDividendGroup
    ? t('etfShares.dividend.subtitle')
    : isNonferrousGroup
    ? t('etfShares.nonferrous.subtitle')
    : isHs300Group
    ? t('etfShares.hs300.subtitle')
    : isZz500Group
    ? t('etfShares.zz500.subtitle')
    : isCyb50Group
    ? t('etfShares.cyb50.subtitle')
    : isKc50Group
      ? t('etfShares.kc50.subtitle')
      : isCoalLtcGroup
        ? t('etfShares.coalLtc.subtitle')
        : isCoalGroup
    ? t('etfShares.coal.subtitle')
    : isCoalMonthlyGroup
      ? t('etfShares.coalMonthly.subtitle')
      : isCoalPowerProfitGroup
        ? t('etfShares.coalPowerProfit.subtitle')
        : isGlobalCoalGroup
          ? t('etfShares.globalCoal.subtitle')
          : isCoalPciGroup
            ? t('etfShares.coalPci.subtitle')
          : isAutoSalesGroup
            ? t('etfShares.autoSales.subtitle')
            : isUsM2GoldGroup
              ? t('etfShares.usM2Gold.subtitle')
              : isDividendYieldGroup
                ? t('etfShares.dividendYield.subtitle')
                : isSectorDividendYieldGroup
                  ? t('etfShares.sectorDividendYield.subtitle')
                : isDividendWatchGroup
                  ? t('etfShares.dividendWatch.subtitle')
              : isGoldReservesGroup
                ? t('etfShares.goldReserves.subtitle')
                : isScfiGroup
                  ? t('etfShares.scfi.subtitle')
                  : isHydropowerGroup
                    ? t('etfShares.hydropower.subtitle')
                : isUsCompareGroup
                  ? t('etfShares.usCompare.subtitle')
                : isInventoryGroup
              ? t('etfShares.aluminumInventory.subtitle')
              : isAluminumGroup
                ? t('etfShares.aluminum.subtitle')
                : isThreeGorgesGroup
                  ? t('etfShares.threeGorges.subtitle')
                  : isHogCycleGroup
                    ? t('etfShares.hogCycle.subtitle')
                  : isMarginGroup
                    ? t('etfShares.margin.subtitle')
                    : t('etfShares.subtitle')
  const cardUnit = t('etfShares.unit')
  const chartTitle = t('etfShares.chart.title')
  const chartEmpty = t('etfShares.chart.empty')
  const chartYUnit = t('etfShares.chart.yUnit')
  const loadingText = isMemoryComputeGroup
    ? t('etfShares.memoryCompute.loading')
    : isNationalTeamGroup
    ? t('etfShares.nationalTeam.loading')
    : isCoalLtcGroup
    ? t('etfShares.coalLtc.loading')
    : isCoalGroup
    ? t('etfShares.coal.loading')
    : isCoalMonthlyGroup
      ? t('etfShares.coalMonthly.loading')
      : isCoalPowerProfitGroup
        ? t('etfShares.coalPowerProfit.loading')
        : isGlobalCoalGroup
          ? t('etfShares.globalCoal.loading')
          : isCoalPciGroup
            ? t('etfShares.coalPci.loading')
          : isAutoSalesGroup
            ? t('etfShares.autoSales.loading')
            : isUsM2GoldGroup
              ? t('etfShares.usM2Gold.loading')
              : isDividendYieldGroup
                ? t('etfShares.dividendYield.loading')
                : isSectorDividendYieldGroup
                  ? t('etfShares.sectorDividendYield.loading')
                : isDividendWatchGroup
                  ? t('etfShares.dividendWatch.loading')
              : isGoldReservesGroup
                ? t('etfShares.goldReserves.loading')
                : isScfiGroup
                  ? t('etfShares.scfi.loading')
                  : isHydropowerGroup
                    ? t('etfShares.hydropower.loading')
                : isUsCompareGroup
                  ? t('etfShares.usCompare.loading')
                : isInventoryGroup
              ? t('etfShares.aluminumInventory.loading')
              : isAluminumGroup
                ? t('etfShares.aluminum.loading')
                : isThreeGorgesGroup
                  ? t('etfShares.threeGorges.loading')
                  : isHogCycleGroup
                    ? t('etfShares.hogCycle.loading')
                  : isMarginGroup
                    ? t('etfShares.margin.loading')
                    : t('etfShares.loading')
  const noDataText = isMemoryComputeGroup
    ? t('etfShares.memoryCompute.noData')
    : isNationalTeamGroup
    ? t('etfShares.nationalTeam.noData')
    : isCoalLtcGroup
    ? t('etfShares.coalLtc.noData')
    : isCoalGroup
    ? t('etfShares.coal.noData')
    : isCoalMonthlyGroup
      ? t('etfShares.coalMonthly.noData')
      : isCoalPowerProfitGroup
        ? t('etfShares.coalPowerProfit.noData')
        : isGlobalCoalGroup
          ? t('etfShares.globalCoal.noData')
          : isCoalPciGroup
            ? t('etfShares.coalPci.noData')
          : isAutoSalesGroup
            ? t('etfShares.autoSales.noData')
            : isUsM2GoldGroup
              ? t('etfShares.usM2Gold.noData')
              : isDividendYieldGroup
                ? t('etfShares.dividendYield.noData')
                : isSectorDividendYieldGroup
                  ? t('etfShares.sectorDividendYield.noData')
                : isDividendWatchGroup
                  ? t('etfShares.dividendWatch.noData')
              : isGoldReservesGroup
                ? t('etfShares.goldReserves.noData')
                : isScfiGroup
                  ? t('etfShares.scfi.noData')
                  : isHydropowerGroup
                    ? t('etfShares.hydropower.noData')
                : isUsCompareGroup
                  ? t('etfShares.usCompare.noData')
                : isInventoryGroup
              ? t('etfShares.aluminumInventory.noData')
              : isAluminumGroup
                ? t('etfShares.aluminum.noData')
                : isThreeGorgesGroup
                  ? t('etfShares.threeGorges.noData')
                  : isHogCycleGroup
                    ? t('etfShares.hogCycle.noData')
                  : isMarginGroup
                    ? t('etfShares.margin.noData')
                    : t('etfShares.errors.noData')
  const metricsCurve = isMetricsPayload(curve) ? curve : null
  const nationalTeamCurve = isNationalTeamPayload(curve) ? curve : null
  const watchPayload = isWatchPayload(curve) ? curve : null
  const memoryComputeCurve = isMemoryComputePayload(curve) ? curve : null
  const shareCurve =
    curve &&
    !isMetricsPayload(curve) &&
    !isWatchPayload(curve) &&
    !isNationalTeamPayload(curve) &&
    !isMemoryComputePayload(curve)
      ? curve
      : null
  const hasData = memoryComputeCurve
    ? memoryComputeCurve.memory.tables.length > 0 ||
      memoryComputeCurve.gpu.domestic.length > 0 ||
      memoryComputeCurve.tightness.score !== null
    : nationalTeamCurve
    ? nationalTeamCurve.dates.length > 0 && nationalTeamCurve.funds.length > 0
    : metricsCurve
    ? metricsCurve.metrics.length > 0 && metricsCurve.dates.length > 0
    : watchPayload
      ? watchPayload.rows.length > 0
      : Boolean(shareCurve && shareCurve.funds.length > 0)
  const fundMetas = activeGroup?.funds ?? []
  const curveFunds = shareCurve?.funds ?? []
  const rangeOptions = (catalog?.allowed_days ?? [30, 60, 90, 120, 250]).filter(
    (value) => value <= 250,
  )
  const rangeLabel = (value: number) =>
    isThreeGorgesGroup
      ? t('etfShares.threeGorges.rangeDays', { count: value })
      : t('etfShares.rangeDays', { count: value })
  const categories = CATEGORY_ORDER
    .map((category) => ({
      id: category,
      items: groups.filter((group) => group.category === category),
    }))
    .filter((category) => category.items.length > 0)

  const colorFor = useCallback(
    (code: string) => {
      const index = fundMetas.findIndex((fund) => fund.code === code)
      if (index >= 0) return seriesColor(index)
      const fallback = curveFunds.findIndex((fund) => fund.code === code)
      return seriesColor(fallback)
    },
    [fundMetas, curveFunds],
  )

  const chartSeries = curveFunds
    .filter((fund) => !hiddenCodes.includes(fund.code))
    .filter((fund) => !focusedCode || fund.code === focusedCode)
    .map((fund) => ({
      code: fund.code,
      name: fund.name,
      color: colorFor(fund.code),
      values: fund.values,
    }))

  const focusedFund =
    focusedCode && shareCurve
      ? shareCurve.funds.find((fund) => fund.code === focusedCode) ?? null
      : null
  const detailDailyTitle = t('etfShares.detail.dailyTitle')
  const detailDailyHint = t('etfShares.detail.dailyHint')
  const detailDailyUnit = t('etfShares.detail.dailyYUnit')
  const detailDailyEmpty = t('etfShares.detail.dailyEmpty')
  const detailRecentTitle = t('etfShares.detail.recentTitle')
  const detailRecentUnit = t('etfShares.detail.recentYUnit')
  const detailRecentEmpty = t('etfShares.detail.recentEmpty')

  const selectGroup = (id: string) => {
    setGroupId(id)
    const nextOptions = (catalog?.allowed_days ?? [30, 60, 90, 120, 250]).filter(
      (value) => value <= 250,
    )
    if (!nextOptions.includes(days)) {
      setDays(catalog?.default_days ?? 90)
    }
    setHiddenCodes([])
    setFocusedCode(null)
  }

  const toggleHidden = (code: string) => {
    setHiddenCodes((current) =>
      current.includes(code) ? current.filter((item) => item !== code) : [...current, code],
    )
  }

  const refresh = () => {
    refreshIntent.current = true
    setReloadToken((current) => current + 1)
  }

  const refreshAll = async () => {
    if (refreshingAll) return
    const targets = groups.filter((group) => group.available !== false)
    if (targets.length === 0) return
    setRefreshingAll(true)
    setRefreshAllProgress({ done: 0, total: targets.length })
    const failed: string[] = []
    let done = 0
    for (const group of targets) {
      try {
        if (group.id === 'usCompare') {
          if (groupId === 'usCompare') {
            setUsCompareRefreshSignal((current) => current + 1)
          } else {
            await etfSharesApi.usCompare(US_COMPARE_DEFAULT_SYMBOLS, 'ytd', true)
          }
        } else {
          await etfSharesApi.refresh(
            group.id,
            days,
            FULL_HISTORY_GROUP_IDS.has(group.id),
          )
        }
      } catch {
        failed.push(groupLabel(group))
      }
      done += 1
      setRefreshAllProgress({ done, total: targets.length })
    }
    setRefreshingAll(false)
    setRefreshAllProgress(null)
    if (failed.length > 0) {
      toast(
        t('etfShares.refreshAllPartial', {
          done: targets.length - failed.length,
          failed: failed.join(', '),
        }),
        'error',
      )
    } else {
      toast(t('etfShares.refreshAllDone', { count: targets.length }), 'success')
    }
    if (groupId !== 'usCompare') {
      refreshIntent.current = false
      setReloadToken((current) => current + 1)
    }
  }

  const handleCoalChanged = () => {
    refreshIntent.current = false
    setReloadToken((current) => current + 1)
  }

  const updatedLine = curve?.as_of
    ? t('etfShares.updatedAt', { date: curve.as_of })
    : t('etfShares.updatedUnknown')
  const updatedCount =
    isDividendWatchGroup && watchPayload
      ? t('etfShares.dividendWatch.updatedCount', {
          count: watchPayload.rows.length,
        })
      : isMemoryComputeGroup && memoryComputeCurve
      ? t('etfShares.memoryCompute.updatedCount', {
          count: memoryComputeCurve.coverage.trading_days,
          total: memoryComputeCurve.coverage.target,
        })
      : curve && 'dates' in curve && curve.dates.length > 0
      ? isCoalGroup
        ? t('etfShares.coal.updatedCount', { count: curve.coverage.trading_days })
        : isCoalLtcGroup
          ? t('etfShares.coalLtc.updatedCount', {
              count: curve.coverage.trading_days,
            })
          : isCoalMonthlyGroup
          ? t('etfShares.coalMonthly.updatedCount', {
              count: curve.coverage.trading_days,
            })
          : isCoalPowerProfitGroup
            ? t('etfShares.coalPowerProfit.updatedCount', {
                count: curve.coverage.trading_days,
              })
            : isGlobalCoalGroup
              ? t('etfShares.globalCoal.updatedCount', {
                  count: curve.coverage.trading_days,
                })
              : isCoalPciGroup
                ? t('etfShares.coalPci.updatedCount', {
                    count: curve.coverage.trading_days,
                  })
              : isAutoSalesGroup
                ? t('etfShares.autoSales.updatedCount', {
                    count: curve.coverage.trading_days,
                  })
                : isUsM2GoldGroup
                  ? t('etfShares.usM2Gold.updatedCount', {
                      count: curve.coverage.trading_days,
                    })
                  : isDividendYieldGroup
                    ? t('etfShares.dividendYield.updatedCount', {
                        count: curve.coverage.trading_days,
                      })
                  : isSectorDividendYieldGroup
                    ? t('etfShares.sectorDividendYield.updatedCount', {
                        count: curve.coverage.trading_days,
                      })
                  : isGoldReservesGroup
                    ? t('etfShares.goldReserves.updatedCount', {
                        count: curve.coverage.trading_days,
                      })
                    : isScfiGroup
                      ? t('etfShares.scfi.updatedCount', {
                          count: curve.coverage.trading_days,
                        })
                      : isHydropowerGroup
                        ? t('etfShares.hydropower.updatedCount', {
                            count: curve.coverage.trading_days,
                          })
                    : isInventoryGroup
                ? t('etfShares.aluminumInventory.updatedCount', {
                    count: curve.coverage.trading_days,
                  })
                : isThreeGorgesGroup
                  ? t('etfShares.threeGorges.updatedCount', {
                      count: curve.coverage.trading_days,
                    })
                  : isHogCycleGroup
                    ? t('etfShares.hogCycle.updatedCount', {
                        months: curve.coverage.trading_days,
                        days: isMetricsPayload(curve)
                          ? curve.daily?.dates.length ?? 0
                          : 0,
                      })
                  : t('etfShares.updatedCount', {
                      count: curve.coverage.trading_days,
                    })
      : ''

  return (
    <div className="w-full space-y-4">
      <section className="card overflow-hidden">
        <div className="flex flex-col gap-3 p-4 md:flex-row md:items-start md:justify-between md:p-5">
          <div className="flex gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-sky-500 to-blue-500 shadow-sm">
              <LineChart className="h-5 w-5 text-white" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-lg font-bold md:text-xl">{pageTitle}</h1>
                <Badge variant="secondary">{pageBadge}</Badge>
              </div>
              {activeGroup?.available !== false && (
                <>
                  <p className="mt-1 text-[12px] text-muted-foreground md:text-[13px]">
                    {pageSubtitle}
                  </p>
                  {!isUsCompareGroup && (
                    <p className="mt-0.5 text-[11px] text-muted-foreground/80">
                      {updatedLine}
                      {updatedCount}
                    </p>
                  )}
                </>
              )}
            </div>
          </div>
          {activeGroup?.available !== false && (
            <div className="flex items-center gap-2">
              {!isUsCompareGroup &&
                !isCoalGroup &&
                !isCoalLtcGroup &&
                !isCoalMonthlyGroup &&
                !isCoalPowerProfitGroup &&
                !isAutoSalesGroup &&
                !isUsM2GoldGroup &&
                !isDividendYieldGroup &&
                !isSectorDividendYieldGroup &&
                !isDividendWatchGroup &&
                !isGoldReservesGroup &&
                !isScfiGroup &&
                !isHydropowerGroup &&
                !isHogCycleGroup &&
                !isInventoryGroup &&
                !isMemoryComputeGroup && (
                <Select
                  value={String(days)}
                  onValueChange={(value) => setDays(Number(value))}
                  disabled={refreshingAll}
                >
                  <SelectTrigger
                    className="h-8 w-[190px] text-[12px]"
                    aria-label={rangeLabel(days)}
                  >
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {rangeOptions.map((value) => (
                      <SelectItem key={value} value={String(value)}>
                        {rangeLabel(value)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
              {!isUsCompareGroup && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={refresh}
                  disabled={loading || refreshingAll}
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
                  {t('etfShares.refresh')}
                </Button>
              )}
              <Button
                variant="outline"
                size="sm"
                onClick={() => void refreshAll()}
                disabled={refreshingAll || loading}
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${refreshingAll ? 'animate-spin' : ''}`}
                />
                {refreshAllProgress
                  ? t('etfShares.refreshingAll', {
                      done: refreshAllProgress.done,
                      total: refreshAllProgress.total,
                    })
                  : t('etfShares.refreshAll')}
              </Button>
            </div>
          )}
        </div>
        {filling && curve && (
          <div className="flex items-center gap-2 border-t border-border/60 bg-accent/20 px-4 py-1.5 text-[11px] text-muted-foreground md:px-5">
            <Loader2 className="h-3 w-3 animate-spin" />
            {t('etfShares.filling', {
              have: curve.coverage.trading_days,
              need: curve.coverage.target,
            })}
          </div>
        )}
      </section>

      <div className="grid gap-4 lg:grid-cols-[188px_minmax(0,1fr)]">
        <aside className="card hidden h-fit p-2 lg:block">
          {categories.map((category) => (
            <div key={category.id}>
              <div className="px-2 py-1.5 text-[10px] font-medium tracking-wide text-muted-foreground/70">
                {categoryLabel(category.id)}
              </div>
              {category.items.map((group) => (
                <GroupNavItem
                  key={group.id}
                  group={group}
                  active={group.id === groupId}
                  label={groupLabel(group)}
                  plannedLabel={t('etfShares.planned')}
                  onClick={() => selectGroup(group.id)}
                />
              ))}
            </div>
          ))}
        </aside>

        <div className="min-w-0 space-y-4">
          <div className="space-y-2 lg:hidden">
            {categories.map((category) => (
              <div key={category.id}>
                <div className="mb-1 px-1 text-[10px] font-medium tracking-wide text-muted-foreground/70">
                  {categoryLabel(category.id)}
                </div>
                <div className="-mx-1 flex gap-1.5 overflow-x-auto scrollbar-none px-1">
                  {category.items.map((group) => (
                    <button
                      key={group.id}
                      type="button"
                      onClick={() => selectGroup(group.id)}
                      className={`shrink-0 rounded-full border px-3 py-1 text-[11px] transition-colors ${
                        group.id === groupId
                          ? 'border-transparent bg-accent/70 font-medium text-foreground'
                          : 'border-border/60 text-muted-foreground'
                      }`}
                    >
                      {groupLabel(group)}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>

          {activeGroup && !activeGroup.available ? (
            <PlannedGroup group={activeGroup} label={groupLabel(activeGroup)} />
          ) : isUsCompareGroup ? (
            <UsCompareDashboard refreshSignal={usCompareRefreshSignal} />
          ) : loading ? (
            <section className="card flex h-[320px] items-center justify-center gap-2 text-[13px] text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
              {loadingText}
            </section>
          ) : isCoalGroup && metricsCurve ? (
            <CoalDashboard data={metricsCurve} onChanged={handleCoalChanged} />
          ) : isCoalLtcGroup && metricsCurve ? (
            <CoalLtcDashboard data={metricsCurve} />
          ) : isCoalMonthlyGroup && metricsCurve ? (
            <CoalMonthlyDashboard data={metricsCurve} />
          ) : isCoalPowerProfitGroup && metricsCurve ? (
            <CoalPowerProfitDashboard data={metricsCurve} />
          ) : isAluminumGroup && metricsCurve ? (
            <AluminumDashboard data={metricsCurve} />
          ) : isInventoryGroup && metricsCurve ? (
            <AluminumInventoryDashboard data={metricsCurve} />
          ) : isThreeGorgesGroup && metricsCurve ? (
            <ThreeGorgesDashboard data={metricsCurve} />
          ) : isGlobalCoalGroup && metricsCurve ? (
            <GlobalCoalDashboard data={metricsCurve} />
          ) : isCoalPciGroup && metricsCurve ? (
            <CoalPciDashboard data={metricsCurve} />
          ) : isAutoSalesGroup && metricsCurve ? (
            <AutoSalesDashboard data={metricsCurve} />
          ) : isUsM2GoldGroup && metricsCurve ? (
            <UsM2GoldDashboard data={metricsCurve} />
          ) : isGoldReservesGroup && metricsCurve ? (
            <GoldReservesDashboard data={metricsCurve} />
          ) : isScfiGroup && metricsCurve ? (
            <ScfiDashboard data={metricsCurve} />
          ) : isHydropowerGroup && metricsCurve ? (
            <HydropowerDashboard data={metricsCurve} />
          ) : isHogCycleGroup && metricsCurve ? (
            <HogCycleDashboard data={metricsCurve} />
          ) : isDividendYieldGroup && metricsCurve ? (
            <DividendYieldDashboard data={metricsCurve} />
          ) : isSectorDividendYieldGroup && metricsCurve ? (
            <SectorDividendYieldDashboard data={metricsCurve} />
          ) : isDividendWatchGroup && watchPayload ? (
            <DividendWatchDashboard data={watchPayload} onChanged={handleCoalChanged} />
          ) : isNationalTeamGroup && nationalTeamCurve ? (
            <NationalTeamDashboard data={nationalTeamCurve} />
          ) : isMemoryComputeGroup && memoryComputeCurve ? (
            <MemoryComputeDashboard data={memoryComputeCurve} />
          ) : !hasData ? (
            <section className="card flex h-[320px] flex-col items-center justify-center gap-2 px-6 text-center">
              <p className="text-[13px] text-muted-foreground">{noDataText}</p>
              <Button variant="outline" size="sm" onClick={refresh}>
                <RefreshCw className="h-3.5 w-3.5" />
                {t('etfShares.refresh')}
              </Button>
            </section>
          ) : isMarginGroup && metricsCurve ? (
            <MarginDashboard data={metricsCurve} />
          ) : shareCurve ? (
            <>
              <section className="card overflow-hidden">
                <div className="flex items-center gap-2 border-b border-border/60 px-4 py-2.5">
                  <span
                    className="h-4 w-1 rounded"
                    style={{ backgroundColor: activeGroup?.accent }}
                  />
                  <h2 className="text-[13px] font-semibold">
                    {activeGroup ? groupLabel(activeGroup) : ''}
                  </h2>
                  <Badge variant="secondary" className="text-[10px]">
                    {t('etfShares.fundCount', { count: curveFunds.length })}
                  </Badge>
                  <Badge variant="secondary" className="text-[10px]">
                    {t('etfShares.tradingDays', { count: shareCurve.coverage.trading_days })}
                  </Badge>
                  {shareCurve.as_of && (
                    <Badge variant="secondary" className="text-[10px]">
                      {shareCurve.as_of}
                    </Badge>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-2.5 p-3 sm:grid-cols-3 md:p-4 lg:grid-cols-5">
                  {curveFunds.map((fund) => (
                    <FundCard
                      key={fund.code}
                      fund={fund}
                      color={colorFor(fund.code)}
                      active={focusedCode === fund.code}
                      unit={cardUnit}
                      onClick={() =>
                        setFocusedCode((current) => (current === fund.code ? null : fund.code))
                      }
                    />
                  ))}
                </div>
              </section>

              <section className="card overflow-hidden">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 px-4 py-3">
                  <div className="text-[13px] font-semibold">{chartTitle}</div>
                  <div className="text-[11px] text-muted-foreground">
                    {t('etfShares.chart.hint')}
                  </div>
                </div>
                <div className="px-2 pb-2 pt-3 md:px-4">
                  <div className="mb-1 flex flex-wrap items-center gap-1.5">
                    {curveFunds.map((fund) => {
                      const hidden = hiddenCodes.includes(fund.code)
                      const color = colorFor(fund.code)
                      return (
                        <button
                          key={fund.code}
                          type="button"
                          onClick={() => toggleHidden(fund.code)}
                          aria-pressed={!hidden}
                          className={`flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] transition-colors ${
                            hidden
                              ? 'border-border/50 text-muted-foreground/50'
                              : 'border-border/70 text-foreground/80 hover:bg-accent/40'
                          }`}
                        >
                          <span
                            className="h-2 w-2 shrink-0 rounded-sm border"
                            style={{
                              borderColor: color,
                              backgroundColor: hidden ? 'transparent' : color,
                            }}
                          />
                          <span className={hidden ? 'line-through' : ''}>{fund.name}</span>
                          <span className="font-mono text-[10px] text-muted-foreground">
                            {fund.code}
                          </span>
                        </button>
                      )
                    })}
                  </div>
                  <ShareChart
                    dates={shareCurve.dates}
                    series={chartSeries}
                    emptyText={chartEmpty}
                    unitLabel={chartYUnit}
                    ariaLabel={chartTitle}
                  />
                </div>
              </section>

              {focusedFund && (
                <div className="grid gap-4 xl:grid-cols-2">
                  <section className="card overflow-hidden">
                    <div className="flex items-center gap-2 border-b border-border/60 px-4 py-2.5">
                      <span
                        className="h-4 w-1 rounded"
                        style={{ backgroundColor: colorFor(focusedFund.code) }}
                      />
                      <h2 className="text-[13px] font-semibold">{detailDailyTitle}</h2>
                      <span
                        className="truncate text-[12px]"
                        style={{ color: colorFor(focusedFund.code) }}
                      >
                        {focusedFund.name}
                      </span>
                      <Badge variant="secondary" className="ml-auto shrink-0 text-[10px]">
                        {focusedFund.code}
                      </Badge>
                    </div>
                    <div className="px-2 pb-2 pt-3 md:px-4">
                      <p className="mb-1 text-[11px] text-muted-foreground">{detailDailyHint}</p>
                      <DailyChangeChart
                        dates={shareCurve.dates}
                        values={focusedFund.values}
                        emptyText={detailDailyEmpty}
                        unitLabel={detailDailyUnit}
                        valueUnit={cardUnit}
                        ariaLabel={`${detailDailyTitle} ${focusedFund.name}`}
                      />
                    </div>
                  </section>

                  <section className="card overflow-hidden">
                    <div className="flex items-center gap-2 border-b border-border/60 px-4 py-2.5">
                      <span
                        className="h-4 w-1 rounded"
                        style={{ backgroundColor: colorFor(focusedFund.code) }}
                      />
                      <h2 className="text-[13px] font-semibold">{detailRecentTitle}</h2>
                      <span
                        className="truncate text-[12px]"
                        style={{ color: colorFor(focusedFund.code) }}
                      >
                        {focusedFund.name}
                      </span>
                      <Badge variant="secondary" className="ml-auto shrink-0 text-[10px]">
                        {focusedFund.code}
                      </Badge>
                    </div>
                    <div className="px-2 pb-2 pt-3 md:px-4">
                      <RecentTrendChart
                        dates={shareCurve.dates.slice(-10)}
                        values={focusedFund.values.slice(-10)}
                        color={colorFor(focusedFund.code)}
                        emptyText={detailRecentEmpty}
                        unitLabel={detailRecentUnit}
                        ariaLabel={`${detailRecentTitle} ${focusedFund.name}`}
                      />
                    </div>
                  </section>
                </div>
              )}

              <p className="px-1 text-[11px] text-muted-foreground/80">
                {t('etfShares.caveat')}
              </p>
            </>
          ) : null}
        </div>
      </div>
    </div>
  )
}

export default EtfSharesPage
