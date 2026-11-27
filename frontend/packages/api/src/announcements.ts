import { fetchAPI } from './client'

export interface AnnouncementItem {
  art_code: string
  symbols: string[]
  names: string[]
  title: string
  notice_date: string
  column_type: string
  event_type: string
  importance: number
  importance_label: string
  categories: string[]
  suppressed: boolean
  url: string
  pdf_url: string
  summary: string
  impact: string
  tone: string
  llm_model: string
  analyzed: boolean
  display?: string
  time?: string
  fulltext?: string
}

export interface AnnouncementList {
  items: AnnouncementItem[]
  total: number
  limit: number
  offset: number
}

export interface AnnouncementStats {
  total: number
  routine: number
  important: number
  analyzed: number
  by_importance: Record<string, number>
}

export interface AnnouncementSection {
  key: string
  title: string
  items: AnnouncementItem[]
}

export interface AnnouncementDigest {
  generated_at: string
  days: number
  total: number
  important: number
  routine: number
  shown: number
  sections: AnnouncementSection[]
  text: string
}

export interface AnnouncementListParams {
  days?: number
  symbols?: string
  categories?: string
  minImportance?: number
  keyword?: string
  includeSuppressed?: boolean
  limit?: number
  offset?: number
}

function query(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === '') continue
    search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export function listAnnouncements(params: AnnouncementListParams = {}): Promise<AnnouncementList> {
  return fetchAPI<AnnouncementList>(`/announcements${query({
    days: params.days,
    symbols: params.symbols,
    categories: params.categories,
    min_importance: params.minImportance,
    keyword: params.keyword,
    include_suppressed: params.includeSuppressed,
    limit: params.limit,
    offset: params.offset,
  })}`)
}

export function getAnnouncement(artCode: string): Promise<AnnouncementItem> {
  return fetchAPI<AnnouncementItem>(`/announcements/${encodeURIComponent(artCode)}`)
}

export function getAnnouncementStats(days = 3): Promise<AnnouncementStats> {
  return fetchAPI<AnnouncementStats>(`/announcements/stats?days=${days}`)
}

export function getAnnouncementDigest(days = 1): Promise<AnnouncementDigest> {
  return fetchAPI<AnnouncementDigest>(`/announcements/digest?days=${days}`)
}

export function refreshAnnouncements(days = 2): Promise<{ fetched: number; inserted: number; updated: number; stats: AnnouncementStats }> {
  return fetchAPI(`/announcements/refresh`, {
    method: 'POST',
    body: JSON.stringify({ days }),
    timeoutMs: 120000,
  })
}

export function analyzeAnnouncements(params: {
  days?: number
  limit?: number
  minImportance?: number
  reanalyze?: boolean
  modelId?: number
} = {}): Promise<{ candidates: number; analyzed: number; failed: number }> {
  return fetchAPI(`/announcements/analyze`, {
    method: 'POST',
    body: JSON.stringify({
      days: params.days ?? 2,
      limit: params.limit ?? 10,
      min_importance: params.minImportance ?? 2,
      reanalyze: params.reanalyze ?? false,
      model_id: params.modelId,
    }),
    timeoutMs: 180000,
  })
}

export function analyzeAnnouncement(artCode: string, modelId?: number): Promise<AnnouncementItem> {
  return fetchAPI<AnnouncementItem>(`/announcements/${encodeURIComponent(artCode)}/analyze`, {
    method: 'POST',
    body: JSON.stringify({ model_id: modelId }),
    timeoutMs: 120000,
  })
}

export function pushAnnouncementDigest(days = 1): Promise<{ channels: number; result: Record<string, unknown> }> {
  return fetchAPI(`/announcements/push`, {
    method: 'POST',
    body: JSON.stringify({ days }),
  })
}

export interface AnnouncementRunResult {
  refresh: { fetched: number; inserted: number; updated: number; start: string; end: string; stats: AnnouncementStats }
  analyze?: { candidates?: number; analyzed?: number; failed?: number; error?: string }
  push?: { channels?: number; result?: Record<string, unknown>; error?: string }
}

export function runAnnouncements(params: { days?: number; analyzeLimit?: number } = {}): Promise<AnnouncementRunResult> {
  return fetchAPI<AnnouncementRunResult>(`/announcements/run`, {
    method: 'POST',
    body: JSON.stringify({
      days: params.days ?? 2,
      analyze_limit: params.analyzeLimit ?? 10,
    }),
    timeoutMs: 240000,
  })
}
