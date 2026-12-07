'use client'

import { FormEvent, useEffect, useState } from 'react'

type Tab = 'profile' | 'tokens' | 'billing'
const api = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

export function SettingsPanel({ tab }: { tab: Tab }) {
  const [data, setData] = useState<Record<string, unknown> | null>(null)
  const [items, setItems] = useState<Record<string, unknown>[]>([])
  const [tokenOnce, setTokenOnce] = useState('')
  const [message, setMessage] = useState('')
  async function call(path: string, init?: RequestInit) {
    const jwt = typeof window === 'undefined' ? '' : sessionStorage.getItem('quantloom_session_jwt_v1') || ''
    const response = await fetch(`${api}${path}`, { ...init, credentials: 'include', headers: { 'Content-Type': 'application/json', ...(jwt ? { Authorization: `Bearer ${jwt}` } : {}), ...init?.headers } })
    const body = await response.json()
    if (!response.ok) {
      const msg = typeof body.detail === 'string'
        ? body.detail
        : body.detail?.code === 'EMAIL_NOT_VERIFIED'
          ? 'Verify your email at /verify-email to access this feature.'
          : body.detail?.detail || 'Request failed.'
      throw new Error(msg)
    }
    return body
  }
  useEffect(() => {
    void (async () => {
      try {
        if (tab === 'profile') setData(await call('/api/auth/me'))
        if (tab === 'tokens') setItems(await call('/api/account/tokens'))
        if (tab === 'billing') setData(await call('/api/billing/subscription'))
      } catch (error) { setMessage(error instanceof Error ? error.message : 'Unable to load settings.') }
    })()
  }, [tab])
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setMessage('')
    const values = Object.fromEntries(new FormData(event.currentTarget).entries())
    try {
      if (tab === 'profile') setData(await call('/api/account/profile', { method: 'PATCH', body: JSON.stringify(values) }))
      if (tab === 'tokens') {
        const result = await call('/api/account/tokens', { method: 'POST', body: JSON.stringify({ ...values, scopes: Array.from(new FormData(event.currentTarget).getAll('scopes')), expires_in_days: values.expires_in_days ? Number(values.expires_in_days) : null }) })
        setTokenOnce(String(result.token)); setItems(await call('/api/account/tokens'))
      }
      if (tab === 'billing') {
        await call('/api/billing/checkout', { method: 'POST', body: JSON.stringify(values) })
        setData(await call('/api/billing/subscription'))
      }
      setMessage('Saved.')
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Could not save.') }
  }
  async function changePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.currentTarget).entries())
    try {
      await call('/api/account/change-password', { method: 'POST', body: JSON.stringify(values) })
      setMessage('Password updated. Sign in again to refresh the account session.')
      sessionStorage.removeItem('quantloom_session_jwt_v1')
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Could not change password.') }
  }
  return <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 sm:p-7"><h1 className="text-xl font-semibold capitalize">{tab === 'tokens' ? 'API tokens' : tab}</h1>{message && <p role="status" className="mt-3 text-sm text-[var(--accent-amber)]">{message}</p>}
    {tab === 'profile' && <>{Boolean(data?.is_global_admin) && <span className="mt-3 inline-flex rounded border border-[var(--accent-amber)]/50 bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] px-2 py-1 font-mono text-[10px] text-[var(--accent-amber)]">GLOBAL ADMIN</span>}<form key={String(data?.id || 'profile')} onSubmit={submit} className="mt-6 grid max-w-xl gap-4">{[['full_name', 'Full name'], ['timezone', 'Timezone']].map(([name, label]) => <label key={name} className="grid gap-1 text-xs text-[var(--text-muted)]">{label}<input name={name} defaultValue={String(data?.[name] || '')} required className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]" /></label>)}<label className="grid gap-1 text-xs text-[var(--text-muted)]">Theme preference<select name="theme_pref" defaultValue={String(data?.theme_pref || 'system')} className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"><option>system</option><option>light</option><option>dark</option></select></label><button className="w-fit rounded bg-[var(--accent-blue)] px-4 py-2 text-sm text-white">Save profile</button></form><form onSubmit={changePassword} className="mt-10 grid max-w-xl gap-4 border-t border-[var(--border-subtle)] pt-6"><h2 className="font-semibold">Change password</h2>{[['current_password', 'Current password'], ['new_password', 'New password']].map(([name, label]) => <label key={name} className="grid gap-1 text-xs text-[var(--text-muted)]">{label}<input name={name} type="password" minLength={name === 'new_password' ? 12 : 1} required autoComplete={name === 'new_password' ? 'new-password' : 'current-password'} className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]" /></label>)}<button className="w-fit rounded border border-[var(--border-subtle)] px-4 py-2 text-sm">Update password</button></form></>}
    {tab === 'tokens' && <><form onSubmit={submit} className="mt-6 grid max-w-xl gap-3"><input name="name" required placeholder="Token name" className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm" /><fieldset className="flex flex-wrap gap-4 text-sm">{['read', 'backtest', 'paper', 'live'].map((scope) => <label key={scope} className="flex gap-2"><input type="checkbox" name="scopes" value={scope} defaultChecked={scope === 'read'} />{scope}</label>)}</fieldset><label className="text-xs text-[var(--text-muted)]">Expires in days (optional)<input name="expires_in_days" type="number" min="1" max="365" className="ml-2 w-24 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1" /></label><button className="w-fit rounded bg-[var(--accent-blue)] px-4 py-2 text-sm text-white">Create token</button></form>{tokenOnce && <div role="dialog" aria-modal="true" className="mt-5 rounded border border-[var(--accent-amber)] p-4"><p className="text-sm">Copy this token now. It will not be shown again.</p><code className="my-3 block break-all font-mono text-xs">{tokenOnce}</code><button onClick={() => { void navigator.clipboard.writeText(tokenOnce); setTokenOnce('') }} className="rounded bg-[var(--accent-blue)] px-3 py-2 text-sm text-white">Copy and close</button></div>}<ul className="mt-7 divide-y divide-[var(--border-subtle)]">{items.map((item) => <li key={String(item.id)} className="flex items-center justify-between py-3 text-sm"><span>{String(item.name)} · {String(item.prefix)} · {(item.scopes as string[]).join(', ')}</span><button onClick={() => void call(`/api/account/tokens/${String(item.id)}`, { method: 'DELETE' }).then(() => call('/api/account/tokens')).then(setItems)} className="text-[var(--accent-crimson)]">Revoke</button></li>)}</ul></>}
    {tab === 'billing' && <><p className="mt-3 text-sm text-[var(--text-muted)]">Self-hosted plan changes are local demo switches; no payment is collected.</p><form onSubmit={submit} className="mt-6 flex flex-wrap items-center gap-3"><select key={String(data?.plan || 'self_hosted')} name="plan" defaultValue={String(data?.plan || 'self_hosted')} className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2 text-sm"><option value="self_hosted">Self-hosted · $0</option><option value="pro">Pro Cloud · preview</option><option value="team">Team · preview</option></select><button className="rounded bg-[var(--accent-blue)] px-4 py-2 text-sm text-white">Update plan</button></form><section className="mt-7 rounded border border-[var(--border-subtle)] p-4"><div className="flex justify-between text-sm"><span>Active API tokens</span><span className="font-mono tabular-nums">{String((data?.usage as Record<string, unknown> | undefined)?.api_tokens ?? 0)} / {String((data?.usage as Record<string, unknown> | undefined)?.api_tokens_limit ?? 10)}</span></div><div className="mt-3 h-2 overflow-hidden rounded bg-[var(--bg-elevated)]"><div className="h-full rounded bg-[var(--accent-emerald)]" style={{ width: `${Math.min(100, 100 * Number((data?.usage as Record<string, unknown> | undefined)?.api_tokens ?? 0) / Number((data?.usage as Record<string, unknown> | undefined)?.api_tokens_limit ?? 10))}%` }} /></div><p className="mt-2 text-xs text-[var(--text-muted)]">Token quota by plan; reset usage when tokens are revoked.</p></section><h2 className="mt-8 text-sm font-semibold">Invoice history</h2><div className="mt-3 overflow-x-auto"><table className="w-full border-collapse text-left text-sm"><thead className="text-xs text-[var(--text-muted)]"><tr><th className="border-b border-[var(--border-subtle)] py-2">Invoice</th><th className="border-b border-[var(--border-subtle)] py-2">Date</th><th className="border-b border-[var(--border-subtle)] py-2">Amount</th><th className="border-b border-[var(--border-subtle)] py-2">Status</th></tr></thead><tbody>{((data?.invoices as Array<Record<string, unknown>> | undefined) || []).map((invoice, index) => <tr key={String(invoice.id || index)}><td className="border-b border-[var(--border-subtle)] py-2">{String(invoice.id || 'Invoice')}</td><td className="border-b border-[var(--border-subtle)] py-2 font-mono tabular-nums">{String(invoice.date || '—')}</td><td className="border-b border-[var(--border-subtle)] py-2 font-mono tabular-nums">{String(invoice.amount || '—')}</td><td className="border-b border-[var(--border-subtle)] py-2">{String(invoice.status || '—')}</td></tr>)}</tbody></table>{(!((data?.invoices as unknown[] | undefined) || []).length) && <p className="py-3 text-sm text-[var(--text-muted)]">No invoices recorded.</p>}</div></>}
  </div>
}
