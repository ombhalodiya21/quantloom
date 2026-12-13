'use client'

import Link from 'next/link'
import { FormEvent, useEffect, useRef, useState } from 'react'
import { resendVerificationEmail, verifyEmailToken } from '@/lib/api'

export function EmailVerificationFlow({ token }: { token: string }) {
  const attempted = useRef(false)
  const [state, setState] = useState<'verifying' | 'verified' | 'ready' | 'invalid'>(
    token ? 'verifying' : 'ready',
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
      <section className="w-full max-w-lg rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-7">
        <p className="font-mono text-xs uppercase tracking-widest text-[var(--accent-blue)]">
          QuantLoom account
        </p>
        <h1 className="mt-3 font-display text-2xl font-semibold">Verify your email</h1>
        {state === 'verifying' && (
          <p className="mt-3 text-sm text-[var(--text-muted)]">
            Checking your verification link…
          </p>
        )}
        {state === 'verified' && (
          <div className="mt-4">
            <p role="status" className="text-sm text-[var(--accent-emerald)]">
              Your email is verified. You can sign in and access all workspace features.
            </p>
            <Link
              href="/login"
              className="mt-5 inline-flex h-9 items-center rounded bg-[var(--accent-blue)] px-4 text-xs font-semibold text-[var(--text-on-accent)]"
            >
              Sign in to Workspace
            </Link>
          </div>
        )}
        {(state === 'ready' || state === 'invalid') && (
          <>
            <p className="mt-3 text-xs leading-5 text-[var(--text-muted)]">
              {state === 'invalid'
                ? 'This verification link is invalid or expired. Enter your email to request a new link.'
                : 'Enter your account email to request or re-send a verification link.'}
            </p>
            <form onSubmit={resend} className="mt-5 grid gap-3">
              <label className="grid gap-1 text-xs font-medium text-[var(--text-muted)]">
                Email address
                <input
                  required
                  type="email"
                  autoComplete="email"
                  placeholder="you@domain.com"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  className="h-10 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                />
              </label>
              {error && (
                <p role="alert" className="text-xs text-[var(--accent-crimson)]">
                  {error}
                </p>
              )}
              {message && (
                <p role="status" className="text-xs text-[var(--accent-emerald)]">
                  {message}
                </p>
              )}
              <button
                disabled={busy || cooldown > 0}
                className="h-10 rounded bg-[var(--accent-blue)] px-4 text-xs font-semibold text-[var(--text-on-accent)] disabled:opacity-60"
              >
                {busy
                  ? 'Sending…'
                  : cooldown
                    ? `Try again in ${cooldown}s`
                    : 'Send verification email'}
              </button>
            </form>
          </>
        )}
        <Link
          href="/login"
          className="mt-5 inline-block text-xs text-[var(--text-muted)] underline underline-offset-4 hover:text-[var(--text-primary)]"
        >
          Back to sign in
        </Link>
      </section>
    </main>
  )
}
