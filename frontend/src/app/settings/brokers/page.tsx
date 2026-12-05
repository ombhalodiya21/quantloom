'use client'

import { useEffect, useState } from 'react'
import {
  CheckCircle2,
  Download,
  Eye,
  EyeOff,
  KeyRound,
  Save,
  ShieldCheck,
  Trash2,
} from 'lucide-react'
import { StepUpConfirmModal } from '@/components/StepUpConfirmModal'
import { TopNav } from '@/components/TopNav'
import {
  exportVaultBackup,
  fetchAuthStatus,
  revokeAuthSession,
  saveBrokerCredentials,
} from '@/lib/api'
import type { EnvironmentMode, StepUpAction } from '@/lib/types'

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

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(BYOK_STORAGE_KEY)
      if (raw) {
        const parsed = JSON.parse(raw) as Record<string, Partial<BrokerConfig>>
        setBrokers((prev) =>
          prev.map((broker) => ({
            ...broker,
            apiKey: parsed[broker.id]?.apiKey ?? '',
            apiSecret: parsed[broker.id]?.apiSecret ?? '',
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
    const map: Record<string, { apiKey: string; apiSecret: string; endpoint: string }> = {}
    for (const broker of nextList) {
      map[broker.id] = {
        apiKey: broker.apiKey.trim(),
        apiSecret: broker.apiSecret.trim(),
        endpoint: broker.endpoint.trim(),
      }
    }
    try {
      window.localStorage.setItem(BYOK_STORAGE_KEY, JSON.stringify(map))
      setStatusMessage(msg)
    } catch {
      setStatusMessage('Unable to write keys to browser storage.')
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
          environment: broker.id === 'binance_testnet' ? 'testnet' : 'live',
          api_key: broker.apiKey.trim(),
          api_secret: broker.apiSecret.trim(),
          consumer_key: mappedId === 'kotak_neo' ? broker.apiKey.trim() : '',
          access_token: mappedId === 'kotak_neo' ? broker.apiSecret.trim() : '',
        },
        stepUpToken,
      )
      setStatusMessage(
        `Saved & encrypted ${broker.name} (${res.api_key_masked || 'stored'}) in MultiFernet vault.`,
      )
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
      <TopNav environment={environment} onEnvironmentChange={setEnvironment} />

      <main className="mx-auto max-w-5xl space-y-6 px-4 py-8 sm:px-6">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[var(--ql-border)] pb-5">
          <div>
            <div className="inline-flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-[#06B6D4]">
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
            <div className="inline-flex items-center gap-2 rounded-md border border-[#2563EB]/40 bg-[#2563EB]/10 px-3 py-2 text-xs text-[var(--ql-text)]">
              <ShieldCheck className="h-4 w-4 text-[#06B6D4]" />
              <span>
                {dbDialect.toUpperCase()} • {vaultKeyCount} Key{vaultKeyCount === 1 ? '' : 's'}
              </span>
            </div>
            <button
              type="button"
              onClick={handleOpenVaultExport}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--ql-border)] bg-[var(--ql-surface)] px-3 py-2 text-xs font-medium text-[var(--ql-text)] transition hover:border-[#06B6D4]"
            >
              <Download className="h-3.5 w-3.5 text-[#06B6D4]" />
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
            className="flex items-center gap-2 rounded-md border border-[#06B6D4]/40 bg-[#06B6D4]/10 px-4 py-2.5 text-xs font-medium text-[var(--ql-text)]"
          >
            <CheckCircle2 className="h-4 w-4 text-[#06B6D4]" />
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
                          ? 'bg-[#06B6D4]/15 text-[#06B6D4]'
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
                        className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-2 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[#2563EB]"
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
                        className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-2 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[#2563EB]"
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
                        className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-2 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[#2563EB]"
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
                      className="inline-flex items-center gap-1 rounded-md border border-[#D97706]/50 px-2.5 py-1.5 text-xs font-medium text-[#D97706] hover:bg-[#D97706]/10"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      <span>Clear</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => handleSaveBroker(broker)}
                      className="inline-flex items-center gap-1.5 rounded-md bg-[#2563EB] px-3 py-1.5 text-xs font-semibold text-white hover:brightness-110"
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
