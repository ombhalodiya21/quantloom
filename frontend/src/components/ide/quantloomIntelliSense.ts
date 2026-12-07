import type { Monaco } from '@monaco-editor/react'

const registeredMonacos = new WeakSet<object>()

interface ApiSymbolDoc {
  label: string
  kind: 'class' | 'method' | 'property' | 'constant' | 'snippet'
  insertText: string
  isSnippet?: boolean
  detail: string
  documentation: string
  signature?: {
    label: string
    parameters: Array<{ label: string; documentation: string }>
  }
}

const QUANTLOOM_API_DOCS: ApiSymbolDoc[] = [
  {
    label: 'Strategy',
    kind: 'class',
    insertText:
      'class ${1:MyStrategy}(Strategy):\n    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:\n        ${0:pass}',
    isSnippet: true,
    detail: 'QuantLoom Base Strategy',
    documentation:
      'Inherit from `app.backtest.strategy.Strategy` and implement `on_bar(self, context, bar)` for event-driven zero-lookahead execution.',
  },
  {
    label: 'StrategyContext',
    kind: 'class',
    insertText: 'StrategyContext',
    detail: 'app.backtest.strategy.StrategyContext',
    documentation:
      'Execution context passed into `on_bar`: exposes `context.symbol`, `context.cash`, `context.equity`, `context.history`, and `context.position()`.',
  },
  {
    label: 'BarEvent',
    kind: 'class',
    insertText: 'BarEvent',
    detail: 'app.backtest.strategy.BarEvent',
    documentation:
      'Normalized OHLCV bar event (`timestamp`, `open`, `high`, `low`, `close`, `volume`).',
  },
  {
    label: 'Decimal',
    kind: 'class',
    insertText: "Decimal('${1:0.00}')",
    isSnippet: true,
    detail: 'decimal.Decimal — Precision Financial Math',
    documentation:
      'Exact arbitrary-precision decimal arithmetic recommended across sizing, ledger, fee, slippage, and price math.',
    signature: {
      label: "Decimal(value: str | int | Decimal = '0') -> Decimal",
      parameters: [
        {
          label: 'value: str | int | Decimal',
          documentation: 'Pass strings (e.g. `"0.01"`) to avoid IEEE-754 float rounding artifacts.',
        },
      ],
    },
  },
  {
    label: 'buy',
    kind: 'method',
    insertText: "buy(${1:context.symbol}, ${2:1.0}, order_type='${3|MARKET,LIMIT,STOP_LOSS,BRACKET|}')",
    isSnippet: true,
    detail: '(method) Strategy.buy(symbol, quantity, order_type="MARKET", ...)',
    documentation:
      'Submit a long entry or short cover order in the strategy sandbox or paper/live broker engine.',
    signature: {
      label:
        "self.buy(symbol: str, quantity: float | Decimal, order_type: str = 'MARKET', limit_price: float | None = None, stop_price: float | None = None) -> None",
      parameters: [
        { label: 'symbol: str', documentation: 'Instrument symbol, usually `context.symbol`.' },
        { label: 'quantity: float | Decimal', documentation: 'Positive unit or contract quantity.' },
        { label: "order_type: str = 'MARKET'", documentation: 'One of MARKET, LIMIT, STOP_LOSS, or BRACKET.' },
        { label: 'limit_price: float | None = None', documentation: 'Required for LIMIT or BRACKET orders.' },
        { label: 'stop_price: float | None = None', documentation: 'Required for STOP_LOSS or BRACKET orders.' },
      ],
    },
  },
  {
    label: 'sell',
    kind: 'method',
    insertText: "sell(${1:context.symbol}, ${2:context.position()}, order_type='${3|MARKET,LIMIT,STOP_LOSS,BRACKET|}')",
    isSnippet: true,
    detail: '(method) Strategy.sell(symbol, quantity, order_type="MARKET", ...)',
    documentation:
      'Submit a short entry or long exit order with optional limit or stop trigger.',
    signature: {
      label:
        "self.sell(symbol: str, quantity: float | Decimal, order_type: str = 'MARKET', limit_price: float | None = None, stop_price: float | None = None) -> None",
      parameters: [
        { label: 'symbol: str', documentation: 'Instrument symbol, usually `context.symbol`.' },
        { label: 'quantity: float | Decimal', documentation: 'Positive unit or contract quantity.' },
        { label: "order_type: str = 'MARKET'", documentation: 'One of MARKET, LIMIT, STOP_LOSS, or BRACKET.' },
        { label: 'limit_price: float | None = None', documentation: 'Required for LIMIT or BRACKET orders.' },
        { label: 'stop_price: float | None = None', documentation: 'Required for STOP_LOSS or BRACKET orders.' },
      ],
    },
  },
  {
    label: 'position',
    kind: 'method',
    insertText: 'position(${1:context.symbol})',
    isSnippet: true,
    detail: '(method) StrategyContext.position(symbol: str | None = None) -> float',
    documentation: 'Returns net signed position quantity (`> 0` long, `< 0` short, `0` flat).',
    signature: {
      label: 'context.position(symbol: str | None = None) -> float',
      parameters: [
        { label: 'symbol: str | None = None', documentation: 'Optional symbol override (defaults to active symbol).' },
      ],
    },
  },
  {
    label: 'on_bar',
    kind: 'method',
    insertText: 'def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:\n    ${0:pass}',
    isSnippet: true,
    detail: '(hook) Strategy.on_bar(context, bar) -> None',
    documentation: 'Called sequentially on each historical or live OHLCV bar with zero lookahead.',
  },
  {
    label: 'context.cash',
    kind: 'property',
    insertText: 'context.cash',
    detail: 'context.cash: float',
    documentation: 'Available buying-power cash balance in account currency.',
  },
  {
    label: 'context.equity',
    kind: 'property',
    insertText: 'context.equity',
    detail: 'context.equity: float',
    documentation: 'Marked-to-market total account equity (`cash + unrealized`).',
  },
  {
    label: 'context.history',
    kind: 'property',
    insertText: 'context.history',
    detail: 'context.history: list[BarEvent]',
    documentation: 'Chronological list of closed bars seen strictly up to the current bar.',
  },
  {
    label: 'bar.close',
    kind: 'property',
    insertText: 'bar.close',
    detail: 'bar.close: float',
    documentation: 'Current bar closing price.',
  },
  {
    label: 'bar.high',
    kind: 'property',
    insertText: 'bar.high',
    detail: 'bar.high: float',
    documentation: 'Current bar high price.',
  },
  {
    label: 'bar.low',
    kind: 'property',
    insertText: 'bar.low',
    detail: 'bar.low: float',
    documentation: 'Current bar low price.',
  },
  {
    label: 'bar.volume',
    kind: 'property',
    insertText: 'bar.volume',
    detail: 'bar.volume: float',
    documentation: 'Current bar traded volume.',
  },
  {
    label: 'MARKET',
    kind: 'constant',
    insertText: "'MARKET'",
    detail: "OrderType = 'MARKET'",
    documentation: 'Execute immediately at next open / market ask-bid with configured slippage.',
  },
  {
    label: 'LIMIT',
    kind: 'constant',
    insertText: "'LIMIT'",
    detail: "OrderType = 'LIMIT'",
    documentation: 'Passive order filled only at or better than `limit_price`.',
  },
  {
    label: 'STOP_LOSS',
    kind: 'constant',
    insertText: "'STOP_LOSS'",
    detail: "OrderType = 'STOP_LOSS'",
    documentation: 'Protective stop order triggered once bar touches `stop_price`.',
  },
  {
    label: 'BRACKET',
    kind: 'constant',
    insertText: "'BRACKET'",
    detail: "OrderType = 'BRACKET'",
    documentation: 'Entry paired with coordinated take-profit limit and protective stop-loss legs.',
  },
  {
    label: 'ema_indicator',
    kind: 'snippet',
    insertText:
      'alpha = 2.0 / (${1:period} + 1)\nema_val = closes[0]\nfor px in closes[1:]:\n    ema_val = alpha * px + (1.0 - alpha) * ema_val',
    isSnippet: true,
    detail: 'Indicator: Exponential Moving Average (EMA)',
    documentation: 'Zero-dependency streaming EMA over closing prices.',
  },
  {
    label: 'sma_indicator',
    kind: 'snippet',
    insertText: 'sma_val = sum(closes[-${1:20}:]) / ${1:20}',
    isSnippet: true,
    detail: 'Indicator: Simple Moving Average (SMA)',
    documentation: 'Trailing arithmetic SMA over the last N closes.',
  },
  {
    label: 'rsi_indicator',
    kind: 'snippet',
    insertText:
      'deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]\ngains = [max(d, 0.0) for d in deltas[-${1:14}:]]\nlosses = [max(-d, 0.0) for d in deltas[-${1:14}:]]\nrs = (sum(gains) / max(len(gains), 1)) / max(sum(losses) / max(len(losses), 1), 1e-9)\nrsi = 100.0 - (100.0 / (1.0 + rs))',
    isSnippet: true,
    detail: 'Indicator: Relative Strength Index (RSI-14)',
    documentation: 'Bounded 0-100 momentum oscillator comparing average gains and losses.',
  },
  {
    label: 'quantloom_imports',
    kind: 'snippet',
    insertText:
      'from decimal import Decimal\nfrom app.backtest.strategy import BarEvent, Strategy, StrategyContext',
    isSnippet: true,
    detail: 'QuantLoom Strategy & Decimal Imports',
    documentation: 'Standard imports for QuantLoom strategy modules.',
  },
]

export function defineQuantLoomThemes(monaco: Monaco): void {
  const color = (token: string, fallback: string) => {
    const val = getComputedStyle(document.documentElement)
      .getPropertyValue(token)
      .trim()
      .replace(/^#/, '')
    return val || fallback
  }
  const alpha = (token: string, fallback: string, suffix: string) =>
    `${color(token, fallback)}${suffix}`

  const palette = (light: boolean) => ({
    base: light ? ('vs' as const) : ('vs-dark' as const),
    inherit: true,
    rules: [
      {
        token: '',
        foreground: color('--text-primary', light ? '0f172a' : 'e2e8f0'),
        background: color('--bg-canvas', light ? 'ffffff' : '0d1117'),
      },
      { token: 'comment', foreground: color('--text-muted', '64748b'), fontStyle: 'italic' },
      { token: 'keyword', foreground: color('--accent-cyan', '06b6d4'), fontStyle: 'bold' },
      { token: 'string', foreground: color('--accent-amber', 'd97706') },
      { token: 'number', foreground: color('--accent-blue', '2563eb') },
      { token: 'type.identifier', foreground: color('--accent-blue', '2563eb') },
      { token: 'identifier', foreground: color('--text-primary', light ? '0f172a' : 'e2e8f0') },
    ],
    colors: {
      'editor.background': `#${color('--bg-canvas', light ? 'ffffff' : '0d1117')}`,
      'editor.foreground': `#${color('--text-primary', light ? '0f172a' : 'e2e8f0')}`,
      'editor.selectionBackground': `#${alpha('--accent-blue', '2563eb', '55')}`,
      'editor.inactiveSelectionBackground': `#${alpha('--accent-blue', '2563eb', '33')}`,
      'editor.lineHighlightBackground': `#${color('--bg-elevated', light ? 'f8fafc' : '161b22')}`,
      'editorGutter.background': `#${color('--bg-canvas', light ? 'ffffff' : '0d1117')}`,
      'editorLineNumber.foreground': `#${color('--text-muted', '64748b')}`,
      'editorLineNumber.activeForeground': `#${color('--accent-cyan', '06b6d4')}`,
      'editorCursor.foreground': `#${color('--accent-cyan', '06b6d4')}`,
      'editorIndentGuide.background': `#${color('--border-subtle', light ? 'e2e8f0' : '1e293b')}`,
      'editorIndentGuide.activeBackground': `#${color('--accent-blue', '2563eb')}`,
    },
  })

  monaco.editor.defineTheme('quantloom-dark', palette(false))
  monaco.editor.defineTheme('quantloom-light', palette(true))
  monaco.editor.defineTheme('high-contrast', {
    base: 'hc-black',
    inherit: true,
    rules: [
      { token: 'keyword', foreground: '22d3ee', fontStyle: 'bold' },
      { token: 'string', foreground: 'fbbf24' },
      { token: 'number', foreground: '60a5fa' },
      { token: 'comment', foreground: '94a3b8', fontStyle: 'italic' },
    ],
    colors: {
      'editor.background': '#000000',
      'editor.foreground': '#ffffff',
      'editorCursor.foreground': '#06b6d4',
    },
  })
}

export function registerQuantLoomIntelliSense(monaco: Monaco): void {
  defineQuantLoomThemes(monaco)
  if (registeredMonacos.has(monaco)) return
  registeredMonacos.add(monaco)

  const kindMap = {
    class: monaco.languages.CompletionItemKind.Class,
    method: monaco.languages.CompletionItemKind.Method,
    property: monaco.languages.CompletionItemKind.Property,
    constant: monaco.languages.CompletionItemKind.EnumMember,
    snippet: monaco.languages.CompletionItemKind.Snippet,
  }

  type CompletionFn = Parameters<
    Monaco['languages']['registerCompletionItemProvider']
  >[1]['provideCompletionItems']
  type TextModel = Parameters<CompletionFn>[0]
  type EditorPosition = Parameters<CompletionFn>[1]

  monaco.languages.registerCompletionItemProvider('python', {
    triggerCharacters: ['.', "'", '"'],
    provideCompletionItems: (model: TextModel, position: EditorPosition) => {
      const word = model.getWordUntilPosition(position)
      const range = {
        startLineNumber: position.lineNumber,
        endLineNumber: position.lineNumber,
        startColumn: word.startColumn,
        endColumn: word.endColumn,
      }
      return {
        suggestions: QUANTLOOM_API_DOCS.map((doc) => ({
          label: doc.label,
          kind: kindMap[doc.kind],
          detail: doc.detail,
          documentation: { value: doc.documentation },
          insertText: doc.insertText,
          insertTextRules: doc.isSnippet
            ? monaco.languages.CompletionItemInsertTextRule.InsertAsSnippet
            : undefined,
          range,
        })),
      }
    },
  })

  monaco.languages.registerHoverProvider('python', {
    provideHover: (model: TextModel, position: EditorPosition) => {
      const word = model.getWordAtPosition(position)
      if (!word) return null
      const doc = QUANTLOOM_API_DOCS.find(
        (item) => item.label === word.word || item.label.endsWith(`.${word.word}`),
      )
      if (!doc) return null
      return {
        range: {
          startLineNumber: position.lineNumber,
          endLineNumber: position.lineNumber,
          startColumn: word.startColumn,
          endColumn: word.endColumn,
        },
        contents: [
          { value: `**${doc.detail}**` },
          { value: doc.documentation },
        ],
      }
    },
  })

  monaco.languages.registerSignatureHelpProvider('python', {
    signatureHelpTriggerCharacters: ['(', ','],
    provideSignatureHelp: (model: TextModel, position: EditorPosition) => {
      const textUntil = model.getValueInRange({
        startLineNumber: position.lineNumber,
        startColumn: 1,
        endLineNumber: position.lineNumber,
        endColumn: position.column,
      })
      const match = /([A-Za-z_][A-Za-z0-9_]*)\(([^()]*)$/.exec(textUntil)
      if (!match) return null
      const fnName = match[1]
      const argsText = match[2] || ''
      const doc = QUANTLOOM_API_DOCS.find((item) => item.label === fnName && item.signature)
      if (!doc?.signature) return null
      const activeParameter = Math.min(
        argsText.split(',').length - 1,
        Math.max(0, doc.signature.parameters.length - 1),
      )
      return {
        value: {
          signatures: [
            {
              label: doc.signature.label,
              documentation: doc.documentation,
              parameters: doc.signature.parameters.map((p) => ({
                label: p.label,
                documentation: p.documentation,
              })),
            },
          ],
          activeSignature: 0,
          activeParameter,
        },
        dispose: () => {},
      }
    },
  })
}
