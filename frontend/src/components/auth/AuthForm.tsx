'use client'

import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { FormEvent, useState } from 'react'
import { QuantLoomLockup } from '@/components/brand/QuantLoomLockup'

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
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(''); setDone(''); setBusy(true)
    const values = Object.fromEntries(new FormData(event.currentTarget).entries())
    const path = `/api/auth/${mode}`
    try {
      const response = await fetch(`${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'}${path}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'include', body: JSON.stringify(values),
      })
      const result = await response.json()
      if (!response.ok) {
        const detail = typeof result.detail === 'string'
          ? result.detail
          : result.detail?.code === 'EMAIL_NOT_VERIFIED'
            ? 'Verify your email at /verify-email to continue.'
            : result.detail?.detail || 'Could not complete the request.'
        throw new Error(detail)
      }
      if (mode === 'login') {
        sessionStorage.setItem('quantloom_session_jwt_v1', result.access_token)
        const next = search.get('next') || '/lab'
        router.replace(next.startsWith('/') && !next.startsWith('//') ? next : '/lab')
      } else setDone(mode === 'signup' ? 'Check your email for a verification link.' : mode === 'verify-email' ? 'Email verified. You can sign in now.' : 'If the account exists, an email has been sent.')
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Request failed.') }
    finally { setBusy(false) }
  }
  const fields = mode === 'signup' ? ['full_name', 'email', 'password'] : mode === 'login' ? ['email', 'password'] : mode === 'forgot-password' ? ['email'] : mode === 'reset-password' ? ['token', 'password'] : ['token']
  return <main className="grid min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] lg:grid-cols-[1fr_1fr]">
    <aside className="hidden flex-col justify-between border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 lg:flex"><QuantLoomLockup size={38} /><div><p className="font-mono text-xs uppercase tracking-[.25em] text-[var(--accent-emerald)]">Research with discipline</p><h2 className="mt-4 max-w-lg text-4xl font-semibold">A focused workspace for systematic trading.</h2><p className="mt-4 max-w-md text-sm leading-6 text-[var(--text-muted)]">Backtest, validate, and manage execution with explicit risk controls.</p></div><span className="text-xs text-[var(--text-muted)]">Om Bhalodiya · QuantLoom</span></aside>
    <section className="flex items-center justify-center p-6"><div className="w-full max-w-md"><div className="mb-8 lg:hidden"><QuantLoomLockup size={34} /></div><h1 className="text-3xl font-semibold">{copy[mode].title}</h1><p className="mt-2 text-sm text-[var(--text-muted)]">{copy[mode].description}</p>
      <form className="mt-8 space-y-4" onSubmit={submit}>{fields.map((name) => <label key={name} className="block text-sm capitalize text-[var(--text-muted)]">{name.replace('_', ' ')}<input name={name} required type={name === 'password' ? 'password' : name === 'email' ? 'email' : 'text'} defaultValue={name === 'token' ? search.get('token') || '' : undefined} minLength={name === 'password' ? 12 : undefined} autoComplete={name === 'password' ? (mode === 'login' ? 'current-password' : 'new-password') : name === 'email' ? 'email' : undefined} className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-3 text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]" /></label>)}
        {error && <p role="alert" className="text-sm text-[var(--accent-crimson)]">{error}</p>}{done && <p role="status" className="text-sm text-[var(--accent-emerald)]">{done}</p>}<button disabled={busy} className="w-full rounded-md bg-[var(--accent-blue)] px-4 py-3 text-sm font-semibold text-white disabled:opacity-60">{busy ? 'Working…' : copy[mode].action}</button></form>
      <div className="mt-6 flex flex-wrap gap-x-4 gap-y-2 text-sm text-[var(--text-muted)]">{mode !== 'login' && <Link href="/login">Sign in</Link>}{mode === 'login' && <><Link href="/signup">Create account</Link><Link href="/forgot-password">Forgot password?</Link><Link href="/verify-email">Verify email</Link></>}{mode === 'signup' && <Link href="/verify-email">Verify email</Link>}</div>
    </div></section></main>
}
