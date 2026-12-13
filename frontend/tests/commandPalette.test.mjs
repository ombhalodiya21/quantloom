import assert from 'node:assert/strict'
import test from 'node:test'
import { filterCommandItems } from '../src/lib/commandPaletteFilter.mjs'

const SAMPLE_ITEMS = [
  {
    id: 'proj-alpha-1',
    category: 'Project',
    label: 'NSE Momentum Alpha (intraday)',
    hint: 'IN_EQUITY',
    keywords: 'project nse momentum',
    onSelect: () => {},
  },
  {
    id: 'bt-run-99',
    category: 'Backtest',
    label: 'BTCUSDT · 1h (run99)',
    hint: 'Sharpe 1.84',
    keywords: 'backtest btcusdt sharpe',
    onSelect: () => {},
  },
  {
    id: 'dep-live-7',
    category: 'Deployment',
    label: 'RELIANCE.NS · LIVE (RUNNING)',
    hint: 'kotak_neo',
    keywords: 'deployment reliance live kotak',
    onSelect: () => {},
  },
  {
    id: 'act-theme',
    category: 'Preferences',
    label: 'Switch to Sunlit Brushed-Aluminum Light',
    hint: 'Light',
    keywords: 'theme dark light obsidian sunlit',
    onSelect: () => {},
  },
  {
    id: 'sym-ETHUSDT',
    category: 'Crypto',
    label: 'ETHUSDT — Ethereum Spot',
    hint: 'Crypto',
    keywords: 'ETHUSDT Ethereum Crypto',
    onSelect: () => {},
  },
]

test('returns all items when query is empty', () => {
  const res = filterCommandItems(SAMPLE_ITEMS, '', () => {}, () => {})
  assert.equal(res.length, SAMPLE_ITEMS.length)
})

test('matches projects, backtests, deployments, and theme toggle by keyword', () => {
  assert.equal(filterCommandItems(SAMPLE_ITEMS, 'momentum', () => {}, () => {})[0].id, 'proj-alpha-1')
  assert.equal(filterCommandItems(SAMPLE_ITEMS, 'run99', () => {}, () => {})[0].id, 'bt-run-99')
  assert.equal(filterCommandItems(SAMPLE_ITEMS, 'kotak', () => {}, () => {})[0].id, 'dep-live-7')
  assert.equal(filterCommandItems(SAMPLE_ITEMS, 'sunlit', () => {}, () => {})[0].id, 'act-theme')
})

test('prepends custom ticker jump when query is not an exact symbol match', () => {
  let jumped = ''
  let closed = false
  const res = filterCommandItems(
    SAMPLE_ITEMS,
    'SOLUSDT',
    (sym) => {
      jumped = sym
    },
    () => {
      closed = true
    },
  )
  assert.equal(res[0].id, 'sym-custom-SOLUSDT')
  assert.equal(res[0].category, 'Custom Ticker')
  res[0].onSelect()
  assert.equal(jumped, 'SOLUSDT')
  assert.equal(closed, true)
})

test('does not duplicate custom ticker when exact symbol already matched', () => {
  const res = filterCommandItems(SAMPLE_ITEMS, 'ETHUSDT', () => {}, () => {})
  assert.equal(res.some((item) => item.id === 'sym-custom-ETHUSDT'), false)
  assert.equal(res[0].id, 'sym-ETHUSDT')
})
