import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import { ShieldAlert, Newspaper, SlidersHorizontal } from 'lucide-react'
import {
  dashboardApi,
  discoveryApi,
  portfolioApi,
  type DashboardMarketIndex,
  type DashboardCommodity,
  type DashboardDefensiveTop,
  type DashboardMarketStatus,
  type DashboardPortfolioSummary,
  type PortfolioDiagnostics,
  type PortfolioBenchmark,
  type DashboardBrief,
  type MarketMapSnapshot,
} from '@panwatch/api'
import { Switch } from '@panwatch/base-ui/components/ui/switch'
import { useTranslation } from 'react-i18next'
import { Onboarding } from '@panwatch/biz-ui/components/onboarding'
import Sparkline from '@/components/Sparkline'
import EtfIndexRank from '@/components/EtfIndexRank'
import MarketCloudMap from '@/components/MarketCloudMap'
import { formatNumber } from '@/i18n/format'
import { marketSignTextClass } from '@/lib/market-colors'
import type { DashboardSectionId } from '@/lib/dashboard-sections'
import { useDashboardSections } from '@/hooks/use-dashboard-sections'
import { useLocalStorage } from '@/lib/utils'

// 弹窗和图片生成代码只在用户打开时下载，不参与首页首屏加载。
const StockInsightModal = lazy(() => import('@panwatch/biz-ui/components/stock-insight-modal'))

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
  const [marketMap, setMarketMap] = useState<MarketMapSnapshot | null>(null)
  const [marketMapLoading, setMarketMapLoading] = useState(true)
  const [marketMapError, setMarketMapError] = useState(false)
  const [defensiveTop, setDefensiveTop] = useState<DashboardDefensiveTop | null>(null)
  const [defensiveTopError, setDefensiveTopError] = useState(false)
  const [autoRefresh, setAutoRefresh] = useLocalStorage('panwatch_dashboard_autoRefresh', true)
  const { visible: visibleSections } = useDashboardSections()
  const showsSection = useCallback(
    (id: DashboardSectionId) => visibleSections.has(id),
    [visibleSections],
  )
  const [diag, setDiag] = useState<PortfolioDiagnostics | null>(null)
  const [bench, setBench] = useState<PortfolioBenchmark | null>(null)
  const [brief, setBrief] = useState<DashboardBrief | null>(null)
  const [briefOpen, setBriefOpen] = useState(false)
  const [portfolioSummary, setPortfolioSummary] = useState<DashboardPortfolioSummary | null>(null)
  const [marketStatus, setMarketStatus] = useState<DashboardMarketStatus[]>([])
  const [refreshedAt, setRefreshedAt] = useState<Date | null>(null)
  const [showOnboarding, setShowOnboarding] = useState(false)
  const [modal, setModal] = useState<{ open: boolean; symbol: string; market: string; name: string; hasPosition: boolean }>({
    open: false,
    symbol: '',
    market: 'CN',
    name: '',
    hasPosition: false,
  })

  const loadBench = useCallback(() => {
    const id = ++benchLoadId.current
    portfolioApi.benchmark({ days: 60 }).then((value) => {
      if (id === benchLoadId.current) setBench(value)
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
    setMarketMapLoading(true)
    void discoveryApi.marketMap({ market: 'CN', limit: 400 })
      .then((value) => {
        if (!current()) return
        setMarketMap(value)
        setMarketMapError(false)
      })
      .catch(() => { if (current()) setMarketMapError(true) })
      .finally(() => { if (current()) setMarketMapLoading(false) })
    void dashboardApi.defensiveTop()
      .then((value) => {
        if (!current()) return
        setDefensiveTop(value)
        setDefensiveTopError(false)
      })
      .catch(() => { if (current()) setDefensiveTopError(true) })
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
      publish(portfolioApi.diagnostics(), setDiag).finally(() => { if (current()) setHoldingsLoading(false) }),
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

  const marketLabel = (market: string): string =>
    dashboardT(`dashboard.markets.${market}`, { defaultValue: market })

  const indexLabel = (symbol: string, fallback: string): string => {
    const key = INDEX_TRANSLATION_KEYS[symbol]
    return key ? dashboardT(`dashboard.indices.${key}`) : fallback
  }

  const briefLabel = brief?.type
    ? dashboardT(`dashboardRuntime.briefTypes.${brief.type}`, { defaultValue: brief.agent_label })
    : brief?.agent_label

  const hasHoldings = (diag?.position_count ?? 0) > 0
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

      {/* 高股息防御三巨头做头观察 */}
      {showsSection('defensiveTop') && (
        <DefensiveTopCard
          data={defensiveTop}
          error={defensiveTopError}
          onSelect={(symbol, name) => openStock(symbol, 'CN', name)}
        />
      )}

      {/* 大盘云图 + 跟踪指数涨跌榜 */}
      {showsSection('marketMap') && (
        <MarketCloudMap
          data={marketMap}
          loading={marketMapLoading}
          error={marketMapError}
          onSelectStock={(symbol, market, name) => openStock(symbol, market, name)}
          heightClassName="h-[520px] w-full"
        />
      )}
      {showsSection('etfIndexRank') && <EtfIndexRank />}

        {/* 盘前/盘后简报 */}
        {showsSection('brief') && brief && (brief.title || brief.content) && (
          <div className="card mb-3 p-4">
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
      </Suspense>

      <Onboarding open={showOnboarding} onComplete={handleOnboardingComplete} hasStocks={hasWatchlist} />
    </div>
  )
}
