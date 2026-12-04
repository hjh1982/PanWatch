import { useCallback, useEffect, useRef, useState } from 'react'
import { BarChart3, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import {
  discoveryApi,
  type EtfIndexFund,
  type EtfIndexRankItem,
  type EtfIndexRankSnapshot,
} from '@panwatch/api'
import { Popover, PopoverContent, PopoverTrigger } from '@panwatch/base-ui/components/ui/popover'
import { useMarketColors } from '@/hooks/use-market-colors'

const LIMIT = 10
const REFRESH_MS = 60_000

function formatTime(d: Date): string {
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })
}

function formatPct(value: number): string {
  const n = Number(value)
  if (!Number.isFinite(n)) return '--'
  return `${n > 0 ? '+' : ''}${n.toFixed(2)}%`
}

function EtfListPopover({
  index,
  count,
  upColor,
  downColor,
}: {
  index: string
  count: number
  upColor: string
  downColor: string
}) {
  const { t } = useTranslation('configuration')
  const tr = t as unknown as (key: string, options?: Record<string, unknown>) => string
  const [open, setOpen] = useState(false)
  const [etfs, setEtfs] = useState<EtfIndexFund[] | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(false)
  const requestId = useRef(0)

  useEffect(() => () => { requestId.current += 1 }, [])

  const handleOpenChange = (next: boolean) => {
    setOpen(next)
    if (!next || loading || etfs) return
    const id = ++requestId.current
    setLoading(true)
    setError(false)
    discoveryApi
      .etfIndexEtfs({ index })
      .then((value) => {
        if (id === requestId.current) setEtfs(value.items ?? [])
      })
      .catch(() => {
        if (id === requestId.current) setError(true)
      })
      .finally(() => {
        if (id === requestId.current) setLoading(false)
      })
  }

  return (
    <Popover open={open} onOpenChange={handleOpenChange}>
      <PopoverTrigger asChild>
        <button
          type="button"
          title={tr('dashboard.etfIndexRank.etfListHint')}
          className="shrink-0 rounded px-1 text-[10px] text-[#6f6f6f] transition-colors hover:bg-white/[0.06] hover:text-[#ff8a3d]"
        >
          {tr('dashboard.etfIndexRank.etfCount', { count })}
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        sideOffset={6}
        className="w-60 border-white/[0.08] bg-[#1a1a1a] p-2 text-[#d8d8d8] shadow-xl"
      >
        <div className="mb-1 flex items-center justify-between gap-2 px-1 text-[10px] text-[#8a8a8a]">
          <span className="truncate" title={index}>
            {tr('dashboard.etfIndexRank.etfListTitle')}
          </span>
          <span className="shrink-0 tabular-nums">{etfs?.length ?? count}</span>
        </div>
        {loading ? (
          <div className="py-4 text-center text-[11px] text-[#7a7a7a]">
            {tr('dashboard.etfIndexRank.etfListLoading')}
          </div>
        ) : error ? (
          <div className="py-4 text-center text-[11px] text-[#7a7a7a]">
            {tr('dashboard.etfIndexRank.etfListUnavailable')}
          </div>
        ) : !etfs || etfs.length === 0 ? (
          <div className="py-4 text-center text-[11px] text-[#7a7a7a]">
            {tr('dashboard.etfIndexRank.etfListEmpty')}
          </div>
        ) : (
          <ul className="scrollbar max-h-64 overflow-y-auto">
            {etfs.map((fund) => (
              <li key={fund.code} className="flex items-center gap-2 rounded px-1 py-[3px] text-[11px]">
                <span className="shrink-0 font-mono text-[#8a8a8a]">{fund.code}</span>
                <span className="min-w-0 flex-1 truncate" title={fund.name}>
                  {fund.name}
                </span>
                <span
                  className="shrink-0 tabular-nums"
                  style={{ color: (fund.change_pct ?? 0) >= 0 ? upColor : downColor }}
                >
                  {formatPct(fund.change_pct ?? NaN)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </PopoverContent>
    </Popover>
  )
}

function RankList({
  title,
  items,
  tone,
  upColor,
  downColor,
}: {
  title: string
  items: EtfIndexRankItem[]
  tone: string
  upColor: string
  downColor: string
}) {
  const { t } = useTranslation('configuration')
  const tr = t as unknown as (key: string, options?: Record<string, unknown>) => string

  return (
    <div className="min-w-0">
      <div className="mb-1 flex items-center justify-between text-[11px]">
        <span className="flex items-center gap-1.5 text-[#bdbdbd]">
          <span className="h-1.5 w-1.5 rounded-full" style={{ backgroundColor: tone }} />
          {title}
        </span>
        <span className="tabular-nums text-[#6f6f6f]">{items.length}</span>
      </div>
      {items.length === 0 ? (
        <div className="py-8 text-center text-xs text-[#7a7a7a]">
          {tr('dashboard.etfIndexRank.empty')}
        </div>
      ) : (
        <ol className="divide-y divide-white/[0.05]">
          {items.map((item, i) => (
            <li key={item.index} className="flex items-center gap-2 py-[3px] text-xs">
              <span className="w-4 shrink-0 text-right tabular-nums text-[#6f6f6f]">{i + 1}</span>
              <a
                href={item.url}
                target="_blank"
                rel="noopener noreferrer"
                className="min-w-0 flex-1 truncate text-[#cfcfcf] transition-colors hover:text-[#ff8a3d] hover:underline"
                title={item.index}
              >
                {item.index}
              </a>
              <EtfListPopover
                index={item.index}
                count={item.etf_count}
                upColor={upColor}
                downColor={downColor}
              />
              <span className="w-14 shrink-0 text-right tabular-nums" style={{ color: tone }}>
                {formatPct(item.change_pct)}
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}

export default function EtfIndexRank() {
  const { t } = useTranslation('configuration')
  const tr = t as unknown as (key: string, options?: Record<string, unknown>) => string
  const { palette } = useMarketColors()
  const [data, setData] = useState<EtfIndexRankSnapshot | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [refreshedAt, setRefreshedAt] = useState<Date | null>(null)
  const loadId = useRef(0)

  const load = useCallback(() => {
    const id = ++loadId.current
    setLoading(true)
    discoveryApi
      .etfIndexRank({ limit: LIMIT })
      .then((value) => {
        if (id !== loadId.current) return
        setData(value)
        setError(false)
        setRefreshedAt(new Date())
      })
      .catch(() => {
        if (id === loadId.current) setError(true)
      })
      .finally(() => {
        if (id === loadId.current) setLoading(false)
      })
  }, [])

  useEffect(() => {
    load()
    const timer = setInterval(() => {
      if (!document.hidden) load()
    }, REFRESH_MS)
    return () => {
      loadId.current += 1
      clearInterval(timer)
    }
  }, [load])

  return (
    <section className="mt-3 shrink-0 rounded-xl border border-white/[0.06] bg-[#141414] px-4 py-2 text-[#d8d8d8]">
      <header className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1">
        <div className="flex items-center gap-2">
          <BarChart3 className="h-4 w-4 text-[#ff8a3d]" />
          <h2 className="text-sm font-medium text-[#e8e8e8]">
            {tr('dashboard.etfIndexRank.title')}
          </h2>
        </div>
        <span className="text-[11px] text-[#8a8a8a]">{tr('dashboard.etfIndexRank.hint')}</span>
        {data && (
          <span className="text-[11px] text-[#8a8a8a]">
            {tr('dashboard.etfIndexRank.coverage', {
              indexes: data.index_count,
              etfs: data.etf_count,
            })}
          </span>
        )}
        <div className="ml-auto flex items-center gap-3 text-[11px] text-[#8a8a8a]">
          {refreshedAt && (
            <span>{tr('dashboard.etfIndexRank.refreshed', { time: formatTime(refreshedAt) })}</span>
          )}
          <button
            type="button"
            onClick={load}
            disabled={loading}
            className="inline-flex items-center gap-1 transition-colors hover:text-[#e8e8e8] disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
            {tr('dashboard.etfIndexRank.refresh')}
          </button>
        </div>
      </header>

      {error && !data ? (
        <div className="flex items-center justify-center gap-3 py-8 text-xs text-[#8a8a8a]">
          <span>{tr('dashboard.etfIndexRank.unavailable')}</span>
          <button
            type="button"
            onClick={load}
            className="rounded border border-white/10 px-2 py-1 transition-colors hover:text-[#e8e8e8]"
          >
            {tr('dashboard.etfIndexRank.retry')}
          </button>
        </div>
      ) : loading && !data ? (
        <div className="py-8 text-center text-xs text-[#7a7a7a]">
          {tr('dashboard.etfIndexRank.loading')}
        </div>
      ) : (
        <div className="grid gap-x-6 gap-y-2 md:grid-cols-2">
          <RankList
            title={tr('dashboard.etfIndexRank.gainers')}
            items={data?.gainers ?? []}
            tone={palette.up.bright}
            upColor={palette.up.bright}
            downColor={palette.down.bright}
          />
          <RankList
            title={tr('dashboard.etfIndexRank.losers')}
            items={data?.losers ?? []}
            tone={palette.down.bright}
            upColor={palette.up.bright}
            downColor={palette.down.bright}
          />
        </div>
      )}
    </section>
  )
}
