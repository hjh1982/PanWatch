import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { discoveryApi, type MarketMapSnapshot } from '@panwatch/api'
import MarketCloudMap from '@/components/MarketCloudMap'

const StockInsightModal = lazy(() => import('@panwatch/biz-ui/components/stock-insight-modal'))

function formatTime(d: Date): string {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day} ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })}`
}

export default function MarketMapPage() {
  const { t } = useTranslation(['configuration', 'common'])
  const tr = t as unknown as (key: string, options?: Record<string, unknown>) => string
  const [data, setData] = useState<MarketMapSnapshot | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [refreshedAt, setRefreshedAt] = useState<Date | null>(null)
  const [modal, setModal] = useState<{ open: boolean; symbol: string; market: string; name: string }>({
    open: false,
    symbol: '',
    market: 'CN',
    name: '',
  })
  const loadId = useRef(0)

  const load = useCallback(() => {
    const id = ++loadId.current
    setLoading(true)
    discoveryApi.marketMap({ market: 'CN', limit: 400 })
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
    }, 30_000)
    return () => {
      loadId.current += 1
      clearInterval(timer)
    }
  }, [load])

  return (
    <div className="page-container pb-6">
      <MarketCloudMap
        data={data}
        loading={loading}
        error={error}
        onSelectStock={(symbol, market, name) => setModal({ open: true, symbol, market: market || 'CN', name })}
        heightClassName="h-[calc(100dvh-13rem)] min-h-[420px] w-full"
        headerActions={
          <>
            {refreshedAt && <span>{tr('dashboard.refreshed', { time: formatTime(refreshedAt) })}</span>}
            <button
              type="button"
              onClick={load}
              disabled={loading}
              className="inline-flex items-center gap-1 transition-colors hover:text-[#e8e8e8] disabled:opacity-50"
            >
              <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
              {tr('common:actions.refresh')}
            </button>
          </>
        }
      />
      <Suspense fallback={null}>
        {modal.open && (
          <StockInsightModal
            open={modal.open}
            onOpenChange={(o) => setModal((m) => ({ ...m, open: o }))}
            symbol={modal.symbol}
            market={modal.market}
            stockName={modal.name}
            hasPosition={false}
          />
        )}
      </Suspense>
    </div>
  )
}