/**
 * 气泡云布局:面积(半径平方)正比于成交额,同心圆环贪心摆放,构造上保证互不重叠。
 * 纯函数,便于单测;不依赖 DOM/SVG。
 */

export interface BubbleInput {
  id: string
  name: string
  /** 用于定大小的数值(成交额),null/0 时落到最小半径 */
  value: number | null
  changePct: number | null
}

export interface PositionedBubble extends BubbleInput {
  x: number
  y: number
  r: number
}

export const VIEW_W = 1000
export const VIEW_H = 640
export const GAP = 6
const MIN_R = 20
const MAX_R = 56

export interface PackOptions {
  viewW?: number
  viewH?: number
  centerX?: number
  centerY?: number
}

function radiusFor(value: number | null, maxValue: number, k: number): number {
  if (value == null || !Number.isFinite(value) || value <= 0 || maxValue <= 0) return MIN_R
  return Math.max(MIN_R, k * Math.sqrt(value))
}

/**
 * 计算气泡位置。先按市值降序,从圆心沿同心圆环逐圈找第一个不重叠的位置。
 * 候选位按圆环展开,重叠判定提前退出;放不下时退到重叠最小的候选位。
 */
export function packBubbles(items: BubbleInput[], opts?: PackOptions): PositionedBubble[] {
  const viewW = opts?.viewW ?? VIEW_W
  const viewH = opts?.viewH ?? VIEW_H
  const cx = opts?.centerX ?? viewW / 2
  const cy = opts?.centerY ?? viewH / 2

  const maxValue = items.reduce((acc, it) => Math.max(acc, it.value ?? 0), 0)
  const ordered = [...items].sort((a, b) => (b.value ?? 0) - (a.value ?? 0))

  const maxRing = Math.hypot(viewW, viewH) / 2
  const k = MAX_R / Math.sqrt(maxValue || 1)
  const placed: PositionedBubble[] = []

  for (const it of ordered) {
    const r = radiusFor(it.value, maxValue, k)
    let x = cx
    let y = cy
    let located = false
    let bestScore = Number.POSITIVE_INFINITY
    let bestX = cx
    let bestY = cy

    for (let ring = 0; ring <= maxRing && !located; ring += 7) {
      const count = Math.max(1, Math.round((2 * Math.PI * ring) / 7))
      for (let kIdx = 0; kIdx < count; kIdx += 1) {
        const angle = (kIdx / count) * 2 * Math.PI + ring * 0.35
        const px = cx + ring * Math.cos(angle)
        const py = cy + ring * Math.sin(angle)
        if (px < r || px > viewW - r || py < r || py > viewH - r) continue

        let overlap = 0
        for (const p of placed) {
          const dist = Math.hypot(p.x - px, p.y - py)
          overlap += Math.max(0, p.r + r + GAP - dist)
          if (overlap > 0 && overlap >= bestScore) break
        }
        if (overlap < bestScore) {
          bestScore = overlap
          bestX = px
          bestY = py
        }
        if (overlap === 0) {
          x = px
          y = py
          located = true
          break
        }
      }
    }

    placed.push({ ...it, x: located ? x : bestX, y: located ? y : bestY, r })
  }

  return placed
}
