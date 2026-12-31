import { useCallback, useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowLeft, RefreshCw } from 'lucide-react'
import { discoveryApi, type IndustryBubbleItem, type MarketMapItem, type BubbleStats } from '@panwatch/api'
import StockInsightModal from '@panwatch/biz-ui/components/stock-insight-modal'
import { useQuoteRefresh } from '@/hooks/useQuoteRefresh'
import { IndustryBubbleChart } from './IndustryBubbleChart'
import { formatCap, formatEpoch, formatPct, formatTurnover } from './format'
import type { BubbleInput } from './layout'

type Translate = (key: string, options?: Record<string, unknown>) => string

function errorText(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message
  return fallback
}

interface IndustryBubblePanelProps {
  /** 紧凑模式:首页底部使用,降低气泡图高度并精简图例说明。 */
  compact?: boolean
}

export function IndustryBubblePanel({ compact = false }: IndustryBubblePanelProps) {
  const { t } = useTranslation('configuration')
  const tr = useCallback<Translate>(
    (key, options) =>
      (t as unknown as (key: string, options?: Record<string, unknown>) => string)(
        `p4.components.industryBubbles.${key}`,
        options,
      ),
    [t],
  )

  const [industries, setIndustries] = useState<IndustryBubbleItem[]>([])
  const [stats, setStats] = useState<BubbleStats | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const [selectedIndustry, setSelectedIndustry] = useState<string | null>(null)
  const [drillStocks, setDrillStocks] = useState<MarketMapItem[]>([])
  const [stocksLoading, setStocksLoading] = useState(false)

  const [modal, setModal] = useState<{ symbol: string; name: string } | null>(null)
  const [viewMode, setViewMode] = useState<'mixed' | 'split'>('mixed')

  const loadIndustries = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const snap = await discoveryApi.industryBubbles({ market: 'CN' })
      setIndustries(snap.industries)
      setStats(snap.stats)
    } catch (e) {
      setError(errorText(e, tr('loadFailed')))
      setIndustries([])
    } finally {
      setLoading(false)
    }
  }, [tr])

  const selectIndustry = useCallback(async (name: string) => {
    setSelectedIndustry(name)
    setStocksLoading(true)
    setDrillStocks([])
    try {
      const sector = await discoveryApi.sectorStocks(name, { market: 'CN' })
      setDrillStocks(sector.items)
    } catch {
      setDrillStocks([])
    } finally {
      setStocksLoading(false)
    }
  }, [])

  const backToIndustries = useCallback(() => {
    setSelectedIndustry(null)
    setDrillStocks([])
  }, [])

  const refresh = useCallback(async () => {
    await loadIndustries()
    if (selectedIndustry) await selectIndustry(selectedIndustry)
  }, [loadIndustries, selectedIndustry, selectIndustry])

  useQuoteRefresh(true, 60, async () => {
    await refresh()
  })

  useEffect(() => {
    void loadIndustries()
  }, [loadIndustries])

  const industryNodes: BubbleInput[] = useMemo(
    () =>
      industries.map((ind) => ({
        id: ind.name,
        name: ind.name,
        value: ind.amount,
        changePct: ind.change_pct,
      })),
    [industries],
  )

  const stockNodes: BubbleInput[] = useMemo(
    () =>
      drillStocks.map((s) => ({
        id: s.symbol,
        name: s.name,
        value: s.amount,
        changePct: s.change_pct,
      })),
    [drillStocks],
  )

  const selectedIndustryMeta = useMemo(
    () => industries.find((ind) => ind.name === selectedIndustry) ?? null,
    [industries, selectedIndustry],
  )

  const openStock = (symbol: string, name: string) => setModal({ symbol, name })

  const chartHeight = compact ? 'h-[34vh]' : 'h-[62vh]'
  const emptyHeight = compact ? 'h-[34vh]' : 'h-[62vh]'

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <button
          type="button"
          onClick={() => void refresh()}
          className="inline-flex items-center gap-1 rounded-md border border-border px-2 py-1 text-[11px] text-muted-foreground transition-colors hover:text-foreground"
        >
          <RefreshCw className="h-3 w-3" />
          {tr('refresh')}
        </button>
        <div className="inline-flex items-center gap-0.5 rounded-md border border-border p-0.5">
          {(['mixed', 'split'] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              onClick={() => setViewMode(mode)}
              className={`rounded px-2 py-1 text-[11px] transition-colors ${
                viewMode === mode
                  ? 'bg-foreground text-background'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              {tr(mode === 'mixed' ? 'viewAll' : 'viewSplit')}
            </button>
          ))}
        </div>
        {stats && (
          <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-[12px] text-muted-foreground">
            <span>
              {tr('up')}: <span className="font-semibold text-market-up">{stats.up}</span>
            </span>
            <span>
              {tr('down')}: <span className="font-semibold text-market-down">{stats.down}</span>
            </span>
            <span>
              {tr('flat')}: <span className="font-semibold text-market-flat">{stats.flat}</span>
            </span>
            {stats.market_value != null && (
              <span>
                {tr('marketValue')}: <span className="font-semibold text-foreground">{formatCap(stats.market_value)}</span>
              </span>
            )}
            {stats.as_of != null && <span>{tr('asOf', { time: formatEpoch(stats.as_of) })}</span>}
          </div>
        )}
      </div>

      {selectedIndustry && selectedIndustryMeta && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <button
            type="button"
            onClick={backToIndustries}
            className="inline-flex items-center gap-1 rounded-md border border-border px-2 py-1 text-[11px] text-muted-foreground transition-colors hover:text-foreground"
          >
            <ArrowLeft className="h-3 w-3" />
            {tr('back')}
          </button>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-[12px]">
            <span className="text-[13px] font-semibold text-foreground">{selectedIndustryMeta.name}</span>
            <span>
              {tr('changePct')}: <span className="font-semibold">{formatPct(selectedIndustryMeta.change_pct)}</span>
            </span>
            <span>
              {tr('marketValue')}: <span className="font-semibold">{formatCap(selectedIndustryMeta.total_market_value)}</span>
            </span>
            <span>
              {tr('turnover')}: <span className="font-semibold">{formatTurnover(selectedIndustryMeta.amount)}</span>
            </span>
            <span>
              {tr('constituents')}: <span className="font-semibold">{selectedIndustryMeta.count}</span>
            </span>
          </div>
        </div>
      )}

      <div className="card p-2">
        {loading ? (
          <div className={`flex ${emptyHeight} items-center justify-center text-[12px] text-muted-foreground`}>
            {tr('loading')}
          </div>
        ) : error ? (
          <div className={`flex ${emptyHeight} items-center justify-center text-center text-[12px] text-muted-foreground`}>
            {error}
          </div>
        ) : selectedIndustry ? (
          stocksLoading ? (
            <div className={`flex ${emptyHeight} items-center justify-center text-[12px] text-muted-foreground`}>
              {tr('loading')}
            </div>
          ) : drillStocks.length === 0 ? (
            <div className={`flex ${emptyHeight} items-center justify-center text-[12px] text-muted-foreground`}>
              {tr('noData')}
            </div>
          ) : (
            <IndustryBubbleChart
              nodes={stockNodes}
              className={chartHeight}
              mode={viewMode}
              upTitle={tr('up')}
              downTitle={tr('down')}
              onSelect={(id) => {
                const stock = drillStocks.find((s) => s.symbol === id)
                if (stock) openStock(stock.symbol, stock.name)
              }}
            />
          )
        ) : industries.length === 0 ? (
          <div className={`flex ${emptyHeight} items-center justify-center text-[12px] text-muted-foreground`}>
            {tr('noData')}
          </div>
        ) : (
          <IndustryBubbleChart
            nodes={industryNodes}
            className={chartHeight}
            mode={viewMode}
            upTitle={tr('up')}
            downTitle={tr('down')}
            selectedId={selectedIndustry}
            onSelect={(id) => void selectIndustry(id)}
          />
        )}
      </div>

      {!compact && (
        <div className="flex flex-wrap gap-x-5 gap-y-1 text-[11px] text-muted-foreground">
          <span>{tr('bubbleSize')}</span>
          <span>{tr('bubbleColor')}</span>
          <span>{tr('clickHint')}</span>
        </div>
      )}

      {modal && (
        <StockInsightModal
          open
          onOpenChange={(open) => !open && setModal(null)}
          symbol={modal.symbol}
          market="CN"
          stockName={modal.name}
        />
      )}
    </div>
  )
}
