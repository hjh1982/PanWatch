import { useCallback, useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ChevronRight, ExternalLink, Loader2, Newspaper, Play, RefreshCw, Search, Send, Sparkles } from 'lucide-react'
import {
  analyzeAnnouncement,
  analyzeAnnouncements,
  getAnnouncement,
  getAnnouncementDigest,
  getAnnouncementStats,
  listAnnouncements,
  pushAnnouncementDigest,
  refreshAnnouncements,
  runAnnouncements,
  type AnnouncementDigest,
  type AnnouncementItem,
  type AnnouncementStats,
} from '@panwatch/api'
import { Badge } from '@panwatch/base-ui/components/ui/badge'
import { Button } from '@panwatch/base-ui/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@panwatch/base-ui/components/ui/dialog'
import { Input } from '@panwatch/base-ui/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@panwatch/base-ui/components/ui/select'
import { Switch } from '@panwatch/base-ui/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@panwatch/base-ui/components/ui/tabs'
import { useToast } from '@panwatch/base-ui/components/ui/toast'
import { getCurrentLocale } from '@/i18n'
import { marketSignTextClass } from '@/lib/market-colors'

// 东财公告只给日期，统一按北京时间日历日展示，避免浏览器时区把日期前移
const BEIJING_OFFSET_MS = 8 * 60 * 60 * 1000

function noticeDate(isoTime: string | undefined | null, withYear = false): string {
  if (!isoTime) return ''
  const date = new Date(isoTime)
  if (Number.isNaN(date.getTime())) return ''
  const day = new Date(date.getTime() + BEIJING_OFFSET_MS)
  return day.toLocaleDateString(
    getCurrentLocale(),
    withYear
      ? { timeZone: 'UTC', year: 'numeric', month: '2-digit', day: '2-digit' }
      : { timeZone: 'UTC', month: '2-digit', day: '2-digit' },
  )
}

const IMPORTANCE_CLASS: Record<number, string> = {
  3: 'bg-rose-500/10 text-rose-600 dark:text-rose-400',
  2: 'bg-amber-500/10 text-amber-600 dark:text-amber-400',
  1: 'bg-secondary text-secondary-foreground',
  0: 'border border-border text-muted-foreground',
}

function toneNumber(tone: string): number {
  if (tone === '利好') return 1
  if (tone === '利空') return -1
  return 0
}

function displaySymbols(item: AnnouncementItem): string {
  return item.symbols
    .map((symbol, index) => {
      const name = item.names?.[index]
      return name ? `${name}(${symbol})` : symbol
    })
    .join('、')
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

export default function Announcements() {
  const { t } = useTranslation('announcements')
  const { toast } = useToast()
  const [tab, setTab] = useState('list')
  const [days, setDays] = useState('3')
  const [importance, setImportance] = useState('all')
  const [category, setCategory] = useState('all')
  const [showRoutine, setShowRoutine] = useState(false)
  const [searchDraft, setSearchDraft] = useState('')
  const [keyword, setKeyword] = useState('')
  const [items, setItems] = useState<AnnouncementItem[]>([])
  const [total, setTotal] = useState(0)
  const [stats, setStats] = useState<AnnouncementStats | null>(null)
  const [digest, setDigest] = useState<AnnouncementDigest | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<'run' | 'refresh' | 'analyze' | 'push' | null>(null)
  const [analyzingCode, setAnalyzingCode] = useState<string | null>(null)
  const [detail, setDetail] = useState<AnnouncementItem | null>(null)
  const [detailOpen, setDetailOpen] = useState(false)
  const [detailLoading, setDetailLoading] = useState(false)

  const daysNumber = Number(days)

  const rangeOptions = useMemo(() => [
    { value: '1', label: t('range.d1') },
    { value: '3', label: t('range.d3') },
    { value: '7', label: t('range.d7') },
    { value: '15', label: t('range.d15') },
  ], [t])

  const importanceOptions = useMemo(() => [
    { value: 'all', label: t('importanceFilter.all') },
    { value: '3', label: t('importanceFilter.important') },
    { value: '2', label: t('importanceFilter.watch') },
    { value: '1', label: t('importanceFilter.normal') },
  ], [t])

  const categoryLabels = useMemo<Record<string, string>>(() => ({
    cash_option: t('category.cash_option'),
    stabilize_price: t('category.stabilize_price'),
    stake_sweep: t('category.stake_sweep'),
    convertible_bond: t('category.convertible_bond'),
    increase: t('category.increase'),
    decrease: t('category.decrease'),
    private_placement: t('category.private_placement'),
    earnings: t('category.earnings'),
    restructuring: t('category.restructuring'),
    rename: t('category.rename'),
    unstar: t('category.unstar'),
    board_resolution: t('category.board_resolution'),
    dividend: t('category.dividend'),
    buyback: t('category.buyback'),
    regulatory: t('category.regulatory'),
    suspension: t('category.suspension'),
    routine: t('category.routine'),
  }), [t])

  const categoryOptions = useMemo(() => [
    { value: 'all', label: t('category.all') },
    { value: 'cash_option', label: t('category.cash_option') },
    { value: 'stake_sweep', label: t('category.stake_sweep') },
    { value: 'increase', label: t('category.increase') },
    { value: 'decrease', label: t('category.decrease') },
    { value: 'private_placement', label: t('category.private_placement') },
    { value: 'earnings', label: t('category.earnings') },
    { value: 'restructuring', label: t('category.restructuring') },
    { value: 'dividend', label: t('category.dividend') },
    { value: 'buyback', label: t('category.buyback') },
    { value: 'regulatory', label: t('category.regulatory') },
    { value: 'suspension', label: t('category.suspension') },
  ], [t])

  const levelLabel = useCallback((level: number) => {
    if (level >= 3) return t('level.important')
    if (level === 2) return t('level.watch')
    if (level === 1) return t('level.normal')
    return t('level.routine')
  }, [t])

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await listAnnouncements({
        days: daysNumber,
        minImportance: importance === 'all' ? 0 : Number(importance),
        categories: category === 'all' ? '' : category,
        keyword,
        includeSuppressed: showRoutine,
        limit: 100,
      })
      setItems(data.items)
      setTotal(data.total)
    } catch (error) {
      toast(errorMessage(error), 'error')
    } finally {
      setLoading(false)
    }
  }, [category, daysNumber, importance, keyword, showRoutine, toast])

  const loadDigest = useCallback(async () => {
    try {
      const [digestData, statsData] = await Promise.all([
        getAnnouncementDigest(daysNumber),
        getAnnouncementStats(daysNumber),
      ])
      setDigest(digestData)
      setStats(statsData)
    } catch (error) {
      toast(errorMessage(error), 'error')
    }
  }, [daysNumber, toast])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    void loadDigest()
  }, [loadDigest])

  const openDetail = async (item: AnnouncementItem) => {
    setDetail(item)
    setDetailOpen(true)
    setDetailLoading(true)
    try {
      const full = await getAnnouncement(item.art_code)
      setDetail(full)
    } catch (error) {
      toast(errorMessage(error), 'error')
    } finally {
      setDetailLoading(false)
    }
  }

  const handleRun = async () => {
    setBusy('run')
    try {
      const result = await runAnnouncements({ days: daysNumber, analyzeLimit: 10 })
      await Promise.all([load(), loadDigest()])
      const pushed = Boolean(result.push?.result?.success)
      const channels = result.push?.channels ?? 0
      toast(t('toasts.runDone', {
        fetched: result.refresh.fetched,
        inserted: result.refresh.inserted,
        analyzed: result.analyze?.analyzed ?? 0,
        channels: pushed ? channels : 0,
      }), 'success')
      if (!pushed) toast(t('toasts.pushFailed'), 'error')
    } catch (error) {
      toast(errorMessage(error), 'error')
    } finally {
      setBusy(null)
    }
  }

  const handleRefresh = async () => {
    setBusy('refresh')
    try {
      const result = await refreshAnnouncements(daysNumber)
      toast(t('toasts.refreshed', {
        fetched: result.fetched,
        inserted: result.inserted,
        updated: result.updated,
      }), 'success')
      await Promise.all([load(), loadDigest()])
    } catch (error) {
      toast(errorMessage(error), 'error')
    } finally {
      setBusy(null)
    }
  }

  const handleAnalyze = async () => {
    setBusy('analyze')
    try {
      const result = await analyzeAnnouncements({ days: daysNumber, limit: 10, minImportance: 2 })
      if (!result.candidates) {
        toast(t('toasts.analyzedEmpty'), 'info')
      } else if (result.failed) {
        toast(t('toasts.analyzedWithFailed', { analyzed: result.analyzed, failed: result.failed }), 'error')
      } else {
        toast(t('toasts.analyzed', { analyzed: result.analyzed }), 'success')
      }
      await Promise.all([load(), loadDigest()])
    } catch (error) {
      toast(errorMessage(error), 'error')
    } finally {
      setBusy(null)
    }
  }

  const handleAnalyzeOne = async (item: AnnouncementItem) => {
    setAnalyzingCode(item.art_code)
    try {
      const updated = await analyzeAnnouncement(item.art_code)
      setItems(previous => previous.map(row => (row.art_code === updated.art_code ? { ...row, ...updated } : row)))
      if (detail?.art_code === updated.art_code) setDetail(current => (current ? { ...current, ...updated } : current))
      toast(t('toasts.analyzedOne'), 'success')
    } catch (error) {
      toast(errorMessage(error), 'error')
    } finally {
      setAnalyzingCode(null)
    }
  }

  const handlePush = async () => {
    setBusy('push')
    try {
      const result = await pushAnnouncementDigest(daysNumber)
      if (result.result?.success) {
        toast(t('toasts.pushed', { channels: result.channels }), 'success')
      } else {
        toast(t('toasts.pushFailed'), 'error')
      }
    } catch (error) {
      toast(errorMessage(error), 'error')
    } finally {
      setBusy(null)
    }
  }

  const submitSearch = () => setKeyword(searchDraft.trim())

  const renderItem = (item: AnnouncementItem, compact = false) => (
    <div
      key={item.art_code}
      className="rounded-xl border border-border/70 bg-card p-3 transition-colors hover:border-border"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
            <Badge className={IMPORTANCE_CLASS[item.importance] ?? IMPORTANCE_CLASS[0]}>
              {levelLabel(item.importance)}
            </Badge>
            <span>{noticeDate(item.notice_date)}</span>
            <span className="truncate">{displaySymbols(item)}</span>
            {item.analyzed && item.tone ? (
              <span className={`font-medium ${marketSignTextClass(toneNumber(item.tone))}`}>{item.tone}</span>
            ) : null}
          </div>
          <div className="mt-1.5 flex items-start gap-1.5">
            <span className="line-clamp-2 text-[13px] font-medium leading-snug">{item.title}</span>
            {item.url ? (
              <a
                href={item.url}
                target="_blank"
                rel="noreferrer"
                className="mt-0.5 shrink-0 text-muted-foreground hover:text-primary"
                aria-label={t('actions.openOriginal')}
              >
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            ) : null}
          </div>
          {!compact && item.summary ? (
            <p className="mt-1 line-clamp-2 text-[12px] text-muted-foreground">{item.summary}</p>
          ) : null}
          {!compact && item.impact ? (
            <p className="mt-0.5 text-[12px] text-muted-foreground">{t('list.impact', { value: item.impact })}</p>
          ) : null}
          {item.categories.length ? (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {item.categories.slice(0, 4).map(name => (
                <span key={name} className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                  {categoryLabels[name] ?? name}
                </span>
              ))}
            </div>
          ) : null}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          {!compact && item.importance >= 2 ? (
            <Button
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-[11px]"
              disabled={analyzingCode === item.art_code}
              onClick={() => void handleAnalyzeOne(item)}
            >
              {analyzingCode === item.art_code ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              {item.analyzed ? t('actions.reanalyze') : t('actions.analyze')}
            </Button>
          ) : null}
          <Button variant="ghost" size="sm" className="h-7 px-2 text-[11px]" onClick={() => void openDetail(item)}>
            {t('actions.detail')}
            <ChevronRight className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>
    </div>
  )

  return (
    <div className="mx-auto w-full max-w-6xl space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-semibold">
            <Newspaper className="h-5 w-5 text-primary" />
            {t('title')}
          </h1>
          <p className="mt-1 text-[12px] text-muted-foreground">{t('description')}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Select value={days} onValueChange={setDays}>
            <SelectTrigger className="h-8 w-[130px] text-[12px]" aria-label={t('filters.range')}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {rangeOptions.map(option => (
                <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button size="sm" disabled={busy !== null} onClick={() => void handleRun()}>
            {busy === 'run' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
            {t('actions.run')}
          </Button>
          <Button variant="secondary" size="sm" disabled={busy !== null} onClick={() => void handleRefresh()}>
            {busy === 'refresh' ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
            {t('actions.refresh')}
          </Button>
          <Button variant="secondary" size="sm" disabled={busy !== null} onClick={() => void handleAnalyze()}>
            {busy === 'analyze' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
            {t('actions.analyze')}
          </Button>
          <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => void handlePush()}>
            {busy === 'push' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
            {t('actions.push')}
          </Button>
        </div>
      </div>

      {stats ? (
        <div className="flex flex-wrap gap-2 text-[11px] text-muted-foreground">
          <span className="rounded-lg bg-muted px-2 py-1">{t('stats.total', { value: stats.total })}</span>
          <span className="rounded-lg bg-rose-500/10 px-2 py-1 text-rose-600 dark:text-rose-400">
            {t('stats.important', { value: stats.important })}
          </span>
          <span className="rounded-lg bg-muted px-2 py-1">{t('stats.routine', { value: stats.routine })}</span>
          <span className="rounded-lg bg-muted px-2 py-1">{t('stats.analyzed', { value: stats.analyzed })}</span>
        </div>
      ) : null}

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="list">{t('tabs.list')}</TabsTrigger>
          <TabsTrigger value="digest">{t('tabs.digest')}</TabsTrigger>
        </TabsList>

        <TabsContent value="list">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <Select value={importance} onValueChange={setImportance}>
              <SelectTrigger className="h-8 w-[130px] text-[12px]" aria-label={t('filters.importance')}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {importanceOptions.map(option => (
                  <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={category} onValueChange={setCategory}>
              <SelectTrigger className="h-8 w-[140px] text-[12px]" aria-label={t('filters.category')}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {categoryOptions.map(option => (
                  <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <div className="flex items-center gap-1">
              <Input
                value={searchDraft}
                onChange={event => setSearchDraft(event.target.value)}
                onKeyDown={event => {
                  if (event.key === 'Enter') submitSearch()
                }}
                placeholder={t('filters.keyword')}
                className="h-8 w-[180px] text-[12px]"
              />
              <Button variant="ghost" size="sm" className="h-8 px-2" onClick={submitSearch} aria-label={t('actions.search')}>
                <Search className="h-4 w-4" />
              </Button>
            </div>
            <label className="ml-auto flex items-center gap-2 text-[12px] text-muted-foreground">
              <Switch checked={showRoutine} onCheckedChange={setShowRoutine} aria-label={t('filters.showRoutine')} />
              {t('filters.showRoutine')}
            </label>
          </div>

          {loading ? (
            <div className="flex items-center justify-center py-16 text-muted-foreground">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              {t('list.loading')}
            </div>
          ) : items.length === 0 ? (
            <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-border py-16 text-center">
              <Newspaper className="h-8 w-8 text-muted-foreground/60" />
              <p className="text-[13px] text-muted-foreground">{t('list.empty', { days: daysNumber })}</p>
            </div>
          ) : (
            <div className="space-y-2">
              {items.map(item => renderItem(item))}
              {total > items.length ? (
                <p className="py-2 text-center text-[11px] text-muted-foreground">
                  {t('list.truncated', { total, shown: items.length })}
                </p>
              ) : null}
            </div>
          )}
        </TabsContent>

        <TabsContent value="digest">
          {!digest ? (
            <div className="py-16 text-center text-[13px] text-muted-foreground">{t('digest.loading')}</div>
          ) : digest.sections.length === 0 ? (
            <div className="rounded-xl border border-dashed border-border py-16 text-center text-[13px] text-muted-foreground">
              {t('digest.empty', { days: digest.days })}
            </div>
          ) : (
            <div className="space-y-4">
              {digest.sections.map(section => (
                <section key={section.key}>
                  <h2 className="mb-2 text-[13px] font-semibold">
                    {section.title}
                    <span className="ml-1 text-[11px] font-normal text-muted-foreground">{section.items.length}</span>
                  </h2>
                  <div className="space-y-2">
                    {section.items.map(item => renderItem(item, true))}
                  </div>
                </section>
              ))}
            </div>
          )}
        </TabsContent>
      </Tabs>

      <Dialog open={detailOpen} onOpenChange={setDetailOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle className="pr-6 text-[15px] leading-snug">{detail?.title || t('detail.title')}</DialogTitle>
            <DialogDescription className="flex flex-wrap items-center gap-2 text-[11px]">
              {detail ? (
                <>
                  <span>{noticeDate(detail.notice_date, true)}</span>
                  <span>{displaySymbols(detail)}</span>
                </>
              ) : null}
            </DialogDescription>
            {detail ? (
              <div className="flex flex-wrap items-center gap-2 text-[11px]">
                <Badge className={IMPORTANCE_CLASS[detail.importance] ?? IMPORTANCE_CLASS[0]}>
                  {levelLabel(detail.importance)}
                </Badge>
                {detail.tone ? (
                  <span className={`font-medium ${marketSignTextClass(toneNumber(detail.tone))}`}>{detail.tone}</span>
                ) : null}
              </div>
            ) : null}
          </DialogHeader>
          <div className="space-y-3 text-[12px]">
            {detail?.summary ? (
              <div>
                <p className="text-muted-foreground">{t('detail.summary')}</p>
                <p className="mt-1">{detail.summary}</p>
              </div>
            ) : null}
            {detail?.impact ? (
              <div>
                <p className="text-muted-foreground">{t('detail.impact')}</p>
                <p className="mt-1">{detail.impact}</p>
              </div>
            ) : null}
            <div>
              <p className="text-muted-foreground">{t('detail.body')}</p>
              {detailLoading ? (
                <div className="flex items-center gap-2 py-6 text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  {t('detail.loading')}
                </div>
              ) : (
                <pre className="scrollbar mt-1 max-h-[45vh] overflow-y-auto whitespace-pre-wrap break-words rounded-lg bg-muted/50 p-3 font-sans text-[12px] leading-relaxed">
                  {detail?.fulltext || t('detail.empty')}
                </pre>
              )}
            </div>
            <div className="flex items-center justify-between">
              {detail?.url ? (
                <a
                  href={detail.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-[12px] text-primary hover:underline"
                >
                  {t('detail.open')}
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              ) : <span />}
              {detail ? (
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={analyzingCode === detail.art_code}
                  onClick={() => void handleAnalyzeOne(detail)}
                >
                  {analyzingCode === detail.art_code ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Sparkles className="h-4 w-4" />
                  )}
                  {t('actions.analyze')}
                </Button>
              ) : null}
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}
