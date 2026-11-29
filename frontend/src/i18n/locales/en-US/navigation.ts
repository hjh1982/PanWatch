import type { TranslationShape } from '../../resource-types'
import { navigation as zhNavigation } from '../zh-CN/navigation'

export const navigation = {
  items: {
    home: 'Home',
    marketMap: 'Market map',
    portfolio: 'Portfolio',
    etfShares: 'Statistics',
    opportunities: 'Opportunities',
    paperTrading: 'Paper trading',
    assistant: 'Assistant',
    alerts: 'Alerts',
    agents: 'Agents',
    evaluations: 'Evaluation',
    announcements: 'Announcements',
    history: 'History',
    dataSources: 'Data sources',
    settings: 'Settings',
  },
} as const satisfies TranslationShape<typeof zhNavigation>
