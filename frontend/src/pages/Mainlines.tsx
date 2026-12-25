import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { CalendarDays, ChevronLeft, ChevronRight, Loader2, RefreshCw } from 'lucide-react'
import { mainlinesApi, type MainlineDay, type MainlineItem, type MainlineMonthPayload, type MainlineRebuildStatus } from '@panwatch/api/mainlines'
import { Button } from '@panwatch/base-ui/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@panwatch/base-ui/components/ui/dialog'
import { useToast } from '@panwatch/base-ui/components/ui/toast'
import { marketSignTextClass } from '@/lib/market-colors'

const WEEKDAY_KEYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'] as const

function currentMonthKey(): string {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
}

function shiftMonth(month: string, delta: number): string {
  const [year, mon] = month.split('-').map(Number)
  const date = new Date(year, mon - 1 + delta, 1)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`
}

function formatMonthDay(day: string): string {
  const parts = day.split('-')
  if (parts.length !== 3) return day
  return `${Number(parts[1])}/${Number(parts[2])}`
}

function formatSigned(value: number): string {
  const sign = value > 0 ? '+' : ''
  return `${sign}${value.toFixed(2)}%`
}

function formatRatio(value: number): string {
  return `${value.toFixed(2)}×`
}

function formatPercent(value: number): string {
  return `${value.toFixed(2)}%`
}

function MetricCell({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="rounded-lg bg-muted/40 px-2.5 py-2">
      <div className="text-[11px] text-muted-foreground">{label}</div>
      <div className={`mt-0.5 font-mono text-[14px] font-semibold ${tone ?? ''}`}>{value}</div>
    </div>
  )
}

type DetailMetricLabels = {
  score: string
  ret1: string
  ret3: string
  ret5: string
  amountRatio: string
  turnover: string
}

function DetailMetrics({ item, labels }: { item: MainlineItem; labels: DetailMetricLabels }) {
  return (
    <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
      <MetricCell label={labels.score} value={item.score.toFixed(2)} />
      <MetricCell label={labels.ret1} value={formatSigned(item.ret1)} tone={marketSignTextClass(item.ret1)} />
      <MetricCell label={labels.ret3} value={formatSigned(item.ret3)} tone={marketSignTextClass(item.ret3)} />
      <MetricCell label={labels.ret5} value={formatSigned(item.ret5)} tone={marketSignTextClass(item.ret5)} />
      <MetricCell label={labels.amountRatio} value={formatRatio(item.amount_ratio)} />
      <MetricCell label={labels.turnover} value={formatPercent(item.turnover)} />
    </div>
  )
}

export default function MainlinesPage() {
  const { t } = useTranslation('mainlines')
  const { toast } = useToast()
  const currentMonth = useMemo(() => currentMonthKey(), [])
  const [viewMonth, setViewMonth] = useState(currentMonth)
  const [payload, setPayload] = useState<MainlineMonthPayload | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(false)
  const [reloadKey, setReloadKey] = useState(0)
  const [selectedDay, setSelectedDay] = useState<MainlineDay | null>(null)
  const [rebuild, setRebuild] = useState<MainlineRebuildStatus | null>(null)
  const autoStartedRef = useRef(false)
  const prevRebuildStatusRef = useRef<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setLoadError(false)
    mainlinesApi.month(viewMonth, controller.signal)
      .then(data => {
        if (controller.signal.aborted) return
        setPayload(data)
        setLoading(false)
      })
      .catch(() => {
        if (controller.signal.aborted) return
        setLoadError(true)
        setLoading(false)
      })
    return () => controller.abort()
  }, [viewMonth, reloadKey])

  useEffect(() => {
    let alive = true
    mainlinesApi.rebuildStatus()
      .then(status => {
        if (alive && status.status === 'running') setRebuild(status)
      })
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [])

  useEffect(() => {
    if (rebuild?.status !== 'running') return
    let alive = true
    const timer = window.setInterval(() => {
      mainlinesApi.rebuildStatus()
        .then(status => {
          if (alive) setRebuild(status)
        })
        .catch(() => {})
    }, 2000)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [rebuild?.status])

  useEffect(() => {
    if (!rebuild) {
      prevRebuildStatusRef.current = null
      return
    }
    const prev = prevRebuildStatusRef.current
    prevRebuildStatusRef.current = rebuild.status
    if (rebuild.status === 'done') {
      if (prev === 'running') {
        toast(t('backfill.done', { days: rebuild.days_written }), 'success')
        setReloadKey(key => key + 1)
      }
      setRebuild(null)
    } else if (rebuild.status === 'idle') {
      setRebuild(null)
    }
  }, [rebuild, t, toast])

  const triggerRebuild = useCallback(async (months: number) => {
    try {
      const snapshot = await mainlinesApi.rebuild(months)
      setRebuild(snapshot)
    } catch {
      toast(t('errors.rebuild'), 'error')
    }
  }, [t, toast])

  useEffect(() => {
    if (!payload || !payload.needs_backfill || autoStartedRef.current) return
    if (rebuild?.status === 'running') return
    autoStartedRef.current = true
    void triggerRebuild(6)
  }, [payload, rebuild?.status, triggerRebuild])

  const handleShiftMonth = (delta: number) => {
    setViewMonth(prev => shiftMonth(prev, delta))
    setSelectedDay(null)
  }

  const monthLabel = t('monthLabel', {
    year: Number(viewMonth.slice(0, 4)),
    month: Number(viewMonth.slice(5, 7)),
  })

  const progressPercent = rebuild && rebuild.total > 0
    ? Math.min(100, Math.round((rebuild.progress / rebuild.total) * 100))
    : 0
  const rebuilding = rebuild?.status === 'running'
  const detailMetricLabels = useMemo<DetailMetricLabels>(() => ({
    score: t('detail.metrics.score'),
    ret1: t('detail.metrics.ret1'),
    ret3: t('detail.metrics.ret3'),
    ret5: t('detail.metrics.ret5'),
    amountRatio: t('detail.metrics.amountRatio'),
    turnover: t('detail.metrics.turnover'),
  }), [t])

  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{t('title')}</h1>
        <p className="mt-1 text-sm text-muted-foreground">{t('description')}</p>
      </div>

      <section className="rounded-2xl border border-border bg-card p-4 shadow-sm md:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-1">
            <Button
              variant="ghost"
              size="icon"
              className="h-8 w-8"
              aria-label={t('actions.prevMonth')}
              onClick={() => handleShiftMonth(-1)}
            >
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <div className="flex items-center gap-2 px-1 text-[16px] font-semibold">
              <CalendarDays className="h-4 w-4 text-primary" />
              <span>{monthLabel}</span>
            </div>
            <Button
              variant="ghost"
              size="icon"
              className="h-8 w-8"
              aria-label={t('actions.nextMonth')}
              disabled={viewMonth >= currentMonth}
              onClick={() => handleShiftMonth(1)}
            >
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {payload ? (
              <span className="text-[12px] text-muted-foreground">
                {t('summary', { days: payload.trading_days, mainlineDays: payload.mainline_days })}
              </span>
            ) : null}
            <Button
              variant="ghost"
              size="sm"
              className="h-8 px-2"
              aria-label={t('actions.refresh')}
              disabled={loading}
              onClick={() => setReloadKey(key => key + 1)}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            </Button>
            <Button
              variant="outline"
              size="sm"
              className="h-8"
              disabled={rebuilding}
              onClick={() => void triggerRebuild(6)}
            >
              {rebuilding ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
              {t('actions.rebuild')}
            </Button>
          </div>
        </div>

        {rebuilding ? (
          <div className="mt-4 rounded-xl border border-primary/20 bg-primary/5 px-3 py-2.5">
            <div className="flex items-center gap-2 text-[13px]">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
              <span>
                {rebuild && rebuild.total > 0
                  ? t('backfill.running', { done: rebuild.progress, total: rebuild.total })
                  : t('backfill.starting')}
              </span>
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-primary/10">
              <div className="h-full rounded-full bg-primary transition-all" style={{ width: `${progressPercent}%` }} />
            </div>
          </div>
        ) : null}

        {rebuild?.status === 'failed' ? (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-destructive/20 bg-destructive/5 px-3 py-2.5 text-[13px] text-destructive">
            <span>{t('backfill.failed', { error: rebuild.error })}</span>
            <Button variant="outline" size="sm" className="h-8" onClick={() => void triggerRebuild(6)}>
              {t('actions.retry')}
            </Button>
          </div>
        ) : null}

        <div className="mt-4">
          {loading && !payload ? (
            <div className="flex items-center justify-center gap-2 py-16 text-[13px] text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>{t('status.loading')}</span>
            </div>
          ) : loadError ? (
            <div className="flex flex-col items-center gap-3 py-14 text-[13px] text-muted-foreground">
              <span>{t('errors.load')}</span>
              <Button variant="outline" size="sm" onClick={() => setReloadKey(key => key + 1)}>
                {t('actions.retry')}
              </Button>
            </div>
          ) : !payload || payload.days.length === 0 ? (
            <div className="py-14 text-center text-[13px] text-muted-foreground">{t('status.empty')}</div>
          ) : (
            <div className="rounded-xl border border-border/70 px-2 py-2 md:px-4">
              {payload.days.map(day => {
                const weekdayKey = WEEKDAY_KEYS[Math.min(6, Math.max(0, day.weekday - 1))]
                const isMainline = day.has_mainline && day.items.length > 0
                const uncovered = !day.covered
                const canReview = day.covered && (isMainline || day.candidates.length > 0)
                return (
                  <div key={day.date} className="grid grid-cols-[48px_22px_1fr] gap-2 md:grid-cols-[56px_24px_1fr] md:gap-3">
                    <div className="pt-3 text-right">
                      <div className={`text-[15px] font-semibold leading-5 ${uncovered ? 'text-muted-foreground/60' : ''}`}>
                        {formatMonthDay(day.date)}
                      </div>
                      <div className="text-[11px] text-muted-foreground">{t(`weekdays.${weekdayKey}`)}</div>
                    </div>

                    <div className="relative flex justify-center">
                      <span className="absolute inset-y-0 w-px bg-border" />
                      <span
                        className={`relative z-10 mt-[18px] h-3 w-3 rounded-full border-2 ${
                          isMainline
                            ? 'border-primary bg-primary'
                            : uncovered
                              ? 'border-border bg-background'
                              : 'border-muted-foreground/40 bg-background'
                        }`}
                      />
                    </div>

                    <div className="pb-4 pt-2">
                      {isMainline ? (
                        <div className="space-y-1.5">
                          {day.items.map(item => (
                            <button
                              key={item.code}
                              type="button"
                              onClick={() => setSelectedDay(day)}
                              className="group flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-primary/5"
                            >
                              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded bg-primary/10 text-[11px] font-semibold text-primary">
                                {item.rank ?? ''}
                              </span>
                              <span className="flex-1 truncate text-[15px] font-medium">{item.name}</span>
                              <span className={`font-mono text-[12px] ${marketSignTextClass(item.ret1)}`}>
                                {formatSigned(item.ret1)}
                              </span>
                              <ChevronRight className="h-4 w-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
                            </button>
                          ))}
                        </div>
                      ) : (
                        <div className="flex items-center justify-between gap-2 rounded-lg px-2 py-1.5">
                          <span className={`text-[14px] ${uncovered ? 'text-muted-foreground/60' : 'text-muted-foreground'}`}>
                            {uncovered ? t('status.uncovered') : t('status.noMainline')}
                          </span>
                          {canReview ? (
                            <button
                              type="button"
                              onClick={() => setSelectedDay(day)}
                              className="inline-flex items-center gap-0.5 text-[12px] text-muted-foreground transition-colors hover:text-primary"
                            >
                              {t('actions.review')}
                              <ChevronRight className="h-3.5 w-3.5" />
                            </button>
                          ) : null}
                        </div>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </section>

      <Dialog open={selectedDay !== null} onOpenChange={open => { if (!open) setSelectedDay(null) }}>
        <DialogContent className="max-h-[85vh] max-w-2xl overflow-hidden">
          <DialogHeader>
            <DialogTitle>
              {selectedDay ? t('detail.title', { date: selectedDay.date }) : ''}
            </DialogTitle>
            <DialogDescription>{t('detail.rule')}</DialogDescription>
          </DialogHeader>

          {selectedDay ? (
            <div className="max-h-[62vh] space-y-5 overflow-y-auto scrollbar pr-1">
              {!selectedDay.covered ? (
                <div className="py-6 text-center text-[13px] text-muted-foreground">{t('detail.uncovered')}</div>
              ) : (
                <>
                  {selectedDay.has_mainline && selectedDay.items.length > 0 ? (
                    <div>
                      <h3 className="text-[13px] font-semibold text-foreground">{t('detail.mainline')}</h3>
                      <div className="mt-2 space-y-3">
                        {selectedDay.items.map((item, index) => (
                          <div key={item.code} className="rounded-xl border border-primary/25 bg-primary/[0.03] p-3">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="rounded-md bg-primary/10 px-2 py-0.5 text-[11px] font-semibold text-primary">
                                {t('detail.rank', { rank: item.rank ?? index + 1 })}
                              </span>
                              <span className="text-[15px] font-semibold">{item.name}</span>
                              <span className="ml-auto font-mono text-[12px] text-muted-foreground">{item.code}</span>
                            </div>
                            <DetailMetrics item={item} labels={detailMetricLabels} />
                            <div className="mt-2 text-[11px] text-muted-foreground">
                              {t('detail.metrics.rankPct')} {formatPercent(item.rank_pct)}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : (
                    <div className="rounded-xl border border-border/70 bg-muted/20 px-3 py-3 text-[13px] text-muted-foreground">
                      {t('detail.noMainline')}
                    </div>
                  )}

                  {selectedDay.candidates.length > 0 ? (
                    <div>
                      <h3 className="text-[13px] font-semibold text-foreground">{t('detail.candidates')}</h3>
                      <div className="mt-2 space-y-1.5">
                        {selectedDay.candidates.map((item, index) => (
                          <div key={item.code} className="rounded-lg border border-border/70 px-3 py-2">
                            <div className="flex items-center gap-2">
                              <span className="w-4 text-center text-[11px] text-muted-foreground">{index + 1}</span>
                              <span className="min-w-0 flex-1 truncate text-[14px] font-medium">{item.name}</span>
                              <span className="font-mono text-[11px] text-muted-foreground">{item.code}</span>
                              <span className="w-14 text-right font-mono text-[13px] font-semibold">{item.score.toFixed(2)}</span>
                            </div>
                            <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 pl-6 text-[11px] text-muted-foreground">
                              <span className="inline-flex items-center gap-1">
                                {t('detail.metrics.ret1')}
                                <span className={marketSignTextClass(item.ret1)}>{formatSigned(item.ret1)}</span>
                              </span>
                              <span className="inline-flex items-center gap-1">
                                {t('detail.metrics.ret3')}
                                <span className={marketSignTextClass(item.ret3)}>{formatSigned(item.ret3)}</span>
                              </span>
                              <span className="inline-flex items-center gap-1">
                                {t('detail.metrics.amountRatio')}
                                <span>{formatRatio(item.amount_ratio)}</span>
                              </span>
                              <span className="inline-flex items-center gap-1">
                                {t('detail.metrics.rankPct')}
                                <span>{formatPercent(item.rank_pct)}</span>
                              </span>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}
                </>
              )}
            </div>
          ) : null}

          <div className="flex justify-end border-t border-border pt-3">
            <Button variant="secondary" size="sm" onClick={() => setSelectedDay(null)}>
              {t('detail.close')}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}
