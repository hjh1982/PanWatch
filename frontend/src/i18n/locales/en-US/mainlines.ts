import type { TranslationShape } from '../../resource-types'
import { mainlines as zhMainlines } from '../zh-CN/mainlines'

export const mainlines = {
  title: 'Mainline calendar',
  description: 'EastMoney concept boards (original names) are scored after each close by daily gain, 3-day gain, volume expansion and turnover; up to 6 months can be backfilled.',
  summary: '{{days}} trading days · {{mainlineDays}} days with a mainline',
  monthLabel: '{{year}} / {{month}}',
  weekdays: {
    mon: 'Mon',
    tue: 'Tue',
    wed: 'Wed',
    thu: 'Thu',
    fri: 'Fri',
    sat: 'Sat',
    sun: 'Sun',
  },
  actions: {
    prevMonth: 'Previous month',
    nextMonth: 'Next month',
    refresh: 'Refresh month',
    rebuild: 'Backfill 6 months',
    review: 'Review',
    retry: 'Retry',
  },
  status: {
    loading: 'Loading…',
    uncovered: 'Pending',
    noMainline: 'No mainline',
    empty: 'No trading days in this month',
  },
  backfill: {
    starting: 'Fetching EastMoney concept boards…',
    running: 'Backfilling mainline data ({{done}}/{{total}} boards)',
    failed: 'Backfill failed: {{error}}',
    done: 'Backfill complete, wrote {{days}} trading days',
  },
  detail: {
    title: '{{date}} mainline details',
    rule: 'Score = daily gain percentile × 50% + 3-day gain percentile × 25% + volume expansion percentile × 15% + turnover percentile × 10%',
    mainline: 'Mainline boards',
    candidates: 'Candidate boards (top 5 by score)',
    noMainline: 'No board reached the mainline threshold on this day',
    uncovered: 'Data for this day has not been generated yet',
    rank: 'Mainline #{{rank}}',
    boardCode: 'Board code',
    metrics: {
      score: 'Score',
      ret1: 'Daily gain',
      ret3: '3-day gain',
      ret5: '5-day gain',
      amountRatio: 'Volume ratio',
      turnover: 'Turnover',
      rankPct: 'Gain percentile',
    },
    close: 'Close',
  },
  errors: {
    load: 'Failed to load mainline data',
    rebuild: 'Failed to start backfill',
  },
} as const satisfies TranslationShape<typeof zhMainlines>
