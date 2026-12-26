import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ChevronDown, ChevronUp, Loader2, RefreshCw } from 'lucide-react'
import { Button } from '@panwatch/base-ui/components/ui/button'
import { Input } from '@panwatch/base-ui/components/ui/input'
import { Label } from '@panwatch/base-ui/components/ui/label'
import { Switch } from '@panwatch/base-ui/components/ui/switch'
import { useToast } from '@panwatch/base-ui/components/ui/toast'
import { broadEtfApi } from './api'
import type { BroadConfig } from './types'

interface SettingsSectionProps {
  config: BroadConfig | null
  loading: boolean
  error: string | null
  onSaved: (config: BroadConfig) => void
  onRetry: () => void
}

type NumberFieldKey =
  | 'volume_ratio_threshold'
  | 'premium_threshold_pct'
  | 'min_turnover_yi'
  | 'daily_net_buy_threshold_yi'
  | 'cooldown_minutes'

const BOOLEAN_FIELDS = [
  { key: 'enabled', labelKey: 'etfShares.broadEtf.settings.enabled' },
  { key: 'intraday_alerts', labelKey: 'etfShares.broadEtf.settings.intradayAlerts' },
  { key: 'post_close_alerts', labelKey: 'etfShares.broadEtf.settings.postCloseAlerts' },
] as const

const NUMBER_FIELDS: ReadonlyArray<{
  key: NumberFieldKey
  labelKey:
    | 'etfShares.broadEtf.settings.volumeRatioThreshold'
    | 'etfShares.broadEtf.settings.premiumThresholdPct'
    | 'etfShares.broadEtf.settings.minTurnoverYi'
    | 'etfShares.broadEtf.settings.dailyNetBuyThresholdYi'
    | 'etfShares.broadEtf.settings.cooldownMinutes'
  step: number
}> = [
  {
    key: 'volume_ratio_threshold',
    labelKey: 'etfShares.broadEtf.settings.volumeRatioThreshold',
    step: 0.1,
  },
  {
    key: 'premium_threshold_pct',
    labelKey: 'etfShares.broadEtf.settings.premiumThresholdPct',
    step: 0.05,
  },
  {
    key: 'min_turnover_yi',
    labelKey: 'etfShares.broadEtf.settings.minTurnoverYi',
    step: 1,
  },
  {
    key: 'daily_net_buy_threshold_yi',
    labelKey: 'etfShares.broadEtf.settings.dailyNetBuyThresholdYi',
    step: 5,
  },
  {
    key: 'cooldown_minutes',
    labelKey: 'etfShares.broadEtf.settings.cooldownMinutes',
    step: 5,
  },
]

export function SettingsSection({
  config,
  loading,
  error,
  onSaved,
  onRetry,
}: SettingsSectionProps) {
  const { t } = useTranslation('configuration')
  const { toast } = useToast()
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<BroadConfig | null>(config)
  const dirty = useRef(false)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)

  useEffect(() => {
    if (config && !dirty.current) setDraft(config)
  }, [config])

  const updateBoolean = (key: (typeof BOOLEAN_FIELDS)[number]['key'], checked: boolean) => {
    dirty.current = true
    setDraft((current) => (current ? { ...current, [key]: checked } : current))
  }

  const updateNumber = (key: NumberFieldKey, raw: string) => {
    if (raw.trim() === '') return
    const value = Number(raw)
    if (!Number.isFinite(value)) return
    dirty.current = true
    setDraft((current) => (current ? { ...current, [key]: value } : current))
  }

  const saveConfig = async () => {
    if (!draft || saving) return
    setSaving(true)
    try {
      const saved = await broadEtfApi.saveConfig(draft)
      dirty.current = false
      setDraft(saved)
      onSaved(saved)
      toast(t('etfShares.broadEtf.settings.saved'), 'success')
    } catch (saveError) {
      toast(
        saveError instanceof Error
          ? saveError.message
          : t('etfShares.broadEtf.settings.saveFailed'),
        'error',
      )
    } finally {
      setSaving(false)
    }
  }

  const testNotify = async () => {
    if (testing) return
    setTesting(true)
    try {
      const result = await broadEtfApi.testNotify()
      if (result.success) {
        toast(
          t('etfShares.broadEtf.settings.testSent', { channels: result.channels ?? 0 }),
          'success',
        )
      } else {
        toast(result.error || t('etfShares.broadEtf.settings.testFailed'), 'error')
      }
    } catch (notifyError) {
      toast(
        notifyError instanceof Error
          ? notifyError.message
          : t('etfShares.broadEtf.settings.testFailed'),
        'error',
      )
    } finally {
      setTesting(false)
    }
  }

  return (
    <section id="broad-etf-settings" className="card scroll-mt-32 overflow-hidden md:scroll-mt-36">
      <button
        type="button"
        onClick={() => setOpen((current) => !current)}
        aria-expanded={open}
        className="flex w-full flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-left transition-colors hover:bg-accent/30"
      >
        <span className="flex items-center gap-2">
          <span className="text-[13px] font-semibold">
            {t('etfShares.broadEtf.settings.title')}
          </span>
          <span className="text-[11px] text-muted-foreground">
            {t('etfShares.broadEtf.settings.hint')}
          </span>
        </span>
        <span className="flex items-center gap-1 text-[11px] text-muted-foreground">
          {open
            ? t('etfShares.broadEtf.settings.collapse')
            : t('etfShares.broadEtf.settings.expand')}
          {open ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
        </span>
      </button>

      {open && (
        <div className="border-t border-border/60 p-4">
          {loading && !draft ? (
            <div className="flex h-[80px] items-center justify-center gap-2 text-[12px] text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
              {t('etfShares.broadEtf.settings.loading')}
            </div>
          ) : error && !draft ? (
            <div className="flex h-[80px] flex-col items-center justify-center gap-2 text-center text-[12px] text-muted-foreground">
              <p>{error}</p>
              <Button variant="outline" size="sm" onClick={onRetry}>
                <RefreshCw className="h-3.5 w-3.5" />
                {t('etfShares.broadEtf.settings.retry')}
              </Button>
            </div>
          ) : draft ? (
            <div className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-3">
                {BOOLEAN_FIELDS.map((field) => (
                  <div
                    key={field.key}
                    className="flex items-center justify-between gap-2 rounded-lg border border-border/60 px-3 py-2"
                  >
                    <Label className="text-[12px]">{t(field.labelKey)}</Label>
                    <Switch
                      checked={draft[field.key]}
                      onCheckedChange={(checked) => updateBoolean(field.key, checked)}
                      aria-label={t(field.labelKey)}
                    />
                  </div>
                ))}
              </div>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                {NUMBER_FIELDS.map((field) => (
                  <div key={field.key} className="space-y-1">
                    <Label className="text-[11px] text-muted-foreground">
                      {t(field.labelKey)}
                    </Label>
                    <Input
                      type="number"
                      step={field.step}
                      value={String(draft[field.key] ?? '')}
                      onChange={(event) => updateNumber(field.key, event.target.value)}
                      className="h-8 text-[12px]"
                    />
                  </div>
                ))}
              </div>
              <p className="text-[11px] text-muted-foreground/80">
                {t('etfShares.broadEtf.settings.fixedHint')}
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <Button size="sm" onClick={() => void saveConfig()} disabled={saving || testing}>
                  {saving
                    ? t('etfShares.broadEtf.settings.saving')
                    : t('etfShares.broadEtf.settings.save')}
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void testNotify()}
                  disabled={saving || testing}
                >
                  {testing
                    ? t('etfShares.broadEtf.settings.testing')
                    : t('etfShares.broadEtf.settings.test')}
                </Button>
                {error && (
                  <span className="text-[11px] text-amber-700 dark:text-amber-400">{error}</span>
                )}
              </div>
            </div>
          ) : null}
        </div>
      )}
    </section>
  )
}
