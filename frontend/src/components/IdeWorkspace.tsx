'use client'

import dynamic from 'next/dynamic'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Link from 'next/link'
import {
  Activity,
  BarChart3,
  Blocks,
  BookOpen,
  Bot,
  BrainCircuit,
  ChevronDown,
  ChevronUp,
  Clock,
  Code2,
  History,
  Layers,
  PanelRight,
  Sliders,
  Terminal as TerminalIcon,
} from 'lucide-react'
import {
  cancelPaperOrder,
  deleteProjectFile,
  deployPaperStrategy,
  fetchHealth,
  fetchMarketCandles,
  fetchProjectFiles,
  fetchMarketProviders,
  fetchPaperAccount,
  fetchPaperStrategies,
  fetchSystemTelemetry,
  fetchWorkspace,
  flattenAllPositions,
  getQuotesWebSocketUrl,
  getStrategyLogsWebSocketUrl,
  pausePaperStrategy,
  placeLiveOrder,
  resetKillSwitch,
  resetPaperAccount,
  resetRiskKillSwitch,
  resumePaperStrategy,
  runBacktest,
  saveProjectFile,
  startLiveStrategy,
  stopPaperStrategy,
  submitPaperOrder,
  switchPaperBrokerMode,
  triggerRiskKillSwitch,
  updateOnboardingChecklist,
} from '@/lib/api'
import type {
  BacktestRunResponse,
  CommissionModel,
  EnvironmentMode,
  ExecutionLogEntry,
  ExecutionMarker,
  LiveTick,
  MarketProviderName,
  MarketTimeframe,
  OHLCVBar,
  OrderBookSnapshot,
  PaperAccountSnapshot,
  PaperBrokerMode,
  PaperCurrency,
  PaperOrderCreateRequest,
  PaperPosition,
  PaperStrategyLogItem,
  PaperStrategyRun,
  LiveOrderCreateRequest,
  PositionItem,
  ProviderStatus,
  StepUpAction,
  SystemTelemetryResponse,
  ProjectFileRecord,
  EditorValidationMarker,
} from '@/lib/types'
import {
  evaluateFeedStaleness,
  useBatchedStreamState,
  useRafThrottledValue,
} from '@/hooks/useThrottledStream'
import { formatCurrency, formatTimestampTz, getAssetPrecision, validateOrderSpec } from '@/lib/formatters'
import { STRATEGY_TEMPLATES, type StrategyTemplateId } from './ide/templates'
import { AiStrategistPanel } from './ai-strategist/AiStrategistPanel'
import { LoomAgentDrawer } from './ai-strategist/LoomAgentDrawer'
import { useCommandPalette } from './CommandPaletteContext'
import { BacktestControls } from './ide/BacktestControls'
import { VisualBuilderDrawer } from './ide/VisualBuilderDrawer'
import { PanelErrorBoundary } from './PanelErrorBoundary'

const QuantLoomChart = dynamic(
  () => import('./chart/QuantLoomChart').then((mod) => mod.QuantLoomChart),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-full min-h-[260px] flex-col justify-between bg-[var(--bg-canvas)] p-4">
        <div className="h-6 w-48 animate-pulse rounded bg-[var(--bg-surface)]" />
        <div className="h-48 w-full animate-pulse rounded bg-[var(--bg-surface)]" />
      </div>
    ),
  },
)

const StrategyEditor = dynamic(
  () => import('./ide/StrategyEditor').then((mod) => mod.StrategyEditor),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-full min-h-[260px] flex-col gap-2 bg-[var(--bg-canvas)] p-4">
        <div className="h-6 w-64 animate-pulse rounded bg-[var(--bg-surface)]" />
        <div className="flex-1 animate-pulse rounded bg-[var(--bg-surface)]" />
      </div>
    ),
  },
)

const TearSheetView = dynamic(
  () => import('./ide/TearSheetView').then((mod) => mod.TearSheetView),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-full min-h-[260px] items-center justify-center bg-[var(--bg-canvas)] font-mono text-xs text-[var(--text-muted)]">
        Loading statistical tear sheet...
      </div>
    ),
  },
)
import {
  PaperFillHistoryTable,
  PaperOpenOrdersTable,
  PaperPositionsTable,
} from './paper/PaperLedgerTabs'
import { QuickTradeTicket } from './paper/QuickTradeTicket'
import { LiveOrderTicket } from './trading/LiveOrderTicket'
import { OrderBookDepthPanel } from './trading/OrderBookDepthPanel'
import { SnapshotModal } from './trading/SnapshotModal'
import { TimesAndTradesTape, type TapeTick } from './trading/TimesAndTradesTape'
import { StepUpConfirmModal } from './StepUpConfirmModal'
import { TelemetryStatusBar } from './TelemetryStatusBar'
import { useTheme } from './ThemeProvider'
import { TopNav } from './TopNav'
import { ALL_WATCHLIST_SYMBOLS, WatchlistSidebar } from './WatchlistSidebar'

function buildOfflineBars(symbol: string, timeframe: MarketTimeframe): OHLCVBar[] {
  const stepSeconds: Record<MarketTimeframe, number> = {
    '1m': 60,
    '5m': 300,
    '15m': 900,
    '1h': 3600,
    '1d': 86400,
  }
  const baseMap: Record<string, number> = {
    BTCUSDT: 96420,
    ETHUSDT: 3412.5,
    SOLUSDT: 224.8,
    NVDA: 142.85,
    AAPL: 234.12,
    SPY: 598.4,
    '^NSEI': 24618.5,
    'RELIANCE.NS': 1312.6,
    'TCS.NS': 4188.25,
    'EUR/USD': 1.0584,
    'GBP/USD': 1.2742,
    'USD/JPY': 150.28,
  }
  const base = baseMap[symbol] ?? 150
  const step = stepSeconds[timeframe]
  const now = Math.floor(Date.now() / (step * 1000)) * step
  let px = base * 0.96
  const bars: OHLCVBar[] = []
  for (let i = 0; i < 90; i += 1) {
    const open = px
    const close = Math.max(0.01, open * (1 + Math.sin(i * 0.25) * 0.005 + 0.0005))
    const high = Math.max(open, close) * 1.0035
    const low = Math.min(open, close) * 0.9965
    const decimals = base < 10 ? 4 : 2
    bars.push({
      timestamp: now - (89 - i) * step,
      open: Number(open.toFixed(decimals)),
      high: Number(high.toFixed(decimals)),
      low: Number(low.toFixed(decimals)),
      close: Number(close.toFixed(decimals)),
      volume: Number((1000 + Math.abs(Math.sin(i)) * 800).toFixed(2)),
    })
    px = close
  }
  return bars
}

type SplitViewMode = 'split' | 'chart' | 'code' | 'tearsheet' | 'ai'
type BottomDockTab = 'positions' | 'open_orders' | 'fills' | 'logs' | 'tracebacks' | 'console'

function readByokCredentials(brokerMode: PaperBrokerMode): { apiKey: string; apiSecret: string } {
  if (typeof window === 'undefined') return { apiKey: '', apiSecret: '' }
  try {
    const raw = window.localStorage.getItem('quantloom_byok_brokers_v1')
    if (!raw) return { apiKey: '', apiSecret: '' }
    const parsed = JSON.parse(raw) as Record<string, { apiKey?: string; apiSecret?: string }>
    if (brokerMode === 'binance_testnet') {
      const cfg = parsed.binance_testnet ?? parsed.binance
      return { apiKey: cfg?.apiKey ?? '', apiSecret: cfg?.apiSecret ?? '' }
    }
    if (brokerMode === 'alpaca_paper') {
      const cfg = parsed.alpaca
      return { apiKey: cfg?.apiKey ?? '', apiSecret: cfg?.apiSecret ?? '' }
    }
  } catch {
    // Ignore storage parse error
  }
  return { apiKey: '', apiSecret: '' }
}

export function IdeWorkspace({ projectId }: { projectId?: string } = {}) {
  const { theme } = useTheme()
  const { openPalette, registerWorkspaceHandlers } = useCommandPalette()
  const [environment, setEnvironment] = useState<EnvironmentMode>('backtest')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [tradePanelOpen, setTradePanelOpen] = useState(false)
  const [bottomOpen, setBottomOpen] = useState(false)
  const [splitMode, setSplitMode] = useState<SplitViewMode>('split')
  const [bottomTab, setBottomTab] = useState<BottomDockTab>('positions')
  const [chartInterval, setChartInterval] = useState<MarketTimeframe | '4h'>('1h')
  const [tickTape, setTickTape] = useState<TapeTick[]>([])
  const [bracketPreview, setBracketPreview] = useState<{ entry: string | null; takeProfit: string | null; stopLoss: string | null }>({ entry: null, takeProfit: null, stopLoss: null })

  const [screenerQuery, setScreenerQuery] = useState('')
  const [activeSymbol, setActiveSymbol] = useState('BTCUSDT')
  const [timeframe, setTimeframe] = useState<MarketTimeframe>('1h')
  const [provider, setProvider] = useState<MarketProviderName>('auto')
  const [bars, setBars] = useState<OHLCVBar[]>(() => buildOfflineBars('BTCUSDT', '1h'))
  const [chartLoading, setChartLoading] = useState(false)
  const [providerStatus, setProviderStatus] = useState<ProviderStatus | null>(null)
  const [providers, setProviders] = useState<ProviderStatus[]>([])
  const [markers, setMarkers] = useState<ExecutionMarker[]>([])

  const [ticks, setTicks] = useState<Record<string, LiveTick>>({})
  const [lastTickAtMap, setLastTickAtMap] = useState<Record<string, number>>({})
  const [staleClockMs, setStaleClockMs] = useState<number>(() => Date.now())
  const [flashMap, setFlashMap] = useState<Record<string, 'up' | 'down'>>({})
  const prevPricesRef = useRef<Record<string, number>>({})
  const flashTimersRef = useRef<Record<string, number>>({})

  const [jumpToLocation, setJumpToLocation] = useState<{
    line: number
    col?: number
    seq: number
  } | null>(null)
  const jumpSeqRef = useRef(0)

  const jumpToMonacoLine = useCallback((line: number, col = 1) => {
    jumpSeqRef.current += 1
    setSplitMode((curr) => (curr === 'chart' || curr === 'tearsheet' || curr === 'ai' ? 'split' : curr))
    setJumpToLocation({ line, col, seq: jumpSeqRef.current })
  }, [])

  const [orderBook, setOrderBook] = useState<OrderBookSnapshot | null>(null)
  const throttledTicks = useRafThrottledValue(ticks)
  const batchedTicks = useBatchedStreamState(ticks, 150)
  const batchedOrderBook = useBatchedStreamState(orderBook, 150)
  const batchedTickTape = useBatchedStreamState(tickTape, 150)
  const [positions, setPositions] = useState<PositionItem[]>([])
  const [logs, setLogs] = useState<ExecutionLogEntry[]>([])
  const [activeTemplateId, setActiveTemplateId] = useState<StrategyTemplateId>('ema_crossover')
  const [code, setCode] = useState(STRATEGY_TEMPLATES[0].code)
  const [projectFiles, setProjectFiles] = useState<ProjectFileRecord[]>([])
  const [activeProjectFile, setActiveProjectFile] = useState('strategy.py')
  const [dirtyProjectFiles, setDirtyProjectFiles] = useState<Set<string>>(() => new Set())
  const [projectFileNotice, setProjectFileNotice] = useState('')
  const [editorMarkers, setEditorMarkers] = useState<EditorValidationMarker[]>([])
  const [visualBuilderOpen, setVisualBuilderOpen] = useState(false)

  const handleEditorCode = useCallback((value: string) => {
    setCode(value)
    if (projectId) {
      setProjectFiles((files) => {
        const exists = files.some((file) => file.path === activeProjectFile)
        return exists
          ? files.map((file) => file.path === activeProjectFile ? { ...file, content: value } : file)
          : [...files, { path: activeProjectFile, content: value }]
      })
      setDirtyProjectFiles((dirty) => new Set(dirty).add(activeProjectFile))
    }
  }, [activeProjectFile, projectId])

  const saveActiveProjectFile = useCallback(async () => {
    if (!projectId || !activeProjectFile) return
    try {
      const saved = await saveProjectFile(projectId, { path: activeProjectFile, content: code })
      setProjectFiles((files) => files.some((file) => file.path === saved.path)
        ? files.map((file) => file.path === saved.path ? saved : file)
        : [...files, saved])
      setDirtyProjectFiles((dirty) => { const next = new Set(dirty); next.delete(saved.path); return next })
      setProjectFileNotice(`Saved ${saved.path}`)
    } catch (error) {
      setProjectFileNotice(error instanceof Error ? error.message : 'Project file save failed.')
    }
  }, [activeProjectFile, code, projectId])

  useEffect(() => {
    if (!projectId) return
    let mounted = true
    fetchProjectFiles(projectId).then((files) => {
      if (!mounted) return
      if (files.length) {
        const first = files.find((file) => file.path === 'strategy.py') ?? files[0]
        setProjectFiles(files)
        setActiveProjectFile(first.path)
        setCode(first.content)
      } else {
        const initial = { path: 'strategy.py', content: STRATEGY_TEMPLATES[0].code }
        setProjectFiles([initial])
        setActiveProjectFile(initial.path)
        setCode(initial.content)
      }
    }).catch((error: unknown) => {
      if (mounted) setProjectFileNotice(error instanceof Error ? error.message : 'Project files could not be loaded.')
    })
    return () => { mounted = false }
  }, [projectId])

  useEffect(() => {
    if (!projectId) return
    const saveShortcut = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault()
        void saveActiveProjectFile()
      }
    }
    window.addEventListener('keydown', saveShortcut)
    return () => window.removeEventListener('keydown', saveShortcut)
  }, [projectId, saveActiveProjectFile])

  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [initialCapital, setInitialCapital] = useState(100000)
  const [slippageBps, setSlippageBps] = useState(5)
  const [commissionModel, setCommissionModel] = useState<CommissionModel>('binance_spot')
  const [commissionPct, setCommissionPct] = useState(0.1)
  const [backtestResult, setBacktestResult] = useState<BacktestRunResponse | null>(null)
  const [backtestLoading, setBacktestLoading] = useState(false)
  const [backtestError, setBacktestError] = useState<string | null>(null)
  const [tearSheetSnapshotOpen, setTearSheetSnapshotOpen] = useState(false)
  const [loomAgentOpen, setLoomAgentOpen] = useState(false)

  const [paperAccount, setPaperAccount] = useState<PaperAccountSnapshot | null>(null)
  const [paperOrderBusy, setPaperOrderBusy] = useState(false)
  const [paperStrategyBusy, setPaperStrategyBusy] = useState(false)
  const [paperFeedback, setPaperFeedback] = useState<{ kind: 'ok' | 'err'; text: string } | null>(
    null
  )
  const [activeStrategyRun, setActiveStrategyRun] = useState<PaperStrategyRun | null>(null)

  const [engineOnline, setEngineOnline] = useState<boolean | null>(null)
  const [wsStatus, setWsStatus] = useState<'connecting' | 'connected' | 'reconnecting'>('connecting')
  const feedStaleInfo = useMemo(
    () =>
      evaluateFeedStaleness(
        activeSymbol,
        lastTickAtMap[activeSymbol] ?? null,
        wsStatus,
        staleClockMs,
      ),
    [activeSymbol, lastTickAtMap, wsStatus, staleClockMs],
  )
  const [killSwitchEngaged, setKillSwitchEngaged] = useState(false)
  const [killSwitchBusy, setKillSwitchBusy] = useState(false)
  const [liveBrokerId, setLiveBrokerId] = useState<'binance' | 'kotak_neo'>('binance')
  const [liveStepUp, setLiveStepUp] = useState<{
    action: StepUpAction
    title: string
    description: string
    confirmLabel: string
    order?: LiveOrderCreateRequest
  } | null>(null)
  const [wsLatencyMs, setWsLatencyMs] = useState<number | null>(null)
  const [telemetry, setTelemetry] = useState<SystemTelemetryResponse | null>(null)
  const [refreshingIp, setRefreshingIp] = useState(false)
  const [chartSplitPct, setChartSplitPct] = useState(50)
  const [dockHeightPx, setDockHeightPx] = useState(240)
  const splitContainerRef = useRef<HTMLDivElement | null>(null)
  const workspaceMainRef = useRef<HTMLDivElement | null>(null)

  const handleRefreshTelemetry = useCallback((forceRefreshIp = false) => {
    if (forceRefreshIp) setRefreshingIp(true)
    fetchSystemTelemetry(forceRefreshIp)
      .then((res) => setTelemetry(res))
      .catch(() => {
        // Offline / telemetry fallback
      })
      .finally(() => {
        if (forceRefreshIp) setRefreshingIp(false)
      })
  }, [])

  useEffect(() => {
    if (typeof window === 'undefined') return
    try {
      const saved = window.localStorage.getItem('quantloom_layout_v1')
      if (saved) {
        const parsed = JSON.parse(saved) as {
          chartSplitPct?: number
          dockHeightPx?: number
          sidebarOpen?: boolean
          tradePanelOpen?: boolean
          bottomOpen?: boolean
          splitMode?: SplitViewMode
        }
        if (
          typeof parsed.chartSplitPct === 'number' &&
          parsed.chartSplitPct >= 25 &&
          parsed.chartSplitPct <= 75
        ) {
          setChartSplitPct(parsed.chartSplitPct)
        }
        if (
          typeof parsed.dockHeightPx === 'number' &&
          parsed.dockHeightPx >= 150 &&
          parsed.dockHeightPx <= 460
        ) {
          setDockHeightPx(parsed.dockHeightPx)
        }
        if (typeof parsed.sidebarOpen === 'boolean') setSidebarOpen(parsed.sidebarOpen)
        if (typeof parsed.tradePanelOpen === 'boolean') setTradePanelOpen(parsed.tradePanelOpen)
        if (typeof parsed.bottomOpen === 'boolean') setBottomOpen(parsed.bottomOpen)
        if (
          parsed.splitMode === 'split' ||
          parsed.splitMode === 'chart' ||
          parsed.splitMode === 'code' ||
          parsed.splitMode === 'tearsheet' ||
          parsed.splitMode === 'ai'
        ) {
          setSplitMode(parsed.splitMode)
        }
      }
    } catch {
      // Ignore layout storage error
    }
  }, [])

  useEffect(() => {
    if (typeof window === 'undefined') return
    try {
      window.localStorage.setItem(
        'quantloom_layout_v1',
        JSON.stringify({
          chartSplitPct,
          dockHeightPx,
          sidebarOpen,
          tradePanelOpen,
          bottomOpen,
          splitMode,
        }),
      )
    } catch {
      // Ignore storage quota error
    }
  }, [chartSplitPct, dockHeightPx, sidebarOpen, tradePanelOpen, bottomOpen, splitMode])

  useEffect(() => {
    if (environment === 'backtest') return undefined
    const timer = window.setInterval(() => {
      setStaleClockMs(Date.now())
    }, 1000)
    return () => window.clearInterval(timer)
  }, [environment])

  useEffect(() => {
    if (typeof window === 'undefined') return
    const params = new URLSearchParams(window.location.search)
    const symParam = params.get('symbol')?.trim().toUpperCase()
    const envParam = params.get('env')?.trim().toLowerCase()
    const panelParam = params.get('panel')?.trim().toLowerCase()
    if (symParam) setActiveSymbol(symParam)
    if (envParam === 'backtest' || envParam === 'paper' || envParam === 'live') {
      setEnvironment(envParam)
    }
    if (panelParam === 'ai') setSplitMode('ai')
  }, [])

  const startVerticalResize = useCallback((event: React.MouseEvent) => {
    event.preventDefault()
    const onMove = (moveEvt: MouseEvent) => {
      const rect = splitContainerRef.current?.getBoundingClientRect()
      if (!rect || rect.width <= 0) return
      const nextPct = ((moveEvt.clientX - rect.left) / rect.width) * 100
      setChartSplitPct(Math.max(25, Math.min(75, Math.round(nextPct))))
    }
    const onUp = () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }, [])

  const startDockResize = useCallback((event: React.MouseEvent) => {
    event.preventDefault()
    const onMove = (moveEvt: MouseEvent) => {
      const rect = workspaceMainRef.current?.getBoundingClientRect()
      if (!rect || rect.height <= 0) return
      const nextHeight = rect.bottom - moveEvt.clientY
      setDockHeightPx(Math.max(150, Math.min(460, Math.round(nextHeight))))
    }
    const onUp = () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }, [])

  useEffect(() => {
    handleRefreshTelemetry(false)
    const timer = window.setInterval(() => {
      handleRefreshTelemetry(false)
    }, 30000)
    return () => window.clearInterval(timer)
  }, [handleRefreshTelemetry])

  useEffect(() => {
    let active = true
    fetchHealth()
      .then((res) => {
        if (active) setEngineOnline(res.status === 'ok')
      })
      .catch(() => {
        if (active) setEngineOnline(false)
      })
    fetchMarketProviders()
      .then((list) => {
        if (active) setProviders(list)
      })
      .catch(() => {
        // Offline fallback
      })
    return () => {
      active = false
    }
  }, [])

  // Fetch OHLCV bars from unified market data endpoint
  useEffect(() => {
    let active = true
    Promise.resolve().then(() => {
      if (active) setChartLoading(true)
    })

    fetchMarketCandles(activeSymbol, timeframe, provider)
      .then((res) => {
        if (!active) return
        setBars(res.bars.length > 0 ? res.bars : buildOfflineBars(activeSymbol, timeframe))
        setProviderStatus(res.provider_status)
        setMarkers([])
      })
      .catch(() => {
        if (!active) return
        setBars(buildOfflineBars(activeSymbol, timeframe))
      })
      .finally(() => {
        if (active) setChartLoading(false)
      })

    fetchWorkspace(environment, activeSymbol)
      .then((snapshot) => {
        if (!active) return
        setOrderBook(snapshot.order_book)
        setPositions(snapshot.positions)
        setLogs(snapshot.logs)
        setKillSwitchEngaged(snapshot.kill_switch_engaged)
      })
      .catch(() => {
        if (!active) return
        setLogs((prev) => [
          ...prev.slice(-10),
          {
            id: `local-${Date.now()}`,
            timestamp: new Date().toISOString(),
            level: 'INFO',
            environment,
            message: `Local chart active for ${activeSymbol} (${timeframe}).`,
          },
        ])
      })

    return () => {
      active = false
    }
  }, [activeSymbol, timeframe, provider, environment])

  const refreshPaperState = useCallback(async () => {
    try {
      const [acct, runs] = await Promise.all([fetchPaperAccount(), fetchPaperStrategies()])
      setPaperAccount(acct)
      if (runs.length > 0) {
        setActiveStrategyRun(runs[0])
      }
    } catch {
      // Backend offline
    }
  }, [])

  useEffect(() => {
    if (environment !== 'paper') return
    void refreshPaperState()
  }, [environment, refreshPaperState])

  useEffect(() => {
    if (environment !== 'paper') return
    const hasPending =
      (paperAccount?.open_orders.length ?? 0) > 0 || activeStrategyRun?.status === 'RUNNING'
    if (!hasPending) return

    const timer = window.setInterval(() => {
      void refreshPaperState()
    }, 3000)
    return () => window.clearInterval(timer)
  }, [environment, paperAccount?.open_orders.length, activeStrategyRun?.status, refreshPaperState])

  // Real-time strategy execution logs over WS /ws/logs/{run_id} with backoff reconnect
  useEffect(() => {
    const runId = activeStrategyRun?.run_id
    const status = activeStrategyRun?.status
    if (!runId || (status !== 'RUNNING' && status !== 'PAUSED')) return

    let closedByUser = false
    let socket: WebSocket | null = null
    let reconnectTimer: number | null = null
    let heartbeatTimer: number | null = null
    let backoffMs = 1000

    const clearTimers = () => {
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer)
        reconnectTimer = null
      }
      if (heartbeatTimer !== null) {
        window.clearInterval(heartbeatTimer)
        heartbeatTimer = null
      }
    }

    const teardown = () => {
      clearTimers()
      if (!socket) return
      socket.onopen = null
      socket.onmessage = null
      socket.onerror = null
      socket.onclose = null
      if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
        socket.close()
      }
      socket = null
    }

    const connectLogs = () => {
      if (closedByUser) return
      teardown()
      let ws: WebSocket
      try {
        ws = new WebSocket(getStrategyLogsWebSocketUrl(runId))
      } catch {
        const delay = backoffMs
        backoffMs = Math.min(backoffMs * 2, 10000)
        reconnectTimer = window.setTimeout(connectLogs, delay)
        return
      }
      socket = ws

      ws.onopen = () => {
        if (closedByUser || socket !== ws) return
        backoffMs = 1000
        heartbeatTimer = window.setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ action: 'ping' }))
          }
        }, 20000)
      }

      ws.onmessage = (event) => {
        if (closedByUser || socket !== ws) return
        try {
          const msg = JSON.parse(String(event.data)) as PaperStrategyLogItem
          setLogs((prev) => {
            if (prev.some((item) => item.id === msg.id)) return prev
            return [
              {
                id: msg.id,
                timestamp: msg.timestamp,
                level: msg.level,
                environment: 'paper',
                message: `[${runId}] ${msg.message}`,
              },
              ...prev.slice(0, 120),
            ]
          })
          if (msg.level === 'SIGNAL') {
            void refreshPaperState()
          }
        } catch {
          // Ignore malformed log frame
        }
      }

      ws.onclose = () => {
        if (closedByUser || socket !== ws) return
        clearTimers()
        const delay = backoffMs
        backoffMs = Math.min(backoffMs * 2, 10000)
        reconnectTimer = window.setTimeout(connectLogs, delay)
      }
    }

    connectLogs()
    return () => {
      closedByUser = true
      teardown()
    }
  }, [activeStrategyRun?.run_id, activeStrategyRun?.status, refreshPaperState])

  // Multiplexed WS /ws/quotes subscription with single-socket guard, heartbeat & auto-reconnect
  useEffect(() => {
    let closedByUser = false
    let activeSocket: WebSocket | null = null
    let reconnectTimer: number | null = null
    let heartbeatTimer: number | null = null
    let backoffMs = 1000
    const flashTimers = flashTimersRef.current

    const clearReconnectTimer = () => {
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer)
        reconnectTimer = null
      }
    }

    const clearHeartbeatTimer = () => {
      if (heartbeatTimer !== null) {
        window.clearInterval(heartbeatTimer)
        heartbeatTimer = null
      }
    }

    const scheduleReconnect = () => {
      if (closedByUser || reconnectTimer !== null) return
      setWsStatus('reconnecting')
      const delay = backoffMs
      backoffMs = Math.min(backoffMs * 2, 10000)
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null
        connect()
      }, delay)
    }

    const teardownSocket = () => {
      clearHeartbeatTimer()
      if (!activeSocket) return
      activeSocket.onopen = null
      activeSocket.onmessage = null
      activeSocket.onerror = null
      activeSocket.onclose = null
      if (
        activeSocket.readyState === WebSocket.OPEN
        || activeSocket.readyState === WebSocket.CONNECTING
      ) {
        activeSocket.close()
      }
      activeSocket = null
    }

    const connect = () => {
      if (closedByUser) return
      if (
        activeSocket
        && (activeSocket.readyState === WebSocket.OPEN
          || activeSocket.readyState === WebSocket.CONNECTING)
      ) {
        return
      }
      if (typeof navigator !== 'undefined' && navigator.onLine === false) {
        setWsStatus('reconnecting')
        scheduleReconnect()
        return
      }

      teardownSocket()
      let ws: WebSocket
      try {
        ws = new WebSocket(getQuotesWebSocketUrl(ALL_WATCHLIST_SYMBOLS))
      } catch {
        scheduleReconnect()
        return
      }
      activeSocket = ws

      ws.onopen = () => {
        if (closedByUser || activeSocket !== ws) return
        backoffMs = 1000
        clearReconnectTimer()
        clearHeartbeatTimer()
        setWsStatus('connected')
        setEngineOnline(true)
        ws.send(JSON.stringify({ action: 'ping', ts: Date.now() }))
        heartbeatTimer = window.setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ action: 'ping', ts: Date.now() }))
          }
        }, 20000)
      }

      ws.onmessage = (event) => {
        if (closedByUser || activeSocket !== ws) return
        try {
          const payload = JSON.parse(String(event.data)) as Partial<LiveTick> & {
            type?: string
            ts?: number
          }
          if (payload.type === 'pong' && typeof payload.ts === 'number') {
            setWsLatencyMs(Math.max(1, Date.now() - payload.ts))
            return
          }
          const tick = payload as LiveTick
          if (!tick?.symbol || typeof tick.price !== 'number') return

          const prev = prevPricesRef.current[tick.symbol]
          prevPricesRef.current[tick.symbol] = tick.price
          if (prev !== undefined && tick.price !== prev) {
            const direction: 'up' | 'down' = tick.price > prev ? 'up' : 'down'
            setTickTape((current) => [{ tick, direction }, ...current].slice(0, 80))
            setFlashMap((current) => ({ ...current, [tick.symbol]: direction }))
            if (flashTimers[tick.symbol]) {
              window.clearTimeout(flashTimers[tick.symbol])
            }
            flashTimers[tick.symbol] = window.setTimeout(() => {
              setFlashMap((current) => {
                const next = { ...current }
                delete next[tick.symbol]
                return next
              })
            }, 550)
          }

          setTicks((current) => ({ ...current, [tick.symbol]: tick }))
          setLastTickAtMap((current) => ({ ...current, [tick.symbol]: Date.now() }))
        } catch {
          // Ignore malformed frame
        }
      }

      ws.onerror = () => {
        if (closedByUser || activeSocket !== ws) return
        setWsStatus('reconnecting')
      }

      ws.onclose = () => {
        if (activeSocket === ws) {
          activeSocket = null
        }
        if (!closedByUser) {
          scheduleReconnect()
        }
      }
    }

    const handleOffline = () => {
      if (closedByUser) return
      setWsStatus('reconnecting')
      teardownSocket()
    }

    const handleOnline = () => {
      if (closedByUser) return
      backoffMs = 1000
      clearReconnectTimer()
      connect()
    }

    window.addEventListener('offline', handleOffline)
    window.addEventListener('online', handleOnline)
    connect()

    return () => {
      closedByUser = true
      clearReconnectTimer()
      window.removeEventListener('offline', handleOffline)
      window.removeEventListener('online', handleOnline)
      for (const timerId of Object.values(flashTimers)) {
        window.clearTimeout(timerId)
      }
      teardownSocket()
    }
  }, [])

  const handleKillSwitch = useCallback(async () => {
    setKillSwitchBusy(true)
    try {
      let halted = false
      let ts = new Date().toISOString()
      let msg = ''
      if (killSwitchEngaged) {
        const [envRes, riskRes] = await Promise.all([
          resetKillSwitch(environment),
          resetRiskKillSwitch(),
        ])
        halted = envRes.halted || riskRes.halted
        ts = riskRes.timestamp || envRes.timestamp
        msg = riskRes.message
      } else {
        const riskRes = await triggerRiskKillSwitch({
          reason: `Operator kill switch triggered from IDE (${environment.toUpperCase()})`,
          flatten_positions: false,
          confirm_flatten: false,
          environment,
        })
        halted = riskRes.halted
        ts = riskRes.timestamp
        msg = `${riskRes.message} (cancelled=${riskRes.cancelled_orders}, audit=#${riskRes.audit_log_id})`
      }
      setKillSwitchEngaged(halted)
      if (halted) setPositions([])
      if (environment === 'paper') {
        await refreshPaperState()
      }
      setLogs((prev) => [
        {
          id: `ks-${Date.now()}`,
          timestamp: ts,
          level: halted ? 'WARN' : 'INFO',
          environment,
          message: msg,
        },
        ...prev,
      ])
    } catch {
      const next = !killSwitchEngaged
      setKillSwitchEngaged(next)
      if (next) setPositions([])
      setLogs((prev) => [
        {
          id: `ks-local-${Date.now()}`,
          timestamp: new Date().toISOString(),
          level: next ? 'WARN' : 'INFO',
          environment,
          message: next
            ? `Kill switch engaged locally for ${environment.toUpperCase()}.`
            : `Execution re-armed for ${environment.toUpperCase()}.`,
        },
        ...prev,
      ])
    } finally {
      setKillSwitchBusy(false)
    }
  }, [environment, killSwitchEngaged, refreshPaperState])

  const handleEnvironmentSwitch = (nextEnv: EnvironmentMode) => {
    setEnvironment(nextEnv)
    if (nextEnv === 'paper' || nextEnv === 'live') {
      setBottomTab('positions')
      setTradePanelOpen(true)
      setBottomOpen(true)
    } else if (nextEnv === 'backtest') {
      setBottomTab('positions')
      setTradePanelOpen(false)
      setBottomOpen(false)
    }
  }

  const handlePaperSubmitOrder = useCallback(
    async (payload: PaperOrderCreateRequest) => {
      setPaperOrderBusy(true)
      setPaperFeedback(null)
      try {
        const mode = payload.broker_mode ?? paperAccount?.broker_mode ?? 'quantloom_local'
        const creds = readByokCredentials(mode)
        const created = await submitPaperOrder({
          ...payload,
          broker_mode: mode,
          api_key: creds.apiKey,
          api_secret: creds.apiSecret,
        })
        setPaperFeedback({
          kind: 'ok',
          text: `${created.side} ${created.qty} ${created.symbol} [${created.status}] ${created.reason ?? ''}`,
        })
        await refreshPaperState()
      } catch (err) {
        setPaperFeedback({
          kind: 'err',
          text: err instanceof Error ? err.message : 'Failed to submit paper order.',
        })
      } finally {
        setPaperOrderBusy(false)
      }
    },
    [paperAccount?.broker_mode, refreshPaperState]
  )

  const handlePaperCancelOrder = useCallback(
    async (orderId: string) => {
      setPaperFeedback(null)
      try {
        const mode = paperAccount?.broker_mode ?? 'quantloom_local'
        const creds = readByokCredentials(mode)
        await cancelPaperOrder(orderId, creds.apiKey, creds.apiSecret)
        setPaperFeedback({ kind: 'ok', text: `Cancelled order ${orderId.slice(0, 8)}.` })
        await refreshPaperState()
      } catch (err) {
        setPaperFeedback({
          kind: 'err',
          text: err instanceof Error ? err.message : 'Cancel failed.',
        })
      }
    },
    [paperAccount?.broker_mode, refreshPaperState]
  )

  const handlePaperClosePosition = useCallback(
    async (pos: PaperPosition) => {
      await handlePaperSubmitOrder({
        symbol: pos.symbol,
        side: pos.side === 'LONG' ? 'SELL' : 'BUY',
        order_type: 'MARKET',
        qty: pos.qty,
        broker_mode: paperAccount?.broker_mode ?? 'quantloom_local',
      })
    },
    [handlePaperSubmitOrder, paperAccount?.broker_mode]
  )

  const handleSwitchBrokerMode = useCallback(
    async (mode: PaperBrokerMode, currency?: PaperCurrency) => {
      setPaperFeedback(null)
      try {
        const updated = await switchPaperBrokerMode(mode, currency)
        setPaperAccount(updated)
      } catch (err) {
        setPaperFeedback({
          kind: 'err',
          text: err instanceof Error ? err.message : 'Failed to switch broker venue.',
        })
      }
    },
    []
  )

  const handleResetPaperAccount = useCallback(
    async (currency: PaperCurrency, brokerMode: PaperBrokerMode) => {
      setPaperFeedback(null)
      try {
        const updated = await resetPaperAccount({
          initial_cash: currency === 'INR' ? 1000000 : 100000,
          currency,
          broker_mode: brokerMode,
          slippage_bps: 5,
        })
        setPaperAccount(updated)
        setPaperFeedback({
          kind: 'ok',
          text: `Paper account reset (${currency} ${updated.initial_cash.toLocaleString()}).`,
        })
      } catch (err) {
        setPaperFeedback({
          kind: 'err',
          text: err instanceof Error ? err.message : 'Account reset failed.',
        })
      }
    },
    []
  )

  const deployPaperWithCode = useCallback(
    async (strategySource: string) => {
      setPaperStrategyBusy(true)
      setPaperFeedback(null)
      try {
        const mode = paperAccount?.broker_mode ?? 'quantloom_local'
        const creds = readByokCredentials(mode)
        const run = await deployPaperStrategy({
          symbol: activeSymbol,
          timeframe,
          broker_mode: mode,
          code: strategySource,
          api_key: creds.apiKey,
          api_secret: creds.apiSecret,
        })
        setActiveStrategyRun(run)
        setEnvironment('paper')
        setBottomTab('logs')
        setPaperFeedback({
          kind: 'ok',
          text: `Deployed ${run.run_id} on ${run.symbol} (${run.timeframe}).`,
        })
      } catch (err) {
        setPaperFeedback({
          kind: 'err',
          text: err instanceof Error ? err.message : 'Strategy deployment failed.',
        })
      } finally {
        setPaperStrategyBusy(false)
      }
    },
    [activeSymbol, paperAccount?.broker_mode, timeframe],
  )

  const handleDeployPaperStrategy = useCallback(async () => {
    await deployPaperWithCode(code)
  }, [code, deployPaperWithCode])

  const handlePauseStrategy = useCallback(async (runId: string) => {
    try {
      const updated = await pausePaperStrategy(runId)
      setActiveStrategyRun(updated)
    } catch (err) {
      setPaperFeedback({
        kind: 'err',
        text: err instanceof Error ? err.message : 'Failed to pause strategy.',
      })
    }
  }, [])

  const handleResumeStrategy = useCallback(async (runId: string) => {
    try {
      const updated = await resumePaperStrategy(runId)
      setActiveStrategyRun(updated)
    } catch (err) {
      setPaperFeedback({
        kind: 'err',
        text: err instanceof Error ? err.message : 'Failed to resume strategy.',
      })
    }
  }, [])

  const handleStopStrategy = useCallback(async (runId: string) => {
    try {
      const updated = await stopPaperStrategy(runId)
      setActiveStrategyRun(updated)
    } catch (err) {
      setPaperFeedback({
        kind: 'err',
        text: err instanceof Error ? err.message : 'Failed to stop strategy.',
      })
    }
  }, [])

  const handleSelectTemplate = (templateId: StrategyTemplateId) => {
    const selected = STRATEGY_TEMPLATES.find((tpl) => tpl.id === templateId)
    if (!selected) return
    setActiveTemplateId(selected.id)
    handleEditorCode(selected.code)
  }

  const runBacktestWithCode = useCallback(
    async (strategySource: string) => {
      if (killSwitchEngaged) {
        const msg = `Execution blocked: Emergency Kill Switch engaged (${environment.toUpperCase()}).`
        setBacktestError(msg)
        setBottomTab('positions')
        setLogs((prev) => [
          {
            id: `bt-blocked-${Date.now()}`,
            timestamp: new Date().toISOString(),
            level: 'WARN',
            environment,
            message: msg,
          },
          ...prev,
        ])
        return
      }

      setBacktestLoading(true)
      setBacktestError(null)
      setBottomTab('positions')

      try {
        const result = await runBacktest({
          symbol: activeSymbol,
          timeframe,
          provider,
          start_date: startDate || null,
          end_date: endDate || null,
          initial_capital: initialCapital,
          slippage_bps: slippageBps,
          commission_model: commissionModel,
          commission_pct: commissionPct,
          limit: 250,
          code: strategySource,
          ...(projectId ? { project_id: projectId } : {}),
        })

        setBacktestResult(result)
        if (projectId) void updateOnboardingChecklist({ run_backtest: true }).catch(() => undefined)
        if (result.bars.length > 0) {
          setBars(result.bars)
        }
        setMarkers(
          result.fills.map((fill) => ({
            time: fill.timestamp,
            side: fill.side === 'BUY' ? 'buy' : 'sell',
            text: `${fill.side} ${fill.qty.toFixed(2)}`,
          })),
        )

        const nowIso = new Date().toISOString()
        const strategyLogEntries: ExecutionLogEntry[] = result.logs
          .slice(-12)
          .reverse()
          .map((line, idx) => ({
            id: `bt-strat-${Date.now()}-${idx}`,
            timestamp: nowIso,
            level: 'INFO',
            environment,
            message: line,
          }))

        setLogs((prev) => [
          {
            id: `bt-summary-${Date.now()}`,
            timestamp: nowIso,
            level: 'SIGNAL',
            environment,
            message: `Backtest ${result.symbol} (${result.timeframe}): Return ${result.metrics.total_return_pct >= 0 ? '+' : ''}${result.metrics.total_return_pct.toFixed(2)}%, Sharpe ${result.metrics.sharpe_ratio.toFixed(2)}, MaxDD -${result.metrics.max_drawdown_pct.toFixed(2)}%, Fills ${result.metrics.total_fills}`,
          },
          ...strategyLogEntries,
          ...prev,
        ])
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Backtest execution failed.'
        setBacktestError(msg)
        setBottomTab('logs')
        setBottomOpen(true)
        setLogs((prev) => [
          {
            id: `bt-err-${Date.now()}`,
            timestamp: new Date().toISOString(),
            level: 'WARN',
            environment,
            message: `Backtest rejected: ${msg}`,
          },
          ...prev,
        ])
      } finally {
        setBacktestLoading(false)
      }
    },
    [
      activeSymbol,
      commissionModel,
      commissionPct,
      endDate,
      environment,
      initialCapital,
      killSwitchEngaged,
      provider,
      slippageBps,
      startDate,
      timeframe,
      projectId,
    ],
  )

  const handleRunBacktest = useCallback(() => {
    void runBacktestWithCode(code)
  }, [code, runBacktestWithCode])

  const envSwitchRef = useRef(handleEnvironmentSwitch)
  envSwitchRef.current = handleEnvironmentSwitch
  const runBacktestRef = useRef(handleRunBacktest)
  runBacktestRef.current = handleRunBacktest
  const killSwitchRef = useRef(handleKillSwitch)
  killSwitchRef.current = handleKillSwitch

  useEffect(() => {
    registerWorkspaceHandlers({
      onSelectSymbol: (sym) => setActiveSymbol(sym),
      onSwitchEnvironment: (env) => envSwitchRef.current(env),
      onRunBacktest: () => runBacktestRef.current(),
      onOpenAiStrategist: () => setSplitMode('ai'),
      onToggleKillSwitch: () => void killSwitchRef.current(),
      killSwitchEngaged,
    })
    return () => registerWorkspaceHandlers(null)
  }, [killSwitchEngaged, registerWorkspaceHandlers])

  const handleBracketPreview = useCallback((entry: string | null, takeProfit: string | null, stopLoss: string | null) => {
    setBracketPreview({ entry, takeProfit, stopLoss })
  }, [])

  const handleLiveStepUpAuthorized = useCallback(
    async (stepUpToken: string) => {
      if (!liveStepUp) return
      const nowIso = new Date().toISOString()
      if (liveStepUp.action === 'live_strategy_start') {
        const started = await startLiveStrategy(
          { broker_id: liveBrokerId, symbol: activeSymbol, timeframe, code },
          stepUpToken,
        )
        setLogs((prev) => [
          {
            id: `live-strat-${Date.now()}`,
            timestamp: nowIso,
            level: 'SIGNAL',
            environment: 'live',
            message: `Live strategy ${started.run_id} armed on ${started.broker_id.toUpperCase()} (${started.symbol} ${started.timeframe}).`,
          },
          ...prev,
        ])
      } else if (liveStepUp.action === 'live_order') {
        const refPx = ticks[activeSymbol]?.price ?? bars[bars.length - 1]?.close ?? 100
        const res = await placeLiveOrder(
          liveBrokerId,
          liveStepUp.order ?? {
            symbol: activeSymbol,
            side: 'BUY',
            order_type: 'LIMIT',
            qty: 0.01,
            price: Number((refPx * 0.99).toFixed(2)),
            reference_price: refPx,
          },
          stepUpToken,
        )
        setLogs((prev) => [
          {
            id: `live-ord-${Date.now()}`,
            timestamp: nowIso,
            level: 'SIGNAL',
            environment: 'live',
            message: `Live order ${res.order_id} (${res.side} ${res.qty} ${res.symbol}) [${res.status}].`,
          },
          ...prev,
        ])
      } else if (liveStepUp.action === 'flatten_all') {
        const res = await flattenAllPositions('Operator Flatten All via Step-Up Modal', stepUpToken)
        setKillSwitchEngaged(res.halted)
        setPositions([])
        setLogs((prev) => [
          {
            id: `live-flatten-${Date.now()}`,
            timestamp: res.timestamp || nowIso,
            level: 'WARN',
            environment: 'live',
            message: `${res.message} (cancelled=${res.cancelled_orders}, flattened=${res.flattened_positions}, audit=#${res.audit_log_id})`,
          },
          ...prev,
        ])
      }
    },
    [activeSymbol, bars, code, liveBrokerId, liveStepUp, ticks, timeframe],
  )

  return (
    <div className="grid h-full min-h-0 w-full grid-cols-[minmax(0,1fr)] grid-rows-[48px_minmax(0,1fr)_28px] overflow-hidden bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <TopNav
        accountBalance={
          paperAccount
            ? new Intl.NumberFormat(paperAccount.currency === 'INR' ? 'en-IN' : 'en-US', {
                style: 'currency',
                currency: paperAccount.currency,
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              }).format(paperAccount.equity)
            : undefined
        }
        activeWorkspaceSection={
          environment === 'live' ? 'live' : splitMode === 'chart' ? 'data' : splitMode === 'tearsheet' ? 'backtests' : splitMode === 'ai' ? 'pipeline' : splitMode === 'code' ? 'projects' : 'lab'
        }
        onWorkspaceSectionChange={(section) => {
          if (section === 'lab') setSplitMode('split')
          else if (section === 'projects') setSplitMode('code')
          else if (section === 'backtests') { setBottomTab('positions'); setSplitMode('tearsheet') }
          else if (section === 'pipeline') setSplitMode('ai')
          else if (section === 'live') handleEnvironmentSwitch('live')
          else setSplitMode('chart')
        }}
        environment={environment}
        onEnvironmentChange={handleEnvironmentSwitch}
        killSwitchEngaged={killSwitchEngaged}
        onKillSwitchToggle={handleKillSwitch}
        killSwitchBusy={killSwitchBusy}
        engineOnline={engineOnline}
        wsStatus={wsStatus}
        onOpenCommandPalette={openPalette}
      />

      <div className="flex min-h-0 min-w-0 flex-col overflow-hidden">
      {environment !== 'backtest' && feedStaleInfo.isStale && (
          <div
            role="alert"
            data-testid="stale-feed-banner"
            className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_12%,transparent)] px-4 py-1.5 font-mono text-[11px] text-[var(--accent-amber)]"
          >
            <span>
              FEED STALE · {activeSymbol}:{' '}
              {feedStaleInfo.reason ?? 'Quotes delayed.'}{' '}
              {lastTickAtMap[activeSymbol]
                ? `(Last tick ${formatTimestampTz(lastTickAtMap[activeSymbol], getAssetPrecision(activeSymbol).exchangeTz)})`
                : ''}
            </span>
            {environment === 'live' && (
              <span className="font-semibold text-[var(--accent-crimson)]">
                MANUAL LIVE ORDERS LOCKED
              </span>
            )}
          </div>
        )}

      <div className="flex min-h-0 min-w-0 flex-1 overflow-hidden">
        <div
          className={`z-30 flex min-h-0 shrink-0 flex-col overflow-hidden transition-[width] duration-150 ${
            sidebarOpen
              ? 'w-[220px] xl:w-64 max-lg:fixed max-lg:inset-y-12 max-lg:left-0 max-lg:z-40'
              : 'w-14'
          }`}
        >
        <WatchlistSidebar
          open={sidebarOpen}
          onToggleOpen={() => setSidebarOpen((prev) => !prev)}
          query={screenerQuery}
          onQueryChange={setScreenerQuery}
          activeSymbol={activeSymbol}
          onSelectSymbol={setActiveSymbol}
          ticks={batchedTicks}
          flashMap={flashMap}
          providers={providers}
          provider={provider}
          onProviderChange={setProvider}
        />
        {sidebarOpen && (
          <div className="min-h-0 flex-1 border-r border-[var(--border-subtle)]">
            <TimesAndTradesTape
              items={batchedTickTape.filter((item) => item.tick.symbol === activeSymbol)}
              stale={environment !== 'backtest' && feedStaleInfo.isStale}
            />
          </div>
        )}
        </div>

        <div ref={workspaceMainRef} className="flex min-h-0 min-w-0 max-w-full flex-1 flex-col overflow-hidden">
          {/* Split Pane Workbench Sub-Header */}
          <div className="flex h-10 min-w-0 shrink-0 items-center justify-between gap-2 overflow-hidden border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3">
            <div className="flex min-w-0 flex-1 items-center gap-0.5 overflow-x-auto whitespace-nowrap text-xs">
              {(
                [
                  { id: 'split', label: 'Split Pane', icon: Layers },
                  { id: 'chart', label: 'Chart', icon: Activity },
                  { id: 'code', label: 'Monaco IDE', icon: Code2 },
                  { id: 'tearsheet', label: 'Tear Sheet', icon: BarChart3 },
                  { id: 'ai', label: 'AI Strategist', icon: BrainCircuit },
                ] as const
              ).map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setSplitMode(id)}
                  className={`relative inline-flex h-10 items-center gap-1.5 px-2.5 text-xs font-medium transition ${
                    splitMode === id
                      ? 'text-[var(--text-primary)] after:absolute after:inset-x-2 after:bottom-0 after:h-[2px] after:bg-[var(--accent-blue)]'
                      : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span>{label}</span>
                </button>
              ))}
            </div>

            <div className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
              <button
                type="button"
                onClick={() => setVisualBuilderOpen((prev) => !prev)}
                aria-label="Visual Builder"
                title="Visual Builder"
                className={`inline-flex h-7 items-center gap-1 rounded border px-2 text-[11px] font-medium transition ${
                  visualBuilderOpen
                    ? 'border-[var(--accent-blue)] bg-[var(--accent-blue)] text-[var(--text-on-accent)]'
                    : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-primary)] hover:border-[var(--accent-blue)]'
                }`}
              >
                <Blocks className="h-3 w-3 shrink-0" />
                <span className="hidden xl:inline">Visual Builder</span>
                <span className="xl:hidden">Visual</span>
              </button>
              <button
                type="button"
                onClick={() => setLoomAgentOpen((prev) => !prev)}
                aria-label="LoomAgent"
                title="LoomAgent"
                className={`inline-flex h-7 items-center gap-1 rounded border px-2 text-[11px] font-medium transition ${
                  loomAgentOpen
                    ? 'border-[var(--accent-blue)] bg-[var(--accent-blue)] text-[var(--text-on-accent)]'
                    : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-primary)] hover:border-[var(--accent-blue)]'
                }`}
              >
                <Bot className="h-3 w-3 shrink-0" />
                <span>LoomAgent</span>
              </button>
              <button
                type="button"
                onClick={() => setTradePanelOpen((prev) => !prev)}
                aria-expanded={tradePanelOpen}
                aria-label="Order Ticket"
                title="Toggle Order Book & Execution Ticket"
                className={`inline-flex h-7 items-center gap-1 rounded border px-2 text-[11px] font-medium transition ${
                  tradePanelOpen
                    ? 'border-[var(--accent-blue)] bg-[var(--bg-elevated)] text-[var(--text-primary)]'
                    : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)] hover:border-[var(--accent-blue)] hover:text-[var(--text-primary)]'
                }`}
              >
                <PanelRight className="h-3 w-3 shrink-0" />
                <span className="hidden xl:inline">Order Ticket</span>
                <span className="xl:hidden">Ticket</span>
              </button>
              {projectId && (
                <>
                  <Link
                    href={`/research/${projectId}`}
                    className="inline-flex h-7 items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 text-[11px] font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-emerald)] hover:text-[var(--accent-emerald)]"
                  >
                    <BookOpen className="h-3 w-3" />
                    <span className="hidden xl:inline">Notebook</span>
                  </Link>
                  <Link
                    href={`/projects/${projectId}/optimize`}
                    className="inline-flex h-7 items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 text-[11px] font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-blue)] hover:text-[var(--accent-blue)]"
                  >
                    <Sliders className="h-3 w-3" />
                    <span className="hidden xl:inline">Optimize</span>
                  </Link>
                </>
              )}
              {killSwitchEngaged && (
                <span className="rounded border border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_15%,transparent)] px-2 py-1 font-mono text-[11px] font-semibold text-[var(--accent-amber)]">
                  HALTED
                </span>
              )}
              {backtestResult && (
                <span className="hidden font-mono text-[11px] tabular-nums text-[var(--text-muted)] xl:inline">
                  Sharpe{' '}
                  <strong className="text-[var(--accent-cyan)]">
                    {backtestResult.metrics.sharpe_ratio.toFixed(2)}
                  </strong>{' '}
                  &bull; Return{' '}
                  <strong
                    className={
                      backtestResult.metrics.total_return_pct >= 0
                        ? 'text-[var(--accent-cyan)]'
                        : 'text-[var(--accent-amber)]'
                    }
                  >
                    {backtestResult.metrics.total_return_pct >= 0 ? '+' : ''}
                    {backtestResult.metrics.total_return_pct.toFixed(2)}%
                  </strong>
                </span>
              )}
            </div>
          </div>

          <BacktestControls
            symbol={activeSymbol}
            symbols={ALL_WATCHLIST_SYMBOLS}
            timeframe={timeframe}
            startDate={startDate}
            endDate={endDate}
            initialCapital={initialCapital}
            slippageBps={slippageBps}
            commissionModel={commissionModel}
            commissionPct={commissionPct}
            running={backtestLoading}
            disabled={killSwitchEngaged}
            onSymbolChange={setActiveSymbol}
            onTimeframeChange={setTimeframe}
            onStartDateChange={setStartDate}
            onEndDateChange={setEndDate}
            onInitialCapitalChange={setInitialCapital}
            onSlippageBpsChange={setSlippageBps}
            onCommissionModelChange={setCommissionModel}
            onCommissionPctChange={setCommissionPct}
            onRunBacktest={handleRunBacktest}
          />

          {environment === 'live' && (
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[color-mix(in_srgb,var(--accent-amber)_35%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] px-3 py-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-[color-mix(in_srgb,var(--accent-amber)_20%,transparent)] px-2 py-0.5 font-mono text-[11px] font-semibold text-[var(--accent-amber)]">
                  LIVE STEP-UP GUARD
                </span>
                <select
                  aria-label="Live broker adapter"
                  value={liveBrokerId}
                  onChange={(e) => setLiveBrokerId(e.target.value as 'binance' | 'kotak_neo')}
                  className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1 font-mono text-[11px] text-[var(--ql-text)]"
                >
                  <option value="binance">Binance Live/Testnet</option>
                  <option value="kotak_neo">Kotak Neo (SEBI Static IP)</option>
                </select>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={killSwitchEngaged}
                  onClick={() =>
                    setLiveStepUp({
                      action: 'live_strategy_start',
                      title: `Start Live Strategy (${liveBrokerId.toUpperCase()})`,
                      description: `Arm AST-validated strategy from Monaco IDE on ${activeSymbol} (${timeframe}) via ${liveBrokerId}.`,
                      confirmLabel: 'Arm Live Strategy',
                    })
                  }
                  className="rounded border border-[color-mix(in_srgb,var(--accent-blue)_60%,transparent)] bg-[color-mix(in_srgb,var(--accent-blue)_15%,transparent)] px-2.5 py-1 font-medium text-[var(--ql-text)] hover:bg-[color-mix(in_srgb,var(--accent-blue)_25%,transparent)] disabled:opacity-50"
                >
                  Start Live Strategy
                </button>
                <button
                  type="button"
                  disabled={killSwitchEngaged}
                  onClick={() =>
                    setLiveStepUp({
                      action: 'live_order',
                      title: `Submit Guarded Live Order (${activeSymbol})`,
                      description: `Send RiskManager-checked limit order (0.01 ${activeSymbol}) to ${liveBrokerId} using single-use step-up confirmation.`,
                      confirmLabel: 'Place Live Order',
                    })
                  }
                  className="rounded border border-[color-mix(in_srgb,var(--accent-cyan)_60%,transparent)] bg-[color-mix(in_srgb,var(--accent-cyan)_15%,transparent)] px-2.5 py-1 font-medium text-[var(--accent-cyan)] hover:bg-[color-mix(in_srgb,var(--accent-cyan)_25%,transparent)] disabled:opacity-50"
                >
                  Place Live Order
                </button>
                <button
                  type="button"
                  onClick={() =>
                    setLiveStepUp({
                      action: 'flatten_all',
                      title: 'Flatten All Live Positions & Halt',
                      description:
                        'Cancels all working paper/broker orders, submits market closing orders for all open broker positions, and engages the Emergency Kill Switch.',
                      confirmLabel: 'Flatten All & Halt',
                    })
                  }
                  className="rounded border border-[var(--accent-amber)] bg-[var(--accent-amber)] px-2.5 py-1 font-semibold text-[var(--bg-canvas)] hover:brightness-110"
                >
                  Flatten All Positions
                </button>
              </div>
            </div>
          )}

          {/* Center Chart + Monaco Editor / Full Tear Sheet + Optional Quick-Trade Ticket */}
          <div className="flex min-h-0 min-w-0 flex-1 overflow-hidden">
            <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
              {splitMode === 'ai' ? (
                <div className="min-h-0 flex-1 overflow-hidden">
                  <PanelErrorBoundary panelName="AI Strategist">
                    <AiStrategistPanel
                      symbol={activeSymbol}
                      timeframe={timeframe}
                      provider={provider}
                      initialCapital={initialCapital}
                      slippageBps={slippageBps}
                      commissionModel={commissionModel}
                      commissionPct={commissionPct}
                      killSwitchEngaged={killSwitchEngaged}
                      onLoadIntoIde={(generatedCode) => {
                        setCode(generatedCode)
                        setSplitMode('split')
                      }}
                      onRunFullBacktest={(generatedCode) => {
                        setCode(generatedCode)
                        setSplitMode('tearsheet')
                        void runBacktestWithCode(generatedCode)
                      }}
                      onDeployPaper={(generatedCode) => {
                        setCode(generatedCode)
                        void deployPaperWithCode(generatedCode)
                      }}
                    />
                  </PanelErrorBoundary>
                </div>
              ) : splitMode === 'tearsheet' ? (
                <div className="min-h-0 flex-1 overflow-y-auto p-3">
                  <PanelErrorBoundary panelName="Quant Tear Sheet">
                    <TearSheetView
                      result={backtestResult}
                      loading={backtestLoading}
                      error={backtestError}
                      onShareSnapshot={() => setTearSheetSnapshotOpen(true)}
                    />
                  </PanelErrorBoundary>
                </div>
              ) : (
                <div
                  ref={splitContainerRef}
                  className="flex min-h-0 flex-1 flex-col divide-y divide-[var(--ql-border)] lg:flex-row lg:divide-y-0"
                >
                  {splitMode !== 'code' && (
                    <section
                      style={
                        splitMode === 'split'
                          ? { flexBasis: `${chartSplitPct}%`, flexGrow: 0, flexShrink: 0 }
                          : { flex: 1 }
                      }
                      className="min-h-[260px] min-w-0 flex-1 lg:flex-none"
                    >
                      <PanelErrorBoundary panelName="Market Chart">
                        <QuantLoomChart
                          symbol={activeSymbol}
                          bars={bars}
                          timeframe={timeframe}
                          onTimeframeChange={setTimeframe}
                          provider={provider}
                          onProviderChange={setProvider}
                          providerStatus={providerStatus}
                          latestTick={throttledTicks[activeSymbol] ?? null}
                          markers={markers}
                          loading={chartLoading}
                          chartTimeframe={chartInterval}
                          onChartTimeframeChange={(next) => { setChartInterval(next); setTimeframe(next === '4h' ? '1h' : next) }}
                          replayEquityCurve={backtestResult?.equity_curve ?? []}
                          replayInitialCapital={initialCapital}
                          priceLines={[
                            ...(bracketPreview.entry ? [{ id: 'entry', label: 'ENTRY', price: Number(bracketPreview.entry), colorToken: '--accent-blue' }] : []),
                            ...(bracketPreview.takeProfit ? [{ id: 'tp', label: 'TAKE PROFIT', price: Number(bracketPreview.takeProfit), colorToken: '--accent-emerald' }] : []),
                            ...(bracketPreview.stopLoss ? [{ id: 'sl', label: 'STOP LOSS', price: Number(bracketPreview.stopLoss), colorToken: '--accent-crimson' }] : []),
                          ]}
                        />
                      </PanelErrorBoundary>
                    </section>
                  )}

                  {splitMode === 'split' && (
                    <div
                      role="separator"
                      aria-orientation="vertical"
                      aria-label="Resize chart and editor panes"
                      onMouseDown={startVerticalResize}
                      title="Drag to resize Chart & Monaco Editor"
                      className="z-20 hidden w-1.5 shrink-0 cursor-col-resize items-center justify-center bg-[var(--ql-border)]/70 transition hover:bg-[var(--accent-brand)] lg:flex"
                    >
                      <span className="h-8 w-0.5 rounded-full bg-[var(--ql-muted)]/60" />
                    </div>
                  )}

                  {splitMode !== 'chart' && (
                    <section data-editor-theme={theme} className="flex min-h-[260px] min-w-0 flex-1 flex-col overflow-hidden bg-[var(--ql-bg)]">
                      <PanelErrorBoundary panelName="Monaco Strategy IDE">
                        <StrategyEditor
                          code={code}
                          theme={theme}
                          activeTemplateId={activeTemplateId}
                          onChangeCode={handleEditorCode}
                          onSelectTemplate={handleSelectTemplate}
                          projectId={projectId}
                          projectFiles={projectFiles.map((file) => file.path)}
                          projectFileRecords={projectFiles}
                          activeProjectFile={activeProjectFile}
                          dirtyProjectFiles={dirtyProjectFiles}
                          projectFileNotice={projectFileNotice}
                          onMarkersChange={setEditorMarkers}
                          jumpToLocation={jumpToLocation}
                          onSelectProjectFile={(path) => {
                            if (dirtyProjectFiles.has(activeProjectFile) && !window.confirm('Discard unsaved edits to the current file?')) return
                            const selected = projectFiles.find((file) => file.path === path)
                            if (selected) { setActiveProjectFile(path); setCode(selected.content); setProjectFileNotice('') }
                          }}
                          onSaveProjectFile={() => void saveActiveProjectFile()}
                          onCreateProjectFile={async () => {
                            const path = window.prompt('New project file path', 'strategies/new_strategy.py')
                            if (!path || !projectId) return
                            try {
                              const file = await saveProjectFile(projectId, { path, content: '', commit_note: 'Create file' })
                              setProjectFiles((files) => [...files.filter((item) => item.path !== file.path), file])
                              setActiveProjectFile(file.path); setCode(''); setProjectFileNotice(`Created ${file.path}`)
                            } catch (error) { setProjectFileNotice(error instanceof Error ? error.message : 'Could not create file.') }
                          }}
                          onRenameProjectFile={async (oldPath) => {
                            if (!projectId) return
                            const nextPath = window.prompt('Rename project file to:', oldPath)
                            if (!nextPath || nextPath === oldPath) return
                            const existing = projectFiles.find((item) => item.path === oldPath)
                            if (!existing) return
                            try {
                              const saved = await saveProjectFile(projectId, {
                                path: oldPath,
                                new_path: nextPath,
                                content: oldPath === activeProjectFile ? code : existing.content,
                                commit_note: `Rename ${oldPath} -> ${nextPath}`,
                              })
                              setProjectFiles((files) =>
                                files.map((item) => (item.path === oldPath ? saved : item)),
                              )
                              setDirtyProjectFiles((dirty) => {
                                const next = new Set(dirty)
                                if (next.delete(oldPath)) next.add(saved.path)
                                return next
                              })
                              if (activeProjectFile === oldPath) setActiveProjectFile(saved.path)
                              setProjectFileNotice(`Renamed to ${saved.path}`)
                            } catch (error) {
                              setProjectFileNotice(error instanceof Error ? error.message : 'Rename failed.')
                            }
                          }}
                          onDeleteProjectFile={async (path) => {
                            if (!projectId || !window.confirm(`Delete ${path}?`)) return
                            try {
                              await deleteProjectFile(projectId, path)
                              const remaining = projectFiles.filter((item) => item.path !== path)
                              setProjectFiles(remaining)
                              if (activeProjectFile === path && remaining.length > 0) {
                                setActiveProjectFile(remaining[0].path)
                                setCode(remaining[0].content)
                              }
                              setProjectFileNotice(`Deleted ${path}`)
                            } catch (error) {
                              setProjectFileNotice(error instanceof Error ? error.message : 'Delete failed.')
                            }
                          }}
                          onRestoreVersionContent={(restored) => {
                            setProjectFiles((files) =>
                              files.map((item) => (item.path === restored.path ? restored : item)),
                            )
                            if (activeProjectFile === restored.path) setCode(restored.content)
                            setDirtyProjectFiles((dirty) => {
                              const next = new Set(dirty)
                              next.delete(restored.path)
                              return next
                            })
                            setProjectFileNotice(`Restored ${restored.path}`)
                          }}
                        />
                      </PanelErrorBoundary>
                    </section>
                  )}
                </div>
              )}
            </div>

            {tradePanelOpen && (
              <div className="z-30 flex min-h-0 w-80 shrink-0 flex-col overflow-y-auto overflow-x-hidden border-l border-[var(--border-subtle)] bg-[var(--bg-surface)] max-lg:fixed max-lg:inset-y-12 max-lg:right-0 max-lg:z-40">
                <OrderBookDepthPanel
                  orderBook={batchedOrderBook}
                  symbol={activeSymbol}
                  stale={environment !== 'backtest' && feedStaleInfo.isStale}
                />
                {environment === 'live' ? (
                  <LiveOrderTicket
                    symbol={activeSymbol}
                    referencePrice={batchedTicks[activeSymbol]?.price ?? bars.at(-1)?.close ?? null}
                    disabled={killSwitchEngaged}
                    feedStale={feedStaleInfo.isStale}
                    availableMargin={paperAccount?.cash_balance ?? null}
                    onRequestOrder={(order) =>
                      setLiveStepUp({
                        action: 'live_order',
                        title: `Review Live ${order.side} ${order.symbol}`,
                        description: `Confirm ${order.order_type} order for ${order.qty} ${order.symbol} via ${liveBrokerId}. No order is sent until you complete step-up confirmation.`,
                        confirmLabel: 'Place Live Order',
                        order,
                      })
                    }
                  />
                ) : (
                  <PanelErrorBoundary panelName="Paper Quick-Trade Ticket">
                    <QuickTradeTicket
                      symbol={activeSymbol}
                      latestTick={batchedTicks[activeSymbol] ?? null}
                      account={paperAccount}
                      activeStrategyRun={activeStrategyRun}
                      ticks={batchedTicks}
                      disabled={killSwitchEngaged}
                      orderBusy={paperOrderBusy}
                      strategyBusy={paperStrategyBusy}
                      feedback={paperFeedback}
                      onSubmitOrder={handlePaperSubmitOrder}
                      onSwitchBrokerMode={handleSwitchBrokerMode}
                      onResetAccount={handleResetPaperAccount}
                      onDeployStrategy={handleDeployPaperStrategy}
                      onPauseStrategy={handlePauseStrategy}
                      onResumeStrategy={handleResumeStrategy}
                      onStopStrategy={handleStopStrategy}
                      onBracketPreview={handleBracketPreview}
                    />
                  </PanelErrorBoundary>
                )}
              </div>
            )}
          </div>

          {/* Drag handle for resizing Bottom Dock when expanded */}
          {bottomOpen && (
            <div
              role="separator"
              aria-orientation="horizontal"
              aria-label="Resize bottom dock height"
              onMouseDown={startDockResize}
              title="Drag to resize bottom workspace dock"
              className="z-20 flex h-1.5 shrink-0 cursor-row-resize items-center justify-center border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] transition hover:bg-[color-mix(in_srgb,var(--accent-brand)_40%,transparent)]"
            >
              <span className="h-0.5 w-10 rounded-full bg-[var(--border-subtle)]" />
            </div>
          )}

          {/* Collapsible Bottom Console Drawer */}
          <section
            style={bottomOpen ? { height: `${dockHeightPx}px` } : undefined}
            className="flex min-w-0 max-w-full shrink-0 flex-col overflow-hidden border-t border-[var(--border-subtle)] bg-[var(--bg-surface)]"
          >
            <div className="flex h-8 min-w-0 shrink-0 items-center justify-between gap-2 px-3">
              <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto whitespace-nowrap text-[11px]">
                {(
                  [
                    {
                      id: 'positions',
                      label: `Positions (${
                        environment === 'paper'
                          ? (paperAccount?.positions.length ?? 0)
                          : positions.length
                      })`,
                      icon: Activity,
                    },
                    {
                      id: 'open_orders',
                      label: `Open Orders (${paperAccount?.open_orders.length ?? 0})`,
                      icon: Clock,
                    },
                    {
                      id: 'fills',
                      label: `Order History (${paperAccount?.fills.length ?? 0})`,
                      icon: History,
                    },
                    { id: 'tracebacks', label: 'Backtest Tracebacks', icon: BookOpen },
                    { id: 'console', label: `Console & CLI (${editorMarkers.length})`, icon: Code2 },
                    { id: 'logs', label: 'Live Logs', icon: TerminalIcon },
                  ] as const
                ).map(({ id, label, icon: Icon }) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => {
                      if (bottomOpen && bottomTab === id) {
                        setBottomOpen(false)
                      } else {
                        setBottomTab(id)
                        setBottomOpen(true)
                      }
                    }}
                    className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 font-medium transition ${
                      bottomOpen && bottomTab === id
                        ? 'bg-[var(--bg-elevated)] text-[var(--accent-blue)]'
                        : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    <Icon className="h-3 w-3" />
                    <span>{label}</span>
                  </button>
                ))}
              </div>
              <div className="flex shrink-0 items-center gap-2 whitespace-nowrap">
                <span className="font-mono text-[10px] uppercase text-[var(--text-muted)]">
                  ENV: {environment}
                </span>
                <button
                  type="button"
                  onClick={() => setBottomOpen((prev) => !prev)}
                  aria-label={bottomOpen ? 'Collapse bottom panel' : 'Expand bottom panel'}
                  className="inline-flex h-5 w-5 items-center justify-center rounded border border-[var(--border-subtle)] text-[var(--text-muted)] transition hover:text-[var(--text-primary)]"
                >
                  {bottomOpen ? <ChevronDown className="h-3 w-3" /> : <ChevronUp className="h-3 w-3" />}
                </button>
              </div>
            </div>

            {bottomOpen && (
              <div className="min-h-0 min-w-0 flex-1 overflow-auto border-t border-[var(--border-subtle)] p-3 font-mono text-xs">
              {bottomTab === 'open_orders' && (
                <PaperOpenOrdersTable
                  account={paperAccount}
                  onCancelOrder={handlePaperCancelOrder}
                />
              )}
              {bottomTab === 'fills' && <PaperFillHistoryTable account={paperAccount} />}
              {bottomTab === 'logs' &&
                (logs.length === 0 ? (
                  <div className="flex flex-col items-start gap-2 rounded-lg border border-dashed border-[var(--ql-border)] bg-[var(--ql-bg)] p-4">
                    <p className="font-sans text-xs text-[var(--ql-muted)]">
                      No execution or strategy log events yet for {activeSymbol}.
                    </p>
                    <button
                      type="button"
                      onClick={handleRunBacktest}
                      className="rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2.5 py-1 font-sans text-[11px] font-medium text-[var(--ql-accent-text)] transition hover:border-[color-mix(in_srgb,var(--accent-cyan)_50%,transparent)]"
                    >
                      Run Backtest to Generate Logs
                    </button>
                  </div>
                ) : (
                  <div className="space-y-1.5">
                    {logs.map((entry) => (
                      <div key={entry.id} className="flex flex-wrap gap-2.5">
                        <span className="text-[var(--ql-muted)]">
                          {entry.timestamp.slice(11, 19)}
                        </span>
                        <span
                          className={
                            entry.level === 'WARN'
                              ? 'font-semibold text-[var(--accent-amber)]'
                              : entry.level === 'SIGNAL'
                                ? 'font-semibold text-[var(--accent-cyan)]'
                                : 'text-[var(--accent-blue)]'
                          }
                        >
                          [{entry.level}]
                        </span>
                        <span className="text-[var(--ql-text)]">{entry.message}</span>
                      </div>
                    ))}
                  </div>
                ))}

              {bottomTab === 'tracebacks' &&
                (backtestResult?.logs?.length ? (
                  <div className="space-y-1">
                    {backtestResult.logs.map((line, index) => {
                      const match = line.match(/line\s+(\d+)/i)
                      const lineNum = match ? Number(match[1]) : null
                      return lineNum ? (
                        <button
                          key={`${index}-${line}`}
                          type="button"
                          onClick={() => jumpToMonacoLine(lineNum, 1)}
                          className="block w-full rounded px-1.5 py-0.5 text-left font-mono text-xs text-[var(--accent-blue)] transition hover:bg-[var(--bg-elevated)] hover:underline"
                        >
                          {line}
                        </button>
                      ) : (
                        <pre
                          key={`${index}-${line}`}
                          className="whitespace-pre-wrap text-[var(--text-muted)]"
                        >
                          {line}
                        </pre>
                      )
                    })}
                  </div>
                ) : (
                  <p className="text-xs text-[var(--text-muted)]">
                    No backtest tracebacks or diagnostics are available.
                  </p>
                ))}
              {bottomTab === 'console' && (
                <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                  <div className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-bg)] p-3">
                    <div className="mb-2 flex items-center justify-between">
                      <span className="font-sans text-xs font-semibold text-[var(--ql-text)]">
                        AST &amp; Sandbox Diagnostics
                      </span>
                      <span className="text-[11px] text-[var(--ql-muted)]">
                        {editorMarkers.length === 0 ? 'Clean' : `${editorMarkers.length} issues`}
                      </span>
                    </div>
                    {editorMarkers.length === 0 ? (
                      <p className="text-[11px] text-[var(--accent-emerald)]">
                        ✓ Zero AST security or syntax errors in {activeProjectFile || 'strategy.py'}.
                      </p>
                    ) : (
                      <div className="space-y-1.5">
                        {editorMarkers.map((m, idx) => (
                          <button
                            key={`${m.line}-${m.col}-${idx}`}
                            type="button"
                            onClick={() => jumpToMonacoLine(m.line, m.col)}
                            className={`block w-full rounded border px-2 py-1 text-left text-[11px] transition hover:brightness-110 ${
                              m.severity === 'error'
                                ? 'border-[color-mix(in_srgb,var(--accent-crimson)_40%,transparent)] bg-[color-mix(in_srgb,var(--accent-crimson)_10%,transparent)] text-[var(--accent-crimson)]'
                                : 'border-[color-mix(in_srgb,var(--accent-amber)_40%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] text-[var(--accent-amber)]'
                            }`}
                          >
                            <span className="font-semibold uppercase">[{m.severity}]</span>{' '}
                            L{m.line}:{m.col} — {m.message}
                          </button>
                        ))}
                      </div>
                    )}
                    {backtestResult?.logs?.length ? (
                      <div className="mt-3 border-t border-[var(--ql-border)] pt-2">
                        <p className="mb-1 text-[11px] font-semibold text-[var(--ql-muted)]">
                          Latest Backtest Output
                        </p>
                        {backtestResult.logs.slice(-6).map((line, idx) => (
                          <p key={idx} className="truncate text-[11px] text-[var(--ql-text)]">
                            {line}
                          </p>
                        ))}
                      </div>
                    ) : null}
                  </div>
                  <div className="rounded-lg border border-[var(--ql-border)] bg-[var(--ql-bg)] p-3">
                    <div className="mb-2 flex items-center justify-between">
                      <span className="font-sans text-xs font-semibold text-[var(--ql-text)]">
                        quantloom-cli (`ql`) Local Sync
                      </span>
                      <button
                        type="button"
                        onClick={handleRunBacktest}
                        className="rounded bg-[var(--accent-blue)] px-2 py-0.5 font-sans text-[11px] font-semibold text-white"
                      >
                        Run Backtest
                      </button>
                    </div>
                    <pre className="overflow-x-auto rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] p-2.5 text-[11px] text-[var(--accent-cyan)]">
{`ql login --url http://127.0.0.1:8000
ql projects list
ql pull ${projectId ?? '<project_id>'} --dir ./my-strat
ql watch ./my-strat
ql backtest ./my-strat --symbol ${activeSymbol} --timeframe ${timeframe}`}
                    </pre>
                  </div>
                </div>
              )}
              {bottomTab === 'positions' &&
                (environment === 'paper' ? (
                  <PaperPositionsTable
                    account={paperAccount}
                    ticks={ticks}
                    onClosePosition={handlePaperClosePosition}
                  />
                ) : positions.length === 0 ? (
                  <div className="flex flex-col items-start gap-2 rounded-lg border border-dashed border-[var(--ql-border)] bg-[var(--ql-bg)] p-4">
                    <p className="font-sans text-xs text-[var(--ql-muted)]">
                      No open positions in {environment.toUpperCase()} environment.
                    </p>
                    <button
                      type="button"
                      onClick={() => handleEnvironmentSwitch('paper')}
                      className="rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2.5 py-1 font-sans text-[11px] font-medium text-[var(--ql-accent-text)]"
                    >
                      Open Paper Quick-Trade Console
                    </button>
                  </div>
                ) : (
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[var(--ql-border)] text-[11px] text-[var(--ql-muted)]">
                      <tr>
                        <th className="py-1.5">Symbol</th>
                        <th className="py-1.5">Side</th>
                        <th className="py-1.5 text-right">Qty</th>
                        <th className="py-1.5 text-right">Avg Entry</th>
                        <th className="py-1.5 text-right">Mark</th>
                        <th className="py-1.5 text-right">Unrealized P&amp;L</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--ql-border)]">
                      {positions.map((pos) => (
                        <tr key={pos.symbol}>
                          <td className="py-1.5 font-semibold">{pos.symbol}</td>
                          <td className="py-1.5 text-[var(--accent-cyan)]">{pos.side}</td>
                          <td className="py-1.5 text-right">{pos.quantity}</td>
                          <td className="py-1.5 text-right">{pos.avg_entry.toFixed(2)}</td>
                          <td className="py-1.5 text-right">{pos.mark_price.toFixed(2)}</td>
                          <td
                            className={`py-1.5 text-right font-semibold ${
                              pos.unrealized_pnl >= 0 ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]'
                            }`}
                          >
                            {pos.unrealized_pnl >= 0 ? '+' : ''}
                            {pos.unrealized_pnl.toFixed(2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ))}
              </div>
            )}
          </section>
        </div>

        <LoomAgentDrawer
          open={loomAgentOpen}
          onClose={() => setLoomAgentOpen(false)}
          projectId={projectId}
          symbol={activeSymbol}
          timeframe={timeframe}
          code={code}
          theme={theme}
          lastTraceback={backtestError}
          onApplyCode={(nextCode) => handleEditorCode(nextCode)}
          onOpen4Gate={() => setSplitMode('ai')}
          onPaperDeployed={() => void refreshPaperState()}
        />
        <VisualBuilderDrawer
          open={visualBuilderOpen}
          onClose={() => setVisualBuilderOpen(false)}
          symbol={activeSymbol}
          timeframe={timeframe}
          onApplyCode={(nextCode) => handleEditorCode(nextCode)}
        />
      </div>
      </div>

      <TelemetryStatusBar
        indexTicks={[
          { label: 'NIFTY', price: ticks['^NSEI']?.price ?? null, changePct: ticks['^NSEI']?.change_pct ?? null },
          { label: 'SPX', price: ticks.SPY?.price ?? null, changePct: ticks.SPY?.change_pct ?? null },
          { label: 'BTC', price: ticks.BTCUSDT?.price ?? null, changePct: ticks.BTCUSDT?.change_pct ?? null },
        ]}
        wsStatus={wsStatus}
        wsLatencyMs={wsLatencyMs}
        providerStatus={providerStatus}
        telemetry={telemetry}
        refreshingIp={refreshingIp}
        onRefreshIp={() => handleRefreshTelemetry(true)}
      />

      <StepUpConfirmModal
        open={Boolean(liveStepUp)}
        action={liveStepUp?.action ?? null}
        title={liveStepUp?.title ?? ''}
        description={liveStepUp?.description ?? ''}
        confirmLabel={liveStepUp?.confirmLabel}
        summaryMetrics={
          liveStepUp?.order
            ? (() => {
                const ord = liveStepUp.order
                const ordType =
                  ord.order_type === 'MARKET' || ord.order_type === 'STOP_LOSS'
                    ? ord.order_type
                    : 'LIMIT'
                const check = validateOrderSpec({
                  symbol: ord.symbol,
                  qty: ord.qty,
                  price: ord.price ?? ord.trigger_price ?? ord.reference_price,
                  orderType: ordType,
                  referencePrice: ord.reference_price ?? batchedTicks[ord.symbol]?.price ?? null,
                })
                return {
                  notional: formatCurrency(check.estimatedNotional, check.currency),
                  feeTaxEstimate: formatCurrency(check.estimatedFeeTax, check.currency),
                  marginImpact: formatCurrency(check.estimatedMargin, check.currency),
                }
              })()
            : null
        }
        onClose={() => setLiveStepUp(null)}
        onAuthorized={handleLiveStepUpAuthorized}
      />

      <SnapshotModal
        open={tearSheetSnapshotOpen}
        onClose={() => setTearSheetSnapshotOpen(false)}
        symbol={backtestResult?.symbol || activeSymbol}
        bars={backtestResult?.bars?.length ? backtestResult.bars : bars}
        theme={theme}
        strategyCode={code}
        backtestResult={backtestResult}
      />
    </div>
  )
}
