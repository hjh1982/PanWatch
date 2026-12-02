import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { AlertTriangle, ChevronDown, ShieldAlert, Share2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import {
  portfolioApi,
  type AttributionItem,
  type PortfolioAiReview,
  type PortfolioBenchmark,
  type PortfolioDiagnostics,
} from '@panwatch/api'
import BenchChart from '@/components/BenchChart'
import { marketSignTextClass } from '@/lib/market-colors'

const BenchmarkShareCard = lazy(() => import('@/components/BenchmarkShareCard'))
const DiagnosticsShareCard = lazy(() => import('@/components/DiagnosticsShareCard'))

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

/** 组合体检：净值 vs 基准、集中度/分布风险、领涨拖累、AI 体检与分享图。 */
export default function PortfolioHealthCard() {
  const { t } = useTranslation('configuration')
  const dashboardT = t as unknown as (key: string, options?: Record<string, unknown>) => string
  const [diag, setDiag] = useState<PortfolioDiagnostics | null>(null)
  const [diagLoading, setDiagLoading] = useState(true)
  const [bench, setBench] = useState<PortfolioBenchmark | null>(null)
  const [benchState, setBenchState] = useState<'loading' | 'ready' | 'empty' | 'error'>('loading')
  const [attribution, setAttribution] = useState<AttributionItem[]>([])
  const [showAllContrib, setShowAllContrib] = useState(false)
  const [aiReview, setAiReview] = useState<PortfolioAiReview | null>(null)
  const [aiReviewLoading, setAiReviewLoading] = useState(false)
  const [shareBench, setShareBench] = useState(false)
  const [shareDiag, setShareDiag] = useState(false)

  const loadBench = useCallback(() => {
    setBenchState('loading')
    portfolioApi.benchmark({ days: 60 }).then((value) => {
      setBench(value)
      setBenchState(!value?.empty && (value?.curve?.length ?? 0) >= 2 ? 'ready' : 'empty')
    }).catch(() => setBenchState('error'))
    portfolioApi.attribution(60).then((value) => {
      setAttribution(value.items || [])
    }).catch(() => {})
  }, [])

  useEffect(() => {
    let alive = true
    portfolioApi.diagnostics()
      .then((value) => { if (alive) setDiag(value) })
      .catch(() => {})
      .finally(() => { if (alive) setDiagLoading(false) })
    loadBench()
    return () => { alive = false }
  }, [loadBench])

  const hasHoldings = (diag?.position_count ?? 0) > 0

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
  }, [diag, dashboardT])

  const marketSegs = useMemo(() => {
    if (!diag || diag.total_market_value <= 0) return []
    return Object.entries(diag.by_market)
      .map(([market, value]) => ({ market, pct: (value / diag.total_market_value) * 100 }))
      .filter((s) => s.pct > 0.05)
      .sort((a, b) => b.pct - a.pct)
  }, [diag])

  const attributionMaxAbs = useMemo(() => {
    if (attribution.length === 0) return 0
    return Math.max(...attribution.map((a) => Math.abs(a.contribution_pct)), 0.01)
  }, [attribution])

  const benchReady = bench && !bench.empty && bench.excess_return != null
  const benchmarkLabel = bench?.benchmark_code
    ? (INDEX_TRANSLATION_KEYS[bench.benchmark_code]
        ? dashboardT(`dashboard.indices.${INDEX_TRANSLATION_KEYS[bench.benchmark_code]}`)
        : (bench.benchmark_label || dashboardT('dashboard.defaultBenchmark')))
    : (bench?.benchmark_label || dashboardT('dashboard.defaultBenchmark'))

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

  return (
    <>
      <div className="card p-4">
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
            {diagLoading ? dashboardT('dashboard.loading') : dashboardT('dashboard.noHoldingsHealth')}
          </div>
        ) : (
          <div className="scrollbar max-h-[230px] space-y-3 overflow-y-auto pr-1 text-[12px]">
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

      <Suspense fallback={null}>
        {shareBench && bench && (
          <BenchmarkShareCard open={shareBench} onClose={() => setShareBench(false)} bench={bench} />
        )}
        {shareDiag && diag && (
          <DiagnosticsShareCard
            open={shareDiag}
            onClose={() => setShareDiag(false)}
            diag={diag}
            excessReturn={benchReady ? bench!.excess_return : null}
            benchmarkLabel={benchmarkLabel}
          />
        )}
      </Suspense>
    </>
  )
}
