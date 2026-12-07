'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { fetchCurrentUser, resendVerificationEmail } from '@/lib/api'
import type { AccountUser } from '@/lib/types'

export function EmailVerificationBanner() {
  const [user, setUser] = useState<AccountUser | null>(null)
  const [cooldown, setCooldown] = useState(0)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    void fetchCurrentUser().then((account) => active && setUser(account)).catch(() => {})
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (cooldown <= 0) return
    const timer = window.setTimeout(() => setCooldown((value) => Math.max(0, value - 1)), 1000)
    return () => window.clearTimeout(timer)
  }, [cooldown])

  async function resend() {
    if (!user || busy || cooldown > 0) return
    setBusy(true)
    try {
      const result = await resendVerificationEmail(user.email)
      setMessage(result.message)
      setCooldown(60)
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : 'Could not send the verification email.')
    } finally {
      setBusy(false)
    }
  }

  if (!user || user.email_verified) return null
  return (
    <div role="status" className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--accent-amber)]/40 bg-[color-mix(in_srgb,var(--accent-amber)_12%,var(--bg-surface))] px-4 py-2 text-xs text-[var(--text-primary)]">
      <span><strong className="text-[var(--accent-amber)]">Verify your email</strong> to enable broker credentials, deployments, API tokens, and community publishing. <Link href="/verify-email" className="underline underline-offset-2">Open verification</Link>{message && <span className="ml-2 text-[var(--text-muted)]">{message}</span>}</span>
      <button type="button" onClick={resend} disabled={busy || cooldown > 0} className="rounded border border-[var(--border-subtle)] px-2.5 py-1 font-medium disabled:opacity-60">
        {busy ? 'Sending…' : cooldown ? `Resend in ${cooldown}s` : 'Resend verification email'}
      </button>
    </div>
  )
}
