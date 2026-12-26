import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertCircle, ChevronDown, ChevronUp, Loader2, RefreshCw } from 'lucide-react'
import { Badge } from '@panwatch/base-ui/components/ui/badge'
import { Button } from '@panwatch/base-ui/components/ui/button'
import { marketSignTextClass } from '@/lib/market-colors'
import { formatTime } from '@/lib/utils'
import { formatPercent, formatValue } from './format'
import type { BroadAlertRow, BroadLivePayload, LiveFilter } from './types'

interface LiveSectionProps {
  payload: BroadLivePayload | null
  loading: boolean
  error: string | null
  onRetry: () => void
  onJumpPostClose: () => void
}

export function LiveSection({
  payload,
  loading,
  error,
  onRetry,
  onJumpPostClose,
}: LiveSectionProps) {
  const { t } = useTranslation('configuration')
  const [filter, setFilter] = useState<LiveFilter>('all')
  const [activeCode, setActiveCode] = useState<string | null>(null)
  const [activeAlertId, setActiveAlertId] = useState<number | null>(null)
  const [alertsOpen, setAlertsOpen] = useState(false)

  const funds = payload?.funds ?? []
  const alerts = payload?.alerts ?? []
  const coreCount = useMemo(
    () => funds.filter((fund) => fund.is_core).length,
    [funds],
  )
  const anomalyCount =
    payload?.anomaly_count ?? funds.filter((fund) => Boolean(fund.anomaly)).length
  const filteredFunds = useMemo(() => {
    if (filter === 'core') return funds.filter((fund) => fund.is_core)
    if (filter === 'anomaly') return funds.filter((fund) => Boolean(fund.anomaly))
    return funds
  }, [filter, funds])

  const statusLabel = (status: string) => {
    switch (status) {
      case 'trading':
        return t('etfShares.broadEtf.status.trading')
      case 'break':
        return t('etfShares.broadEtf.status.break')
      case 'pre_market':
        return t('etfShares.broadEtf.status.pre_market')
      case 'after_hours':
        return t('etfShares.broadEtf.status.after_hours')
      case 'closed':
        return t('etfShares.broadEtf.status.closed')
      default:
        return t('etfShares.broadEtf.status.unknown')
    }
  }

  const alertKindLabel = (kind: string) => {
    switch (kind) {
      case 'volume':
        return t('etfShares.broadEtf.live.alertTypes.volume')
      case 'premium':
        return t('etfShares.broadEtf.live.alertTypes.premium')
      case 'volume+premium':
        return t('etfShares.broadEtf.live.alertTypes.volumePremium')
      case 'daily_share':
        return t('etfShares.broadEtf.live.alertTypes.dailyShare')
      default:
        return kind
    }
  }

  useEffect(() => {
    if (!activeCode) return
    const timer = window.setTimeout(() => {
      const isDesktop = window.matchMedia('(min-width: 768px)').matches
      const id = isDesktop
        ? `broad-etf-fund-desktop-${activeCode}`
        : `broad-etf-fund-mobile-${activeCode}`
      document
        .getElementById(id)
        ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }, 60)
    return () => window.clearTimeout(timer)
  }, [activeCode, filter])

  const handleAlertClick = (alert: BroadAlertRow) => {
    setActiveAlertId(alert.id)
    if (alert.code === 'POOL' || alert.kind === 'daily_share') {
      onJumpPostClose()
      return
    }
    setFilter('all')
    setActiveCode(alert.code)
  }

  if (!payload && loading) {
    return (
      <section id="broad-etf-live" className="card flex h-[240px] scroll-mt-32 md:scroll-mt-36 items-center justify-center gap-2 text-[13px] text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" />
        {t('etfShares.broadEtf.live.loading')}
      </section>
    )
  }

  if (!payload) {
    return (
      <section id="broad-etf-live" className="card flex h-[240px] scroll-mt-32 md:scroll-mt-36 flex-col items-center justify-center gap-3 px-6 text-center">
        <AlertCircle className="h-5 w-5 text-muted-foreground" />
        <p className="text-[12px] text-muted-foreground">
          {error || t('etfShares.broadEtf.live.empty')}
        </p>
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RefreshCw className="h-3.5 w-3.5" />
          {t('etfShares.broadEtf.live.retry')}
        </Button>
      </section>
    )
  }

  const filters: Array<{ id: LiveFilter; label: string }> = [
    { id: 'all', label: t('etfShares.broadEtf.live.filters.all', { count: funds.length }) },
    { id: 'core', label: t('etfShares.broadEtf.live.filters.core', { count: coreCount }) },
    { id: 'anomaly', label: t('etfShares.broadEtf.live.filters.anomaly', { count: anomalyCount }) },
  ]
  const updated = formatTime(payload.updated_at ?? payload.as_of)

  const statusBadge = (fund: BroadLivePayload['funds'][number]) => {
    if (!fund.anomaly) {
      return (
        <Badge variant="secondary" className="text-[10px] text-muted-foreground">
          {t('etfShares.broadEtf.live.normal')}
        </Badge>
      )
    }
    const parts = fund.anomaly.split('+').map((kind) => {
      if (kind === 'volume') return t('etfShares.broadEtf.live.alertTypes.volume')
      if (kind === 'premium') return t('etfShares.broadEtf.live.alertTypes.premium')
      return kind
    })
    return (
      <Badge
        variant="secondary"
        className="border-amber-500/50 bg-amber-500/15 text-[10px] text-amber-700 dark:text-amber-400"
      >
        {parts.join(' + ')}
      </Badge>
    )
  }

  const renderAlerts = () => (
    <div className="space-y-1.5">
      {alerts.length === 0 ? (
        <p className="text-[11px] text-muted-foreground">
          {t('etfShares.broadEtf.live.alertsEmpty')}
        </p>
      ) : (
        alerts.map((alert) => {
          const active = activeAlertId === alert.id
          return (
            <button
              key={alert.id}
              type="button"
              onClick={() => handleAlertClick(alert)}
              className={`w-full rounded-lg border px-2.5 py-2 text-left text-[11px] transition-colors ${
                active
                  ? 'border-amber-500/60 bg-amber-500/10'
                  : 'border-border/50 hover:bg-accent/40'
              }`}
            >
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-mono text-[10px] text-muted-foreground">
                  {alert.triggered_at.slice(5, 16)}
                </span>
                <Badge variant="secondary" className="text-[10px]">
                  {alertKindLabel(alert.kind)}
                </Badge>
                <span
                  className={`ml-auto shrink-0 ${
                    alert.notified ? 'text-muted-foreground' : 'text-amber-600'
                  }`}
                  title={alert.notify_error || undefined}
                >
                  {alert.notified
                    ? t('etfShares.broadEtf.live.notified')
                    : alert.notify_error
                      ? t('etfShares.broadEtf.live.notifyFailed')
                      : t('etfShares.broadEtf.live.notNotified')}
                </span>
              </div>
              <p className="mt-1 line-clamp-2 text-foreground">{alert.message}</p>
            </button>
          )
        })
      )}
    </div>
  )

  return (
    <section id="broad-etf-live" className="scroll-mt-32 md:scroll-mt-36 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-[14px] font-semibold">
            {t('etfShares.broadEtf.live.title')}
          </h2>
          <Badge variant="secondary" className="text-[10px]">
            {statusLabel(payload.market_status)}
          </Badge>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.broadEtf.live.updatedAt', { time: updated || '--' })}
          </span>
        </div>
        <span className="text-[11px] text-muted-foreground">
          {t('etfShares.broadEtf.live.hint')}
        </span>
      </div>

      {(error || loading) && (
        <div
          role="status"
          className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-accent/40 px-3 py-2 text-[12px] text-muted-foreground"
        >
          {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <span>{error || t('etfShares.broadEtf.live.refreshing')}</span>
          {error && (
            <Button variant="outline" size="sm" className="ml-auto h-7" onClick={onRetry}>
              {t('etfShares.broadEtf.live.retry')}
            </Button>
          )}
        </div>
      )}

      <div className={`grid gap-4 transition-opacity lg:grid-cols-[minmax(0,2fr)_minmax(300px,1fr)] ${loading ? 'opacity-70' : ''}`}>
        <div className="card min-w-0 overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 px-3 py-2.5 md:px-4">
            <div className="flex flex-wrap gap-1.5">
              {filters.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  aria-pressed={filter === item.id}
                  onClick={() => setFilter(item.id)}
                  className={`rounded-md border px-2 py-1 text-[11px] transition-colors ${
                    filter === item.id
                      ? 'border-transparent bg-accent/70 font-medium text-foreground'
                      : 'border-border/60 text-muted-foreground hover:bg-accent/40'
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>
            <span className="text-[10px] text-muted-foreground">
              {t('etfShares.broadEtf.live.poolHint')}
            </span>
          </div>

          {filteredFunds.length === 0 ? (
            <div className="flex h-[160px] items-center justify-center px-4 text-center text-[12px] text-muted-foreground">
              {filter === 'anomaly'
                ? t('etfShares.broadEtf.live.noAnomaly')
                : t('etfShares.broadEtf.live.empty')}
            </div>
          ) : (
            <>
              <div className="hidden overflow-x-auto scrollbar md:block">
                <table className="w-full min-w-[820px] text-[12px]">
                  <thead>
                    <tr className="border-b border-border/60 text-left text-[11px] text-muted-foreground">
                      <th className="px-3 py-2 font-medium">
                        {t('etfShares.broadEtf.live.columns.fund')}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {t('etfShares.broadEtf.live.columns.category')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.live.columns.price')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.live.columns.turnover')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.live.columns.volumeRatio')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.live.columns.premium')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.live.columns.status')}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredFunds.map((fund) => {
                      const anomaly = Boolean(fund.anomaly)
                      const active = activeCode === fund.code
                      return (
                        <tr
                          key={fund.code}
                          id={`broad-etf-fund-desktop-${fund.code}`}
                          className={`border-b border-border/40 last:border-0 ${
                            active
                              ? 'bg-amber-500/15 ring-1 ring-inset ring-amber-500/60'
                              : anomaly
                                ? 'bg-amber-500/[0.06]'
                                : ''
                          }`}
                        >
                          <td className="px-3 py-2">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="font-medium text-foreground">{fund.name}</span>
                              <span className="font-mono text-[10px] text-muted-foreground">
                                {fund.code}
                              </span>
                              {fund.is_core && (
                                <Badge variant="secondary" className="px-1.5 py-0 text-[9px]">
                                  {t('etfShares.broadEtf.live.coreBadge')}
                                </Badge>
                              )}
                            </div>
                          </td>
                          <td className="px-3 py-2 text-muted-foreground">
                            {fund.category_label}
                          </td>
                          <td className="px-3 py-2 text-right font-mono">
                            <span>{formatValue(fund.price, 3)}</span>
                            <span className={`ml-1.5 text-[11px] ${marketSignTextClass(fund.change_pct)}`}>
                              {formatPercent(fund.change_pct)}
                            </span>
                          </td>
                          <td className="px-3 py-2 text-right font-mono">
                            {formatValue(fund.turnover_yi, 1)}
                          </td>
                          <td className="px-3 py-2 text-right font-mono">
                            {formatValue(fund.volume_ratio, 2)}
                          </td>
                          <td className={`px-3 py-2 text-right font-mono ${marketSignTextClass(fund.premium_pct)}`}>
                            {formatPercent(fund.premium_pct)}
                          </td>
                          <td className="px-3 py-2 text-right">{statusBadge(fund)}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>

              <div className="space-y-2 p-3 md:hidden">
                {filteredFunds.map((fund) => {
                  const anomaly = Boolean(fund.anomaly)
                  const active = activeCode === fund.code
                  return (
                    <div
                      key={fund.code}
                      id={`broad-etf-fund-mobile-${fund.code}`}
                      className={`rounded-xl border p-3 ${
                        active
                          ? 'border-amber-500/70 bg-amber-500/15'
                          : anomaly
                            ? 'border-amber-500/60 bg-amber-500/10'
                            : 'border-border/60 bg-card/60'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="truncate text-[12px] font-medium text-foreground">
                              {fund.name}
                            </span>
                            {fund.is_core && (
                              <Badge variant="secondary" className="px-1.5 py-0 text-[9px]">
                                {t('etfShares.broadEtf.live.coreBadge')}
                              </Badge>
                            )}
                          </div>
                          <div className="font-mono text-[10px] text-muted-foreground">
                            {fund.code} · {fund.category_label}
                          </div>
                        </div>
                        {statusBadge(fund)}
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
                          <span className="text-muted-foreground">
                            {t('etfShares.broadEtf.live.columns.turnover')}
                          </span>
                          <span>{formatValue(fund.turnover_yi, 1)}</span>
                        </div>
                        <div className="flex justify-between gap-1">
                          <span className="text-muted-foreground">
                            {t('etfShares.broadEtf.live.columns.volumeRatio')}
                          </span>
                          <span>{formatValue(fund.volume_ratio, 2)}</span>
                        </div>
                        <div className="flex justify-between gap-1">
                          <span className="text-muted-foreground">
                            {t('etfShares.broadEtf.live.columns.premium')}
                          </span>
                          <span className={marketSignTextClass(fund.premium_pct)}>
                            {formatPercent(fund.premium_pct)}
                          </span>
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>
            </>
          )}
        </div>

        <div className="card flex min-w-0 flex-col overflow-hidden">
          <button
            type="button"
            onClick={() => setAlertsOpen((current) => !current)}
            className="flex w-full items-center justify-between gap-2 border-b border-border/60 px-3 py-2.5 text-left lg:cursor-default"
            aria-expanded={alertsOpen}
          >
            <span className="flex items-center gap-2 text-[12px] font-semibold">
              {t('etfShares.broadEtf.live.alertsTitle')}
              <Badge variant="secondary" className="text-[10px]">
                {alerts.length}
              </Badge>
            </span>
            <span className="flex items-center gap-1 text-[10px] text-muted-foreground lg:hidden">
              {alertsOpen
                ? t('etfShares.broadEtf.live.alertsCollapse')
                : t('etfShares.broadEtf.live.alertsExpand')}
              {alertsOpen ? (
                <ChevronUp className="h-3.5 w-3.5" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" />
              )}
            </span>
          </button>
          <div className={`space-y-2 p-3 ${alertsOpen ? 'block' : 'hidden lg:block'}`}>
            <p className="text-[10px] text-muted-foreground">
              {t('etfShares.broadEtf.live.clickAlertHint')}
            </p>
            <div className="max-h-[420px] overflow-y-auto pr-0.5 scrollbar">
              {renderAlerts()}
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
