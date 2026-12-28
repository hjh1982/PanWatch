import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { BarChart3, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { discoveryApi, type MarketBreadthBucket, type MarketBreadthSnapshot } from '@panwatch/api'
import { useMarketColors } from '@/hooks/use-market-colors'

const REFRESH_MS = 60_000
/** 柱状图区高度（px），与坐标标签一起构成卡片下半部分。 */
const CHART_HEIGHT = 168
/** 显示刻度文字的档位：两端涨跌停、平盘与 ±5/±10。 */
const TICK_PCTS = new Set([-11, -10, -5, 0, 5, 10, 11])

function formatClock(value: number | null | undefined, locale: string): string {
  if (!value) return '--'
  return new Intl.DateTimeFormat(locale, {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(new Date(value * 1000))
}

function formatShare(count: number, total: number): string {
  if (!total || total <= 0) return '0.0'
  return ((count / total) * 100).toFixed(1)
}

export default function MarketBreadthCard() {
  const { t, i18n } = useTranslation('configuration')
  const tr = t as unknown as (key: string, options?: Record<string, unknown>) => string
  const { palette } = useMarketColors()
  const requestIdRef = useRef(0)
  const [data, setData] = useState<MarketBreadthSnapshot | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [hovered, setHovered] = useState<number | null>(null)

  const load = useCallback(() => {
    const id = ++requestIdRef.current
    setLoading(true)
    discoveryApi
      .marketBreadth()
      .then((value) => {
        if (id !== requestIdRef.current) return
        setData(value)
        setError(false)
      })
      .catch(() => {
        if (id === requestIdRef.current) setError(true)
      })
      .finally(() => {
        if (id === requestIdRef.current) setLoading(false)
      })
  }, [])

  useEffect(() => {
    load()
    const timer = setInterval(() => {
      if (!document.hidden) load()
    }, REFRESH_MS)
    return () => {
      requestIdRef.current += 1
      clearInterval(timer)
    }
  }, [load])

  const buckets = useMemo(() => data?.buckets ?? [], [data])
  const maxCount = useMemo(
    () => Math.max(1, ...buckets.map((bucket) => bucket.count), data?.max_count ?? 0),
    [buckets, data?.max_count],
  )

  const bucketLabel = useCallback(
    (pct: number): string => {
      if (pct === 11) return tr('dashboard.marketBreadth.limitUp')
      if (pct === -11) return tr('dashboard.marketBreadth.limitDown')
      if (pct === 0) return tr('dashboard.marketBreadth.flat')
      return `${pct > 0 ? '+' : ''}${pct}%`
    },
    [tr],
  )

  const barColor = (pct: number): string =>
    pct > 0 ? palette.up.bright : pct < 0 ? palette.down.bright : palette.flat

  const total = data?.total ?? 0
  const language = i18n.resolvedLanguage || i18n.language
  const upShare = formatShare(data?.up ?? 0, total)
  const flatShare = formatShare(data?.flat ?? 0, total)
  const downShare = formatShare(data?.down ?? 0, total)
  const ratio = data && data.down > 0 ? (data.up / data.down).toFixed(2) : '--'
  const hoveredBucket: MarketBreadthBucket | null =
    hovered == null ? null : buckets.find((bucket) => bucket.pct === hovered) ?? null

  const showEmpty = !data && !loading && !error
  const showError = error && !data && !loading
  const showLoading = loading && !data

  return (
    <section className="mb-3 rounded-xl border border-white/[0.06] bg-[#141414] px-3 py-2.5 text-[#d8d8d8] md:px-4">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <div className="flex min-w-0 items-center gap-1.5">
          <BarChart3 className="h-4 w-4 shrink-0 text-[#ff8a3d]" />
          <h2 className="text-sm font-semibold text-[#e8e8e8]">
            {tr('dashboard.marketBreadth.title')}
          </h2>
          <span className="truncate text-[11px] text-[#8a8a8a]">
            {tr('dashboard.marketBreadth.hint')}
          </span>
        </div>
        <div className="ml-auto flex items-center gap-3 font-mono text-[10px] text-[#8a8a8a]">
          {data && (
            <span>{tr('dashboard.marketBreadth.asOf', { date: data.as_of })}</span>
          )}
          {data && <span className="hidden sm:inline">{tr('dashboard.marketBreadth.refreshed', { time: formatClock(data.updated_at, language) })}</span>}
          <button
            type="button"
            onClick={load}
            disabled={loading}
            className="inline-flex items-center gap-1 transition-colors hover:text-[#e8e8e8] disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
            {tr('dashboard.marketBreadth.refresh')}
          </button>
        </div>
      </header>

      {showLoading || showError || showEmpty ? (
        <div className="flex items-center justify-center gap-3 py-10 text-[11px] text-[#8a8a8a]">
          <span>
            {showLoading
              ? tr('dashboard.marketBreadth.loading')
              : tr('dashboard.marketBreadth.unavailable')}
          </span>
          {(showError || showEmpty) && (
            <button
              type="button"
              onClick={load}
              className="rounded border border-white/10 px-2 py-0.5 text-[#d8d8d8] transition-colors hover:bg-white/10"
            >
              {tr('dashboard.marketBreadth.retry')}
            </button>
          )}
        </div>
      ) : (
        data && (
          <>
            <div className="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-1 font-mono text-[11px] tabular-nums">
              <span className="text-[#9a9a9a]">
                {tr('dashboard.marketBreadth.up')}{' '}
                <b className="text-[14px]" style={{ color: palette.up.bright }}>{data.up}</b>{' '}
                <span className="text-[#6f6f6f]">{upShare}%</span>
              </span>
              <span className="text-[#9a9a9a]">
                {tr('dashboard.marketBreadth.flat')}{' '}
                <b className="text-[14px] text-[#c8c8c8]">{data.flat}</b>{' '}
                <span className="text-[#6f6f6f]">{flatShare}%</span>
              </span>
              <span className="text-[#9a9a9a]">
                {tr('dashboard.marketBreadth.down')}{' '}
                <b className="text-[14px]" style={{ color: palette.down.bright }}>{data.down}</b>{' '}
                <span className="text-[#6f6f6f]">{downShare}%</span>
              </span>
              <span className="hidden text-[#6f6f6f] sm:inline">|</span>
              <span className="text-[#9a9a9a]">
                {tr('dashboard.marketBreadth.limitUp')}{' '}
                <b style={{ color: palette.up.bright }}>{data.limit_up}</b>
              </span>
              <span className="text-[#9a9a9a]">
                {tr('dashboard.marketBreadth.limitDown')}{' '}
                <b style={{ color: palette.down.bright }}>{data.limit_down}</b>
              </span>
              <span className="text-[#9a9a9a]">
                {tr('dashboard.marketBreadth.upDownRatio', { ratio })}
              </span>
              <span className="ml-auto text-[#6f6f6f]">
                {tr('dashboard.marketBreadth.total')} {data.total}
              </span>
            </div>

            <div className="mt-1.5 flex h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
              <span style={{ width: `${upShare}%`, backgroundColor: palette.up.bright }} />
              <span style={{ width: `${flatShare}%`, backgroundColor: palette.flat }} />
              <span style={{ width: `${downShare}%`, backgroundColor: palette.down.bright }} />
            </div>

            <div className="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 text-[10px] text-[#8a8a8a]">
              <span>
                {tr('dashboard.marketBreadth.distribution')}
                <span className="ml-1.5 text-[#6f6f6f]">
                  {tr('dashboard.marketBreadth.maxBucket', { count: data.max_count })}
                </span>
              </span>
              <span className="font-mono tabular-nums text-[#c8c8c8]">
                {hoveredBucket
                  ? `${bucketLabel(hoveredBucket.pct)} · ${tr('dashboard.marketBreadth.countUnit', { count: hoveredBucket.count })} · ${tr('dashboard.marketBreadth.share', { share: formatShare(hoveredBucket.count, total) })}`
                  : tr('dashboard.marketBreadth.tip')}
              </span>
            </div>

            <div
              role="group"
              aria-label={tr('dashboard.marketBreadth.distribution')}
              className="mt-1 flex items-end gap-[2px]"
              style={{ height: CHART_HEIGHT }}
              onMouseLeave={() => setHovered(null)}
            >
              {buckets.map((bucket) => {
                const ratioHeight = Math.min(1, bucket.count / maxCount)
                const active = hovered === bucket.pct
                const dimmed = hovered != null && !active
                return (
                  <button
                    key={bucket.pct}
                    type="button"
                    onMouseEnter={() => setHovered(bucket.pct)}
                    onFocus={() => setHovered(bucket.pct)}
                    onBlur={() => setHovered(null)}
                    aria-label={`${bucketLabel(bucket.pct)} ${bucket.count}`}
                    title={`${bucketLabel(bucket.pct)} · ${bucket.count} · ${formatShare(bucket.count, total)}%`}
                    className="group flex h-full min-w-0 flex-1 flex-col justify-end focus:outline-none"
                  >
                    <span
                      className={`mb-0.5 hidden truncate text-center font-mono text-[9px] leading-none tabular-nums md:block ${
                        active ? 'text-[#f0f0f0]' : 'text-[#7a7a7a]'
                      }`}
                    >
                      {bucket.count > 0 ? bucket.count : ''}
                    </span>
                    <span
                      className="w-full rounded-t-[2px] transition-opacity"
                      style={{
                        height: `${Math.max(bucket.count > 0 ? 1.5 : 0, ratioHeight * 92)}%`,
                        backgroundColor: barColor(bucket.pct),
                        opacity: dimmed ? 0.45 : 1,
                      }}
                    />
                  </button>
                )
              })}
            </div>

            <div className="mt-0.5 flex justify-between font-mono text-[9px] leading-none text-[#7a7a7a] sm:hidden">
              <span>{tr('dashboard.marketBreadth.limitDown')}</span>
              <span>{tr('dashboard.marketBreadth.flat')}</span>
              <span>{tr('dashboard.marketBreadth.limitUp')}</span>
            </div>
            <div className="mt-0.5 hidden gap-[2px] font-mono text-[9px] leading-none text-[#7a7a7a] sm:flex">
              {buckets.map((bucket) => (
                <span
                  key={bucket.pct}
                  className={`min-w-0 flex-1 truncate text-center ${
                    TICK_PCTS.has(bucket.pct) ? '' : 'invisible'
                  }`}
                >
                  {bucketLabel(bucket.pct)}
                </span>
              ))}
            </div>
          </>
        )
      )}
    </section>
  )
}
