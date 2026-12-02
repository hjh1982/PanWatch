import { useCallback, useEffect, useMemo } from 'react'
import {
  DASHBOARD_SECTIONS_MIGRATION_KEY,
  DASHBOARD_SECTIONS_STORAGE_KEY,
  DEFAULT_DASHBOARD_SECTIONS,
  migrateDashboardSections,
  normalizeDashboardSections,
  type DashboardSectionId,
} from '@/lib/dashboard-sections'
import { useLocalStorage } from '@/lib/utils'

export function useDashboardSections() {
  const [sections, setSections] = useLocalStorage<DashboardSectionId[]>(
    DASHBOARD_SECTIONS_STORAGE_KEY,
    DEFAULT_DASHBOARD_SECTIONS,
  )

  useEffect(() => {
    if (localStorage.getItem(DASHBOARD_SECTIONS_MIGRATION_KEY)) return
    localStorage.setItem(DASHBOARD_SECTIONS_MIGRATION_KEY, '1')
    setSections((prev) => migrateDashboardSections(prev) ?? prev)
  }, [setSections])

  const visible = useMemo(
    () => new Set(normalizeDashboardSections(sections)),
    [sections],
  )

  const toggle = useCallback((id: DashboardSectionId) => {
    setSections((prev) => {
      const current = normalizeDashboardSections(prev)
      return current.includes(id)
        ? current.filter((sectionId) => sectionId !== id)
        : normalizeDashboardSections([...current, id])
    })
  }, [setSections])

  const showAll = useCallback(() => {
    setSections([...DEFAULT_DASHBOARD_SECTIONS])
  }, [setSections])

  return {
    visible,
    toggle,
    showAll,
    count: visible.size,
    allVisible: visible.size === DEFAULT_DASHBOARD_SECTIONS.length,
  }
}
