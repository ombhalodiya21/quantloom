'use client'

import { useCallback, useEffect, useState } from 'react'
import { Bell, CheckCircle2, Save, Send } from 'lucide-react'
import { StepUpConfirmModal } from '@/components/StepUpConfirmModal'
import {
  fetchNotificationConfig,
  fetchNotificationPreferences,
  saveNotificationConfig,
  triggerTestNotificationAlert,
  updateNotificationPreferences,
} from '@/lib/api'
import type { NotificationPreferencesResponse } from '@/lib/types'

const EVENT_ROWS = [
  { key: 'ORDER_FILL', label: 'Order Fill' },
  { key: 'ORDER_REJECTED', label: 'Order Rejected' },
  { key: 'CRASH_AUTO_RESTART', label: 'Crash Auto-Restart' },
  { key: 'CRASH_LOOP_HALTED', label: 'Crash-Loop Halted' },
  { key: 'KOTAK_TOTP_EXPIRY', label: 'Kotak Morning Re-Auth Due' },
  { key: 'RECONCILIATION_DRIFT', label: 'Reconciliation Drift' },
  { key: 'FEED_STALENESS', label: 'Feed Staleness' },
  { key: 'DAILY_LOSS_BREAKER', label: 'Daily Loss Breaker' },
  { key: 'KILL_SWITCH', label: 'Emergency Kill Switch' },
] as const

const CHANNELS = ['in_app', 'email', 'telegram', 'webhook', 'sms'] as const

export default function NotificationSettingsPage() {
  const [prefs, setPrefs] = useState<NotificationPreferencesResponse>({
    channels: {},
    quiet_hours_start: '',
    quiet_hours_end: '',
    timezone: 'UTC',
  })
  const [emailEnabled, setEmailEnabled] = useState(false)
  const [telegramEnabled, setTelegramEnabled] = useState(false)
  const [webhookEnabled, setWebhookEnabled] = useState(false)
  const [smsEnabled, setSmsEnabled] = useState(false)
  const [emailTo, setEmailTo] = useState('')
  const [smsTo, setSmsTo] = useState('')
  const [telegramBotToken, setTelegramBotToken] = useState('')
  const [telegramChatId, setTelegramChatId] = useState('')
  const [webhookUrl, setWebhookUrl] = useState('')
  const [webhookKind, setWebhookKind] = useState('generic')
  const [smsWebhookUrl, setSmsWebhookUrl] = useState('')
  const [statusNotice, setStatusNotice] = useState('')
  const [stepUpOpen, setStepUpOpen] = useState(false)
  const [busy, setBusy] = useState(false)

  const loadSettings = useCallback(async () => {
    try {
      const [prefRes, cfgRes] = await Promise.all([
        fetchNotificationPreferences(),
        fetchNotificationConfig(),
      ])
      setPrefs(prefRes)
      setEmailEnabled(Boolean(cfgRes.email_enabled))
      setTelegramEnabled(cfgRes.telegram_enabled)
      setWebhookEnabled(cfgRes.webhook_enabled)
      setSmsEnabled(Boolean(cfgRes.sms_enabled))
      setEmailTo(cfgRes.email_to || '')
      setSmsTo(cfgRes.sms_to || '')
      setWebhookKind(cfgRes.webhook_kind || 'generic')
    } catch (err) {
      setStatusNotice(err instanceof Error ? err.message : 'Unable to load alert settings.')
    }
  }, [])

  useEffect(() => {
    void loadSettings()
  }, [loadSettings])

  function toggleMatrix(evKey: string, chKey: string) {
    setPrefs((prev) => {
      const row = { ...(prev.channels[evKey] || {}) }
      row[chKey] = !row[chKey]
      return {
        ...prev,
        channels: { ...prev.channels, [evKey]: row },
      }
    })
  }

  async function handleSaveMatrix(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setStatusNotice('')
    try {
      const updated = await updateNotificationPreferences({
        ...prefs,
        quiet_hours_start: prefs.quiet_hours_start || null,
        quiet_hours_end: prefs.quiet_hours_end || null,
      })
      setPrefs(updated)
      setStatusNotice('Saved notification preferences and quiet hours.')
    } catch (err) {
      setStatusNotice(err instanceof Error ? err.message : 'Failed to save preferences.')
    } finally {
      setBusy(false)
    }
  }

  async function handleSaveChannelsWithStepUp(stepUpToken: string) {
    setStepUpOpen(false)
    setBusy(true)
    setStatusNotice('')
    try {
      await saveNotificationConfig(
        {
          telegram_enabled: telegramEnabled,
          webhook_enabled: webhookEnabled,
          email_enabled: emailEnabled,
          sms_enabled: smsEnabled,
          telegram_bot_token: telegramBotToken,
          telegram_chat_id: telegramChatId,
          webhook_url: webhookUrl,
          webhook_kind: webhookKind,
          email_to: emailTo,
          sms_to: smsTo,
          sms_webhook_url: smsWebhookUrl,
        },
        stepUpToken,
      )
      setStatusNotice('Saved encrypted BYOK alert channel configuration.')
      setTelegramBotToken('')
      setWebhookUrl('')
      setSmsWebhookUrl('')
    } catch (err) {
      setStatusNotice(err instanceof Error ? err.message : 'Failed to save channel config.')
    } finally {
      setBusy(false)
    }
  }

  async function handleTestAlert() {
    setBusy(true)
    setStatusNotice('')
    try {
      const res = await triggerTestNotificationAlert()
      setStatusNotice(
        res.sent
          ? `Test alert delivered (${res.deliveries.length} channel attempts).`
          : 'Test alert saved in In-App Notification Bell (dev mock fallback for unset external creds).',
      )
    } catch (err) {
      setStatusNotice(err instanceof Error ? err.message : 'Test alert failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 font-heading text-lg font-semibold">
            <Bell className="h-5 w-5 text-[var(--accent-cyan)]" />
            Alert Channels &amp; Notification Matrix
          </h2>
          <p className="mt-1 text-xs text-[var(--text-muted)]">
            Configure Email, Telegram Bot, ntfy/Discord/Slack Webhook, SMS, quiet hours, and per-event routing.
          </p>
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={() => void handleTestAlert()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent-blue)] px-3.5 py-2 text-xs font-semibold text-white disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5" />
          Send Test Alert
        </button>
      </div>

      {statusNotice && (
        <div className="flex items-center gap-2 rounded-lg border border-[var(--accent-cyan)]/40 bg-[var(--bg-surface)] px-4 py-2.5 text-xs text-[var(--accent-cyan)]">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{statusNotice}</span>
        </div>
      )}

      {/* Channel Matrix + Quiet Hours */}
      <form
        onSubmit={handleSaveMatrix}
        className="space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"
      >
        <h3 className="font-heading text-sm font-semibold">Event Routing &amp; Quiet Hours</h3>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[600px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-[var(--border-subtle)] font-mono text-[10px] uppercase text-[var(--text-muted)]">
                <th className="py-2 pr-3">Event Trigger</th>
                {CHANNELS.map((ch) => (
                  <th key={ch} className="px-3 py-2 text-center">
                    {ch.replace('_', ' ')}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {EVENT_ROWS.map((row) => (
                <tr key={row.key}>
                  <td className="py-2 pr-3 font-medium">{row.label}</td>
                  {CHANNELS.map((ch) => {
                    const checked = Boolean(prefs.channels[row.key]?.[ch])
                    return (
                      <td key={ch} className="px-3 py-2 text-center">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleMatrix(row.key, ch)}
                          aria-label={`${row.label} ${ch}`}
                        />
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="grid gap-3 pt-2 text-xs sm:grid-cols-3">
          <label className="grid gap-1">
            <span className="text-[var(--text-muted)]">Quiet Hours Start (HH:MM)</span>
            <input
              value={prefs.quiet_hours_start || ''}
              onChange={(e) => setPrefs((p) => ({ ...p, quiet_hours_start: e.target.value }))}
              placeholder="23:00"
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono"
            />
          </label>
          <label className="grid gap-1">
            <span className="text-[var(--text-muted)]">Quiet Hours End (HH:MM)</span>
            <input
              value={prefs.quiet_hours_end || ''}
              onChange={(e) => setPrefs((p) => ({ ...p, quiet_hours_end: e.target.value }))}
              placeholder="07:00"
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono"
            />
          </label>
          <label className="grid gap-1">
            <span className="text-[var(--text-muted)]">Timezone</span>
            <input
              value={prefs.timezone}
              onChange={(e) => setPrefs((p) => ({ ...p, timezone: e.target.value }))}
              placeholder="Asia/Kolkata"
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono"
            />
          </label>
        </div>

        <button
          type="submit"
          disabled={busy}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-white disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5" />
          Save Routing Matrix
        </button>
      </form>

      {/* Outbound Encrypted Channel Credentials */}
      <div className="space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-heading text-sm font-semibold">
            Encrypted Channel Credentials (Fernet Vault)
          </h3>
          <button
            type="button"
            disabled={busy}
            onClick={() => setStepUpOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--accent-cyan)] bg-[var(--bg-canvas)] px-3.5 py-1.5 font-semibold text-[var(--accent-cyan)]"
          >
            <Save className="h-3.5 w-3.5" />
            Save Channel Keys
          </button>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
            <label className="flex items-center gap-2 font-semibold">
              <input
                type="checkbox"
                checked={emailEnabled}
                onChange={(e) => setEmailEnabled(e.target.checked)}
              />
              Email Alerts (SMTP)
            </label>
            <input
              value={emailTo}
              onChange={(e) => setEmailTo(e.target.value)}
              placeholder="alerts@example.com"
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono"
            />
          </div>

          <div className="space-y-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
            <label className="flex items-center gap-2 font-semibold">
              <input
                type="checkbox"
                checked={telegramEnabled}
                onChange={(e) => setTelegramEnabled(e.target.checked)}
              />
              Telegram Bot Alerts
            </label>
            <input
              value={telegramBotToken}
              onChange={(e) => setTelegramBotToken(e.target.value)}
              placeholder="Bot token (leave blank to keep stored)"
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono"
            />
            <input
              value={telegramChatId}
              onChange={(e) => setTelegramChatId(e.target.value)}
              placeholder="Chat ID"
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono"
            />
          </div>

          <div className="space-y-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
            <label className="flex items-center gap-2 font-semibold">
              <input
                type="checkbox"
                checked={webhookEnabled}
                onChange={(e) => setWebhookEnabled(e.target.checked)}
              />
              Free Push Webhook (ntfy.sh / Discord / Slack)
            </label>
            <select
              value={webhookKind}
              onChange={(e) => setWebhookKind(e.target.value)}
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5"
            >
              <option value="generic">Generic JSON Webhook</option>
              <option value="ntfy">ntfy.sh Free Push</option>
              <option value="discord">Discord Webhook</option>
              <option value="slack">Slack Incoming Webhook</option>
            </select>
            <input
              value={webhookUrl}
              onChange={(e) => setWebhookUrl(e.target.value)}
              placeholder="https://ntfy.sh/quantloom-alerts"
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono"
            />
          </div>

          <div className="space-y-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
            <label className="flex items-center gap-2 font-semibold">
              <input
                type="checkbox"
                checked={smsEnabled}
                onChange={(e) => setSmsEnabled(e.target.checked)}
              />
              SMS Webhook (Twilio / Fast2SMS HTTPS)
            </label>
            <input
              value={smsTo}
              onChange={(e) => setSmsTo(e.target.value)}
              placeholder="+919876543210"
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono"
            />
            <input
              value={smsWebhookUrl}
              onChange={(e) => setSmsWebhookUrl(e.target.value)}
              placeholder="HTTPS SMS gateway endpoint"
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono"
            />
          </div>
        </div>
      </div>

      <StepUpConfirmModal
        open={stepUpOpen}
        action="vault_update"
        title="Encrypt Notification Channel Secrets"
        description="Confirm step-up verification to store encrypted Telegram, Webhook, Email, or SMS delivery secrets."
        confirmLabel="Encrypt & Save"
        onClose={() => setStepUpOpen(false)}
        onAuthorized={async (token) => handleSaveChannelsWithStepUp(token)}
      />
    </div>
  )
}
