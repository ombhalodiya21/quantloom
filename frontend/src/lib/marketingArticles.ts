export interface MarketingArticle {
  slug: string
  title: string
  summary: string
  category: string
  readTime: string
  sections: { heading: string; body: string }[]
  source?: { label: string; href: string }
}

export const MARKETING_ARTICLES: MarketingArticle[] = [
  {
    slug: 'zero-lookahead-decimal-math',
    title: 'Zero-lookahead testing and decimal-safe accounting',
    summary: 'How event timing and fixed-point arithmetic make a research ledger easier to inspect.',
    category: 'Backtesting',
    readTime: '6 min',
    sections: [
      { heading: 'Separate the signal from the fill', body: 'A backtest should decide when information became available, then model when an order could act on it. QuantLoom shifts strategy-visible bars so a signal cannot read a candle that has not closed yet. This is a software control, not proof that every real market effect has been modeled.' },
      { heading: 'Use decimal values for money', body: 'Binary floating-point values cannot represent many decimal fractions exactly. QuantLoom uses Decimal-based calculations in its backend quant and execution paths for prices, quantities, fees, and PnL. Display formatting is separate from the ledger calculation.' },
      { heading: 'Inspect assumptions', body: 'Fees, slippage, partial fills, market impact, data gaps, and latency can change results. Treat each simulation as a model with limits, compare it with independent data, and avoid reading a backtest as a forecast.' },
    ],
  },
  {
    slug: '4-gate-overfit-prevention',
    title: 'Four gates for a more careful strategy review',
    summary: 'A structured review of edge, sample size, walk-forward behavior, and drawdown.',
    category: 'Validation',
    readTime: '5 min',
    sections: [
      { heading: 'Edge and costs', body: 'A measured edge should be evaluated after the configured transaction costs. Small changes to fees, slippage, or data sampling can erase a weak signal.' },
      { heading: 'Sample size and stability', body: 'A small set of trades can make a noisy result look convincing. Review trade counts, regime coverage, and out-of-sample behavior rather than relying on one aggregate score.' },
      { heading: 'Walk-forward review', body: 'Repeatedly tuning against the same holdout can overfit that holdout. Keep a final untouched evaluation period and record how each strategy version was selected.' },
      { heading: 'Drawdown and human review', body: 'Risk measures describe past simulated paths, not the maximum loss a future strategy can incur. Review failure modes and confirm every live action manually.' },
    ],
  },
  {
    slug: 'sebi-2026-static-ip-algo-stack',
    title: 'Static IP controls and India’s 2026 retail algo timeline',
    summary: 'What configurable broker controls can do, and where broker approval and exchange rules still apply.',
    category: 'Broker integrations',
    readTime: '7 min',
    source: { label: 'SEBI circular: September 30, 2025 timeline extension', href: 'https://www.sebi.gov.in/legal/circulars/sep-2025/extension-of-timeline-for-implementation-of-sebi-circular-dated-february-04-2025-on-safer-participation-of-retail-investors-in-algorithmic-trading-_96979.html' },
    sections: [
      { heading: 'The published timeline', body: 'SEBI’s September 30, 2025 circular states that the retail algo framework and implementation standards apply to all stock brokers from April 1, 2026. The broker remains responsible for its own procedures, onboarding, and exchange obligations.' },
      { heading: 'What static IP means here', body: 'The circular describes broker-whitelisted static IP access for API-based algo trading. A software setting that checks an outbound IP is only an operational safeguard; it is not exchange registration, broker approval, or a compliance certificate.' },
      { heading: 'Keep responsibilities clear', body: 'QuantLoom includes configurable broker controls such as order throttles, session checks, and IP verification hooks. Users must confirm current broker terms and applicable exchange standards with their broker. Never assume an integration alone authorizes live algo trading.' },
    ],
  },
  {
    slug: 'binance-2026-ws-api-architecture',
    title: 'Replacing legacy REST listenKey polling with Binance WS API v3',
    summary: 'How signature-authenticated WebSocket user streams cut round-trip overhead and eliminate stale keepalive timers.',
    category: 'Broker integrations',
    readTime: '5 min',
    sections: [
      { heading: 'Signature subscription on a single socket', body: 'Legacy user data streams required polling REST listenKey keepalives every 30 minutes. QuantLoom signs userDataStream.subscribe.signature directly over wss://ws-api.binance.com:443/ws-api/v3.' },
      { heading: 'Deterministic reconciliation against shadow state', body: 'Every executionReport message reconciles with QuantLoom OrderIntentManager state. Any mismatch triggers drift alerting before new orders dispatch.' },
      { heading: 'Safe testnet verification', body: 'Validate credentials and websocket heartbeats on Binance Testnet before authorizing live step-up deployments.' },
    ],
  },
]
