import { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, ExternalLink, RefreshCw } from 'lucide-react'
import { recommendationsApi, type BuybackCancelPayload, type BuybackProgress } from '@panwatch/api'
import { Button } from '@panwatch/base-ui/components/ui/button'
import { useTranslation } from 'react-i18next'

type Translate = (key: string, options?: Record<string, unknown>) => string

const progressTone: Record<BuybackProgress, string> = {
  completed: 'bg-market-up/15 text-market-up border-market-up/30',
  implementing: 'bg-sky-500/15 text-sky-400 border-sky-500/30',
  pending_agm: 'bg-amber-500/12 text-amber-300 border-amber-500/25',
  board: 'bg-blue-500/15 text-blue-400 border-blue-500/30',
  announced: 'bg-muted text-muted-foreground border-border/60',
}

const formatRatio = (value: number | null) => {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '--'
  return `${Number(value.toFixed(4))}%`
}

const formatAmount = (yuan: number | null) => {
  if (typeof yuan !== 'number' || !Number.isFinite(yuan)) return '--'
  if (yuan >= 100_000_000) return `${(yuan / 100_000_000).toFixed(2)} 亿`
  if (yuan >= 10_000) return `${(yuan / 10_000).toFixed(2)} 万`
  return `${yuan.toFixed(0)} 元`
}

const formatPercent = (value: number | null) => {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '--'
  return `${Number(value.toFixed(1))}%`
}

export default function BuybackCancelPanel() {
  const { t } = useTranslation('configuration')
  const tr = t as unknown as Translate
  const [payload, setPayload] = useState<BuybackCancelPayload | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(
    async (force = false) => {
      if (force) setRefreshing(true)
      else setLoading(true)
      setError('')
      try {
        const data = force
          ? await recommendationsApi.refreshBuybackCancellations(30)
          : await recommendationsApi.getBuybackCancellations(30)
        setPayload(data)
      } catch (e) {
        setError(e instanceof Error ? e.message : tr('opportunities.buyback.fetchFailed'))
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [tr]
  )

  useEffect(() => {
    void load()
  }, [load])

  const items = payload?.items || []
  const summary = payload?.summary

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-[14px] font-semibold">{tr('opportunities.buyback.title')}</h2>
            {payload?.as_of && (
              <span className="text-[11px] text-muted-foreground">
                {tr('opportunities.buyback.asOf', { date: payload.as_of })}
              </span>
            )}
          </div>
          <div className="mt-0.5 text-[11px] text-muted-foreground">
            {tr('opportunities.buyback.subtitle')}
          </div>
        </div>
        <Button
          variant="secondary"
          size="sm"
          className="h-8 text-[12px]"
          onClick={() => void load(true)}
          disabled={refreshing || loading}
        >
          {refreshing ? (
            <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current/30 border-t-current" />
          ) : (
            <RefreshCw className="mr-1 h-3.5 w-3.5" />
          )}
          {tr('opportunities.buyback.refresh')}
        </Button>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className="card p-3">
          <div className="text-[11px] text-muted-foreground">{tr('opportunities.buyback.summary.total')}</div>
          <div className="mt-1 text-[18px] font-bold">{payload?.count ?? '--'}</div>
        </div>
        <div className="card p-3">
          <div className="text-[11px] text-muted-foreground">{tr('opportunities.buyback.summary.completed')}</div>
          <div className="mt-1 text-[18px] font-bold">{summary?.completed ?? '--'}</div>
        </div>
        <div className="card p-3">
          <div className="text-[11px] text-muted-foreground">{tr('opportunities.buyback.summary.implementing')}</div>
          <div className="mt-1 text-[18px] font-bold">{summary?.implementing ?? '--'}</div>
        </div>
        <div className="card p-3">
          <div className="text-[11px] text-muted-foreground">{tr('opportunities.buyback.summary.pendingAgm')}</div>
          <div className="mt-1 text-[18px] font-bold">{summary?.pending_agm ?? '--'}</div>
        </div>
      </div>

      {error && (
        <div className="card flex items-center gap-2 p-3 text-[12px] text-amber-500">
          <AlertTriangle className="h-4 w-4" />
          {error}
        </div>
      )}

      {loading && items.length === 0 ? (
        <div className="card p-8 text-center text-[12px] text-muted-foreground">
          {tr('opportunities.buyback.loading')}
        </div>
      ) : items.length === 0 ? (
        <div className="card p-8 text-center text-[12px] text-muted-foreground">
          {tr('opportunities.buyback.empty')}
        </div>
      ) : (
        <div className="card overflow-x-auto scrollbar p-0">
          <table className="w-full min-w-[760px] text-[12px]">
            <thead>
              <tr className="border-b border-border/60 text-left text-[11px] text-muted-foreground">
                <th className="px-3 py-2 font-medium">{tr('opportunities.buyback.fields.stock')}</th>
                <th className="px-3 py-2 text-right font-medium">{tr('opportunities.buyback.fields.ratio')}</th>
                <th className="px-3 py-2 text-right font-medium">{tr('opportunities.buyback.fields.amount')}</th>
                <th className="px-3 py-2 font-medium">{tr('opportunities.buyback.fields.progressPct')}</th>
                <th className="px-3 py-2 font-medium">{tr('opportunities.buyback.fields.progress')}</th>
                <th className="px-3 py-2 font-medium">{tr('opportunities.buyback.fields.notice')}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.art_code} className="border-b border-border/40 last:border-b-0">
                  <td className="px-3 py-2">
                    <div className="flex items-baseline gap-1.5">
                      <span className="font-semibold">{item.name || '--'}</span>
                      <span className="font-mono text-[11px] text-muted-foreground">{item.code}</span>
                    </div>
                  </td>
                  <td className="px-3 py-2 text-right font-mono">{formatRatio(item.ratio_pct)}</td>
                  <td className="px-3 py-2 text-right font-mono">{formatAmount(item.amount_yuan)}</td>
                  <td className="px-3 py-2">
                    {typeof item.progress_pct === 'number' && Number.isFinite(item.progress_pct) ? (
                      <div className="flex items-center gap-2">
                        <div className="h-1.5 w-14 overflow-hidden rounded-full bg-muted">
                          <div
                            className="h-full rounded-full bg-primary"
                            style={{ width: `${Math.min(Math.max(item.progress_pct, 0), 100)}%` }}
                          />
                        </div>
                        <span className="font-mono">{formatPercent(item.progress_pct)}</span>
                      </div>
                    ) : (
                      <span className="font-mono text-muted-foreground">--</span>
                    )}
                  </td>
                  <td className="px-3 py-2">
                    <span className={`rounded border px-1.5 py-0.5 text-[10px] ${progressTone[item.progress]}`}>
                      {tr(`opportunities.buyback.progress.${item.progress}`)}
                    </span>
                  </td>
                  <td className="px-3 py-2">
                    <a
                      href={item.url}
                      target="_blank"
                      rel="noreferrer"
                      title={item.title}
                      className="inline-flex items-center gap-1 text-muted-foreground transition-colors hover:text-primary"
                    >
                      <ExternalLink className="h-3 w-3 shrink-0" />
                      <span className="font-mono">{item.notice_date}</span>
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="text-[11px] leading-relaxed text-muted-foreground">
        {tr('opportunities.buyback.caveat')}
      </div>
    </div>
  )
}