import { useMemo, useState } from 'react'
import { useMarketColors } from '@/hooks/use-market-colors'
import { marketColorWithAlpha, marketDirection, type MarketTone } from '@/lib/market-colors'
import { formatPct, formatTurnover } from './format'
import { packBubbles, VIEW_H, VIEW_W, type BubbleInput, type PositionedBubble } from './layout'

interface IndustryBubbleChartProps {
  nodes: BubbleInput[]
  selectedId?: string | null
  onSelect?: (id: string) => void
  className?: string
  /** mixed: 全部气泡一团; split: 上涨/下跌左右两列分组。 */
  mode?: 'mixed' | 'split'
  upTitle?: string
  downTitle?: string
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

/** 回弹式缓动:悬停/选中时轻微放大,带一点弹性过冲。 */
const SPRING_EASE = 'cubic-bezier(0.34, 1.56, 0.64, 1)'

const COL_W = VIEW_W / 2
const HEADER_H = 44
const BUBBLE_H = VIEW_H - HEADER_H

export function IndustryBubbleChart({ nodes, selectedId, onSelect, className, mode = 'mixed', upTitle, downTitle }: IndustryBubbleChartProps) {
  const { palette } = useMarketColors()
  const [hoverId, setHoverId] = useState<string | null>(null)

  const tones: Record<'up' | 'down' | 'flat', MarketTone> = {
    up: palette.up,
    down: palette.down,
    flat: { bright: palette.flat, gradientFrom: palette.flat, soft: palette.flat, border: palette.flat, text: palette.flat },
  }

  const toneFor = (pct: number | null): MarketTone => tones[marketDirection(pct)]

  const mixedBubbles = useMemo(() => packBubbles(nodes), [nodes])

  const { upBubbles, downBubbles } = useMemo(() => {
    const up = nodes.filter((n) => (n.changePct ?? 0) > 0)
    const down = nodes.filter((n) => (n.changePct ?? 0) <= 0)
    return {
      upBubbles: packBubbles(up, { viewW: COL_W, viewH: BUBBLE_H, centerX: COL_W / 2, centerY: BUBBLE_H / 2 }),
      downBubbles: packBubbles(down, { viewW: COL_W, viewH: BUBBLE_H, centerX: COL_W / 2, centerY: BUBBLE_H / 2 }),
    }
  }, [nodes])

  const renderBubble = (bubble: PositionedBubble, offsetX: number, offsetY: number) => {
    const dir = marketDirection(bubble.changePct)
    const tone = toneFor(bubble.changePct)
    const isSelected = selectedId === bubble.id
    const isHover = hoverId === bubble.id
    const interactive = Boolean(onSelect)
    const scale = isHover || isSelected ? 1.08 : 1
    const nFont = nameFontSize(bubble.r)
    const pFont = pctFontSize(bubble.r)
    const glowFilter = dir === 'up' ? 'url(#bubble-up-glow)' : 'url(#bubble-down-shadow)'

    return (
      <g
        key={bubble.id}
        transform={`translate(${bubble.x + offsetX}, ${bubble.y + offsetY}) scale(${scale})`}
        onMouseEnter={() => setHoverId(bubble.id)}
        onMouseLeave={() => setHoverId(null)}
        onClick={() => onSelect?.(bubble.id)}
        style={{ cursor: interactive ? 'pointer' : 'default', transition: `transform 220ms ${SPRING_EASE}` }}
      >
        <title>
          {`${bubble.name} · 成交额 ${formatTurnover(bubble.value)} · ${formatPct(bubble.changePct)}`}
        </title>
        {dir === 'up' && (
          <circle r={bubble.r * 1.28} className="bubble-up-halo" fill="url(#bubble-up-halo)" pointerEvents="none" />
        )}
        <circle
          r={bubble.r}
          fill={`url(#bubble-${dir})`}
          stroke={isSelected ? 'hsl(var(--primary))' : marketColorWithAlpha(tone.border, 0.7)}
          strokeWidth={isSelected ? 2.2 : 1.1}
          filter={glowFilter}
        />
        {/* 顶部高光,营造软胶/饱满的弹性观感 */}
        <ellipse
          cx={-bubble.r * 0.32}
          cy={-bubble.r * 0.38}
          rx={bubble.r * 0.3}
          ry={bubble.r * 0.17}
          fill="#ffffff"
          opacity={0.16}
          transform={`rotate(-25 ${-bubble.r * 0.32} ${-bubble.r * 0.38})`}
          pointerEvents="none"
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
        {(isHover || isSelected) && (
          <circle
            r={bubble.r + 2.5}
            fill="none"
            stroke={marketColorWithAlpha(tone.gradientFrom, 0.5)}
            strokeWidth={1}
            pointerEvents="none"
          />
        )}
      </g>
    )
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
            <radialGradient key={key} id={`bubble-${key}`} cx="35%" cy="28%" r="85%">
              <stop offset="0%" stopColor={tone.gradientFrom} stopOpacity="0.92" />
              <stop offset="100%" stopColor={tone.bright} stopOpacity="0.68" />
            </radialGradient>
          )
        })}
        <filter id="bubble-up-glow" x="-60%" y="-60%" width="220%" height="220%">
          <feDropShadow dx="0" dy="0" stdDeviation="6" floodColor={tones.up.gradientFrom} floodOpacity="0.55" />
          <feDropShadow dx="0" dy="3" stdDeviation="3" floodColor="rgba(0, 0, 0, 0.18)" />
        </filter>
        <filter id="bubble-down-shadow" x="-40%" y="-40%" width="180%" height="180%">
          <feDropShadow dx="0" dy="3" stdDeviation="4" floodColor="rgba(0, 0, 0, 0.22)" />
        </filter>
        <radialGradient id="bubble-up-halo" cx="50%" cy="50%" r="50%">
          <stop offset="68%" stopColor={tones.up.gradientFrom} stopOpacity="0.24" />
          <stop offset="100%" stopColor={tones.up.gradientFrom} stopOpacity="0" />
        </radialGradient>
      </defs>

      {mode === 'mixed' ? (
        mixedBubbles.map((bubble) => renderBubble(bubble, 0, 0))
      ) : (
        <>
          <text
            x={COL_W / 2}
            y={26}
            textAnchor="middle"
            dominantBaseline="middle"
            className="select-none"
            style={{ fontSize: 13, fontWeight: 700, fill: tones.down.text }}
          >
            {`${downTitle ?? ''} (${downBubbles.length})`}
          </text>
          <text
            x={COL_W + COL_W / 2}
            y={26}
            textAnchor="middle"
            dominantBaseline="middle"
            className="select-none"
            style={{ fontSize: 13, fontWeight: 700, fill: tones.up.text }}
          >
            {`${upTitle ?? ''} (${upBubbles.length})`}
          </text>
          {downBubbles.map((bubble) => renderBubble(bubble, 0, HEADER_H))}
          {upBubbles.map((bubble) => renderBubble(bubble, COL_W, HEADER_H))}
        </>
      )}
    </svg>
  )
}
