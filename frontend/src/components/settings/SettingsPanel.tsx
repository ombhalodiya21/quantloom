'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { resolveApiBaseUrl } from '@/lib/api'
import { base64urlToBuffer, serializeRegistrationCredential } from '@/lib/webauthn'

type Tab = 'profile' | 'tokens' | 'billing'

interface PasskeyItem {
  id: string
  label: string
  transports: string[]
  created_at: string
  last_used_at: string | null
}

export function SettingsPanel({ tab }: { tab: Tab }) {
  const [data, setData] = useState<Record<string, unknown> | null>(null)
  const [items, setItems] = useState<Record<string, unknown>[]>([])
  const [passkeys, setPasskeys] = useState<PasskeyItem[]>([])
  const [tokenOnce, setTokenOnce] = useState('')
  const [message, setMessage] = useState('')
  const [totpSetup, setTotpSetup] = useState<{ secret: string; provisioning_uri: string } | null>(
    null,
  )
  const [totpCode, setTotpCode] = useState('')
  const [disablePwd, setDisablePwd] = useState('')
  const [passkeyLabel, setPasskeyLabel] = useState('Primary Security Key')
  const [gdprConfirm, setGdprConfirm] = useState('')
  const [gdprPassword, setGdprPassword] = useState('')

  const call = useCallback(async (path: string, init?: RequestInit) => {
    const jwt =
      typeof window === 'undefined'
        ? ''
        : sessionStorage.getItem('quantloom_session_jwt_v1') || ''
    const response = await fetch(`${resolveApiBaseUrl()}${path}`, {
      ...init,
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        ...(jwt ? { Authorization: `Bearer ${jwt}` } : {}),
        ...init?.headers,
      },
    })
    const body = await response.json()
    if (!response.ok) {
      const msg =
        typeof body.detail === 'string'
          ? body.detail
          : body.detail?.code === 'EMAIL_NOT_VERIFIED'
            ? 'Verify your email at /verify-email to access this feature.'
            : body.detail?.detail || 'Request failed.'
      throw new Error(msg)
    }
    return body
  }, [])

  useEffect(() => {
    void (async () => {
      try {
        if (tab === 'profile') {
          const [me, keys] = await Promise.all([
            call('/api/auth/me'),
            call('/api/account/passkeys').catch(() => []),
          ])
          setData(me)
          setPasskeys(Array.isArray(keys) ? (keys as PasskeyItem[]) : [])
        }
        if (tab === 'tokens') setItems(await call('/api/account/tokens'))
        if (tab === 'billing') setData(await call('/api/billing/subscription'))
      } catch (error) {
        setMessage(error instanceof Error ? error.message : 'Unable to load settings.')
      }
    })()
  }, [tab, call])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setMessage('')
    const values = Object.fromEntries(new FormData(event.currentTarget).entries())
    try {
      if (tab === 'profile') {
        setData(await call('/api/account/profile', { method: 'PATCH', body: JSON.stringify(values) }))
      }
      if (tab === 'tokens') {
        const result = await call('/api/account/tokens', {
          method: 'POST',
          body: JSON.stringify({
            ...values,
            scopes: Array.from(new FormData(event.currentTarget).getAll('scopes')),
            expires_in_days: values.expires_in_days ? Number(values.expires_in_days) : null,
          }),
        })
        setTokenOnce(String(result.token))
        setItems(await call('/api/account/tokens'))
      }
      if (tab === 'billing') {
        await call('/api/billing/checkout', { method: 'POST', body: JSON.stringify(values) })
        setData(await call('/api/billing/subscription'))
      }
      setMessage('Saved.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not save.')
    }
  }

  async function changePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.currentTarget).entries())
    try {
      await call('/api/account/change-password', { method: 'POST', body: JSON.stringify(values) })
      setMessage('Password updated. Sign in again to refresh the account session.')
      sessionStorage.removeItem('quantloom_session_jwt_v1')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not change password.')
    }
  }

  async function startTotpSetup() {
    setMessage('')
    try {
      const res = (await call('/api/account/2fa/totp/setup', { method: 'POST' })) as {
        secret: string
        provisioning_uri: string
      }
      setTotpSetup(res)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Failed to initialize 2FA.')
    }
  }

  async function verifyTotpSetup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setMessage('')
    try {
      await call('/api/account/2fa/totp/verify', {
        method: 'POST',
        body: JSON.stringify({ code: totpCode }),
      })
      setTotpSetup(null)
      setTotpCode('')
      setData(await call('/api/auth/me'))
      setMessage('Two-factor authentication enabled.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Invalid authenticator code.')
    }
  }

  async function disableTotp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setMessage('')
    try {
      await call('/api/account/2fa/totp/disable', {
        method: 'POST',
        body: JSON.stringify({ code: totpCode, password: disablePwd }),
      })
      setTotpCode('')
      setDisablePwd('')
      setData(await call('/api/auth/me'))
      setMessage('Two-factor authentication disabled.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not disable 2FA.')
    }
  }

  async function registerPasskey() {
    setMessage('')
    if (typeof window === 'undefined' || !window.PublicKeyCredential) {
      setMessage('WebAuthn passkeys are not supported by this browser.')
      return
    }
    try {
      const init = (await call('/api/account/passkeys/register/options', {
        method: 'POST',
        body: JSON.stringify({ label: passkeyLabel }),
      })) as { challenge_id: string; options: string }
      const rawOpts = JSON.parse(init.options) as {
        challenge: string
        rp: { id?: string; name: string }
        user: { id: string; name: string; displayName: string }
        pubKeyCredParams: PublicKeyCredentialParameters[]
        excludeCredentials?: Array<{ id: string; type: PublicKeyCredentialType }>
        timeout?: number
        authenticatorSelection?: AuthenticatorSelectionCriteria
      }
      const created = (await navigator.credentials.create({
        publicKey: {
          ...rawOpts,
          challenge: base64urlToBuffer(rawOpts.challenge),
          user: {
            ...rawOpts.user,
            id: base64urlToBuffer(rawOpts.user.id),
          },
          excludeCredentials: (rawOpts.excludeCredentials || []).map((c) => ({
            ...c,
            id: base64urlToBuffer(c.id),
          })),
        },
      })) as PublicKeyCredential | null
      if (!created) {
        throw new Error('Passkey creation cancelled.')
      }
      await call('/api/account/passkeys/register/verify', {
        method: 'POST',
        body: JSON.stringify({
          challenge_id: init.challenge_id,
          label: passkeyLabel,
          credential: serializeRegistrationCredential(created),
        }),
      })
      setPasskeys((await call('/api/account/passkeys')) as PasskeyItem[])
      setMessage('Passkey registered.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Passkey registration failed.')
    }
  }

  async function removePasskey(id: string) {
    setMessage('')
    try {
      await call(`/api/account/passkeys/${id}`, { method: 'DELETE' })
      setPasskeys((await call('/api/account/passkeys')) as PasskeyItem[])
      setMessage('Passkey removed.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not remove passkey.')
    }
  }

  async function handleGdprExport() {
    setMessage('')
    try {
      const bundle = await call('/api/account/gdpr/export')
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `quantloom-gdpr-export-${new Date().toISOString().slice(0, 10)}.json`
      link.click()
      URL.revokeObjectURL(url)
      setMessage('GDPR data export downloaded.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not export account data.')
    }
  }

  async function handleGdprDelete(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setMessage('')
    try {
      await call('/api/account/gdpr/delete', {
        method: 'DELETE',
        body: JSON.stringify({
          confirm: gdprConfirm,
          password: gdprPassword || null,
        }),
      })
      sessionStorage.removeItem('quantloom_session_jwt_v1')
      window.location.href = '/'
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Account deletion failed.')
    }
  }

  const usage = data?.usage as Record<string, unknown> | undefined
  const totpEnabled = Boolean(data?.totp_enabled)

  return (
    <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 sm:p-7">
      <h1 className="text-xl font-semibold capitalize">
        {tab === 'tokens' ? 'API tokens' : tab}
      </h1>
      {message && (
        <p role="status" className="mt-3 text-sm text-[var(--accent-amber)]">
          {message}
        </p>
      )}

      {tab === 'profile' && (
        <>
          {Boolean(data?.is_global_admin) && (
            <span className="mt-3 inline-flex rounded border border-[var(--accent-amber)]/50 bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] px-2 py-1 font-mono text-[10px] text-[var(--accent-amber)]">
              GLOBAL ADMIN
            </span>
          )}
          <form key={String(data?.id || 'profile')} onSubmit={submit} className="mt-6 grid max-w-xl gap-4">
            {[
              ['full_name', 'Full name'],
              ['timezone', 'Timezone'],
            ].map(([name, label]) => (
              <label key={name} className="grid gap-1 text-xs text-[var(--text-muted)]">
                {label}
                <input
                  name={name}
                  defaultValue={String(data?.[name] || '')}
                  required
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
                />
              </label>
            ))}
            <label className="grid gap-1 text-xs text-[var(--text-muted)]">
              Theme preference
              <select
                name="theme_pref"
                defaultValue={String(data?.theme_pref || 'system')}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
              >
                <option>system</option>
                <option>light</option>
                <option>dark</option>
              </select>
            </label>
            <button className="w-fit rounded bg-[var(--accent-blue)] px-4 py-2 text-sm text-[var(--text-on-accent)]">
              Save profile
            </button>
          </form>

          <form
            onSubmit={changePassword}
            className="mt-10 grid max-w-xl gap-4 border-t border-[var(--border-subtle)] pt-6"
          >
            <h2 className="font-semibold">Change password</h2>
            {[
              ['current_password', 'Current password'],
              ['new_password', 'New password'],
            ].map(([name, label]) => (
              <label key={name} className="grid gap-1 text-xs text-[var(--text-muted)]">
                {label}
                <input
                  name={name}
                  type="password"
                  minLength={name === 'new_password' ? 12 : 1}
                  required
                  autoComplete={name === 'new_password' ? 'new-password' : 'current-password'}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
                />
              </label>
            ))}
            <button className="w-fit rounded border border-[var(--border-subtle)] px-4 py-2 text-sm">
              Update password
            </button>
          </form>

          <section className="mt-10 max-w-xl border-t border-[var(--border-subtle)] pt-6">
            <div className="flex items-center justify-between gap-4">
              <div>
                <h2 className="font-semibold">Two-Factor Authentication (TOTP)</h2>
                <p className="mt-1 text-xs text-[var(--text-muted)]">
                  Protect sign-in with an RFC 6238 authenticator app.
                </p>
              </div>
              <span
                className={`rounded px-2 py-0.5 font-mono text-[10px] ${
                  totpEnabled
                    ? 'border border-[var(--accent-emerald)]/40 text-[var(--accent-emerald)]'
                    : 'border border-[var(--border-subtle)] text-[var(--text-muted)]'
                }`}
              >
                {totpEnabled ? 'ENABLED' : 'OFF'}
              </span>
            </div>

            {!totpEnabled && !totpSetup && (
              <button
                type="button"
                onClick={startTotpSetup}
                className="mt-4 rounded bg-[var(--accent-blue)] px-4 py-2 text-sm text-[var(--text-on-accent)]"
              >
                Set up TOTP 2FA
              </button>
            )}

            {totpSetup && (
              <form onSubmit={verifyTotpSetup} className="mt-4 space-y-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4">
                <p className="text-xs text-[var(--text-muted)]">
                  Add this secret in your authenticator app and enter the 6-digit code:
                </p>
                <code className="block break-all rounded bg-[var(--bg-elevated)] p-2 font-mono text-xs">
                  {totpSetup.secret}
                </code>
                <input
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value)}
                  placeholder="6-digit code"
                  required
                  minLength={6}
                  maxLength={12}
                  className="w-48 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 font-mono text-sm tabular-nums"
                />
                <div className="flex gap-2">
                  <button className="rounded bg-[var(--accent-blue)] px-3 py-2 text-xs text-[var(--text-on-accent)]">
                    Verify &amp; Enable
                  </button>
                  <button
                    type="button"
                    onClick={() => setTotpSetup(null)}
                    className="rounded border border-[var(--border-subtle)] px-3 py-2 text-xs"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            )}

            {totpEnabled && (
              <form onSubmit={disableTotp} className="mt-4 grid gap-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4">
                <p className="text-xs text-[var(--text-muted)]">Disable TOTP 2FA</p>
                <div className="flex flex-wrap gap-3">
                  <input
                    type="password"
                    value={disablePwd}
                    onChange={(e) => setDisablePwd(e.target.value)}
                    placeholder="Account password"
                    required
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-sm"
                  />
                  <input
                    value={totpCode}
                    onChange={(e) => setTotpCode(e.target.value)}
                    placeholder="6-digit 2FA code"
                    required
                    className="w-40 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 font-mono text-sm tabular-nums"
                  />
                  <button className="rounded border border-[var(--accent-crimson)]/60 px-3 py-2 text-xs text-[var(--accent-crimson)]">
                    Disable 2FA
                  </button>
                </div>
              </form>
            )}
          </section>

          <section className="mt-10 max-w-xl border-t border-[var(--border-subtle)] pt-6">
            <h2 className="font-semibold">Passkeys (WebAuthn / FIDO2)</h2>
            <p className="mt-1 text-xs text-[var(--text-muted)]">
              Hardware security keys and biometric passkeys for passwordless sign-in.
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              <input
                value={passkeyLabel}
                onChange={(e) => setPasskeyLabel(e.target.value)}
                placeholder="Key label"
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
              />
              <button
                type="button"
                onClick={registerPasskey}
                className="rounded border border-[var(--border-subtle)] px-4 py-2 text-sm hover:border-[var(--accent-blue)]"
              >
                Register passkey
              </button>
            </div>
            <ul className="mt-4 divide-y divide-[var(--border-subtle)]">
              {passkeys.map((pk) => (
                <li key={pk.id} className="flex items-center justify-between py-2.5 text-sm">
                  <span>
                    {pk.label}{' '}
                    <span className="font-mono text-xs text-[var(--text-muted)]">
                      · {pk.created_at.slice(0, 10)}
                    </span>
                  </span>
                  <button
                    type="button"
                    onClick={() => void removePasskey(pk.id)}
                    className="text-xs text-[var(--accent-crimson)]"
                  >
                    Remove
                  </button>
                </li>
              ))}
              {!passkeys.length && (
                <li className="py-2.5 text-xs text-[var(--text-muted)]">No passkeys registered.</li>
              )}
            </ul>
          </section>

          <section className="mt-10 max-w-xl border-t border-[var(--border-subtle)] pt-6">
            <h2 className="font-semibold">Privacy &amp; GDPR Data Portability</h2>
            <p className="mt-1 text-xs text-[var(--text-muted)]">
              Export all profile, strategy project metadata, and audit history or permanently erase your account.
            </p>
            <div className="mt-4">
              <button
                type="button"
                onClick={handleGdprExport}
                className="rounded border border-[var(--border-subtle)] px-4 py-2 text-sm hover:border-[var(--accent-blue)]"
              >
                Download GDPR JSON export
              </button>
            </div>
            <form
              onSubmit={handleGdprDelete}
              className="mt-5 grid gap-3 rounded border border-[var(--accent-crimson)]/40 bg-[var(--bg-canvas)] p-4"
            >
              <p className="text-xs font-medium text-[var(--accent-crimson)]">
                Danger zone — type DELETE MY ACCOUNT to permanently erase your account
              </p>
              <div className="flex flex-wrap gap-2">
                <input
                  value={gdprConfirm}
                  onChange={(e) => setGdprConfirm(e.target.value)}
                  placeholder="DELETE MY ACCOUNT"
                  required
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 font-mono text-xs"
                />
                <input
                  type="password"
                  value={gdprPassword}
                  onChange={(e) => setGdprPassword(e.target.value)}
                  placeholder="Account password (if not OAuth)"
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-xs"
                />
                <button className="rounded bg-[var(--accent-crimson)] px-3 py-2 text-xs font-medium text-[var(--text-on-accent)]">
                  Erase account
                </button>
              </div>
            </form>
          </section>
        </>
      )}

      {tab === 'tokens' && (
        <>
          <form onSubmit={submit} className="mt-6 grid max-w-xl gap-3">
            <input
              name="name"
              required
              placeholder="Token name"
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
            />
            <fieldset className="flex flex-wrap gap-4 text-sm">
              {['read', 'backtest', 'paper', 'live'].map((scope) => (
                <label key={scope} className="flex gap-2">
                  <input type="checkbox" name="scopes" value={scope} defaultChecked={scope === 'read'} />
                  {scope}
                </label>
              ))}
            </fieldset>
            <label className="text-xs text-[var(--text-muted)]">
              Expires in days (optional)
              <input
                name="expires_in_days"
                type="number"
                min="1"
                max="365"
                className="ml-2 w-24 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
              />
            </label>
            <button className="w-fit rounded bg-[var(--accent-blue)] px-4 py-2 text-sm text-[var(--text-on-accent)]">
              Create token
            </button>
          </form>
          {tokenOnce && (
            <div role="dialog" aria-modal="true" className="mt-5 rounded border border-[var(--accent-amber)] p-4">
              <p className="text-sm">Copy this token now. It will not be shown again.</p>
              <code className="my-3 block break-all font-mono text-xs">{tokenOnce}</code>
              <button
                onClick={() => {
                  void navigator.clipboard.writeText(tokenOnce)
                  setTokenOnce('')
                }}
                className="rounded bg-[var(--accent-blue)] px-3 py-2 text-sm text-[var(--text-on-accent)]"
              >
                Copy and close
              </button>
            </div>
          )}
          <ul className="mt-7 divide-y divide-[var(--border-subtle)]">
            {items.map((item) => (
              <li key={String(item.id)} className="flex items-center justify-between py-3 text-sm">
                <span>
                  {String(item.name)} · {String(item.prefix)} · {(item.scopes as string[]).join(', ')}
                </span>
                <button
                  onClick={() =>
                    void call(`/api/account/tokens/${String(item.id)}`, { method: 'DELETE' })
                      .then(() => call('/api/account/tokens'))
                      .then(setItems)
                  }
                  className="text-[var(--accent-crimson)]"
                >
                  Revoke
                </button>
              </li>
            ))}
          </ul>
        </>
      )}

      {tab === 'billing' && (
        <>
          <p className="mt-3 text-sm text-[var(--text-muted)]">
            Self-hosted plan changes are local demo switches; no payment is collected.
          </p>
          <form onSubmit={submit} className="mt-6 flex flex-wrap items-center gap-3">
            <select
              key={String(data?.plan || 'self_hosted')}
              name="plan"
              defaultValue={String(data?.plan || 'self_hosted')}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2 text-sm"
            >
              <option value="self_hosted">Self-hosted · $0</option>
              <option value="pro">Pro Cloud · preview</option>
              <option value="team">Team · preview</option>
            </select>
            <button className="rounded bg-[var(--accent-blue)] px-4 py-2 text-sm text-[var(--text-on-accent)]">
              Update plan
            </button>
          </form>
          <section className="mt-7 space-y-4 rounded border border-[var(--border-subtle)] p-4">
            <div>
              <div className="flex justify-between text-sm">
                <span>Active API tokens</span>
                <span className="font-mono tabular-nums">
                  {String(usage?.api_tokens ?? 0)} / {String(usage?.api_tokens_limit ?? 10)}
                </span>
              </div>
              <div className="mt-2 h-2 overflow-hidden rounded bg-[var(--bg-elevated)]">
                <div
                  className="h-full rounded bg-[var(--accent-emerald)]"
                  style={{
                    width: `${Math.min(
                      100,
                      (100 * Number(usage?.api_tokens ?? 0)) / Number(usage?.api_tokens_limit ?? 10),
                    )}%`,
                  }}
                />
              </div>
            </div>
            <div>
              <div className="flex justify-between text-sm">
                <span>Daily API requests</span>
                <span className="font-mono tabular-nums">
                  {String(usage?.api_requests_today ?? 0)} / {String(usage?.api_requests_limit ?? 10000)}
                </span>
              </div>
              <div className="mt-2 h-2 overflow-hidden rounded bg-[var(--bg-elevated)]">
                <div
                  className="h-full rounded bg-[var(--accent-blue)]"
                  style={{
                    width: `${Math.min(
                      100,
                      (100 * Number(usage?.api_requests_today ?? 0)) /
                        Number(usage?.api_requests_limit ?? 10000),
                    )}%`,
                  }}
                />
              </div>
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              Token and daily request metering by plan.
            </p>
          </section>
          <h2 className="mt-8 text-sm font-semibold">Invoice history</h2>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead className="text-xs text-[var(--text-muted)]">
                <tr>
                  <th className="border-b border-[var(--border-subtle)] py-2">Invoice</th>
                  <th className="border-b border-[var(--border-subtle)] py-2">Date</th>
                  <th className="border-b border-[var(--border-subtle)] py-2">Amount</th>
                  <th className="border-b border-[var(--border-subtle)] py-2">Status</th>
                </tr>
              </thead>
              <tbody>
                {((data?.invoices as Array<Record<string, unknown>> | undefined) || []).map(
                  (invoice, index) => (
                    <tr key={String(invoice.id || index)}>
                      <td className="border-b border-[var(--border-subtle)] py-2">
                        {String(invoice.id || 'Invoice')}
                      </td>
                      <td className="border-b border-[var(--border-subtle)] py-2 font-mono tabular-nums">
                        {String(invoice.date || '—')}
                      </td>
                      <td className="border-b border-[var(--border-subtle)] py-2 font-mono tabular-nums">
                        {String(invoice.amount || '—')}
                      </td>
                      <td className="border-b border-[var(--border-subtle)] py-2">
                        {String(invoice.status || '—')}
                      </td>
                    </tr>
                  ),
                )}
              </tbody>
            </table>
            {!((data?.invoices as unknown[] | undefined) || []).length && (
              <p className="py-3 text-sm text-[var(--text-muted)]">No invoices recorded.</p>
            )}
          </div>
        </>
      )}
    </div>
  )
}
