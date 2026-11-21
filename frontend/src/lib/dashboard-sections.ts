export const DASHBOARD_SECTION_IDS = [
  'portfolio',
  'indices',
  'commodities',
  'fearGreed',
  'defensiveTop',
  'marketMap',
  'announcements',
  'calendar',
  'important',
  'health',
  'brief',
] as const

export type DashboardSectionId = (typeof DASHBOARD_SECTION_IDS)[number]

export const DASHBOARD_SECTIONS_STORAGE_KEY = 'panwatch_dashboard_sections_v1'

export const DEFAULT_DASHBOARD_SECTIONS: DashboardSectionId[] = [...DASHBOARD_SECTION_IDS]

export function isDashboardSectionId(value: unknown): value is DashboardSectionId {
  return typeof value === 'string' && (DASHBOARD_SECTION_IDS as readonly string[]).includes(value)
}

/** 保留用户隐藏掉全部板块的意图，只丢弃未知项与重复项。 */
export function normalizeDashboardSections(value: unknown): DashboardSectionId[] {
  if (!Array.isArray(value)) return [...DEFAULT_DASHBOARD_SECTIONS]
  const seen = new Set<DashboardSectionId>()
  value.forEach((item) => {
    if (isDashboardSectionId(item)) seen.add(item)
  })
  return DASHBOARD_SECTION_IDS.filter((id) => seen.has(id))
}
