import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { MouseEvent as ReactMouseEvent } from 'react'
import { Activity, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type {
  AnomalyBoardDirection,
  AnomalyBoardGroup,
  AnomalyBoardSnapshot,
  AnomalyBoardStock,
} from '@panwatch/api'
import { discoveryApi } from '@panwatch/api'
import { useMarketColors } from '@/hooks/use-market-colors'
import { squarifyGroups } from '@/lib/treemap'
import type { MarketColorPalette, MarketTone } from '@/lib/market-colors'

/** 个股涨跌幅达到该值即用最深色，避免少数极端行情吃掉整条色阶。 */
const STOCK_FULL_COLOR_PCT = 4
/** 板块标题条按板块涨跌幅着色时的饱和阈值。 */
const BOARD_FULL_COLOR_PCT = 6
const PANEL_BG = '#141414'
const FLAT_TILE_BG = '#262626'
const HEADER_HEIGHT = 18
const GROUP_GAP = 2
const TOOLTIP_WIDTH = 320
const TOOLTIP_MARGIN = 10
/** 提示框固定区(板块摘要+个股摘要+列表头)高度，其余留给成分股列表。 */
const TOOLTIP_CHROME_HEIGHT = 300
const REFRESH_MS = 60_000
const LIMIT_OPTIONS = [12, 16, 24] as const
const DIRECTIONS: AnomalyBoardDirection[] = ['all', 'up', 'down']
const DEFAULT_DIRECTION: AnomalyBoardDirection = 'all'
const DEFAULT_LIMIT = 16

interface Props {
  onSelectStock: (symbol: string, market: string, name: string) => void
  heightClassName?: string
}

interface HoverTarget {
  group: AnomalyBoardGroup
  stock: AnomalyBoardStock
}

type SizeMode = 'cap' | 'amount'

function formatPct(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '--'
  return `${value > 0 ? '+' : ''}${value.toFixed(2)}%`
}

function formatPrice(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '--'
  return value.toFixed(2)
}

function formatDelta(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '--'
  return `${value > 0 ? '+' : ''}${value.toFixed(2)}`
}

function changeOf(item: { change_pct?: number | null }): number {
  const value = Number(item.change_pct)
  return Number.isFinite(value) ? value : Number.NaN
}

function positive(value: number | null | undefined): number {
  const n = Number(value)
  return Number.isFinite(n) && n > 0 ? n : 0
}

function stockValue(stock: AnomalyBoardStock, mode: SizeMode): number {
  if (mode === 'amount') return positive(stock.amount)
  return positive(stock.float_market_value) || positive(stock.total_market_value)
}

function boardValue(group: AnomalyBoardGroup, mode: SizeMode): number {
  const own = mode === 'amount'
    ? positive(group.amount)
    : positive(group.float_market_value) || positive(group.total_market_value)
  if (own > 0) return own
  return group.stocks.reduce((sum, stock) => sum + stockValue(stock, mode), 0)
}

function hexToRgb(hex: string): [number, number, number] | null {
  const match = /^#?([0-9a-f]{6})$/i.exec(hex)
  if (!match) return null
  const n = Number.parseInt(match[1], 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}

function mixHex(from: string, to: string, ratio: number): string {
  const a = hexToRgb(from)
  const b = hexToRgb(to)
  if (!a || !b) return to
  const channel = (x: number, y: number) => Math.round(x + (y - x) * ratio)
  return `rgb(${channel(a[0], b[0])}, ${channel(a[1], b[1])}, ${channel(a[2], b[2])})`
}

/** 深色底上用暗红/暗绿铺色，涨跌越深颜色越亮。 */
function tileColors(pct: number, palette: MarketColorPalette): { background: string; color: string } {
  if (!Number.isFinite(pct) || Math.abs(pct) < 0.05) {
    return { background: FLAT_TILE_BG, color: 'rgba(235, 235, 235, 0.55)' }
  }
  const tone: MarketTone = pct > 0 ? palette.up : palette.down
  const strength = Math.min(Math.abs(pct) / STOCK_FULL_COLOR_PCT, 1)
  return { background: mixHex(PANEL_BG, tone.bright, 0.32 + strength * 0.6), color: '#f5f5f5' }
}

/** 板块标题条底色：按板块自身涨跌幅淡着色，让异动板块在整图里更醒目。 */
function boardHeaderBg(pct: number, palette: MarketColorPalette): string {
  if (!Number.isFinite(pct) || Math.abs(pct) < 0.05) return 'rgba(255, 255, 255, 0.05)'
  const tone: MarketTone = pct > 0 ? palette.up : palette.down
  const strength = Math.min(Math.abs(pct) / BOARD_FULL_COLOR_PCT, 1)
  return mixHex(PANEL_BG, tone.bright, 0.14 + strength * 0.34)
}

export default function AnomalyBoardMap({
  onSelectStock,
  heightClassName = 'h-[300px] w-full md:h-[420px]',
}: Props) {
  const { t, i18n } = useTranslation('configuration')
  const tr = t as unknown as (key: string, options?: Record<string, unknown>) => string
  const { palette } = useMarketColors()
  const containerRef = useRef<HTMLDivElement>(null)
  const tooltipRef = useRef<HTMLDivElement>(null)
  const pointerRef = useRef({ x: 0, y: 0 })
  const hideTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const requestIdRef = useRef(0)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [viewport, setViewport] = useState(() => ({ width: window.innerWidth, height: window.innerHeight }))
  const [direction, setDirection] = useState<AnomalyBoardDirection>(DEFAULT_DIRECTION)
  const [limit, setLimit] = useState<number>(DEFAULT_LIMIT)
  const [sizeMode, setSizeMode] = useState<SizeMode>('cap')
  const [data, setData] = useState<AnomalyBoardSnapshot | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [hover, setHover] = useState<HoverTarget | null>(null)
  const [sortDesc, setSortDesc] = useState(true)
  const listRef = useRef<HTMLDivElement>(null)

  const load = useCallback(() => {
    const id = ++requestIdRef.current
    setLoading(true)
    discoveryApi
      .anomalyBoards({ direction, limit })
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
  }, [direction, limit])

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

  const cancelHide = () => {
    if (hideTimerRef.current) {
      clearTimeout(hideTimerRef.current)
      hideTimerRef.current = null
    }
  }

  const scheduleHide = () => {
    cancelHide()
    hideTimerRef.current = setTimeout(() => setHover(null), 140)
  }

  useEffect(() => cancelHide, [])

  // 数据刷新后旧的悬停对象可能已不在图里，直接收起提示。
  useEffect(() => {
    setHover(null)
  }, [data])

  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const measure = () => setSize({ width: el.clientWidth, height: el.clientHeight })
    measure()
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', measure)
      return () => window.removeEventListener('resize', measure)
    }
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const trackPointer = (event: ReactMouseEvent<HTMLElement>) => {
    pointerRef.current = { x: event.clientX, y: event.clientY }
  }

  const placeTooltip = () => {
    const tip = tooltipRef.current
    if (!tip) return
    const width = tip.offsetWidth || TOOLTIP_WIDTH
    const height = tip.offsetHeight || 240
    const { x, y } = pointerRef.current
    const left = Math.min(
      Math.max(TOOLTIP_MARGIN, x + 16),
      Math.max(TOOLTIP_MARGIN, window.innerWidth - width - TOOLTIP_MARGIN),
    )
    const top = y + height + 20 > window.innerHeight
      ? Math.max(TOOLTIP_MARGIN, y - height - 14)
      : y + 16
    tip.style.transform = `translate3d(${left}px, ${top}px, 0)`
  }

  useLayoutEffect(() => {
    if (hover) placeTooltip()
  }, [hover, viewport])

  useEffect(() => {
    const onResize = () => setViewport({ width: window.innerWidth, height: window.innerHeight })
    const onScroll = () => setHover(null)
    window.addEventListener('resize', onResize)
    window.addEventListener('scroll', onScroll)
    return () => {
      window.removeEventListener('resize', onResize)
      window.removeEventListener('scroll', onScroll)
    }
  }, [])

  const groups = useMemo(
    () => (data?.groups || [])
      .map((group) => {
        // 行情源偶有同板块重复代码，按 symbol 去重，避免树图/列表 key 冲突。
        const seen = new Set<string>()
        const stocks = group.stocks.filter((stock) => {
          if (!stock.symbol || seen.has(stock.symbol)) return false
          seen.add(stock.symbol)
          return true
        })
        return { ...group, stocks }
      })
      .filter((group) => group.stocks.length > 0),
    [data],
  )
  const stats = data?.stats
  const language = i18n.resolvedLanguage || i18n.language

  const formatCompact = (value: number | null | undefined): string => {
    if (value == null || !Number.isFinite(value)) return '--'
    return new Intl.NumberFormat(language, { notation: 'compact', maximumFractionDigits: 2 }).format(value)
  }

  const formatTime = (value: number | null | undefined): string => {
    if (!value) return '--'
    return new Intl.DateTimeFormat(language, {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(value * 1000))
  }

  const layout = useMemo(
    () =>
      squarifyGroups(
        groups
          .map((group) => ({
            key: group.code,
            value: boardValue(group, sizeMode),
            entries: group.stocks
              .map((stock) => ({ key: stock.symbol, value: stockValue(stock, sizeMode) }))
              .filter((entry) => entry.value > 0),
          }))
          .filter((group) => group.value > 0 && group.entries.length > 0),
        size.width,
        size.height,
        { gap: GROUP_GAP, headerHeight: HEADER_HEIGHT },
      ),
    [groups, size.width, size.height, sizeMode],
  )

  const groupMeta = useMemo(() => new Map(groups.map((group) => [group.code, group])), [groups])
  const stockIndex = useMemo(() => {
    const map = new Map<string, Map<string, AnomalyBoardStock>>()
    for (const group of groups) {
      map.set(group.code, new Map(group.stocks.map((stock) => [stock.symbol, stock])))
    }
    return map
  }, [groups])
  const tilesByGroup = useMemo(() => {
    const map = new Map<string, typeof layout.tiles>()
    for (const tile of layout.tiles) {
      const list = map.get(tile.group)
      if (list) list.push(tile)
      else map.set(tile.group, [tile])
    }
    return map
  }, [layout.tiles])

  const hoverGroup = hover?.group || null
  const hoverStock = hover?.stock || null
  const hoverCode = hoverGroup?.code || null

  const sortedStocks = useMemo(() => {
    const list = hoverGroup?.stocks || []
    return list.slice().sort((a, b) => {
      const av = changeOf(a)
      const bv = changeOf(b)
      const aOk = Number.isFinite(av)
      const bOk = Number.isFinite(bv)
      if (aOk !== bOk) return aOk ? -1 : 1
      if (!aOk) return stockValue(b, sizeMode) - stockValue(a, sizeMode)
      const diff = sortDesc ? bv - av : av - bv
      return diff !== 0 ? diff : stockValue(b, sizeMode) - stockValue(a, sizeMode)
    })
  }, [hoverGroup, sortDesc, sizeMode])

  useLayoutEffect(() => {
    if (listRef.current) listRef.current.scrollTop = 0
  }, [hoverCode, sortDesc])

  const tooltipWidth = Math.max(264, Math.min(TOOLTIP_WIDTH, viewport.width - TOOLTIP_MARGIN * 2))
  const tooltipListHeight = Math.max(120, viewport.height - TOOLTIP_CHROME_HEIGHT)

  const changeColor = (change: number | null | undefined) =>
    change == null || !Number.isFinite(change)
      ? '#9a9a9a'
      : change > 0
        ? palette.up.bright
        : palette.down.bright

  const directionLabel = (value: AnomalyBoardDirection): string => {
    if (value === 'up') return tr('dashboard.marketCloud.directionUp')
    if (value === 'down') return tr('dashboard.marketCloud.directionDown')
    return tr('dashboard.marketCloud.directionAll')
  }

  const showLoadingText = loading && !data
  const showError = error && !data && !loading
  const showEmpty = !!data && groups.length === 0 && !loading

  return (
    <div className="relative mb-3 flex h-full w-full flex-col overflow-hidden rounded-xl border border-white/[0.06] bg-[#141414] text-[#e8e8e8] shadow-sm">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-white/[0.06] px-3 py-2 md:px-4">
        <div className="flex min-w-0 items-center gap-1.5">
          <Activity className="h-4 w-4 text-[#ff8a3d]" />
          <h2 className="text-sm font-semibold">{tr('dashboard.marketCloud.title')}</h2>
          <span className="truncate text-[11px] text-[#8f8f8f]">{tr('dashboard.marketCloud.hint')}</span>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10px] text-[#9a9a9a]">
          {stats && (
            <>
              <span className="hidden sm:inline">
                {tr('dashboard.marketCloud.candidates', {
                  matched: stats.matched,
                  selected: stats.selected,
                })}
              </span>
              {direction === 'all' && (
                <span className="hidden md:inline">
                  {tr('dashboard.marketCloud.breadthSummary', {
                    up: stats.up_boards,
                    down: stats.down_boards,
                  })}
                </span>
              )}
            </>
          )}
          <span
            role="group"
            aria-label={tr('dashboard.marketCloud.direction')}
            className="flex items-center rounded-md bg-white/[0.06] p-0.5"
          >
            {DIRECTIONS.map((value) => (
              <button
                key={value}
                type="button"
                aria-pressed={direction === value}
                onClick={() => setDirection(value)}
                className={`rounded px-1.5 py-0.5 transition-colors ${
                  direction === value
                    ? 'bg-white/15 text-[#f0f0f0]'
                    : 'text-[#8f8f8f] hover:text-[#d0d0d0]'
                }`}
              >
                {directionLabel(value)}
              </button>
            ))}
          </span>
          <span
            role="group"
            aria-label={tr('dashboard.marketCloud.boardLimit')}
            className="flex items-center rounded-md bg-white/[0.06] p-0.5"
          >
            {LIMIT_OPTIONS.map((value) => (
              <button
                key={value}
                type="button"
                aria-pressed={limit === value}
                onClick={() => setLimit(value)}
                className={`rounded px-1.5 py-0.5 transition-colors ${
                  limit === value
                    ? 'bg-white/15 text-[#f0f0f0]'
                    : 'text-[#8f8f8f] hover:text-[#d0d0d0]'
                }`}
              >
                {value}
              </button>
            ))}
          </span>
          <span
            role="group"
            aria-label={tr('dashboard.marketCloud.sizeMode')}
            className="flex items-center rounded-md bg-white/[0.06] p-0.5"
          >
            {(
              [
                ['cap', tr('dashboard.marketCloud.marketValue')],
                ['amount', tr('dashboard.marketCloud.amount')],
              ] as const
            ).map(([mode, label]) => (
              <button
                key={mode}
                type="button"
                aria-pressed={sizeMode === mode}
                onClick={() => setSizeMode(mode)}
                className={`rounded px-1.5 py-0.5 transition-colors ${
                  sizeMode === mode
                    ? 'bg-white/15 text-[#f0f0f0]'
                    : 'text-[#8f8f8f] hover:text-[#d0d0d0]'
                }`}
              >
                {label}
              </button>
            ))}
          </span>
          <button
            type="button"
            onClick={load}
            disabled={loading}
            aria-label={tr('dashboard.marketCloud.refresh')}
            title={tr('dashboard.marketCloud.refresh')}
            className="inline-flex items-center gap-1 rounded px-1 py-0.5 transition-colors hover:bg-white/10 hover:text-[#e8e8e8] disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
            <span className="hidden sm:inline">{tr('dashboard.marketCloud.refresh')}</span>
          </button>
        </div>
      </div>

      <div ref={containerRef} className={`relative w-full ${heightClassName}`}>
        {groups.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 px-4 text-center text-[12px] text-[#8f8f8f]">
            <span>
              {showLoadingText
                ? tr('dashboard.marketCloud.loading')
                : showError
                  ? tr('dashboard.marketCloud.unavailable')
                  : showEmpty
                    ? tr('dashboard.marketCloud.empty')
                    : tr('dashboard.marketCloud.empty')}
            </span>
            {showError && (
              <button
                type="button"
                onClick={load}
                className="rounded border border-white/10 px-2 py-0.5 text-[11px] text-[#d8d8d8] transition-colors hover:bg-white/10"
              >
                {tr('dashboard.marketCloud.retry')}
              </button>
            )}
          </div>
        ) : (
          <div className="h-full w-full" style={{ opacity: loading && data ? 0.7 : 1 }}>
            {layout.groups.map((rect) => {
              const meta = groupMeta.get(rect.key)
              if (!meta) return null
              const tiles = tilesByGroup.get(rect.key) || []
              const stocks = stockIndex.get(rect.key)
              const active = hoverCode === rect.key
              const showPct = rect.width >= 96
              const showBreadth = rect.width >= 150
              const showScore = rect.width >= 86
              return (
                <div
                  key={rect.key}
                  className="absolute overflow-hidden bg-white/[0.02]"
                  style={{
                    left: rect.x,
                    top: rect.y,
                    width: rect.width,
                    height: rect.height,
                    boxShadow: active
                      ? 'inset 0 0 0 2px #ffd614'
                      : 'inset 0 0 0 1px rgba(255, 255, 255, 0.05)',
                  }}
                >
                  {rect.headerHeight > 0 && (
                    <div
                      className={`flex items-center gap-1 overflow-hidden border-b border-white/[0.06] px-1 ${
                        active ? 'brightness-125' : ''
                      }`}
                      style={{
                        height: rect.headerHeight,
                        backgroundColor: boardHeaderBg(changeOf(meta), palette),
                      }}
                    >
                      <span className="min-w-0 flex-1 truncate text-[10px] font-medium text-[#f5f5f5]">
                        {meta.name}
                      </span>
                      {showScore && (
                        <span
                          className="shrink-0 rounded bg-black/30 px-1 font-mono text-[9px] leading-[13px] text-[#ffd614]"
                          title={tr('dashboard.marketCloud.scoreFormula')}
                        >
                          {tr('dashboard.marketCloud.scoreValue', { score: Math.round(meta.score) })}
                        </span>
                      )}
                      {showBreadth && (
                        <span className="shrink-0 font-mono text-[9px] text-[#e6e6e6]/80">
                          {tr('dashboard.marketCloud.groupBreadth', { up: meta.up, down: meta.down })}
                        </span>
                      )}
                      {showPct && (
                        <span className="shrink-0 font-mono text-[10px]" style={{ color: changeColor(changeOf(meta)) }}>
                          {formatPct(changeOf(meta))}
                        </span>
                      )}
                    </div>
                  )}

                  {tiles.map((tile) => {
                    const stock = stocks?.get(tile.key)
                    if (!stock || !meta) return null
                    const pct = changeOf(stock)
                    const colors = tileColors(pct, palette)
                    const width = Math.max(1, tile.width - 1)
                    const height = Math.max(1, tile.height - 1)
                    const showName = width >= 40 && height >= 16
                    const showTilePct = width >= 44 && height >= 28
                    const roomy = width >= 110 && height >= 60
                    const medium = width >= 72 && height >= 34
                    return (
                      <button
                        key={tile.key}
                        type="button"
                        onClick={() => onSelectStock(stock.symbol, stock.market || 'CN', stock.name)}
                        onMouseEnter={(event) => {
                          cancelHide()
                          trackPointer(event)
                          setHover({ group: meta, stock })
                        }}
                        onMouseMove={(event) => {
                          trackPointer(event)
                          placeTooltip()
                        }}
                        onMouseLeave={scheduleHide}
                        aria-label={`${meta.name} ${stock.name} ${formatPct(pct)}`}
                        className="absolute overflow-hidden px-1 text-left transition-[filter] hover:z-10 hover:brightness-125 focus:z-10 focus:outline-none focus-visible:ring-1 focus-visible:ring-[#ff8a3d]"
                        style={{
                          left: tile.x - rect.x,
                          top: tile.y - rect.y,
                          width,
                          height,
                          backgroundColor: colors.background,
                          color: colors.color,
                          outline: active ? '1px solid rgba(255, 214, 20, 0.85)' : undefined,
                          outlineOffset: active ? -1 : undefined,
                        }}
                      >
                        {showName && (
                          <span
                            className="block truncate font-medium leading-tight"
                            style={{ fontSize: roomy ? 13 : medium ? 11 : 9.5 }}
                          >
                            {stock.name}
                          </span>
                        )}
                        {showTilePct && (
                          <span
                            className="block truncate font-mono leading-tight opacity-80"
                            style={{ fontSize: roomy ? 11 : medium ? 9.5 : 8.5 }}
                          >
                            {formatPct(pct)}
                          </span>
                        )}
                      </button>
                    )
                  })}
                </div>
              )
            })}
          </div>
        )}

        {hoverGroup && hoverStock && createPortal(
          <div
            ref={tooltipRef}
            role="tooltip"
            onMouseEnter={cancelHide}
            onMouseLeave={scheduleHide}
            className="scrollbar pointer-events-auto fixed left-0 top-0 z-[70] overflow-hidden rounded-xl border border-white/10 bg-[#1c1c1c] text-[#e8e8e8] shadow-2xl ring-1 ring-black/50"
            style={{ width: tooltipWidth }}
          >
            <div className="border-b border-white/10 bg-white/[0.04] px-3 py-2">
              <div className="flex items-center justify-between gap-2">
                <span className="flex min-w-0 items-center gap-1.5">
                  <span
                    className="h-1.5 w-1.5 shrink-0 rounded-full"
                    style={{ backgroundColor: changeColor(changeOf(hoverGroup)) }}
                  />
                  <span className="truncate text-[13px] font-semibold">{hoverGroup.name}</span>
                  <span
                    className="shrink-0 rounded bg-[#ffd614]/15 px-1 py-0.5 font-mono text-[10px] text-[#ffd614]"
                    title={tr('dashboard.marketCloud.scoreFormula')}
                  >
                    {tr('dashboard.marketCloud.scoreValue', { score: Math.round(hoverGroup.score) })}
                  </span>
                </span>
                <span
                  className="shrink-0 font-mono text-[12px] font-semibold"
                  style={{ color: changeColor(changeOf(hoverGroup)) }}
                >
                  {formatPct(changeOf(hoverGroup))}
                </span>
              </div>
              <div className="mt-1.5 grid grid-cols-2 gap-x-4 gap-y-1 font-mono text-[10px] text-[#9a9a9a]">
                <span className="flex justify-between gap-2">
                  <span>{tr('dashboard.marketCloud.speed')}</span>
                  <b style={{ color: changeColor(Number(hoverGroup.speed) || 0) }}>
                    {formatPct(Number.isFinite(Number(hoverGroup.speed)) ? Number(hoverGroup.speed) : null)}
                  </b>
                </span>
                <span className="flex justify-between gap-2">
                  <span>{tr('dashboard.marketCloud.mainRatio')}</span>
                  <b style={{ color: (Number(hoverGroup.main_inflow) || 0) >= 0 ? palette.up.bright : palette.down.bright }}>
                    {(Number(hoverGroup.main_inflow) || 0) >= 0 ? '+' : '-'}
                    {(Number(hoverGroup.main_ratio) || 0).toFixed(1)}%
                  </b>
                </span>
                <span className="flex justify-between gap-2">
                  <span>{tr('dashboard.marketCloud.amount')}</span>
                  <b className="text-[#e0e0e0]">{formatCompact(Number(hoverGroup.amount) || 0)}</b>
                </span>
                <span className="flex justify-between gap-2">
                  <span>{tr('dashboard.marketCloud.breadth')}</span>
                  <b>
                    <i className="not-italic" style={{ color: palette.up.bright }}>{hoverGroup.up}</i>
                    <span className="text-[#6f6f6f]"> / </span>
                    <i className="not-italic" style={{ color: palette.down.bright }}>{hoverGroup.down}</i>
                  </b>
                </span>
                {hoverGroup.lead_stock && (
                  <span className="col-span-2 flex justify-between gap-2">
                    <span className="shrink-0">{tr('dashboard.marketCloud.leadStock')}</span>
                    <b className="min-w-0 truncate text-[#e0e0e0]">
                      {hoverGroup.lead_stock}{' '}
                      <span style={{ color: changeColor(hoverGroup.lead_pct) }}>
                        {formatPct(hoverGroup.lead_pct)}
                      </span>
                    </b>
                  </span>
                )}
                <span className="col-span-2 flex justify-between gap-2">
                  <span>{tr('dashboard.marketCloud.stockTotal')}</span>
                  <b className="text-[#e0e0e0]">
                    {tr('dashboard.marketCloud.stocksShown', {
                      count: hoverGroup.stocks.length,
                      total: Math.max(hoverGroup.stock_total, hoverGroup.stocks.length),
                    })}
                  </b>
                </span>
              </div>
            </div>

            <div
              className="border-l-2 bg-white/[0.03] px-3 py-2.5"
              style={{ borderColor: changeColor(changeOf(hoverStock)) }}
            >
              <div className="flex items-baseline justify-between gap-2">
                <span className="truncate text-[14px] font-semibold text-[#f2f2f2]">{hoverStock.name}</span>
                <span className="shrink-0 font-mono text-[11px] text-[#8f8f8f]">{hoverStock.symbol}</span>
              </div>
              <div className="mt-1 flex items-baseline gap-2 font-mono">
                <span className="text-[20px] leading-none text-[#f5f5f5]">{formatPrice(hoverStock.price)}</span>
                <span className="text-[12px]" style={{ color: changeColor(changeOf(hoverStock)) }}>
                  {formatDelta(hoverStock.change_amount)}
                </span>
                <span className="text-[13px] font-semibold" style={{ color: changeColor(changeOf(hoverStock)) }}>
                  {formatPct(changeOf(hoverStock))}
                </span>
              </div>
              <div className="mt-1.5 flex items-center gap-4 font-mono text-[10px] text-[#9a9a9a]">
                <span>
                  {tr('dashboard.marketCloud.amount')}{' '}
                  <b className="text-[#d6d6d6]">{formatCompact(hoverStock.amount)}</b>
                </span>
                <span>
                  {tr('dashboard.marketCloud.turnover')}{' '}
                  <b className="text-[#d6d6d6]">
                    {hoverStock.turnover_rate == null || !Number.isFinite(Number(hoverStock.turnover_rate))
                      ? '--'
                      : `${Number(hoverStock.turnover_rate).toFixed(2)}%`}
                  </b>
                </span>
              </div>
            </div>

            <div className="border-t border-white/10">
              <div className="flex items-center justify-between px-3 pb-1 pt-1.5 text-[11px] text-[#8f8f8f]">
                <span className="flex items-center gap-1">
                  {tr('dashboard.marketCloud.sectorStocks')}
                  {loading && (
                    <span className="h-1 w-1 animate-pulse rounded-full bg-[#ff8a3d]" />
                  )}
                </span>
                <span className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setSortDesc((value) => !value)}
                    aria-label={`${tr('dashboard.marketCloud.change')} ${sortDesc ? '↓' : '↑'}`}
                    className="flex items-center gap-0.5 rounded px-1 py-0.5 font-mono transition-colors hover:bg-white/10"
                    style={{ color: sortDesc ? palette.up.bright : palette.down.bright }}
                  >
                    {tr('dashboard.marketCloud.change')}
                    <span aria-hidden="true">{sortDesc ? '↓' : '↑'}</span>
                  </button>
                  <span className="font-mono">{sortedStocks.length}</span>
                </span>
              </div>
              <div
                ref={listRef}
                className="scrollbar overflow-y-auto overflow-x-hidden pb-1"
                style={{ maxHeight: tooltipListHeight }}
              >
                {sortedStocks.map((row) => {
                  const rowPct = changeOf(row)
                  const isCurrent = row.symbol === hoverStock.symbol
                  return (
                    <button
                      key={row.symbol}
                      type="button"
                      onClick={() => onSelectStock(row.symbol, row.market || 'CN', row.name)}
                      className={`flex w-full items-center gap-2 px-3 py-[3px] text-left text-[11px] transition-colors hover:bg-white/10 ${
                        isCurrent ? 'bg-white/[0.08]' : ''
                      }`}
                    >
                      <span className="min-w-0 flex-1 truncate text-[#e0e0e0]">{row.name}</span>
                      <span className="w-14 shrink-0 text-right font-mono text-[#b8b8b8]">
                        {formatPrice(row.price)}
                      </span>
                      <span className="w-14 shrink-0 text-right font-mono" style={{ color: changeColor(rowPct) }}>
                        {formatPct(rowPct)}
                      </span>
                    </button>
                  )
                })}
              </div>
            </div>
          </div>,
          document.body,
        )}
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-white/[0.06] px-3 py-1.5 text-[10px] text-[#8f8f8f] md:px-4">
        <span>{tr('dashboard.marketCloud.mapHint')}</span>
        <span className="hidden xl:inline">{tr('dashboard.marketCloud.scoreFormula')}</span>
        <span className="ml-auto flex items-center gap-1.5">
          <span className="font-mono">-{STOCK_FULL_COLOR_PCT}%</span>
          <span
            className="h-2 w-24 rounded-full md:w-32"
            style={{
              background: `linear-gradient(90deg, ${palette.down.bright}, #3a3a3a, ${palette.up.bright})`,
            }}
          />
          <span className="font-mono">+{STOCK_FULL_COLOR_PCT}%</span>
        </span>
        {stats?.as_of ? (
          <span className="font-mono">{tr('dashboard.marketCloud.asOf', { time: formatTime(stats.as_of) })}</span>
        ) : null}
      </div>
    </div>
  )
}
