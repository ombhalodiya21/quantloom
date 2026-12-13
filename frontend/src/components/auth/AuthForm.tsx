'use client'

import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { FormEvent, KeyboardEvent, useEffect, useMemo, useState } from 'react'
import {
  AlertCircle,
  Check,
  Circle,
  Eye,
  EyeOff,
  Github,
  KeyRound,
  Lock,
  MailCheck,
  ShieldCheck,
} from 'lucide-react'
import { QuantLoomLockupPro } from '@/components/brand/QuantLoomLockupPro'
import { ThemeToggle } from '@/components/ui/ThemeToggle'
import {
  devMockLogin,
  fetchOAuthProviders,
  resendVerificationEmail,
  resolveApiBaseUrl,
} from '@/lib/api'
import type { AuthProvidersResponse } from '@/lib/types'
import { base64urlToBuffer, serializeAuthenticationCredential } from '@/lib/webauthn'

type Mode = 'login' | 'signup' | 'forgot-password' | 'reset-password' | 'verify-email'

const COPY: Record<Mode, { title: string; description: string; action: string }> = {
  login: {
    title: 'Sign in to QuantLoom',
    description: 'Access your quantitative research IDE, backtests, and live execution console.',
    action: 'Sign in',
  },
  signup: {
    title: 'Create your QuantLoom account',
    description: 'Provision a research workspace with AST-sandboxed execution and paper ledger.',
    action: 'Create account',
  },
  'forgot-password': {
    title: 'Reset your password',
    description: 'We will send a single-use reset link if an active account matches.',
    action: 'Send reset link',
  },
  'reset-password': {
    title: 'Choose a new password',
    description: 'Use at least 12 characters with mixed case and a digit or symbol.',
    action: 'Update password',
  },
  'verify-email': {
    title: 'Verify your email',
    description: 'Confirm your email address to unlock brokers, live execution, and API tokens.',
    action: 'Verify email',
  },
}

const SECURITY_PILLARS = [
  {
    index: '01',
    title: 'Argon2id + WebAuthn Passkeys',
    body: 'Memory-hard password hashing paired with hardware passkey and 6-digit TOTP 2FA.',
  },
  {
    index: '02',
    title: 'HttpOnly Session Discipline',
    body: 'Short-TTL signed sessions with JTI revocation and hash-chained security audit logs.',
  },
  {
    index: '03',
    title: 'Encrypted BYOK Broker Vault',
    body: 'Binance and Kotak Neo credentials remain under your host MultiFernet encryption keys.',
  },
]

export function AuthForm({ mode }: { mode: Mode }) {
  const router = useRouter()
  const search = useSearchParams()
  const [error, setError] = useState('')
  const [done, setDone] = useState('')
  const [busy, setBusy] = useState(false)
  const [needsTotp, setNeedsTotp] = useState(false)
  const [providers, setProviders] = useState<AuthProvidersResponse | null>(null)

  const [emailInput, setEmailInput] = useState('')
  const [passwordInput, setPasswordInput] = useState('')
  const [confirmInput, setConfirmInput] = useState('')
  const [fullNameInput, setFullNameInput] = useState('')
  const [timezoneInput, setTimezoneInput] = useState('Asia/Kolkata')
  const [acceptedTerms, setAcceptedTerms] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [capsLockOn, setCapsLockOn] = useState(false)

  const [signupPendingEmail, setSignupPendingEmail] = useState<string | null>(null)
  const [devVerificationUrl, setDevVerificationUrl] = useState<string | null>(null)
  const [resendCooldown, setResendCooldown] = useState(0)
  const [resendNote, setResendNote] = useState('')
  const [oauthSetupHint, setOauthSetupHint] = useState<string | null>(null)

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

  useEffect(() => {
    if (resendCooldown <= 0) return
    const timer = window.setTimeout(
      () => setResendCooldown((prev) => Math.max(0, prev - 1)),
      1000,
    )
    return () => window.clearTimeout(timer)
  }, [resendCooldown])

  const nextParam = search.get('next') || '/lab'
  const safeNext =
    nextParam.startsWith('/') && !nextParam.startsWith('//') ? nextParam : '/lab'
  const nextQuerySuffix =
    nextParam && safeNext !== '/lab' ? `?next=${encodeURIComponent(safeNext)}` : ''

  const passwordChecks = useMemo(() => {
    const lengthOk = passwordInput.length >= 12
    const upperOk = /[A-Z]/.test(passwordInput)
    const lowerOk = /[a-z]/.test(passwordInput)
    const digitOrSymOk = /[\d\W_]/.test(passwordInput)
    const matchOk = confirmInput.length > 0 && passwordInput === confirmInput
    return {
      lengthOk,
      upperOk,
      lowerOk,
      digitOrSymOk,
      matchOk,
      allSignupValid:
        lengthOk && upperOk && lowerOk && digitOrSymOk && matchOk && acceptedTerms,
      allResetValid: lengthOk && upperOk && lowerOk && digitOrSymOk && matchOk,
    }
  }, [passwordInput, confirmInput, acceptedTerms])

  const handlePasswordKey = (event: KeyboardEvent<HTMLInputElement>) => {
    setCapsLockOn(event.getModifierState('CapsLock'))
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setDone('')

    if (mode === 'signup') {
      if (!passwordChecks.allSignupValid) {
        setError('Complete all password requirements and accept the terms to create an account.')
        return
      }
    } else if (mode === 'reset-password' && !passwordChecks.allResetValid) {
      setError('Meet all password requirements and confirm both passwords match.')
      return
    }

    setBusy(true)
    const formValues = Object.fromEntries(new FormData(event.currentTarget).entries())
    const payload: Record<string, unknown> = { ...formValues }
    delete payload.confirm_password
    delete payload.accept_terms
    if (typeof payload.email === 'string') payload.email = payload.email.trim()
    if (typeof payload.full_name === 'string') payload.full_name = payload.full_name.trim()
    if (typeof payload.token === 'string') payload.token = payload.token.trim()
    if (typeof payload.totp_code === 'string') payload.totp_code = payload.totp_code.trim()
    if (mode === 'signup') {
      payload.timezone = timezoneInput
    }

    const path = `/api/auth/${mode}`
    try {
      const response = await fetch(`${resolveApiBaseUrl()}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify(payload),
      })
      const result = await response.json()
      if (!response.ok) {
        if (result.detail?.code === 'TOTP_REQUIRED') {
          setNeedsTotp(true)
        }
        const detail =
          typeof result.detail === 'string'
            ? result.detail
            : Array.isArray(result.detail)
              ? String(result.detail[0]?.msg || 'Invalid input.')
              : result.detail?.code === 'EMAIL_NOT_VERIFIED'
                ? 'Verify your email at /verify-email to continue.'
                : result.detail?.detail || 'Could not complete the request.'
        throw new Error(detail)
      }

      if (mode === 'login') {
        sessionStorage.setItem('quantloom_session_jwt_v1', result.access_token)
        router.replace(safeNext)
      } else if (mode === 'signup') {
        const cleanEmail = emailInput.trim()
        setSignupPendingEmail(cleanEmail)
        setResendCooldown(60)
        setDone('Account request accepted. Check your email for the 24-hour verification link.')
        fetch(
          `${resolveApiBaseUrl()}/api/v1/auth/dev-verification-link?email=${encodeURIComponent(cleanEmail)}`,
          { credentials: 'include' },
        )
          .then(async (r) => {
            if (!r.ok) return null
            const data = (await r.json()) as { verification_url?: string }
            return data.verification_url ?? null
          })
          .then((url) => {
            if (url) setDevVerificationUrl(url)
          })
          .catch(() => {})
      } else if (mode === 'verify-email') {
        setDone('Email verified. You can sign in now.')
      } else if (mode === 'reset-password') {
        setDone('Password updated. Sign in with your new credentials.')
      } else {
        setDone('If a matching active account exists, reset instructions have been sent.')
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Request failed.')
    } finally {
      setBusy(false)
    }
  }

  async function handleResendSignupVerification() {
    if (!signupPendingEmail || resendCooldown > 0 || busy) return
    setBusy(true)
    setResendNote('')
    setError('')
    try {
      const res = await resendVerificationEmail(signupPendingEmail)
      setResendNote(res.message)
      setResendCooldown(60)
      fetch(
        `${resolveApiBaseUrl()}/api/v1/auth/dev-verification-link?email=${encodeURIComponent(signupPendingEmail)}`,
        { credentials: 'include' },
      )
        .then(async (r) => (r.ok ? ((await r.json()) as { verification_url?: string }).verification_url ?? null : null))
        .then((url) => {
          if (url) setDevVerificationUrl(url)
        })
        .catch(() => {})
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to resend verification link.')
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

  async function handlePasskeyLogin() {
    setError('')
    if (typeof window === 'undefined' || !window.PublicKeyCredential) {
      setError('Passkeys are not supported in this browser.')
      return
    }
    setBusy(true)
    try {
      const optRes = await fetch(`${resolveApiBaseUrl()}/api/auth/passkeys/login/options`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({}),
      })
      const optBody = (await optRes.json()) as {
        challenge_id: string
        options: string
        detail?: string
      }
      if (!optRes.ok) {
        throw new Error(optBody.detail || 'Could not initialize passkey sign-in.')
      }
      const parsed = JSON.parse(optBody.options) as {
        challenge: string
        allowCredentials?: Array<{ id: string; type: PublicKeyCredentialType }>
      }
      const assertion = (await navigator.credentials.get({
        publicKey: {
          ...parsed,
          challenge: base64urlToBuffer(parsed.challenge),
          allowCredentials: (parsed.allowCredentials || []).map((item) => ({
            ...item,
            id: base64urlToBuffer(item.id),
          })),
        },
      })) as PublicKeyCredential | null
      if (!assertion) {
        throw new Error('Passkey sign-in cancelled.')
      }
      const verifyRes = await fetch(`${resolveApiBaseUrl()}/api/auth/passkeys/login/verify`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
          challenge_id: optBody.challenge_id,
          credential: serializeAuthenticationCredential(assertion),
        }),
      })
      const verifyBody = await verifyRes.json()
      if (!verifyRes.ok) {
        throw new Error(verifyBody.detail || 'Passkey sign-in failed.')
      }
      sessionStorage.setItem('quantloom_session_jwt_v1', verifyBody.access_token)
      router.replace(safeNext)
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : 'Passkey sign-in failed.'
      if (/NotAllowedError|timed out|not allowed|no credentials/i.test(msg)) {
        setError(
          'No passkey is registered in this browser yet. Sign in with Email or Local Dev Mode first, then register a Passkey under Settings -> Security.',
        )
      } else {
        setError(msg)
      }
    } finally {
      setBusy(false)
    }
  }

  const googleConfigured = Boolean(providers?.google)
  const githubConfigured = Boolean(providers?.github)
  const devMockActive = providers ? Boolean(providers.dev_mock) : true

  const passwordRules = [
    { ok: passwordChecks.lengthOk, label: 'At least 12 characters' },
    { ok: passwordChecks.upperOk, label: 'Uppercase letter (A–Z)' },
    { ok: passwordChecks.lowerOk, label: 'Lowercase letter (a–z)' },
    { ok: passwordChecks.digitOrSymOk, label: 'Number or symbol' },
    { ok: passwordChecks.matchOk, label: 'Passwords match' },
  ]

  return (
    <main className="grid min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] lg:grid-cols-[0.9fr_1.1fr]">
      {/* Left Brand & Security Architecture Column */}
      <aside className="hidden flex-col justify-between border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 lg:flex">
        <div className="flex items-center justify-between">
          <Link href="/" className="focus:outline-none">
            <QuantLoomLockupPro size={28} />
          </Link>
          <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
            Zero-Trust Auth
          </span>
        </div>

        <div className="my-auto max-w-md space-y-8 py-12">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-[var(--accent-blue)]">
              QuantLoom Workstation
            </p>
            <h2 className="mt-3 font-display text-3xl font-semibold leading-tight tracking-tight">
              Institutional research. Deterministic execution.
            </h2>
            <p className="mt-3 text-xs leading-6 text-[var(--text-muted)]">
              Author Python strategies, run Walk-Forward &amp; Deflated Sharpe validation, and trade Binance or Kotak Neo inside one unified ledger.
            </p>
          </div>

          <div className="space-y-5 border-t border-[var(--border-subtle)] pt-6">
            {SECURITY_PILLARS.map((item) => (
              <div key={item.index} className="grid grid-cols-[28px_1fr] gap-3">
                <span className="font-mono text-[11px] tabular-nums text-[var(--accent-blue)]">
                  {item.index}
                </span>
                <div>
                  <p className="text-xs font-semibold text-[var(--text-primary)]">{item.title}</p>
                  <p className="mt-0.5 text-[11px] leading-5 text-[var(--text-muted)]">
                    {item.body}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="flex items-center justify-between border-t border-[var(--border-subtle)] pt-5 text-xs text-[var(--text-muted)]">
          <span>Om Bhalodiya · QuantLoom</span>
          <div className="flex items-center gap-4">
            <Link href="/docs" className="hover:text-[var(--text-primary)]">
              Docs
            </Link>
            <Link href="/status" className="hover:text-[var(--text-primary)]">
              Status
            </Link>
          </div>
        </div>
      </aside>

      {/* Right Interactive Auth Canvas */}
      <section className="relative flex flex-col justify-center px-6 py-10 sm:px-12">
        <div className="absolute right-6 top-6 flex items-center gap-3">
          <Link
            href="/"
            className="font-mono text-[11px] text-[var(--text-muted)] hover:text-[var(--text-primary)] lg:hidden"
          >
            Home
          </Link>
          <ThemeToggle compact />
        </div>

        <div className="mx-auto w-full max-w-md">
          <div className="mb-6 lg:hidden">
            <Link href="/">
              <QuantLoomLockupPro size={26} />
            </Link>
          </div>

          {(mode === 'login' || mode === 'signup') && (
            <div
              role="tablist"
              aria-label="Authentication mode"
              className="mb-6 flex border-b border-[var(--border-subtle)]"
            >
              <Link
                role="tab"
                aria-selected={mode === 'login'}
                href={`/login${nextQuerySuffix}`}
                className={`relative pb-2.5 pr-5 text-xs font-semibold transition ${
                  mode === 'login'
                    ? 'text-[var(--text-primary)] after:absolute after:inset-x-0 after:bottom-0 after:right-5 after:h-[2px] after:bg-[var(--accent-blue)]'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                Sign In
              </Link>
              <Link
                role="tab"
                aria-selected={mode === 'signup'}
                href={`/signup${nextQuerySuffix}`}
                className={`relative px-5 pb-2.5 text-xs font-semibold transition ${
                  mode === 'signup'
                    ? 'text-[var(--text-primary)] after:absolute after:inset-x-5 after:bottom-0 after:h-[2px] after:bg-[var(--accent-blue)]'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                Create Account
              </Link>
            </div>
          )}

          <h1 className="font-display text-2xl font-semibold tracking-tight sm:text-3xl">
            {COPY[mode].title}
          </h1>
          <p className="mt-2 text-xs leading-5 text-[var(--text-muted)]">
            {COPY[mode].description}
          </p>

          {/* Signup Accepted / Verification Confirmation State */}
          {mode === 'signup' && signupPendingEmail ? (
            <div className="mt-6 space-y-4 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
              <div className="flex items-start gap-3">
                <MailCheck className="mt-0.5 h-5 w-5 shrink-0 text-[var(--accent-emerald)]" />
                <div>
                  <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                    Verify your email to continue
                  </h2>
                  <p className="mt-1 text-xs leading-5 text-[var(--text-muted)]">
                    We sent a 24-hour verification link to{' '}
                    <strong className="font-mono text-[var(--text-primary)]">
                      {signupPendingEmail}
                    </strong>
                    .
                  </p>
                </div>
              </div>

              {resendNote && (
                <p role="status" className="text-xs text-[var(--accent-emerald)]">
                  {resendNote}
                </p>
              )}
              {error && (
                <p role="alert" className="text-xs text-[var(--accent-crimson)]">
                  {error}
                </p>
              )}

              <div className="flex flex-wrap items-center gap-2 pt-1">
                {devVerificationUrl && (
                  <a
                    href={devVerificationUrl}
                    className="inline-flex h-9 items-center rounded bg-[var(--accent-emerald)] px-3.5 text-xs font-semibold text-[var(--bg-canvas)] transition hover:brightness-110"
                  >
                    Verify Email Now (Local Dev)
                  </a>
                )}
                <button
                  type="button"
                  disabled={busy || resendCooldown > 0}
                  onClick={() => void handleResendSignupVerification()}
                  className="inline-flex h-9 items-center rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-xs font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-blue)] disabled:opacity-50"
                >
                  {resendCooldown > 0
                    ? `Resend in ${resendCooldown}s`
                    : 'Resend verification email'}
                </button>
                <Link
                  href="/verify-email"
                  className="inline-flex h-9 items-center rounded bg-[var(--accent-blue)] px-3.5 text-xs font-semibold text-[var(--text-on-accent)] transition hover:brightness-110"
                >
                  Open verification page
                </Link>
              </div>
              <p className="border-t border-[var(--border-subtle)] pt-3 text-[11px] text-[var(--text-muted)]">
                Already verified?{' '}
                <Link
                  href={`/login${nextQuerySuffix}`}
                  className="text-[var(--accent-blue)] underline"
                >
                  Sign in here
                </Link>
              </p>
            </div>
          ) : (
            <>
              {mode === 'login' && (
                <div className="mt-6 space-y-2.5">
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {googleConfigured ? (
                      <a
                        href={`${resolveApiBaseUrl()}/api/v1/auth/login/google?next=${encodeURIComponent(safeNext)}`}
                        className="inline-flex h-9 items-center justify-center gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-blue)]"
                      >
                        <span>Continue with Google</span>
                      </a>
                    ) : (
                      <button
                        type="button"
                        onClick={() =>
                          setOauthSetupHint(
                            'Google OAuth is not configured yet: add free GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to .env and restart the backend, or use Email Sign In / Local Dev Mode below.',
                          )
                        }
                        className="inline-flex h-9 items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs font-medium text-[var(--text-muted)] transition hover:border-[var(--accent-blue)] hover:text-[var(--text-primary)]"
                      >
                        <span>Continue with Google</span>
                        <span className="rounded bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[9px]">
                          Setup
                        </span>
                      </button>
                    )}

                    {githubConfigured ? (
                      <a
                        href={`${resolveApiBaseUrl()}/api/v1/auth/login/github?next=${encodeURIComponent(safeNext)}`}
                        className="inline-flex h-9 items-center justify-center gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-blue)]"
                      >
                        <Github className="h-3.5 w-3.5" />
                        <span>Continue with GitHub</span>
                      </a>
                    ) : (
                      <button
                        type="button"
                        onClick={() =>
                          setOauthSetupHint(
                            'GitHub OAuth is not configured yet: add free GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET to .env and restart the backend, or use Email Sign In / Local Dev Mode below.',
                          )
                        }
                        className="inline-flex h-9 items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs font-medium text-[var(--text-muted)] transition hover:border-[var(--accent-blue)] hover:text-[var(--text-primary)]"
                      >
                        <span className="inline-flex items-center gap-1.5">
                          <Github className="h-3.5 w-3.5" />
                          <span>Continue with GitHub</span>
                        </span>
                        <span className="rounded bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[9px]">
                          Setup
                        </span>
                      </button>
                    )}
                  </div>

                  {oauthSetupHint && (
                    <p
                      role="note"
                      className="rounded border border-[color-mix(in_srgb,var(--accent-blue)_40%,transparent)] bg-[color-mix(in_srgb,var(--accent-blue)_10%,transparent)] px-3 py-2 text-[11px] leading-5 text-[var(--text-primary)]"
                    >
                      {oauthSetupHint}
                    </p>
                  )}

                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={handlePasskeyLogin}
                      className="inline-flex h-9 items-center justify-center gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-blue)] disabled:opacity-60"
                    >
                      <KeyRound className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                      <span>Sign in with Passkey</span>
                    </button>

                    {devMockActive && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={handleDevLogin}
                        className="inline-flex h-9 items-center justify-center gap-1.5 rounded border border-[color-mix(in_srgb,var(--accent-cyan)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent-cyan)_12%,transparent)] px-3 text-xs font-semibold text-[var(--accent-cyan)] transition hover:bg-[color-mix(in_srgb,var(--accent-cyan)_20%,transparent)] disabled:opacity-60"
                      >
                        <ShieldCheck className="h-3.5 w-3.5" />
                        <span className="truncate">Continue in Local Dev Mode (Om Bhalodiya)</span>
                      </button>
                    )}
                  </div>

                  <div className="relative py-2">
                    <div className="border-t border-[var(--border-subtle)]" />
                    <span className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 bg-[var(--bg-canvas)] px-2.5 font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                      or email credentials
                    </span>
                  </div>
                </div>
              )}

              <form
                className={mode === 'login' ? 'mt-3 space-y-4' : 'mt-6 space-y-4'}
                onSubmit={submit}
              >
                {mode === 'signup' && (
                  <label className="block text-xs font-medium text-[var(--text-muted)]">
                    Full Name
                    <input
                      name="full_name"
                      type="text"
                      required
                      minLength={1}
                      maxLength={120}
                      autoComplete="name"
                      placeholder="Om Bhalodiya"
                      value={fullNameInput}
                      onChange={(e) => setFullNameInput(e.target.value)}
                      className="mt-1.5 h-10 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                    />
                  </label>
                )}

                {(mode === 'login' || mode === 'signup' || mode === 'forgot-password') && (
                  <label className="block text-xs font-medium text-[var(--text-muted)]">
                    Email
                    <input
                      name="email"
                      type="email"
                      required
                      autoComplete="email"
                      placeholder="you@domain.com"
                      value={emailInput}
                      onChange={(e) => setEmailInput(e.target.value)}
                      className="mt-1.5 h-10 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                    />
                  </label>
                )}

                {(mode === 'reset-password' || mode === 'verify-email') && (
                  <label className="block text-xs font-medium text-[var(--text-muted)]">
                    Verification / Reset Token
                    <input
                      name="token"
                      type="text"
                      required
                      minLength={20}
                      defaultValue={search.get('token') || ''}
                      className="mt-1.5 h-10 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                    />
                  </label>
                )}

                {(mode === 'login' || mode === 'signup' || mode === 'reset-password') && (
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs font-medium text-[var(--text-muted)]">
                      <label htmlFor="auth-password-input">Password</label>
                      {mode === 'login' && (
                        <Link
                          href="/forgot-password"
                          className="text-[11px] text-[var(--accent-blue)] hover:underline"
                        >
                          Forgot password?
                        </Link>
                      )}
                    </div>
                    <div className="relative">
                      <input
                        id="auth-password-input"
                        name="password"
                        required
                        type={showPassword ? 'text' : 'password'}
                        minLength={mode === 'login' ? 1 : 12}
                        autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                        value={passwordInput}
                        onChange={(e) => setPasswordInput(e.target.value)}
                        onKeyDown={handlePasswordKey}
                        onKeyUp={handlePasswordKey}
                        className="h-10 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] pl-3 pr-10 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword((prev) => !prev)}
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                        className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                      >
                        {showPassword ? (
                          <EyeOff className="h-4 w-4" />
                        ) : (
                          <Eye className="h-4 w-4" />
                        )}
                      </button>
                    </div>
                    {capsLockOn && (
                      <p className="inline-flex items-center gap-1 font-mono text-[10px] text-[var(--accent-amber)]">
                        <AlertCircle className="h-3 w-3" />
                        <span>Caps Lock is active</span>
                      </p>
                    )}
                  </div>
                )}

                {(mode === 'signup' || mode === 'reset-password') && (
                  <>
                    <label className="block text-xs font-medium text-[var(--text-muted)]">
                      Confirm Password
                      <input
                        name="confirm_password"
                        required
                        type={showPassword ? 'text' : 'password'}
                        autoComplete="new-password"
                        value={confirmInput}
                        onChange={(e) => setConfirmInput(e.target.value)}
                        className="mt-1.5 h-10 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                      />
                    </label>

                    <div
                      aria-label="Password requirements"
                      className="grid grid-cols-1 gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 sm:grid-cols-2"
                    >
                      {passwordRules.map((rule) => (
                        <div
                          key={rule.label}
                          className={`flex items-center gap-1.5 font-mono text-[10px] ${
                            rule.ok ? 'text-[var(--accent-emerald)]' : 'text-[var(--text-muted)]'
                          }`}
                        >
                          {rule.ok ? (
                            <Check className="h-3 w-3 shrink-0" />
                          ) : (
                            <Circle className="h-3 w-3 shrink-0" />
                          )}
                          <span>{rule.label}</span>
                        </div>
                      ))}
                    </div>
                  </>
                )}

                {mode === 'signup' && (
                  <>
                    <label className="block text-xs font-medium text-[var(--text-muted)]">
                      Display Timezone
                      <select
                        name="timezone"
                        value={timezoneInput}
                        onChange={(e) => setTimezoneInput(e.target.value)}
                        className="mt-1.5 h-10 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]"
                      >
                        <option value="Asia/Kolkata">Asia/Kolkata (IST)</option>
                        <option value="UTC">UTC</option>
                        <option value="America/New_York">America/New_York (ET)</option>
                        <option value="Europe/London">Europe/London (GMT/BST)</option>
                      </select>
                    </label>

                    <label className="flex items-start gap-2 text-[11px] leading-5 text-[var(--text-muted)]">
                      <input
                        name="accept_terms"
                        type="checkbox"
                        checked={acceptedTerms}
                        onChange={(e) => setAcceptedTerms(e.target.checked)}
                        className="mt-1"
                      />
                      <span>
                        I agree to QuantLoom&apos;s{' '}
                        <Link href="/legal/terms" className="underline hover:text-[var(--accent-blue)]">
                          Terms
                        </Link>
                        ,{' '}
                        <Link href="/legal/privacy" className="underline hover:text-[var(--accent-blue)]">
                          Privacy Policy
                        </Link>
                        , and{' '}
                        <Link
                          href="/legal/disclaimer"
                          className="underline hover:text-[var(--accent-amber)]"
                        >
                          Trading Risk Disclaimer
                        </Link>
                        .
                      </span>
                    </label>
                  </>
                )}

                {mode === 'login' && needsTotp && (
                  <div className="space-y-1.5 rounded border border-[color-mix(in_srgb,var(--accent-blue)_45%,transparent)] bg-[var(--bg-surface)] p-3">
                    <div className="flex items-center justify-between">
                      <label
                        htmlFor="auth-totp-input"
                        className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--text-primary)]"
                      >
                        <Lock className="h-3.5 w-3.5 text-[var(--accent-blue)]" />
                        <span>Authenticator 2FA Code</span>
                      </label>
                      <button
                        type="button"
                        onClick={() => setNeedsTotp(false)}
                        className="font-mono text-[10px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                      >
                        Cancel 2FA
                      </button>
                    </div>
                    <input
                      id="auth-totp-input"
                      name="totp_code"
                      required
                      inputMode="numeric"
                      placeholder="6-digit TOTP code"
                      autoComplete="one-time-code"
                      autoFocus
                      className="h-10 w-full rounded border border-[var(--accent-blue)] bg-[var(--bg-canvas)] px-3 font-mono text-xs tabular-nums text-[var(--text-primary)] outline-none"
                    />
                  </div>
                )}

                {error && (
                  <p
                    role="alert"
                    className="rounded border border-[color-mix(in_srgb,var(--accent-crimson)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent-crimson)_10%,transparent)] px-3 py-2 text-xs text-[var(--accent-crimson)]"
                  >
                    {error}
                  </p>
                )}

                {done && (
                  <p
                    role="status"
                    className="rounded border border-[color-mix(in_srgb,var(--accent-emerald)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent-emerald)_10%,transparent)] px-3 py-2 text-xs text-[var(--accent-emerald)]"
                  >
                    {done}
                  </p>
                )}

                <button
                  disabled={busy}
                  className="h-10 w-full rounded bg-[var(--accent-blue)] px-4 text-xs font-semibold text-[var(--text-on-accent)] transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {busy ? 'Authenticating…' : COPY[mode].action}
                </button>
              </form>

              <div className="mt-6 flex flex-wrap gap-x-4 gap-y-2 border-t border-[var(--border-subtle)] pt-4 text-xs text-[var(--text-muted)]">
                {mode !== 'login' && (
                  <Link
                    href={`/login${nextQuerySuffix}`}
                    className="hover:text-[var(--text-primary)]"
                  >
                    Already have an account? Sign in
                  </Link>
                )}
                {mode === 'login' && (
                  <>
                    <Link
                      href={`/signup${nextQuerySuffix}`}
                      className="hover:text-[var(--text-primary)]"
                    >
                      Create account
                    </Link>
                    <Link href="/verify-email" className="hover:text-[var(--text-primary)]">
                      Verify email
                    </Link>
                  </>
                )}
              </div>
            </>
          )}
        </div>
      </section>
    </main>
  )
}
