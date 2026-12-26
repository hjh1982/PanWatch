import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertCircle, Loader2, RefreshCw } from 'lucide-react'
import { Badge } from '@panwatch/base-ui/components/ui/badge'
import { Button } from '@panwatch/base-ui/components/ui/button'
import {
  AttributionPanel,
  INDEX_NAME_KEYS,
  IndexLineChart,
  VolumeBarsChart,
} from '@/components/IntradayFlowMonitor'
import { formatTime } from '@/lib/utils'
import type { BroadIntradayPayload, BroadMeta } from './types'

interface IntradaySectionProps {
  meta: BroadMeta | null
  payload: BroadIntradayPayload | null
  loading: boolean
  error: string | null
  anomalyCount: number | null
  onRetry: () => void
  onJumpLive: () => void
}

export function IntradaySection({
  meta,
  payload,
  loading,
  error,
  anomalyCount,
  onRetry,
  onJumpLive,
}: IntradaySectionProps) {
  const { t } = useTranslation('configuration')
  const [activeClusterRank, setActiveClusterRank] = useState<number | null>(null)
  const volumeRef = useRef<HTMLElement | null>(null)
  const payloadDate = payload?.date ?? null

  useEffect(() => {
    setActiveClusterRank(null)
  }, [payloadDate])

  const indexName = (code: string, fallback: string) => {
    const key = INDEX_NAME_KEYS[code as keyof typeof INDEX_NAME_KEYS]
    return key ? t(key) : fallback
  }

  if (!payload && loading) {
    return (
      <section id="broad-etf-intraday" className="card flex h-[280px] scroll-mt-32 md:scroll-mt-36 items-center justify-center gap-2 text-[13px] text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" />
        {t('etfShares.broadEtf.intraday.loading')}
      </section>
    )
  }

  if (!payload) {
    return (
      <section id="broad-etf-intraday" className="card flex h-[280px] scroll-mt-32 md:scroll-mt-36 flex-col items-center justify-center gap-3 px-6 text-center">
        <AlertCircle className="h-5 w-5 text-muted-foreground" />
        <p className="text-[12px] text-muted-foreground">
          {error || t('etfShares.broadEtf.intraday.empty')}
        </p>
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RefreshCw className="h-3.5 w-3.5" />
          {t('etfShares.broadEtf.intraday.retry')}
        </Button>
      </section>
    )
  }

  const summary = payload.summary
  const displayIndices = payload.indices.map((item) => ({
    ...item,
    name: indexName(item.code, item.name),
  }))
  const clusterCountText =
    summary.total_clusters > summary.cluster_count
      ? `${summary.cluster_count} / ${summary.total_clusters}`
      : String(summary.cluster_count)
  const summaryCards = [
    {
      key: 'clusters',
      label: t('etfShares.broadEtf.intraday.summary.clusters'),
      value: clusterCountText,
      hint: `${summary.pool_available} / ${summary.pool_size}`,
    },
    {
      key: 'clusterTotal',
      label: t('etfShares.broadEtf.intraday.summary.clusterTotal'),
      value: t('etfShares.intradayFlow.amountYi', {
        value: summary.cluster_total_yi.toFixed(1),
      }),
    },
    {
      key: 'netExcess',
      label: t('etfShares.broadEtf.intraday.summary.netExcess'),
      value: t('etfShares.intradayFlow.amountYi', {
        value: summary.net_excess_yi.toFixed(1),
      }),
    },
    {
      key: 'clusterShare',
      label: t('etfShares.broadEtf.intraday.summary.clusterShare'),
      value: `${summary.cluster_share_of_net_excess.toFixed(1)}%`,
      hint: t('etfShares.broadEtf.intraday.summary.baselineDays', {
        days: summary.baseline_days,
      }),
    },
  ]
  const updatedTime = formatTime(meta?.updated_at ?? payload.updated_at)

  const toggleFromChart = (rank: number) => {
    setActiveClusterRank((current) => (current === rank ? null : rank))
  }

  const toggleFromList = (rank: number) => {
    const next = activeClusterRank === rank ? null : rank
    setActiveClusterRank(next)
    if (next !== null) {
      volumeRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }

  return (
    <section id="broad-etf-intraday" className="scroll-mt-32 md:scroll-mt-36 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-[14px] font-semibold">
            {t('etfShares.broadEtf.intraday.title')}
          </h2>
          <Badge variant="secondary" className="text-[10px]">
            {payload.date}
          </Badge>
          {payload.is_live && (
            <Badge variant="secondary" className="text-[10px]">
              {t('etfShares.intradayFlow.live')}
            </Badge>
          )}
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.intradayFlow.updatedAt', { time: updatedTime || '--' })}
          </span>
        </div>
        <span className="text-[11px] text-muted-foreground">
          {t('etfShares.broadEtf.intraday.hint')}
        </span>
      </div>

      {(error || loading) && (
        <div
          role="status"
          className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-accent/40 px-3 py-2 text-[12px] text-muted-foreground"
        >
          {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <span>{error || t('etfShares.broadEtf.intraday.refreshing')}</span>
        </div>
      )}

      {(payload.missing_indices.length > 0 || payload.missing_funds.length > 0) && (
        <div className="space-y-0.5 px-1 text-[11px] text-muted-foreground">
          {payload.missing_indices.map((item) => (
            <p key={item.code}>
              {t('etfShares.intradayFlow.missingIndex', {
                name: indexName(item.code, item.name),
              })}
            </p>
          ))}
          {payload.missing_funds.length > 0 && (
            <p>
              {t('etfShares.intradayFlow.missingFunds', {
                count: payload.missing_funds.length,
                codes: payload.missing_funds.join(', '),
              })}
            </p>
          )}
        </div>
      )}

      <div className={`space-y-4 transition-opacity ${loading ? 'opacity-60' : ''}`}>
        <div className="grid grid-cols-2 gap-2.5 md:grid-cols-5">
          {summaryCards.map((card) => (
            <div key={card.key} className="card px-3 py-2.5">
              <div className="text-[11px] text-muted-foreground">{card.label}</div>
              <div className="mt-1 flex items-baseline gap-1.5">
                <span className="text-[18px] font-bold tabular-nums">{card.value}</span>
                {card.hint && (
                  <span className="font-mono text-[10px] text-muted-foreground">
                    {card.hint}
                  </span>
                )}
              </div>
            </div>
          ))}
          <button
            type="button"
            onClick={onJumpLive}
            className="card flex flex-col items-start px-3 py-2.5 text-left transition-colors hover:bg-accent/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <span className="text-[11px] text-muted-foreground">
              {t('etfShares.broadEtf.intraday.summary.liveAnomaly')}
            </span>
            <span className="mt-1 flex items-baseline gap-1.5">
              <span className="text-[18px] font-bold tabular-nums text-amber-700 dark:text-amber-400">
                {anomalyCount === null ? '—' : anomalyCount}
              </span>
              <span className="font-mono text-[10px] text-muted-foreground">
                {t('etfShares.broadEtf.intraday.summary.liveAnomalyHint')}
              </span>
            </span>
          </button>
        </div>

        <section className="card overflow-hidden">
          <div className="border-b border-border/60 px-4 py-3">
            <div className="text-[13px] font-semibold">
              {t('etfShares.intradayFlow.chart.indexTitle')}
            </div>
            <div className="mt-0.5 text-[11px] text-muted-foreground">
              {t('etfShares.intradayFlow.chart.indexHint')}
            </div>
          </div>
          <div className="px-1 pb-1 pt-2 md:px-2">
            <IndexLineChart indices={displayIndices} times={payload.times} />
          </div>
        </section>

        <section ref={volumeRef} className="card scroll-mt-32 md:scroll-mt-36 overflow-hidden">
          <div className="border-b border-border/60 px-4 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-[13px] font-semibold">
                {t('etfShares.intradayFlow.chart.volumeTitle')}
              </div>
              <div className="text-[11px] text-muted-foreground">
                {t('etfShares.intradayFlow.chart.threshold', {
                  ratio: summary.ratio_threshold,
                  excess: summary.excess_threshold_yi,
                })}
              </div>
            </div>
            <div className="mt-0.5 text-[11px] text-muted-foreground">
              {t('etfShares.broadEtf.intraday.volumeHint')}
            </div>
          </div>
          <div className="px-1 pb-1 pt-2 md:px-2">
            <VolumeBarsChart
              series={payload.series}
              clusters={payload.clusters}
              activeClusterRank={activeClusterRank}
              onSelectCluster={toggleFromChart}
            />
          </div>
        </section>

        <section className="card overflow-hidden">
          <div className="border-b border-border/60 px-4 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-[13px] font-semibold">
                {t('etfShares.intradayFlow.chart.attributionTitle')}
              </div>
              <div className="text-[11px] text-muted-foreground">
                {t('etfShares.intradayFlow.chart.threshold', {
                  ratio: summary.ratio_threshold,
                  excess: summary.excess_threshold_yi,
                })}
              </div>
            </div>
            <div className="mt-0.5 text-[11px] text-muted-foreground">
              {t('etfShares.intradayFlow.chart.attributionHint')}
            </div>
          </div>
          <AttributionPanel
            clusters={payload.clusters}
            attribution={payload.attribution}
            summary={summary}
            activeClusterRank={activeClusterRank}
            onToggleCluster={toggleFromList}
          />
        </section>

        <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[11px] text-muted-foreground/80">
          <p className="max-w-4xl">
            {t('etfShares.intradayFlow.caveat', {
              ratio: summary.ratio_threshold,
              excess: summary.excess_threshold_yi,
            })}
          </p>
          <div className="flex flex-col items-end gap-0.5 text-[10px] text-muted-foreground/70">
            <span>{t('etfShares.intradayFlow.sourcesTitle')}</span>
            <span>{t('etfShares.intradayFlow.sourceValue')}</span>
          </div>
        </div>
      </div>
    </section>
  )
}
