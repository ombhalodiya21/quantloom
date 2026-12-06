'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { createAuthSession, fetchAuthStatus } from '@/lib/api'

export function SignInForm() {
  const [authRequired, setAuthRequired] = useState<boolean | null>(null)
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  useEffect(() => { fetchAuthStatus().then((status) => setAuthRequired(status.auth_required)).catch(() => { setAuthRequired(null); setMessage('The authentication service is unavailable.') }) }, [])
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setMessage('')
    try {
      await createAuthSession(token)
      setToken('')
      setMessage('Session started. You can continue to the Lab.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Sign in could not be completed.')
    } finally {
      setBusy(false)
    }
  }
  return <form onSubmit={submit} className="mt-7 space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"><p className="text-xs leading-5 text-[var(--text-muted)]">{authRequired === null ? 'Checking authentication settings...' : authRequired ? 'Enter your locally configured QuantLoom API token to start a short-lived session.' : 'This workspace does not require a bootstrap token in its current configuration.'}</p>{authRequired && <label htmlFor="bootstrap-token" className="block text-xs font-medium">API token<input id="bootstrap-token" type="password" autoComplete="current-password" value={token} onChange={(event) => setToken(event.target.value)} required maxLength={512} className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-sm text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]" /></label>}<button disabled={busy || authRequired === null} className="rounded-md bg-[var(--accent-blue)] px-4 py-2.5 text-xs font-semibold text-[var(--text-on-accent)] disabled:opacity-50">{busy ? 'Starting session...' : 'Continue'}</button><p role="status" aria-live="polite" className="min-h-5 text-xs text-[var(--text-muted)]">{message}</p><p className="text-[10px] leading-5 text-[var(--text-muted)]">The bootstrap token is sent to your configured API and is not stored by this form. A short-lived session token is held in this browser session.</p><Link href="/lab" className="inline-block text-xs text-[var(--accent-blue)]">Continue to Lab</Link></form>
}
