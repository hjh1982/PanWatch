import { LayoutGrid } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Button } from '@panwatch/base-ui/components/ui/button'
import { Switch } from '@panwatch/base-ui/components/ui/switch'
import {
  DASHBOARD_SECTION_IDS,
  type DashboardSectionId,
} from '@/lib/dashboard-sections'

interface HomeSectionsSettingsProps {
  visible: Set<DashboardSectionId>
  onToggle: (id: DashboardSectionId) => void
  onShowAll: () => void
  className?: string
}

export default function HomeSectionsSettings({
  visible,
  onToggle,
  onShowAll,
  className = '',
}: HomeSectionsSettingsProps) {
  const { t } = useTranslation('configuration')
  const configT = t as unknown as (key: string, options?: Record<string, unknown>) => string

  return (
    <section id="sec-home-sections" className={`card p-4 md:p-5 ${className}`}>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex items-start gap-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <LayoutGrid className="h-3.5 w-3.5" />
          </div>
          <div className="min-w-0">
            <h3 className="text-[12px] md:text-[13px] font-semibold text-foreground">
              {configT('configuration:settingsPage.homeSections.title')}
            </h3>
            <p className="mt-0.5 text-[10px] leading-4 text-muted-foreground">
              {configT('configuration:settingsPage.homeSections.description')}
            </p>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <span className="text-[10px] text-muted-foreground">
            {configT('configuration:settingsPage.homeSections.counter', {
              count: visible.size,
              total: DASHBOARD_SECTION_IDS.length,
            })}
          </span>
          <Button
            variant="secondary"
            size="sm"
            className="h-8"
            disabled={visible.size === DASHBOARD_SECTION_IDS.length}
            onClick={onShowAll}
          >
            {configT('configuration:settingsPage.homeSections.showAll')}
          </Button>
        </div>
      </div>
      <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {DASHBOARD_SECTION_IDS.map((id) => {
          const shown = visible.has(id)
          const label = configT(`configuration:settingsPage.homeSections.items.${id}.label`)
          return (
            <div
              key={id}
              className={`flex items-start justify-between gap-3 rounded-xl border p-3 transition-colors ${shown ? 'border-primary/25 bg-primary/[0.03]' : 'border-border/50 bg-accent/10'}`}
            >
              <button
                type="button"
                onClick={() => onToggle(id)}
                className="min-w-0 flex-1 text-left"
              >
                <span className="block text-[11px] font-medium text-foreground">{label}</span>
                <span className="mt-0.5 block text-[10px] leading-4 text-muted-foreground">
                  {configT(`configuration:settingsPage.homeSections.items.${id}.description`)}
                </span>
              </button>
              <Switch
                checked={shown}
                onCheckedChange={() => onToggle(id)}
                aria-label={label}
              />
            </div>
          )
        })}
      </div>
    </section>
  )
}
