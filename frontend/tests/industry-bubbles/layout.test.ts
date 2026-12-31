import { describe, expect, it } from 'vitest'

import { packBubbles, GAP, VIEW_H, VIEW_W, type BubbleInput } from '@/features/industry-bubbles/layout'

const nodes: BubbleInput[] = [
  { id: 'a', name: '大盘股', value: 3e11, changePct: 2.1 },
  { id: 'b', name: '中盘股', value: 1e11, changePct: -1.3 },
  { id: 'c', name: '小盘股', value: 2e10, changePct: 0.2 },
  { id: 'd', name: '无市值', value: null, changePct: null },
]

describe('packBubbles', () => {
  it('keeps every bubble inside the view bounds', () => {
    const bubbles = packBubbles(nodes)
    expect(bubbles).toHaveLength(nodes.length)
    for (const b of bubbles) {
      expect(b.x).toBeGreaterThanOrEqual(b.r)
      expect(b.x).toBeLessThanOrEqual(VIEW_W - b.r)
      expect(b.y).toBeGreaterThanOrEqual(b.r)
      expect(b.y).toBeLessThanOrEqual(VIEW_H - b.r)
    }
  })

  it('scales radius with market cap and falls back to min radius', () => {
    const bubbles = packBubbles(nodes)
    const byId = Object.fromEntries(bubbles.map((b) => [b.id, b]))
    expect(byId.a.r).toBeGreaterThan(byId.b.r)
    expect(byId.b.r).toBeGreaterThan(byId.c.r)
    expect(byId.d.r).toBeLessThanOrEqual(byId.c.r)
  })

  it('orders bubbles by value descending', () => {
    const bubbles = packBubbles(nodes)
    expect(bubbles.map((b) => b.id)).toEqual(['a', 'b', 'c', 'd'])
  })

  it('does not overlap any pair', () => {
    const bubbles = packBubbles(nodes)
    for (let i = 0; i < bubbles.length; i += 1) {
      for (let j = i + 1; j < bubbles.length; j += 1) {
        const a = bubbles[i]
        const b = bubbles[j]
        const dist = Math.hypot(b.x - a.x, b.y - a.y)
        expect(dist).toBeGreaterThanOrEqual(a.r + b.r + GAP - 0.5)
      }
    }
  })

  it('scales to a dense industry-sized set without overlap', () => {
    const dense: BubbleInput[] = Array.from({ length: 128 }, (_, i) => ({
      id: `s${i}`,
      name: `行业${i}`,
      value: 2.5e11 * Math.pow(0.93, i),
      changePct: (i % 5) - 2,
    }))
    const bubbles = packBubbles(dense)
    expect(bubbles).toHaveLength(128)
    for (let i = 0; i < bubbles.length; i += 1) {
      for (let j = i + 1; j < bubbles.length; j += 1) {
        const a = bubbles[i]
        const b = bubbles[j]
        const dist = Math.hypot(b.x - a.x, b.y - a.y)
        expect(dist).toBeGreaterThanOrEqual(a.r + b.r + GAP - 0.5)
      }
    }
  })

  it('keeps bubbles inside a custom split-column viewport', () => {
    const colW = VIEW_W / 2
    const colH = VIEW_H - 44
    const bubbles = packBubbles(nodes, { viewW: colW, viewH: colH, centerX: colW / 2, centerY: colH / 2 })
    expect(bubbles).toHaveLength(nodes.length)
    for (const b of bubbles) {
      expect(b.x).toBeGreaterThanOrEqual(b.r)
      expect(b.x).toBeLessThanOrEqual(colW - b.r)
      expect(b.y).toBeGreaterThanOrEqual(b.r)
      expect(b.y).toBeLessThanOrEqual(colH - b.r)
    }
  })
})
