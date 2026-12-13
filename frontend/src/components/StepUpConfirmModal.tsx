'use client'

import { useEffect, useState } from 'react'
import { AlertTriangle, KeyRound, Lock, ShieldCheck, X } from 'lucide-react'
import { fetchAuthStatus, getStoredSessionToken, issueStepUpToken } from '@/lib/api'
import type { StepUpAction } from '@/lib/types'

interface StepUpConfirmModalProps {
  open: boolean
  action: StepUpAction | null
  title: string
  description: string
  confirmLabel?: string
  summaryMetrics?: {
    notional?: string
    feeTaxEstimate?: string
    marginImpact?: string
  } | null
  onClose: () => void
  onAuthorized: (stepUpToken: string) => Promise<void>
}

export function StepUpConfirmModal({
  open,
  action,
  title,
  description,
  confirmLabel = 'Authorize & Execute',
  summaryMetrics = null,
  onClose,
  onAuthorized,
}: StepUpConfirmModalProps) {
  const [confirmPhrase, setConfirmPhrase] = useState('')
  const [apiToken, setApiToken] = useState('')
  const [needsBootstrapToken, setNeedsBootstrapToken] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setConfirmPhrase('')
    setError(null)
    let active = true
    const hasSession = Boolean(getStoredSessionToken())
    fetchAuthStatus()
      .then((status) => {
        if (!active) return
        setNeedsBootstrapToken(status.auth_required && !hasSession)
      })
      .catch(() => {
        if (!active) return
        setNeedsBootstrapToken(false)
      })
    return () => {
      active = false
    }
  }, [open])

  if (!open || !action) return null

  const phraseValid = confirmPhrase.trim().toUpperCase() === 'CONFIRM'

  const handleSubmit = async (evt: React.FormEvent) => {
    evt.preventDefault()
    if (!phraseValid || busy) return
    setBusy(true)
    setError(null)
    try {
      const stepUp = await issueStepUpToken(action, 'CONFIRM', apiToken)
      await onAuthorized(stepUp.step_up_token)
      onClose()
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Step-up authorization failed.'
      if (/API token|session JWT/i.test(msg)) {
        setNeedsBootstrapToken(true)
      }
      setError(msg)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Step-Up Confirmation"
      className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--bg-overlay)] px-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-md rounded-xl border border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] bg-[var(--ql-surface)] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[var(--ql-border)] px-4 py-3">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-[var(--accent-amber)]" />
            <h2 className="font-display text-sm font-bold text-[var(--ql-text)]">{title}</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close step-up confirmation modal"
            className="rounded p-1 text-[var(--ql-muted)] hover:bg-[var(--ql-bg)] hover:text-[var(--ql-text)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-4">
          <p className="text-xs leading-relaxed text-[var(--ql-muted)]">{description}</p>

          {summaryMetrics && (
            <div className="space-y-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-[11px] tabular-nums">
              {summaryMetrics.notional && (
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Estimated Notional</span>
                  <strong className="text-[var(--text-primary)]">{summaryMetrics.notional}</strong>
                </div>
              )}
              {summaryMetrics.feeTaxEstimate && (
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">Estimated Fees / Tax</span>
                  <strong className="text-[var(--text-primary)]">
                    {summaryMetrics.feeTaxEstimate}
                  </strong>
                </div>
              )}
              {summaryMetrics.marginImpact && (
                <div className="flex justify-between border-t border-[var(--border-subtle)] pt-1">
                  <span className="text-[var(--text-muted)]">Margin Impact</span>
                  <strong className="text-[var(--accent-amber)]">
                    {summaryMetrics.marginImpact}
                  </strong>
                </div>
              )}
            </div>
          )}

          <div className="flex items-center gap-2 rounded-md border border-[color-mix(in_srgb,var(--accent-blue)_35%,transparent)] bg-[color-mix(in_srgb,var(--accent-blue)_10%,transparent)] px-3 py-2 font-mono text-[11px] text-[var(--ql-text)]">
            <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-[var(--accent-cyan)]" />
            <span>Single-use short-TTL nonce required (`{action}`)</span>
          </div>

          {needsBootstrapToken && (
            <div>
              <label
                htmlFor="step-up-bootstrap-token"
                className="mb-1 flex items-center gap-1.5 text-xs font-medium text-[var(--ql-muted)]"
              >
                <KeyRound className="h-3.5 w-3.5 text-[var(--accent-cyan)]" />
                <span>Admin API Token (`QUANTLOOM_API_TOKEN`)</span>
              </label>
              <input
                id="step-up-bootstrap-token"
                type="password"
                value={apiToken}
                onChange={(e) => setApiToken(e.target.value)}
                placeholder="Enter bootstrap admin token to start JWT session"
                autoComplete="off"
                className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-2 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[var(--accent-blue)]"
              />
            </div>
          )}

          <div>
            <label
              htmlFor="step-up-confirm-phrase"
              className="mb-1 flex items-center gap-1.5 text-xs font-medium text-[var(--ql-muted)]"
            >
              <Lock className="h-3.5 w-3.5 text-[var(--accent-amber)]" />
              <span>
                Type <strong className="text-[var(--ql-text)]">CONFIRM</strong> to issue nonce
              </span>
            </label>
            <input
              id="step-up-confirm-phrase"
              type="text"
              value={confirmPhrase}
              onChange={(e) => setConfirmPhrase(e.target.value)}
              placeholder="CONFIRM"
              autoComplete="off"
              className="w-full rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-2 font-mono text-xs text-[var(--ql-text)] outline-none focus:border-[var(--accent-amber)]"
            />
          </div>

          {error && (
            <div className="rounded-md border border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] px-3 py-2 text-xs text-[var(--accent-amber)]">
              {error}
            </div>
          )}

          <p className="text-[11px] text-[var(--ql-muted)]">
            Review the{' '}
            <a href="/legal/disclaimer" className="text-[var(--accent-blue)] underline">
              Risk Disclaimer
            </a>{' '}
            before authorizing credential or live execution actions.
          </p>

          <div className="flex items-center justify-end gap-2 border-t border-[var(--ql-border)] pt-3">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-1.5 text-xs font-medium text-[var(--ql-muted)] hover:text-[var(--ql-text)]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!phraseValid || busy}
              className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-amber)] px-3 py-1.5 text-xs font-semibold text-[var(--bg-canvas)] transition hover:brightness-110 disabled:opacity-50"
            >
              {busy ? 'Authorizing...' : confirmLabel}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
