import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import { AlertTriangle, Activity, ShieldAlert, ChevronDown, Newspaper, Share2, Gauge, SlidersHorizontal } from 'lucide-react'
import {
  dashboardApi,
  discoveryApi,
  portfolioApi,
  homeApi,
  type DashboardMarketIndex,
  type DashboardCommodity,
  type DashboardDefensiveTop,
  type DashboardFearGreed,
  type DashboardFearGreedLevel,
  type DashboardMarketStatus,
  type DashboardMonitorStock,
  type DashboardPortfolioSummary,
  type PortfolioDiagnostics,
  type PortfolioBenchmark,
  type AlertHitToday,
  type PortfolioTodo,
  type CurateCandidate,
  type CuratedItem,
  type AttributionItem,
  type PortfolioAiReview,
  type DashboardBrief,
  type MarketMapSnapshot,
} from '@panwatch/api'
import { Switch } from '@panwatch/base-ui/components/ui/switch'
import { useTranslation } from 'react-i18next'
import { Onboarding } from '@panwatch/biz-ui/components/onboarding'
import Sparkline from '@/components/Sparkline'
import BenchChart from '@/components/BenchChart'
import MarketCloudMap from '@/components/MarketCloudMap'
import { HoldingAnnouncementsCard, PortfolioCalendarCard } from '@/components/PortfolioEventCards'
import { formatNumber } from '@/i18n/format'
import { marketSignTextClass } from '@/lib/market-colors'
import type { DashboardSectionId } from '@/lib/dashboard-sections'
import { useDashboardSections } from '@/hooks/use-dashboard-sections'
import { useLocalStorage } from '@/lib/utils'

// 弹窗和图片生成代码只在用户打开时下载，不参与首页首屏加载。
const StockInsightModal = lazy(() => import('@panwatch/biz-ui/components/stock-insight-modal'))
const BenchmarkShareCard = lazy(() => import('@/components/BenchmarkShareCard'))
const DiagnosticsShareCard = lazy(() => import('@/components/DiagnosticsShareCard'))
const DigestShareCard = lazy(() => import('@/components/DigestShareCard'))

function pct(v?: number | null, digits = 2): string {
  if (v == null || !isFinite(v)) return '--'
  return `${v > 0 ? '+' : ''}${v.toFixed(digits)}%`
}
function moveColor(v?: number | null): string {
  return marketSignTextClass(v)
}
/** 涨跌着色 chip 的背景+文字类；null/平盘使用中性色。 */
function pctChipCls(v?: number | null): string {
  if (v == null) return 'bg-accent text-muted-foreground'
  if (v > 0) return 'bg-market-up/10 text-market-up'
  if (v < 0) return 'bg-market-down/10 text-market-down'
  return 'bg-accent text-muted-foreground'
}
/** 恐贪五档配色：恐慌端冷绿，贪婪端暖红。 */
const FEAR_GREED_STYLE: Record<DashboardFearGreedLevel, { text: string; chip: string }> = {
  extreme_fear: { text: 'text-emerald-600', chip: 'bg-emerald-500/15 text-emerald-600' },
  fear: { text: 'text-lime-600', chip: 'bg-lime-500/15 text-lime-600' },
  neutral: { text: 'text-amber-600', chip: 'bg-amber-500/15 text-amber-600' },
  greed: { text: 'text-orange-600', chip: 'bg-orange-500/15 text-orange-600' },
  extreme_greed: { text: 'text-rose-600', chip: 'bg-rose-500/15 text-rose-600' },
}

/** 恐贪指数卡片：百分位 / 韭圈儿两个数据源共用同一展示。 */
function FearGreedCard({ data, error, titleKey }: {
  data: DashboardFearGreed | null
  error: boolean
  titleKey: string
}) {
  const { t } = useTranslation('configuration')
  const dashboardT = t as unknown as (key: string, options?: Record<string, unknown>) => string
  return (
    <div className="card mb-3 px-3 py-2.5" title={dashboardT('dashboard.fearGreed.hint')}>
      <div className="grid grid-cols-1 gap-2 md:grid-cols-[auto_minmax(0,1fr)_auto] md:items-center md:gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <Gauge className="h-4 w-4 text-muted-foreground" />
          <span className="text-[12px] font-medium">{dashboardT(titleKey)}</span>
          {data ? (
            <>
              <span className={`font-mono text-[22px] font-bold leading-none ${FEAR_GREED_STYLE[data.level].text}`}>
                {data.score.toFixed(1)}
              </span>
              <span className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${FEAR_GREED_STYLE[data.level].chip}`}>
                {dashboardT(`dashboard.fearGreed.level.${data.level}`)}
              </span>
              {data.change != null && (
                <span
                  className={`font-mono text-[11px] ${moveColor(data.change)}`}
                  title={dashboardT('dashboard.fearGreed.change')}
                >
                  {data.change > 0 ? '+' : ''}{data.change.toFixed(1)}
                </span>
              )}
            </>
          ) : (
            <span className="text-[11px] text-muted-foreground">
              {error ? dashboardT('dashboard.fearGreed.unavailable') : dashboardT('dashboard.loading')}
            </span>
          )}
        </div>

        {data && (
          <>
            <div className="min-w-0">
              <div
                className="relative h-1.5 rounded-full"
                style={{ background: 'linear-gradient(90deg,#00b451 0 25%,#85d700 25% 45%,#ffcc00 45% 55%,#ff7e00 55% 75%,#d0021b 75% 100%)' }}
              >
                <span
                  className="absolute top-1/2 h-3 w-[3px] -translate-x-1/2 -translate-y-1/2 rounded-full bg-foreground shadow-sm"
                  style={{ left: `${Math.min(100, Math.max(0, data.score))}%` }}
                />
              </div>
              <div className="mt-1 flex justify-between font-mono text-[9px] text-muted-foreground">
                <span>{dashboardT('dashboard.fearGreed.fearSide')}</span>
                <span>{dashboardT('dashboard.fearGreed.greedSide')}</span>
              </div>
            </div>
            <div className="flex items-center gap-3 md:justify-end">
              <Sparkline
                data={data.history.map((point) => point.score)}
                height={26}
                className="w-24 text-muted-foreground"
              />
              <div className="text-right text-[10px] leading-tight text-muted-foreground">
                <div className="font-mono">{dashboardT('dashboard.fearGreed.asOf', { date: data.date })}</div>
                <a
                  href={data.source.url}
                  target="_blank"
                  rel="noreferrer"
                  className="hover:text-primary"
                  title={data.source.methodology}
                >
                  {data.source.name}
                </a>
                <a
                  href="https://funddb.cn/tool/fear"
                  target="_blank"
                  rel="noreferrer"
                  className="mt-0.5 block hover:text-primary"
                  title={dashboardT('dashboard.fearGreed.compareHint')}
                >
                  {dashboardT('dashboard.fearGreed.compare')}
                </a>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

function slopeArrow(v?: number | null): string {
  if (v == null || !isFinite(v)) return '—'
  if (v > 0.2) return '↗'
  if (v < -0.2) return '↘'
  return '→'
}

/** 高股息三巨头做头观察：只展示状态，集体走弱时给大盘见顶提示。 */
function DefensiveTopCard({ data, error, onSelect }: {
  data: DashboardDefensiveTop | null
  error: boolean
  onSelect: (symbol: string, name: string) => void
}) {
  const { t } = useTranslation('configuration')
  const dashboardT = t as unknown as (key: string, options?: Record<string, unknown>) => string
  const collective = data?.collective
  return (
    <div className="card mb-3 px-3 py-2.5" title={dashboardT('dashboard.defensiveTop.hint')}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <ShieldAlert className="h-4 w-4 text-muted-foreground" />
        <span className="text-[12px] font-medium">{dashboardT('dashboard.defensiveTop.title')}</span>
        {collective ? (
          <span className={`ml-auto rounded px-1.5 py-0.5 text-[11px] font-medium ${collective.warning ? 'bg-rose-500/15 text-rose-600' : 'bg-emerald-500/15 text-emerald-600'}`}>
            {collective.warning
              ? dashboardT('dashboard.defensiveTop.collectiveWarning', { triggered: collective.triggered, total: collective.total })
              : dashboardT('dashboard.defensiveTop.collectiveCalm', { triggered: collective.triggered, total: collective.total })}
          </span>
        ) : (
          <span className="ml-auto text-[11px] text-muted-foreground">
            {error ? dashboardT('dashboard.defensiveTop.unavailable') : dashboardT('dashboard.loading')}
          </span>
        )}
      </div>
      {data && (
        <>
          <div className="grid grid-cols-1 gap-1.5 md:grid-cols-3">
            {data.stocks.map((stock) => (
              <button
                key={stock.symbol}
                type="button"
                onClick={() => onSelect(stock.symbol, stock.name)}
                className="rounded-md border border-border/50 px-2 py-1.5 text-left transition-colors hover:border-primary/40 hover:bg-accent/30"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="truncate text-[11px] text-muted-foreground">{stock.name}</div>
                    <div className="font-mono text-[14px] leading-tight text-foreground">
                      {stock.close != null ? stock.close.toFixed(2) : '--'}
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    {stock.change_pct != null && (
                      <span className={`rounded px-1 py-0.5 font-mono text-[9px] ${pctChipCls(stock.change_pct)}`}>
                        {pct(stock.change_pct)}
                      </span>
                    )}
                    {stock.spark && stock.spark.length >= 2 && (
                      <div className="w-14">
                        <Sparkline data={stock.spark} height={20} className={moveColor(stock.change_pct)} />
                      </div>
                    )}
                  </div>
                </div>
                {stock.available ? (
                  <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 font-mono text-[10px] text-muted-foreground">
                    <span title={dashboardT('dashboard.defensiveTop.highHint', {
                      price: stock.high60 != null ? stock.high60.toFixed(2) : '--',
                      date: stock.high60_date || '--',
                    })}>
                      {dashboardT('dashboard.defensiveTop.drawdown')}{' '}
                      <span className={moveColor(stock.drawdown_pct)}>{pct(stock.drawdown_pct)}</span>
                    </span>
                    <span title={dashboardT('dashboard.defensiveTop.slopeHint', {
                      ma20: pct(stock.ma20_slope_pct),
                      ma60: pct(stock.ma60_slope_pct),
                    })}>
                      {dashboardT('dashboard.defensiveTop.ma20')}{' '}
                      <span className={moveColor(stock.vs_ma20_pct)}>{pct(stock.vs_ma20_pct)}</span>{' '}
                      <span className={moveColor(stock.ma20_slope_pct)}>{slopeArrow(stock.ma20_slope_pct)}</span>
                      <span className="mx-1 text-muted-foreground/30">|</span>
                      {dashboardT('dashboard.defensiveTop.ma60')}{' '}
                      <span className={moveColor(stock.vs_ma60_pct)}>{pct(stock.vs_ma60_pct)}</span>{' '}
                      <span className={moveColor(stock.ma60_slope_pct)}>{slopeArrow(stock.ma60_slope_pct)}</span>
                    </span>
                  </div>
                ) : (
                  <div className="mt-1 text-[10px] text-muted-foreground">
                    {dashboardT('dashboard.defensiveTop.insufficient')}
                  </div>
                )}
              </button>
            ))}
          </div>
          <div className="mt-1.5 text-[10px] text-muted-foreground">
            {dashboardT('dashboard.defensiveTop.rule', {
              count: collective?.threshold ?? 2,
              drawdown: collective?.drawdown_pct ?? 8,
            })}
            {data.as_of ? ` · ${dashboardT('dashboard.defensiveTop.asOf', { date: data.as_of })}` : ''}
          </div>
        </>
      )}
    </div>
  )
}

/** 商品价格格式化：沪铝主连为整数，离岸人民币四位小数，其余保留两位小数。 */
function formatCommodityPrice(cm: DashboardCommodity): string {
  if (cm.current_price == null) return '--'
  if (cm.symbol === 'AL0') return cm.current_price.toFixed(0)
  if (cm.symbol === 'CNH') return cm.current_price.toFixed(4)
  return cm.current_price.toFixed(2)
}
/** 金额展示:+¥2,175 风格(千分位 + 正负号),脱敏场景外的常规展示用。 */
function fmtMoney(v?: number | null): string {
  if (v == null || !isFinite(v)) return '--'
  const sign = v > 0 ? '+' : v < 0 ? '-' : ''
  return `${sign}¥${formatNumber(Math.abs(v), { maximumFractionDigits: 0 })}`
}
/** 去掉常见 markdown 标记,供简报摘要行取纯文本用。 */
function stripMarkdown(s: string): string {
  return s
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/!\[.*?\]\(.*?\)/g, '')
    .replace(/\[(.*?)\]\(.*?\)/g, '$1')
    .replace(/[#*_>`~]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}
function formatHeaderTime(d: Date, translate: (key: string, options?: Record<string, unknown>) => string): string {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return translate('dashboard.refreshed', { time: `${y}-${m}-${day} ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })}` })
}

// 市场分布 stacked 条配色:CN 用品牌色,US/HK 用差异化色区分
const MARKET_BAR_CLS: Record<string, string> = {
  CN: 'bg-primary',
  US: 'bg-emerald-500',
  HK: 'bg-orange-500',
}

const INDEX_TRANSLATION_KEYS: Record<string, string> = {
  '000001': 'sseComposite',
  '399001': 'szseComponent',
  '399006': 'chinext',
  '000688': 'star50',
  HSI: 'hangSeng',
  IXIC: 'nasdaq',
  DJI: 'dowJones',
  '000300': 'csi300',
}

export default function DashboardPage() {
  const navigate = useNavigate()
  const { t } = useTranslation('configuration')
  const dashboardT = t as unknown as (key: string, options?: Record<string, unknown>) => string
  const [loading, setLoading] = useState(true)
  const [holdingsLoading, setHoldingsLoading] = useState(true)
  const [hasWatchlist, setHasWatchlist] = useState(false)
  const loadId = useRef(0)
  const benchLoadId = useRef(0)
  const [indices, setIndices] = useState<DashboardMarketIndex[]>([])
  const [commodities, setCommodities] = useState<DashboardCommodity[]>([])
  const [fearGreed, setFearGreed] = useState<DashboardFearGreed | null>(null)
  const [fearGreedError, setFearGreedError] = useState(false)
  const [defensiveTop, setDefensiveTop] = useState<DashboardDefensiveTop | null>(null)
  const [defensiveTopError, setDefensiveTopError] = useState(false)
  const [marketMap, setMarketMap] = useState<MarketMapSnapshot | null>(null)
  const [marketMapError, setMarketMapError] = useState(false)
  const [autoRefresh, setAutoRefresh] = useLocalStorage('panwatch_dashboard_autoRefresh', true)
  const { visible: visibleSections } = useDashboardSections()
  const showsSection = useCallback(
    (id: DashboardSectionId) => visibleSections.has(id),
    [visibleSections],
  )
  const [monitorSnapshot, setMonitorSnapshot] = useState<DashboardMonitorStock[]>([])
  const [diag, setDiag] = useState<PortfolioDiagnostics | null>(null)
  const [bench, setBench] = useState<PortfolioBenchmark | null>(null)
  const [benchState, setBenchState] = useState<'loading' | 'ready' | 'empty' | 'error'>('loading')
  const [alertHits, setAlertHits] = useState<AlertHitToday[]>([])
  const [todos, setTodos] = useState<PortfolioTodo[]>([])
  const [curated, setCurated] = useState<{ key: string; items: CuratedItem[] }>({ key: '', items: [] })
  const [attribution, setAttribution] = useState<AttributionItem[]>([])
  const [showAllContrib, setShowAllContrib] = useState(false)
  const [aiReview, setAiReview] = useState<PortfolioAiReview | null>(null)
  const [aiReviewLoading, setAiReviewLoading] = useState(false)
  const [brief, setBrief] = useState<DashboardBrief | null>(null)
  const [briefOpen, setBriefOpen] = useState(false)
  const [portfolioSummary, setPortfolioSummary] = useState<DashboardPortfolioSummary | null>(null)
  const [marketStatus, setMarketStatus] = useState<DashboardMarketStatus[]>([])
  const [refreshedAt, setRefreshedAt] = useState<Date | null>(null)
  // 分享卡开关:成绩单(基准)/ 组合体检 / 每日 digest
  const [shareBench, setShareBench] = useState(false)
  const [shareDiag, setShareDiag] = useState(false)
  const [shareDigest, setShareDigest] = useState(false)
  const [showOnboarding, setShowOnboarding] = useState(false)
  const [modal, setModal] = useState<{ open: boolean; symbol: string; market: string; name: string; hasPosition: boolean }>({
    open: false,
    symbol: '',
    market: 'CN',
    name: '',
    hasPosition: false,
  })

  // 基准和归因分别回填，某个慢请求不挡住另一个结果。
  const loadBench = useCallback(() => {
    const id = ++benchLoadId.current
    setBenchState('loading')
    portfolioApi.benchmark({ days: 60 }).then((value) => {
      if (id !== benchLoadId.current) return
      setBench(value)
      setBenchState(!value?.empty && (value?.curve?.length ?? 0) >= 2 ? 'ready' : 'empty')
    }).catch(() => {
      if (id === benchLoadId.current) setBenchState('error')
    })
    portfolioApi.attribution(60).then((value) => {
      if (id === benchLoadId.current) setAttribution(value.items || [])
    }).catch(() => {})
  }, [])

  const load = useCallback(async () => {
    const id = ++loadId.current
    const current = () => id === loadId.current
    setLoading(true)
    setHoldingsLoading(true)
    // 每项成功后立即显示；刷新/离开页面后丢弃旧请求结果。
    const publish = <T,>(request: Promise<T>, apply: (value: T) => void) =>
      request.then((value) => { if (current()) apply(value) }).catch(() => {})

    void publish(dashboardApi.indices(), setIndices)
    void publish(dashboardApi.commodities(), setCommodities)
    void publish(dashboardApi.watchlist(), (value) => setHasWatchlist(value.length > 0))
    void dashboardApi.fearGreed()
      .then((value) => {
        if (!current()) return
        setFearGreed(value)
        setFearGreedError(false)
      })
      .catch(() => { if (current()) setFearGreedError(true) })
    void dashboardApi.defensiveTop()
      .then((value) => {
        if (!current()) return
        setDefensiveTop(value)
        setDefensiveTopError(false)
      })
      .catch(() => { if (current()) setDefensiveTopError(true) })
    void discoveryApi.marketMap({ market: 'CN', limit: 400 })
      .then((value) => {
        if (!current()) return
        setMarketMap(value)
        setMarketMapError(false)
      })
      .catch(() => { if (current()) setMarketMapError(true) })
    loadBench()

    // DB 简报无需等待行情；先展示返回的报告，再择新回填。
    let latestBrief: DashboardBrief | null = null
    void Promise.allSettled((['premarket', 'eod'] as const).map((type) =>
      publish(dashboardApi.brief(type), (value) => {
        if (!value.empty && (!latestBrief || (value.updated_at || '') > (latestBrief.updated_at || ''))) {
          latestBrief = value
          setBrief(value)
        }
      }),
    )).then(() => { if (current() && !latestBrief) setBrief(null) })

    await Promise.allSettled([
      publish(dashboardApi.intradaySnapshot(), (value) => setMonitorSnapshot(value.stocks || [])),
      publish(portfolioApi.diagnostics(), setDiag).finally(() => { if (current()) setHoldingsLoading(false) }),
      publish(homeApi.alertHitsToday(), setAlertHits),
      publish(homeApi.todos(), (value) => setTodos(value.todos || [])),
      publish(dashboardApi.portfolioSummary(), setPortfolioSummary),
      publish(dashboardApi.marketStatus(), setMarketStatus),
    ])
    if (current()) {
      setLoading(false)
      setRefreshedAt(new Date())
    }
  }, [loadBench])

  useEffect(() => {
    load()
    if (!localStorage.getItem('panwatch_onboarding_completed')) setShowOnboarding(true)
    return () => {
      loadId.current += 1
      benchLoadId.current += 1
    }
  }, [load])

  // 定时刷新开关：开启时立即刷新一次，之后每 30 秒自动重新加载
  const loadingRef = useRef(false)
  loadingRef.current = loading
  useEffect(() => {
    if (!autoRefresh) return
    const trigger = () => {
      if (!loadingRef.current) void load()
    }
    trigger()
    const timer = setInterval(trigger, 30_000)
    return () => clearInterval(timer)
  }, [autoRefresh, load])

  const handleOnboardingComplete = () => {
    localStorage.setItem('panwatch_onboarding_completed', 'true')
    setShowOnboarding(false)
  }

  const openStock = (symbol: string, market: string, name = '', hasPosition = false) =>
    setModal({ open: true, symbol, market: market || 'CN', name, hasPosition })

  const runAiReview = async () => {
    setAiReviewLoading(true)
    try {
      setAiReview(await portfolioApi.aiReview())
    } catch (e) {
      setAiReview({ content: dashboardT('dashboardRuntime.aiReviewFailed', { message: e instanceof Error ? e.message : '' }) })
    } finally {
      setAiReviewLoading(false)
    }
  }

  // 今日要紧事:持仓异动 + 触发的盯盘信号(有 AI 建议/告警优先)
  const urgent = useMemo(() => {
    const items = (monitorSnapshot || []).filter((s) => s.has_position || s.alert_type)
    const weight = (s: DashboardMonitorStock) =>
      (s.has_position ? 500 : 0) + Math.abs(s.change_pct || 0)
    return items.sort((a, b) => weight(b) - weight(a)).slice(0, 8)
  }, [monitorSnapshot])

  const localizedDiagnosticAlerts = useMemo(() => {
    if (!diag) return []
    if (!diag.alert_details?.length) return diag.alerts || []
    return diag.alert_details.map((alert) => {
      const market = alert.market
        ? dashboardT(`dashboard.markets.${alert.market}`, { defaultValue: alert.market })
        : ''
      return dashboardT(`dashboard.diagnosticAlerts.${alert.code}`, {
        ...alert,
        market,
        defaultValue: alert.code,
      })
    })
  }, [diag, t])

  const marketLabel = (market: string): string =>
    dashboardT(`dashboard.markets.${market}`, { defaultValue: market })

  const indexLabel = (symbol: string, fallback: string): string => {
    const key = INDEX_TRANSLATION_KEYS[symbol]
    return key ? dashboardT(`dashboard.indices.${key}`) : fallback
  }

  const benchmarkLabel = bench?.benchmark_code
    ? indexLabel(bench.benchmark_code, bench.benchmark_label || dashboardT('dashboard.defaultBenchmark'))
    : (bench?.benchmark_label || dashboardT('dashboard.defaultBenchmark'))

  const todoLabel = (todo: PortfolioTodo): string => {
    if (todo.type === 'no_alert') {
      return dashboardT('dashboardRuntime.todos.noAlert', { name: todo.name || todo.symbol || '' })
    }
    if (todo.type === 'alert_expiring') {
      return dashboardT('dashboardRuntime.todos.alertExpiring', {
        name: todo.name || dashboardT('dashboardRuntime.todos.defaultAlert'),
      })
    }
    return todo.message
  }

  const briefLabel = brief?.type
    ? dashboardT(`dashboardRuntime.briefTypes.${brief.type}`, { defaultValue: brief.agent_label })
    : brief?.agent_label

  // 今日必读候选(多源)→ 交 AI 策展(失败兜底原序)
  const candidates = useMemo<CurateCandidate[]>(() => {
    const out: CurateCandidate[] = []
    for (const h of alertHits) {
      out.push({ type: 'alert', symbol: h.symbol, name: h.name || h.symbol, market: h.market, signal: `${dashboardT('dashboard.alertHit')} ${h.rule_name}` })
    }
    for (const s of urgent) {
      out.push({
        type: s.has_position ? 'holding' : 'watch',
        symbol: s.symbol,
        name: s.name,
        market: s.market,
        change_pct: s.change_pct,
        signal: (s.alert_type ? dashboardT(`dashboard.alerts.${s.alert_type}`, { defaultValue: s.alert_type }) : ''),
      })
    }
    for (const a of localizedDiagnosticAlerts) out.push({ type: 'risk', name: dashboardT('dashboard.health'), market: '', signal: a })
    return out
  }, [alertHits, urgent, localizedDiagnosticAlerts])

  const candKey = useMemo(
    () => JSON.stringify(candidates),
    [candidates],
  )

  useEffect(() => {
    // 渐进回填期间先用原序，候选源全部就绪后只策展一次。
    if (loading || curated.key === candKey) return
    if (candidates.length === 0) {
      setCurated({ key: candKey, items: [] })
      return
    }
    let alive = true
    dashboardApi
      .curate(candidates)
      .then((r) => alive && setCurated({ key: candKey, items: r.items || [] }))
      .catch(() => alive && setCurated({ key: candKey, items: [] }))
    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [candKey, loading])

  const feed = useMemo(() => {
    const rows = curated.key === candKey && curated.items.length
      ? curated.items.map((ci) => (candidates[ci.index] ? { ...candidates[ci.index], why: ci.why } : null))
      : candidates.map((c) => ({ ...c, why: c.signal }))
    return rows.filter((x): x is CurateCandidate & { why: string } => !!x)
  }, [curated, candidates, candKey])

  const today = useMemo(() => {
    const d = new Date()
    const mm = String(d.getMonth() + 1).padStart(2, '0')
    const dd = String(d.getDate()).padStart(2, '0')
    return `${d.getFullYear()}-${mm}-${dd}`
  }, [])
  const hasHoldings = (diag?.position_count ?? 0) > 0
  const holdingNames = useMemo(
    () => Array.from(new Set(
      (portfolioSummary?.accounts || [])
        .flatMap(a => a.positions)
        .map(p => p.name)
        .filter(Boolean),
    )),
    [portfolioSummary],
  )
  const benchReady = bench && !bench.empty && bench.excess_return != null
  const portfolioPnlPct =
    diag && diag.total_market_value - diag.total_unrealized_pnl > 0
      ? (diag.total_unrealized_pnl / (diag.total_market_value - diag.total_unrealized_pnl)) * 100
      : null

  // 今日盈亏(组合速览条 hero):来自 portfolioSummary.total.total_daily_pnl(与 Stocks 页同源字段)
  const dailyPnl = portfolioSummary?.total?.total_daily_pnl ?? null
  const dailyPnlPct = useMemo(() => {
    if (!portfolioSummary || dailyPnl == null) return null
    const basis = portfolioSummary.total.total_market_value - dailyPnl
    return basis > 0 ? (dailyPnl / basis) * 100 : null
  }, [portfolioSummary, dailyPnl])
  const positionRatioPct = useMemo(() => {
    if (!portfolioSummary) return null
    const { total_market_value, total_assets } = portfolioSummary.total
    return total_assets > 0 ? (total_market_value / total_assets) * 100 : null
  }, [portfolioSummary])
  const benchPortfolioSeries = useMemo(() => (bench?.curve || []).map((p) => p.portfolio), [bench])

  // 市场分布 stacked 条的分段(占比降序,过滤掉 0 占比)
  const marketSegs = useMemo(() => {
    if (!diag || diag.total_market_value <= 0) return []
    return Object.entries(diag.by_market)
      .map(([market, value]) => ({ market, pct: (value / diag.total_market_value) * 100 }))
      .filter((s) => s.pct > 0.05)
      .sort((a, b) => b.pct - a.pct)
  }, [diag])

  // 领涨/拖累双向条的归一基准(取全量 attribution 里最大贡献绝对值,双向对称)
  const attributionMaxAbs = useMemo(() => {
    if (attribution.length === 0) return 0
    return Math.max(...attribution.map((a) => Math.abs(a.contribution_pct)), 0.01)
  }, [attribution])

  const briefSummary = useMemo(() => {
    if (!brief?.content) return ''
    const stripped = stripMarkdown(brief.content)
    return stripped.length > 120 ? `${stripped.slice(0, 120)}…` : stripped
  }, [brief])

  return (
    <div className="page-container pb-10">
      {/* 顶部:标题 + 刷新 + 日期/市场状态 pills */}
      <div className="mb-3 flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
        <div className="flex items-center gap-2">
          <h1 className="text-[20px] font-bold tracking-tight text-foreground md:text-[22px]">{dashboardT('dashboard.title')}</h1>
          <label className="ml-1 inline-flex cursor-pointer select-none items-center gap-1.5" title={dashboardT('dashboard.autoRefresh')}>
            <Switch checked={autoRefresh} onCheckedChange={setAutoRefresh} />
            <span className="text-[11px] text-muted-foreground">{dashboardT('dashboard.autoRefresh')}</span>
          </label>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <button
            type="button"
            onClick={() => navigate('/settings#sec-home-sections')}
            className="inline-flex items-center gap-1 text-muted-foreground transition-colors hover:text-primary"
            title={dashboardT('dashboard.configureSections')}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            {dashboardT('dashboard.configureSections')}
          </button>
          {refreshedAt && <span className="text-muted-foreground">{formatHeaderTime(refreshedAt, dashboardT)}</span>}
          {marketStatus.map((m) => (
            <span key={m.code} className="inline-flex items-center gap-1.5 rounded-full bg-accent/40 px-2 py-0.5">
              <span className={`h-1.5 w-1.5 rounded-full ${m.is_trading ? 'bg-amber-500' : 'bg-muted-foreground/40'}`} />
              <span className="text-muted-foreground">{marketLabel(m.code)}</span>
            </span>
          ))}
        </div>
      </div>

      {/* 组合速览条:今日盈亏 hero + 累计浮盈 + 60日超额 + 仓位% + mini 净值走势 */}
      {showsSection('portfolio') && (
      <div className="card mb-3 p-4">
        {!hasHoldings ? (
          <div className="py-4 text-center text-[12px] text-muted-foreground">
            {holdingsLoading ? dashboardT('dashboard.loading') : dashboardT('dashboard.noHoldings')}
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
            <div>
              <div className="text-[11px] text-muted-foreground">{dashboardT('dashboard.todayPnl')}</div>
              <div className={`font-mono text-[22px] font-bold leading-tight ${moveColor(dailyPnl)}`}>{fmtMoney(dailyPnl)}</div>
              {dailyPnlPct != null && <div className={`font-mono text-[11px] ${moveColor(dailyPnlPct)}`}>{pct(dailyPnlPct)}</div>}
            </div>
            <div className="hidden h-9 w-px bg-border/60 sm:block" />
            <div>
              <div className="text-[11px] text-muted-foreground">{dashboardT('dashboard.unrealized')}</div>
              <div className={`font-mono text-[14px] ${moveColor(diag!.total_unrealized_pnl)}`}>
                {fmtMoney(diag!.total_unrealized_pnl)} <span className="text-[11px]">{pct(portfolioPnlPct)}</span>
              </div>
            </div>
            <div>
              <div className="text-[11px] text-muted-foreground">{dashboardT('dashboard.excess60')}</div>
              <div className={`font-mono text-[14px] ${benchReady ? moveColor(bench!.excess_return) : 'text-muted-foreground'}`}>
                {benchReady ? pct(bench!.excess_return) : '--'}
              </div>
            </div>
            <div>
              <div className="text-[11px] text-muted-foreground">{dashboardT('dashboard.position')}</div>
              <div className="font-mono text-[14px]">{positionRatioPct != null ? `${positionRatioPct.toFixed(0)}%` : '--'}</div>
            </div>
            <div className="ml-auto flex items-center gap-3">
              <div className="w-24">
                <Sparkline data={benchPortfolioSeries} height={32} className="text-primary" />
              </div>
              <button
                type="button"
                onClick={() => navigate('/portfolio')}
                className="shrink-0 text-[11px] text-muted-foreground hover:text-primary"
              >
                {dashboardT('dashboard.portfolioPage')}
              </button>
            </div>
          </div>
        )}
      </div>
      )}

      {/* 指数走势 pills */}
      {showsSection('indices') && (
      <div className="mb-3 grid grid-cols-2 gap-1.5 md:grid-cols-4 lg:grid-cols-7">
        {indices.map((ix) => (
          <div key={`${ix.market}:${ix.symbol}`} className="card-subtle relative p-1.5 md:p-2">
            <div className="flex items-start justify-between gap-1">
              <div className="min-w-0">
                <div className="truncate text-[10px] md:text-[11px] text-muted-foreground">{indexLabel(ix.symbol, ix.name)}</div>
                <div className="font-mono text-[13px] md:text-[14px] leading-tight text-foreground">
                  {ix.current_price != null ? ix.current_price.toFixed(2) : '--'}
                </div>
              </div>
              <span className={`shrink-0 rounded px-1 py-0.5 font-mono text-[9px] md:text-[10px] ${pctChipCls(ix.change_pct)}`}>
                {ix.change_pct != null ? pct(ix.change_pct) : '--'}
              </span>
            </div>
            {ix.spark && ix.spark.length >= 2 && (
              <div className="mt-1">
                <Sparkline data={ix.spark} height={20} className={moveColor(ix.change_pct)} />
              </div>
            )}
          </div>
        ))}
      </div>
      )}

      {/* 大宗商品 / 宏观行情 */}
      {showsSection('commodities') && (
      <div className="mb-3 grid grid-cols-2 gap-1.5 md:grid-cols-4 lg:grid-cols-7">
        {commodities.map((cm) => (
          <div key={cm.symbol} className="card-subtle relative p-1.5 md:p-2">
            <div className="flex items-start justify-between gap-1">
              <div className="min-w-0">
                <div className="truncate text-[10px] md:text-[11px] text-muted-foreground">{cm.name}</div>
                <div className="font-mono text-[13px] md:text-[14px] leading-tight text-foreground">
                  {cm.current_price != null ? formatCommodityPrice(cm) : '--'}
                </div>
              </div>
              <span className={`shrink-0 rounded px-1 py-0.5 font-mono text-[9px] md:text-[10px] ${pctChipCls(cm.change_pct)}`}>
                {cm.change_pct != null ? pct(cm.change_pct) : '--'}
              </span>
            </div>
          </div>
        ))}
      </div>
      )}

      {/* A股恐贪指数：百分位 0–100 情绪温度，紧贴云图上方作为情绪背景 */}
      {showsSection('fearGreed') && (
        <FearGreedCard data={fearGreed} error={fearGreedError} titleKey="dashboard.fearGreed.title" />
      )}

      {/* 高股息防御三巨头做头观察 */}
      {showsSection('defensiveTop') && (
        <DefensiveTopCard
          data={defensiveTop}
          error={defensiveTopError}
          onSelect={(symbol, name) => openStock(symbol, 'CN', name)}
        />
      )}

      {/* 大盘云图:面积=总市值，颜色=涨跌幅，按东财二级行业分组 */}
      {showsSection('marketMap') && (
        <MarketCloudMap
          data={marketMap}
          loading={loading}
          error={marketMapError}
          onSelectStock={(symbol, market, name) => openStock(symbol, market, name)}
        />
      )}

      {/* 持仓公告 + 事件日历 */}
      {hasHoldings && (showsSection('announcements') || showsSection('calendar')) && (
        <div className={`mb-3 grid grid-cols-1 gap-3 ${showsSection('announcements') && showsSection('calendar') ? 'lg:grid-cols-2' : ''}`}>
          {showsSection('announcements') && <HoldingAnnouncementsCard names={holdingNames} ready={portfolioSummary !== null} />}
          {showsSection('calendar') && <PortfolioCalendarCard />}
        </div>
      )}

      {/* 主体:要紧事(7) | 体检(5);简报(整行) */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
        {/* 今日要紧事(主角) */}
        {showsSection('important') && (
        <div className={`card p-4 ${showsSection('health') ? 'lg:col-span-7' : 'lg:col-span-12'}`}>
          <div className="mb-2 flex items-center gap-2">
            <Activity className="h-4 w-4 text-primary" />
            <h2 className="text-sm font-semibold">{dashboardT('dashboard.important')}</h2>
            <span className="text-[11px] text-muted-foreground">{dashboardT('dashboard.importantHint')}</span>
            {feed.length > 0 && (
              <button
                type="button"
                onClick={() => setShareDigest(true)}
                className="ml-auto inline-flex items-center gap-1 text-[11px] text-muted-foreground transition-colors hover:text-primary"
                title={dashboardT('dashboard.shareImage')}
              >
                <Share2 className="h-3.5 w-3.5" />
                {dashboardT('dashboard.shareImage')}
              </button>
            )}
          </div>
          {loading && candidates.length === 0 && todos.length === 0 ? (
            <div className="py-6 text-center text-[12px] text-muted-foreground">{dashboardT('dashboard.loading')}</div>
          ) : candidates.length === 0 ? (
            todos.length > 0 ? (
              <div className="space-y-1.5 py-1">
                <div className="text-[11px] text-muted-foreground">{dashboardT('dashboard.noEventsTodo')}</div>
                {todos.map((t, i) => (
                  <div
                    key={i}
                    className={`flex items-center gap-2 py-1 text-[12px] ${t.symbol ? 'cursor-pointer hover:bg-accent/30' : ''}`}
                    onClick={() => t.symbol && openStock(t.symbol, t.market || 'CN', '')}
                  >
                    <span className="shrink-0 rounded bg-amber-500/15 px-1 text-[9px] text-amber-600">
                      {t.type === 'no_alert' ? dashboardT('dashboard.addAlert') : dashboardT('dashboard.expiring')}
                    </span>
                    <span className="truncate">{todoLabel(t)}</span>
                  </div>
                ))}
              </div>
            ) : (
              <div className="py-6 text-center text-[12px] text-muted-foreground">{dashboardT('dashboard.noSignal')}</div>
            )
          ) : (
            <div className="divide-y divide-border/40">
              {feed.map((it, i) => {
                const badgeLabels: Record<string, string> = { alert: dashboardT('dashboard.feed.alert'), holding: dashboardT('dashboard.feed.holding'), watch: dashboardT('dashboard.feed.watch'), risk: dashboardT('dashboard.feed.risk') }
                const badgeClasses: Record<string, string> = { alert: 'bg-rose-500/15 text-rose-500', holding: 'bg-emerald-500/15 text-emerald-500', watch: 'bg-accent text-muted-foreground', risk: 'bg-amber-500/15 text-amber-600' }
                const badge = { label: badgeLabels[it.type] || it.type, cls: badgeClasses[it.type] || 'bg-accent text-muted-foreground' }
                return (
                  <div
                    key={i}
                    className={`flex items-center gap-3 py-2 ${it.symbol ? 'cursor-pointer hover:bg-accent/30' : ''}`}
                    onClick={() => it.symbol && openStock(it.symbol, it.market || 'CN', it.name || '')}
                  >
                    <span className={`shrink-0 rounded px-1 text-[9px] ${badge.cls}`}>{badge.label}</span>
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-[13px] font-medium">{it.name || it.symbol}</div>
                      {it.why && <div className="truncate text-[11px] text-muted-foreground">{it.why}</div>}
                    </div>
                    <span className={`shrink-0 rounded px-1.5 py-0.5 font-mono text-[11px] ${pctChipCls(it.change_pct)}`}>
                      {it.change_pct != null ? pct(it.change_pct) : '--'}
                    </span>
                  </div>
                )
              })}
            </div>
          )}
        </div>
        )}

        {/* 组合体检(并入首页) */}
        {showsSection('health') && (
        <div className={`card p-4 ${showsSection('important') ? 'lg:col-span-5' : 'lg:col-span-12'}`}>
          <div className="mb-2 flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-primary" />
            <h2 className="text-sm font-semibold">{dashboardT('dashboard.health')}</h2>
            {benchReady && (
              <button
                type="button"
                onClick={() => setShareBench(true)}
                className="ml-auto inline-flex items-center gap-1 text-[11px] text-muted-foreground transition-colors hover:text-primary"
                title={dashboardT('dashboard.scorecard')}
              >
                <Share2 className="h-3.5 w-3.5" />
                {dashboardT('dashboard.scorecard')}
              </button>
            )}
            {hasHoldings && (
              <button
                type="button"
                onClick={() => setShareDiag(true)}
                className={`${benchReady ? '' : 'ml-auto'} inline-flex items-center gap-1 text-[11px] text-muted-foreground transition-colors hover:text-primary`}
                title={dashboardT('dashboard.healthImage')}
              >
                <Share2 className="h-3.5 w-3.5" />
                {dashboardT('dashboard.healthImage')}
              </button>
            )}
          </div>
          {!hasHoldings ? (
            <div className="py-6 text-center text-[12px] text-muted-foreground">
              {holdingsLoading ? dashboardT('dashboard.loading') : dashboardT('dashboard.noHoldingsHealth')}
            </div>
          ) : (
            <div className="space-y-3 text-[12px]">
              {/* 图例行:色块 + 我的组合/基准收益 + 超额 chip */}
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <div className="flex items-center gap-3">
                  <span className="flex items-center gap-1.5">
                    <span className="h-[3px] w-3.5 rounded-full bg-primary" />
                    <span className="text-muted-foreground">{dashboardT('dashboard.myPortfolio')} {benchReady ? pct(bench!.portfolio_return) : ''}</span>
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="h-0 w-3.5 border-t-[1.5px] border-dashed border-muted-foreground/70" />
                    <span className="text-muted-foreground">
                      {benchmarkLabel} {benchReady ? pct(bench!.benchmark_return) : ''}
                    </span>
                  </span>
                </div>
                {benchReady && (
                  <span className={`rounded px-1.5 py-0.5 font-mono ${pctChipCls(bench!.excess_return)}`}>
                    {dashboardT('dashboard.excess')} {pct(bench!.excess_return)}
                  </span>
                )}
              </div>

              {/* 净值 vs 基准双线图:loading/ready/empty/error 四态,不再永远"计算中" */}
              {benchState === 'ready' && bench?.curve && bench.curve.length >= 2 ? (
                <BenchChart curve={bench.curve} />
              ) : (
                <div className="flex h-[150px] flex-col items-center justify-center gap-2 rounded-lg bg-accent/10 text-[11px] text-muted-foreground">
                  {benchState === 'loading' && <span>{dashboardT('dashboard.benchmarkCalculating')}</span>}
                  {benchState === 'empty' && <span>{bench?.reason || dashboardT('dashboard.benchmarkInsufficient')}</span>}
                  {benchState === 'error' && (
                    <>
                      <span>{dashboardT('dashboard.benchmarkFailed')}</span>
                      <button
                        type="button"
                        onClick={loadBench}
                        className="rounded border border-border/60 px-2.5 py-1 text-[11px] text-primary hover:bg-accent/30"
                      >
                        {dashboardT('dashboard.retry')}
                      </button>
                    </>
                  )}
                </div>
              )}

              <div className="flex justify-between">
                <span className="text-muted-foreground">{dashboardT('dashboard.holdings', { count: diag!.position_count })}</span>
                <span className={`font-mono ${diag!.max_weight >= 0.4 ? 'text-amber-600' : ''}`}>
                  {(diag!.max_weight * 100).toFixed(0)}%
                </span>
              </div>

              {/* 市场分布:stacked 单条 */}
              {marketSegs.length > 0 && (
                <div>
                  <div className="flex h-2 overflow-hidden rounded-full bg-accent/30">
                    {marketSegs.map((seg, i) => (
                      <div
                        key={seg.market}
                        className={`h-full ${MARKET_BAR_CLS[seg.market] || 'bg-muted-foreground/50'}`}
                        style={{ width: `${seg.pct}%`, marginRight: i < marketSegs.length - 1 ? 2 : 0 }}
                      />
                    ))}
                  </div>
                  <div className="mt-1 text-[10.5px] text-muted-foreground">
                    {marketSegs.map((seg) => `${seg.market} ${seg.pct.toFixed(0)}%`).join(' · ')}
                  </div>
                </div>
              )}

              {/* 领涨/拖累:双向条 */}
              {attribution.length > 1 &&
                [
                  { label: dashboardT('dashboard.leader'), item: attribution[0] },
                  { label: dashboardT('dashboard.laggard'), item: attribution[attribution.length - 1] },
                ].map(({ label, item }) => {
                  const w = Math.min(50, (Math.abs(item.contribution_pct) / attributionMaxAbs) * 50)
                  const positive = item.contribution_pct >= 0
                  return (
                    <div key={label} className="flex items-center gap-2">
                      <span className="w-8 shrink-0 text-[10px] text-muted-foreground">{label}</span>
                      <div className="relative h-1.5 flex-1 rounded-full bg-accent/30">
                        <div className="absolute inset-y-0 left-1/2 w-px bg-border" />
                        <div
                          className={`absolute inset-y-0 rounded-full ${positive ? 'bg-market-up' : 'bg-market-down'}`}
                          style={
                            positive
                              ? { left: '50%', width: `${w}%` }
                              : { right: '50%', width: `${w}%` }
                          }
                        />
                      </div>
                      <span className="w-28 shrink-0 truncate text-right text-[11px]">
                        {item.name} <span className={`font-mono ${moveColor(item.contribution_pct)}`}>{pct(item.contribution_pct)}</span>
                      </span>
                    </div>
                  )
                })}

              {attribution.length > 2 && (
                <div>
                  <button
                    type="button"
                    onClick={() => setShowAllContrib(v => !v)}
                    aria-expanded={showAllContrib}
                    className="flex w-full items-center justify-center gap-1 rounded py-0.5 text-[11px] text-muted-foreground transition-colors hover:text-primary"
                  >
                    {showAllContrib
                      ? dashboardT('dashboard.collapse')
                      : dashboardT('dashboard.contributions', { count: attribution.length })}
                    <ChevronDown className={`h-3 w-3 transition-transform ${showAllContrib ? 'rotate-180' : ''}`} />
                  </button>
                  {showAllContrib && (
                    <div className="mt-1 space-y-1">
                      <div className="flex items-center gap-2 px-1 text-[10px] text-muted-foreground">
                        <span className="min-w-0 flex-1">{dashboardT('dashboard.holdingsColumn')}</span>
                        <span className="w-11 shrink-0 text-right">{dashboardT('dashboard.weight')}</span>
                        <span className="w-14 shrink-0 text-right">{dashboardT('dashboard.periodReturn')}</span>
                        <span className="w-14 shrink-0 text-right">{dashboardT('dashboard.contribution')}</span>
                      </div>
                      <div className="scrollbar max-h-[220px] space-y-0.5 overflow-y-auto pr-1">
                        {attribution.map(item => (
                          <div
                            key={`${item.market}:${item.symbol}`}
                            className="flex items-center gap-2 rounded px-1 py-0.5 text-[11px] hover:bg-accent/30"
                          >
                            <span className="min-w-0 flex-1 truncate text-foreground">{item.name}</span>
                            <span className="w-11 shrink-0 text-right font-mono text-muted-foreground">{item.weight_pct.toFixed(1)}%</span>
                            <span className={`w-14 shrink-0 text-right font-mono ${moveColor(item.return_pct)}`}>{pct(item.return_pct)}</span>
                            <span className={`w-14 shrink-0 text-right font-mono ${moveColor(item.contribution_pct)}`}>{pct(item.contribution_pct)}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {localizedDiagnosticAlerts.length > 0 ? (
                <div className="space-y-1 pt-1">
                  {localizedDiagnosticAlerts.map((a, i) => (
                    <div key={i} className="flex items-start gap-1 text-[11px] text-amber-600">
                      <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
                      <span>{a}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="pt-1 text-[11px] text-emerald-500">{dashboardT('dashboard.noRisk')}</div>
              )}
              <button
                type="button"
                onClick={runAiReview}
                disabled={aiReviewLoading}
                className="mt-1 w-full rounded border border-border/60 py-1 text-[11px] text-primary hover:bg-accent/30 disabled:opacity-60"
              >
                {aiReviewLoading ? dashboardT('dashboard.aiChecking') : dashboardT('dashboard.aiReport')}
              </button>
              {aiReview?.content && (
                <div className="prose prose-sm dark:prose-invert mt-1 max-w-none break-words text-[12px] [&_p]:my-1 [&_ul]:my-1">
                  <ReactMarkdown>{aiReview.content}</ReactMarkdown>
                </div>
              )}
            </div>
          )}
        </div>
        )}

        {/* 盘前/盘后简报 */}
        {showsSection('brief') && brief && (brief.title || brief.content) && (
          <div className="card p-4 lg:col-span-12">
            <div className="mb-1 flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                <Newspaper className="h-4 w-4 text-primary" />
                {briefLabel}
              </h2>
              <div className="flex shrink-0 items-center gap-2">
                <span className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                  AI{brief.date ? ` · ${brief.date}` : ''}
                </span>
                {brief.content && (
                  <button
                    type="button"
                    className="text-[11px] text-muted-foreground hover:text-foreground"
                    onClick={() => setBriefOpen((v) => !v)}
                  >
                    {briefOpen ? dashboardT('dashboard.collapse') : dashboardT('dashboard.expand')}
                  </button>
                )}
              </div>
            </div>
            {brief.title && <div className="text-[14.5px] font-semibold text-foreground">{brief.title}</div>}
            {!briefOpen && briefSummary && <div className="mt-1 text-[12px] text-muted-foreground">{briefSummary}</div>}
            {briefOpen && brief.content && (
              <div className="prose prose-sm dark:prose-invert mt-1 max-w-none break-words text-[12px] [&_p]:my-1 [&_ul]:my-1">
                <ReactMarkdown>{brief.content}</ReactMarkdown>
              </div>
            )}
          </div>
        )}
      </div>

      <Suspense fallback={null}>
        {modal.open && (
          <StockInsightModal
            open={modal.open}
            onOpenChange={(o) => setModal((m) => ({ ...m, open: o }))}
            symbol={modal.symbol}
            market={modal.market}
            stockName={modal.name}
            hasPosition={modal.hasPosition}
          />
        )}

        {/* 分享卡:模拟盘成绩单(vs 基准) */}
        {shareBench && bench && (
          <BenchmarkShareCard open={shareBench} onClose={() => setShareBench(false)} bench={bench} />
        )}

        {/* 分享卡:组合体检(脱敏,无金额) */}
        {shareDiag && diag && (
          <DiagnosticsShareCard
            open={shareDiag}
            onClose={() => setShareDiag(false)}
            diag={diag}
            excessReturn={benchReady ? bench!.excess_return : null}
            benchmarkLabel={benchmarkLabel}
          />
        )}

        {/* 分享卡:今日盯盘 digest */}
        {shareDigest && (
          <DigestShareCard
            open={shareDigest}
            onClose={() => setShareDigest(false)}
            date={today}
            items={feed.map((it) => ({
              type: it.type,
              name: it.name,
              symbol: it.symbol,
              why: it.why,
              change_pct: it.change_pct ?? null,
            }))}
          />
        )}
      </Suspense>

      <Onboarding open={showOnboarding} onComplete={handleOnboardingComplete} hasStocks={hasWatchlist} />
    </div>
  )
}
