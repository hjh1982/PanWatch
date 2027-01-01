import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchAPI } from '@panwatch/api/client'
import EtfSharesPage from '@/pages/EtfShares'

vi.mock('@panwatch/api/client', () => ({ fetchAPI: vi.fn() }))
vi.mock('@/components/CashOptionPanel', () => ({
  default: () => <div>现金选择权面板</div>,
}))
vi.mock('@/components/BuybackCancelPanel', () => ({
  default: () => <div>回购注销面板</div>,
}))

const catalog = {
  default_group: 'hs300',
  default_days: 90,
  allowed_days: [30, 60, 90, 120, 250],
  groups: [
    {
      id: 'hs300',
      label: '沪深300 ETF',
      category: 'broad',
      available: true,
      accent: '#e5484d',
      funds: [
        { code: '510300', name: '沪深300ETF华泰柏瑞' },
        { code: '510310', name: '沪深300ETF易方达' },
        { code: '510330', name: '沪深300ETF华夏' },
        { code: '159919', name: '沪深300ETF嘉实' },
        { code: '515330', name: '沪深300ETF天弘' },
      ],
    },
    {
      id: 'sz50',
      label: '上证50 ETF',
      category: 'broad',
      available: true,
      accent: '#f59e0b',
      funds: [
        { code: '510050', name: '上证50ETF华夏' },
        { code: '510800', name: '上证50ETF建信' },
        { code: '510710', name: '上证50ETF博时' },
        { code: '510850', name: '上证50ETF工银' },
        { code: '510600', name: '上证50ETF申万菱信' },
      ],
    },
    {
      id: 'zz500',
      label: '中证500 ETF',
      category: 'broad',
      available: true,
      accent: '#3b82f6',
      funds: [
        { code: '510500', name: '中证500ETF南方' },
        { code: '159922', name: '中证500ETF嘉实' },
        { code: '512500', name: '中证500ETF华夏' },
        { code: '510580', name: '中证500ETF易方达' },
        { code: '510510', name: '中证500ETF广发' },
      ],
    },
    {
      id: 'cyb50',
      label: '创业板50 ETF',
      category: 'broad',
      available: true,
      accent: '#16a34a',
      funds: [
        { code: '159949', name: '创业板50ETF华安' },
        { code: '159682', name: '创业板50ETF景顺' },
      ],
    },
    {
      id: 'kc50',
      label: '科创50 ETF',
      category: 'broad',
      available: true,
      accent: '#7c3aed',
      funds: [
        { code: '588000', name: '科创50ETF华夏' },
        { code: '588080', name: '科创50ETF易方达' },
      ],
    },
    {
      id: 'dividend',
      label: '红利 ETF',
      category: 'broad',
      available: true,
      accent: '#ca8a04',
      funds: [
        { code: '512890', name: '红利低波ETF华泰柏瑞' },
        { code: '515450', name: '红利低波50ETF南方' },
        { code: '510880', name: '红利ETF华泰柏瑞' },
      ],
    },
    {
      id: 'nonferrous',
      label: '有色 ETF',
      category: 'broad',
      available: true,
      accent: '#0891b2',
      funds: [
        { code: '512400', name: '有色金属ETF南方' },
        { code: '159157', name: '有色金属ETF天弘' },
      ],
    },
    {
      id: 'margin',
      label: '融资融券',
      category: 'market',
      available: true,
      accent: '#0ea5a4',
      funds: [],
    },
    {
      id: 'coalPrice',
      label: '煤炭价格',
      category: 'industry',
      available: true,
      accent: '#f97316',
      funds: [],
    },
    {
      id: 'coalLtc',
      label: '动力煤月度长协价',
      category: 'industry',
      available: true,
      accent: '#9a3412',
      funds: [],
    },
    {
      id: 'aluminum',
      label: '电解铝·氧化铝',
      category: 'industry',
      available: true,
      accent: '#f97316',
      funds: [],
    },
    {
      id: 'aluminumInventory',
      label: '铝锭库存',
      category: 'industry',
      available: true,
      accent: '#f59e0b',
      funds: [],
    },
    {
      id: 'threeGorges',
      label: '三峡水库水位',
      category: 'industry',
      available: true,
      accent: '#22c55e',
      funds: [],
    },
    {
      id: 'autoSales',
      label: '中国乘用车产销',
      category: 'other',
      available: true,
      accent: '#0ea5e9',
      funds: [],
    },
    {
      id: 'usM2Gold',
      label: '美国 M2 vs 黄金',
      category: 'other',
      available: true,
      accent: '#b45309',
      funds: [],
    },
    {
      id: 'dividendYield',
      label: 'A股股息率',
      category: 'market',
      available: true,
      accent: '#ca8a04',
      funds: [],
    },
    {
      id: 'dividendWatch',
      label: '股息率监控',
      category: 'market',
      available: true,
      accent: '#0d9488',
      funds: [],
    },
    {
      id: 'usCompare',
      label: '美股收益对比',
      category: 'broad',
      available: true,
      accent: '#0284c7',
      funds: [],
    },
    {
      id: 'goldReserves',
      label: '黄金储备',
      category: 'other',
      available: true,
      accent: '#eab308',
      funds: [],
    },
    {
      id: 'scfi',
      label: '集运运价 SCFI',
      category: 'other',
      available: true,
      accent: '#14b8a6',
      funds: [],
    },
    {
      id: 'hydropower',
      label: '水电',
      category: 'industry',
      available: true,
      accent: '#0ea5e9',
      funds: [],
    },
    {
      id: 'hogCycle',
      label: '生猪',
      category: 'industry',
      available: true,
      accent: '#dc2626',
      funds: [],
    },
    {
      id: 'plannedDemo',
      label: '待接入示例',
      category: 'other',
      available: false,
      accent: '#94a3b8',
      funds: [],
    },
  ],
}

const dates = ['2026-10-19', '2026-10-20', '2026-10-21']

function fund(code: string, name: string, latest: number, delta: number) {
  return {
    code,
    name,
    latest,
    latest_date: '2026-10-21',
    delta,
    delta_pct: (delta / (latest - delta)) * 100,
    values: [latest - delta * 2, latest - delta, latest],
  }
}

const hs300Curve = {
  group: 'hs300',
  group_label: '沪深300 ETF',
  as_of: '2026-10-21',
  dates,
  funds: [
    fund('510300', '沪深300ETF华泰柏瑞', 301.990877, 7.983),
    fund('510310', '沪深300ETF易方达', 170.62844, 0.342),
    fund('510330', '沪深300ETF华夏', 97.022498, 0.78),
    fund('159919', '沪深300ETF嘉实', 90.123456, 0.45),
    fund('515330', '沪深300ETF天弘', 25.654321, 0.12),
  ],
  coverage: { trading_days: 87, target: 90, complete: true },
}

const sz50Curve = {
  group: 'sz50',
  group_label: '上证50 ETF',
  as_of: '2026-10-21',
  dates,
  funds: [fund('510050', '上证50ETF华夏', 164.580668, 1.2)],
  coverage: { trading_days: 90, target: 90, complete: true },
}

const zz500Curve = {
  group: 'zz500',
  group_label: '中证500 ETF',
  as_of: '2026-10-21',
  dates,
  funds: [fund('510500', '中证500ETF南方', 60.997686, -0.108)],
  coverage: { trading_days: 90, target: 90, complete: true },
}

const cyb50Curve = {
  group: 'cyb50',
  group_label: '创业板50 ETF',
  as_of: '2026-10-21',
  dates,
  funds: [
    fund('159949', '创业板50ETF华安', 230.367898, 5.032),
    fund('159682', '创业板50ETF景顺', 39.053077, 0.4),
  ],
  coverage: { trading_days: 90, target: 90, complete: true },
}

const kc50Curve = {
  group: 'kc50',
  group_label: '科创50 ETF',
  as_of: '2026-10-21',
  dates,
  funds: [fund('588000', '科创50ETF华夏', 900.686682, -3.2)],
  coverage: { trading_days: 90, target: 90, complete: true },
}

const dividendCurve = {
  group: 'dividend',
  group_label: '红利 ETF',
  as_of: '2026-10-21',
  dates,
  funds: [fund('512890', '红利低波ETF华泰柏瑞', 317.58, 2.1)],
  coverage: { trading_days: 90, target: 90, complete: true },
}

const nonferrousCurve = {
  group: 'nonferrous',
  group_label: '有色 ETF',
  as_of: '2026-10-21',
  dates,
  funds: [fund('512400', '有色金属ETF南方', 161.66, -1.3)],
  coverage: { trading_days: 90, target: 90, complete: true },
}

const coalCurve = {
  group: 'coalPrice',
  group_label: '煤炭价格',
  scope: 'CCI5500',
  as_of: '2026-10-14',
  dates: [
    '2025-10-13',
    '2025-10-14',
    '2026-10-10',
    '2026-10-13',
    '2026-10-14',
  ],
  metrics: [
    {
      id: 'cci_5500',
      latest: 1018,
      latest_date: '2026-10-14',
      delta: 5,
      delta_pct: 0.4936,
    },
  ],
  series: {
    cci_5500: [972, 976, 1003, 1013, 1018],
  },
  coverage: { trading_days: 5, target: 5, complete: true },
  storage: {
    database: '/srv/panwatch/data/panwatch.db',
    table: 'coal_price_points',
    seed: '/srv/panwatch/src/modules/market/resources/coal_cci_5500.csv',
  },
}

const coalLtcMonths = [
  '2025-01', '2025-02', '2025-03', '2025-04', '2025-05', '2025-06', '2025-07',
  '2025-08', '2025-09', '2025-10', '2025-11', '2025-12', '2026-01', '2026-02',
  '2026-03', '2026-04', '2026-05', '2026-06', '2026-07', '2026-08', '2026-09',
  '2026-10', '2026-11',
]

const coalLtcCurve = {
  group: 'coalLtc',
  group_label: '动力煤月度长协价',
  scope: '秦皇岛 5500/5000/4500 大卡',
  as_of: '2026-11',
  dates: coalLtcMonths,
  metrics: [
    {
      id: 'ltc_5500',
      latest: 727,
      latest_date: '2026-11',
      delta: 10,
      delta_pct: 1.3947,
    },
    {
      id: 'ltc_5000',
      latest: 661,
      latest_date: '2026-11',
      delta: 9,
      delta_pct: 1.3804,
    },
    {
      id: 'ltc_4500',
      latest: 595,
      latest_date: '2026-11',
      delta: 8,
      delta_pct: 1.3629,
    },
  ],
  series: {
    ltc_5500: [
      693, 691, 686, 679, 675, 669, 666, 668, 674, 676, 684, 694, 684, 680, 682,
      685, 689, 697, 703, 701, 704, 717, 727,
    ],
    ltc_5000: [
      630, 628, 624, 617, 614, 608, 605, 607, 613, 615, 622, 631, 622, 618, 620,
      623, 626, 634, 639, 637, 640, 652, 661,
    ],
    ltc_4500: [
      567, 565, 561, 556, 552, 547, 545, 547, 551, 553, 560, 568, 560, 556, 558,
      560, 564, 570, 575, 574, 576, 587, 595,
    ],
  },
  coverage: { trading_days: 23, target: 23, complete: true },
  storage: {
    database: '/srv/panwatch/data/panwatch.db',
    table: 'coal_ltc_points',
    seed: '/srv/panwatch/src/modules/market/resources/coal_ltc_monthly.csv',
  },
  source: {
    name: 'CCTD 中国煤炭市场网',
    url: 'https://www.cctd.com.cn/',
    cadence: '月度',
  },
}

const aluminumCurve = {
  group: 'aluminum',
  group_label: '电解铝·氧化铝',
  scope: 'A00铝 · 氧化铝(山西)',
  as_of: '2026-10-22',
  dates: ['2026-10-20', '2026-10-21', '2026-10-22'],
  metrics: [
    {
      id: 'a00_avg',
      latest: 23710,
      latest_date: '2026-10-22',
      delta: 10,
      delta_pct: 0.0422,
    },
    {
      id: 'alumina_avg',
      latest: 2730,
      latest_date: '2026-10-22',
      delta: -5,
      delta_pct: -0.1828,
    },
    {
      id: 'spread',
      latest: 20980,
      latest_date: '2026-10-22',
      delta: 15,
      delta_pct: 0.0716,
    },
  ],
  series: {
    a00_avg: [23680, 23700, 23710],
    a00_low: [23580, 23600, 23620],
    a00_high: [23780, 23800, 23810],
    alumina_avg: [2740, 2735, 2730],
    spread: [20940, 20965, 20980],
  },
  overlay: {
    dates: [
      '2026-10-20',
      '2025-10-20',
      '2026-10-21',
      '2025-10-21',
      '2026-10-22',
      '2025-10-22',
    ],
    values: [23680, 20500, 23700, 20550, 23710, 20600],
  },
  coverage: { trading_days: 3, target: 3, complete: true },
}

const inventoryCurve = {
  group: 'aluminumInventory',
  group_label: '铝锭库存',
  scope: 'Mysteel · 社会库存与厂内库存',
  as_of: '2026-10-22',
  dates: ['2026-10-15', '2026-10-19', '2026-10-22'],
  metrics: [
    {
      id: 'social',
      latest: 53.1,
      latest_date: '2026-10-22',
      delta: -3.5,
      delta_pct: -6.183,
    },
    {
      id: 'factory',
      latest: 7.7,
      latest_date: '2026-10-22',
      delta: -1.4,
      delta_pct: -15.385,
    },
    {
      id: 'total',
      latest: 60.8,
      latest_date: '2026-10-22',
      delta: -4.9,
      delta_pct: -7.458,
    },
  ],
  series: {
    social: [58.6, 56.6, 53.1],
    factory: [9.1, null, 7.7],
    total: [67.7, 65.7, 60.8],
    social_change: [null, -2.0, -3.5],
  },
  coverage: { trading_days: 3, target: 3, complete: true },
}

const threeGorgesCurve = {
  group: 'threeGorges',
  group_label: '三峡水库水位',
  scope: '湖北水文 · 三峡站 60106980',
  as_of: '2026-10-23 08',
  dates: ['2026-10-21', '2026-10-22', '2026-10-23'],
  metrics: [
    {
      id: 'level',
      latest: 174.77,
      latest_date: '2026-10-23',
      delta: -0.09,
      delta_pct: -0.0515,
    },
    {
      id: 'inflow',
      latest: 10900,
      latest_date: '2026-10-23',
      delta: -900,
      delta_pct: -7.6271,
    },
    {
      id: 'outflow',
      latest: 13400,
      latest_date: '2026-10-23',
      delta: 4240,
      delta_pct: 46.2882,
    },
  ],
  series: {
    level: [174.86, 174.86, 174.77],
    inflow: [11800, 11800, 10900],
    outflow: [9160, 9160, 13400],
  },
  coverage: { trading_days: 3, target: 3, complete: true },
}

const autoSalesCurve = {
  group: 'autoSales',
  group_label: '中国乘用车产销',
  scope: '乘联会狭义/广义乘用车月度产量、批发、零售与出口（万辆）',
  as_of: '2026-09',
  dates: ['2025-01', '2025-09', '2026-01', '2026-08', '2026-09'],
  metrics: [
    {
      id: 'production',
      label: '产量',
      unit: '万辆',
      axis: 'left',
      latest: 259.0388,
      latest_date: '2026-09',
      prior: 284.6384,
      delta: -25.5996,
      delta_pct: -8.9937,
    },
    {
      id: 'wholesale',
      label: '批发销量',
      unit: '万辆',
      axis: 'left',
      latest: 254.9411,
      latest_date: '2026-09',
      prior: 279.6051,
      delta: -24.664,
      delta_pct: -8.821,
    },
    {
      id: 'retail',
      label: '零售销量',
      unit: '万辆',
      axis: 'left',
      latest: 161.7989,
      latest_date: '2026-09',
      prior: 224.3658,
      delta: -62.5669,
      delta_pct: -27.8861,
    },
    {
      id: 'export',
      label: '出口',
      unit: '万辆',
      axis: 'left',
      latest: 91.8881,
      latest_date: '2026-09',
      prior: 52.8082,
      delta: 39.0799,
      delta_pct: 74.0035,
    },
  ],
  series: {
    narrow_production: [200.364, 284.6384, 200.364, 234.8322, 259.0388],
    narrow_wholesale: [197.3017, 279.6051, 197.3017, 235.7542, 254.9411],
    narrow_retail: [153.9064, 224.3658, 153.9064, 154.1478, 161.7989],
    narrow_export: [58.069, 52.8082, 58.069, 88.8509, 91.8881],
    wide_production: [201.8092, 288.0568, 201.8092, 236.1357, 260.61],
    wide_wholesale: [198.9483, 282.8011, 198.9483, 237.5427, 256.6616],
    wide_retail: [155.2718, 226.8751, 155.2718, 155.4402, 163.1079],
    wide_export: [58.4274, 53.3046, 58.4274, 89.5312, 92.4888],
  },
  coverage: { trading_days: 5, target: 5, complete: true },
  source: {
    name: '乘联会（CPCA）',
    url: 'http://data.cpcadata.com/TotalMarket',
    cadence: '月度',
  },
}

const usM2GoldCurve = {
  group: 'usM2Gold',
  group_label: '美国 M2 vs 黄金',
  scope: '美国 M2 货币供应（季调）与黄金月度均价（1960 年起）',
  as_of: '2026-09',
  dates: ['1960-01', '2025-09', '2025-10', '2026-09', '2026-10'],
  metrics: [
    {
      id: 'm2',
      label: 'M2 货币供应',
      unit: '万亿美元',
      axis: 'left',
      latest: 23.4139,
      latest_date: '2026-09',
      prior: 21.0,
      delta: 2.4139,
      delta_pct: 11.4948,
    },
    {
      id: 'gold',
      label: '黄金价格',
      unit: '美元/盎司',
      axis: 'right',
      latest: 4400,
      latest_date: '2026-10',
      prior: 3600,
      delta: 800,
      delta_pct: 22.2222,
    },
  ],
  series: {
    m2: [0.31, 21.0, null, 23.4139, null],
    gold: [35, 3500, 3600, 4319, 4400],
  },
  coverage: { trading_days: 3, target: 5, complete: false },
  sources: [
    {
      id: 'm2',
      name: '美联储 H.6 · M2（经 DBnomics 镜像）',
      url: 'https://www.federalreserve.gov/releases/h6/',
      cadence: '月度',
      start: '1960-01',
      latest: '2026-09',
    },
    {
      id: 'gold',
      name: '世界银行 · 大宗商品月度价格（Pink Sheet）',
      url: 'https://www.worldbank.org/en/research/commodity-markets',
      cadence: '月度',
      start: '1960-01',
      latest: '2026-10',
    },
  ],
}

const goldReservesCurve = {
  group: 'goldReserves',
  group_label: '黄金储备',
  scope: '中国官方黄金储备月末值（吨）',
  unit: '吨',
  as_of: '2026-09',
  dates: [
    '2025-09',
    '2025-10',
    '2025-11',
    '2025-12',
    '2026-01',
    '2026-02',
    '2026-03',
    '2026-04',
    '2026-05',
    '2026-06',
    '2026-07',
    '2026-08',
    '2026-09',
  ],
  metrics: [
    {
      id: 'holdings',
      label: '黄金储备',
      unit: '吨',
      axis: 'left',
      latest: 2409.59,
      latest_date: '2026-09',
      prior: 2386.57,
      delta: 23.02,
      delta_pct: 0.9646,
    },
  ],
  series: {
    holdings: [
      2303.52, 2304.46, 2305.39, 2306.32, 2307.57, 2308.5, 2313.48,
      2321.56, 2331.52, 2346.45, 2366.35, 2386.57, 2409.59,
    ],
  },
  coverage: { trading_days: 13, target: 13, complete: true },
  sources: [
    {
      id: 'safe',
      name: '国家外汇管理局 · 官方储备资产',
      url: 'https://www.safe.gov.cn/safe/whcb/index.html',
      cadence: '月度',
      start: '2018-01',
      latest: '2026-09',
    },
  ],
}

const scfiCurve = {
  group: 'scfi',
  group_label: '集运运价 SCFI',
  scope: '上海出口集装箱运价指数（SCFI）综合指数，周度',
  unit: '点',
  as_of: '2026-10-30',
  dates: [
    '2026-09-25',
    '2026-10-02',
    '2026-10-09',
    '2026-10-16',
    '2026-10-23',
    '2026-10-30',
  ],
  metrics: [
    {
      id: 'scfi',
      label: 'SCFI 综合指数',
      unit: '点',
      axis: 'left',
      latest: 3687.35,
      latest_date: '2026-10-30',
      prior: 3681.34,
      delta: 6.01,
      delta_pct: 0.1633,
    },
  ],
  series: {
    scfi: [3500, 3550, 3600, 3662.3, 3681.34, 3687.35],
  },
  coverage: { trading_days: 6, target: 6, complete: true },
  sources: [
    {
      id: 'sse',
      name: '上海航运交易所 · SCFI',
      url: 'https://www.sse.net.cn/index/singleIndex?indexType=scfi',
      cadence: '周度',
      start: '2026-10-23',
      latest: '2026-10-30',
    },
    {
      id: 'opencontainer',
      name: 'OpenContainer · SCFI 周度整理',
      url: 'https://opencontainer.kr/en/en-index/en-scfi-2025-2026/',
      cadence: '周度',
      start: '2025-05-30',
      latest: '2026-10-30',
    },
  ],
}

const dividendYieldCurve = {
  group: 'dividendYield',
  group_label: 'A股股息率',
  scope: 'A股整体与大小盘风格股息率、10年期国债收益率及利差（近5年）',
  as_of: '2026-10-30',
  dates: ['2026-09-30', '2026-10-29', '2026-10-30'],
  metrics: [
    {
      id: 'all',
      label: '全A股息率',
      unit: '%',
      latest: 1.84,
      latest_date: '2026-10-30',
      prior: 1.7,
      delta: 0.14,
      delta_pct: 8.2353,
      percentile: 69.2,
    },
    {
      id: 'large',
      label: '大盘股息率',
      unit: '%',
      latest: 2.62,
      latest_date: '2026-10-30',
      prior: 2.37,
      delta: 0.25,
      delta_pct: 10.5485,
      percentile: 62.2,
    },
    {
      id: 'bond10y',
      label: '10年期国债收益率',
      unit: '%',
      latest: 1.65,
      latest_date: '2026-10-30',
      prior: 1.68,
      delta: -0.03,
      delta_pct: -1.7857,
      percentile: 5.1,
    },
    {
      id: 'spread',
      label: '股息率-国债利差',
      unit: 'pp',
      latest: 0.19,
      latest_date: '2026-10-30',
      prior: -0.06,
      delta: 0.25,
      delta_pct: null,
      percentile: 90.6,
    },
  ],
  series: {
    all: [1.7, 1.8, 1.84],
    large: [2.5, 2.6, 2.62],
    bond10y: [1.7, 1.7, 1.65],
    spread: [0, 0.1, 0.19],
  },
  coverage: { trading_days: 3, target: 3, complete: true },
  sources: [
    {
      id: 'swsresearch',
      name: '申万宏源研究 · 指数分析',
      url: 'https://www.swsresearch.com/institute-sw/api/index_analysis/index_analysis_report/',
      cadence: '日度',
      start: '2021-10-27',
      latest: '2026-10-30',
    },
    {
      id: 'eastmoney',
      name: '东方财富 · 中美国债收益率',
      url: 'https://data.eastmoney.com/cjsj/zmgzsyl.html',
      cadence: '日度',
      start: '2021-10-27',
      latest: '2026-10-30',
    },
  ],
}

const dividendWatchPayload = {
  group: 'dividendWatch',
  group_label: '股息率监控',
  scope: '持仓与自选 A 股的股息率、实际分红比例与承诺分红比例',
  as_of: '2026-12-01',
  rows: [
    {
      id: 1,
      symbol: '600900',
      name: '长江电力',
      market: 'CN',
      price: 28.56,
      dividend_per_share_ttm: 0.92,
      dividend_yield: 3.22,
      payout_ratio: 71.5,
      payout_year: 2025,
      committed_payout_ratio: 70,
      committed_expiry_year: 2027,
    },
    {
      id: 2,
      symbol: '601088',
      name: '中国神华',
      market: 'CN',
      price: 49.7,
      dividend_per_share_ttm: 2.01,
      dividend_yield: 4.04,
      payout_ratio: 75.56,
      payout_year: 2025,
      committed_payout_ratio: null,
      committed_expiry_year: null,
    },
  ],
  coverage: { trading_days: 2, target: 2, complete: true },
}

const hydropowerCurve = {
  group: 'hydropower',
  group_label: '水电',
  scope: '长江电力六座梯级电站季度来水与发电量',
  unit: '亿千瓦时',
  as_of: '2026Q3',
  dates: ['2025Q2', '2025Q3', '2025Q4', '2026Q1', '2026Q2', '2026Q3'],
  metrics: [
    {
      id: 'generation',
      label: '总发电量',
      unit: '亿千瓦时',
      axis: 'left',
      latest: 923.14,
      latest_date: '2026Q3',
      prior: 709.19,
      delta: 213.95,
      delta_pct: 30.17,
    },
    {
      id: 'inflow_udongde',
      label: '乌东德来水',
      unit: '亿立方米',
      axis: 'left',
      latest: 425.4,
      latest_date: '2026Q3',
      prior: 177.21,
      delta: 248.19,
      delta_pct: 140.05,
    },
    {
      id: 'inflow_three_gorges',
      label: '三峡来水',
      unit: '亿立方米',
      axis: 'left',
      latest: 1273.17,
      latest_date: '2026Q3',
      prior: 1159.22,
      delta: 113.95,
      delta_pct: 9.83,
    },
  ],
  series: {
    generation: [800, 1084.7, 600, 650, 709.19, 923.14],
    inflow_udongde: [300, 435.25, 200, 180, 177.21, 425.4],
    inflow_three_gorges: [900, 1633.48, 800, 1100, 1159.22, 1273.17],
    udongde: [50, 60, 40, 45, 55, 131.521],
    baihetan: [70, 90, 50, 55, 75, 194.2104],
    xiluodu: [80, 100, 60, 65, 85, 187.8558],
    xiangjiaba: [40, 55, 30, 35, 45, 102.8065],
    three_gorges: [100, 150, 80, 90, 110, 253.1851],
    gezhouba: [25, 35, 20, 22, 28, 53.5618],
  },
  coverage: { trading_days: 6, target: 6, complete: true },
  sources: [
    {
      id: 'eastmoney',
      name: '东方财富 · 长江电力发电量公告',
      url: 'https://data.eastmoney.com/notices/stock/600900.html',
      cadence: '季度',
      start: '2025Q2',
      latest: '2026Q3',
    },
  ],
}

const usComparePayload = {
  group: 'usCompare',
  group_label: '美股收益对比',
  scope: '美股 ETF/指数区间价格收益（不含分红）',
  range: 'ytd',
  range_label: '年初至今',
  metric: { id: 'price_return', label: '价格收益（不含分红）' },
  as_of: '2026-10-30',
  dates: ['2026-01-02', '2026-06-30', '2026-10-30'],
  symbols: ['SCHD', 'SP500', 'QQQ'],
  missing: [],
  items: [
    {
      code: 'SCHD',
      label: '嘉信美国红利股ETF',
      start_date: '2025-12-31',
      latest_date: '2026-10-30',
      latest: 30.4411,
      points: 3,
    },
    {
      code: 'SP500',
      label: '标普500指数',
      start_date: '2025-12-31',
      latest_date: '2026-10-30',
      latest: 10.7307,
      points: 3,
    },
    {
      code: 'QQQ',
      label: '纳指100ETF',
      start_date: '2025-12-31',
      latest_date: '2026-10-30',
      latest: 12.4009,
      points: 3,
    },
  ],
  series: {
    SCHD: [0, 15.2, 30.4411],
    SP500: [0, 5.1, 10.7307],
    QQQ: [0, 6.4, 12.4009],
  },
  coverage: { trading_days: 3, target: 3, complete: true },
  sources: [
    {
      id: 'nasdaq',
      name: 'Nasdaq 历史行情（已按拆股调整）',
      url: 'https://www.nasdaq.com/market-activity/etf',
      cadence: '日度',
    },
    {
      id: 'tencent',
      name: '腾讯美股指数日K',
      url: 'https://gu.qq.com/',
      cadence: '日度',
    },
  ],
}

const marginCurve = {
  group: 'margin',
  group_label: '融资融券',
  scope: '沪深两市',
  as_of: '2026-10-21',
  dates,
  metrics: [
    {
      id: 'rz_balance',
      latest: 24502.771794,
      latest_date: '2026-10-21',
      delta: -9.677585,
      delta_pct: -0.0395,
    },
    {
      id: 'rz_buy',
      latest: 1173.417709,
      latest_date: '2026-10-21',
      delta: -36.821142,
      delta_pct: -3.0425,
    },
    {
      id: 'rz_repay',
      latest: 1183.095295,
      latest_date: '2026-10-21',
      delta: -48.436576,
      delta_pct: -3.933,
    },
    {
      id: 'rq_volume',
      latest: 44.250815,
      latest_date: '2026-10-21',
      delta: 0.336741,
      delta_pct: 0.7668,
    },
    {
      id: 'rq_balance',
      latest: 288.540977,
      latest_date: '2026-10-21',
      delta: -2.475935,
      delta_pct: -0.8508,
    },
    {
      id: 'total_balance',
      latest: 24791.312771,
      latest_date: '2026-10-21',
      delta: -12.15352,
      delta_pct: -0.049,
    },
  ],
  series: {
    rz_balance: [24533.742399, 24512.44938, 24502.771794],
    rz_buy: [1182.386043, 1210.238851, 1173.417709],
    rz_repay: [1245.6996, 1231.53187, 1183.095295],
    rq_volume: [44.130114, 43.914073, 44.250815],
    rq_balance: [291.676273, 291.016912, 288.540977],
    total_balance: [24825.418672, 24803.466292, 24791.312771],
  },
  drawdown: {
    metric: 'total_balance',
    window: 250,
    slow_days: 20,
    fast_days: 5,
    warmup_days: 0,
    history_days: 3,
    dates,
    drawdown_pct: [-4.2, -5.6, -7.05],
    velocity_slow: [-0.12, -0.2, -0.28],
    velocity_fast: [-0.2, -0.3, -0.42],
    latest: {
      date: '2026-10-21',
      value: 24791.312771,
      high_value: 26672.5,
      high_date: '2026-09-10',
      drawdown_pct: -7.05,
      velocity_slow: -0.28,
      velocity_fast: -0.42,
      days_since_high: 26,
      max_drawdown_pct: -7.05,
      max_drawdown_date: '2026-10-21',
      rebound_needed_pct: 7.59,
      state: 'accelerating',
    },
  },
  coverage: { trading_days: 3, target: 3, complete: true },
}

beforeEach(() => {
  vi.mocked(fetchAPI).mockReset()
  vi.mocked(fetchAPI).mockImplementation((path => {
    if (path === '/etf-shares/catalog') return Promise.resolve(catalog)
    if (path === '/etf-shares/coal/points') {
      return Promise.resolve({ date: '2026-10-15', price: 1020 })
    }
    if (String(path).startsWith('/etf-shares/coal/points/')) {
      return Promise.resolve({ date: '2026-10-14', price: 1020 })
    }
    if (path.includes('/curve?group=sz50')) return Promise.resolve(sz50Curve)
    if (path.includes('/curve?group=zz500')) return Promise.resolve(zz500Curve)
    if (path.includes('/curve?group=cyb50')) return Promise.resolve(cyb50Curve)
    if (path.includes('/curve?group=kc50')) return Promise.resolve(kc50Curve)
    if (path.includes('/curve?group=dividend&')) return Promise.resolve(dividendCurve)
    if (path.includes('/curve?group=nonferrous')) return Promise.resolve(nonferrousCurve)
    if (path.includes('/curve?group=margin')) return Promise.resolve(marginCurve)
    if (path.includes('/curve?group=aluminumInventory')) {
      return Promise.resolve(inventoryCurve)
    }
    if (path.includes('/curve?group=threeGorges')) {
      return Promise.resolve(threeGorgesCurve)
    }
    if (path.includes('/curve?group=autoSales')) {
      return Promise.resolve(autoSalesCurve)
    }
    if (path.includes('/curve?group=usM2Gold')) {
      return Promise.resolve(usM2GoldCurve)
    }
    if (path.includes('/curve?group=dividendYield')) {
      return Promise.resolve(dividendYieldCurve)
    }
    if (path.includes('/curve?group=dividendWatch')) {
      return Promise.resolve(dividendWatchPayload)
    }
    if (String(path) === '/etf-shares/dividend-watch/items') {
      return Promise.resolve({ id: 3 })
    }
    if (String(path).startsWith('/etf-shares/dividend-watch/items/')) {
      return Promise.resolve({ ok: true, id: 2 })
    }
    if (String(path).startsWith('/stocks/search')) {
      return Promise.resolve([
        { symbol: '600519', name: '贵州茅台', market: 'CN' },
      ])
    }
    if (path.includes('/curve?group=goldReserves')) {
      return Promise.resolve(goldReservesCurve)
    }
    if (path.includes('/curve?group=scfi')) {
      return Promise.resolve(scfiCurve)
    }
    if (path.includes('/curve?group=hydropower')) {
      return Promise.resolve(hydropowerCurve)
    }
    if (path.includes('/curve?group=coalLtc')) {
      return Promise.resolve(coalLtcCurve)
    }
    if (path.includes('/us-compare')) {
      const query = new URLSearchParams(String(path).split('?')[1] ?? '')
      const range = query.get('range') ?? 'ytd'
      return Promise.resolve({
        ...usComparePayload,
        range,
        range_label:
          range === '1y' ? '近 1 年' : range === '3y' ? '近 3 年' : '年初至今',
      })
    }
    if (path.includes('/curve?group=aluminum')) return Promise.resolve(aluminumCurve)
    if (path.includes('/curve?group=coalPrice')) return Promise.resolve(coalCurve)
    if (path.includes('/refresh')) return Promise.resolve(hs300Curve)
    return Promise.resolve(hs300Curve)
  }) as never)
})

afterEach(() => {
  cleanup()
})

describe('ETF share tracker page', () => {
  it('renders the group summary, fund cards, and total share chart', async () => {
    render(<EtfSharesPage />)

    expect((await screen.findAllByText('沪深300ETF华泰柏瑞')).length).toBeGreaterThan(0)
    expect(screen.getByText('301.99')).toBeTruthy()
    expect(screen.getByText(/\+7\.98亿份/)).toBeTruthy()
    expect(screen.getByText(/数据更新：2026-10-21/)).toBeTruthy()
    expect(screen.getByText('87 个交易日')).toBeTruthy()
    expect(screen.getAllByRole('img', { name: '总份额变化曲线（全部）' })).toHaveLength(7)
    expect(screen.queryByText(/历史数据补齐中/)).toBeNull()

    expect(
      (await screen.findAllByRole('heading', { name: '每日份额变化量' })).length,
    ).toBeGreaterThan(0)
    expect(
      screen.getByRole('img', { name: '每日份额变化量 沪深300ETF华泰柏瑞' }),
    ).toBeTruthy()
  })

  it('merges the index ETF tabs with U.S. returns comparison on top', async () => {
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    // 单一「指数ETF」入口，父级分类标题与其他宽基页签均不再单独出现
    expect(screen.getAllByRole('button', { name: '指数ETF' }).length).toBeGreaterThan(0)
    expect(screen.queryByText('指数 ETF')).toBeNull()
    for (const label of ['沪深300 ETF', '上证50 ETF', '中证500 ETF', '美股收益对比']) {
      expect(screen.queryAllByRole('button', { name: label })).toHaveLength(0)
    }

    const usHeading = await screen.findByRole('heading', { name: '美股收益对比' })
    const order = [
      '沪深300 ETF',
      '上证50 ETF',
      '中证500 ETF',
      '创业板50 ETF',
      '科创50 ETF',
      '红利 ETF',
      '有色 ETF',
    ].map((name) => screen.getByRole('heading', { name }))

    expect(
      usHeading.compareDocumentPosition(order[0]) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    for (let index = 0; index < order.length - 1; index += 1) {
      expect(
        order[index].compareDocumentPosition(order[index + 1]) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy()
    }
    expect(
      await screen.findByRole('img', { name: '每日份额变化量 沪深300ETF华泰柏瑞' }),
    ).toBeTruthy()
  })

  it('focuses the first fund by default and switches focus between cards', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    expect(
      (await screen.findAllByRole('heading', { name: '每日份额变化量' })).length,
    ).toBeGreaterThan(0)
    expect(screen.getAllByRole('heading', { name: '近10日份额变化' }).length).toBeGreaterThan(0)
    expect(
      screen.getByRole('img', { name: '每日份额变化量 沪深300ETF华泰柏瑞' }),
    ).toBeTruthy()
    expect(
      screen.getByRole('img', { name: '近10日份额变化 沪深300ETF华泰柏瑞' }),
    ).toBeTruthy()

    await user.click(screen.getAllByRole('button', { name: /沪深300ETF易方达/ })[0])
    expect(
      await screen.findByRole('img', { name: '每日份额变化量 沪深300ETF易方达' }),
    ).toBeTruthy()
    expect(
      screen.queryByRole('img', { name: '每日份额变化量 沪深300ETF华泰柏瑞' }),
    ).toBeNull()

    await user.click(screen.getAllByRole('button', { name: /沪深300ETF易方达/ })[0])
    expect(
      screen.queryByRole('img', { name: '每日份额变化量 沪深300ETF易方达' }),
    ).toBeNull()
  })

  it('renders the CSI 500 section in the merged page', async () => {
    render(<EtfSharesPage />)

    expect(
      (await screen.findAllByRole('heading', { name: '中证500 ETF' })).length,
    ).toBeGreaterThan(0)
    expect((await screen.findAllByText('中证500ETF南方')).length).toBeGreaterThan(0)
    expect(
      await screen.findByRole('img', { name: '每日份额变化量 中证500ETF南方' }),
    ).toBeTruthy()
    expect(vi.mocked(fetchAPI)).toHaveBeenCalledWith(
      expect.stringContaining('group=zz500'),
      expect.anything(),
    )
  })

  it('selects the 250 trading day range', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getByRole('combobox', { name: '近 90 个交易日' }))
    await user.click(await screen.findByRole('option', { name: '近 250 个交易日' }))

    await waitFor(() => {
      expect(
        vi
          .mocked(fetchAPI)
          .mock.calls.some((call) =>
            String(call[0]).endsWith('group=hs300&days=250'),
          ),
      ).toBe(true)
    })
  })

  it('renders the ChiNext 50 and STAR 50 sections', async () => {
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    expect(screen.getAllByRole('heading', { name: '创业板50 ETF' }).length).toBeGreaterThan(0)
    expect(screen.getAllByText('深交所 · 创业板50').length).toBeGreaterThan(0)
    expect((await screen.findAllByText('创业板50ETF华安')).length).toBeGreaterThan(0)
    expect(vi.mocked(fetchAPI)).toHaveBeenCalledWith(
      expect.stringContaining('group=cyb50'),
      expect.anything(),
    )

    expect(screen.getAllByRole('heading', { name: '科创50 ETF' }).length).toBeGreaterThan(0)
    expect(screen.getAllByText('上交所 · 科创50').length).toBeGreaterThan(0)
    expect((await screen.findAllByText('科创50ETF华夏')).length).toBeGreaterThan(0)
    expect(vi.mocked(fetchAPI)).toHaveBeenCalledWith(
      expect.stringContaining('group=kc50'),
      expect.anything(),
    )
  })

  it('renders the SSE 50 section', async () => {
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    expect(screen.getAllByRole('heading', { name: '上证50 ETF' }).length).toBeGreaterThan(0)
    expect(screen.getAllByText('上交所 · 上证50').length).toBeGreaterThan(0)
    expect((await screen.findAllByText('上证50ETF华夏')).length).toBeGreaterThan(0)
    expect(vi.mocked(fetchAPI)).toHaveBeenCalledWith(
      expect.stringContaining('group=sz50'),
      expect.anything(),
    )
  })

  it('renders the dividend and nonferrous sections', async () => {
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    expect(screen.getAllByRole('heading', { name: '红利 ETF' }).length).toBeGreaterThan(0)
    expect(screen.getAllByText('上交所 · 红利').length).toBeGreaterThan(0)
    expect((await screen.findAllByText('红利低波ETF华泰柏瑞')).length).toBeGreaterThan(0)
    expect(vi.mocked(fetchAPI)).toHaveBeenCalledWith(
      expect.stringContaining('group=dividend'),
      expect.anything(),
    )

    expect(screen.getAllByRole('heading', { name: '有色 ETF' }).length).toBeGreaterThan(0)
    expect(screen.getAllByText('沪深交易所 · 有色金属').length).toBeGreaterThan(0)
    expect((await screen.findAllByText('有色金属ETF南方')).length).toBeGreaterThan(0)
    expect(vi.mocked(fetchAPI)).toHaveBeenCalledWith(
      expect.stringContaining('group=nonferrous'),
      expect.anything(),
    )
  })

  it('renders the market-wide margin sentiment dashboard', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    const entries = screen.getAllByRole('button', { name: '融资融券' })
    await user.click(entries[0])

    expect(
      await screen.findByRole('heading', { name: '融资融券 · 市场情绪' }),
    ).toBeTruthy()
    expect(screen.getByText('沪深两市')).toBeTruthy()
    for (const label of [
      '融资余额',
      '融资买入额',
      '融资偿还额',
      '融券余量',
      '融券余量金额',
      '融资融券余额',
    ]) {
      expect(screen.getByText(label)).toBeTruthy()
    }
    expect(screen.getAllByText('24502.77').length).toBeGreaterThan(0)
    expect(screen.getAllByText('44.25').length).toBeGreaterThan(0)
    expect(screen.getAllByText('亿元').length).toBeGreaterThan(0)
    expect(screen.getAllByText('亿股').length).toBeGreaterThan(0)
    expect(screen.getByRole('img', { name: '融资融券余额变化曲线' })).toBeTruthy()
    expect(screen.getByRole('img', { name: '融券余量变化' })).toBeTruthy()
    expect(screen.getByRole('img', { name: '融资买入额 vs 偿还额' })).toBeTruthy()
    expect(
      screen.getByRole('img', { name: '两融余额相对近1年高点回撤与速度' }),
    ).toBeTruthy()
    expect(screen.getByText('当前状态')).toBeTruthy()
    expect(screen.getByText('加速下杀')).toBeTruthy()
    expect(screen.getByText('26 交易日')).toBeTruthy()
    expect(screen.getAllByText('-7.05').length).toBeGreaterThan(0)
    expect(screen.getAllByText('距1年高点 26 日').length).toBeGreaterThan(0)
    expect(screen.getAllByText(/2026-09-10/).length).toBeGreaterThan(0)
    expect(screen.queryByRole('heading', { name: '每日份额变化量' })).toBeNull()
    expect(
      vi.mocked(fetchAPI).mock.calls.some((call) =>
        String(call[0]).includes('group=margin'),
      ),
    ).toBe(true)
  })

  it('shows the drawdown values on hover', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    const entries = screen.getAllByRole('button', { name: '融资融券' })
    await user.click(entries[0])

    const chart = (await screen.findByRole('img', {
      name: '两融余额相对近1年高点回撤与速度',
    })).parentElement as HTMLElement
    chart.getBoundingClientRect = () =>
      ({ left: 0, top: 0, width: 880, height: 300 }) as DOMRect
    fireEvent.pointerMove(chart, { clientX: 440 })

    expect(await screen.findByText('-5.60%')).toBeTruthy()
    expect(screen.getByText('-0.20 pp/日')).toBeTruthy()
    expect(screen.getByText('-0.30 pp/日')).toBeTruthy()
  })

  it('merges all coal tabs into a single coal page', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    // 单一「煤炭」入口，原煤炭子页签不再单独出现，父级「煤炭」分类标题也已隐藏
    expect(screen.getAllByRole('button', { name: '煤炭' }).length).toBeGreaterThan(0)
    expect(screen.getAllByText('煤炭')).toHaveLength(2)
    for (const label of [
      '煤炭价格',
      '喷吹煤价格',
      '动力煤月度长协价',
      '全球主要煤炭价格',
    ]) {
      expect(screen.queryAllByRole('button', { name: label })).toHaveLength(0)
    }

    await user.click(screen.getAllByRole('button', { name: '煤炭' })[0])

    expect(await screen.findByRole('heading', { name: '煤炭' })).toBeTruthy()
    const sections = [
      await screen.findByRole('heading', { name: '煤炭价格' }),
      screen.getByRole('heading', { name: '动力煤月度长协价' }),
    ]
    for (let index = 0; index < sections.length - 1; index += 1) {
      expect(
        sections[index].compareDocumentPosition(sections[index + 1]) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy()
    }
    for (const id of [
      'coalPrice',
      'coalPci',
      'coalLtc',
      'coalMonthly',
      'coalPowerProfit',
    ]) {
      expect(
        vi.mocked(fetchAPI).mock.calls.some((call) =>
          String(call[0]).includes(`/curve?group=${id}&days=90`),
        ),
      ).toBe(true)
    }
    expect(
      vi.mocked(fetchAPI).mock.calls.some((call) =>
        String(call[0]).includes('/curve?group=coalPrice&days=90&full=1'),
      ),
    ).toBe(true)
    expect(
      vi.mocked(fetchAPI).mock.calls.some((call) =>
        String(call[0]).includes('/curve?group=coalLtc&days=90&full=1'),
      ),
    ).toBe(true)
    // 已下线的全球煤价不再请求、不再展示
    expect(
      vi.mocked(fetchAPI).mock.calls.some((call) =>
        String(call[0]).includes('group=globalCoal'),
      ),
    ).toBe(false)
    expect(screen.queryByRole('heading', { name: '全球主要煤炭价格' })).toBeNull()
  })

  it('renders the CCI coal price dashboard', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    const entries = screen.getAllByRole('button', { name: '煤炭' })
    await user.click(entries[0])

    expect(await screen.findByRole('heading', { name: '煤炭' })).toBeTruthy()
    expect(
      await screen.findByRole('heading', { name: '煤炭价格' }),
    ).toBeTruthy()
    expect(screen.getByText('现货')).toBeTruthy()
    expect(screen.getAllByText('CCI5500 现货').length).toBeGreaterThan(0)
    expect(screen.getAllByText('1018').length).toBeGreaterThan(0)
    expect(screen.getAllByText('元/吨').length).toBeGreaterThan(0)
    expect(
      screen.getByRole('img', { name: 'CCI5500 现货价格（按年叠加）' }),
    ).toBeTruthy()
    expect(screen.getByText('日度')).toBeTruthy()
    expect(screen.getByText('按年叠加')).toBeTruthy()
    expect(screen.getByText('2025')).toBeTruthy()
    expect(screen.getByText('2026')).toBeTruthy()
    expect(screen.queryByText('近一年')).toBeNull()
    expect(
      screen.getByText(
        /存放位置：\/srv\/panwatch\/data\/panwatch\.db · 表 coal_price_points/,
      ),
    ).toBeTruthy()
    expect(screen.getByText(/coal_cci_5500\.csv/)).toBeTruthy()
    expect(screen.queryByRole('heading', { name: '每日份额变化量' })).toBeNull()
    expect(
      vi.mocked(fetchAPI).mock.calls.some(
        (call) =>
          String(call[0]).includes('group=coalPrice') &&
          String(call[0]).includes('full=1'),
      ),
    ).toBe(true)
  })

  it('lists coal entries and adds a new price', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '煤炭' })[0])

    expect(await screen.findByRole('heading', { name: '数据维护' })).toBeTruthy()
    expect(screen.getByText('共 5 条')).toBeTruthy()
    expect(screen.getAllByText('2026-10-14').length).toBeGreaterThan(0)
    expect(screen.getAllByText('1003').length).toBeGreaterThan(0)

    await user.click(screen.getByRole('button', { name: /新增数据/ }))
    expect(
      await screen.findByRole('heading', { name: '新增煤炭价格' }),
    ).toBeTruthy()

    fireEvent.change(screen.getByLabelText('日期'), {
      target: { value: '2026-10-15' },
    })
    fireEvent.change(screen.getByLabelText('价格（元/吨）'), {
      target: { value: '1020' },
    })
    await user.click(screen.getByRole('button', { name: '保存' }))

    await waitFor(() =>
      expect(vi.mocked(fetchAPI)).toHaveBeenCalledWith(
        '/etf-shares/coal/points',
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ date: '2026-10-15', price: 1020 }),
        }),
      ),
    )
    await waitFor(() =>
      expect(
        screen.queryByRole('heading', { name: '新增煤炭价格' }),
      ).toBeNull(),
    )
    await waitFor(() =>
      expect(
        vi
          .mocked(fetchAPI)
          .mock.calls.filter(
            (call) =>
              String(call[0]).includes('group=coalPrice') &&
              String(call[0]).includes('full=1'),
          ).length,
      ).toBeGreaterThanOrEqual(2),
    )
  })

  it('edits an existing coal price with the original date', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '煤炭' })[0])
    const editButtons = await screen.findAllByRole('button', { name: '编辑' })
    await user.click(editButtons[0])

    expect(
      await screen.findByRole('heading', { name: '编辑煤炭价格' }),
    ).toBeTruthy()
    const dateInput = screen.getByLabelText('日期') as HTMLInputElement
    const priceInput = screen.getByLabelText('价格（元/吨）') as HTMLInputElement
    expect(dateInput.value).toBe('2026-10-14')
    expect(priceInput.value).toBe('1018')

    await user.clear(priceInput)
    await user.type(priceInput, '1020')
    await user.click(screen.getByRole('button', { name: '保存' }))

    await waitFor(() =>
      expect(vi.mocked(fetchAPI)).toHaveBeenCalledWith(
        '/etf-shares/coal/points/2026-10-14',
        expect.objectContaining({
          method: 'PUT',
          body: JSON.stringify({ date: '2026-10-14', price: 1020 }),
        }),
      ),
    )
  })

  it('blocks duplicate coal dates before calling the API', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '煤炭' })[0])
    await screen.findByRole('heading', { name: '数据维护' })
    await user.click(screen.getByRole('button', { name: /新增数据/ }))

    fireEvent.change(screen.getByLabelText('日期'), {
      target: { value: '2026-10-14' },
    })
    fireEvent.change(screen.getByLabelText('价格（元/吨）'), {
      target: { value: '1020' },
    })
    await user.click(screen.getByRole('button', { name: '保存' }))

    expect(
      await screen.findByText('该日期已有煤炭价格，请直接编辑已有记录。'),
    ).toBeTruthy()
    expect(
      vi.mocked(fetchAPI).mock.calls.some(
        (call) => call[0] === '/etf-shares/coal/points',
      ),
    ).toBe(false)
  })

  it('renders the merged aluminum price and inventory dashboard', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    const entries = screen.getAllByRole('button', { name: '电解铝' })
    await user.click(entries[0])

    expect(
      await screen.findByRole('heading', { name: '电解铝 · 现货价格与铝锭库存' }),
    ).toBeTruthy()
    for (const label of ['A00 铝均价', '氧化铝均价', '铝-氧化铝价差']) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0)
    }
    expect(screen.getAllByText('23710').length).toBeGreaterThan(0)
    expect(screen.getAllByText('2730').length).toBeGreaterThan(0)
    expect(screen.getAllByText('20980').length).toBeGreaterThan(0)
    expect(screen.getAllByText('元/吨').length).toBeGreaterThan(0)
    expect(
      screen.queryByRole('img', { name: 'A00 铝价格走势（元/吨）' }),
    ).toBeNull()
    expect(
      screen.getByRole('img', { name: '氧化铝(山西)价格走势（元/吨）' }),
    ).toBeTruthy()
    expect(screen.getByRole('img', { name: '电解铝 vs 氧化铝价差' })).toBeTruthy()
    expect(screen.getByRole('img', { name: '价格对比（近20日）' })).toBeTruthy()
    expect(
      screen.getByRole('heading', { name: 'A00 铝价格走势图' }),
    ).toBeTruthy()
    expect(
      screen.getByRole('img', { name: 'A00 铝价格按年叠加走势' }),
    ).toBeTruthy()
    expect(screen.getAllByText('2025').length).toBeGreaterThan(0)
    expect(screen.getAllByText('2026').length).toBeGreaterThan(0)
    expect(
      await screen.findByRole('heading', { name: '铝锭库存 · 社会与厂内' }),
    ).toBeTruthy()
    for (const label of ['社会库存', '厂内库存', '库存合计']) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0)
    }
    expect(screen.getAllByText('53.1').length).toBeGreaterThan(0)
    expect(screen.getAllByText('7.7').length).toBeGreaterThan(0)
    expect(screen.getAllByText('60.8').length).toBeGreaterThan(0)
    expect(screen.getAllByText('万吨').length).toBeGreaterThan(0)
    expect(
      screen.getByRole('img', { name: '电解铝社会库存走势' }),
    ).toBeTruthy()
    expect(screen.getByRole('img', { name: '铝厂厂内库存走势' })).toBeTruthy()
    expect(screen.getByRole('img', { name: '社会库存每期变化' })).toBeTruthy()
    expect(screen.queryByRole('heading', { name: '每日份额变化量' })).toBeNull()
    expect(
      vi.mocked(fetchAPI).mock.calls.some((call) =>
        String(call[0]).includes('group=aluminum'),
      ),
    ).toBe(true)
    expect(
      vi.mocked(fetchAPI).mock.calls.some((call) =>
        String(call[0]).includes('group=aluminumInventory&days=90&full=1'),
      ),
    ).toBe(true)

    const priceTrend = screen.getByRole('heading', { name: 'A00 铝价格走势图' })
    const inventory = screen.getByRole('heading', { name: '铝锭库存 · 社会与厂内' })
    const aluminaTrend = screen.getByRole('heading', {
      name: '氧化铝(山西)价格走势（元/吨）',
    })
    expect(
      priceTrend.compareDocumentPosition(inventory) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    expect(
      inventory.compareDocumentPosition(aluminaTrend) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
  })

  it('hides the separate aluminum inventory tab and parent category label', async () => {
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    expect(screen.getAllByRole('button', { name: '电解铝' }).length).toBeGreaterThan(0)
    expect(screen.queryAllByRole('button', { name: '铝锭库存' })).toHaveLength(0)
    // 桌面侧栏与移动端胶囊各一个入口，不再有父级「电解铝」分类标题
    expect(screen.getAllByText('电解铝')).toHaveLength(2)
  })

  it('merges the Three Gorges section into the hydropower tab', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    // 目录里不再单列「三峡水库水位」，也不再显示「电力」分类标题
    expect(screen.queryAllByRole('button', { name: '三峡水库水位' })).toHaveLength(0)
    expect(screen.queryAllByText('电力')).toHaveLength(0)

    await user.click(screen.getAllByRole('button', { name: '水电' })[0])

    expect(
      await screen.findByRole('heading', { name: '水电' }),
    ).toBeTruthy()
    expect(
      await screen.findByRole('heading', { name: '三峡水库水位 · 坝前' }),
    ).toBeTruthy()
    for (const label of ['库水位', '入库流量', '出库流量']) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0)
    }
    expect(screen.getAllByText('174.77').length).toBeGreaterThan(0)
    expect(screen.getAllByText('10900').length).toBeGreaterThan(0)
    expect(screen.getAllByText('13400').length).toBeGreaterThan(0)
    expect(screen.getAllByText('立方米/秒').length).toBeGreaterThan(0)
    expect(screen.getByRole('img', { name: '坝前水位走势' })).toBeTruthy()
    expect(screen.getByRole('img', { name: '入库 vs 出库流量' })).toBeTruthy()
    expect(screen.getByText(/湖北水文三峡站/)).toBeTruthy()
    const calls = vi.mocked(fetchAPI).mock.calls.map((call) => String(call[0]))
    expect(calls.some((path) => path.endsWith('group=hydropower&days=90'))).toBe(true)
    expect(calls.some((path) => path.endsWith('group=threeGorges&days=90'))).toBe(true)
  })

  it('renders the thermal coal long-term contract price with this year and last year overlaid', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(
      screen.getAllByRole('button', { name: '煤炭' })[0],
    )

    expect(
      await screen.findByRole('heading', { name: '动力煤月度长协价' }),
    ).toBeTruthy()
    expect(
      screen.getByRole('heading', { name: '长协价 · 今年 vs 去年' }),
    ).toBeTruthy()
    expect(
      screen.getByRole('img', { name: '长协价 · 今年 vs 去年' }),
    ).toBeTruthy()
    expect(screen.getByText(/横轴按月份 1-12 对齐：实线为 2026 年，虚线为上一年 2025 年/)).toBeTruthy()
    expect(screen.getAllByText('5500 大卡 2025').length).toBeGreaterThan(0)
    expect(screen.getAllByText('5500 大卡 2026').length).toBeGreaterThan(0)
    expect(screen.getAllByText('727').length).toBeGreaterThan(0)
    expect(screen.getByText('5500 大卡长协价')).toBeTruthy()
    expect(screen.getByText('5000 大卡长协价')).toBeTruthy()
    expect(screen.getByText('4500 大卡长协价')).toBeTruthy()
    expect(screen.getByText('共 23 个月')).toBeTruthy()
    expect(screen.getByText('5500 大卡（元/吨）')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'CCTD 中国煤炭市场网' })).toBeTruthy()
    expect(
      screen.getByRole('combobox', { name: '近 90 个交易日' }),
    ).toBeTruthy()

    await user.click(screen.getByRole('button', { name: '5000 大卡' }))

    expect(screen.getAllByText('5000 大卡 2026').length).toBeGreaterThan(0)
    expect(screen.getAllByText('661').length).toBeGreaterThan(0)

    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) =>
          String(call[0]).endsWith('group=coalLtc&days=90&full=1'),
        ),
    ).toBe(true)
  })

  it('renders the passenger car production and sales dashboard', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '中国乘用车产销' })[0])

    expect(
      await screen.findByRole('heading', { name: '中国乘用车产销' }),
    ).toBeTruthy()
    expect(screen.getByText('乘联会 · 月度')).toBeTruthy()
    expect(screen.getAllByText('259.0').length).toBeGreaterThan(0)
    expect(screen.getByText('去年同月 284.6')).toBeTruthy()
    expect(screen.getByText('同比 -8.99%')).toBeTruthy()
    expect(
      screen.getByRole('heading', { name: '产量：今年 vs 去年' }),
    ).toBeTruthy()
    expect(
      screen.getByRole('heading', { name: '批发销量：今年 vs 去年' }),
    ).toBeTruthy()
    expect(screen.getByRole('img', { name: '产量：今年 vs 去年' })).toBeTruthy()
    expect(
      screen.getByRole('img', { name: '批发销量：今年 vs 去年' }),
    ).toBeTruthy()
    expect(screen.getByText('产量 2026')).toBeTruthy()
    expect(screen.getByText('产量 2025')).toBeTruthy()
    expect(screen.getAllByText('产量（万辆）').length).toBeGreaterThan(0)
    expect(screen.getByText('月度明细 · 狭义乘用车')).toBeTruthy()
    expect(
      screen.getByRole('link', { name: '乘联会（CPCA）' }),
    ).toBeTruthy()
    expect(screen.getByText(/数据更新：2026-09/)).toBeTruthy()
    expect(screen.getByText(/（共 5 个月）/)).toBeTruthy()
    expect(
      screen.queryByRole('combobox', { name: '近 90 个交易日' }),
    ).toBeNull()

    await user.click(screen.getByRole('button', { name: '广义乘用车' }))
    expect(screen.getAllByText('260.6').length).toBeGreaterThan(0)
    expect(screen.getByText('去年同月 288.1')).toBeTruthy()
    expect(screen.getByText('月度明细 · 广义乘用车')).toBeTruthy()

    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) =>
          String(call[0]).endsWith('group=autoSales&days=90'),
        ),
    ).toBe(true)
  })

  it('renders the U.S. M2 vs gold dashboard', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '美国 M2 vs 黄金' })[0])

    expect(
      await screen.findByRole('heading', { name: '美国 M2 货币供应 vs 黄金价格' }),
    ).toBeTruthy()
    expect(screen.getByText('美联储 · 世界银行')).toBeTruthy()
    expect(screen.getAllByText('23.41').length).toBeGreaterThan(0)
    expect(screen.getAllByText('4400').length).toBeGreaterThan(0)
    expect(screen.getByRole('img', { name: '美国 M2 vs 黄金价格' })).toBeTruthy()
    expect(
      screen.getByText(/美联储 H\.6 · M2（经 DBnomics 镜像）/),
    ).toBeTruthy()
    expect(
      screen.getByText(/世界银行 · 大宗商品月度价格（Pink Sheet）/),
    ).toBeTruthy()
    expect(screen.getByText(/数据更新：2026-09/)).toBeTruthy()
    expect(screen.getByText(/（共 3 个月）/)).toBeTruthy()
    expect(screen.queryByRole('combobox', { name: '近 90 个交易日' })).toBeNull()
    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) =>
          String(call[0]).endsWith('group=usM2Gold&days=90'),
        ),
    ).toBe(true)
  })

  it('renders the gold reserves dashboard', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '黄金储备' })[0])

    expect(
      await screen.findByRole('heading', { name: '黄金储备' }),
    ).toBeTruthy()
    expect(screen.getByText('外汇管理局 · 月度')).toBeTruthy()
    expect(screen.getAllByText('2409.59').length).toBeGreaterThan(0)
    expect(screen.getByText('+23.02')).toBeTruthy()
    expect(screen.getByText('+0.96%')).toBeTruthy()
    expect(screen.getByText('+4.60%')).toBeTruthy()
    expect(screen.getByText(/2025-10 起连续增加/)).toBeTruthy()
    expect(screen.getByRole('img', { name: '黄金储备（吨）' })).toBeTruthy()
    expect(screen.getByRole('img', { name: '月度增减（吨）' })).toBeTruthy()
    expect(
      screen.getByText(/国家外汇管理局 · 官方储备资产/),
    ).toBeTruthy()
    expect(screen.getByText(/（共 13 个月）/)).toBeTruthy()
    expect(screen.getByText(/最新 2026-09/)).toBeTruthy()
    expect(screen.queryByRole('combobox', { name: '近 90 个交易日' })).toBeNull()
    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) =>
          String(call[0]).endsWith('group=goldReserves&days=90'),
        ),
    ).toBe(true)
  })

  it('renders the U.S. returns comparison dashboard', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    expect(
      await screen.findByRole('heading', { name: '美股收益对比' }),
    ).toBeTruthy()
    expect(screen.getByText('价格收益 · 不含分红')).toBeTruthy()
    expect((await screen.findAllByText('嘉信美国红利股ETF')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('标普500指数').length).toBeGreaterThan(0)
    expect(screen.getAllByText('+30.44%').length).toBeGreaterThan(0)
    expect(screen.getAllByText('+10.73%').length).toBeGreaterThan(0)
    expect(screen.getByRole('img', { name: '区间累计收益' })).toBeTruthy()
    expect(screen.getByText(/Nasdaq 历史行情（已按拆股调整）/)).toBeTruthy()
    expect(screen.getAllByText(/腾讯美股指数日K/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/基准 2025-12-31/).length).toBeGreaterThan(0)
    expect(screen.getByRole('combobox', { name: '近 90 个交易日' })).toBeTruthy()
    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) =>
          String(call[0]).includes(
            'us-compare?symbols=SCHD%2CSP500%2CDGRO%2CQQQ%2CVYM%2CSMH&range=ytd',
          ),
        ),
    ).toBe(true)

    await user.click(screen.getByRole('button', { name: '近 1 年' }))
    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) => String(call[0]).includes('range=1y')),
    ).toBe(true)

    await user.type(
      screen.getByRole('textbox', { name: '对比标的' }),
      'spy',
    )
    await user.click(screen.getByRole('button', { name: '添加' }))
    expect(await screen.findByText('SPY')).toBeTruthy()
    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) =>
          String(call[0]).includes(
            'symbols=SCHD%2CSP500%2CDGRO%2CQQQ%2CVYM%2CSMH%2CSPY',
          ),
        ),
    ).toBe(true)
  })

  it('renders a planned group without requesting share data', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    const entries = screen.getAllByRole('button', { name: '待接入示例' })
    await user.click(entries[0])

    expect(await screen.findByText(/该分组的数据源尚未接入/)).toBeTruthy()
    expect(screen.getAllByText('待接入').length).toBeGreaterThan(0)
    expect(screen.queryByRole('button', { name: /刷新数据/ })).toBeNull()
    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) => String(call[0]).includes('group=plannedDemo')),
    ).toBe(false)
  })

  it('renders the A-share dividend yield dashboard', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: 'A股股息率' })[0])

    expect(
      await screen.findByRole('heading', { name: 'A股股息率' }),
    ).toBeTruthy()
    expect(screen.getByText('申万宏源 · 日度')).toBeTruthy()
    expect(screen.getAllByText('1.84').length).toBeGreaterThan(0)
    expect(screen.getAllByText('2.62').length).toBeGreaterThan(0)
    expect(screen.getAllByText('1.65').length).toBeGreaterThan(0)
    expect(screen.getAllByText('0.19').length).toBeGreaterThan(0)
    expect(screen.getByText('近5年 69% 分位')).toBeTruthy()
    expect(screen.getByText('近5年 5% 分位')).toBeTruthy()
    expect(screen.getByText('近5年 91% 分位')).toBeTruthy()
    expect(screen.getAllByText('较30天前 +0.14pp').length).toBeGreaterThan(0)
    expect(
      screen.getByRole('img', { name: 'A股股息率走势' }),
    ).toBeTruthy()
    expect(
      screen.getByRole('img', { name: '全A股息率与10年期国债利差' }),
    ).toBeTruthy()
    expect(
      screen.getByText(/申万宏源研究 · 指数分析/),
    ).toBeTruthy()
    expect(
      screen.getByText(/东方财富 · 中美国债收益率/),
    ).toBeTruthy()
    expect(screen.getByText(/（共 3 个交易日）/)).toBeTruthy()
    expect(screen.getAllByText(/最新 2026-10-30/).length).toBeGreaterThan(0)
    expect(screen.queryByRole('combobox', { name: '近 90 个交易日' })).toBeNull()
    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) =>
          String(call[0]).endsWith('group=dividendYield&days=90'),
        ),
    ).toBe(true)
  })

  it('renders the per-stock dividend yield monitor with the required columns', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '股息率监控' })[0])

    expect(
      await screen.findByRole('heading', { name: '股息率监控' }),
    ).toBeTruthy()
    expect(screen.getByText('个股股息率')).toBeTruthy()
    expect(screen.getByText('代码')).toBeTruthy()
    expect(screen.getByText('名称')).toBeTruthy()
    expect(screen.getByText('股息率')).toBeTruthy()
    expect(screen.getByText('实际分红比例')).toBeTruthy()
    expect(screen.getByText('承诺分红比例')).toBeTruthy()
    expect(screen.getByText('承诺到期年限')).toBeTruthy()
    expect(screen.getByText('长江电力')).toBeTruthy()
    expect(screen.getByText('中国神华')).toBeTruthy()
    expect(screen.getByText('3.22%')).toBeTruthy()
    expect(screen.getByText('4.04%')).toBeTruthy()
    expect(screen.getByText('71.50%')).toBeTruthy()
    expect(screen.getByText('75.56%')).toBeTruthy()
    expect(screen.getByText('70.0%')).toBeTruthy()
    expect(screen.getByText('2027 年')).toBeTruthy()
    expect(screen.getAllByText('2025 年报')).toHaveLength(2)
    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) =>
          String(call[0]).includes('group=dividendWatch'),
        ),
    ).toBe(true)
  })

  it('adds a watched stock from search results', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '股息率监控' })[0])
    await screen.findByText('个股股息率')

    await user.type(
      screen.getByRole('textbox', {
        name: '输入代码或名称添加，如 600900 / 长江电力',
      }),
      '600519',
    )
    await user.click(screen.getByRole('button', { name: '搜索' }))

    await waitFor(() => {
      expect(
        vi
          .mocked(fetchAPI)
          .mock.calls.some(
            (call) =>
              String(call[0]) === '/etf-shares/dividend-watch/items' &&
              (call[1] as { method?: string } | undefined)?.method === 'POST' &&
              String((call[1] as { body?: string }).body).includes('600519'),
          ),
      ).toBe(true)
    })
  })

  it('edits the committed payout ratio and removes a watched stock', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '股息率监控' })[0])
    await screen.findByText('个股股息率')

    await user.click(screen.getAllByTitle('点击填写承诺分红比例')[1])
    await user.type(screen.getByRole('spinbutton'), '50')
    await user.click(screen.getByRole('button', { name: '保存' }))

    await waitFor(() => {
      expect(
        vi
          .mocked(fetchAPI)
          .mock.calls.some(
            (call) =>
              String(call[0]) === '/etf-shares/dividend-watch/items/2' &&
              (call[1] as { method?: string } | undefined)?.method === 'PATCH' &&
              String((call[1] as { body?: string }).body).includes(
                '"committed_payout_ratio":50',
              ),
          ),
      ).toBe(true)
    })

    await user.click(screen.getAllByTitle('点击填写承诺到期年份')[1])
    await user.type(screen.getByRole('spinbutton'), '2028')
    await user.click(screen.getByRole('button', { name: '保存' }))

    await waitFor(() => {
      expect(
        vi
          .mocked(fetchAPI)
          .mock.calls.some(
            (call) =>
              String(call[0]) === '/etf-shares/dividend-watch/items/2' &&
              (call[1] as { method?: string } | undefined)?.method === 'PATCH' &&
              String((call[1] as { body?: string }).body).includes(
                '"committed_expiry_year":2028',
              ),
          ),
      ).toBe(true)
    })

    await user.click(screen.getAllByRole('button', { name: '删除' })[1])
    await user.click(screen.getAllByRole('button', { name: '确认删除' })[0])

    await waitFor(() => {
      expect(
        vi
          .mocked(fetchAPI)
          .mock.calls.some(
            (call) =>
              String(call[0]) === '/etf-shares/dividend-watch/items/2' &&
              (call[1] as { method?: string } | undefined)?.method === 'DELETE',
          ),
      ).toBe(true)
    })
  })

  it('renders the SCFI container freight dashboard', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '集运运价 SCFI' })[0])

    expect(
      await screen.findByRole('heading', { name: '集运运价 SCFI' }),
    ).toBeTruthy()
    expect(screen.getByText('上海航运交易所 · 周度')).toBeTruthy()
    expect(screen.getAllByText('3687.35').length).toBeGreaterThan(0)
    expect(screen.getByText('+6.01')).toBeTruthy()
    expect(screen.getByText('+0.16%')).toBeTruthy()
    expect(screen.getByText('+137.35')).toBeTruthy()
    expect(screen.getByText('+3.87%')).toBeTruthy()
    expect(screen.getByText('较 2026-10-02')).toBeTruthy()
    expect(screen.getByText('连续上涨')).toBeTruthy()
    expect(screen.getByText('自 2026-10-02 起')).toBeTruthy()
    expect(
      screen.getByRole('img', { name: 'SCFI 综合指数（点）' }),
    ).toBeTruthy()
    expect(screen.getByRole('img', { name: '周度涨跌（点）' })).toBeTruthy()
    expect(screen.getByText(/上海航运交易所 · SCFI/)).toBeTruthy()
    expect(screen.getByText(/OpenContainer · SCFI 周度整理/)).toBeTruthy()
    expect(screen.getByText(/（共 6 周）/)).toBeTruthy()
    expect(screen.getAllByText(/最新 2026-10-30/).length).toBeGreaterThan(0)
    expect(screen.queryByRole('combobox', { name: '近 90 个交易日' })).toBeNull()
    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) =>
          String(call[0]).endsWith('group=scfi&days=90'),
        ),
    ).toBe(true)
  })

  it('groups coal, aluminium, hydropower and hog under the industry category', async () => {
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    // 行业分类与市场、其它并列，各出现一次（桌面侧栏 + 移动端胶囊）
    expect(screen.getAllByText('市场')).toHaveLength(2)
    expect(screen.getAllByText('行业')).toHaveLength(2)
    expect(screen.getAllByText('其它')).toHaveLength(2)
    // 四个行业标签都在「行业」分类下，不再各自单独成类
    for (const label of ['煤炭', '电解铝', '水电', '生猪']) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0)
    }
  })

  it('shows a single hog entry without the category label', async () => {
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    // 桌面侧栏 + 移动端胶囊两个入口，标签统一为「生猪」，不再有「生猪周期」与分类标题
    expect(screen.queryAllByText('生猪周期')).toHaveLength(0)
    expect(screen.getAllByText('生猪')).toHaveLength(2)
  })

  it('renders the Yangtze hydropower dashboard', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '水电' })[0])

    expect(
      await screen.findByRole('heading', { name: '水电' }),
    ).toBeTruthy()
    expect(screen.getByText('长江电力 · 季度 / 湖北水文 · 日度')).toBeTruthy()
    expect(screen.getAllByText('923.14').length).toBeGreaterThan(0)
    expect(screen.getByText('-161.56')).toBeTruthy()
    expect(screen.getByText('-14.89%')).toBeTruthy()
    expect(screen.getByText('较 2025Q3')).toBeTruthy()
    expect(screen.getAllByText('425.40').length).toBeGreaterThan(0)
    expect(screen.getAllByText('1273.17').length).toBeGreaterThan(0)
    expect(screen.getByText('同比 -2.26%')).toBeTruthy()
    expect(screen.getByText('同比 -22.06%')).toBeTruthy()
    expect(
      screen.getByRole('img', { name: '六站季度发电量（亿千瓦时）' }),
    ).toBeTruthy()
    expect(
      screen.getByRole('img', { name: '总发电量今年与去年叠加曲线' }),
    ).toBeTruthy()
    expect(
      screen.getByRole('img', { name: '乌东德与三峡来水今年与去年叠加曲线' }),
    ).toBeTruthy()
    expect(screen.getByText('总发电量 2025')).toBeTruthy()
    expect(screen.getByText('总发电量 2026')).toBeTruthy()
    expect(screen.getByText('乌东德来水 2025')).toBeTruthy()
    expect(screen.getByText('乌东德来水 2026')).toBeTruthy()
    expect(screen.getByText('三峡来水 2025')).toBeTruthy()
    expect(screen.getByText('三峡来水 2026')).toBeTruthy()
    expect(
      screen.getAllByText('2025 年虚线为去年同期，2026 年实线为今年，按季度对齐')
        .length,
    ).toBe(2)
    expect(
      screen.getByText(/东方财富 · 长江电力发电量公告/),
    ).toBeTruthy()
    expect(screen.getByText(/（共 6 个季度）/)).toBeTruthy()
    expect(screen.getAllByText(/最新 2026Q3/).length).toBeGreaterThan(0)
    expect(screen.queryByRole('combobox', { name: '近 90 个交易日' })).toBeNull()
    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) =>
          String(call[0]).endsWith('group=hydropower&days=90'),
        ),
    ).toBe(true)
  })

  it('refreshes through the POST endpoint and shows the backfill banner', async () => {
    const user = userEvent.setup()
    vi.mocked(fetchAPI).mockImplementation((path => {
      if (path === '/etf-shares/catalog') return Promise.resolve(catalog)
      if (path.includes('/us-compare')) return Promise.resolve(usComparePayload)
      if (path.includes('/refresh')) {
        return Promise.resolve({
          ...hs300Curve,
          coverage: { trading_days: 41, target: 90, complete: false },
        })
      }
      return Promise.resolve(hs300Curve)
    }) as never)
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: /刷新数据/ })[0])

    await waitFor(() =>
      expect(vi.mocked(fetchAPI)).toHaveBeenCalledWith(
        expect.stringContaining('/etf-shares/refresh'),
        expect.objectContaining({ method: 'POST' }),
      ),
    )
    expect(await screen.findByText(/历史数据补齐中（41\/90 个交易日）/)).toBeTruthy()
  })

  it('refreshes every available tab in one click', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getByRole('button', { name: '刷新全部' }))

    await waitFor(() =>
      expect(
        vi
          .mocked(fetchAPI)
          .mock.calls.some((call) =>
            String(call[0]).includes('/refresh?group=hydropower'),
          ),
      ).toBe(true),
    )

    const calls = vi.mocked(fetchAPI).mock.calls.map((call) => String(call[0]))
    for (const group of catalog.groups.filter((item) => item.available)) {
      if (group.id === 'usCompare') {
        expect(
          calls.some(
            (path) => path.includes('/us-compare') && path.includes('refresh=1'),
          ),
        ).toBe(true)
        continue
      }
      expect(
        calls.some((path) =>
          path.includes(`/refresh?group=${group.id}&days=90`),
        ),
      ).toBe(true)
    }
    expect(calls.some((path) => path.includes('group=plannedDemo'))).toBe(false)
  })

  it('hosts the cash option and buyback event tabs', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '现金选择权' })[0])
    expect(await screen.findByText('现金选择权面板')).toBeTruthy()
    expect(screen.queryByRole('button', { name: '刷新全部' })).toBeNull()

    await user.click(screen.getAllByRole('button', { name: '回购注销' })[0])
    expect(await screen.findByText('回购注销面板')).toBeTruthy()
  })

  it('refreshes the US compare view the user is looking at when refreshing all', async () => {
    const user = userEvent.setup()
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(await screen.findByRole('button', { name: '近 1 年' }))
    await waitFor(() =>
      expect(
        vi
          .mocked(fetchAPI)
          .mock.calls.some(
            (call) =>
              String(call[0]).includes('/us-compare') &&
              String(call[0]).includes('range=1y'),
          ),
      ).toBe(true),
    )
    vi.mocked(fetchAPI).mockClear()

    await user.click(screen.getByRole('button', { name: '刷新全部' }))

    await waitFor(() =>
      expect(
        vi
          .mocked(fetchAPI)
          .mock.calls.some(
            (call) =>
              String(call[0]).includes('/us-compare') &&
              String(call[0]).includes('range=1y') &&
              String(call[0]).includes('refresh=1'),
          ),
      ).toBe(true),
    )
  })

  it('keeps refreshing the remaining tabs when one group fails', async () => {
    const user = userEvent.setup()
    vi.mocked(fetchAPI).mockImplementation(((path: string) => {
      if (path === '/etf-shares/catalog') return Promise.resolve(catalog)
      if (path.includes('/refresh?group=margin')) {
        return Promise.reject(new Error('margin refresh failed'))
      }
      if (path.includes('/us-compare')) return Promise.resolve(usComparePayload)
      if (path.includes('/refresh')) return Promise.resolve(hs300Curve)
      return Promise.resolve(hs300Curve)
    }) as never)
    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getByRole('button', { name: '刷新全部' }))

    await waitFor(() =>
      expect(
        vi
          .mocked(fetchAPI)
          .mock.calls.some((call) =>
            String(call[0]).includes('/refresh?group=hydropower'),
          ),
      ).toBe(true),
    )
    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) =>
          String(call[0]).includes('/refresh?group=coalPrice'),
        ),
    ).toBe(true)
    expect(
      vi
        .mocked(fetchAPI)
        .mock.calls.some((call) =>
          String(call[0]).includes('/refresh?group=globalCoal'),
        ),
    ).toBe(false)
  })

  it('renders the El Niño monitor tab in other category and refreshes it', async () => {
    const user = userEvent.setup()
    const ensoCatalog = {
      ...catalog,
      groups: [
        ...catalog.groups,
        {
          id: 'enso',
          label: '厄尔尼诺监测',
          category: 'other',
          available: true,
          accent: '#0284c7',
          funds: [],
        },
      ],
    }
    const ensoPayload = {
      group: 'enso',
      group_label: '厄尔尼诺监测',
      scope: 'global',
      as_of: '2026-12-23',
      dates: ['2026-12-09', '2026-12-16', '2026-12-23'],
      metrics: [
        { id: 'nino34_abs', label: '周频 Niño3.4 距平', unit: '°C', latest: 3.6, latest_date: '2026-12-23', prior: 3.6, delta: 0, delta_pct: null },
        { id: 'nino34_rel', label: '周频相对 Niño3.4', unit: '°C', latest: 2.6, latest_date: '2026-12-23', prior: 2.6, delta: 0, delta_pct: null },
        { id: 'oni', label: 'ONI', unit: '°C', latest: 2.73, latest_date: 'SON 2026', prior: 2.4, delta: 0.33, delta_pct: null },
        { id: 'roni', label: 'RONI', unit: '°C', latest: 2.15, latest_date: 'SON 2026', prior: 1.8, delta: 0.35, delta_pct: null },
        { id: 'soi', label: 'SOI', unit: '', latest: -1.9, latest_date: '2026-11', prior: -1.7, delta: -0.2, delta_pct: null },
        { id: 'olr', label: 'OLR', unit: 'W/m²', latest: -44.64, latest_date: '2026-11', prior: -43.54, delta: -1.1, delta_pct: null },
      ],
      series: [
        { id: 'abs_nino34', label: '绝对距平', color: '#dc2626', values: [3.4, 3.6, 3.6] },
        { id: 'rel_nino34', label: '相对距平', color: '#0284c7', values: [2.5, 2.6, 2.6] },
      ],
      sources: [],
      coverage: { trading_days: 3, target: 3, complete: true },
      enso: {
        weekly: {
          dates: ['2026-12-09', '2026-12-16', '2026-12-23'],
          abs: { nino34: [3.4, 3.6, 3.6], nino3: [3.2, 4.9, 4.9], nino4: [1.3, 1.4, 1.4], nino12: [5.8, 6.4, 5.2] },
          rel: { nino34: [2.5, 2.6, 2.6], nino3: [3.1, 4.1, 4.1], nino4: [0.8, 0.0, 0.0], nino12: [5.1, 5.3, 4.6] },
        },
        seasonal: {
          labels: ['MJJ 2026', 'JJA 2026', 'SON 2026'],
          oni: [1.39, 1.8, 2.73],
          roni: [0.97, 1.36, 2.15],
          oni_streak: 6,
          lanina_streak: 0,
        },
        atmosphere: {
          soi_dates: ['2026-10', '2026-11'],
          soi: [-1.7, -1.9],
          olr_dates: ['2026-10', '2026-11'],
          olr: [-43.54, -44.64],
        },
        outlook_url: 'https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso_advisory/ensodisc.shtml',
        indices_page_url: 'https://www.cpc.ncep.noaa.gov/data/indices/',
      },
    }

    vi.mocked(fetchAPI).mockImplementation(((path: string) => {
      if (path === '/etf-shares/catalog') return Promise.resolve(ensoCatalog)
      if (path.includes('/curve?group=enso')) return Promise.resolve(ensoPayload)
      if (path.includes('/refresh?group=enso')) return Promise.resolve(ensoPayload)
      if (path.includes('/us-compare')) return Promise.resolve(usComparePayload)
      return Promise.resolve(hs300Curve)
    }) as never)

    render(<EtfSharesPage />)
    await screen.findAllByText('沪深300ETF华泰柏瑞')

    await user.click(screen.getAllByRole('button', { name: '厄尔尼诺监测' })[0])

    expect(await screen.findByText('厄尔尼诺 / ENSO 监测')).toBeTruthy()
    expect(screen.getByText('超强厄尔尼诺水平')).toBeTruthy()
    expect(screen.getByText('事件温度连续性门槛已满足')).toBeTruthy()
    expect(screen.getByText('周频 Niño3.4 距平')).toBeTruthy()
    expect(screen.getByText('周频相对 Niño3.4（去增暖）')).toBeTruthy()
    expect(screen.getByText('3.60')).toBeTruthy()
    expect(screen.getByText('-44.64')).toBeTruthy()
    expect(screen.getByText(/周度 3 期 · 滑动季 3 期/)).toBeTruthy()
    expect(screen.queryByRole('combobox', { name: '近 90 个交易日' })).toBeNull()

    vi.mocked(fetchAPI).mockClear()
    await user.click(screen.getByRole('button', { name: '刷新数据' }))
    await waitFor(() =>
      expect(
        vi
          .mocked(fetchAPI)
          .mock.calls.some(
            (call) =>
              String(call[0]).includes('/refresh?group=enso') &&
              (call[1] as RequestInit | undefined)?.method === 'POST',
          ),
      ).toBe(true),
    )
  })
})
