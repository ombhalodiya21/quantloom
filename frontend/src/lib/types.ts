export type EnvironmentMode = 'backtest' | 'paper' | 'live'
export type MarketTimeframe = '1m' | '5m' | '15m' | '1h' | '1d'
export type MarketProviderName = 'auto' | 'binance' | 'alpaca' | 'finnhub' | 'kotak_neo'

export interface HealthResponse {
  status: string
  engine: string
}

interface ScreenerInstrument {
  symbol: string
  name: string
  asset_class: string
  last_price: number
  change_pct: number
  volume: string
  signal: string
}

export interface OHLCVBar {
  timestamp: number
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export interface LiveTick {
  symbol: string
  price: number
  bid: number | null
  ask: number | null
  change_pct: number
  timestamp: number
  source: string
}

export interface ProviderStatus {
  provider: string
  label: string
  configured: boolean
  badge: string | null
}

export interface MarketCandlesResponse {
  symbol: string
  timeframe: MarketTimeframe
  provider: string
  provider_status: ProviderStatus
  fallback: boolean
  bars: OHLCVBar[]
}

export interface ExecutionMarker {
  time: number
  side: 'buy' | 'sell'
  text?: string
}

interface OrderBookLevel {
  price: number
  size: number
  total: number
}

export interface OrderBookSnapshot {
  symbol: string
  spread: number
  bids: OrderBookLevel[]
  asks: OrderBookLevel[]
}

export interface PositionItem {
  symbol: string
  side: string
  quantity: number
  avg_entry: number
  mark_price: number
  unrealized_pnl: number
  environment: EnvironmentMode
}

export interface ExecutionLogEntry {
  id: string
  timestamp: string
  level: string
  environment: EnvironmentMode
  message: string
}

export interface WorkspaceSnapshot {
  environment: EnvironmentMode
  kill_switch_engaged: boolean
  screener: ScreenerInstrument[]
  order_book: OrderBookSnapshot
  positions: PositionItem[]
  logs: ExecutionLogEntry[]
}

export interface KillSwitchResponse {
  halted: boolean
  environment: EnvironmentMode
  cancelled_orders: number
  timestamp: string
  message: string
}

export type CommissionModel =
  | 'binance_spot'
  | 'kotak_neo_equity'
  | 'kotak_neo_fno'
  | 'custom'

export interface CurvePoint {
  timestamp: number
  value: number
}

interface BacktestFillRecord {
  order_id: number
  timestamp: number
  symbol: string
  side: 'BUY' | 'SELL'
  qty: number
  price: number
  commission: number
  slippage_cost: number
  order_type: 'MARKET' | 'LIMIT'
}

interface BacktestTradeRecord {
  trade_id: number
  symbol: string
  side: string
  qty: number
  entry_time: number
  entry_price: number
  exit_time: number
  exit_price: number
  gross_pnl: number
  commission: number
  slippage_cost: number
  net_pnl: number
  return_pct: number
}

export interface DsrResult {
  observed_sharpe: number
  annualized_sharpe: number
  expected_max_sharpe_sr0: number
  deflated_sharpe_ratio: number
  p_value: number
  skewness: number
  kurtosis: number
  n_trials: number
  sample_size: number
  passes_95_threshold: boolean
}

export interface BlackScholesResult {
  option_type: 'call' | 'put'
  spot: number
  strike: number
  rate: number
  dividend_yield: number
  volatility: number
  time_to_expiry_years: number
  days_to_expiry: number
  price: number
  delta: number
  gamma: number
  vega: number
  theta: number
  rho: number
  intrinsic_value: number
  time_value: number
}

export interface ImpliedVolatilityResult {
  option_type: 'call' | 'put'
  spot: number
  strike: number
  rate: number
  dividend_yield: number
  time_to_expiry_years: number
  market_price: number
  implied_volatility: number
  theoretical_price: number
  pricing_error: number
  converged: boolean
}

export interface AuthProvidersResponse {
  google: boolean
  github: boolean
  dev_mock: boolean
  providers: Array<{
    id: 'google' | 'github'
    label: string
    configured: boolean
    hint?: string | null
  }>
}

interface BacktestMetrics {
  initial_capital: number
  final_equity: number
  net_profit: number
  total_return_pct: number
  cagr_pct: number
  sharpe_ratio: number
  sortino_ratio: number
  max_drawdown_pct: number
  win_rate_pct: number
  profit_factor: number
  total_trades: number
  total_fills: number
  total_commission: number
  deflated_sharpe_ratio?: number | null
  dsr_p_value?: number | null
  dsr_expected_max_sharpe?: number | null
  dsr_passes_95?: boolean | null
  n_trials?: number
}

export interface BacktestRunRequest {
  project_id?: string
  symbol: string
  timeframe: MarketTimeframe
  provider: MarketProviderName
  start_date?: string | null
  end_date?: string | null
  initial_capital: number
  slippage_bps: number
  commission_model: CommissionModel
  commission_pct: number
  limit?: number
  trials?: number
  name?: string
  benchmark_symbol?: string
  code: string
}

export type ProjectMarketPreset = 'CRYPTO' | 'INDIA_NSE_NFO' | 'US_EQUITIES'
export type ProjectVisibility = 'PRIVATE' | 'UNLISTED_LINK' | 'PUBLIC'

export interface ManagedProject {
  id: string
  org_id: string | null
  owner_id: string
  name: string
  description: string
  folder?: string
  tags?: string[]
  visibility?: ProjectVisibility
  share_token?: string | null
  market_preset: ProjectMarketPreset
  language: 'python'
  last_sharpe: number | null
  last_max_drawdown: number | null
  updated_at: string
}

export interface ProjectFileRecord {
  id?: string
  path: string
  content: string
  updated_at?: string
  version_num?: number | null
}

export interface ProjectFileVersion {
  id: string
  file_id: string
  project_id: string
  version_num: number
  content: string
  commit_note: string
  author_id: string | null
  created_at: string
}

export interface SharedProjectResponse {
  project: ManagedProject
  files: ProjectFileRecord[]
}

export interface ActivityEventItem {
  id: string
  user_id: string | null
  org_id: string | null
  action: string
  target_type: string
  target_id: string
  metadata: Record<string, unknown>
  created_at: string
}

export interface EditorValidationMarker {
  line: number
  col: number
  endLine: number
  endCol: number
  severity: 'error' | 'warning'
  message: string
}

export interface EditorValidationResponse {
  valid: boolean
  markers: EditorValidationMarker[]
}

export interface OrganizationSummary {
  id: string
  name: string
  role: 'OWNER' | 'ADMIN' | 'QUANT' | 'VIEWER'
}

export interface BenchmarkOverlayPoint {
  timestamp: number
  strategy: number
  benchmark: number
}

export interface BenchmarkOverlayResult {
  benchmark_symbol: string
  strategy_return_pct: number
  benchmark_return_pct: number
  excess_return_pct: number
  alpha_pct: number
  beta: number
  information_ratio: number
  series: BenchmarkOverlayPoint[]
}

export interface RollingSharpePoint {
  timestamp: number
  sharpe_30d: number | null
  sharpe_60d: number | null
}

export interface MonthlyHeatmapMatrix {
  years: number[]
  rows: Array<{
    year: number
    months: Record<string, number | null>
    ytd_pct: number
  }>
}

export interface OverfitAssessment {
  dsr_score: number
  dsr_p_value: number
  expected_max_sharpe_sr0: number
  annualized_sharpe: number
  pbo_score: number
  risk_label: 'LOW OVERFIT RISK' | 'MODERATE' | 'HIGH OVERFIT RISK' | string
  passes_95: boolean
  skewness: number
  kurtosis: number
  n_trials: number
  sample_size: number
}

export interface BacktestAnalyticsPayload {
  name?: string
  benchmark_symbol: string
  drawdown: CurvePoint[]
  rolling_sharpe: RollingSharpePoint[]
  monthly_returns: Array<{ year: number; month: number; return_pct: number }>
  monthly_matrix: MonthlyHeatmapMatrix
  benchmark_overlay: BenchmarkOverlayResult
  overfit: OverfitAssessment
  tax_breakdown?: Record<string, unknown>
}

export interface BacktestRunResponse {
  run_id?: string | null
  symbol: string
  timeframe: MarketTimeframe
  provider: string
  fallback: boolean
  commission_model: CommissionModel
  slippage_bps: number
  metrics: BacktestMetrics
  equity_curve: CurvePoint[]
  drawdown_series: CurvePoint[]
  trades: BacktestTradeRecord[]
  fills: BacktestFillRecord[]
  logs: string[]
  bars: OHLCVBar[]
  dsr?: DsrResult | null
  analytics?: BacktestAnalyticsPayload | null
}

export type PaperBrokerMode = 'quantloom_local' | 'binance_testnet' | 'alpaca_paper'
export type PaperOrderType = 'MARKET' | 'LIMIT' | 'STOP_LOSS' | 'BRACKET'
export type PaperCurrency = 'USD' | 'INR'

interface PaperBrokerStatus {
  mode: PaperBrokerMode | string
  label: string
  configured: boolean
  endpoint: string
}

export interface PaperPosition {
  symbol: string
  side: 'LONG' | 'SHORT' | string
  qty: number
  avg_entry_price: number
  mark_price: number
  unrealized_pnl: number
  realized_pnl: number
}

export interface PaperOrder {
  id: string
  portfolio_id: string
  broker_mode: string
  external_order_id?: string | null
  symbol: string
  side: 'BUY' | 'SELL' | string
  order_type: PaperOrderType | string
  qty: number
  filled_qty: number
  limit_price?: number | null
  stop_price?: number | null
  take_profit_price?: number | null
  stop_loss_price?: number | null
  bracket_group_id?: string | null
  status: string
  avg_fill_price?: number | null
  reason?: string | null
  created_at: string
}

interface PaperFill {
  id: string
  order_id: string
  symbol: string
  side: 'BUY' | 'SELL' | string
  order_type: string
  qty: number
  fill_price: number
  commission: number
  slippage_cost: number
  realized_pnl: number
  broker_mode: string
  executed_at: string
}

export interface PaperAccountSnapshot {
  portfolio_id: string
  name: string
  broker_mode: PaperBrokerMode
  currency: PaperCurrency
  initial_cash: number
  cash_balance: number
  equity: number
  unrealized_pnl: number
  realized_pnl: number
  slippage_bps: number
  positions: PaperPosition[]
  open_orders: PaperOrder[]
  fills: PaperFill[]
  broker_statuses: PaperBrokerStatus[]
}

export interface PaperOrderCreateRequest {
  symbol: string
  side: 'BUY' | 'SELL'
  order_type: PaperOrderType
  qty: number
  limit_price?: number | null
  stop_price?: number | null
  take_profit_price?: number | null
  stop_loss_price?: number | null
  broker_mode?: PaperBrokerMode
  api_key?: string
  api_secret?: string
}

export interface PaperResetRequest {
  initial_cash: number
  currency: PaperCurrency
  broker_mode: PaperBrokerMode
  slippage_bps: number
}

export interface PaperStrategyLogItem {
  id: string
  run_id: string
  timestamp: string
  level: string
  message: string
}

export interface PaperStrategyRun {
  run_id: string
  portfolio_id: string
  symbol: string
  timeframe: MarketTimeframe | string
  broker_mode: string
  status: 'RUNNING' | 'PAUSED' | 'STOPPED' | 'ERROR' | string
  logs: PaperStrategyLogItem[]
}

export interface RiskKillSwitchResponse {
  halted: boolean
  cancelled_orders: number
  flattened_positions: number
  audit_log_id: number
  timestamp: string
  message: string
}

export interface BrokerCredentialSummary {
  broker_id: string
  environment: string
  configured: boolean
  api_key_masked: string
  whitelisted_static_ip?: string | null
  secondary_static_ip?: string | null
  updated_at: string
}

interface TelemetryBrokerStatus {
  broker_id: string
  label: string
  configured: boolean
  connected: boolean
}

export interface SystemTelemetryResponse {
  outbound_ip?: string | null
  server_time_utc: string
  ws_clients: number
  active_paper_runs: number
  brokers: TelemetryBrokerStatus[]
}

export type AiStrategyFamily =
  | 'auto'
  | 'regime_trend'
  | 'volatility_mean_reversion'
  | 'compression_breakout'
  | 'multifactor_vol_target'

export type AiLlmProvider = 'offline' | 'gemini' | 'openrouter' | 'ollama'

export interface AiStrategistRequest {
  symbol: string
  timeframe: MarketTimeframe
  provider: MarketProviderName
  family: AiStrategyFamily
  prompt: string
  llm_provider: AiLlmProvider
  llm_api_key?: string
  llm_model?: string
  ollama_url?: string
  initial_capital: number
  risk_per_trade_pct: number
  max_drawdown_cap_pct: number
  slippage_bps: number
  commission_model: CommissionModel
  commission_pct: number
  relaxed?: boolean
  limit?: number
}

interface AiWindowResult {
  window_index: number
  is_bars: number
  oos_bars: number
  selected_candidate: string
  is_return_pct: number
  oos_return_pct: number
  oos_trades: number
  oos_sharpe: number
}

interface AiGateCheck {
  gate_id: string
  label: string
  status: 'PASS' | 'FAIL' | string
  observed: string
  threshold: string
  explanation: string
}

export interface AiStrategistProgressEvent {
  stage: string
  pct: number
  detail: string
}

export interface AiStrategistResponse {
  verdict: 'PAPER-READY' | 'REJECTED: OVERFIT / WEAK EDGE' | string
  strategy_name: string
  strategy_family: string
  generation_mode: string
  code: string
  rationale: string
  oos_win_rate_pct: number
  oos_expectancy_usd: number
  oos_profit_factor: number
  oos_sharpe_ratio: number
  oos_sortino_ratio: number
  oos_max_drawdown_pct: number
  oos_total_return_pct: number
  oos_trade_count: number
  wfo_efficiency: number
  mc_drawdown_95_pct: number
  mc_drawdown_median_pct: number
  mc_probability_of_ruin_pct: number
  mc_median_return_pct: number
  windows: AiWindowResult[]
  gates: AiGateCheck[]
  suggestions: string[]
  oos_deflated_sharpe_ratio?: number
  oos_dsr_passes_95?: boolean
  dsr_trials_evaluated?: number
  disclaimer: string
}

export type StepUpAction =
  | 'live_strategy_start'
  | 'live_order'
  | 'flatten_all'
  | 'vault_update'
  | 'vault_export'
  | 'reconcile_sync'
  | 'kotak_reauth'

export interface AuthStatusResponse {
  auth_required: boolean
  jwt_ttl_seconds: number
  step_up_ttl_seconds: number
  vault_key_count: number
  database_dialect: 'sqlite' | 'postgresql' | string
}

export interface AuthSessionResponse {
  access_token: string
  token_type: string
  jti: string
  expires_in: number
  expires_at: string
  auth_required: boolean
}

export interface AccountUser {
  id: string
  email: string
  full_name: string
  timezone: string
  email_verified: boolean
  email_verified_at: string | null
  is_active: boolean
  role: 'USER' | 'GLOBAL_ADMIN'
  is_global_admin: boolean
  theme_pref: 'light' | 'dark' | 'system'
  oauth_provider?: string | null
  avatar_url?: string | null
}

export interface AdminOverview {
  users_total: number
  users_verified: number
  users_unverified: number
  projects_active: number
  active_paper_runs: number
  active_live_runs: number
  sandbox_mode: string
  broker_health: { provider: string; configured: boolean; badge: string | null }[]
}

export interface AdminUser {
  id: string
  full_name: string
  email: string
  role: 'USER' | 'GLOBAL_ADMIN'
  is_global_admin: boolean
  email_verified: boolean
  email_verified_at: string | null
  is_active: boolean
  created_at: string
}

export interface AdminAuditEvent {
  id: string
  actor_user_id: string | null
  event_type: string
  target_type: string | null
  target_id: string | null
  details: Record<string, string | number | boolean | null>
  created_at: string
}

export interface StepUpResponse {
  step_up_token: string
  action: string
  nonce: string
  expires_in: number
  expires_at: string
}

export interface LiveOrderCreateRequest {
  symbol: string
  side: 'BUY' | 'SELL'
  order_type?: string
  qty: number
  price?: number | null
  trigger_price?: number | null
  product?: string
  exchange_segment?: string
  validity?: string
  client_order_id?: string | null
  reference_price?: number | null
}

export interface LiveBrokerOrderResult {
  broker: string
  order_id: string
  symbol: string
  side: string
  order_type: string
  status: string
  qty: number
  price?: number | null
  message?: string | null
}

export interface LiveStrategyStartRequest {
  broker_id: string
  symbol: string
  timeframe: MarketTimeframe
  code: string
}

export interface LiveStrategyRun {
  run_id: string
  broker_id: string
  symbol: string
  timeframe: string
  status: string
  created_at: string
}

interface VaultExportCredentialItem {
  broker_id: string
  environment: string
  api_key_masked: string
  encrypted_payload: string
  whitelisted_static_ip?: string | null
  updated_at: string
}

export interface VaultExportResponse {
  key_count: number
  audit_log_id: number
  exported_at: string
  warning: string
  credentials: VaultExportCredentialItem[]
}

export interface ReconciliationDiscrepancy {
  broker_id: string
  kind: string
  symbol: string
  detail: string
}

export interface ReconciliationStatusResponse {
  state: 'SYNCED' | 'DRIFT' | string
  drifted: boolean
  last_checked_at?: string | null
  discrepancies: ReconciliationDiscrepancy[]
  paused_runs: string[]
}

export interface LiveExecutionHealthResponse {
  binance_ws_connected: boolean
  binance_environment: string
  kotak_session_state: string
  kotak_trading_day_ist?: string | null
  kotak_algo_id: string
  kotak_verified_ip?: string | null
  kotak_whitelisted_ip?: string | null
  kotak_secondary_ip?: string | null
  kotak_static_ip_required_for_live?: boolean
  kotak_session_base_url?: string | null
  kotak_daily_orders_count?: number
  kotak_daily_orders_cap?: number
  kotak_reauth_due: boolean
  reconciler_state: string
  reconciler_drifted: boolean
  kill_switch_halted: boolean
}

export interface NotificationConfigStatusResponse {
  telegram_enabled: boolean
  webhook_enabled: boolean
  email_enabled?: boolean
  sms_enabled?: boolean
  telegram_configured: boolean
  webhook_configured: boolean
  email_configured?: boolean
  sms_configured?: boolean
  telegram_chat_id_masked?: string | null
  webhook_url_masked?: string | null
  webhook_kind?: string
  email_to?: string
  sms_to?: string
}

export interface NotificationItem {
  id: string
  category: 'FILL' | 'ERROR' | 'RISK' | 'SYSTEM' | 'COMMUNITY' | string
  severity: 'INFO' | 'WARN' | 'HIGH' | 'CRITICAL' | string
  title: string
  body: string
  action_url?: string | null
  read_at?: string | null
  created_at: string
}

export interface NotificationListResponse {
  unread_count: number
  items: NotificationItem[]
}

export interface NotificationPreferencesResponse {
  channels: Record<string, Record<string, boolean>>
  quiet_hours_start?: string | null
  quiet_hours_end?: string | null
  timezone: string
}

export interface NotificationTestResponse {
  sent: boolean
  skipped_reason?: string | null
  message: string
  deliveries: Array<{ channel: string; ok: boolean; status?: number; error?: string }>
}

export interface BacktestRunSummary {
  id: string
  project_id?: string | null
  user_id?: string | null
  name?: string
  notes?: string
  benchmark_symbol?: string | null
  symbol: string
  timeframe: MarketTimeframe | string
  commission_model: CommissionModel | string
  india_segment?: string | null
  status: string
  sharpe?: number | null
  max_drawdown?: number | null
  dsr_score?: number | null
  pbo_score?: number | null
  is_shared?: boolean
  share_token?: string | null
  total_return_pct?: number | null
  profit_factor?: number | null
  win_rate_pct?: number | null
  total_trades: number
  created_at: string
}

export interface BacktestRunDetail extends BacktestRunSummary {
  params: Record<string, unknown>
  metrics: Partial<BacktestMetrics> & Record<string, unknown>
  equity_curve: CurvePoint[]
  drawdown_series: CurvePoint[]
  rolling_sharpe?: RollingSharpePoint[]
  monthly_returns?: Array<{ year: number; month: number; return_pct: number }>
  monthly_matrix?: MonthlyHeatmapMatrix
  benchmark_overlay?: BenchmarkOverlayResult
  overfit?: OverfitAssessment
  orders?: BacktestFillRecord[]
  trades: BacktestTradeRecord[]
  tax_breakdown: Record<string, unknown>
  logs: string[]
  logs_text?: string
}

export interface BacktestCompareRunSummary {
  run_id: string
  symbol: string
  timeframe: string
  commission_model: string
  created_at: string
  total_return_pct: number
  sharpe_ratio: number
  sortino_ratio: number
  calmar_ratio: number
  profit_factor: number
  win_rate_pct: number
  max_drawdown_pct: number
  net_profit: number
  total_trades: number
}

export interface BacktestCompareDeltaRow {
  metric: string
  winner_run_id: string
  values: Record<string, { value: number; delta: number }>
}

export interface BacktestCompareResponse {
  timestamps: number[]
  runs: BacktestCompareRunSummary[]
  series: Array<{ run_id: string; label: string; points: CurvePoint[] }>
  drawdowns?: Array<{ run_id: string; label: string; points: CurvePoint[] }>
  winners: Record<string, string>
  deltas: BacktestCompareDeltaRow[]
}

export type OptimizationMode = 'GRID' | 'GENETIC' | 'RANDOM' | 'WFM'
export type OptimizationObjective =
  | 'sharpe'
  | 'calmar'
  | 'total_return'
  | 'profit_factor'
  | 'deflated_sharpe'

export interface SppParamSensitivityItem {
  param: string
  best_value: number | string | null
  distinct_values: number
  score_spread: number
}

export interface SppSummary {
  sample_count: number
  best_score: number
  median_score: number
  mean_score: number
  p10_score: number
  p90_score: number
  iqr: number
  positive_pct: number
  cliff_retention_pct: number
  neighborhood_retention_pct: number
  stability_score: number
  verdict: 'ROBUST' | 'MODERATE' | 'FRAGILE' | 'INSUFFICIENT_DATA'
  param_sensitivity: SppParamSensitivityItem[]
}

export interface CscvPboSummary {
  pbo: number
  median_logit: number
  combinations_evaluated: number
  num_slices: number
  num_trials: number
  verdict: 'LOW OVERFIT RISK' | 'MODERATE' | 'HIGH OVERFIT RISK' | 'INSUFFICIENT_DATA'
}

export interface WalkForwardFold {
  fold: number
  best_params: Record<string, number>
  is_sharpe: number
  oos_sharpe: number
  is_return_pct: number
  oos_return_pct: number
  wfe_pct: number
}

export interface WalkForwardCell {
  windows: number
  oos_ratio: number
  is_bars: number
  oos_bars: number
  avg_is_sharpe: number
  avg_oos_sharpe: number
  avg_wfe_pct: number
  cumulative_oos_return_pct: number
  passed: boolean
  skipped: boolean
  folds: WalkForwardFold[]
}

export interface WalkForwardMatrix {
  windows: number[]
  oos_ratios: number[]
  evaluated_cells: number
  passed_cells: number
  pass_rate_pct: number
  avg_wfe_pct: number
  stability_score: number
  verdict: 'PASS' | 'MARGINAL' | 'FAIL'
  recommended_cell: {
    windows: number
    oos_ratio: number
    avg_oos_sharpe: number
    avg_wfe_pct: number
  } | null
  cells: WalkForwardCell[]
}

export interface ParamRangeSpec {
  name: string
  min_val: number | string
  max_val: number | string
  step: number | string
  param_type: 'int' | 'decimal'
}

export interface OptimizationConvergencePoint {
  generation: number
  best_score: number
  avg_score: number
  evaluated: number
}

export interface OptimizationJobSummary {
  id: string
  project_id?: string | null
  user_id?: string | null
  symbol: string
  timeframe: MarketTimeframe | string
  mode: OptimizationMode
  objective: OptimizationObjective
  param_space: ParamRangeSpec[]
  total_runs: number
  completed_runs: number
  failed_runs: number
  status: 'PENDING' | 'RUNNING' | 'COMPLETED' | 'CANCELLED' | string
  best_run_id?: string | null
  convergence?: OptimizationConvergencePoint[]
  best_dsr?: number | null
  cscv_pbo?: CscvPboSummary | null
  dispatch_mode?: 'arq_valkey' | 'asyncio_local' | string
  ga_config?: {
    population_size: number
    generations: number
    crossover_rate: string
    mutation_rate: string
    elitism: number
  } | null
  spp_summary?: SppSummary | null
  wfm_verdict?: string | null
  created_at: string
  updated_at: string
}

export interface OptimizationTrial {
  id: string
  job_id: string
  trial_idx: number
  params: Record<string, number>
  metrics: Record<string, number>
  objective_score?: number | null
  logs: string[]
  status: 'SUCCEEDED' | 'FAILED' | string
  error?: string | null
  created_at: string
}

export interface OptimizationHeatmapCell {
  x: number
  y: number
  score: number
  trial_id: string
  params: Record<string, number>
}

export interface OptimizationHeatmap {
  x_param: string
  y_param: string
  x_values: number[]
  y_values: number[]
  cells: OptimizationHeatmapCell[]
}

export interface OptimizationJobDetail extends OptimizationJobSummary {
  code: string
  trials: OptimizationTrial[]
  heatmap: OptimizationHeatmap | null
  walk_forward_matrix?: WalkForwardMatrix | null
}

export interface NotebookDataFrameOutput {
  output_type: 'dataframe'
  columns: string[]
  rows: Array<Array<string | number | null>>
  shape: [number, number]
}

export interface NotebookChartOutput {
  output_type: 'chart_json'
  chart_type: 'line' | 'candlestick'
  title: string
  series?: Array<{ name: string; points: Array<{ time: number; value: number }> }>
  candles?: Array<{ time: number; open: number; high: number; low: number; close: number }>
}

export interface NotebookImageOutput {
  output_type: 'image_png'
  data: string
}

export interface NotebookStreamOrTextOutput {
  output_type: 'stream' | 'text' | 'error'
  name?: string
  text: string
}

export type NotebookOutput =
  | NotebookDataFrameOutput
  | NotebookChartOutput
  | NotebookImageOutput
  | NotebookStreamOrTextOutput

export interface NotebookCell {
  id: string
  cell_type: 'code' | 'markdown'
  source: string
  outputs: NotebookOutput[]
  execution_count?: number | null
}

export interface ResearchNotebook {
  id: string
  project_id: string
  title: string
  cells: NotebookCell[]
  created_at: string
  updated_at: string
}

export interface ExecuteCellResponse {
  cell_id: string
  execution_count: number
  duration_ms: number
  stdout: string
  stderr: string
  outputs: NotebookOutput[]
}

export type ResearchStage =
  | 'IDEATION'
  | 'RESEARCH'
  | 'BACKTESTING'
  | 'VALIDATION'
  | 'PAPER'
  | 'LIVE'
  | 'ARCHIVED'

export type PriorityLevel = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'
export type ScorecardVerdict = 'PAPER-READY' | 'REJECTED'

export interface ResearchIdea {
  id: string
  org_id?: string | null
  owner_id?: string | null
  project_id?: string | null
  title: string
  hypothesis: string
  asset_class: ProjectMarketPreset
  stage: ResearchStage
  priority: PriorityLevel
  linked_notebook_id?: string | null
  latest_backtest_id?: string | null
  scorecard_verdict?: ScorecardVerdict | null
  latest_sharpe?: number | null
  latest_max_drawdown?: number | null
  notes: string
  created_at: string
  updated_at: string
}

export interface SpawnIdeaResponse {
  idea: ResearchIdea
  project_id: string
  notebook_id: string
}

export interface SampleAlgorithm {
  slug: string
  title: string
  market: ProjectMarketPreset
  category: string
  default_symbol: string
  timeframe: MarketTimeframe | string
  commission_model: CommissionModel | string
  india_segment?: string | null
  summary: string
  params: Record<string, string | number>
  code: string
}

export interface LearnLesson {
  slug: string
  title: string
  duration: string
  sample_slug: string
  doc_slug: string
  summary: string
  takeaways: string[]
  completed: boolean
}

export interface LearnCourse {
  slug: string
  title: string
  level: string
  duration: string
  summary: string
  lessons: LearnLesson[]
  completed_count: number
  total_count: number
}

export interface DatasetSchemaField {
  name: string
  type: string
}

export interface DatasetQualityReport {
  coverage_pct: number
  missing_bars_count: number
  gap_intervals: Array<{ start: number; end: number; missing_bars: number }>
  zero_volume_bars: number
  outlier_spikes_count: number
  outlier_timestamps: number[]
  staleness_seconds: number
  last_updated_utc: string | null
  quality_badge: 'INSTITUTIONAL A+' | 'VERIFIED' | 'GAPS DETECTED' | 'STALE' | string
}

export interface DatasetSymbolMatch {
  symbol: string
  dataset_id: string
  dataset_name: string
  asset_class: string
  category: string
  provider: string
  byok_required: boolean
}

export interface OptionsChainRow {
  strike: number
  expiry: string
  spot: number
  call_ltp: number
  call_oi: number
  call_change_oi: number
  call_iv: number
  call_delta: number
  call_gamma: number
  call_theta: number
  call_vega: number
  put_ltp: number
  put_oi: number
  put_change_oi: number
  put_iv: number
  put_delta: number
  put_gamma: number
  put_theta: number
  put_vega: number
}

export interface DatasetSummary {
  id: string
  name: string
  provider: string
  asset_class: string
  category?: string
  resolutions: string[]
  history_span: string
  byok_required: boolean
  byok_badge: string
  description: string
  symbols: string[]
  schema_fields: DatasetSchemaField[]
  provider_configured: boolean
  provider_mode: string
  quality_badge?: string
  coverage_pct?: number
}

export interface DatasetPreviewResponse {
  dataset: DatasetSummary
  symbol: string
  timeframe: MarketTimeframe | string
  fallback: boolean
  bar_count: number
  bars: OHLCVBar[]
  quality?: DatasetQualityReport
  options_chain?: {
    spot: number
    expiry: string
    pcr_oi: number
    pcr_volume?: number
    rows: OptionsChainRow[]
  } | null
  fundamentals?: Record<string, string | number> | null
  futures_metrics?: {
    funding_rate_pct: number
    open_interest: number
    basis_bps: number
    series: Array<{ timestamp: number; funding_rate_pct: number; open_interest: number }>
  } | null
  sentiment?: {
    score: number
    regime: string
    headlines: Array<{ title: string; sentiment: string; score: number }>
  } | null
}

export interface StrategyReviewItem {
  id: string
  user_id: string
  stars: number
  review: string
  updated_at: string
}

export interface ChangelogRelease {
  version: string
  date: string
  categories: string[]
  entries: Array<{ category: string; text: string }>
}

export interface PublicStrategyItem {
  id: string
  author_id?: string | null
  author_name: string
  project_id?: string | null
  backtest_id?: string | null
  title: string
  summary: string
  market_preset: ProjectMarketPreset
  asset_class?: string
  symbol: string
  timeframe: MarketTimeframe | string
  sharpe?: number
  dsr_score?: number
  cagr?: number
  max_drawdown?: number
  trade_count?: number
  four_gate_verdict?: string
  qualified_leaderboard?: boolean
  avg_rating?: number
  rating_count?: number
  clone_count?: number
  metrics: Record<string, string | number>
  sparkline: number[]
  upvotes: number
  bookmarks: number
  created_at: string
  code?: string
  reviews?: StrategyReviewItem[]
}

export interface ForumReplyItem {
  id: string
  post_id: string
  author_id?: string | null
  author_name: string
  body: string
  is_accepted_answer: boolean
  upvotes: number
  created_at: string
}

export interface ForumPostItem {
  id: string
  author_id?: string | null
  author_name: string
  title: string
  body: string
  tags: string[]
  upvotes: number
  reply_count?: number
  has_accepted_answer?: boolean
  replies?: ForumReplyItem[]
  created_at: string
}

export interface ResearchCommentItem {
  id: string
  author_name: string
  body: string
  created_at: string
}

export interface ResearchPostItem {
  id: string
  author_id?: string | null
  author_name: string
  title: string
  summary: string
  body: string
  tags: string[]
  linked_backtest_id?: string | null
  linked_notebook_id?: string | null
  snapshot_metrics: Record<string, number>
  upvotes: number
  comments: ResearchCommentItem[]
  created_at: string
}

export interface LiveDeploymentSummary {
  deployment_id: string
  project_id?: string | null
  mode: 'LIVE' | 'PAPER' | string
  broker_id: string
  symbol: string
  timeframe: string
  status: string
  started_at?: string
  stopped_at?: string | null
  uptime_seconds?: number
  restart_count?: number
  last_error?: string
  baseline_backtest_id?: string | null
  unrealized_pnl?: number
  realized_pnl?: number
  created_at: string
  risk_level: 'low' | 'medium' | 'high'
}

export interface DeploymentExpectationPoint {
  timestamp: number
  actual_equity: number
  expected_equity: number
  upper_1sigma: number
  lower_1sigma: number
  upper_2sigma: number
  lower_2sigma: number
}

export interface DeploymentVsExpectationResponse {
  deployment_id: string
  baseline_backtest_id?: string | null
  symbol: string
  status: 'OUTPERFORMING' | 'WITHIN_BAND' | 'UNDERPERFORMING_DRIFT' | string
  actual_return_pct: number
  expected_return_pct: number
  drift_sigma: number
  sigma_band_1_value: number
  series: DeploymentExpectationPoint[]
}

export interface DeploymentLogItem {
  id: number
  deployment_id: string
  level: string
  message: string
  created_at: string
}

export interface LiveDeploymentSummaryDetail {
  deployment: LiveDeploymentSummary
  account: {
    currency: string
    initial_capital: number
    balance: number
    equity: number
    unrealized_pnl: number
    realized_pnl: number
    margin_used: number
    margin_available: number
  }
  equity_comparison: Array<{
    timestamp: number
    live_equity: number
    backtest_baseline: number
  }>
  pnl_distribution: Array<{ bucket: string; profit: number; loss: number }>
  objectives_kpis: Array<{
    id: string
    label: string
    value: string | number
    delta: string
    positive: boolean
    points: number[]
  }>
}

export interface LiveDeploymentOrderRow {
  order_id: string
  client_order_id: string
  symbol: string
  side: 'BUY' | 'SELL' | string
  order_type: string
  qty: number
  filled_qty: number
  fill_price?: number | null
  slippage_bps: number
  status: string
  created_at: string
}

export interface LiveDeploymentPortfolioResponse {
  deployment_id: string
  currency: string
  cash: number
  equity: number
  unrealized_pnl: number
  realized_pnl: number
  margin_utilization_pct: number
  holdings: Array<{
    symbol: string
    side: string
    qty: number
    avg_entry_price: number
    mark_price: number
    unrealized_pnl: number
    product: string
  }>
}

export interface LiveDeploymentRiskNewsResponse {
  deployment_id: string
  guardrails: {
    daily_loss_pct: number
    daily_loss_limit_pct: number
    daily_loss_used_ratio: number
    max_order_notional_pct: number
    notional_used_pct: number
    orders_per_sec: number
    ops_limit: number
    feed_stale: boolean
    reconciler_state: string
    reconciler_drifted: boolean
    kill_switch_halted: boolean
    kotak_session_state: string
    kotak_algo_id: string
    kotak_static_ip?: string | null
    kotak_reauth_due: boolean
    binance_ws_connected: boolean
  }
  news: Array<{
    id: string
    symbol: string
    headline: string
    source: string
    severity: 'LOW' | 'MEDIUM' | 'HIGH' | string
    published_at: string
    url: string
  }>
}

export type LoomAgentAction =
  | 'chat'
  | 'fix_traceback'
  | 'propose_diff'
  | 'run_backtest'
  | 'optimize'
  | 'create_notebook_cell'
  | 'deploy_paper'
  | 'prepare_live_draft'

export interface LoomAgentResponse {
  reply: string
  steps: Array<{ tool: string; status: string; detail: string }>
  live_blocked: boolean
  live_draft: {
    symbol: string
    timeframe: string
    requires_human_step_up: boolean
    auto_executed: boolean
  } | null
  original_code?: string | null
  proposed_code?: string | null
  proposed_diff?: string | null
  backtest_metrics?: Partial<BacktestMetrics> | null
  optimization_job_id?: string | null
  notebook_id?: string | null
  paper_run_id?: string | null
}

export type VisualIndicatorKind =
  | 'SMA'
  | 'EMA'
  | 'RSI'
  | 'ATR'
  | 'VWAP'
  | 'BB_UPPER'
  | 'BB_LOWER'
  | 'PRICE'

export type VisualConditionOperator =
  | 'cross_above'
  | 'cross_below'
  | 'gt'
  | 'gte'
  | 'lt'
  | 'lte'

export type VisualSizingMode =
  | 'fixed_pct'
  | 'risk_atr'
  | 'equal_weight'
  | 'fixed_units'

export interface VisualIndicatorSpec {
  id: string
  kind: VisualIndicatorKind
  period: number
  source: 'close' | 'open' | 'high' | 'low'
  std_dev: string
}

export interface VisualConditionSpec {
  left: string
  operator: VisualConditionOperator
  right: string
}

export interface VisualRuleGroupSpec {
  combinator: 'AND' | 'OR'
  conditions: VisualConditionSpec[]
}

export interface VisualExitSpec {
  stop_loss_pct: string | null
  take_profit_pct: string | null
  trailing_stop_pct: string | null
  exit_on_opposite_signal: boolean
  indicator_exit: VisualRuleGroupSpec | null
}

export interface VisualPositionSizingSpec {
  mode: VisualSizingMode
  allocation_pct: string
  risk_pct_per_trade: string
  atr_period: number
  atr_multiplier: string
  fixed_units: string
}

export interface VisualStrategySpec {
  name: string
  universe: string[]
  timeframe: MarketTimeframe | '4h'
  indicators: VisualIndicatorSpec[]
  entry_rules: VisualRuleGroupSpec
  exit_rules: VisualExitSpec
  position_sizing: VisualPositionSizingSpec
}

export interface VisualCompileResponse {
  class_name: string
  code: string
  ast_valid: boolean
  markers: Array<{
    line: number
    col: number
    endLine: number
    endCol: number
    severity: string
    message: string
  }>
  warmup_bars: number
  summary: string
}
