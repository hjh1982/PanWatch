import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from 'react'
import { useTranslation } from 'react-i18next'
import { Loader2, RefreshCw } from 'lucide-react'
import { fetchAPI } from '@panwatch/api/client'
import { Badge } from '@panwatch/base-ui/components/ui/badge'
import { Button } from '@panwatch/base-ui/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@panwatch/base-ui/components/ui/select'
import { marketSignTextClass } from '@/lib/market-colors'
import { formatTime } from '@/lib/utils'

interface FlowIndex {
  code: string
  name: string
  prev_close: number
  points: Array<[string, number]>
  last_change_pct: number
}

interface FlowSeriesPoint {
  time: string
  amount_yi: number
  baseline_yi: number
  ratio: number | null
  excess_yi: number
  qualified: boolean
}

interface FlowAttributionItem {
  category: string
  label: string
  share: number
  amount_yi: number
}

interface FlowCluster {
  rank: number
  label: string
  start: string
  end: string
  minutes: number
  amount_yi: number
  baseline_yi: number
  excess_yi: number
  peak_ratio: number
  peak_time: string
  net_excess_share: number
  attribution: FlowAttributionItem[]
}

interface FlowSummary {
  pool_size: number
  pool_available: number
  cluster_count: number
  total_clusters: number
  cluster_total_yi: number
  net_excess_yi: number
  cluster_share_of_net_excess: number
  ratio_threshold: number
  excess_threshold_yi: number
  baseline_days: number
}

interface FlowPayload {
  group: string
  date: string
  dates: string[]
  updated_at: string
  is_live: boolean
  times: string[]
  indices: FlowIndex[]
  series: FlowSeriesPoint[]
  clusters: FlowCluster[]
  attribution: FlowAttributionItem[]
  summary: FlowSummary
  missing_indices: Array<{ code: string; name: string }>
  missing_funds: string[]
}

const INDEX_COLORS: Record<string, string> = {
  '000001': '#2563eb',
  '000300': '#7c3aed',
  '000905': '#0ea5e9',
  '399006': '#db2777',
  '000852': '#f59e0b',
  '000688': '#14b8a6',
  '932000': '#64748b',
}

const CATEGORY_COLORS: Record<string, string> = {
  hs300: '#2563eb',
  a500: '#0ea5e9',
  cyb: '#db2777',
  kc50: '#14b8a6',
  zz1000: '#f59e0b',
  zz2000: '#64748b',
  zz500: '#8b5cf6',
  sz50: '#f97316',
}

const INDEX_NAME_KEYS = {
  '000001': 'etfShares.intradayFlow.indices.000001',
  '000300': 'etfShares.intradayFlow.indices.000300',
  '000905': 'etfShares.intradayFlow.indices.000905',
  '399006': 'etfShares.intradayFlow.indices.399006',
  '000852': 'etfShares.intradayFlow.indices.000852',
  '000688': 'etfShares.intradayFlow.indices.000688',
  '932000': 'etfShares.intradayFlow.indices.932000',
} as const

const CATEGORY_NAME_KEYS = {
  hs300: 'etfShares.intradayFlow.categories.hs300',
  a500: 'etfShares.intradayFlow.categories.a500',
  cyb: 'etfShares.intradayFlow.categories.cyb',
  kc50: 'etfShares.intradayFlow.categories.kc50',
  zz1000: 'etfShares.intradayFlow.categories.zz1000',
  zz2000: 'etfShares.intradayFlow.categories.zz2000',
  zz500: 'etfShares.intradayFlow.categories.zz500',
  sz50: 'etfShares.intradayFlow.categories.sz50',
} as const

const GOLD = '#d97706'
const GOLD_BRIGHT = '#f59e0b'
const GOLD_LIGHT = '#fbbf24'
const NEUTRAL_BAR = '#94a3b8'
const BASELINE_STROKE = '#64748b'
const AXIS_PREFERRED = ['09:30', '10:30', '11:30', '14:00', '15:00']

function axisTicks(times: string[]): Array<{ index: number; label: string }> {
  if (times.length === 0) return []
  if (times.length === 1) return [{ index: 0, label: times[0] }]
  const preferred = AXIS_PREFERRED.map((label) => {
    const index = times.indexOf(label)
    return index >= 0 ? { index, label } : null
  }).filter((item): item is { index: number; label: string } => item !== null)
  if (preferred.length >= 3) return preferred
  const count = Math.min(5, times.length)
  const seen = new Set<number>()
  const out: Array<{ index: number; label: string }> = []
  for (let step = 0; step < count; step += 1) {
    const index = Math.round((step * (times.length - 1)) / (count - 1))
    if (seen.has(index)) continue
    seen.add(index)
    out.push({ index, label: times[index] })
  }
  return out
}

function formatPct(value: number): string {
  const sign = value > 0 ? '+' : ''
  return `${sign}${value.toFixed(2)}%`
}

function colorForIndex(code: string): string {
  return INDEX_COLORS[code] ?? '#64748b'
}

function colorForCategory(category: string): string {
  return CATEGORY_COLORS[category] ?? '#64748b'
}

function IndexLineChart({ indices, times }: { indices: FlowIndex[]; times: string[] }) {
  const { t } = useTranslation('configuration')
  const [hiddenCodes, setHiddenCodes] = useState<string[]>([])
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)
  const width = 960
  const height = 300
  const pad = { top: 26, right: 20, bottom: 28, left: 56 }

  const allTimes = useMemo(() => {
    const union = new Set(times)
    for (const item of indices) {
      for (const [time] of item.points) union.add(time)
    }
    return Array.from(union).sort()
  }, [indices, times])

  const visible = useMemo(
    () => indices.filter((item) => !hiddenCodes.includes(item.code)),
    [indices, hiddenCodes],
  )

  const geometry = useMemo(() => {
    if (visible.length === 0 || allTimes.length < 2) return null
    const values = visible.flatMap((item) => item.points.map(([, value]) => value))
    const rawMin = Math.min(0, ...values)
    const rawMax = Math.max(0, ...values)
    const baseSpan = rawMax - rawMin || 0.1
    const padding = Math.max(baseSpan * 0.12, 0.05)
    const minV = rawMin - padding
    const maxV = rawMax + padding
    const range = maxV - minV || 1
    const innerW = width - pad.left - pad.right
    const innerH = height - pad.top - pad.bottom
    const xOfIndex = (index: number) =>
      pad.left + (index / (allTimes.length - 1)) * innerW
    const yOf = (value: number) =>
      pad.top + innerH - ((value - minV) / range) * innerH

    const lines = visible.map((item) => {
      const byTime = new Map(item.points)
      const coords: Array<{ x: number; y: number; value: number; time: string }> = []
      allTimes.forEach((time, index) => {
        const value = byTime.get(time)
        if (value === undefined) return
        coords.push({ x: xOfIndex(index), y: yOf(value), value, time })
      })
      const path = coords
        .map(
          (coord, index) =>
            `${index === 0 ? 'M' : 'L'}${coord.x.toFixed(2)},${coord.y.toFixed(2)}`,
        )
        .join(' ')
      return { item, byTime, coords, path, color: colorForIndex(item.code) }
    })

    interface ExtremePoint {
      name: string
      value: number
      time: string
      x: number
      y: number
    }
    let high: ExtremePoint | null = null
    let low: ExtremePoint | null = null
    for (const line of lines) {
      for (const coord of line.coords) {
        if (!high || coord.value > high.value) {
          high = {
            name: line.item.name,
            value: coord.value,
            time: coord.time,
            x: coord.x,
            y: coord.y,
          }
        }
        if (!low || coord.value < low.value) {
          low = {
            name: line.item.name,
            value: coord.value,
            time: coord.time,
            x: coord.x,
            y: coord.y,
          }
        }
      }
    }

    const ticks = Array.from({ length: 5 }, (_, index) => {
      const value = minV + (range * index) / 4
      return { value, y: yOf(value) }
    })
    return { lines, xOfIndex, high, low, ticks, zeroY: yOf(0) }
  }, [allTimes, pad.bottom, pad.left, pad.right, pad.top, visible])

  const hoverTime = hoverIndex === null ? null : allTimes[hoverIndex] ?? null
  const hoverRows =
    geometry && hoverTime
      ? geometry.lines
          .map((line) => {
            const value = line.byTime.get(hoverTime)
            if (value === undefined) return null
            return {
              code: line.item.code,
              name: line.item.name,
              value,
              color: line.color,
            }
          })
          .filter(
            (row): row is { code: string; name: string; value: number; color: string } =>
              row !== null,
          )
      : []
  const hoverX =
    geometry && hoverIndex !== null ? geometry.xOfIndex(hoverIndex) : null

  const handleMove = (event: ReactPointerEvent<SVGSVGElement>) => {
    if (!geometry || allTimes.length < 2) return
    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width) return
    const x = ((event.clientX - rect.left) / rect.width) * width
    const innerW = width - pad.left - pad.right
    const ratio = Math.min(1, Math.max(0, (x - pad.left) / innerW))
    setHoverIndex(Math.round(ratio * (allTimes.length - 1)))
  }

  if (indices.length === 0) {
    return (
      <div className="flex h-[180px] items-center justify-center px-4 text-[12px] text-muted-foreground">
        {t('etfShares.intradayFlow.noData')}
      </div>
    )
  }

  const ticks = axisTicks(allTimes)
  const tooltipLeft =
    hoverX === null ? 50 : Math.min(86, Math.max(14, (hoverX / width) * 100))

  return (
    <div>
      <div className="flex flex-wrap items-center gap-1.5 px-3 pt-3 md:px-4">
        {indices.map((item) => {
          const hidden = hiddenCodes.includes(item.code)
          const color = colorForIndex(item.code)
          return (
            <button
              key={item.code}
              type="button"
              aria-pressed={!hidden}
              onClick={() =>
                setHiddenCodes((current) =>
                  current.includes(item.code)
                    ? current.filter((code) => code !== item.code)
                    : [...current, item.code],
                )
              }
              className={`flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] transition-colors ${
                hidden
                  ? 'border-border/50 text-muted-foreground/50'
                  : 'border-border/70 text-foreground/80 hover:bg-accent/40'
              }`}
            >
              <span
                className="h-2 w-2 shrink-0 rounded-full"
                style={{ backgroundColor: hidden ? 'transparent' : color, border: `1px solid ${color}` }}
              />
              <span className={hidden ? 'line-through' : ''}>{item.name}</span>
              <span className={`font-mono text-[10px] ${marketSignTextClass(item.last_change_pct)}`}>
                {formatPct(item.last_change_pct)}
              </span>
            </button>
          )
        })}
      </div>
      <div className="relative">
        {!geometry ? (
          <div className="flex h-[180px] items-center justify-center text-[12px] text-muted-foreground">
            {t('etfShares.intradayFlow.noData')}
          </div>
        ) : (
          <>
            <svg
              viewBox={`0 0 ${width} ${height}`}
              className="h-auto w-full touch-none select-none"
              role="img"
              aria-label={t('etfShares.intradayFlow.chart.indexTitle')}
              onPointerMove={handleMove}
              onPointerLeave={() => setHoverIndex(null)}
            >
              {geometry.ticks.map((tick) => (
                <g key={tick.value}>
                  <line
                    x1={pad.left}
                    x2={width - pad.right}
                    y1={tick.y}
                    y2={tick.y}
                    style={{ stroke: 'hsl(var(--border))' }}
                    strokeWidth={1}
                    strokeDasharray="3 3"
                  />
                  <text
                    x={pad.left - 6}
                    y={tick.y + 3}
                    textAnchor="end"
                    fontSize={10}
                    style={{ fill: 'hsl(var(--muted-foreground))' }}
                  >
                    {formatPct(tick.value)}
                  </text>
                </g>
              ))}
              {ticks.map((tick) => {
                const x = geometry.xOfIndex(tick.index)
                const anchor =
                  tick.index === 0
                    ? 'start'
                    : tick.index === allTimes.length - 1
                      ? 'end'
                      : 'middle'
                return (
                  <g key={tick.label}>
                    <line
                      x1={x}
                      x2={x}
                      y1={pad.top}
                      y2={height - pad.bottom}
                      style={{ stroke: 'hsl(var(--border))' }}
                      strokeWidth={1}
                      strokeDasharray="2 4"
                      opacity={0.6}
                    />
                    <text
                      x={x}
                      y={height - 8}
                      textAnchor={anchor}
                      fontSize={10}
                      style={{ fill: 'hsl(var(--muted-foreground))' }}
                    >
                      {tick.label}
                    </text>
                  </g>
                )
              })}
              <line
                x1={pad.left}
                x2={width - pad.right}
                y1={geometry.zeroY}
                y2={geometry.zeroY}
                style={{ stroke: 'hsl(var(--muted-foreground))' }}
                strokeWidth={1}
                opacity={0.55}
              />
              {geometry.lines.map((line) => (
                <path
                  key={line.item.code}
                  d={line.path}
                  fill="none"
                  stroke={line.color}
                  strokeWidth={1.8}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  opacity={0.92}
                />
              ))}
              {geometry.high && (
                <g>
                  <circle
                    cx={geometry.high.x}
                    cy={geometry.high.y}
                    r={3}
                    fill="hsl(var(--card))"
                    stroke="hsl(var(--foreground))"
                    strokeWidth={1.5}
                  />
                  <text
                    x={geometry.high.x}
                    y={Math.max(pad.top - 10, geometry.high.y - 8)}
                    textAnchor={
                      geometry.high.x > width - 190
                        ? 'end'
                        : geometry.high.x < 160
                          ? 'start'
                          : 'middle'
                    }
                    fontSize={10}
                    style={{ fill: 'hsl(var(--muted-foreground))', paintOrder: 'stroke' }}
                    stroke="hsl(var(--card))"
                    strokeWidth={3}
                  >
                    {`${t('etfShares.intradayFlow.chart.high')} ${geometry.high.name} ${formatPct(geometry.high.value)} ${geometry.high.time}`}
                  </text>
                </g>
              )}
              {geometry.low && (
                <g>
                  <circle
                    cx={geometry.low.x}
                    cy={geometry.low.y}
                    r={3}
                    fill="hsl(var(--card))"
                    stroke="hsl(var(--foreground))"
                    strokeWidth={1.5}
                  />
                  <text
                    x={geometry.low.x}
                    y={Math.min(height - pad.bottom + 12, geometry.low.y + 15)}
                    textAnchor={
                      geometry.low.x > width - 190
                        ? 'end'
                        : geometry.low.x < 160
                          ? 'start'
                          : 'middle'
                    }
                    fontSize={10}
                    style={{ fill: 'hsl(var(--muted-foreground))', paintOrder: 'stroke' }}
                    stroke="hsl(var(--card))"
                    strokeWidth={3}
                  >
                    {`${t('etfShares.intradayFlow.chart.low')} ${geometry.low.name} ${formatPct(geometry.low.value)} ${geometry.low.time}`}
                  </text>
                </g>
              )}
              {hoverX !== null && (
                <g>
                  <line
                    x1={hoverX}
                    x2={hoverX}
                    y1={pad.top}
                    y2={height - pad.bottom}
                    style={{ stroke: 'hsl(var(--foreground))' }}
                    strokeWidth={1}
                    opacity={0.45}
                  />
                  {hoverRows.map((row) => {
                    const line = geometry.lines.find((item) => item.item.code === row.code)
                    const coord = line?.coords.find((item) => item.time === hoverTime)
                    if (!coord) return null
                    return (
                      <circle
                        key={row.code}
                        cx={coord.x}
                        cy={coord.y}
                        r={3.2}
                        fill={row.color}
                        stroke="hsl(var(--card))"
                        strokeWidth={1.5}
                      />
                    )
                  })}
                </g>
              )}
            </svg>
            {hoverTime && hoverRows.length > 0 && (
              <div
                className="pointer-events-none absolute top-2 z-10 min-w-[150px] -translate-x-1/2 rounded-lg border border-border bg-card/95 p-2 text-[11px] shadow-lg backdrop-blur"
                style={{ left: `${tooltipLeft}%` }}
              >
                <div className="mb-1 font-mono font-semibold">{hoverTime}</div>
                <div className="space-y-0.5">
                  {hoverRows.map((row) => (
                    <div key={row.code} className="flex items-center gap-2">
                      <span
                        className="h-2 w-2 shrink-0 rounded-full"
                        style={{ backgroundColor: row.color }}
                      />
                      <span className="min-w-0 flex-1 truncate">{row.name}</span>
                      <span className={`font-mono tabular-nums ${marketSignTextClass(row.value)}`}>
                        {formatPct(row.value)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}

function VolumeBarsChart({
  series,
  clusters,
  activeClusterRank,
}: {
  series: FlowSeriesPoint[]
  clusters: FlowCluster[]
  activeClusterRank: number | null
}) {
  const { t } = useTranslation('configuration')
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)
  const width = 960
  const height = 260
  const pad = { top: 24, right: 18, bottom: 28, left: 52 }
  const times = useMemo(() => series.map((item) => item.time), [series])

  const rankByTime = useMemo(() => {
    const map = new Map<string, number>()
    for (const cluster of clusters) {
      const start = times.indexOf(cluster.start)
      const end = times.indexOf(cluster.end)
      if (start < 0 || end < 0) {
        map.set(cluster.peak_time, cluster.rank)
        continue
      }
      for (let index = start; index <= end; index += 1) {
        map.set(times[index], cluster.rank)
      }
    }
    return map
  }, [clusters, times])

  const clusterByRank = useMemo(
    () => new Map(clusters.map((cluster) => [cluster.rank, cluster])),
    [clusters],
  )

  const geometry = useMemo(() => {
    if (series.length === 0) return null
    const maxValue = Math.max(
      1,
      ...series.map((item) => Math.max(item.amount_yi, item.baseline_yi)),
    )
    const yMax = maxValue * 1.18
    const innerW = width - pad.left - pad.right
    const innerH = height - pad.top - pad.bottom
    const xOfIndex = (index: number) =>
      series.length === 1
        ? pad.left + innerW / 2
        : pad.left + (index / (series.length - 1)) * innerW
    const yOf = (value: number) => pad.top + innerH - (value / yMax) * innerH
    const barWidth = Math.max(1.2, (innerW / Math.max(1, series.length)) * 0.72)
    const baselinePath = series
      .map(
        (item, index) =>
          `${index === 0 ? 'M' : 'L'}${xOfIndex(index).toFixed(2)},${yOf(item.baseline_yi).toFixed(2)}`,
      )
      .join(' ')
    const ticks = Array.from({ length: 5 }, (_, index) => {
      const value = (yMax * index) / 4
      return { value, y: yOf(value) }
    })
    return { yMax, xOfIndex, yOf, barWidth, baselinePath, ticks }
  }, [pad.bottom, pad.left, pad.right, pad.top, series])

  const activeRange = useMemo(() => {
    if (activeClusterRank === null) return null
    const cluster = clusterByRank.get(activeClusterRank)
    if (!cluster) return null
    const start = times.indexOf(cluster.start)
    const end = times.indexOf(cluster.end)
    if (start < 0 || end < 0) return null
    return { start, end }
  }, [activeClusterRank, clusterByRank, times])

  const handleMove = (event: ReactPointerEvent<SVGSVGElement>) => {
    if (!geometry || series.length === 0) return
    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width) return
    const x = ((event.clientX - rect.left) / rect.width) * width
    const innerW = width - pad.left - pad.right
    const ratio = Math.min(1, Math.max(0, (x - pad.left) / innerW))
    setHoverIndex(Math.round(ratio * (series.length - 1)))
  }

  if (series.length === 0 || !geometry) {
    return (
      <div className="flex h-[180px] items-center justify-center px-4 text-[12px] text-muted-foreground">
        {t('etfShares.intradayFlow.noData')}
      </div>
    )
  }

  const ticks = axisTicks(times)
  const hovered = hoverIndex === null ? null : series[hoverIndex] ?? null
  const hoveredRank = hovered ? rankByTime.get(hovered.time) : undefined
  const hoveredCluster = hoveredRank ? clusterByRank.get(hoveredRank) : undefined
  const hoverX =
    hovered && hoverIndex !== null ? geometry.xOfIndex(hoverIndex) : null
  const tooltipLeft =
    hoverX === null ? 50 : Math.min(86, Math.max(14, (hoverX / width) * 100))
  const yUnit = t('etfShares.intradayFlow.unitYi')

  return (
    <div className="relative">
      <div className="flex flex-wrap items-center gap-3 px-4 pt-3 text-[11px] text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: NEUTRAL_BAR }} />
          {t('etfShares.intradayFlow.chart.amount')}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: GOLD_BRIGHT }} />
          {t('etfShares.intradayFlow.chart.qualified')}
        </span>
        <span className="flex items-center gap-1.5">
          <span
            className="h-0 w-4 border-t border-dashed"
            style={{ borderColor: BASELINE_STROKE }}
          />
          {t('etfShares.intradayFlow.chart.baseline')}
        </span>
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-auto w-full touch-none select-none"
        role="img"
        aria-label={t('etfShares.intradayFlow.chart.volumeTitle')}
        onPointerMove={handleMove}
        onPointerLeave={() => setHoverIndex(null)}
      >
        {geometry.ticks.map((tick) => (
          <g key={tick.value}>
            <line
              x1={pad.left}
              x2={width - pad.right}
              y1={tick.y}
              y2={tick.y}
              style={{ stroke: 'hsl(var(--border))' }}
              strokeWidth={1}
              strokeDasharray="3 3"
            />
            <text
              x={pad.left - 6}
              y={tick.y + 3}
              textAnchor="end"
              fontSize={10}
              style={{ fill: 'hsl(var(--muted-foreground))' }}
            >
              {tick.value.toFixed(0)}
            </text>
          </g>
        ))}
        <text
          x={pad.left}
          y={12}
          fontSize={10}
          style={{ fill: 'hsl(var(--muted-foreground))' }}
        >
          {yUnit}
        </text>
        {ticks.map((tick) => {
          const x = geometry.xOfIndex(tick.index)
          const anchor =
            tick.index === 0
              ? 'start'
              : tick.index === times.length - 1
                ? 'end'
                : 'middle'
          return (
            <g key={tick.label}>
              <line
                x1={x}
                x2={x}
                y1={pad.top}
                y2={height - pad.bottom}
                style={{ stroke: 'hsl(var(--border))' }}
                strokeWidth={1}
                strokeDasharray="2 4"
                opacity={0.6}
              />
              <text
                x={x}
                y={height - 8}
                textAnchor={anchor}
                fontSize={10}
                style={{ fill: 'hsl(var(--muted-foreground))' }}
              >
                {tick.label}
              </text>
            </g>
          )
        })}
        {activeRange && (
          <rect
            x={geometry.xOfIndex(activeRange.start) - geometry.barWidth}
            y={pad.top}
            width={
              Math.max(
                geometry.barWidth,
                geometry.xOfIndex(activeRange.end) -
                  geometry.xOfIndex(activeRange.start) +
                  geometry.barWidth * 2,
              )
            }
            height={height - pad.top - pad.bottom}
            fill={GOLD}
            opacity={0.12}
          />
        )}
        {series.map((item, index) => {
          const x = geometry.xOfIndex(index)
          const y = geometry.yOf(item.amount_yi)
          const barHeight = Math.max(0, height - pad.bottom - y)
          const rank = rankByTime.get(item.time)
          const inActiveCluster =
            activeClusterRank !== null && rank === activeClusterRank
          const dimmed = activeClusterRank !== null && !inActiveCluster
          let fill = NEUTRAL_BAR
          let opacity = 0.62
          if (item.qualified) {
            fill = inActiveCluster ? GOLD : rank ? GOLD_BRIGHT : GOLD_LIGHT
            opacity = dimmed ? 0.35 : 0.95
          } else if (dimmed) {
            opacity = 0.25
          }
          return (
            <rect
              key={item.time}
              x={x - geometry.barWidth / 2}
              y={y}
              width={geometry.barWidth}
              height={barHeight}
              rx={geometry.barWidth > 3 ? 1 : 0}
              fill={fill}
              opacity={opacity}
            />
          )
        })}
        <path
          d={geometry.baselinePath}
          fill="none"
          stroke={BASELINE_STROKE}
          strokeWidth={1.5}
          strokeDasharray="4 3"
          opacity={0.9}
        />
        {clusters.map((cluster) => {
          const peakIndex = times.indexOf(cluster.peak_time)
          if (peakIndex < 0) return null
          const point = series[peakIndex]
          const x = geometry.xOfIndex(peakIndex)
          const y = Math.max(14, geometry.yOf(point.amount_yi) - 7)
          return (
            <text
              key={cluster.rank}
              x={x}
              y={y}
              textAnchor="middle"
              fontSize={13}
              fontWeight={700}
              fill={GOLD}
              stroke="hsl(var(--card))"
              strokeWidth={3}
              style={{ paintOrder: 'stroke' }}
            >
              {cluster.label}
            </text>
          )
        })}
        {hoverX !== null && (
          <line
            x1={hoverX}
            x2={hoverX}
            y1={pad.top}
            y2={height - pad.bottom}
            style={{ stroke: 'hsl(var(--foreground))' }}
            strokeWidth={1}
            opacity={0.45}
          />
        )}
      </svg>
      {hovered && (
        <div
          className="pointer-events-none absolute top-10 z-10 min-w-[170px] -translate-x-1/2 rounded-lg border border-border bg-card/95 p-2 text-[11px] shadow-lg backdrop-blur"
          style={{ left: `${tooltipLeft}%` }}
        >
          <div className="mb-1 flex items-center justify-between gap-3">
            <span className="font-mono font-semibold">{hovered.time}</span>
            {hoveredCluster && (
              <span className="font-semibold" style={{ color: GOLD }}>
                {`${hoveredCluster.label} ${t('etfShares.intradayFlow.chart.qualified')}`}
              </span>
            )}
          </div>
          <div className="space-y-0.5">
            <div className="flex justify-between gap-3">
              <span className="text-muted-foreground">{t('etfShares.intradayFlow.chart.amount')}</span>
              <span className="font-mono">
                {t('etfShares.intradayFlow.amountYi', { value: hovered.amount_yi.toFixed(2) })}
              </span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-muted-foreground">{t('etfShares.intradayFlow.chart.baseline')}</span>
              <span className="font-mono">
                {t('etfShares.intradayFlow.amountYi', { value: hovered.baseline_yi.toFixed(2) })}
              </span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-muted-foreground">{t('etfShares.intradayFlow.chart.ratio')}</span>
              <span className="font-mono">
                {hovered.ratio === null ? '--' : `${hovered.ratio.toFixed(2)}×`}
              </span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-muted-foreground">{t('etfShares.intradayFlow.chart.excess')}</span>
              <span className="font-mono">
                {t('etfShares.intradayFlow.amountYi', { value: hovered.excess_yi.toFixed(2) })}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function AttributionPanel({
  clusters,
  attribution,
  summary,
  activeClusterRank,
  onToggleCluster,
}: {
  clusters: FlowCluster[]
  attribution: FlowAttributionItem[]
  summary: FlowSummary
  activeClusterRank: number | null
  onToggleCluster: (rank: number) => void
}) {
  const { t } = useTranslation('configuration')
  const categoryName = (category: string, fallback: string) => {
    const key = CATEGORY_NAME_KEYS[category as keyof typeof CATEGORY_NAME_KEYS]
    return key ? t(key) : fallback
  }
  const maxExcess = Math.max(...clusters.map((cluster) => cluster.excess_yi), 0.01)
  return (
    <div className="space-y-4 p-3 md:p-4">
      <div className="card-subtle p-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="flex flex-wrap items-baseline gap-2">
            <span className="text-[12px] font-semibold">
              {t('etfShares.intradayFlow.chart.dayTotal')}
            </span>
            <span className="text-[18px] font-bold tabular-nums">
              {t('etfShares.intradayFlow.amountYi', {
                value: summary.cluster_total_yi.toFixed(1),
              })}
            </span>
          </div>
          <span className="text-[11px] text-muted-foreground">
            {`${t('etfShares.intradayFlow.chart.clusterShare')} ${summary.cluster_share_of_net_excess.toFixed(1)}%`}
          </span>
        </div>
        <div className="mt-2 flex h-3 w-full overflow-hidden rounded-full bg-accent/60">
          {attribution.map((item) => (
            <div
              key={item.category}
              style={{
                width: `${item.share}%`,
                backgroundColor: colorForCategory(item.category),
              }}
            />
          ))}
        </div>
        <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px]">
          {attribution.map((item) => (
            <span key={item.category} className="flex items-center gap-1.5">
              <span
                className="h-2 w-2 rounded-full"
                style={{ backgroundColor: colorForCategory(item.category) }}
              />
              <span>{categoryName(item.category, item.label)}</span>
              <span className="font-mono tabular-nums text-muted-foreground">
                {t('etfShares.intradayFlow.amountYi', { value: item.amount_yi.toFixed(1) })}
              </span>
              <span className="font-mono text-[10px] text-muted-foreground">
                {`${item.share.toFixed(0)}%`}
              </span>
            </span>
          ))}
        </div>
      </div>

      {clusters.length === 0 ? (
        <div className="flex h-[110px] items-center justify-center rounded-lg border border-dashed border-border px-4 text-center text-[12px] text-muted-foreground">
          {t('etfShares.intradayFlow.chart.noClusters')}
        </div>
      ) : (
        <>
          <div className="text-[10px] text-muted-foreground/80">
            {t('etfShares.intradayFlow.chart.clickHint')}
          </div>
          <div className="space-y-2">
            {clusters.map((cluster) => {
              const active = activeClusterRank === cluster.rank
              const range =
                cluster.start === cluster.end
                  ? cluster.start
                  : `${cluster.start}–${cluster.end}`
              return (
                <button
                  key={cluster.rank}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onToggleCluster(cluster.rank)}
                  className={`w-full rounded-lg border px-3 py-2 text-left transition-colors ${
                    active
                      ? 'border-amber-500/70 bg-amber-500/10'
                      : 'border-border/60 hover:bg-accent/40'
                  }`}
                >
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-amber-500/15 text-[13px] font-bold text-amber-700 dark:text-amber-400">
                      {cluster.label}
                    </span>
                    <span className="font-mono text-[12px] font-semibold">{range}</span>
                    <span className="text-[11px] text-muted-foreground">
                      {t('etfShares.intradayFlow.chart.minutes', { count: cluster.minutes })}
                    </span>
                    <span className="ml-auto text-[12px] font-semibold tabular-nums">
                      {t('etfShares.intradayFlow.chart.clusterExcess')}{' '}
                      {t('etfShares.intradayFlow.amountYi', {
                        value: cluster.excess_yi.toFixed(1),
                      })}
                    </span>
                    <span className="rounded bg-accent px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                      {`${t('etfShares.intradayFlow.chart.clusterPeak')} ${cluster.peak_ratio.toFixed(2)}×`}
                    </span>
                    <span className="font-mono text-[10px] text-muted-foreground">
                      {`${t('etfShares.intradayFlow.chart.clusterShare')} ${cluster.net_excess_share.toFixed(1)}%`}
                    </span>
                  </div>
                  <div className="mt-2 flex items-center gap-2">
                    <div className="h-2.5 min-w-0 flex-1 overflow-hidden rounded-full bg-accent/50">
                      <div
                        className="flex h-full"
                        style={{
                          width: `${Math.max(5, (cluster.excess_yi / maxExcess) * 100)}%`,
                        }}
                      >
                        {cluster.attribution.map((item) => (
                          <div
                            key={item.category}
                            style={{
                              width: `${item.share}%`,
                              backgroundColor: colorForCategory(item.category),
                            }}
                          />
                        ))}
                      </div>
                    </div>
                    <span className="w-[104px] shrink-0 text-right font-mono text-[10px] text-muted-foreground">
                      {`${t('etfShares.intradayFlow.chart.clusterAmount')} ${t('etfShares.intradayFlow.amountYi', {
                        value: cluster.amount_yi.toFixed(1),
                      })}`}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-[10px] text-muted-foreground">
                    {cluster.attribution.map((item) => (
                      <span key={item.category} className="flex items-center gap-1">
                        <span
                          className="h-1.5 w-1.5 rounded-full"
                          style={{ backgroundColor: colorForCategory(item.category) }}
                        />
                        <span>{categoryName(item.category, item.label)}</span>
                        <span className="font-mono tabular-nums">
                          {t('etfShares.intradayFlow.amountYi', { value: item.amount_yi.toFixed(1) })}
                        </span>
                        <span className="font-mono">{`${item.share.toFixed(0)}%`}</span>
                      </span>
                    ))}
                  </div>
                </button>
              )
            })}
          </div>
        </>
      )}
    </div>
  )
}

export function IntradayFlowMonitor({ refreshSignal = 0 }: { refreshSignal?: number }) {
  const { t } = useTranslation('configuration')
  const [payload, setPayload] = useState<FlowPayload | null>(null)
  const [requestedDate, setRequestedDate] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [activeClusterRank, setActiveClusterRank] = useState<number | null>(null)
  const forceNextRef = useRef(false)
  const handledSignal = useRef(0)

  useEffect(() => {
    if (refreshSignal <= handledSignal.current) return
    handledSignal.current = refreshSignal
    forceNextRef.current = true
    setReloadToken((current) => current + 1)
  }, [refreshSignal])

  useEffect(() => {
    let cancelled = false
    const force = forceNextRef.current
    forceNextRef.current = false
    setLoading(true)
    const params = new URLSearchParams()
    if (requestedDate) params.set('date', requestedDate)
    if (force) params.set('refresh', '1')
    const query = params.toString()
    fetchAPI<FlowPayload>(`/etf-shares/intraday-flow${query ? `?${query}` : ''}`, {
      timeoutMs: 90_000,
    })
      .then((data) => {
        if (cancelled) return
        setPayload(data)
        setError(null)
        setLoading(false)
        setActiveClusterRank(null)
        if (requestedDate && !data.dates.includes(requestedDate)) {
          setRequestedDate(data.date)
        }
      })
      .catch((err) => {
        if (cancelled) return
        setLoading(false)
        setError(
          err instanceof Error && err.message
            ? err.message
            : t('etfShares.intradayFlow.noData'),
        )
      })
    return () => {
      cancelled = true
    }
  }, [requestedDate, reloadToken, t])

  const live = Boolean(payload?.is_live)
  const payloadDate = payload?.date ?? ''
  useEffect(() => {
    if (!live) return
    if (requestedDate && requestedDate !== payloadDate) return
    const timer = window.setInterval(() => {
      setReloadToken((current) => current + 1)
    }, 30_000)
    return () => window.clearInterval(timer)
  }, [live, payloadDate, requestedDate])

  const handleRefresh = () => {
    forceNextRef.current = true
    setReloadToken((current) => current + 1)
  }

  const indexName = (code: string, fallback: string) => {
    const key = INDEX_NAME_KEYS[code as keyof typeof INDEX_NAME_KEYS]
    return key ? t(key) : fallback
  }

  if (!payload && loading) {
    return (
      <section className="card flex h-[320px] items-center justify-center gap-2 text-[13px] text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" />
        {t('etfShares.intradayFlow.loading')}
      </section>
    )
  }

  if (!payload) {
    return (
      <section className="card flex h-[320px] flex-col items-center justify-center gap-3 px-6 text-center">
        <p className="text-[13px] text-muted-foreground">
          {error ?? t('etfShares.intradayFlow.noData')}
        </p>
        <Button variant="outline" size="sm" onClick={handleRefresh}>
          <RefreshCw className="h-3.5 w-3.5" />
          {t('etfShares.intradayFlow.refresh')}
        </Button>
      </section>
    )
  }

  const summary = payload.summary
  const displayIndices = payload.indices.map((item) => ({
    ...item,
    name: indexName(item.code, item.name),
  }))
  const updatedTime = formatTime(payload.updated_at)
  const clusterCountText =
    summary.total_clusters > summary.cluster_count
      ? `${summary.cluster_count} / ${summary.total_clusters}`
      : String(summary.cluster_count)
  const summaryCards = [
    {
      label: t('etfShares.intradayFlow.summary.clusters'),
      value: clusterCountText,
      hint: `${summary.pool_available} / ${summary.pool_size}`,
    },
    {
      label: t('etfShares.intradayFlow.summary.clusterTotal'),
      value: t('etfShares.intradayFlow.amountYi', {
        value: summary.cluster_total_yi.toFixed(1),
      }),
    },
    {
      label: t('etfShares.intradayFlow.summary.netExcess'),
      value: t('etfShares.intradayFlow.amountYi', {
        value: summary.net_excess_yi.toFixed(1),
      }),
    },
    {
      label: t('etfShares.intradayFlow.summary.clusterShare'),
      value: `${summary.cluster_share_of_net_excess.toFixed(1)}%`,
      hint: t('etfShares.intradayFlow.summary.baselineDays', {
        days: summary.baseline_days,
      }),
    },
  ]

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[12px] font-medium text-muted-foreground">
            {t('etfShares.intradayFlow.dateLabel')}
          </span>
          <Select
            value={payload.date}
            onValueChange={(value) => setRequestedDate(value)}
            disabled={loading}
          >
            <SelectTrigger
              className="h-8 w-[142px] text-[12px]"
              aria-label={t('etfShares.intradayFlow.dateLabel')}
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {payload.dates.map((day) => (
                <SelectItem key={day} value={day}>
                  {day}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <span className="hidden text-[11px] text-muted-foreground sm:inline">
            {t('etfShares.intradayFlow.dateHint')}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {payload.is_live && (
            <Badge variant="secondary" className="text-[10px]">
              {t('etfShares.intradayFlow.live')}
            </Badge>
          )}
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.intradayFlow.updatedAt', { time: updatedTime || '--' })}
          </span>
          <Button
            variant="outline"
            size="sm"
            onClick={handleRefresh}
            disabled={loading}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            {loading
              ? t('etfShares.intradayFlow.refreshing')
              : t('etfShares.intradayFlow.refresh')}
          </Button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-border bg-accent/40 px-3 py-2 text-[12px] text-muted-foreground"
        >
          {error}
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
        <div className="grid grid-cols-2 gap-2.5 md:grid-cols-4">
          {summaryCards.map((card) => (
            <div key={card.label} className="card px-3 py-2.5">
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

        <section className="card overflow-hidden">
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
              {t('etfShares.intradayFlow.chart.volumeHint')}
            </div>
          </div>
          <div className="px-1 pb-1 pt-2 md:px-2">
            <VolumeBarsChart
              series={payload.series}
              clusters={payload.clusters}
              activeClusterRank={activeClusterRank}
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
            onToggleCluster={(rank) =>
              setActiveClusterRank((current) => (current === rank ? null : rank))
            }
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
    </div>
  )
}

export default IntradayFlowMonitor
