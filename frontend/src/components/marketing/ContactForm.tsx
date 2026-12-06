'use client'

import { useState } from 'react'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

export function ContactForm() {
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState('')
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setResult('')
    const form = event.currentTarget
    const values = Object.fromEntries(new FormData(form).entries())
    try {
      const response = await fetch(`${API_URL}/api/public/contact`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values) })
      const body = await response.json().catch(() => ({})) as { detail?: string }
      if (!response.ok) throw new Error(response.status === 429 ? 'Too many requests. Please try again later.' : body.detail || 'Message could not be sent.')
      form.reset()
      setResult('Your message was received.')
    } catch (error) {
      setResult(error instanceof Error ? error.message : 'The contact service is unavailable.')
    } finally {
      setBusy(false)
    }
  }
  const fieldClass = 'mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)] outline-none focus:border-[var(--accent-blue)]'
  return <form onSubmit={submit} className="space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"><div><label htmlFor="contact-name" className="text-xs font-medium">Name</label><input id="contact-name" name="name" required maxLength={120} autoComplete="name" className={fieldClass} /></div><div><label htmlFor="contact-email" className="text-xs font-medium">Email</label><input id="contact-email" name="email" type="email" required maxLength={254} autoComplete="email" className={fieldClass} /></div><div><label htmlFor="contact-subject" className="text-xs font-medium">Subject</label><input id="contact-subject" name="subject" required minLength={3} maxLength={160} className={fieldClass} /></div><div><label htmlFor="contact-message" className="text-xs font-medium">Message</label><textarea id="contact-message" name="message" required minLength={10} maxLength={5000} rows={6} className={fieldClass} /></div><button disabled={busy} className="rounded-md bg-[var(--accent-blue)] px-4 py-2.5 text-xs font-semibold text-[var(--text-on-accent)] disabled:opacity-50">{busy ? 'Sending...' : 'Send message'}</button><p aria-live="polite" className="min-h-5 text-xs text-[var(--text-muted)]">{result}</p><p className="text-[10px] leading-5 text-[var(--text-muted)]">Your message and contact details are stored so the maintainer can reply. Do not include passwords, API keys, or financial account information.</p></form>
}
