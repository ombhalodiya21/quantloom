'use client'

import { useEffect, useState } from 'react'
import {
  Bell,
  CheckCircle2,
  Download,
  Eye,
  EyeOff,
  KeyRound,
  RefreshCw,
  Save,
  Send,
  ShieldCheck,
  Trash2,
} from 'lucide-react'
import { StepUpConfirmModal } from '@/components/StepUpConfirmModal'
import { TopNav } from '@/components/TopNav'
import {
  exportVaultBackup,
  fetchAuthStatus,
  fetchLiveExecutionHealth,
  fetchNotificationConfig,
  reauthKotakNeo,
  revokeAuthSession,
  saveBrokerCredentials,
  saveNotificationConfig,
  sendTestNotification,
} from '@/lib/api'
import type {
  EnvironmentMode,
  LiveExecutionHealthResponse,
  NotificationConfigStatusResponse,
  StepUpAction,
} from '@/lib/types'

interface BrokerConfig {
  id: string
  name: string
  role: string
  apiKey: string
  apiSecret: string
  endpoint: string
}

const BYOK_STORAGE_KEY = 'quantloom_byok_brokers_v1'

const DEFAULT_BROKERS: BrokerConfig[] = [
  {
    id: 'alpaca',
    name: 'Alpaca Markets',
    role: 'US Equities & Paper Execution',
    apiKey: '',
    apiSecret: '',
    endpoint: 'https://paper-api.alpaca.markets',
  },
  {
    id: 'ibkr',
    name: 'Interactive Brokers Client Portal',
    role: 'Multi-Asset Institutional Gateway',
    apiKey: '',
    apiSecret: '',
    endpoint: 'https://localhost:5000/v1/api',
  },
  {
    id: 'finnhub',
    name: 'Finnhub Global Markets',
    role: 'Global Equities & Forex Real-Time Quotes (50 WS Free Tier)',
    apiKey: '',
    apiSecret: '',
    endpoint: 'https://finnhub.io/api/v1',
  },
  {
    id: 'kotak_neo',
    name: 'Kotak Neo (India NSE / BSE / NFO)',
    role: 'Indian Equity & Derivatives Quotes and Snapshots',
    apiKey: '',
    apiSecret: '',
    endpoint: 'https://gw-napi.kotaksecurities.com',
  },
  {
    id: 'binance',
    name: 'Binance Spot & Futures',
    role: '24/7 Crypto Execution (Public Market Stream Needs No Key)',
    apiKey: '',
    apiSecret: '',
    endpoint: 'https://api.binance.com/api/v3',
  },
  {
    id: 'binance_testnet',
    name: 'Binance Spot Testnet',
    role: 'Crypto Paper Trading Sandbox (REST + WS Testnet)',
    apiKey: '',
    apiSecret: '',
    endpoint: 'https://testnet.binance.vision',
  },
]

interface PendingModalState {
  action: StepUpAction
  title: string
  description: string
  confirmLabel: string
  broker?: BrokerConfig
}

export default function BrokerSettingsPage() {
  const [environment, setEnvironment] = useState<EnvironmentMode>('paper')
  const [brokers, setBrokers] = useState<BrokerConfig[]>(DEFAULT_BROKERS)
  const [revealed, setRevealed] = useState<Record<string, boolean>>({})
  const [statusMessage, setStatusMessage] = useState('')
  const [vaultKeyCount, setVaultKeyCount] = useState<number>(1)
  const [dbDialect, setDbDialect] = useState<string>('sqlite')
  const [pendingStepUp, setPendingStepUp] = useState<PendingModalState | null>(null)
  const [execHealth, setExecHealth] = useState<LiveExecutionHealthResponse | null>(null)
  const [kotakStaticIp, setKotakStaticIp] = useState('')
  const [kotakAlgoId, setKotakAlgoId] = useState('QL-ALGO-01')
  const [kotakMppPct, setKotakMppPct] = useState('1.5')
  const [kotakMisCutoff, setKotakMisCutoff] = useState('15:10')
  const [kotakTotp, setKotakTotp] = useState('')
  const [kotakMpin, setKotakMpin] = useState('')
  const [notifStatus, setNotifStatus] = useState<NotificationConfigStatusResponse | null>(null)
  const [tgEnabled, setTgEnabled] = useState(false)
  const [whEnabled, setWhEnabled] = useState(false)
  const [tgBotToken, setTgBotToken] = useState('')
  const [tgChatId, setTgChatId] = useState('')
  const [whUrl, setWhUrl] = useState('')
  const [testingAlert, setTestingAlert] = useState(false)

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(BYOK_STORAGE_KEY)
      if (raw) {
        const parsed = JSON.parse(raw) as Record<string, { endpoint?: string }>
        setBrokers((prev) =>
          prev.map((broker) => ({
            ...broker,
            endpoint: parsed[broker.id]?.endpoint ?? broker.endpoint,
          })),
        )
      }
    } catch {
      // Ignore invalid local storage payload
    }

    fetchAuthStatus()
      .then((info) => {
        setVaultKeyCount(info.vault_key_count)
        setDbDialect(info.database_dialect)
      })
      .catch(() => {
        // Offline / client-only fallback
      })
    fetchLiveExecutionHealth()
      .then((h) => {
        setExecHealth(h)
        if (h.kotak_algo_id) setKotakAlgoId(h.kotak_algo_id)
        if (h.kotak_verified_ip) setKotakStaticIp(h.kotak_verified_ip)
      })
      .catch(() => {})
    fetchNotificationConfig()
      .then((cfg) => {
        setNotifStatus(cfg)
        setTgEnabled(cfg.telegram_enabled)
        setWhEnabled(cfg.webhook_enabled)
      })
      .catch(() => {})
  }, [])

  const updateBrokerField = (
    id: string,
    field: 'apiKey' | 'apiSecret' | 'endpoint',
    value: string,
  ) => {
    setBrokers((prev) =>
      prev.map((broker) => (broker.id === id ? { ...broker, [field]: value } : broker)),
    )
  }

  const persistBrokersLocally = (nextList: BrokerConfig[], msg: string) => {
    const endpointMap: Record<string, { endpoint: string }> = {}
    for (const broker of nextList) {
      endpointMap[broker.id] = {
        endpoint: broker.endpoint.trim(),
      }
    }
    try {
      window.localStorage.setItem(BYOK_STORAGE_KEY, JSON.stringify(endpointMap))
      setStatusMessage(msg)
    } catch {
      setStatusMessage('Unable to write endpoint settings to browser storage.')
    }
  }

  const handleSaveBroker = (broker: BrokerConfig) => {
    persistBrokersLocally(brokers, `Saved local BYOK credentials for ${broker.name}.`)
    const mappedId = broker.id === 'binance_testnet' ? 'binance' : broker.id
    if (mappedId === 'binance' || mappedId === 'kotak_neo' || mappedId === 'alpaca') {
      setPendingStepUp({
        action: 'vault_update',
        title: `Authorize MultiFernet Vault Update (${broker.name})`,
        description:
          'Confirm storing/updating encrypted API credentials in the QuantLoom server vault. Secrets are encrypted with your primary MASTER_ENCRYPTION_KEY.',
        confirmLabel: 'Encrypt & Save to Vault',
        broker,
      })
    }
  }

  const handleOpenVaultExport = () => {
    setPendingStepUp({
      action: 'vault_export',
      title: 'Export Encrypted Vault Backup',
      description:
        'Exports your MultiFernet-encrypted credential backup bundle and records an immutable VAULT_EXPORT audit log entry. Plaintext secrets are never returned.',
      confirmLabel: 'Authorize Export',
    })
  }

  const handleStepUpAuthorized = async (stepUpToken: string) => {
    if (!pendingStepUp) return
    if (pendingStepUp.action === 'vault_update' && pendingStepUp.broker) {
      const broker = pendingStepUp.broker
      const mappedId = broker.id === 'binance_testnet' ? 'binance' : broker.id
      const res = await saveBrokerCredentials(
        {
          broker_id: mappedId,
          environment: broker.id === 'binance_testnet' ? 'testnet' : mappedId === 'kotak_neo' ? 'prod' : 'live',
          api_key: broker.apiKey.trim(),
          api_secret: broker.apiSecret.trim(),
          consumer_key: mappedId === 'kotak_neo' ? broker.apiKey.trim() : '',
          access_token: mappedId === 'kotak_neo' ? broker.apiSecret.trim() : '',
          whitelisted_static_ip: mappedId === 'kotak_neo' ? kotakStaticIp.trim() || null : null,
        },
        stepUpToken,
      )
      setStatusMessage(
        `Saved & encrypted ${broker.name} (${res.api_key_masked || 'stored'}) in MultiFernet vault.`,
      )
    } else if (pendingStepUp.action === 'kotak_reauth') {
      const res = await reauthKotakNeo(
        { totp_code: kotakTotp.trim(), mpin: kotakMpin.trim() },
        stepUpToken,
      )
      setStatusMessage(res.message)
      setKotakTotp('')
      fetchLiveExecutionHealth().then(setExecHealth).catch(() => {})
    } else if (pendingStepUp.action === 'vault_update' && !pendingStepUp.broker) {
      const saved = await saveNotificationConfig(
        {
          telegram_enabled: tgEnabled,
          webhook_enabled: whEnabled,
          telegram_bot_token: tgBotToken.trim(),
          telegram_chat_id: tgChatId.trim(),
          webhook_url: whUrl.trim(),
        },
        stepUpToken,
      )
      setNotifStatus(saved)
      setTgBotToken('')
      setStatusMessage('Encrypted notification channels saved cleanly.')
    } else if (pendingStepUp.action === 'vault_export') {
      const bundle = await exportVaultBackup(stepUpToken)
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `quantloom-encrypted-vault-${Date.now()}.json`
      anchor.click()
      URL.revokeObjectURL(url)
      setStatusMessage(
        `Exported ${bundle.credentials.length} encrypted credential record(s) (audit #${bundle.audit_log_id}). Keep MASTER_ENCRYPTION_KEY backed up separately.`,
      )
    }
  }

  const handleClearBroker = (id: string, name: string) => {
    const next = brokers.map((b) => (b.id === id ? { ...b, apiKey: '', apiSecret: '' } : b))
    setBrokers(next)
    persistBrokersLocally(next, `Cleared local keys for ${name}.`)
  }

  const handleRevokeSession = async () => {
    await revokeAuthSession()
    setStatusMessage('Signed session JWT revoked. Next protected action will require re-auth.')
  }

  return (
    <div className="min-h-screen bg-[var(--ql-bg)] text-[var(--ql-text)]">
      <TopNav environment={environment} onEnvironmentChange={setEnvironment} showWorkspaceSections={false} />

      <main className="mx-auto max-w-5xl space-y-6 px-4 py-8 sm:px-6">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[var(--ql-border)] pb-5">
          <div>
            <div className="inline-flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-[var(--accent-cyan)]">
              <KeyRound className="h-3.5 w-3.5" />
              <span>MultiFernet BYOK Credential Vault</span>
            </div>
            <h1 className="mt-1 font-display text-2xl font-bold">
              Broker &amp; Market Data Connections
            </h1>
            <p className="mt-1 text-sm text-[var(--ql-muted)]">
              Bring Your Own Key (BYOK): server-side vault writes and encrypted backup exports are
              protected by single-use Step-Up confirmation nonces.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center gap-2 rounded-md border border-[color-mix(in_srgb,var(--accent-blue)_40%,transparent)] bg-[color-mix(in_srgb,var(--accent-blue)_10%,transparent)] px-3 py-2 text-xs text-[var(--ql-text)]">
              <ShieldCheck className="h-4 w-4 text-[var(--accent-cyan)]" />
              <span>
                {dbDialect.toUpperCase()} • {vaultKeyCount} Key{vaultKeyCount === 1 ? '' : 's'}
              </span>
            </div>
            <button
              type="button"
              onClick={handleOpenVaultExport}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--ql-border)] bg-[var(--ql-surface)] px-3 py-2 text-xs font-medium text-[var(--ql-text)] transition hover:border-[var(--accent-cyan)]"
            >
              <Download className="h-3.5 w-3.5 text-[var(--accent-cyan)]" />
              <span>Export Encrypted Vault</span>
            </button>
            <button
              type="button"
              onClick={handleRevokeSession}
              className="rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-2 text-xs text-[var(--ql-muted)] hover:text-[var(--ql-text)]"
            >
              Lock Session
            </button>
          </div>
        </div>

        {statusMessage && (
          <div
            role="status"
            className="flex items-center gap-2 rounded-md border border-[color-mix(in_srgb,var(--accent-cyan)_40%,transparent)] bg-[color-mix(in_srgb,var(--accent-cyan)_10%,transparent)] px-4 py-2.5 text-xs font-medium text-[var(--ql-text)]"
          >
            <CheckCircle2 className="h-4 w-4 text-[var(--accent-cyan)]" />
            <span>{statusMessage}</span>
          </div>
        )}

        <div className="grid gap-5 md:grid-cols-2">
          {brokers.map((broker) => {
            const isRevealed = Boolean(revealed[broker.id])
            const configured = Boolean(broker.apiKey.trim())
            return (
              <section
                key={broker.id}
                className="flex flex-col justify-between space-y-4 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] p-5"
              >
                <div className="space-y-4">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h2 className="font-display text-base font-bold">{broker.name}</h2>
                      <p className="text-xs text-[var(--ql-muted)]">{broker.role}</p>
                    </div>
                    <span
                      className={`rounded px-2 py-0.5 font-mono text-[10px] font-semibold ${
                        configured
                          ? 'bg-[color-mix(in_srgb,var(--accent-cyan)_15%,transparent)] text-[var(--accent-cyan)]'
                          : 'bg-[var(--ql-bg)] text-[var(--ql-muted)]'
                      }`}
                    >
                      {configured ? 'CONFIGURED' : 'UNSET'}
                    </span>
                  </div>

                  <div className="space-y-3">
                    <div>
                      <label className="mb-1 block text-xs font-medium text-[var(--ql-muted)]">
                        API Key / Client ID
                      </label>
                      <input
                        type={isRevealed ? 'text' : 'password'}
                        value={broker.apiKey}
                        onChange={(e) => updateBrokerField(broker.id, 'apiKey', e.target.value)}
                        placeholder="Enter local API key"
                        autoComplete="off"
                        className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-2 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[var(--accent-blue)]"
                      />
                    </div>

                    <div>
                      <label className="mb-1 block text-xs font-medium text-[var(--ql-muted)]">
                        API Secret / Token
                      </label>
                      <input
                        type={isRevealed ? 'text' : 'password'}
                        value={broker.apiSecret}
                        onChange={(e) => updateBrokerField(broker.id, 'apiSecret', e.target.value)}
                        placeholder="Enter local API secret"
                        autoComplete="off"
                        className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-2 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[var(--accent-blue)]"
                      />
                    </div>

                    <div>
                      <label className="mb-1 block text-xs font-medium text-[var(--ql-muted)]">
                        Endpoint URL
                      </label>
                      <input
                        type="url"
                        value={broker.endpoint}
                        onChange={(e) => updateBrokerField(broker.id, 'endpoint', e.target.value)}
                        className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-2 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[var(--accent-blue)]"
                      />
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--ql-border)] pt-3">
                  <button
                    type="button"
                    onClick={() =>
                      setRevealed((prev) => ({ ...prev, [broker.id]: !prev[broker.id] }))
                    }
                    className="inline-flex items-center gap-1.5 rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 text-xs text-[var(--ql-muted)] hover:text-[var(--ql-text)]"
                  >
                    {isRevealed ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                    <span>{isRevealed ? 'Hide' : 'Reveal'}</span>
                  </button>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleClearBroker(broker.id, broker.name)}
                      className="inline-flex items-center gap-1 rounded-md border border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] px-2.5 py-1.5 text-xs font-medium text-[var(--accent-amber)] hover:bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)]"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      <span>Clear</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => handleSaveBroker(broker)}
                      className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-3 py-1.5 text-xs font-semibold text-white hover:brightness-110"
                    >
                      <Save className="h-3.5 w-3.5" />
                      <span>Save &amp; Encrypt</span>
                    </button>
                  </div>
                </div>
              </section>
            )
          })}
        </div>

        {/* SEBI Apr 2026 & Kotak Neo Daily IST Session Control + Outbound Alerts */}
        <div className="grid gap-5 md:grid-cols-2">
          <section className="space-y-4 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] p-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="font-display text-base font-bold">SEBI Apr 2026 &amp; Kotak Neo Session</h2>
                <p className="text-xs text-[var(--ql-muted)]">
                  Static IP whitelist, Algo ID, MPP collar %, MIS square-off cutoff &amp; live TOTP re-auth
                </p>
              </div>
              <span
                className={`rounded px-2 py-0.5 font-mono text-[10px] font-semibold ${
                  execHealth?.kotak_session_state === 'ACTIVE'
                    ? 'bg-[color-mix(in_srgb,var(--accent-cyan)_15%,transparent)] text-[var(--accent-cyan)]'
                    : 'bg-[color-mix(in_srgb,var(--accent-amber)_15%,transparent)] text-[var(--accent-amber)]'
                }`}
              >
                {execHealth?.kotak_session_state ?? 'UNAUTHENTICATED'}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--ql-muted)]">
                  Algo ID (SEBI Tag)
                </label>
                <input
                  type="text"
                  value={kotakAlgoId}
                  onChange={(e) => setKotakAlgoId(e.target.value)}
                  className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--ql-text)]"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--ql-muted)]">
                  Whitelisted Static IP
                </label>
                <input
                  type="text"
                  value={kotakStaticIp}
                  onChange={(e) => setKotakStaticIp(e.target.value)}
                  placeholder="203.0.113.10"
                  className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--ql-text)]"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--ql-muted)]">
                  MPP Collar %
                </label>
                <input
                  type="text"
                  value={kotakMppPct}
                  onChange={(e) => setKotakMppPct(e.target.value)}
                  className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--ql-text)]"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--ql-muted)]">
                  MIS Cutoff (IST)
                </label>
                <input
                  type="text"
                  value={kotakMisCutoff}
                  onChange={(e) => setKotakMisCutoff(e.target.value)}
                  className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--ql-text)]"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3 border-t border-[var(--ql-border)] pt-3">
              <input
                type="text"
                value={kotakTotp}
                onChange={(e) => setKotakTotp(e.target.value)}
                placeholder="6-digit TOTP"
                className="rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--ql-text)]"
              />
              <input
                type="password"
                value={kotakMpin}
                onChange={(e) => setKotakMpin(e.target.value)}
                placeholder="Kotak MPIN"
                className="rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--ql-text)]"
              />
            </div>

            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-[11px] text-[var(--ql-muted)]">
                Binance:{' '}
                <strong className="text-[var(--ql-text)]">
                  {execHealth?.binance_environment ?? 'BINANCE_TESTNET'}
                </strong>
              </span>
              <button
                type="button"
                onClick={() =>
                  setPendingStepUp({
                    action: 'kotak_reauth',
                    title: 'Live Kotak Neo Daily IST Re-Authentication',
                    description:
                      'Authorize rotating/activating Kotak Neo daily TOTP+MPIN session without restarting containers.',
                    confirmLabel: 'Activate Session',
                  })
                }
                className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-3 py-1.5 text-xs font-semibold text-white hover:brightness-110"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span>Re-Authenticate Kotak Live</span>
              </button>
            </div>
          </section>

          <section className="space-y-4 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] p-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="font-display text-base font-bold">Outbound Alert Dispatcher</h2>
                <p className="text-xs text-[var(--ql-muted)]">
                  Encrypted Telegram Bot &amp; Webhook alerts for Kill Switch, PAUSED_DRIFT, FEED_STALE
                </p>
              </div>
              <Bell className="h-4 w-4 text-[var(--accent-cyan)]" />
            </div>

            <div className="space-y-3">
              <label className="flex items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  checked={tgEnabled}
                  onChange={(e) => setTgEnabled(e.target.checked)}
                />
                <span>Enable Telegram Bot ({notifStatus?.telegram_chat_id_masked ?? 'unset'})</span>
              </label>
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="password"
                  value={tgBotToken}
                  onChange={(e) => setTgBotToken(e.target.value)}
                  placeholder="Telegram Bot Token"
                  className="rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--ql-text)]"
                />
                <input
                  type="text"
                  value={tgChatId}
                  onChange={(e) => setTgChatId(e.target.value)}
                  placeholder="Chat ID"
                  className="rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--ql-text)]"
                />
              </div>

              <label className="flex items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  checked={whEnabled}
                  onChange={(e) => setWhEnabled(e.target.checked)}
                />
                <span>Enable Outbound Webhook ({notifStatus?.webhook_url_masked ?? 'unset'})</span>
              </label>
              <input
                type="url"
                value={whUrl}
                onChange={(e) => setWhUrl(e.target.value)}
                placeholder="https://hooks.example.com/quantloom"
                className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-xs text-[var(--ql-text)]"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--ql-border)] pt-3">
              <button
                type="button"
                disabled={testingAlert}
                onClick={() => {
                  setTestingAlert(true)
                  sendTestNotification()
                    .then((res) =>
                      setStatusMessage(
                        res.sent
                          ? 'Test alert delivered.'
                          : `Test alert status: ${res.skipped_reason ?? 'no enabled channels'}.`,
                      ),
                    )
                    .catch(() => setStatusMessage('Failed to dispatch test alert.'))
                    .finally(() => setTestingAlert(false))
                }}
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-1.5 text-xs font-medium text-[var(--ql-text)] hover:border-[var(--accent-cyan)]"
              >
                <Send className="h-3.5 w-3.5 text-[var(--accent-cyan)]" />
                <span>Send Test Alert</span>
              </button>

              <button
                type="button"
                onClick={() =>
                  setPendingStepUp({
                    action: 'vault_update',
                    title: 'Save & Encrypt Alert Channels',
                    description:
                      'Authorize encrypting Telegram Bot & Webhook URLs with MultiFernet MASTER_ENCRYPTION_KEY.',
                    confirmLabel: 'Encrypt Alert Config',
                  })
                }
                className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-3 py-1.5 text-xs font-semibold text-white hover:brightness-110"
              >
                <Save className="h-3.5 w-3.5" />
                <span>Save Alert Config</span>
              </button>
            </div>
          </section>
        </div>
      </main>

      <StepUpConfirmModal
        open={Boolean(pendingStepUp)}
        action={pendingStepUp?.action ?? null}
        title={pendingStepUp?.title ?? ''}
        description={pendingStepUp?.description ?? ''}
        confirmLabel={pendingStepUp?.confirmLabel}
        onClose={() => setPendingStepUp(null)}
        onAuthorized={handleStepUpAuthorized}
      />
    </div>
  )
}
