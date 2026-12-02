import { useCallback, useEffect, useRef, useState } from 'react'
import { BarChart3, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { discoveryApi, type EtfIndexRankItem, type EtfIndexRankSnapshot } from '@panwatch/api'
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

function RankList({ title, items, tone }: { title: string; items: EtfIndexRankItem[]; tone: string }) {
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
              <span className="shrink-0 text-[10px] text-[#6f6f6f]">
                {tr('dashboard.etfIndexRank.etfCount', { count: item.etf_count })}
              </span>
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
          />
          <RankList
            title={tr('dashboard.etfIndexRank.losers')}
            items={data?.losers ?? []}
            tone={palette.down.bright}
          />
        </div>
      )}
    </section>
  )
}
