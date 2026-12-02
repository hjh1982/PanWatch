export const DASHBOARD_SECTION_IDS = [
  'portfolio',
  'indices',
  'commodities',
  'defensiveTop',
  'marketMap',
  'etfIndexRank',
  'brief',
] as const

export type DashboardSectionId = (typeof DASHBOARD_SECTION_IDS)[number]

export const DASHBOARD_SECTIONS_STORAGE_KEY = 'panwatch_dashboard_sections_v1'

export const DASHBOARD_SECTIONS_MIGRATION_KEY = 'panwatch_dashboard_sections_migrated_v2'

export const DEFAULT_DASHBOARD_SECTIONS: DashboardSectionId[] = [...DASHBOARD_SECTION_IDS]

/** 由其他页面并入首页的板块：旧存储里没有，首次升级时默认补上。 */
const MERGED_INTO_HOME_SECTIONS: DashboardSectionId[] = ['marketMap', 'etfIndexRank']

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

/** 升级迁移：把旧存储里不存在的「并入首页」板块补为可见；无需迁移时返回 null。 */
export function migrateDashboardSections(value: unknown): DashboardSectionId[] | null {
  if (!Array.isArray(value)) return null
  const current = normalizeDashboardSections(value)
  const missing = MERGED_INTO_HOME_SECTIONS.filter((id) => !current.includes(id))
  if (missing.length === 0) return null
  return normalizeDashboardSections([...current, ...missing])
}
