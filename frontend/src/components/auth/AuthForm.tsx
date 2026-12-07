'use client'

import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { FormEvent, useEffect, useState } from 'react'
import { QuantLoomLockup } from '@/components/brand/QuantLoomLockup'
import { devMockLogin, fetchOAuthProviders, resolveApiBaseUrl } from '@/lib/api'
import type { AuthProvidersResponse } from '@/lib/types'

type Mode = 'login' | 'signup' | 'forgot-password' | 'reset-password' | 'verify-email'

const copy: Record<Mode, { title: string; description: string; action: string }> = {
  login: { title: 'Welcome back', description: 'Sign in to continue to your workspace.', action: 'Sign in' },
  signup: { title: 'Create your account', description: 'Set up your QuantLoom research workspace.', action: 'Create account' },
  'forgot-password': { title: 'Reset your password', description: 'We will send a secure reset link if the account exists.', action: 'Send reset link' },
  'reset-password': { title: 'Choose a new password', description: 'Use at least 12 characters.', action: 'Save password' },
  'verify-email': { title: 'Verify your email', description: 'Confirm the email address linked to your account.', action: 'Verify email' },
}

export function AuthForm({ mode }: { mode: Mode }) {
  const router = useRouter()
  const search = useSearchParams()
  const [error, setError] = useState('')
  const [done, setDone] = useState('')
  const [busy, setBusy] = useState(false)
  const [providers, setProviders] = useState<AuthProvidersResponse | null>(null)

  useEffect(() => {
    if (mode !== 'login') return
    let active = true
    fetchOAuthProviders()
      .then((res) => {
        if (active) setProviders(res)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [mode])

  const nextParam = search.get('next') || '/lab'
  const safeNext = nextParam.startsWith('/') && !nextParam.startsWith('//') ? nextParam : '/lab'

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setDone('')
    setBusy(true)
    const values = Object.fromEntries(new FormData(event.currentTarget).entries())
    const path = `/api/auth/${mode}`
    try {
      const response = await fetch(`${resolveApiBaseUrl()}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify(values),
      })
      const result = await response.json()
      if (!response.ok) {
        const detail =
          typeof result.detail === 'string'
            ? result.detail
            : result.detail?.code === 'EMAIL_NOT_VERIFIED'
              ? 'Verify your email at /verify-email to continue.'
              : result.detail?.detail || 'Could not complete the request.'
        throw new Error(detail)
      }
      if (mode === 'login') {
        sessionStorage.setItem('quantloom_session_jwt_v1', result.access_token)
        router.replace(safeNext)
      } else {
        setDone(
          mode === 'signup'
            ? 'Check your email for a verification link.'
            : mode === 'verify-email'
              ? 'Email verified. You can sign in now.'
              : 'If the account exists, an email has been sent.',
        )
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Request failed.')
    } finally {
      setBusy(false)
    }
  }

  async function handleDevLogin() {
    setError('')
    setBusy(true)
    try {
      const result = await devMockLogin()
      sessionStorage.setItem('quantloom_session_jwt_v1', result.access_token)
      router.replace(safeNext)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Local dev login failed.')
    } finally {
      setBusy(false)
    }
  }

  const fields =
    mode === 'signup'
      ? ['full_name', 'email', 'password']
      : mode === 'login'
        ? ['email', 'password']
        : mode === 'forgot-password'
          ? ['email']
          : mode === 'reset-password'
            ? ['token', 'password']
            : ['token']

  const googleConfigured = Boolean(providers?.google)
  const githubConfigured = Boolean(providers?.github)
  const devMockActive = providers ? Boolean(providers.dev_mock) : true

  return (
    <main className="grid min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] lg:grid-cols-[1fr_1fr]">
      <aside className="hidden flex-col justify-between border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 lg:flex">
        <QuantLoomLockup size={38} />
        <div>
          <p className="font-mono text-xs uppercase tracking-[.25em] text-[var(--accent-cyan)]">
            Research with discipline
          </p>
          <h2 className="mt-4 max-w-lg text-4xl font-semibold">
            A focused workspace for systematic trading.
          </h2>
          <p className="mt-4 max-w-md text-sm leading-6 text-[var(--text-muted)]">
            Backtest, validate with Bailey &amp; López de Prado DSR, and manage execution with explicit risk controls.
          </p>
        </div>
        <span className="text-xs text-[var(--text-muted)]">Om Bhalodiya · QuantLoom</span>
      </aside>
      <section className="flex items-center justify-center p-6">
        <div className="w-full max-w-md">
          <div className="mb-8 lg:hidden">
            <QuantLoomLockup size={34} />
          </div>
          <h1 className="text-3xl font-semibold">{copy[mode].title}</h1>
          <p className="mt-2 text-sm text-[var(--text-muted)]">{copy[mode].description}</p>

          {mode === 'login' && (
            <div className="mt-6 space-y-2.5">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {googleConfigured ? (
                  <a
                    href={`${resolveApiBaseUrl()}/api/v1/auth/login/google?next=${encodeURIComponent(safeNext)}`}
                    className="inline-flex items-center justify-center gap-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2.5 text-xs font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-blue)]"
                  >
                    <span>Continue with Google</span>
                  </a>
                ) : (
                  <button
                    type="button"
                    disabled
                    title="Configure in .env (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET)"
                    className="inline-flex cursor-not-allowed items-center justify-between gap-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2.5 text-xs font-medium text-[var(--text-muted)] opacity-75"
                  >
                    <span>Continue with Google</span>
                    <span className="rounded bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[9px]">
                      .env
                    </span>
                  </button>
                )}

                {githubConfigured ? (
                  <a
                    href={`${resolveApiBaseUrl()}/api/v1/auth/login/github?next=${encodeURIComponent(safeNext)}`}
                    className="inline-flex items-center justify-center gap-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2.5 text-xs font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-blue)]"
                  >
                    <span>Continue with GitHub</span>
                  </a>
                ) : (
                  <button
                    type="button"
                    disabled
                    title="Configure in .env (GITHUB_CLIENT_ID / GITHUB_CLIENT_SECRET)"
                    className="inline-flex cursor-not-allowed items-center justify-between gap-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2.5 text-xs font-medium text-[var(--text-muted)] opacity-75"
                  >
                    <span>Continue with GitHub</span>
                    <span className="rounded bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[9px]">
                      .env
                    </span>
                  </button>
                )}
              </div>

              {devMockActive && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleDevLogin}
                  className="w-full rounded-md border border-[color-mix(in_srgb,var(--accent-cyan)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent-cyan)_12%,transparent)] px-4 py-2.5 text-xs font-semibold text-[var(--accent-cyan)] transition hover:bg-[color-mix(in_srgb,var(--accent-cyan)_20%,transparent)] disabled:opacity-60"
                >
                  Continue in Local Dev Mode (Om Bhalodiya)
                </button>
              )}

              <div className="relative py-2">
                <div className="border-t border-[var(--border-subtle)]" />
                <span className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 bg-[var(--bg-canvas)] px-2 font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                  or email credentials
                </span>
              </div>
            </div>
          )}

          <form className={mode === 'login' ? 'mt-4 space-y-4' : 'mt-8 space-y-4'} onSubmit={submit}>
            {fields.map((name) => (
              <label key={name} className="block text-sm capitalize text-[var(--text-muted)]">
                {name.replace('_', ' ')}
                <input
                  name={name}
                  required
                  type={name === 'password' ? 'password' : name === 'email' ? 'email' : 'text'}
                  defaultValue={name === 'token' ? search.get('token') || '' : undefined}
                  minLength={name === 'password' ? 12 : undefined}
                  autoComplete={
                    name === 'password'
                      ? mode === 'login'
                        ? 'current-password'
                        : 'new-password'
                      : name === 'email'
                        ? 'email'
                        : undefined
                  }
                  className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-3 text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                />
              </label>
            ))}
            {error && (
              <p role="alert" className="text-sm text-[var(--accent-crimson)]">
                {error}
              </p>
            )}
            {done && (
              <p role="status" className="text-sm text-[var(--accent-emerald)]">
                {done}
              </p>
            )}
            <button
              disabled={busy}
              className="w-full rounded-md bg-[var(--accent-blue)] px-4 py-3 text-sm font-semibold text-white disabled:opacity-60"
            >
              {busy ? 'Working…' : copy[mode].action}
            </button>
          </form>

          <div className="mt-6 flex flex-wrap gap-x-4 gap-y-2 text-sm text-[var(--text-muted)]">
            {mode !== 'login' && <Link href="/login">Sign in</Link>}
            {mode === 'login' && (
              <>
                <Link href="/signup">Create account</Link>
                <Link href="/forgot-password">Forgot password?</Link>
                <Link href="/verify-email">Verify email</Link>
              </>
            )}
            {mode === 'signup' && <Link href="/verify-email">Verify email</Link>}
          </div>
          <p className="mt-4 text-[11px] leading-relaxed text-[var(--text-muted)]">
            By continuing, you acknowledge QuantLoom&apos;s{' '}
            <Link href="/legal/terms" className="underline hover:text-[var(--accent-blue)]">
              Terms
            </Link>
            ,{' '}
            <Link href="/legal/privacy" className="underline hover:text-[var(--accent-blue)]">
              Privacy Policy
            </Link>
            , and{' '}
            <Link href="/legal/disclaimer" className="underline hover:text-[var(--accent-amber)]">
              Risk Disclaimer
            </Link>
            .
          </p>
        </div>
      </section>
    </main>
  )
}
