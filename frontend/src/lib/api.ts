import type {
  AiStrategistProgressEvent,
  AiStrategistRequest,
  AiStrategistResponse,
  AuthSessionResponse,
  AuthStatusResponse,
  AuthProvidersResponse,
  BacktestRunRequest,
  BacktestRunResponse,
  BlackScholesResult,
  BrokerCredentialSummary,
  DsrResult,
  EnvironmentMode,
  HealthResponse,
  ImpliedVolatilityResult,
  KillSwitchResponse,
  LiveBrokerOrderResult,
  LiveExecutionHealthResponse,
  LiveOrderCreateRequest,
  LiveStrategyRun,
  LiveStrategyStartRequest,
  MarketCandlesResponse,
  MarketProviderName,
  MarketTimeframe,
  NotificationConfigStatusResponse,
  NotificationListResponse,
  NotificationPreferencesResponse,
  NotificationTestResponse,
  PaperAccountSnapshot,
  PaperBrokerMode,
  PaperCurrency,
  PaperOrder,
  PaperOrderCreateRequest,
  PaperResetRequest,
  PaperStrategyRun,
  ProviderStatus,
  ReconciliationStatusResponse,
  RiskKillSwitchResponse,
  StepUpAction,
  StepUpResponse,
  SystemTelemetryResponse,
  VaultExportResponse,
  WorkspaceSnapshot,
  ManagedProject,
  ProjectFileRecord,
  ProjectFileVersion,
  ProjectMarketPreset,
  ProjectVisibility,
  SharedProjectResponse,
  ActivityEventItem,
  EditorValidationResponse,
  OrganizationSummary,
  BacktestRunSummary,
  BacktestRunDetail,
  BacktestCompareResponse,
  ParamRangeSpec,
  OptimizationMode,
  OptimizationObjective,
  OptimizationJobSummary,
  OptimizationJobDetail,
  NotebookCell,
  ResearchNotebook,
  ExecuteCellResponse,
  ResearchIdea,
  ResearchStage,
  PriorityLevel,
  ScorecardVerdict,
  SpawnIdeaResponse,
  SampleAlgorithm,
  LearnCourse,
  DatasetSummary,
  DatasetPreviewResponse,
  DatasetSymbolMatch,
  DeploymentLogItem,
  DeploymentVsExpectationResponse,
  PublicStrategyItem,
  ForumPostItem,
  ForumReplyItem,
  ResearchPostItem,
  ResearchCommentItem,
  LiveDeploymentSummary,
  LiveDeploymentSummaryDetail,
  LiveDeploymentOrderRow,
  LiveDeploymentPortfolioResponse,
  LiveDeploymentRiskNewsResponse,
  LoomAgentAction,
  LoomAgentResponse,
  AccountUser,
  AdminOverview,
  AdminUser,
  AdminAuditEvent,
  VisualCompileResponse,
  VisualStrategySpec,
} from './types'

export function resolveApiBaseUrl(): string {
  const configured = (process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000').replace(
    /\/+$/,
    '',
  )
  if (typeof window !== 'undefined') {
    const isLocalConfig = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(configured)
    if (isLocalConfig) {
      return ''
    }
  }
  return configured
}

export function resolveWsBaseUrl(): string {
  const configured = (process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000').replace(
    /\/+$/,
    '',
  )
  if (typeof window !== 'undefined') {
    const isLocalConfig = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(configured)
    if (isLocalConfig) {
      const host = window.location.hostname === 'localhost' ? '127.0.0.1' : window.location.hostname
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      return `${proto}//${host}:8000`
    }
  }
  return configured.replace(/^http/i, 'ws')
}

const SESSION_STORAGE_KEY = 'quantloom_session_jwt_v1'
const STEP_UP_HEADER = 'X-QuantLoom-Step-Up'

export function fetchProjects(filters?: {
  q?: string
  sort?: 'updated' | 'name' | 'sharpe'
  folder?: string
  tag?: string
  market?: string
}): Promise<ManagedProject[]> {
  const params = new URLSearchParams()
  if (filters?.q?.trim()) params.set('q', filters.q.trim())
  if (filters?.sort) params.set('sort', filters.sort)
  if (filters?.folder && filters.folder !== 'ALL') params.set('folder', filters.folder)
  if (filters?.tag?.trim()) params.set('tag', filters.tag.trim())
  if (filters?.market && filters.market !== 'ALL') params.set('market', filters.market)
  const qs = params.toString()
  return requestJson<ManagedProject[]>(qs ? `/api/projects?${qs}` : '/api/projects')
}

export function createProject(payload: {
  name: string
  description: string
  market_preset: ProjectMarketPreset
  folder?: string
  tags?: string[]
  visibility?: ProjectVisibility
  org_id?: string | null
}): Promise<ManagedProject> {
  return requestJson<ManagedProject>('/api/projects', { method: 'POST', body: JSON.stringify(payload) })
}

export function updateProject(
  projectId: string,
  payload: {
    name?: string
    description?: string
    market_preset?: ProjectMarketPreset
    folder?: string
    tags?: string[]
    visibility?: ProjectVisibility
  },
): Promise<ManagedProject> {
  return requestJson<ManagedProject>(`/api/projects/${encodeURIComponent(projectId)}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function cloneProject(projectId: string): Promise<ManagedProject> {
  return requestJson<ManagedProject>(`/api/projects/${encodeURIComponent(projectId)}/clone`, { method: 'POST' })
}

export function deleteProject(projectId: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(`/api/projects/${encodeURIComponent(projectId)}`, { method: 'DELETE' })
}

export function fetchSharedProject(shareToken: string): Promise<SharedProjectResponse> {
  return requestJson<SharedProjectResponse>(`/api/share/project/${encodeURIComponent(shareToken)}`)
}

export function cloneSharedProject(shareToken: string): Promise<ManagedProject> {
  return requestJson<ManagedProject>(`/api/share/project/${encodeURIComponent(shareToken)}/clone`, {
    method: 'POST',
  })
}

export function fetchProjectFiles(projectId: string): Promise<ProjectFileRecord[]> {
  return requestJson<ProjectFileRecord[]>(`/api/projects/${encodeURIComponent(projectId)}/files`)
}

export function saveProjectFile(
  projectId: string,
  file: ProjectFileRecord & { new_path?: string; commit_note?: string },
): Promise<ProjectFileRecord> {
  return requestJson<ProjectFileRecord>(`/api/projects/${encodeURIComponent(projectId)}/files`, { method: 'PUT', body: JSON.stringify(file) })
}

export function deleteProjectFile(projectId: string, path: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(
    `/api/projects/${encodeURIComponent(projectId)}/files?path=${encodeURIComponent(path)}`,
    { method: 'DELETE' },
  )
}

export function fetchProjectFileVersions(projectId: string, fileId: string): Promise<ProjectFileVersion[]> {
  return requestJson<ProjectFileVersion[]>(
    `/api/projects/${encodeURIComponent(projectId)}/files/${encodeURIComponent(fileId)}/versions`,
  )
}

export function restoreProjectFileVersion(
  projectId: string,
  fileId: string,
  versionId: string,
): Promise<ProjectFileRecord & { restored_from: number }> {
  return requestJson<ProjectFileRecord & { restored_from: number }>(
    `/api/projects/${encodeURIComponent(projectId)}/files/${encodeURIComponent(fileId)}/restore/${encodeURIComponent(versionId)}`,
    { method: 'POST' },
  )
}

export function validateEditorCode(code: string, path = 'strategy.py'): Promise<EditorValidationResponse> {
  return requestJson<EditorValidationResponse>('/api/editor/validate', {
    method: 'POST',
    body: JSON.stringify({ code, path }),
  })
}

export function fetchRecentActivity(limit = 30): Promise<ActivityEventItem[]> {
  return requestJson<ActivityEventItem[]>(`/api/activity/recent?limit=${limit}`)
}

export function fetchOnboardingChecklist(): Promise<{ steps: Record<string, boolean> }> {
  return requestJson<{ steps: Record<string, boolean> }>('/api/onboarding/checklist')
}

export function updateOnboardingChecklist(steps: Record<string, boolean>): Promise<{ steps: Record<string, boolean> }> {
  return requestJson<{ steps: Record<string, boolean> }>('/api/onboarding/checklist', { method: 'PATCH', body: JSON.stringify({ steps }) })
}

export function fetchOrganizations(): Promise<OrganizationSummary[]> {
  return requestJson<OrganizationSummary[]>('/api/orgs')
}

export function createOrganization(name: string): Promise<OrganizationSummary> {
  return requestJson<OrganizationSummary>('/api/orgs', { method: 'POST', body: JSON.stringify({ name }) })
}

export function fetchOrganization(orgId: string): Promise<OrganizationSummary> {
  return requestJson<OrganizationSummary>(`/api/orgs/${encodeURIComponent(orgId)}`)
}

export function updateOrganization(orgId: string, name: string): Promise<{ id: string; name: string }> {
  return requestJson(`/api/orgs/${encodeURIComponent(orgId)}`, { method: 'PATCH', body: JSON.stringify({ name }) })
}

export function deleteOrganization(orgId: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(`/api/orgs/${encodeURIComponent(orgId)}`, { method: 'DELETE' })
}

export interface OrganizationMember {
  user_id: string
  email: string
  full_name: string
  role: OrganizationSummary['role']
  joined_at: string
}

export function fetchOrganizationMembers(orgId: string): Promise<OrganizationMember[]> {
  return requestJson<OrganizationMember[]>(`/api/orgs/${encodeURIComponent(orgId)}/members`)
}

export function addOrganizationMember(orgId: string, email: string, role: 'ADMIN' | 'QUANT' | 'VIEWER') {
  return requestJson<OrganizationMember>(`/api/orgs/${encodeURIComponent(orgId)}/members`, { method: 'POST', body: JSON.stringify({ email, role }) })
}

export function changeOrganizationMemberRole(orgId: string, memberId: string, role: OrganizationSummary['role']) {
  return requestJson<{ user_id: string; role: OrganizationSummary['role'] }>(`/api/orgs/${encodeURIComponent(orgId)}/members/${encodeURIComponent(memberId)}`, { method: 'PATCH', body: JSON.stringify({ role }) })
}

export function removeOrganizationMember(orgId: string, memberId: string) {
  return requestJson<{ removed: boolean }>(`/api/orgs/${encodeURIComponent(orgId)}/members/${encodeURIComponent(memberId)}`, { method: 'DELETE' })
}

export function fetchResourceUsage(): Promise<Record<string, number | string | null>> {
  return requestJson<Record<string, number | string | null>>('/api/resources/usage')
}

export function cleanupResourceCache(): Promise<{ removed_entries: number; estimated_bytes_freed: number }> {
  return requestJson('/api/resources/cache/cleanup', { method: 'POST' })
}

class ApiRequestError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiRequestError'
    this.status = status
  }
}

export function getStoredSessionToken(): string {
  if (typeof window === 'undefined') return ''
  try {
    return window.sessionStorage.getItem(SESSION_STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

function setStoredSessionToken(token: string): void {
  if (typeof window === 'undefined') return
  try {
    if (token) {
      window.sessionStorage.setItem(SESSION_STORAGE_KEY, token)
    } else {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY)
    }
  } catch {
    // Ignore sessionStorage errors in restricted browser contexts
  }
}

function clearStoredSessionToken(): void {
  setStoredSessionToken('')
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const sessionToken = getStoredSessionToken()
  const mergedHeaders = new Headers(init?.headers)
  if (!mergedHeaders.has('Content-Type')) {
    mergedHeaders.set('Content-Type', 'application/json')
  }
  if (sessionToken && !mergedHeaders.has('Authorization')) {
    mergedHeaders.set('Authorization', `Bearer ${sessionToken}`)
  }

  const response = await fetch(`${resolveApiBaseUrl()}${path}`, {
    ...init,
    headers: mergedHeaders,
    cache: 'no-store',
    credentials: 'include',
  })

  if (!response.ok) {
    if (response.status === 401 && sessionToken) {
      clearStoredSessionToken()
    }
    let detail = `API ${response.status}: ${response.statusText}`
    try {
      const payload = (await response.json()) as {
        detail?: string | { code?: string; detail?: string }
      }
      if (typeof payload?.detail === 'string') detail = payload.detail
      else if (payload?.detail?.code === 'EMAIL_NOT_VERIFIED') {
        detail = 'Verify your email at /verify-email to use this feature.'
      } else if (payload?.detail?.detail) detail = payload.detail.detail
    } catch {
      // Ignore non-JSON error body
    }
    throw new ApiRequestError(response.status, detail)
  }

  return (await response.json()) as T
}

export function fetchAuthStatus(): Promise<AuthStatusResponse> {
  return requestJson<AuthStatusResponse>('/api/auth/status')
}

export function fetchCurrentUser(): Promise<AccountUser> {
  return requestJson<AccountUser>('/api/auth/me')
}

export function verifyEmailToken(token: string): Promise<{ verified: boolean }> {
  return requestJson<{ verified: boolean }>('/api/auth/verify-email', {
    method: 'POST',
    body: JSON.stringify({ token }),
  })
}

export function resendVerificationEmail(email: string): Promise<{ message: string }> {
  return requestJson<{ message: string }>('/api/auth/resend-verification', {
    method: 'POST',
    body: JSON.stringify({ email }),
  })
}

export function fetchAdminOverview(): Promise<AdminOverview> {
  return requestJson<AdminOverview>('/api/admin/overview')
}

export function fetchAdminUsers(query = ''): Promise<{ items: AdminUser[]; total: number }> {
  const params = new URLSearchParams({ limit: '100' })
  if (query.trim()) params.set('q', query.trim())
  return requestJson(`/api/admin/users?${params.toString()}`)
}

export function updateAdminUser(
  userId: string,
  update: Partial<Pick<AdminUser, 'email_verified' | 'is_active' | 'role' | 'is_global_admin'>>,
): Promise<AdminUser> {
  return requestJson<AdminUser>(`/api/admin/users/${encodeURIComponent(userId)}`, {
    method: 'PATCH',
    body: JSON.stringify(update),
  })
}

export function resendAdminVerification(userId: string): Promise<{ message: string }> {
  return requestJson(`/api/admin/users/${encodeURIComponent(userId)}/resend-verification`, {
    method: 'POST',
  })
}

export function fetchAdminAuditLogs(): Promise<{ items: AdminAuditEvent[]; total: number }> {
  return requestJson('/api/admin/audit-logs?limit=100')
}

export async function createAuthSession(
  apiToken = '',
  ttlSeconds?: number,
): Promise<AuthSessionResponse> {
  const headers: Record<string, string> = {}
  if (apiToken.trim()) {
    headers.Authorization = `Bearer ${apiToken.trim()}`
  }
  const res = await requestJson<AuthSessionResponse>('/api/auth/session', {
    method: 'POST',
    headers,
    body: JSON.stringify({
      api_token: apiToken.trim(),
      ttl_seconds: ttlSeconds ?? null,
    }),
  })
  setStoredSessionToken(res.access_token)
  return res
}

export async function revokeAuthSession(): Promise<void> {
  const token = getStoredSessionToken()
  if (!token) return
  try {
    await requestJson<{ revoked: boolean }>('/api/auth/session/revoke', {
      method: 'POST',
      body: JSON.stringify({ token }),
    })
  } finally {
    clearStoredSessionToken()
  }
}

export async function issueStepUpToken(
  action: StepUpAction,
  confirmPhrase = 'CONFIRM',
  bootstrapApiToken = '',
): Promise<StepUpResponse> {
  if (bootstrapApiToken.trim() || !getStoredSessionToken()) {
    await createAuthSession(bootstrapApiToken.trim())
  }
  return requestJson<StepUpResponse>('/api/auth/step-up', {
    method: 'POST',
    body: JSON.stringify({
      action,
      confirm_phrase: confirmPhrase,
    }),
  })
}

export function getQuotesWebSocketUrl(symbols: string[]): string {
  const wsBase = resolveWsBaseUrl().replace(/\/+$/, '')
  const params = new URLSearchParams({ symbols: symbols.join(',') })
  const token = getStoredSessionToken()
  if (token) params.set('token', token)
  return `${wsBase}/ws/quotes?${params.toString()}`
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/health')
}

export function fetchMarketProviders(): Promise<ProviderStatus[]> {
  return requestJson<ProviderStatus[]>('/api/v1/markets/providers')
}

export function fetchMarketCandles(
  symbol: string,
  timeframe: MarketTimeframe = '1h',
  provider: MarketProviderName = 'auto',
): Promise<MarketCandlesResponse> {
  const params = new URLSearchParams({
    symbol,
    timeframe,
    provider,
  })
  return requestJson<MarketCandlesResponse>(`/api/v1/markets/candles?${params.toString()}`)
}

export function fetchWorkspace(
  environment: EnvironmentMode,
  symbol: string,
): Promise<WorkspaceSnapshot> {
  return requestJson<WorkspaceSnapshot>(
    `/api/v1/workspace/${environment}?symbol=${encodeURIComponent(symbol)}`,
  )
}

export function resetKillSwitch(environment: EnvironmentMode): Promise<KillSwitchResponse> {
  return requestJson<KillSwitchResponse>(`/api/v1/kill-switch/reset/${environment}`, {
    method: 'POST',
  })
}

export function runBacktest(payload: BacktestRunRequest): Promise<BacktestRunResponse> {
  return requestJson<BacktestRunResponse>('/api/v1/backtest/run', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function fetchPaperAccount(): Promise<PaperAccountSnapshot> {
  return requestJson<PaperAccountSnapshot>('/api/v1/paper/account')
}

export function resetPaperAccount(payload: PaperResetRequest): Promise<PaperAccountSnapshot> {
  return requestJson<PaperAccountSnapshot>('/api/v1/paper/reset', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function switchPaperBrokerMode(
  brokerMode: PaperBrokerMode,
  currency?: PaperCurrency,
): Promise<PaperAccountSnapshot> {
  return requestJson<PaperAccountSnapshot>('/api/v1/paper/mode', {
    method: 'POST',
    body: JSON.stringify({ broker_mode: brokerMode, currency }),
  })
}

export function submitPaperOrder(payload: PaperOrderCreateRequest): Promise<PaperOrder> {
  return requestJson<PaperOrder>('/api/v1/paper/orders', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function cancelPaperOrder(
  orderId: string,
  apiKey = '',
  apiSecret = '',
): Promise<PaperOrder> {
  const qs = new URLSearchParams()
  if (apiKey) qs.set('api_key', apiKey)
  if (apiSecret) qs.set('api_secret', apiSecret)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson<PaperOrder>(`/api/v1/paper/orders/${encodeURIComponent(orderId)}${suffix}`, {
    method: 'DELETE',
  })
}

export function fetchPaperStrategies(): Promise<PaperStrategyRun[]> {
  return requestJson<PaperStrategyRun[]>('/api/v1/paper/strategies')
}

export function deployPaperStrategy(payload: {
  symbol: string
  timeframe: MarketTimeframe
  broker_mode: PaperBrokerMode
  code: string
  api_key?: string
  api_secret?: string
}): Promise<PaperStrategyRun> {
  return requestJson<PaperStrategyRun>('/api/v1/paper/strategies', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function pausePaperStrategy(runId: string): Promise<PaperStrategyRun> {
  return requestJson<PaperStrategyRun>(
    `/api/v1/paper/strategies/${encodeURIComponent(runId)}/pause`,
    { method: 'POST' },
  )
}

export function resumePaperStrategy(runId: string): Promise<PaperStrategyRun> {
  return requestJson<PaperStrategyRun>(
    `/api/v1/paper/strategies/${encodeURIComponent(runId)}/resume`,
    { method: 'POST' },
  )
}

export function stopPaperStrategy(runId: string): Promise<PaperStrategyRun> {
  return requestJson<PaperStrategyRun>(
    `/api/v1/paper/strategies/${encodeURIComponent(runId)}/stop`,
    { method: 'POST' },
  )
}

export function getStrategyLogsWebSocketUrl(runId: string): string {
  const wsBase = resolveWsBaseUrl().replace(/\/+$/, '')
  const token = getStoredSessionToken()
  const qs = token ? `?token=${encodeURIComponent(token)}` : ''
  return `${wsBase}/ws/logs/${encodeURIComponent(runId)}${qs}`
}

export function triggerRiskKillSwitch(
  payload: {
    reason: string
    flatten_positions?: boolean
    confirm_flatten?: boolean
    environment?: EnvironmentMode
  },
  stepUpToken?: string,
): Promise<RiskKillSwitchResponse> {
  const headers: Record<string, string> = {}
  if (stepUpToken) {
    headers[STEP_UP_HEADER] = stepUpToken
  }
  return requestJson<RiskKillSwitchResponse>('/api/v1/risk/kill-switch', {
    method: 'POST',
    headers,
    body: JSON.stringify(payload),
  })
}

export function flattenAllPositions(
  reason: string,
  stepUpToken: string,
): Promise<RiskKillSwitchResponse> {
  return requestJson<RiskKillSwitchResponse>('/api/v1/risk/flatten-all', {
    method: 'POST',
    headers: { [STEP_UP_HEADER]: stepUpToken },
    body: JSON.stringify({
      reason,
      flatten_positions: true,
      confirm_flatten: true,
      environment: 'live',
    }),
  })
}

export function resetRiskKillSwitch(): Promise<{
  halted: boolean
  message: string
  timestamp: string
}> {
  return requestJson<{ halted: boolean; message: string; timestamp: string }>(
    '/api/v1/risk/kill-switch/reset',
    { method: 'POST' },
  )
}

export function saveBrokerCredentials(
  payload: {
    broker_id: string
    environment: 'testnet' | 'live' | 'prod'
    api_key?: string
    api_secret?: string
    consumer_key?: string
    access_token?: string
    mobile_number?: string
    ucc?: string
    totp_secret?: string
    totp_code?: string
    mpin?: string
    whitelisted_static_ip?: string | null
    secondary_static_ip?: string | null
  },
  stepUpToken: string,
): Promise<BrokerCredentialSummary> {
  return requestJson<BrokerCredentialSummary>('/api/v1/brokers/credentials', {
    method: 'POST',
    headers: { [STEP_UP_HEADER]: stepUpToken },
    body: JSON.stringify(payload),
  })
}

export function exportVaultBackup(stepUpToken: string): Promise<VaultExportResponse> {
  return requestJson<VaultExportResponse>('/api/v1/vault/export', {
    method: 'POST',
    headers: { [STEP_UP_HEADER]: stepUpToken },
  })
}

export function placeLiveOrder(
  brokerId: string,
  payload: LiveOrderCreateRequest,
  stepUpToken: string,
): Promise<LiveBrokerOrderResult> {
  return requestJson<LiveBrokerOrderResult>(
    `/api/v1/brokers/${encodeURIComponent(brokerId)}/orders`,
    {
      method: 'POST',
      headers: { [STEP_UP_HEADER]: stepUpToken },
      body: JSON.stringify(payload),
    },
  )
}

export function startLiveStrategy(
  payload: LiveStrategyStartRequest,
  stepUpToken: string,
): Promise<LiveStrategyRun> {
  return requestJson<LiveStrategyRun>('/api/v1/live/strategies/start', {
    method: 'POST',
    headers: { [STEP_UP_HEADER]: stepUpToken },
    body: JSON.stringify(payload),
  })
}

export function fetchSystemTelemetry(refresh = false): Promise<SystemTelemetryResponse> {
  const qs = refresh ? '?refresh=true' : ''
  return requestJson<SystemTelemetryResponse>(`/api/v1/system/telemetry${qs}`)
}

export function fetchLiveExecutionHealth(): Promise<LiveExecutionHealthResponse> {
  return requestJson<LiveExecutionHealthResponse>('/api/execution/health')
}

export function fetchReconciliationStatus(): Promise<ReconciliationStatusResponse> {
  return requestJson<ReconciliationStatusResponse>('/api/execution/reconciliation/status')
}

export function syncExecutionReconciliation(
  stepUpToken: string,
): Promise<ReconciliationStatusResponse> {
  return requestJson<ReconciliationStatusResponse>('/api/execution/reconciliation/sync', {
    method: 'POST',
    headers: { [STEP_UP_HEADER]: stepUpToken },
  })
}

export function reauthKotakNeo(
  payload: { totp_code?: string; mpin?: string },
  stepUpToken: string,
): Promise<{ connected: boolean; message: string; public_ip?: string | null }> {
  return requestJson('/api/v1/brokers/kotak_neo/reauth', {
    method: 'POST',
    headers: { [STEP_UP_HEADER]: stepUpToken },
    body: JSON.stringify(payload),
  })
}

export function fetchNotificationConfig(): Promise<NotificationConfigStatusResponse> {
  return requestJson<NotificationConfigStatusResponse>('/api/notifications/config')
}

export function saveNotificationConfig(
  payload: {
    telegram_enabled: boolean
    webhook_enabled: boolean
    email_enabled?: boolean
    sms_enabled?: boolean
    telegram_bot_token?: string
    telegram_chat_id?: string
    webhook_url?: string
    webhook_kind?: string
    email_to?: string
    sms_to?: string
    sms_webhook_url?: string
    sms_api_key?: string
  },
  stepUpToken: string,
): Promise<NotificationConfigStatusResponse> {
  return requestJson<NotificationConfigStatusResponse>('/api/notifications/config', {
    method: 'PUT',
    headers: { [STEP_UP_HEADER]: stepUpToken },
    body: JSON.stringify(payload),
  })
}

export function fetchNotifications(category?: string): Promise<NotificationListResponse> {
  const qs = category ? `?category=${encodeURIComponent(category)}` : ''
  return requestJson<NotificationListResponse>(`/api/notifications${qs}`)
}

export function markNotificationRead(id: string): Promise<{ id: string; read_at: string }> {
  return requestJson(`/api/notifications/${encodeURIComponent(id)}/read`, { method: 'POST' })
}

export function markAllNotificationsRead(): Promise<{ marked_read: number }> {
  return requestJson('/api/notifications/read-all', { method: 'POST' })
}

export function fetchNotificationPreferences(): Promise<NotificationPreferencesResponse> {
  return requestJson<NotificationPreferencesResponse>('/api/notifications/preferences')
}

export function updateNotificationPreferences(
  payload: NotificationPreferencesResponse,
): Promise<NotificationPreferencesResponse> {
  return requestJson<NotificationPreferencesResponse>('/api/notifications/preferences', {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

export function triggerTestNotificationAlert(): Promise<NotificationTestResponse> {
  return requestJson<NotificationTestResponse>('/api/notifications/test-alert', { method: 'POST' })
}

export function sendTestNotification(): Promise<NotificationTestResponse> {
  return requestJson<NotificationTestResponse>('/api/notifications/test', {
    method: 'POST',
  })
}

export async function streamAiStrategist(
  payload: AiStrategistRequest,
  onProgress: (evt: AiStrategistProgressEvent) => void,
  signal?: AbortSignal,
): Promise<AiStrategistResponse> {
  const response = await fetch(`${resolveApiBaseUrl()}/api/v1/ai-strategist/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
    cache: 'no-store',
  })

  if (!response.ok || !response.body) {
    throw new Error(`AI Strategist API ${response.status}: ${response.statusText}`)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let finalResult: AiStrategistResponse | null = null

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    const chunks = buffer.split('\n\n')
    buffer = chunks.pop() ?? ''

    for (const chunk of chunks) {
      let eventName = 'message'
      const dataLines: string[] = []
      for (const line of chunk.split('\n')) {
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim()
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim())
        }
      }
      if (dataLines.length === 0) continue
      const parsed = JSON.parse(dataLines.join('\n')) as unknown
      if (eventName === 'progress') {
        onProgress(parsed as AiStrategistProgressEvent)
      } else if (eventName === 'result') {
        finalResult = parsed as AiStrategistResponse
      } else if (eventName === 'error') {
        const errPayload = parsed as { detail?: string }
        throw new Error(errPayload.detail || 'AI Strategist validation failed.')
      }
    }
  }

  if (!finalResult) {
    throw new Error('AI Strategist stream ended without a validation scorecard.')
  }
  return finalResult
}

export function fetchBacktestHistory(params?: {
  project_id?: string
  symbol?: string
  search?: string
  sort_by?: 'created_at' | 'sharpe' | 'max_drawdown'
  order?: 'asc' | 'desc'
  limit?: number
}): Promise<BacktestRunSummary[]> {
  const qs = new URLSearchParams()
  if (params?.project_id) qs.set('project_id', params.project_id)
  if (params?.symbol) qs.set('symbol', params.symbol)
  if (params?.search) qs.set('search', params.search)
  if (params?.sort_by) qs.set('sort_by', params.sort_by)
  if (params?.order) qs.set('order', params.order)
  if (params?.limit) qs.set('limit', String(params.limit))
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson<BacktestRunSummary[]>(`/api/backtests${suffix}`)
}

export function fetchProjectBacktests(projectId: string, limit = 100): Promise<BacktestRunSummary[]> {
  return requestJson<BacktestRunSummary[]>(
    `/api/projects/${encodeURIComponent(projectId)}/backtests?limit=${limit}`,
  )
}

export function fetchBacktestRun(runId: string, benchmark?: string): Promise<BacktestRunDetail> {
  const qs = benchmark ? `?benchmark=${encodeURIComponent(benchmark)}` : ''
  return requestJson<BacktestRunDetail>(`/api/backtests/${encodeURIComponent(runId)}${qs}`)
}

export function updateBacktestRun(
  runId: string,
  payload: { name?: string; notes?: string; benchmark_symbol?: string },
): Promise<BacktestRunDetail> {
  return requestJson<BacktestRunDetail>(`/api/backtests/${encodeURIComponent(runId)}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function deleteBacktestRun(runId: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(`/api/backtests/${encodeURIComponent(runId)}`, {
    method: 'DELETE',
  })
}

export function shareBacktestRun(
  runId: string,
  enabled?: boolean,
): Promise<{ id: string; is_shared: boolean; share_token: string | null }> {
  return requestJson(`/api/backtests/${encodeURIComponent(runId)}/share`, {
    method: 'POST',
    body: JSON.stringify(enabled === undefined ? {} : { enabled }),
  })
}

export function fetchSharedBacktest(shareToken: string): Promise<BacktestRunDetail> {
  return requestJson<BacktestRunDetail>(`/api/share/backtest/${encodeURIComponent(shareToken)}`)
}

export async function downloadBacktestTradesCsv(
  runId: string,
  filters?: { symbol?: string; side?: 'ALL' | 'LONG' | 'SHORT'; outcome?: 'all' | 'win' | 'loss' },
): Promise<void> {
  const sessionToken = getStoredSessionToken()
  const headers = new Headers()
  if (sessionToken) {
    headers.set('Authorization', `Bearer ${sessionToken}`)
  }
  const qs = new URLSearchParams({ format: 'csv' })
  if (filters?.symbol?.trim()) qs.set('symbol', filters.symbol.trim())
  if (filters?.side) qs.set('side', filters.side)
  if (filters?.outcome) qs.set('outcome', filters.outcome)
  const url = `${resolveApiBaseUrl()}/api/backtests/${encodeURIComponent(runId)}/trades/export?${qs.toString()}`
  const response = await fetch(url, { headers, cache: 'no-store', credentials: 'include' })
  if (!response.ok) {
    throw new ApiRequestError(response.status, `Trades CSV export failed (${response.status}).`)
  }
  const csvText = await response.text()
  const blobUrl = URL.createObjectURL(new Blob([csvText], { type: 'text/csv;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = blobUrl
  a.download = `quantloom-trades-${runId.slice(0, 8)}.csv`
  document.body.appendChild(a)
  a.click()
  a.remove()
  window.setTimeout(() => URL.revokeObjectURL(blobUrl), 10000)
}

export function compareBacktestRuns(runIds: string[]): Promise<BacktestCompareResponse> {
  return requestJson<BacktestCompareResponse>('/api/backtests/compare', {
    method: 'POST',
    body: JSON.stringify({ run_ids: runIds }),
  })
}

export async function downloadBacktestReport(
  runId: string,
  format: 'html' | 'pdf',
  theme: 'light' | 'dark' | 'print' = 'light',
): Promise<void> {
  const sessionToken = getStoredSessionToken()
  const headers = new Headers()
  if (sessionToken) {
    headers.set('Authorization', `Bearer ${sessionToken}`)
  }
  const effectiveTheme = format === 'pdf' ? 'print' : theme
  const url = `${resolveApiBaseUrl()}/api/backtests/${encodeURIComponent(runId)}/report?format=${format}&theme=${effectiveTheme}`
  const response = await fetch(url, {
    headers,
    cache: 'no-store',
    credentials: 'include',
  })
  if (!response.ok) {
    throw new ApiRequestError(response.status, `Report export failed (${response.status}).`)
  }
  const htmlText = await response.text()
  const blob = new Blob([htmlText], { type: 'text/html;charset=utf-8' })
  const blobUrl = URL.createObjectURL(blob)
  if (format === 'pdf') {
    const popup = window.open(blobUrl, '_blank', 'noopener,noreferrer')
    if (!popup) {
      const a = document.createElement('a')
      a.href = blobUrl
      a.download = `quantloom-report-${runId.slice(0, 8)}-print.html`
      a.click()
    }
    window.setTimeout(() => URL.revokeObjectURL(blobUrl), 30000)
    return
  }
  const a = document.createElement('a')
  a.href = blobUrl
  a.download = `quantloom-report-${runId.slice(0, 8)}.html`
  document.body.appendChild(a)
  a.click()
  a.remove()
  window.setTimeout(() => URL.revokeObjectURL(blobUrl), 10000)
}

export function createOptimizationJob(payload: {
  project_id?: string | null
  symbol: string
  timeframe: MarketTimeframe
  provider?: MarketProviderName
  mode: OptimizationMode
  objective: OptimizationObjective
  param_space: ParamRangeSpec[]
  max_trials: number
  population_size?: number
  generations?: number
  crossover_rate?: number
  mutation_rate?: number
  elitism?: number
  max_concurrency?: number
  seed?: number
  initial_capital: number
  slippage_bps: number
  commission_model: BacktestRunRequest['commission_model']
  commission_pct: number
  code: string
  limit?: number
}): Promise<OptimizationJobSummary> {
  return requestJson<OptimizationJobSummary>('/api/optimizations', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function fetchOptimizationJobs(projectId?: string): Promise<OptimizationJobSummary[]> {
  const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''
  return requestJson<OptimizationJobSummary[]>(`/api/optimizations${qs}`)
}

export function fetchOptimizationJob(jobId: string): Promise<OptimizationJobDetail> {
  return requestJson<OptimizationJobDetail>(`/api/optimizations/${encodeURIComponent(jobId)}`)
}

export function cancelOptimizationJob(jobId: string): Promise<OptimizationJobSummary> {
  return requestJson<OptimizationJobSummary>(`/api/optimizations/${encodeURIComponent(jobId)}/cancel`, {
    method: 'POST',
  })
}

export function getOptimizationWebSocketUrl(jobId: string): string {
  const wsBase = resolveApiBaseUrl().replace(/^http/i, 'ws').replace(/\/+$/, '')
  const token = getStoredSessionToken()
  const qs = token ? `?token=${encodeURIComponent(token)}` : ''
  return `${wsBase}/ws/optimizations/${encodeURIComponent(jobId)}${qs}`
}

export function fetchProjectNotebooks(projectId: string): Promise<ResearchNotebook[]> {
  return requestJson<ResearchNotebook[]>(`/api/notebooks?project_id=${encodeURIComponent(projectId)}`)
}

export function createNotebook(projectId: string, title: string): Promise<ResearchNotebook> {
  return requestJson<ResearchNotebook>('/api/notebooks', {
    method: 'POST',
    body: JSON.stringify({ project_id: projectId, title }),
  })
}

export function updateNotebook(
  notebookId: string,
  payload: { title?: string; cells?: NotebookCell[] },
): Promise<ResearchNotebook> {
  return requestJson<ResearchNotebook>(`/api/notebooks/${encodeURIComponent(notebookId)}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function executeNotebookCell(
  notebookId: string,
  payload: {
    cell_id: string
    code: string
    symbol?: string
    timeframe?: MarketTimeframe
    source?: MarketProviderName | 'synthetic'
    limit?: number
  },
): Promise<ExecuteCellResponse> {
  return requestJson<ExecuteCellResponse>(
    `/api/notebooks/${encodeURIComponent(notebookId)}/execute-cell`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export function restartNotebookKernel(
  notebookId: string,
): Promise<{ restarted: boolean; notebook: ResearchNotebook }> {
  return requestJson(`/api/notebooks/${encodeURIComponent(notebookId)}/restart`, {
    method: 'POST',
  })
}

export function importNotebookIpynb(
  notebookId: string,
  ipynb: Record<string, unknown>,
  title?: string,
): Promise<ResearchNotebook> {
  return requestJson<ResearchNotebook>(
    `/api/notebooks/${encodeURIComponent(notebookId)}/import-ipynb`,
    {
      method: 'POST',
      body: JSON.stringify({ ipynb, title }),
    },
  )
}

export function exportNotebookIpynb(notebookId: string): Promise<Record<string, unknown>> {
  return requestJson<Record<string, unknown>>(
    `/api/notebooks/${encodeURIComponent(notebookId)}/export-ipynb`,
  )
}

export function publishNotebookAsResearchPost(
  notebookId: string,
  payload: {
    title?: string
    summary?: string
    tags?: string[]
    linked_backtest_id?: string | null
  },
): Promise<ResearchPostItem> {
  return requestJson<ResearchPostItem>(
    `/api/notebooks/${encodeURIComponent(notebookId)}/publish`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export function fetchPipelineIdeas(params?: {
  stage?: ResearchStage
  asset_class?: ProjectMarketPreset
  search?: string
}): Promise<ResearchIdea[]> {
  const qs = new URLSearchParams()
  if (params?.stage) qs.set('stage', params.stage)
  if (params?.asset_class) qs.set('asset_class', params.asset_class)
  if (params?.search) qs.set('search', params.search)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson<ResearchIdea[]>(`/api/pipeline/ideas${suffix}`)
}

export function createPipelineIdea(payload: {
  title: string
  hypothesis?: string
  asset_class?: ProjectMarketPreset
  stage?: ResearchStage
  priority?: PriorityLevel
  scorecard_verdict?: ScorecardVerdict | null
  notes?: string
}): Promise<ResearchIdea> {
  return requestJson<ResearchIdea>('/api/pipeline/ideas', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updatePipelineIdea(
  ideaId: string,
  payload: {
    title?: string
    hypothesis?: string
    asset_class?: ProjectMarketPreset
    stage?: ResearchStage
    priority?: PriorityLevel
    scorecard_verdict?: ScorecardVerdict | null
    notes?: string
  },
): Promise<ResearchIdea> {
  return requestJson<ResearchIdea>(`/api/pipeline/ideas/${encodeURIComponent(ideaId)}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function deletePipelineIdea(ideaId: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(`/api/pipeline/ideas/${encodeURIComponent(ideaId)}`, {
    method: 'DELETE',
  })
}

export function spawnIdeaWorkspace(ideaId: string): Promise<SpawnIdeaResponse> {
  return requestJson<SpawnIdeaResponse>(`/api/pipeline/ideas/${encodeURIComponent(ideaId)}/spawn`, {
    method: 'POST',
  })
}

export function fetchSamples(params?: {
  market?: ProjectMarketPreset
  search?: string
}): Promise<SampleAlgorithm[]> {
  const qs = new URLSearchParams()
  if (params?.market) qs.set('market', params.market)
  if (params?.search) qs.set('search', params.search)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson<SampleAlgorithm[]>(`/api/samples${suffix}`)
}

export function cloneSampleToProject(slug: string): Promise<{
  project_id: string
  name: string
  market_preset: ProjectMarketPreset
  sample_slug: string
}> {
  return requestJson(`/api/samples/${encodeURIComponent(slug)}/clone`, {
    method: 'POST',
  })
}

export function fetchLearnCourses(): Promise<LearnCourse[]> {
  return requestJson<LearnCourse[]>('/api/learn/courses')
}

export function toggleLearnLessonProgress(payload: {
  course_slug: string
  lesson_slug: string
  completed: boolean
}): Promise<{ course_slug: string; lesson_slug: string; completed: boolean }> {
  return requestJson('/api/learn/progress', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function fetchDatasets(params?: {
  asset_class?: string
  category?: string
  provider?: string
}): Promise<DatasetSummary[]> {
  const qs = new URLSearchParams()
  if (params?.asset_class) qs.set('asset_class', params.asset_class)
  if (params?.category) qs.set('category', params.category)
  if (params?.provider) qs.set('provider', params.provider)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson<DatasetSummary[]>(`/api/datasets${suffix}`)
}

export function searchDatasetSymbols(
  q: string,
  assetClass?: string,
): Promise<DatasetSymbolMatch[]> {
  const qs = new URLSearchParams({ q })
  if (assetClass) qs.set('asset_class', assetClass)
  return requestJson<DatasetSymbolMatch[]>(`/api/datasets/symbols/search?${qs.toString()}`)
}

export function previewDataset(
  datasetId: string,
  params?: { symbol?: string; timeframe?: MarketTimeframe; limit?: number },
): Promise<DatasetPreviewResponse> {
  const qs = new URLSearchParams()
  if (params?.symbol) qs.set('symbol', params.symbol)
  if (params?.timeframe) qs.set('timeframe', params.timeframe)
  if (params?.limit) qs.set('limit', String(params.limit))
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson<DatasetPreviewResponse>(
    `/api/datasets/${encodeURIComponent(datasetId)}/preview${suffix}`,
  )
}

export function getDatasetExportUrl(
  datasetId: string,
  format: 'csv' | 'json' | 'parquet',
  symbol: string,
  timeframe: string,
): string {
  const qs = new URLSearchParams({ format, symbol, timeframe, limit: '300' })
  return `${resolveApiBaseUrl()}/api/datasets/${encodeURIComponent(datasetId)}/export?${qs.toString()}`
}

export function fetchPublicStrategies(params?: {
  market?: ProjectMarketPreset
  search?: string
  sort_by?: 'upvotes' | 'recent' | 'sharpe' | 'dsr' | 'rating' | 'clones'
}): Promise<PublicStrategyItem[]> {
  const qs = new URLSearchParams()
  if (params?.market) qs.set('market', params.market)
  if (params?.search) qs.set('search', params.search)
  if (params?.sort_by) qs.set('sort_by', params.sort_by)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson<PublicStrategyItem[]>(`/api/community/strategies${suffix}`)
}

export function fetchLeaderboard(params?: {
  sort?: 'dsr' | 'sharpe' | 'rating' | 'clones'
  asset_class?: string
  min_trades?: number
}): Promise<PublicStrategyItem[]> {
  const qs = new URLSearchParams()
  if (params?.sort) qs.set('sort', params.sort)
  if (params?.asset_class) qs.set('asset_class', params.asset_class)
  if (params?.min_trades) qs.set('min_trades', String(params.min_trades))
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson<PublicStrategyItem[]>(`/api/community/leaderboard${suffix}`)
}

export function ratePublicStrategy(
  id: string,
  payload: { stars: number; review: string },
): Promise<{ strategy_id: string; stars: number; avg_rating: number; rating_count: number }> {
  return requestJson(`/api/community/strategies/${encodeURIComponent(id)}/rate`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function fetchPublicChangelog(
  category?: string,
): Promise<{
  releases: Array<{
    version: string
    date: string
    categories: string[]
    entries: Array<{ category: string; text: string }>
  }>
}> {
  const qs = category && category !== 'All' ? `?category=${encodeURIComponent(category)}` : ''
  return requestJson(`/api/public/changelog${qs}`)
}

export function fetchPublicStrategy(id: string): Promise<PublicStrategyItem> {
  return requestJson<PublicStrategyItem>(`/api/community/strategies/${encodeURIComponent(id)}`)
}

export function publishPublicStrategy(payload: {
  title: string
  summary?: string
  market_preset?: ProjectMarketPreset
  symbol: string
  timeframe?: MarketTimeframe
  code: string
  backtest_run_id?: string | null
  metrics?: Record<string, string | number>
  sparkline?: number[]
  verdict?: 'PAPER-READY' | 'REJECTED' | null
}): Promise<PublicStrategyItem> {
  return requestJson<PublicStrategyItem>('/api/community/strategies', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function votePublicStrategy(
  id: string,
  action: 'upvote' | 'bookmark' = 'upvote',
): Promise<{ id: string; upvotes: number; bookmarks: number }> {
  return requestJson(`/api/community/strategies/${encodeURIComponent(id)}/vote`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
}

export function clonePublicStrategy(
  id: string,
): Promise<{ project_id: string; strategy_id: string; name: string }> {
  return requestJson(`/api/community/strategies/${encodeURIComponent(id)}/clone`, {
    method: 'POST',
  })
}

export function fetchForumPosts(params?: {
  tag?: string
  search?: string
}): Promise<ForumPostItem[]> {
  const qs = new URLSearchParams()
  if (params?.tag) qs.set('tag', params.tag)
  if (params?.search) qs.set('search', params.search)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson<ForumPostItem[]>(`/api/community/forum${suffix}`)
}

export function createForumPost(payload: {
  title: string
  body: string
  tags: string[]
}): Promise<ForumPostItem> {
  return requestJson<ForumPostItem>('/api/community/forum', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function fetchForumPost(postId: string): Promise<ForumPostItem> {
  return requestJson<ForumPostItem>(`/api/community/forum/${encodeURIComponent(postId)}`)
}

export function addForumReply(postId: string, body: string): Promise<ForumReplyItem> {
  return requestJson<ForumReplyItem>(
    `/api/community/forum/${encodeURIComponent(postId)}/replies`,
    {
      method: 'POST',
      body: JSON.stringify({ body }),
    },
  )
}

export function acceptForumReply(
  postId: string,
  replyId: string,
): Promise<{ reply_id: string; is_accepted_answer: boolean }> {
  return requestJson(
    `/api/community/forum/${encodeURIComponent(postId)}/replies/${encodeURIComponent(replyId)}/accept`,
    { method: 'POST' },
  )
}

export function upvoteForumPost(postId: string): Promise<{ id: string; upvotes: number }> {
  return requestJson(`/api/community/forum/${encodeURIComponent(postId)}/upvote`, {
    method: 'POST',
  })
}

export function upvoteForumReply(
  postId: string,
  replyId: string,
): Promise<{ id: string; upvotes: number }> {
  return requestJson(
    `/api/community/forum/${encodeURIComponent(postId)}/replies/${encodeURIComponent(replyId)}/upvote`,
    { method: 'POST' },
  )
}

export function fetchResearchPosts(params?: {
  tag?: string
  search?: string
}): Promise<ResearchPostItem[]> {
  const qs = new URLSearchParams()
  if (params?.tag) qs.set('tag', params.tag)
  if (params?.search) qs.set('search', params.search)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson<ResearchPostItem[]>(`/api/community/research${suffix}`)
}

export function createResearchPost(payload: {
  title: string
  summary?: string
  body: string
  tags: string[]
  linked_backtest_id?: string | null
  linked_notebook_id?: string | null
}): Promise<ResearchPostItem> {
  return requestJson<ResearchPostItem>('/api/community/research', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function addResearchComment(postId: string, body: string): Promise<ResearchCommentItem> {
  return requestJson<ResearchCommentItem>(
    `/api/community/research/${encodeURIComponent(postId)}/comments`,
    {
      method: 'POST',
      body: JSON.stringify({ body }),
    },
  )
}

export function upvoteResearchPost(postId: string): Promise<{ id: string; upvotes: number }> {
  return requestJson(`/api/community/research/${encodeURIComponent(postId)}/upvote`, {
    method: 'POST',
  })
}

export function fetchLiveDeployments(): Promise<LiveDeploymentSummary[]> {
  return requestJson<LiveDeploymentSummary[]>('/api/live/deployments')
}

export function fetchLiveDeploymentSummary(
  deploymentId: string,
): Promise<LiveDeploymentSummaryDetail> {
  return requestJson<LiveDeploymentSummaryDetail>(
    `/api/live/deployments/${encodeURIComponent(deploymentId)}/summary`,
  )
}

export function fetchLiveDeploymentOrders(
  deploymentId: string,
): Promise<LiveDeploymentOrderRow[]> {
  return requestJson<LiveDeploymentOrderRow[]>(
    `/api/live/deployments/${encodeURIComponent(deploymentId)}/orders`,
  )
}

export function cancelLiveDeploymentOrder(
  deploymentId: string,
  orderId: string,
  symbol?: string,
  stepUpToken?: string,
): Promise<{ cancelled: boolean; order_id: string; status: string }> {
  const headers: Record<string, string> = {}
  if (stepUpToken) headers[STEP_UP_HEADER] = stepUpToken
  return requestJson(
    `/api/live/deployments/${encodeURIComponent(deploymentId)}/orders/${encodeURIComponent(orderId)}/cancel`,
    {
      method: 'POST',
      headers,
      body: JSON.stringify({ symbol }),
    },
  )
}

export function fetchLiveDeploymentPortfolio(
  deploymentId: string,
): Promise<LiveDeploymentPortfolioResponse> {
  return requestJson<LiveDeploymentPortfolioResponse>(
    `/api/live/deployments/${encodeURIComponent(deploymentId)}/portfolio`,
  )
}

export function fetchLiveDeploymentRiskNews(
  deploymentId: string,
): Promise<LiveDeploymentRiskNewsResponse> {
  return requestJson<LiveDeploymentRiskNewsResponse>(
    `/api/live/deployments/${encodeURIComponent(deploymentId)}/risk-news`,
  )
}

export function stopLiveStrategyRun(runId: string): Promise<LiveStrategyRun> {
  return requestJson<LiveStrategyRun>(
    `/api/v1/live/strategies/${encodeURIComponent(runId)}/stop`,
    { method: 'POST' },
  )
}

export function createSupervisedDeployment(
  payload: {
    project_id?: string | null
    broker: string
    mode: 'PAPER' | 'LIVE'
    symbol: string
    timeframe: MarketTimeframe
    baseline_backtest_id?: string | null
    code?: string
  },
  stepUpToken?: string,
): Promise<LiveDeploymentSummary> {
  const headers: Record<string, string> = {}
  if (stepUpToken) headers[STEP_UP_HEADER] = stepUpToken
  return requestJson<LiveDeploymentSummary>('/api/live/deployments', {
    method: 'POST',
    headers,
    body: JSON.stringify(payload),
  })
}

export function stopSupervisedDeployment(
  deploymentId: string,
  reason = 'Operator stop',
  stepUpToken?: string,
): Promise<LiveDeploymentSummary> {
  const headers: Record<string, string> = {}
  if (stepUpToken) headers[STEP_UP_HEADER] = stepUpToken
  return requestJson<LiveDeploymentSummary>(
    `/api/live/deployments/${encodeURIComponent(deploymentId)}/stop`,
    { method: 'POST', headers, body: JSON.stringify({ reason }) },
  )
}

export function liquidateSupervisedDeployment(
  deploymentId: string,
  reason = 'Per-deployment liquidate',
  stepUpToken?: string,
): Promise<LiveDeploymentSummary> {
  const headers: Record<string, string> = {}
  if (stepUpToken) headers[STEP_UP_HEADER] = stepUpToken
  return requestJson<LiveDeploymentSummary>(
    `/api/live/deployments/${encodeURIComponent(deploymentId)}/liquidate`,
    { method: 'POST', headers, body: JSON.stringify({ reason }) },
  )
}

export function fetchDeploymentVsExpectation(
  deploymentId: string,
): Promise<DeploymentVsExpectationResponse> {
  return requestJson<DeploymentVsExpectationResponse>(
    `/api/live/deployments/${encodeURIComponent(deploymentId)}/vs-expectation`,
  )
}

export function fetchDeploymentLogs(
  deploymentId: string,
  params?: { q?: string; level?: string; limit?: number },
): Promise<DeploymentLogItem[]> {
  const qs = new URLSearchParams()
  if (params?.q) qs.set('q', params.q)
  if (params?.level) qs.set('level', params.level)
  if (params?.limit) qs.set('limit', String(params.limit))
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson<DeploymentLogItem[]>(
    `/api/live/deployments/${encodeURIComponent(deploymentId)}/logs${suffix}`,
  )
}

export function runLoomAgent(payload: {
  project_id?: string | null
  action: LoomAgentAction
  prompt?: string
  code?: string
  symbol?: string
  timeframe?: MarketTimeframe
  traceback_text?: string
  provider?: 'offline' | 'gemini' | 'openrouter' | 'ollama'
}): Promise<LoomAgentResponse> {
  return requestJson<LoomAgentResponse>('/api/ai/loom-agent/run', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function fetchOAuthProviders(): Promise<AuthProvidersResponse> {
  return requestJson<AuthProvidersResponse>('/api/v1/auth/providers')
}

export function devMockLogin(): Promise<{
  access_token: string
  token_type: string
  user: AccountUser
}> {
  return requestJson('/api/v1/auth/dev-login', {
    method: 'POST',
    body: JSON.stringify({ issue_cli_token: false }),
  })
}

export function fetchV1CurrentUser(): Promise<{ user: AccountUser }> {
  return requestJson<{ user: AccountUser }>('/api/v1/auth/me')
}

export function oauthLogout(): Promise<{ logged_out: boolean }> {
  return requestJson<{ logged_out: boolean }>('/api/v1/auth/logout', { method: 'POST' })
}

export function calculateDsr(payload: {
  returns: number[]
  n_trials?: number
  trial_sharpe_variance?: number | null
  periods_per_year?: number
}): Promise<DsrResult> {
  return requestJson<DsrResult>('/api/v1/quant/dsr', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function calculateOptionsGreeks(payload: {
  option_type: 'call' | 'put'
  spot: number
  strike: number
  rate: number
  dividend_yield?: number
  volatility: number
  days_to_expiry: number
}): Promise<BlackScholesResult> {
  return requestJson<BlackScholesResult>('/api/v1/quant/options/greeks', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function calculateOptionsIv(payload: {
  option_type: 'call' | 'put'
  market_price: number
  spot: number
  strike: number
  rate: number
  dividend_yield?: number
  days_to_expiry: number
}): Promise<ImpliedVolatilityResult> {
  return requestJson<ImpliedVolatilityResult>('/api/v1/quant/options/iv', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function compileVisualBlocks(
  payload: VisualStrategySpec,
): Promise<VisualCompileResponse> {
  return requestJson<VisualCompileResponse>(
    '/api/v1/strategies/compile-blocks',
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}
