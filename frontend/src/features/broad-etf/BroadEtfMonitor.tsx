import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { RefreshCw } from 'lucide-react'
import { Badge } from '@panwatch/base-ui/components/ui/badge'
import { Button } from '@panwatch/base-ui/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@panwatch/base-ui/components/ui/select'
import { useToast } from '@panwatch/base-ui/components/ui/toast'
import { formatTime } from '@/lib/utils'
import { broadEtfApi } from './api'
import { IntradaySection } from './IntradaySection'
import { LiveSection } from './LiveSection'
import { PostCloseSection } from './PostCloseSection'
import { SettingsSection } from './SettingsSection'
import type {
  BroadConfig,
  BroadCoverage,
  BroadIntradayPayload,
  BroadLivePayload,
  BroadMeta,
  BroadPostClose,
} from './types'

interface BroadEtfMonitorProps {
  refreshSignal?: number
}

const LIVE_POLL_MS = 30_000
const POST_SYNC_POLL_MS = 2_500

const NAV_ITEMS = [
  { id: 'broad-etf-intraday', labelKey: 'etfShares.broadEtf.nav.intraday' },
  { id: 'broad-etf-live', labelKey: 'etfShares.broadEtf.nav.live' },
  { id: 'broad-etf-post-close', labelKey: 'etfShares.broadEtf.nav.postClose' },
  { id: 'broad-etf-settings', labelKey: 'etfShares.broadEtf.nav.settings' },
] as const

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
}

export function BroadEtfMonitor({ refreshSignal = 0 }: BroadEtfMonitorProps) {
  const { t } = useTranslation('configuration')
  const { toast } = useToast()

  const [selectedDate, setSelectedDate] = useState<string | null>(null)
  const [days, setDays] = useState(90)
  const [refreshing, setRefreshing] = useState(false)
  const [activeSection, setActiveSection] = useState<string>(NAV_ITEMS[0].id)

  const [meta, setMeta] = useState<BroadMeta | null>(null)
  const [intraday, setIntraday] = useState<BroadIntradayPayload | null>(null)
  const [intradayLoading, setIntradayLoading] = useState(true)
  const [intradayError, setIntradayError] = useState<string | null>(null)

  const [live, setLive] = useState<BroadLivePayload | null>(null)
  const [liveLoading, setLiveLoading] = useState(true)
  const [liveError, setLiveError] = useState<string | null>(null)

  const [postClose, setPostClose] = useState<BroadPostClose | null>(null)
  const [postLoading, setPostLoading] = useState(true)
  const [postError, setPostError] = useState<string | null>(null)
  const [coverage, setCoverage] = useState<BroadCoverage | null>(null)
  const postInFlight = useRef(false)

  const [config, setConfig] = useState<BroadConfig | null>(null)
  const [configLoading, setConfigLoading] = useState(true)
  const [configError, setConfigError] = useState<string | null>(null)

  const lastRefreshSignal = useRef(refreshSignal)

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

  const loadIntraday = useCallback(
    async (date: string | null, silent = false) => {
      if (!silent) setIntradayLoading(true)
      setIntradayError(null)
      try {
        const data = await broadEtfApi.dashboard({
          date: date ?? undefined,
          sections: 'meta,intraday',
        })
        if (data.meta) setMeta(data.meta)
        if (data.intraday) {
          setIntraday(data.intraday)
        } else {
          setIntradayError(t('etfShares.broadEtf.intraday.empty'))
        }
      } catch (error) {
        setIntradayError(errorText(error, t('etfShares.broadEtf.intraday.loadFailed')))
      } finally {
        if (!silent) setIntradayLoading(false)
      }
    },
    [t],
  )

  const loadLive = useCallback(
    async (silent = false) => {
      if (!silent) setLiveLoading(true)
      try {
        const data = await broadEtfApi.dashboard({ sections: 'live' })
        if (data.live) setLive(data.live)
        setLiveError(null)
      } catch (error) {
        setLiveError(errorText(error, t('etfShares.broadEtf.live.loadFailed')))
      } finally {
        if (!silent) setLiveLoading(false)
      }
    },
    [t],
  )

  const loadPostClose = useCallback(
    async (targetDays: number, silent = false) => {
      if (postInFlight.current) return
      postInFlight.current = true
      if (!silent) setPostLoading(true)
      try {
        const data = await broadEtfApi.dashboard({
          days: targetDays,
          sections: 'post_close',
        })
        if (data.post_close) setPostClose(data.post_close)
        if (data.coverage) setCoverage(data.coverage)
        setPostError(null)
      } catch (error) {
        setPostError(errorText(error, t('etfShares.broadEtf.postClose.loadFailed')))
      } finally {
        postInFlight.current = false
        if (!silent) setPostLoading(false)
      }
    },
    [t],
  )

  const loadConfig = useCallback(async () => {
    setConfigLoading(true)
    setConfigError(null)
    try {
      const data = await broadEtfApi.config()
      setConfig(data)
    } catch (error) {
      setConfigError(errorText(error, t('etfShares.broadEtf.settings.loadFailed')))
    } finally {
      setConfigLoading(false)
    }
  }, [t])

  const refreshAll = useCallback(async () => {
    if (refreshing) return
    setRefreshing(true)
    try {
      const [intradayResult, liveResult, postResult] = await Promise.allSettled([
        broadEtfApi.refresh({
          date: selectedDate ?? undefined,
          sections: 'meta,intraday',
        }),
        broadEtfApi.refresh({ sections: 'live' }),
        broadEtfApi.refresh({ days, sections: 'post_close' }),
      ])
      const failures: string[] = []
      if (intradayResult.status === 'fulfilled') {
        const data = intradayResult.value
        if (data.meta) setMeta(data.meta)
        if (data.intraday) {
          setIntraday(data.intraday)
          setIntradayError(null)
        } else {
          setIntradayError(t('etfShares.broadEtf.intraday.empty'))
        }
      } else {
        setIntradayError(errorText(intradayResult.reason, t('etfShares.broadEtf.intraday.loadFailed')))
        failures.push(t('etfShares.broadEtf.nav.intraday'))
      }
      if (liveResult.status === 'fulfilled') {
        const data = liveResult.value
        if (data.live) setLive(data.live)
        setLiveError(null)
      } else {
        setLiveError(errorText(liveResult.reason, t('etfShares.broadEtf.live.loadFailed')))
        failures.push(t('etfShares.broadEtf.nav.live'))
      }
      if (postResult.status === 'fulfilled') {
        const data = postResult.value
        if (data.post_close) setPostClose(data.post_close)
        if (data.coverage) setCoverage(data.coverage)
        setPostError(null)
      } else {
        setPostError(errorText(postResult.reason, t('etfShares.broadEtf.postClose.loadFailed')))
        failures.push(t('etfShares.broadEtf.nav.postClose'))
      }
      if (failures.length > 0) {
        toast(t('etfShares.broadEtf.refreshPartial', { sections: failures.join(', ') }), 'error')
      }
    } finally {
      setRefreshing(false)
    }
  }, [refreshing, selectedDate, days, t, toast])

  useEffect(() => {
    void loadIntraday(null)
    void loadLive()
    void loadPostClose(days)
    void loadConfig()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.hidden || refreshing) return
      void loadLive(true)
      if (meta?.is_live && (selectedDate === null || selectedDate === meta.date)) {
        void loadIntraday(selectedDate, true)
      }
    }, LIVE_POLL_MS)
    return () => window.clearInterval(timer)
  }, [loadIntraday, loadLive, meta?.is_live, meta?.date, refreshing, selectedDate])

  const syncRunning = Boolean(coverage?.share_sync?.running)
  useEffect(() => {
    if (!syncRunning) return
    let cancelled = false
    let timer: number | undefined
    const tick = async () => {
      if (cancelled) return
      if (document.hidden || refreshing) {
        timer = window.setTimeout(() => void tick(), POST_SYNC_POLL_MS)
        return
      }
      await loadPostClose(days, true)
      if (!cancelled) timer = window.setTimeout(() => void tick(), POST_SYNC_POLL_MS)
    }
    timer = window.setTimeout(() => void tick(), POST_SYNC_POLL_MS)
    return () => {
      cancelled = true
      if (timer) window.clearTimeout(timer)
    }
  }, [syncRunning, days, loadPostClose, refreshing])

  useEffect(() => {
    if (refreshSignal > lastRefreshSignal.current) {
      lastRefreshSignal.current = refreshSignal
      void refreshAll()
    }
  }, [refreshSignal, refreshAll])

  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((left, right) => left.boundingClientRect.top - right.boundingClientRect.top)
        if (visible.length > 0) setActiveSection(visible[0].target.id)
      },
      { rootMargin: '-140px 0px -55% 0px', threshold: 0 },
    )
    NAV_ITEMS.forEach((item) => {
      const element = document.getElementById(item.id)
      if (element) observer.observe(element)
    })
    return () => observer.disconnect()
  }, [])

  const jumpTo = (id: string) => {
    setActiveSection(id)
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  const activeDate = selectedDate ?? meta?.date ?? ''
  const dateOptions = useMemo(() => {
    const dates = meta?.dates ?? []
    return [...dates].reverse()
  }, [meta?.dates])

  const handleDateChange = (value: string) => {
    setSelectedDate(value)
    void loadIntraday(value)
  }

  const handleDaysChange = (nextDays: number) => {
    if (nextDays === days) return
    setDays(nextDays)
    void loadPostClose(nextDays)
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[12px] text-muted-foreground">
            {t('etfShares.broadEtf.dateLabel')}
          </span>
          {meta && dateOptions.length > 0 ? (
            <Select value={activeDate} onValueChange={handleDateChange} disabled={refreshing}>
              <SelectTrigger
                className="h-8 w-[142px] text-[12px]"
                aria-label={t('etfShares.broadEtf.dateLabel')}
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {dateOptions.map((value) => (
                  <SelectItem key={value} value={value}>
                    {value}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          ) : (
            <span className="font-mono text-[12px] text-muted-foreground">
              {activeDate || '—'}
            </span>
          )}
          {meta && (
            <>
              <Badge variant="secondary" className="text-[10px]">
                {statusLabel(meta.market_status)}
              </Badge>
              <span className="text-[11px] text-muted-foreground">
                {t('etfShares.broadEtf.updatedAt', {
                  time: formatTime(meta.updated_at) || '--',
                })}
              </span>
            </>
          )}
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => void refreshAll()}
          disabled={refreshing}
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} />
          {t('etfShares.broadEtf.refresh')}
        </Button>
      </div>

      <nav
        aria-label={t('etfShares.broadEtf.nav.label')}
        className="card sticky top-[68px] z-20 flex items-center gap-1 overflow-x-auto scrollbar-none p-1.5 backdrop-blur md:top-[80px]"
      >
        {NAV_ITEMS.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => jumpTo(item.id)}
            aria-current={activeSection === item.id ? 'true' : undefined}
            className={`shrink-0 rounded-lg px-3 py-1.5 text-[12px] transition-colors ${
              activeSection === item.id
                ? 'bg-accent/70 font-medium text-foreground'
                : 'text-muted-foreground hover:bg-accent/40 hover:text-foreground'
            }`}
          >
            {t(item.labelKey)}
          </button>
        ))}
      </nav>

      <IntradaySection
        meta={meta}
        payload={intraday}
        loading={intradayLoading}
        error={intradayError}
        anomalyCount={live?.anomaly_count ?? null}
        onRetry={() => void loadIntraday(selectedDate)}
        onJumpLive={() => jumpTo('broad-etf-live')}
      />

      <LiveSection
        payload={live}
        loading={liveLoading}
        error={liveError}
        onRetry={() => void loadLive()}
        onJumpPostClose={() => jumpTo('broad-etf-post-close')}
      />

      <PostCloseSection
        postClose={postClose}
        coverage={coverage}
        loading={postLoading}
        error={postError}
        days={days}
        onDaysChange={handleDaysChange}
        onRetry={() => void loadPostClose(days)}
      />

      <SettingsSection
        config={config}
        loading={configLoading}
        error={configError}
        onSaved={setConfig}
        onRetry={() => void loadConfig()}
      />
    </div>
  )
}
