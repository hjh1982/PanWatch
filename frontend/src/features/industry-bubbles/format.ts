/** 金额/市值格式化:人民币元 → 万亿/亿/万。 */

export function formatCap(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—'
  const abs = Math.abs(value)
  if (abs >= 1e12) return `${(value / 1e12).toFixed(2)}万亿`
  if (abs >= 1e8) return `${(value / 1e8).toFixed(1)}亿`
  if (abs >= 1e4) return `${(value / 1e4).toFixed(1)}万`
  return `${value.toFixed(0)}`
}

export function formatTurnover(value: number | null | undefined): string {
  return formatCap(value)
}

export function formatPct(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—'
  const sign = value > 0 ? '+' : ''
  return `${sign}${value.toFixed(2)}%`
}

/** epoch 秒/毫秒 → 本地日期时间字符串;无法解析时返回空串。 */
export function formatEpoch(epoch: number | null | undefined): string {
  if (epoch == null || !Number.isFinite(epoch)) return ''
  const ms = epoch < 1e12 ? epoch * 1000 : epoch
  const d = new Date(ms)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleString()
}
