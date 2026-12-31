import { useCallback, useEffect, useId, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { LineChart, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { discoveryApi, type MarketBreadthPoint, type MarketBreadthSnapshot } from '@panwatch/api'
import { useMarketColors } from '@/hooks/use-market-colors'
import { marketColorWithAlpha } from '@/lib/market-colors'

const REFRESH_MS = 60_000
/** 分时曲线画布（与统计页曲线一致：固定 viewBox，按容器宽度等比缩放）。 */
const CHART_WIDTH = 880
const CHART_HEIGHT = 200
const CHART_PADDING = { top: 14, right: 64, bottom: 22, left: 44 }
/** 连续竞价时段（当日 0 点起的分钟数）：午休在横轴上折叠。 */
const MORNING_START = 9 * 60 + 30
const MORNING_END = 11 * 60 + 30
const AFTERNOON_START = 13 * 60
const AFTERNOON_END = 15 * 60
const TRADING_MINUTES = MORNING_END - MORNING_START + (AFTERNOON_END - AFTERNOON_START)
const X_TICKS = [
  { minute: MORNING_START, label: '09:30' },
  { minute: MORNING_END, label: '11:30 / 13:00' },
  { minute: AFTERNOON_END, label: '15:00' },
]
const Y_STEPS = [100, 200, 250, 500, 1000, 1500, 2000, 2500, 5000]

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

/** "HH:MM" → 当日分钟数；非法返回 NaN。 */
function minuteOf(time: string): number {
  const match = /^(\d{2}):(\d{2})$/.exec(time)
  if (!match) return Number.NaN
  return Number(match[1]) * 60 + Number(match[2])
}

/** 交易分钟 → 横轴位置（0..1）：上午 09:30–11:30 占左半，下午 13:00–15:00 占右半。 */
function xRatioOf(minute: number): number {
  if (minute <= MORNING_END) return (minute - MORNING_START) / TRADING_MINUTES
  return (MORNING_END - MORNING_START + (minute - AFTERNOON_START)) / TRADING_MINUTES
}

function yMaxOf(series: MarketBreadthPoint[]): number {
  const peak = Math.max(10, ...series.map((point) => Math.max(point.up, point.down)))
  const target = peak * 1.08
  const step = Y_STEPS.find((value) => value >= target / 2) ?? 5000
  return Math.max(step, Math.ceil(target / step) * step)
}

function buildPath(series: MarketBreadthPoint[], pick: (point: MarketBreadthPoint) => number, xOf: (minute: number) => number, yOf: (value: number) => number): string {
  let path = ''
  series.forEach((point, index) => {
    const minute = minuteOf(point.t)
    if (!Number.isFinite(minute)) return
    path += `${index === 0 || path === '' ? 'M' : 'L'}${xOf(minute).toFixed(1)},${yOf(pick(point)).toFixed(1)}`
  })
  return path
}

export default function MarketBreadthCard() {
  const { t, i18n } = useTranslation('configuration')
  const tr = t as unknown as (key: string, options?: Record<string, unknown>) => string
  const { palette } = useMarketColors()
  const requestIdRef = useRef(0)
  const [data, setData] = useState<MarketBreadthSnapshot | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)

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

  const series = useMemo(() => data?.series ?? [], [data])
  const gradientId = useId()
  const plotWidth = CHART_WIDTH - CHART_PADDING.left - CHART_PADDING.right
  const plotHeight = CHART_HEIGHT - CHART_PADDING.top - CHART_PADDING.bottom
  const yMax = useMemo(() => yMaxOf(series), [series])
  const xOf = (minute: number) => CHART_PADDING.left + xRatioOf(minute) * plotWidth
  const yOf = (value: number) => CHART_PADDING.top + plotHeight - (value / yMax) * plotHeight
  const yTicks = [0, yMax / 2, yMax]
  const upPath = useMemo(
    () => buildPath(series, (point) => point.up, xOf, yOf),
    [series, yMax], // eslint-disable-line react-hooks/exhaustive-deps
  )
  const downPath = useMemo(
    () => buildPath(series, (point) => point.down, xOf, yOf),
    [series, yMax], // eslint-disable-line react-hooks/exhaustive-deps
  )
  const upAreaPath = upPath
    ? `${upPath}L${xOf(minuteOf(series[series.length - 1].t)).toFixed(1)},${(CHART_PADDING.top + plotHeight).toFixed(1)}L${xOf(minuteOf(series[0].t)).toFixed(1)},${(CHART_PADDING.top + plotHeight).toFixed(1)}Z`
    : ''
  const downAreaPath = downPath
    ? `${downPath}L${xOf(minuteOf(series[series.length - 1].t)).toFixed(1)},${(CHART_PADDING.top + plotHeight).toFixed(1)}L${xOf(minuteOf(series[0].t)).toFixed(1)},${(CHART_PADDING.top + plotHeight).toFixed(1)}Z`
    : ''
  const last = series.length > 0 ? series[series.length - 1] : null
  const hovered = hoverIndex != null ? series[hoverIndex] ?? null : null

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (series.length === 0) return
    const rect = event.currentTarget.getBoundingClientRect()
    const ratio = ((event.clientX - rect.left) / rect.width) * CHART_WIDTH
    const targetX = ratio
    let nearest = 0
    let distance = Number.POSITIVE_INFINITY
    series.forEach((point, index) => {
      const minute = minuteOf(point.t)
      if (!Number.isFinite(minute)) return
      const delta = Math.abs(xOf(minute) - targetX)
      if (delta < distance) {
        distance = delta
        nearest = index
      }
    })
    setHoverIndex(nearest)
  }

  const total = data?.total ?? 0
  const language = i18n.resolvedLanguage || i18n.language
  const upShare = formatShare(data?.up ?? 0, total)
  const flatShare = formatShare(data?.flat ?? 0, total)
  const downShare = formatShare(data?.down ?? 0, total)
  const ratio = data && data.down > 0 ? (data.up / data.down).toFixed(2) : '--'

  const showEmpty = !data && !loading && !error
  const showError = error && !data && !loading
  const showLoading = loading && !data

  return (
    <section className="mb-3 rounded-xl border border-white/[0.06] bg-[#141414] px-3 py-2.5 text-[#d8d8d8] md:px-4">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <div className="flex min-w-0 items-center gap-1.5">
          <LineChart className="h-4 w-4 shrink-0 text-[#ff8a3d]" />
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
              <span className="inline-flex items-center gap-3">
                <span>{tr('dashboard.marketBreadth.trend')}</span>
                <span className="inline-flex items-center gap-1">
                  <span className="h-1.5 w-1.5 rounded-full" style={{ backgroundColor: palette.up.bright }} />
                  {tr('dashboard.marketBreadth.up')}
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="h-1.5 w-1.5 rounded-full" style={{ backgroundColor: palette.down.bright }} />
                  {tr('dashboard.marketBreadth.down')}
                </span>
              </span>
              <span className="font-mono tabular-nums text-[#c8c8c8]">
                {hovered
                  ? `${hovered.t} · ${tr('dashboard.marketBreadth.up')} ${hovered.up} · ${tr('dashboard.marketBreadth.down')} ${hovered.down} · ${tr('dashboard.marketBreadth.limitUp')} ${hovered.limit_up} · ${tr('dashboard.marketBreadth.limitDown')} ${hovered.limit_down}`
                  : tr('dashboard.marketBreadth.trendTip')}
              </span>
            </div>

            <div
              className="relative"
              onPointerMove={handlePointerMove}
              onPointerLeave={() => setHoverIndex(null)}
            >
              <svg
                viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
                className="w-full h-auto select-none"
                role="img"
                aria-label={tr('dashboard.marketBreadth.trend')}
              >
                <defs>
                  <linearGradient id={`${gradientId}-up`} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={marketColorWithAlpha(palette.up.bright, 0.2)} />
                    <stop offset="100%" stopColor={marketColorWithAlpha(palette.up.bright, 0.02)} />
                  </linearGradient>
                  <linearGradient id={`${gradientId}-down`} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={marketColorWithAlpha(palette.down.bright, 0.2)} />
                    <stop offset="100%" stopColor={marketColorWithAlpha(palette.down.bright, 0.02)} />
                  </linearGradient>
                </defs>
                {yTicks.map((tick) => (
                  <g key={tick}>
                    <line
                      x1={CHART_PADDING.left}
                      x2={CHART_WIDTH - CHART_PADDING.right}
                      y1={yOf(tick)}
                      y2={yOf(tick)}
                      stroke="#ffffff"
                      strokeOpacity={0.08}
                      strokeWidth={0.6}
                      strokeDasharray="2 4"
                    />
                    <text
                      x={CHART_PADDING.left - 8}
                      y={yOf(tick) + 3.5}
                      textAnchor="end"
                      fill="#7a7a7a"
                      fontSize={9}
                    >
                      {tick}
                    </text>
                  </g>
                ))}
                <line
                  x1={xOf(MORNING_END)}
                  x2={xOf(MORNING_END)}
                  y1={CHART_PADDING.top}
                  y2={CHART_PADDING.top + plotHeight}
                  stroke="#ffffff"
                  strokeOpacity={0.1}
                  strokeWidth={0.6}
                  strokeDasharray="2 4"
                />
                {X_TICKS.map((tick) => (
                  <text
                    key={tick.label}
                    x={xOf(tick.minute)}
                    y={CHART_HEIGHT - 6}
                    textAnchor={tick.minute === MORNING_START ? 'start' : tick.minute === AFTERNOON_END ? 'end' : 'middle'}
                    fill="#7a7a7a"
                    fontSize={9}
                  >
                    {tick.label}
                  </text>
                ))}
                {series.length > 1 && (
                  <>
                    <path d={upAreaPath} fill={`url(#${gradientId}-up)`} />
                    <path d={downAreaPath} fill={`url(#${gradientId}-down)`} />
                    <path d={upPath} fill="none" stroke={palette.up.bright} strokeWidth={1.6} strokeLinejoin="round" strokeLinecap="round" />
                    <path d={downPath} fill="none" stroke={palette.down.bright} strokeWidth={1.6} strokeLinejoin="round" strokeLinecap="round" />
                  </>
                )}
                {last && (
                  <>
                    <circle cx={xOf(minuteOf(last.t))} cy={yOf(last.up)} r={3} fill={palette.up.bright} />
                    <circle cx={xOf(minuteOf(last.t))} cy={yOf(last.down)} r={3} fill={palette.down.bright} />
                    <text x={xOf(minuteOf(last.t)) + 6} y={yOf(last.up) + 3} fill={palette.up.bright} fontSize={9}>
                      {last.up}
                    </text>
                    <text x={xOf(minuteOf(last.t)) + 6} y={yOf(last.down) + 3} fill={palette.down.bright} fontSize={9}>
                      {last.down}
                    </text>
                  </>
                )}
                {hovered && (
                  <>
                    <line
                      x1={xOf(minuteOf(hovered.t))}
                      x2={xOf(minuteOf(hovered.t))}
                      y1={CHART_PADDING.top}
                      y2={CHART_PADDING.top + plotHeight}
                      stroke="#ffffff"
                      strokeOpacity={0.35}
                      strokeWidth={0.8}
                    />
                    <circle cx={xOf(minuteOf(hovered.t))} cy={yOf(hovered.up)} r={3.2} fill="#141414" stroke={palette.up.bright} strokeWidth={1.5} />
                    <circle cx={xOf(minuteOf(hovered.t))} cy={yOf(hovered.down)} r={3.2} fill="#141414" stroke={palette.down.bright} strokeWidth={1.5} />
                  </>
                )}
                {series.length === 0 && (
                  <text
                    x={CHART_WIDTH / 2}
                    y={CHART_PADDING.top + plotHeight / 2}
                    textAnchor="middle"
                    fill="#7a7a7a"
                    fontSize={11}
                  >
                    {tr('dashboard.marketBreadth.trendEmpty')}
                  </text>
                )}
              </svg>
            </div>
          </>
        )
      )}
    </section>
  )
}
