'use client'

import { FormEvent, ReactNode, useCallback, useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import { PanelCard } from '@/components/ui/PanelCard'
import { TopNav } from '@/components/TopNav'
import {
  fetchAdminAuditLogs,
  fetchAdminOverview,
  fetchAdminUsers,
  fetchCurrentUser,
  resendAdminVerification,
  updateAdminUser,
} from '@/lib/api'
import type { AccountUser, AdminAuditEvent, AdminOverview, AdminUser } from '@/lib/types'

type Tab = 'overview' | 'users' | 'audit'

function StatusPill({ good, children }: { good: boolean; children: ReactNode }) {
  return <span className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-semibold ${good ? 'border-[var(--accent-emerald)]/40 bg-[color-mix(in_srgb,var(--accent-emerald)_10%,transparent)] text-[var(--accent-emerald)]' : 'border-[var(--accent-amber)]/40 bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] text-[var(--accent-amber)]'}`}>{children}</span>
}

export default function AdminPage() {
  const router = useRouter()
  const [current, setCurrent] = useState<AccountUser | null>(null)
  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const [users, setUsers] = useState<AdminUser[]>([])
  const [audit, setAudit] = useState<AdminAuditEvent[]>([])
  const [query, setQuery] = useState('')
  const [tab, setTab] = useState<Tab>('overview')
  const [busyId, setBusyId] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [loading, setLoading] = useState(true)

  const loadAdminData = useCallback(async (search = '') => {
    const [summary, userPage, events] = await Promise.all([
      fetchAdminOverview(),
      fetchAdminUsers(search),
      fetchAdminAuditLogs(),
    ])
    setOverview(summary)
    setUsers(userPage.items)
    setAudit(events.items)
  }, [])

  useEffect(() => {
    let active = true
    void fetchCurrentUser().then(async (account) => {
      if (!active) return
      if (!account.is_global_admin || account.role !== 'GLOBAL_ADMIN') {
        router.replace('/projects')
        return
      }
      setCurrent(account)
      await loadAdminData()
    }).catch(() => router.replace('/projects')).finally(() => active && setLoading(false))
    return () => { active = false }
  }, [loadAdminData, router])

  async function runAction(user: AdminUser, action: 'verify' | 'active' | 'role' | 'resend') {
    setError('')
    setNotice('')
    setBusyId(user.id)
    try {
      if (action === 'resend') {
        const result = await resendAdminVerification(user.id)
        setNotice(result.message)
      } else if (action === 'verify') {
        await updateAdminUser(user.id, { email_verified: !user.email_verified })
      } else if (action === 'active') {
        await updateAdminUser(user.id, { is_active: !user.is_active })
      } else {
        await updateAdminUser(user.id, { role: user.is_global_admin ? 'USER' : 'GLOBAL_ADMIN' })
      }
      await loadAdminData(query)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The requested admin action failed.')
    } finally {
      setBusyId('')
    }
  }

  async function searchUsers(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    try {
      const results = await fetchAdminUsers(query)
      setUsers(results.items)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not search users.')
    }
  }

  if (loading || !current) {
    return <main className="p-8 text-sm text-[var(--text-muted)]">Loading administrator console…</main>
  }

  const activeRuns = (overview?.active_paper_runs || 0) + (overview?.active_live_runs || 0)
  const healthLabel = overview?.broker_health.some((broker) => broker.configured) ? 'Providers configured' : 'Sandbox ready'

  return (
    <>
    <TopNav environment="backtest" showWorkspaceSections={false} />
    <main className="mx-auto max-w-[1600px] space-y-5 p-4 pb-28 text-[var(--text-primary)] md:p-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div><p className="font-mono text-[10px] uppercase tracking-[.2em] text-[var(--accent-amber)]">Global administrator</p><h1 className="mt-1 text-2xl font-semibold">QuantLoom Admin</h1><p className="mt-1 text-sm text-[var(--text-muted)]">Account access, verification, and security events.</p></div>
        <span className="rounded border border-[var(--accent-amber)]/50 bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] px-2.5 py-1 font-mono text-[10px] text-[var(--accent-amber)]">GLOBAL ADMIN</span>
      </header>
      <nav className="flex gap-1 border-b border-[var(--border-subtle)]" aria-label="Admin sections">
        {(['overview', 'users', 'audit'] as const).map((item) => <button key={item} onClick={() => setTab(item)} className={`border-b-2 px-3 py-2 text-xs font-semibold capitalize ${tab === item ? 'border-[var(--accent-blue)] text-[var(--accent-blue)]' : 'border-transparent text-[var(--text-muted)]'}`}>{item === 'audit' ? 'Audit Log' : item}</button>)}
      </nav>
      {error && <p role="alert" className="rounded border border-[var(--accent-crimson)]/40 p-3 text-sm text-[var(--accent-crimson)]">{error}</p>}
      {notice && <p role="status" className="rounded border border-[var(--accent-emerald)]/40 p-3 text-sm text-[var(--accent-emerald)]">{notice}</p>}

      {tab === 'overview' && overview && <>
        <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[
            ['Total users', overview.users_total],
            ['Verified users', overview.users_verified],
            ['Active runs', activeRuns],
            ['System mode', overview.sandbox_mode],
          ].map(([label, value]) => <PanelCard key={String(label)} className="p-4"><p className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">{label}</p><p className="mt-2 font-mono text-xl font-semibold tabular-nums">{value}</p></PanelCard>)}
        </section>
        <PanelCard title="System health" className="p-4">
          <p className="mb-3 text-xs text-[var(--text-muted)]">{overview.projects_active} projects · {overview.active_paper_runs} paper runs · {overview.active_live_runs} live runs</p>
          <div className="flex flex-wrap items-center gap-3"><StatusPill good>{healthLabel}</StatusPill><span className="text-xs text-[var(--text-muted)]">Unverified accounts: <span className="font-mono tabular-nums">{overview.users_unverified}</span></span>{overview.broker_health.map((provider) => <StatusPill key={provider.provider} good={provider.configured}>{provider.provider}: {provider.configured ? provider.badge || 'configured' : 'not configured'}</StatusPill>)}</div>
        </PanelCard>
      </>}

      {tab === 'users' && <PanelCard title="User management" className="overflow-hidden">
        <p className="border-b border-[var(--border-subtle)] px-3 py-2 text-[10px] text-[var(--text-muted)]">{users.length} users shown · self-lockout actions are disabled</p>
        <form onSubmit={searchUsers} className="flex gap-2 border-b border-[var(--border-subtle)] p-3"><input value={query} onChange={(event) => setQuery(event.target.value)} aria-label="Search by name or email" placeholder="Search name or email" className="min-w-0 flex-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs" /><button className="rounded border border-[var(--border-subtle)] px-3 py-2 text-xs">Search</button></form>
        <div className="overflow-x-auto"><table className="w-full min-w-[1050px] text-left text-xs"><thead className="sticky top-0 bg-[var(--bg-elevated)] text-[var(--text-muted)]"><tr>{['Account', 'Role', 'Email status', 'Access', 'Actions'].map((heading) => <th key={heading} className="px-3 py-2 font-medium">{heading}</th>)}</tr></thead><tbody className="divide-y divide-[var(--border-subtle)]">
          {users.map((user) => {
            const self = user.id === current.id
            const disabled = self || busyId === user.id
            return <tr key={user.id} className="align-top"><td className="px-3 py-3"><strong>{user.full_name}</strong><div className="mt-1 font-mono text-[10px] text-[var(--text-muted)]">{user.email}</div>{self && <span className="mt-1 inline-block text-[9px] text-[var(--accent-blue)]">You</span>}</td><td className="px-3 py-3"><StatusPill good={user.is_global_admin}>{user.role}</StatusPill></td><td className="px-3 py-3"><StatusPill good={user.email_verified}>{user.email_verified ? 'Verified' : 'Unverified'}</StatusPill></td><td className="px-3 py-3"><StatusPill good={user.is_active}>{user.is_active ? 'Active' : 'Suspended'}</StatusPill></td><td className="px-3 py-3"><div className="flex flex-wrap gap-1.5">
              <button disabled={disabled || user.is_global_admin} onClick={() => void runAction(user, 'verify')} className="rounded border border-[var(--border-subtle)] px-2 py-1 disabled:opacity-40">{user.email_verified ? 'Unverify' : 'Verify'}</button>
              <button disabled={disabled} onClick={() => void runAction(user, 'active')} className="rounded border border-[var(--border-subtle)] px-2 py-1 disabled:opacity-40">{user.is_active ? 'Suspend' : 'Activate'}</button>
              <button disabled={disabled} onClick={() => void runAction(user, 'role')} className="rounded border border-[var(--border-subtle)] px-2 py-1 disabled:opacity-40">{user.is_global_admin ? 'Demote' : 'Promote'}</button>
              {!user.email_verified && <button disabled={disabled} onClick={() => void runAction(user, 'resend')} className="rounded border border-[var(--border-subtle)] px-2 py-1 disabled:opacity-40">Resend</button>}
            </div></td></tr>
          })}
        </tbody></table></div>
      </PanelCard>}

      {tab === 'audit' && <PanelCard title="Immutable audit log" className="overflow-hidden">
        <p className="border-b border-[var(--border-subtle)] px-3 py-2 text-[10px] text-[var(--text-muted)]">{audit.length} recent security events</p>
        <div className="overflow-x-auto"><table className="w-full min-w-[800px] text-left text-xs"><thead className="bg-[var(--bg-elevated)] text-[var(--text-muted)]"><tr>{['Time', 'Event', 'Actor', 'Target', 'Details'].map((heading) => <th key={heading} className="px-3 py-2 font-medium">{heading}</th>)}</tr></thead><tbody className="divide-y divide-[var(--border-subtle)]">{audit.map((entry) => <tr key={entry.id}><td className="whitespace-nowrap px-3 py-2 font-mono tabular-nums text-[var(--text-muted)]">{new Date(entry.created_at).toLocaleString()}</td><td className="px-3 py-2 font-mono">{entry.event_type}</td><td className="px-3 py-2 font-mono text-[var(--text-muted)]">{entry.actor_user_id || 'system'}</td><td className="px-3 py-2">{entry.target_type || '—'} {entry.target_id || ''}</td><td className="max-w-[320px] truncate px-3 py-2 font-mono text-[var(--text-muted)]">{JSON.stringify(entry.details)}</td></tr>)}</tbody></table></div>
      </PanelCard>}
    </main>
    </>
  )
}
