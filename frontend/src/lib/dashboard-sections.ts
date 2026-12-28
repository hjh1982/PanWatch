export const DASHBOARD_SECTION_IDS = [
  'portfolio',
  'indices',
  'commodities',
  'defensiveTop',
  'marketBreadth',
  'etfIndexRank',
  'brief',
] as const

export type DashboardSectionId = (typeof DASHBOARD_SECTION_IDS)[number]

export const DASHBOARD_SECTIONS_STORAGE_KEY = 'panwatch_dashboard_sections_v1'

export const DASHBOARD_SECTIONS_MIGRATION_KEY = 'panwatch_dashboard_sections_migrated_v2'

export const DEFAULT_DASHBOARD_SECTIONS: DashboardSectionId[] = [...DASHBOARD_SECTION_IDS]

/** 由其他页面并入首页的板块：旧存储里没有，首次升级时默认补上。 */
const MERGED_INTO_HOME_SECTIONS: DashboardSectionId[] = ['marketBreadth', 'etfIndexRank']

/** 已改名的板块：旧存储里的 id 读出来时映射到新 id，避免用户隐藏/顺序丢失。 */
const RENAMED_SECTION_IDS: Record<string, DashboardSectionId> = {
  marketMap: 'marketBreadth',
}

export function isDashboardSectionId(value: unknown): value is DashboardSectionId {
  return typeof value === 'string' && (DASHBOARD_SECTION_IDS as readonly string[]).includes(value)
}

/** 把存储里的旧 id 归一到当前 id，未知项返回 null。 */
function canonicalSectionId(value: unknown): DashboardSectionId | null {
  if (typeof value !== 'string') return null
  const mapped = RENAMED_SECTION_IDS[value] ?? value
  return isDashboardSectionId(mapped) ? mapped : null
}

/** 保留用户隐藏掉全部板块的意图，只丢弃未知项与重复项。 */
export function normalizeDashboardSections(value: unknown): DashboardSectionId[] {
  if (!Array.isArray(value)) return [...DEFAULT_DASHBOARD_SECTIONS]
  const seen = new Set<DashboardSectionId>()
  value.forEach((item) => {
    const id = canonicalSectionId(item)
    if (id) seen.add(id)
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
