import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { Activity, Share2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import {
  dashboardApi,
  homeApi,
  portfolioApi,
  type AlertHitToday,
  type CurateCandidate,
  type CuratedItem,
  type DashboardMonitorStock,
  type PortfolioDiagnostics,
  type PortfolioTodo,
} from '@panwatch/api'

const StockInsightModal = lazy(() => import('@panwatch/biz-ui/components/stock-insight-modal'))
const DigestShareCard = lazy(() => import('@/components/DigestShareCard'))

function pct(v?: number | null, digits = 2): string {
  if (v == null || !isFinite(v)) return '--'
  return `${v > 0 ? '+' : ''}${v.toFixed(digits)}%`
}
/** 涨跌着色 chip 的背景+文字类；null/平盘使用中性色。 */
function pctChipCls(v?: number | null): string {
  if (v == null) return 'bg-accent text-muted-foreground'
  if (v > 0) return 'bg-market-up/10 text-market-up'
  if (v < 0) return 'bg-market-down/10 text-market-down'
  return 'bg-accent text-muted-foreground'
}

/** 今日要紧事：持仓异动 + 触发的盯盘信号（有 AI 建议/告警优先）。 */
export default function PortfolioImportantCard() {
  const { t } = useTranslation('configuration')
  const dashboardT = t as unknown as (key: string, options?: Record<string, unknown>) => string
  const [ready, setReady] = useState(false)
  const [monitorSnapshot, setMonitorSnapshot] = useState<DashboardMonitorStock[]>([])
  const [alertHits, setAlertHits] = useState<AlertHitToday[]>([])
  const [todos, setTodos] = useState<PortfolioTodo[]>([])
  const [diag, setDiag] = useState<PortfolioDiagnostics | null>(null)
  const [curated, setCurated] = useState<{ key: string; items: CuratedItem[] }>({ key: '', items: [] })
  const [shareDigest, setShareDigest] = useState(false)
  const [modal, setModal] = useState<{ open: boolean; symbol: string; market: string; name: string }>({
    open: false,
    symbol: '',
    market: 'CN',
    name: '',
  })

  useEffect(() => {
    let alive = true
    const apply = <T,>(request: Promise<T>, set: (value: T) => void) =>
      request.then((value) => { if (alive) set(value) }).catch(() => {})
    void Promise.allSettled([
      apply(dashboardApi.intradaySnapshot(), (value) => setMonitorSnapshot(value.stocks || [])),
      apply(homeApi.alertHitsToday(), setAlertHits),
      apply(homeApi.todos(), (value) => setTodos(value.todos || [])),
      apply(portfolioApi.diagnostics(), setDiag),
    ]).then(() => { if (alive) setReady(true) })
    return () => { alive = false }
  }, [])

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
  }, [diag, dashboardT])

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
  }, [alertHits, urgent, localizedDiagnosticAlerts, dashboardT])

  const candKey = useMemo(() => JSON.stringify(candidates), [candidates])

  useEffect(() => {
    // 渐进回填期间先用原序，候选源全部就绪后只策展一次。
    if (!ready || curated.key === candKey) return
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
  }, [candKey, ready])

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

  const openStock = (symbol: string, market = 'CN', name = '') =>
    setModal({ open: true, symbol, market: market || 'CN', name })

  return (
    <>
      <div className="card p-4">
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
        {!ready ? (
          <div className="py-6 text-center text-[12px] text-muted-foreground">{dashboardT('dashboard.loading')}</div>
        ) : candidates.length === 0 ? (
          todos.length > 0 ? (
            <div className="space-y-1.5 py-1">
              <div className="text-[11px] text-muted-foreground">{dashboardT('dashboard.noEventsTodo')}</div>
              {todos.map((todo, i) => (
                <div
                  key={i}
                  className={`flex items-center gap-2 py-1 text-[12px] ${todo.symbol ? 'cursor-pointer hover:bg-accent/30' : ''}`}
                  onClick={() => todo.symbol && openStock(todo.symbol, todo.market || 'CN', '')}
                >
                  <span className="shrink-0 rounded bg-amber-500/15 px-1 text-[9px] text-amber-600">
                    {todo.type === 'no_alert' ? dashboardT('dashboard.addAlert') : dashboardT('dashboard.expiring')}
                  </span>
                  <span className="truncate">{todoLabel(todo)}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="py-6 text-center text-[12px] text-muted-foreground">{dashboardT('dashboard.noSignal')}</div>
          )
        ) : (
          <div className="scrollbar max-h-[200px] divide-y divide-border/40 overflow-y-auto pr-1">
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

      <Suspense fallback={null}>
        {modal.open && (
          <StockInsightModal
            open={modal.open}
            onOpenChange={(o) => setModal((m) => ({ ...m, open: o }))}
            symbol={modal.symbol}
            market={modal.market}
            stockName={modal.name}
            hasPosition={false}
          />
        )}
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
    </>
  )
}
