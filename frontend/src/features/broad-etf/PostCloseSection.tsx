import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertCircle, Loader2, RefreshCw } from 'lucide-react'
import { Badge } from '@panwatch/base-ui/components/ui/badge'
import { Button } from '@panwatch/base-ui/components/ui/button'
import { marketSignTextClass } from '@/lib/market-colors'
import { CATEGORY_COLORS, CATEGORY_NAME_KEYS } from '@/components/IntradayFlowMonitor'
import { formatDelta, formatPercent, formatSignedValue, formatValue } from './format'
import { TrendChart } from './TrendChart'
import type {
  BroadCoverage,
  BroadMetric,
  BroadPostClose,
  BroadScope,
  BroadScopeFund,
  BroadScopeKey,
} from './types'

interface PostCloseSectionProps {
  postClose: BroadPostClose | null
  coverage: BroadCoverage | null
  loading: boolean
  error: string | null
  days: number
  onDaysChange: (days: number) => void
  onRetry: () => void
}

const RANGE_OPTIONS = [30, 60, 90, 120, 250]
const SCALE_COLOR = '#d97706'
const CUMULATIVE_COLOR = '#2563eb'
const DAILY_COLOR = '#f59e0b'
const CATEGORY_FALLBACK = '#64748b'

function categoryColor(category: string): string {
  return CATEGORY_COLORS[category] ?? CATEGORY_FALLBACK
}

export function PostCloseSection({
  postClose,
  coverage,
  loading,
  error,
  days,
  onDaysChange,
  onRetry,
}: PostCloseSectionProps) {
  const { t } = useTranslation('configuration')
  const [scopeKey, setScopeKey] = useState<BroadScopeKey>('all')
  const [category, setCategory] = useState('total')

  const scope: BroadScope | null = postClose?.scopes[scopeKey] ?? null
  const scopeCategories = scope?.categories ?? []

  useEffect(() => {
    if (category === 'total') return
    if (!scopeCategories.some((item) => item.id === category)) {
      setCategory('total')
    }
  }, [category, scopeCategories])

  const categoryName = (id: string, fallback: string) => {
    const key = CATEGORY_NAME_KEYS[id as keyof typeof CATEGORY_NAME_KEYS]
    return key ? t(key) : fallback
  }

  const metricLabel = (metric: BroadMetric) => {
    switch (metric.id) {
      case 'scale_total':
        return t('etfShares.broadEtf.postClose.metrics.scale_total')
      case 'net_buy_daily':
        return t('etfShares.broadEtf.postClose.metrics.net_buy_daily')
      case 'net_buy_5d':
        return t('etfShares.broadEtf.postClose.metrics.net_buy_5d')
      case 'net_buy_20d':
        return t('etfShares.broadEtf.postClose.metrics.net_buy_20d')
      case 'net_buy_window':
        return t('etfShares.broadEtf.postClose.metrics.net_buy_window', {
          count: scope?.dates.length ?? 0,
        })
      default:
        return metric.label ?? metric.id
    }
  }

  const latestNetBuy = (key: BroadScopeKey): number | null => {
    const target = postClose?.scopes[key]
    const metric = target?.metrics.find((item) => item.id === 'net_buy_daily')
    return metric?.latest ?? null
  }

  const allNet = latestNetBuy('all')
  const coreNet = latestNetBuy('core')
  const shareSync = coverage?.share_sync
  const missing = scope?.missing_codes ?? []

  const scaleSeries = useMemo(() => {
    if (!scope) return []
    if (category === 'total') return scope.series.scale_total ?? []
    return scope.series[`scale_${category}`] ?? []
  }, [category, scope])

  const scaleColor = useMemo(() => {
    if (category === 'total') return SCALE_COLOR
    return categoryColor(category)
  }, [category])

  if (!postClose && loading) {
    return (
      <section id="broad-etf-post-close" className="card flex h-[280px] scroll-mt-32 md:scroll-mt-36 items-center justify-center gap-2 text-[13px] text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" />
        {t('etfShares.broadEtf.postClose.loading')}
      </section>
    )
  }

  if (!postClose) {
    return (
      <section id="broad-etf-post-close" className="card flex h-[280px] scroll-mt-32 md:scroll-mt-36 flex-col items-center justify-center gap-3 px-6 text-center">
        <AlertCircle className="h-5 w-5 text-muted-foreground" />
        <p className="text-[12px] text-muted-foreground">
          {error || t('etfShares.broadEtf.postClose.empty')}
        </p>
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RefreshCw className="h-3.5 w-3.5" />
          {t('etfShares.broadEtf.postClose.retry')}
        </Button>
      </section>
    )
  }

  const dates = scope?.dates ?? postClose.dates
  const funds = scope?.funds ?? []
  const categoryTabs = [
    { id: 'total', label: t('etfShares.broadEtf.postClose.charts.scaleSeriesTotal') },
    ...scopeCategories.map((item) => ({
      id: item.id,
      label: categoryName(item.id, item.label),
    })),
  ]
  const unit = t('etfShares.broadEtf.postClose.unitYi')

  return (
    <section id="broad-etf-post-close" className="scroll-mt-32 md:scroll-mt-36 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-[14px] font-semibold">
            {t('etfShares.broadEtf.postClose.title')}
          </h2>
          {postClose.as_of && (
            <Badge variant="secondary" className="text-[10px]">
              {t('etfShares.broadEtf.postClose.asOf', { date: postClose.as_of })}
            </Badge>
          )}
          {scope && (
            <Badge variant="secondary" className="text-[10px]">
              {t('etfShares.broadEtf.postClose.validFunds', {
                valid: scope.valid_fund_count,
                total: scope.fund_count,
              })}
            </Badge>
          )}
          {shareSync?.running && (
            <span className="flex items-center gap-1 text-[11px] text-amber-700 dark:text-amber-400">
              <Loader2 className="h-3 w-3 animate-spin" />
              {t('etfShares.broadEtf.postClose.shareSyncRunning')}
            </span>
          )}
        </div>
        <span className="text-[11px] text-muted-foreground">
          {t('etfShares.broadEtf.postClose.hint')}
        </span>
      </div>

      {(error || loading) && (
        <div
          role="status"
          className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-accent/40 px-3 py-2 text-[12px] text-muted-foreground"
        >
          {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <span>{error || t('etfShares.broadEtf.postClose.refreshing')}</span>
          {error && (
            <Button variant="outline" size="sm" className="ml-auto h-7" onClick={onRetry}>
              {t('etfShares.broadEtf.postClose.retry')}
            </Button>
          )}
        </div>
      )}

      {shareSync?.state === 'error' && shareSync.error && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-700 dark:text-amber-400">
          {t('etfShares.broadEtf.postClose.shareSyncError', { error: shareSync.error })}
        </div>
      )}

      {missing.length > 0 && (
        <p className="px-1 text-[11px] text-muted-foreground">
          {t('etfShares.broadEtf.postClose.missingFunds', {
            count: missing.length,
            codes: missing.join(', '),
          })}
        </p>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            aria-pressed={scopeKey === 'all'}
            onClick={() => setScopeKey('all')}
            className={`rounded-md border px-2.5 py-1 text-[11px] transition-colors ${
              scopeKey === 'all'
                ? 'border-transparent bg-accent/70 font-medium text-foreground'
                : 'border-border/60 text-muted-foreground hover:bg-accent/40'
            }`}
          >
            {t('etfShares.broadEtf.postClose.scopes.all')}
          </button>
          <button
            type="button"
            aria-pressed={scopeKey === 'core'}
            onClick={() => setScopeKey('core')}
            className={`rounded-md border px-2.5 py-1 text-[11px] transition-colors ${
              scopeKey === 'core'
                ? 'border-transparent bg-accent/70 font-medium text-foreground'
                : 'border-border/60 text-muted-foreground hover:bg-accent/40'
            }`}
          >
            {t('etfShares.broadEtf.postClose.scopes.core')}
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.broadEtf.postClose.rangeLabel')}
          </span>
          {RANGE_OPTIONS.map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={days === value}
              onClick={() => onDaysChange(value)}
              disabled={loading}
              className={`rounded-md border px-2 py-1 font-mono text-[11px] transition-colors ${
                days === value
                  ? 'border-transparent bg-accent/70 font-medium text-foreground'
                  : 'border-border/60 text-muted-foreground hover:bg-accent/40'
              }`}
            >
              {t('etfShares.broadEtf.postClose.rangeDays', { count: value })}
            </button>
          ))}
        </div>
      </div>

      <div className={`space-y-4 transition-opacity ${loading ? 'opacity-60' : ''}`}>
        <div className="grid grid-cols-2 gap-2.5">
          <div className="card px-3 py-2.5">
            <div className="text-[11px] text-muted-foreground">
              {t('etfShares.broadEtf.postClose.summaryAll')}
            </div>
            <div className={`mt-1 font-mono text-[18px] font-bold tabular-nums ${marketSignTextClass(allNet)}`}>
              {formatSignedValue(allNet, 1)}
              {allNet !== null && <span className="ml-1 text-[11px] font-normal">{unit}</span>}
            </div>
          </div>
          <div className="card px-3 py-2.5">
            <div className="text-[11px] text-muted-foreground">
              {t('etfShares.broadEtf.postClose.summaryCore')}
            </div>
            <div className={`mt-1 font-mono text-[18px] font-bold tabular-nums ${marketSignTextClass(coreNet)}`}>
              {formatSignedValue(coreNet, 1)}
              {coreNet !== null && <span className="ml-1 text-[11px] font-normal">{unit}</span>}
            </div>
          </div>
        </div>

        {scope && (
          <>
            <div className="grid grid-cols-2 gap-2.5 md:grid-cols-5">
              {scope.metrics.map((metric) => (
                <div key={metric.id} className="card px-3 py-2.5">
                  <div className="text-[11px] text-muted-foreground">
                    {metricLabel(metric)}
                  </div>
                  <div className="mt-1 flex items-baseline gap-1">
                    <span className="font-mono text-[18px] font-bold tabular-nums">
                      {formatValue(metric.latest, metric.id === 'scale_total' ? 0 : 1)}
                    </span>
                    <span className="text-[10px] text-muted-foreground">{unit}</span>
                  </div>
                  {metric.delta !== null && (
                    <div className={`mt-0.5 font-mono text-[10px] ${marketSignTextClass(metric.delta)}`}>
                      {t('etfShares.broadEtf.postClose.deltaLabel')}{' '}
                      {formatDelta(metric.delta, metric.id === 'scale_total' ? 0 : 1)}
                    </div>
                  )}
                </div>
              ))}
            </div>

            <section className="card overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 px-4 py-2.5">
                <h3 className="text-[13px] font-semibold">
                  {t('etfShares.broadEtf.postClose.charts.scaleTitle')}
                </h3>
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
              <div className="px-1 pb-1 pt-2 md:px-3">
                <TrendChart
                  dates={dates}
                  values={scaleSeries}
                  color={scaleColor}
                  filled
                  valueDigits={0}
                  unit={unit}
                  emptyText={t('etfShares.broadEtf.postClose.charts.empty')}
                  missingText={t('etfShares.broadEtf.postClose.charts.missing')}
                  ariaLabel={t('etfShares.broadEtf.postClose.charts.scaleTitle')}
                />
              </div>
            </section>

            <div className="grid gap-4 xl:grid-cols-2">
              <section className="card overflow-hidden">
                <div className="border-b border-border/60 px-4 py-2.5">
                  <h3 className="text-[13px] font-semibold">
                    {t('etfShares.broadEtf.postClose.charts.cumulativeTitle')}
                  </h3>
                </div>
                <div className="px-1 pb-1 pt-2 md:px-3">
                  <TrendChart
                    dates={dates}
                    values={scope.series.net_buy_cumulative ?? []}
                    color={CUMULATIVE_COLOR}
                    filled
                    zeroBased
                    valueDigits={1}
                    unit={unit}
                    emptyText={t('etfShares.broadEtf.postClose.charts.empty')}
                    missingText={t('etfShares.broadEtf.postClose.charts.missing')}
                    ariaLabel={t('etfShares.broadEtf.postClose.charts.cumulativeTitle')}
                  />
                </div>
              </section>
              <section className="card overflow-hidden">
                <div className="border-b border-border/60 px-4 py-2.5">
                  <h3 className="text-[13px] font-semibold">
                    {t('etfShares.broadEtf.postClose.charts.dailyTitle')}
                  </h3>
                </div>
                <div className="px-1 pb-1 pt-2 md:px-3">
                  <TrendChart
                    dates={dates}
                    values={scope.series.net_buy_daily ?? []}
                    color={DAILY_COLOR}
                    zeroBased
                    valueDigits={1}
                    unit={unit}
                    emptyText={t('etfShares.broadEtf.postClose.charts.empty')}
                    missingText={t('etfShares.broadEtf.postClose.charts.missing')}
                    ariaLabel={t('etfShares.broadEtf.postClose.charts.dailyTitle')}
                  />
                </div>
              </section>
            </div>
          </>
        )}

        <section className="card overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 px-4 py-2.5">
            <h3 className="text-[13px] font-semibold">
              {t('etfShares.broadEtf.postClose.table.title')}
            </h3>
            <span className="text-[11px] text-muted-foreground">
              {t('etfShares.broadEtf.postClose.table.hint')}
            </span>
          </div>
          {!scope || funds.length === 0 ? (
            <div className="flex h-[120px] items-center justify-center text-[12px] text-muted-foreground">
              {t('etfShares.broadEtf.postClose.table.empty')}
            </div>
          ) : (
            <>
              <div className="hidden overflow-x-auto scrollbar md:block">
                <table className="w-full min-w-[1000px] text-[12px]">
                  <thead>
                    <tr className="border-b border-border/60 text-left text-[11px] text-muted-foreground">
                      <th className="px-3 py-2 font-medium">
                        {t('etfShares.broadEtf.postClose.table.fund')}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {t('etfShares.broadEtf.postClose.table.category')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.postClose.table.shares')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.postClose.table.delta')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.postClose.table.deltaPct')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.postClose.table.nav')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.postClose.table.scale')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.postClose.table.netBuy')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.postClose.table.netBuy5d')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.postClose.table.netBuy20d')}
                      </th>
                      <th className="px-3 py-2 text-right font-medium">
                        {t('etfShares.broadEtf.postClose.table.latestDate')}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {funds.map((fund) => (
                      <tr key={fund.code} className="border-b border-border/40 last:border-0">
                        <td className="px-3 py-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span
                              className="h-2 w-2 shrink-0 rounded-sm"
                              style={{ backgroundColor: categoryColor(fund.category) }}
                            />
                            <span className="font-medium text-foreground">{fund.name}</span>
                            <span className="font-mono text-[10px] text-muted-foreground">
                              {fund.code}
                            </span>
                            {fund.is_core && (
                              <Badge variant="secondary" className="px-1.5 py-0 text-[9px]">
                                {t('etfShares.broadEtf.postClose.table.core')}
                              </Badge>
                            )}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-muted-foreground">
                          {categoryName(fund.category, fund.category_label)}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {formatValue(fund.latest, 2)}
                        </td>
                        <td className={`px-3 py-2 text-right font-mono ${marketSignTextClass(fund.delta)}`}>
                          {formatDelta(fund.delta, 2)}
                        </td>
                        <td className={`px-3 py-2 text-right font-mono ${marketSignTextClass(fund.delta_pct)}`}>
                          {formatPercent(fund.delta_pct)}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {formatValue(fund.nav, 3)}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {formatValue(fund.scale_yi, 1)}
                        </td>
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
                          {fund.latest_date ?? '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="space-y-2 p-3 md:hidden">
                {funds.map((fund) => (
                  <MobileFundCard key={fund.code} fund={fund} categoryLabel={categoryName(fund.category, fund.category_label)} />
                ))}
              </div>
            </>
          )}
        </section>

        <div className="flex flex-wrap items-start justify-between gap-2 px-1 text-[11px] text-muted-foreground/80">
          <p className="max-w-4xl">{t('etfShares.broadEtf.postClose.caveat')}</p>
          {postClose.sources && postClose.sources.length > 0 && (
            <div className="flex flex-col items-end gap-0.5 text-[10px] text-muted-foreground/70">
              <span>{t('etfShares.broadEtf.sourcesTitle')}</span>
              <span>{postClose.sources.map((item) => item.name).join(' · ')}</span>
            </div>
          )}
        </div>
      </div>
    </section>
  )
}

function MobileFundCard({
  fund,
  categoryLabel,
}: {
  fund: BroadScopeFund
  categoryLabel: string
}) {
  const { t } = useTranslation('configuration')
  const rows = [
    {
      label: t('etfShares.broadEtf.postClose.table.shares'),
      value: formatValue(fund.latest, 2),
      sign: undefined as number | null | undefined,
    },
    {
      label: t('etfShares.broadEtf.postClose.table.delta'),
      value: formatDelta(fund.delta, 2),
      sign: fund.delta,
    },
    {
      label: t('etfShares.broadEtf.postClose.table.deltaPct'),
      value: formatPercent(fund.delta_pct),
      sign: fund.delta_pct,
    },
    {
      label: t('etfShares.broadEtf.postClose.table.nav'),
      value: formatValue(fund.nav, 3),
      sign: undefined,
    },
    {
      label: t('etfShares.broadEtf.postClose.table.scale'),
      value: formatValue(fund.scale_yi, 1),
      sign: undefined,
    },
    {
      label: t('etfShares.broadEtf.postClose.table.netBuy'),
      value: formatDelta(fund.net_buy_yi, 1),
      sign: fund.net_buy_yi,
    },
    {
      label: t('etfShares.broadEtf.postClose.table.netBuy5d'),
      value: formatDelta(fund.net_buy_5d_yi, 1),
      sign: fund.net_buy_5d_yi,
    },
    {
      label: t('etfShares.broadEtf.postClose.table.netBuy20d'),
      value: formatDelta(fund.net_buy_20d_yi, 1),
      sign: fund.net_buy_20d_yi,
    },
  ]
  return (
    <div className="rounded-xl border border-border/60 bg-card/60 p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="truncate text-[12px] font-medium">{fund.name}</span>
            {fund.is_core && (
              <Badge variant="secondary" className="px-1.5 py-0 text-[9px]">
                {t('etfShares.broadEtf.postClose.table.core')}
              </Badge>
            )}
          </div>
          <div className="font-mono text-[10px] text-muted-foreground">
            {fund.code} · {categoryLabel}
          </div>
        </div>
        <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
          {fund.latest_date ?? '—'}
        </span>
      </div>
      <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 font-mono text-[11px]">
        {rows.map((row) => (
          <div key={row.label} className="flex justify-between gap-1">
            <span className="text-muted-foreground">{row.label}</span>
            <span className={marketSignTextClass(row.sign)}>{row.value}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
