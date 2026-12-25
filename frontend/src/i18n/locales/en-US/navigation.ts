import type { TranslationShape } from '../../resource-types'
import { navigation as zhNavigation } from '../zh-CN/navigation'

export const navigation = {
  items: {
    gettingStarted: 'Guide center',
    home: 'Home',
    portfolio: 'Portfolio',
    etfShares: 'Statistics',
    opportunities: 'Opportunities',
    paperTrading: 'Paper trading',
    assistant: 'Assistant',
    alerts: 'Alerts',
    mainlines: 'Mainlines',
    agents: 'Agents',
    evaluations: 'Evaluation',
    announcements: 'Announcements',
    history: 'History',
    dataSources: 'Data sources',
    mcp: 'MCP',
    settings: 'Settings',
  },
} as const satisfies TranslationShape<typeof zhNavigation>
