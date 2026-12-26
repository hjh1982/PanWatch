import {
  useMemo,
  useState,
  type PointerEvent as ReactPointerEvent,
} from 'react'

interface TrendChartProps {
  dates: string[]
  values: Array<number | null>
  color: string
  filled?: boolean
  zeroBased?: boolean
  valueDigits?: number
  unit?: string
  emptyText: string
  missingText: string
  ariaLabel: string
}

const WIDTH = 900
const HEIGHT = 260
const PAD = { top: 22, right: 18, bottom: 28, left: 56 }

function axisDigits(range: number): number {
  if (range < 2) return 2
  if (range < 20) return 1
  return 0
}

function formatAxis(value: number, range: number): string {
  return value.toFixed(axisDigits(range))
}

export function TrendChart({
  dates,
  values,
  color,
  filled = false,
  zeroBased = false,
  valueDigits = 1,
  unit = '',
  emptyText,
  missingText,
  ariaLabel,
}: TrendChartProps) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)

  const geometry = useMemo(() => {
    if (dates.length === 0) return null
    const finite = values
      .map((value, index) => ({ value, index }))
      .filter(
        (item): item is { value: number; index: number } =>
          typeof item.value === 'number' && Number.isFinite(item.value),
      )
    if (finite.length === 0) return null
    const rawValues = finite.map((item) => item.value)
    let minV = Math.min(...rawValues)
    let maxV = Math.max(...rawValues)
    if (zeroBased) {
      minV = Math.min(0, minV)
      maxV = Math.max(0, maxV)
    }
    const span = maxV - minV || Math.max(1, Math.abs(maxV)) || 1
    const padding = span * 0.12
    if (zeroBased) {
      if (minV === 0) maxV += padding
      else if (maxV === 0) minV -= padding
      else {
        minV -= padding
        maxV += padding
      }
    } else {
      minV -= padding
      maxV += padding
    }
    const range = maxV - minV || 1
    const innerW = WIDTH - PAD.left - PAD.right
    const innerH = HEIGHT - PAD.top - PAD.bottom
    const xOfIndex = (index: number) =>
      dates.length === 1
        ? PAD.left + innerW / 2
        : PAD.left + (index / (dates.length - 1)) * innerW
    const yOf = (value: number) =>
      PAD.top + innerH - ((value - minV) / range) * innerH

    interface Point {
      x: number
      y: number
      value: number
      date: string
      index: number
    }
    const segments: Point[][] = []
    let current: Point[] = []
    values.forEach((value, index) => {
      if (typeof value !== 'number' || !Number.isFinite(value)) {
        if (current.length > 0) {
          segments.push(current)
          current = []
        }
        return
      }
      current.push({
        x: xOfIndex(index),
        y: yOf(value),
        value,
        date: dates[index],
        index,
      })
    })
    if (current.length > 0) segments.push(current)

    const linePath = segments
      .map((segment) =>
        segment
          .map(
            (point, idx) =>
              `${idx === 0 ? 'M' : 'L'}${point.x.toFixed(2)},${point.y.toFixed(2)}`,
          )
          .join(' '),
      )
      .join(' ')

    const baseValue = zeroBased ? 0 : minV
    const baseY = yOf(baseValue)
    const areaPath = segments
      .filter((segment) => segment.length > 0)
      .map((segment) => {
        const first = segment[0]
        const last = segment[segment.length - 1]
        const body = segment
          .map((point) => `L${point.x.toFixed(2)},${point.y.toFixed(2)}`)
          .join(' ')
        return `M${first.x.toFixed(2)},${baseY.toFixed(2)} ${body} L${last.x.toFixed(2)},${baseY.toFixed(2)} Z`
      })
      .join(' ')

    const ticks = Array.from({ length: 5 }, (_, index) => {
      const value = minV + (range * index) / 4
      return { value, y: yOf(value) }
    })

    const xTickIndexes = Array.from(
      new Set(
        [0, 0.25, 0.5, 0.75, 1].map((ratio) =>
          Math.round(ratio * (dates.length - 1)),
        ),
      ),
    )

    return {
      xOfIndex,
      yOf,
      linePath,
      areaPath,
      zeroY: yOf(0),
      ticks,
      range,
      xTickIndexes,
      hoverPoint:
        hoverIndex !== null && hoverIndex >= 0 && hoverIndex < values.length
          ? (() => {
              const value = values[hoverIndex]
              if (typeof value !== 'number' || !Number.isFinite(value)) return null
              return {
                x: xOfIndex(hoverIndex),
                y: yOf(value),
                value,
                date: dates[hoverIndex],
              }
            })()
          : null,
      hoverX:
        hoverIndex !== null && hoverIndex >= 0 && hoverIndex < dates.length
          ? xOfIndex(hoverIndex)
          : null,
    }
  }, [dates, values, zeroBased, hoverIndex])

  const handleMove = (event: ReactPointerEvent<SVGSVGElement>) => {
    if (dates.length === 0) return
    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width) return
    const x = ((event.clientX - rect.left) / rect.width) * WIDTH
    const innerW = WIDTH - PAD.left - PAD.right
    const ratio = Math.min(1, Math.max(0, (x - PAD.left) / innerW))
    setHoverIndex(
      dates.length === 1 ? 0 : Math.round(ratio * (dates.length - 1)),
    )
  }

  if (!geometry) {
    return (
      <div className="flex h-[180px] items-center justify-center px-4 text-[12px] text-muted-foreground">
        {emptyText}
      </div>
    )
  }

  const hoverDate =
    hoverIndex !== null && hoverIndex >= 0 && hoverIndex < dates.length
      ? dates[hoverIndex]
      : null
  const hoverValue =
    hoverIndex !== null && hoverIndex >= 0 && hoverIndex < values.length
      ? values[hoverIndex]
      : null
  const tooltipLeft =
    geometry.hoverX === null
      ? 50
      : Math.min(86, Math.max(14, (geometry.hoverX / WIDTH) * 100))

  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="h-auto w-full touch-none select-none"
        role="img"
        aria-label={ariaLabel}
        onPointerMove={handleMove}
        onPointerLeave={() => setHoverIndex(null)}
      >
        {geometry.ticks.map((tick) => (
          <g key={tick.value}>
            <line
              x1={PAD.left}
              x2={WIDTH - PAD.right}
              y1={tick.y}
              y2={tick.y}
              style={{ stroke: 'hsl(var(--border))' }}
              strokeWidth={1}
              strokeDasharray="3 3"
            />
            <text
              x={PAD.left - 6}
              y={tick.y + 3}
              textAnchor="end"
              fontSize={10}
              style={{ fill: 'hsl(var(--muted-foreground))' }}
            >
              {formatAxis(tick.value, geometry.range)}
            </text>
          </g>
        ))}
        {geometry.xTickIndexes.map((index) => {
          const x = geometry.xOfIndex(index)
          const anchor =
            index === 0
              ? 'start'
              : index === dates.length - 1
                ? 'end'
                : 'middle'
          return (
            <g key={index}>
              <line
                x1={x}
                x2={x}
                y1={PAD.top}
                y2={HEIGHT - PAD.bottom}
                style={{ stroke: 'hsl(var(--border))' }}
                strokeWidth={1}
                strokeDasharray="2 4"
                opacity={0.55}
              />
              <text
                x={x}
                y={HEIGHT - 8}
                textAnchor={anchor}
                fontSize={10}
                style={{ fill: 'hsl(var(--muted-foreground))' }}
              >
                {dates[index]?.slice(5) ?? ''}
              </text>
            </g>
          )
        })}
        {zeroBased && (
          <line
            x1={PAD.left}
            x2={WIDTH - PAD.right}
            y1={geometry.zeroY}
            y2={geometry.zeroY}
            style={{ stroke: 'hsl(var(--muted-foreground))' }}
            strokeWidth={1}
            opacity={0.6}
          />
        )}
        {filled && (
          <path d={geometry.areaPath} fill={color} opacity={0.14} stroke="none" />
        )}
        <path
          d={geometry.linePath}
          fill="none"
          stroke={color}
          strokeWidth={1.8}
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        {geometry.hoverX !== null && (
          <line
            x1={geometry.hoverX}
            x2={geometry.hoverX}
            y1={PAD.top}
            y2={HEIGHT - PAD.bottom}
            style={{ stroke: 'hsl(var(--foreground))' }}
            strokeWidth={1}
            opacity={0.4}
          />
        )}
        {geometry.hoverPoint && (
          <circle
            cx={geometry.hoverPoint.x}
            cy={geometry.hoverPoint.y}
            r={3.2}
            fill={color}
            stroke="hsl(var(--card))"
            strokeWidth={1.5}
          />
        )}
      </svg>
      {hoverDate && (
        <div
          className="pointer-events-none absolute top-2 z-10 min-w-[130px] -translate-x-1/2 rounded-lg border border-border bg-card/95 p-2 text-[11px] shadow-lg backdrop-blur"
          style={{ left: `${tooltipLeft}%` }}
        >
          <div className="mb-0.5 font-mono font-semibold">{hoverDate}</div>
          <div className="font-mono tabular-nums">
            {typeof hoverValue === 'number' && Number.isFinite(hoverValue)
              ? `${hoverValue.toFixed(valueDigits)}${unit ? ` ${unit}` : ''}`
              : missingText}
          </div>
        </div>
      )}
    </div>
  )
}
