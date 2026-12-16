import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { AlertTriangle, ExternalLink, Loader2, Pencil, RefreshCw, Trash2 } from 'lucide-react'
import {
  recommendationsApi,
  type BuybackCancelEvent,
  type BuybackCancelPayload,
  type BuybackProgress,
} from '@panwatch/api'
import { Button } from '@panwatch/base-ui/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@panwatch/base-ui/components/ui/dialog'
import { Input } from '@panwatch/base-ui/components/ui/input'
import { Label } from '@panwatch/base-ui/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@panwatch/base-ui/components/ui/select'
import { useToast } from '@panwatch/base-ui/components/ui/toast'
import { useTranslation } from 'react-i18next'

type Translate = (key: string, options?: Record<string, unknown>) => string

const progressTone: Record<BuybackProgress, string> = {
  completed: 'bg-market-up/15 text-market-up border-market-up/30',
  implementing: 'bg-sky-500/15 text-sky-400 border-sky-500/30',
  pending_agm: 'bg-amber-500/12 text-amber-300 border-amber-500/25',
  board: 'bg-blue-500/15 text-blue-400 border-blue-500/30',
  announced: 'bg-muted text-muted-foreground border-border/60',
}

const PROGRESS_OPTIONS: BuybackProgress[] = ['announced', 'board', 'pending_agm', 'implementing']

interface EditForm {
  symbol: string
  name: string
  purpose: string
  ratioPct: string
  amountYuan: string
  progressPct: string
  progress: BuybackProgress
  noticeDate: string
  title: string
  url: string
}

const toForm = (item: BuybackCancelEvent): EditForm => ({
  symbol: item.code || '',
  name: item.name || '',
  purpose: item.purpose || '',
  ratioPct: item.ratio_pct == null ? '' : String(item.ratio_pct),
  amountYuan: item.amount_yuan == null ? '' : String(item.amount_yuan),
  progressPct: item.progress_pct == null ? '' : String(item.progress_pct),
  progress: item.progress,
  noticeDate: item.notice_date || '',
  title: item.title || '',
  url: item.url || '',
})

const parseOptionalNumber = (raw: string): number | null | undefined => {
  const trimmed = raw.trim()
  if (!trimmed) return null
  const value = Number(trimmed)
  return Number.isFinite(value) ? value : undefined
}

const summarize = (items: BuybackCancelEvent[]): Partial<Record<BuybackProgress, number>> => {
  const summary: Partial<Record<BuybackProgress, number>> = {
    implementing: 0,
    pending_agm: 0,
    board: 0,
    announced: 0,
  }
  items.forEach((item) => {
    summary[item.progress] = (summary[item.progress] || 0) + 1
  })
  return summary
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
  const { toast } = useToast()
  const tr = t as unknown as Translate
  const [payload, setPayload] = useState<BuybackCancelPayload | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<BuybackCancelEvent | null>(null)
  const [form, setForm] = useState<EditForm | null>(null)
  const [saving, setSaving] = useState(false)
  const [deleting, setDeleting] = useState<BuybackCancelEvent | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)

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

  const setField = <K extends keyof EditForm>(field: K, value: EditForm[K]) => {
    setForm((prev) => (prev ? { ...prev, [field]: value } : prev))
  }

  const openEdit = (item: BuybackCancelEvent) => {
    setEditing(item)
    setForm(toForm(item))
  }

  const closeEdit = () => {
    if (saving) return
    setEditing(null)
    setForm(null)
  }

  const replaceItem = (updated: BuybackCancelEvent) => {
    setPayload((prev) => {
      if (!prev) return prev
      const items = prev.items
        .map((item) => (item.art_code === updated.art_code ? updated : item))
        .filter((item) => item.progress !== 'completed')
      return { ...prev, items, count: items.length, summary: summarize(items) }
    })
  }

  const removeItem = (artCode: string) => {
    setPayload((prev) => {
      if (!prev) return prev
      const items = prev.items.filter((item) => item.art_code !== artCode)
      return { ...prev, items, count: items.length, summary: summarize(items) }
    })
  }

  const handleSave = async (event: FormEvent) => {
    event.preventDefault()
    if (!editing || !form || saving) return
    const ratioPct = parseOptionalNumber(form.ratioPct)
    const amountYuan = parseOptionalNumber(form.amountYuan)
    const progressPct = parseOptionalNumber(form.progressPct)
    if (ratioPct === undefined || amountYuan === undefined || progressPct === undefined) {
      toast(tr('opportunities.buyback.invalidNumber'), 'error')
      return
    }
    if (
      (ratioPct !== null && (ratioPct < 0 || ratioPct > 100))
      || (progressPct !== null && (progressPct < 0 || progressPct > 100))
    ) {
      toast(tr('opportunities.buyback.invalidRange'), 'error')
      return
    }
    if (amountYuan !== null && amountYuan < 0) {
      toast(tr('opportunities.buyback.invalidAmount'), 'error')
      return
    }
    if (!form.symbol.trim()) {
      toast(tr('opportunities.buyback.symbolRequired'), 'error')
      return
    }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(form.noticeDate.trim())) {
      toast(tr('opportunities.buyback.invalidDate'), 'error')
      return
    }
    setSaving(true)
    try {
      const updated = await recommendationsApi.updateBuybackCancellation(editing.art_code, {
        symbol: form.symbol.trim(),
        name: form.name.trim(),
        purpose: form.purpose.trim(),
        title: form.title.trim(),
        notice_date: form.noticeDate.trim(),
        ratio_pct: ratioPct,
        amount_yuan: amountYuan,
        progress_pct: progressPct,
        progress: form.progress,
        url: form.url.trim(),
      })
      replaceItem(updated)
      toast(tr('opportunities.buyback.saved'), 'success')
      setEditing(null)
      setForm(null)
    } catch (e) {
      toast(e instanceof Error ? e.message : tr('opportunities.buyback.saveFailed'), 'error')
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async () => {
    if (!deleting || deleteBusy) return
    setDeleteBusy(true)
    try {
      await recommendationsApi.deleteBuybackCancellation(deleting.art_code)
      removeItem(deleting.art_code)
      toast(
        tr('opportunities.buyback.deleted', { name: deleting.name || deleting.code }),
        'success'
      )
      setDeleting(null)
    } catch (e) {
      toast(e instanceof Error ? e.message : tr('opportunities.buyback.deleteFailed'), 'error')
    } finally {
      setDeleteBusy(false)
    }
  }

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
          <div className="text-[11px] text-muted-foreground">{tr('opportunities.buyback.summary.board')}</div>
          <div className="mt-1 text-[18px] font-bold">{summary?.board ?? '--'}</div>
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
          <table className="w-full min-w-[960px] text-[12px]">
            <thead>
              <tr className="border-b border-border/60 text-left text-[11px] text-muted-foreground">
                <th className="px-3 py-2 font-medium">{tr('opportunities.buyback.fields.stock')}</th>
                <th className="px-3 py-2 font-medium">{tr('opportunities.buyback.fields.purpose')}</th>
                <th className="px-3 py-2 text-right font-medium">{tr('opportunities.buyback.fields.ratio')}</th>
                <th className="px-3 py-2 text-right font-medium">{tr('opportunities.buyback.fields.amount')}</th>
                <th className="px-3 py-2 font-medium">{tr('opportunities.buyback.fields.progressPct')}</th>
                <th className="px-3 py-2 font-medium">{tr('opportunities.buyback.fields.progress')}</th>
                <th className="px-3 py-2 font-medium">{tr('opportunities.buyback.fields.notice')}</th>
                <th className="px-3 py-2 text-right font-medium">{tr('opportunities.buyback.fields.actions')}</th>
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
                  <td className="px-3 py-2">
                    <span className="block max-w-[200px] break-words text-foreground/90">
                      {item.purpose || '--'}
                    </span>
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
                  <td className="px-3 py-2">
                    <div className="flex items-center justify-end gap-1">
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-7 w-7 p-0"
                        onClick={() => openEdit(item)}
                        title={tr('opportunities.buyback.edit')}
                        aria-label={tr('opportunities.buyback.edit')}
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-7 w-7 p-0 text-destructive hover:text-destructive"
                        onClick={() => setDeleting(item)}
                        title={tr('opportunities.buyback.delete')}
                        aria-label={tr('opportunities.buyback.delete')}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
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

      <Dialog open={Boolean(editing && form)} onOpenChange={(next) => { if (!next) closeEdit() }}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>{tr('opportunities.buyback.editDialog.title')}</DialogTitle>
            <DialogDescription>{tr('opportunities.buyback.editDialog.description')}</DialogDescription>
          </DialogHeader>
          {form && (
            <form className="mt-4 space-y-3" onSubmit={(event) => void handleSave(event)}>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="buyback-edit-symbol">{tr('opportunities.buyback.editDialog.code')}</Label>
                  <Input
                    id="buyback-edit-symbol"
                    value={form.symbol}
                    onChange={(event) => setField('symbol', event.target.value)}
                    className="h-8 text-[12px]"
                    disabled={saving}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="buyback-edit-name">{tr('opportunities.buyback.editDialog.name')}</Label>
                  <Input
                    id="buyback-edit-name"
                    value={form.name}
                    onChange={(event) => setField('name', event.target.value)}
                    className="h-8 text-[12px]"
                    disabled={saving}
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="buyback-edit-purpose">{tr('opportunities.buyback.editDialog.purpose')}</Label>
                <Input
                  id="buyback-edit-purpose"
                  value={form.purpose}
                  onChange={(event) => setField('purpose', event.target.value)}
                  className="h-8 text-[12px]"
                  disabled={saving}
                />
              </div>
              <div className="grid grid-cols-3 gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="buyback-edit-ratio">{tr('opportunities.buyback.editDialog.ratio')}</Label>
                  <Input
                    id="buyback-edit-ratio"
                    type="number"
                    step="0.0001"
                    min={0}
                    max={100}
                    value={form.ratioPct}
                    onChange={(event) => setField('ratioPct', event.target.value)}
                    className="h-8 text-[12px]"
                    disabled={saving}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="buyback-edit-amount">{tr('opportunities.buyback.editDialog.amount')}</Label>
                  <Input
                    id="buyback-edit-amount"
                    type="number"
                    step="0.01"
                    min={0}
                    value={form.amountYuan}
                    onChange={(event) => setField('amountYuan', event.target.value)}
                    className="h-8 text-[12px]"
                    disabled={saving}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="buyback-edit-progress-pct">{tr('opportunities.buyback.editDialog.progressPct')}</Label>
                  <Input
                    id="buyback-edit-progress-pct"
                    type="number"
                    step="0.01"
                    min={0}
                    max={100}
                    value={form.progressPct}
                    onChange={(event) => setField('progressPct', event.target.value)}
                    className="h-8 text-[12px]"
                    disabled={saving}
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="buyback-edit-progress">{tr('opportunities.buyback.editDialog.progress')}</Label>
                  <Select
                    value={form.progress}
                    onValueChange={(value) => setField('progress', value as BuybackProgress)}
                    disabled={saving}
                  >
                    <SelectTrigger id="buyback-edit-progress" className="h-8 text-[12px]">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {PROGRESS_OPTIONS.map((value) => (
                        <SelectItem key={value} value={value}>
                          {tr(`opportunities.buyback.progress.${value}`)}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="buyback-edit-date">{tr('opportunities.buyback.editDialog.noticeDate')}</Label>
                  <Input
                    id="buyback-edit-date"
                    type="date"
                    value={form.noticeDate}
                    onChange={(event) => setField('noticeDate', event.target.value)}
                    className="h-8 text-[12px]"
                    disabled={saving}
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="buyback-edit-title">{tr('opportunities.buyback.editDialog.noticeTitle')}</Label>
                <Input
                  id="buyback-edit-title"
                  value={form.title}
                  onChange={(event) => setField('title', event.target.value)}
                  className="h-8 text-[12px]"
                  disabled={saving}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="buyback-edit-url">{tr('opportunities.buyback.editDialog.url')}</Label>
                <Input
                  id="buyback-edit-url"
                  value={form.url}
                  onChange={(event) => setField('url', event.target.value)}
                  className="h-8 text-[12px]"
                  disabled={saving}
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={closeEdit}
                  disabled={saving}
                >
                  {tr('opportunities.buyback.editDialog.cancel')}
                </Button>
                <Button type="submit" size="sm" disabled={saving}>
                  {saving && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
                  {tr(
                    saving
                      ? 'opportunities.buyback.editDialog.saving'
                      : 'opportunities.buyback.editDialog.save'
                  )}
                </Button>
              </div>
            </form>
          )}
        </DialogContent>
      </Dialog>

      <Dialog
        open={Boolean(deleting)}
        onOpenChange={(next) => { if (!next && !deleteBusy) setDeleting(null) }}
      >
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>{tr('opportunities.buyback.deleteDialog.title')}</DialogTitle>
            <DialogDescription>
              {tr('opportunities.buyback.deleteDialog.description', {
                name: deleting?.name || '',
                code: deleting?.code || '',
              })}
            </DialogDescription>
          </DialogHeader>
          <div className="mt-4 flex justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setDeleting(null)}
              disabled={deleteBusy}
            >
              {tr('opportunities.buyback.deleteDialog.cancel')}
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              onClick={() => void handleDelete()}
              disabled={deleteBusy}
            >
              {deleteBusy && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
              {tr(
                deleteBusy
                  ? 'opportunities.buyback.deleteDialog.deleting'
                  : 'opportunities.buyback.deleteDialog.confirm'
              )}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}
