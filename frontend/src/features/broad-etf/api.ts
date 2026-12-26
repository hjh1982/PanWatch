import { fetchAPI } from '@panwatch/api/client'
import type { BroadConfig, BroadDashboard } from './types'

interface DashboardQuery {
  date?: string | null
  days?: number
  sections?: string
  refresh?: boolean
}

function buildQuery(options: DashboardQuery): string {
  const params = new URLSearchParams()
  if (options.date) params.set('date', options.date)
  if (options.days !== undefined) params.set('days', String(options.days))
  if (options.sections) params.set('sections', options.sections)
  if (options.refresh) params.set('refresh', '1')
  const query = params.toString()
  return query ? `?${query}` : ''
}

export const broadEtfApi = {
  dashboard: (options: DashboardQuery = {}) =>
    fetchAPI<BroadDashboard>(`/etf-shares/broad-etf/dashboard${buildQuery(options)}`, {
      timeoutMs: 90_000,
    }),
  refresh: (options: DashboardQuery = {}) =>
    fetchAPI<BroadDashboard>(`/etf-shares/broad-etf/refresh${buildQuery(options)}`, {
      method: 'POST',
      timeoutMs: 120_000,
    }),
  config: () =>
    fetchAPI<BroadConfig>('/etf-shares/broad-etf/config', { timeoutMs: 30_000 }),
  saveConfig: (config: BroadConfig) =>
    fetchAPI<BroadConfig>('/etf-shares/broad-etf/config', {
      method: 'PUT',
      body: JSON.stringify(config),
    }),
  testNotify: () =>
    fetchAPI<{ success: boolean; error?: string; channels?: number }>(
      '/etf-shares/broad-etf/test-notify',
      { method: 'POST', timeoutMs: 30_000 },
    ),
}
