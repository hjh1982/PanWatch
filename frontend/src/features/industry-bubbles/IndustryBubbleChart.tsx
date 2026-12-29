import { useMemo, useState } from 'react'
import { useMarketColors } from '@/hooks/use-market-colors'
import { marketColorWithAlpha, marketDirection, type MarketTone } from '@/lib/market-colors'
import { formatPct, formatTurnover } from './format'
import { packBubbles, VIEW_H, VIEW_W, type BubbleInput } from './layout'

interface IndustryBubbleChartProps {
  nodes: BubbleInput[]
  selectedId?: string | null
  onSelect?: (id: string) => void
  className?: string
}

/** 字号随气泡半径缩放,并限制在可读区间内。 */
function nameFontSize(r: number): number {
  return Math.min(12, Math.max(8, Math.round(r * 0.32)))
}

function pctFontSize(r: number): number {
  return Math.min(11, Math.max(8, Math.round(r * 0.3)))
}

function truncateName(name: string, r: number): string {
  const maxChars = r >= 30 ? 5 : 4
  return name.length > maxChars ? `${name.slice(0, maxChars)}…` : name
}

export function IndustryBubbleChart({ nodes, selectedId, onSelect, className }: IndustryBubbleChartProps) {
  const { palette } = useMarketColors()
  const [hoverId, setHoverId] = useState<string | null>(null)

  const bubbles = useMemo(() => packBubbles(nodes), [nodes])

  const tones: Record<'up' | 'down' | 'flat', MarketTone> = {
    up: palette.up,
    down: palette.down,
    flat: { bright: palette.flat, gradientFrom: palette.flat, soft: palette.flat, border: palette.flat, text: palette.flat },
  }

  const toneFor = (pct: number | null): MarketTone => {
    const dir = marketDirection(pct)
    return tones[dir]
  }

  return (
    <svg
      viewBox={`0 0 ${VIEW_W} ${VIEW_H}`}
      className={`h-[62vh] w-full ${className ?? ''}`}
    >
      <defs>
        {(['up', 'down', 'flat'] as const).map((key) => {
          const tone = tones[key]
          return (
            <radialGradient key={key} id={`bubble-${key}`} cx="35%" cy="30%" r="85%">
              <stop offset="0%" stopColor={tone.gradientFrom} stopOpacity="0.95" />
              <stop offset="100%" stopColor={tone.bright} stopOpacity="0.7" />
            </radialGradient>
          )
        })}
        <filter id="bubble-shadow" x="-40%" y="-40%" width="180%" height="180%">
          <feDropShadow dx="0" dy="4" stdDeviation="5" floodColor="rgba(0, 0, 0, 0.35)" />
        </filter>
      </defs>

      {bubbles.map((bubble) => {
        const dir = marketDirection(bubble.changePct)
        const tone = toneFor(bubble.changePct)
        const isSelected = selectedId === bubble.id
        const isHover = hoverId === bubble.id
        const interactive = Boolean(onSelect)
        const scale = isHover || isSelected ? 1.06 : 1
        const nFont = nameFontSize(bubble.r)
        const pFont = pctFontSize(bubble.r)

        return (
          <g
            key={bubble.id}
            transform={`translate(${bubble.x}, ${bubble.y}) scale(${scale})`}
            onMouseEnter={() => setHoverId(bubble.id)}
            onMouseLeave={() => setHoverId(null)}
            onClick={() => onSelect?.(bubble.id)}
            style={{ cursor: interactive ? 'pointer' : 'default', transition: 'transform 160ms ease' }}
          >
            <title>
              {`${bubble.name} · 成交额 ${formatTurnover(bubble.value)} · ${formatPct(bubble.changePct)}`}
            </title>
            <circle
              r={bubble.r}
              fill={`url(#bubble-${dir})`}
              stroke={isSelected ? 'hsl(var(--primary))' : tone.border}
              strokeWidth={isSelected ? 2.5 : 1.5}
              filter="url(#bubble-shadow)"
            />
            <text
              y={-bubble.r * 0.2}
              textAnchor="middle"
              dominantBaseline="middle"
              className="select-none fill-foreground"
              style={{
                fontSize: nFont,
                fontWeight: 600,
                pointerEvents: 'none',
                stroke: 'hsl(var(--background))',
                strokeWidth: 2.5,
                paintOrder: 'stroke',
              }}
            >
              {truncateName(bubble.name, bubble.r)}
            </text>
            <text
              y={bubble.r * 0.28}
              textAnchor="middle"
              dominantBaseline="middle"
              className="select-none"
              style={{
                fontSize: pFont,
                fontWeight: 700,
                fill: tone.text,
                pointerEvents: 'none',
                stroke: 'hsl(var(--background))',
                strokeWidth: 2,
                paintOrder: 'stroke',
              }}
            >
              {formatPct(bubble.changePct)}
            </text>
            {isHover && (
              <circle
                r={bubble.r + 2}
                fill="none"
                stroke={marketColorWithAlpha(tone.gradientFrom, 0.5)}
                strokeWidth={1}
                pointerEvents="none"
              />
            )}
          </g>
        )
      })}
    </svg>
  )
}
