import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { MarketColorProvider } from '@/hooks/use-market-colors'
import { IndustryBubbleChart } from '@/features/industry-bubbles/IndustryBubbleChart'
import type { BubbleInput } from '@/features/industry-bubbles/layout'

const nodes: BubbleInput[] = [
  { id: 'a', name: '半导体', value: 3e11, changePct: 1.2 },
  { id: 'b', name: '银行Ⅱ', value: 2e11, changePct: -0.5 },
]

function renderChart(onSelect: (id: string) => void) {
  return render(
    <MarketColorProvider>
      <IndustryBubbleChart nodes={nodes} onSelect={onSelect} />
    </MarketColorProvider>,
  )
}

describe('IndustryBubbleChart', () => {
  it('calls onSelect with the bubble id on click', () => {
    const onSelect = vi.fn()
    renderChart(onSelect)

    fireEvent.click(screen.getByText('半导体'))
    expect(onSelect).toHaveBeenCalledWith('a')
  })

  it('renders every bubble name', () => {
    renderChart(() => undefined)
    expect(screen.getByText('半导体')).toBeTruthy()
    expect(screen.getByText('银行Ⅱ')).toBeTruthy()
  })
})
