'use client'

import Link from 'next/link'
import { FormEvent, useEffect, useRef, useState } from 'react'
import { resendVerificationEmail, verifyEmailToken } from '@/lib/api'

export function EmailVerificationFlow({ token }: { token: string }) {
  const attempted = useRef(false)
  const [state, setState] = useState<'verifying' | 'verified' | 'invalid'>(
    token ? 'verifying' : 'invalid',
  )
  const [email, setEmail] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [cooldown, setCooldown] = useState(0)

  useEffect(() => {
    if (!token || attempted.current) return
    attempted.current = true
    let active = true
    void verifyEmailToken(token)
      .then(() => active && setState('verified'))
      .catch(() => {
        if (active) {
          setState('invalid')
          setError('This verification link is invalid or expired. Request a fresh link below.')
        }
      })
    return () => {
      active = false
    }
  }, [token])

  useEffect(() => {
    if (cooldown <= 0) return
    const timer = window.setTimeout(() => setCooldown((value) => Math.max(0, value - 1)), 1000)
    return () => window.clearTimeout(timer)
  }, [cooldown])

  async function resend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setMessage('')
    setBusy(true)
    try {
      const result = await resendVerificationEmail(email)
      setMessage(result.message)
      setCooldown(60)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not send a verification link.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-[var(--bg-canvas)] px-5 text-[var(--text-primary)]">
      <section className="w-full max-w-lg rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-7 shadow-lg">
        <p className="font-mono text-xs uppercase tracking-widest text-[var(--accent-blue)]">QuantLoom account</p>
        <h1 className="mt-3 text-2xl font-semibold">Verify your email</h1>
        {state === 'verifying' && <p className="mt-3 text-sm text-[var(--text-muted)]">Checking your secure verification link…</p>}
        {state === 'verified' && (
          <div className="mt-4">
            <p role="status" className="text-sm text-[var(--accent-emerald)]">Your email is verified. You can continue to the workspace.</p>
            <Link href="/lab" className="mt-5 inline-flex rounded-md bg-[var(--accent-blue)] px-4 py-2 text-sm font-semibold text-white">Continue to Lab</Link>
          </div>
        )}
        {state === 'invalid' && (
          <>
            <p className="mt-3 text-sm text-[var(--text-muted)]">Enter your account email to request a fresh link.</p>
            <form onSubmit={resend} className="mt-5 grid gap-3">
              <label className="grid gap-1 text-sm text-[var(--text-muted)]">Email address
                <input required type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-[var(--text-primary)]" />
              </label>
              {error && <p role="alert" className="text-sm text-[var(--accent-crimson)]">{error}</p>}
              {message && <p role="status" className="text-sm text-[var(--accent-emerald)]">{message}</p>}
              <button disabled={busy || cooldown > 0} className="rounded-md bg-[var(--accent-blue)] px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">
                {busy ? 'Sending…' : cooldown ? `Try again in ${cooldown}s` : 'Resend verification email'}
              </button>
            </form>
          </>
        )}
        <Link href="/login" className="mt-5 inline-block text-sm text-[var(--text-muted)] underline underline-offset-4">Back to sign in</Link>
      </section>
    </main>
  )
}
