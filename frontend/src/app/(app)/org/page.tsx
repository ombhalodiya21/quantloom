'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { createOrganization, deleteOrganization, fetchOrganization, fetchOrganizations, updateOrganization } from '@/lib/api'
import type { OrganizationSummary } from '@/lib/types'

export default function OrganizationsPage() {
  const [organizations, setOrganizations] = useState<OrganizationSummary[]>([])
  const [selected, setSelected] = useState('')
  const [name, setName] = useState('')
  const [role, setRole] = useState<OrganizationSummary['role'] | null>(null)
  const [newName, setNewName] = useState('')
  const [message, setMessage] = useState('')

  const load = useCallback(async () => {
    try {
      const rows = await fetchOrganizations()
      setOrganizations(rows)
      const activeId = selected && rows.some((item) => item.id === selected) ? selected : rows[0]?.id || ''
      setSelected(activeId)
      if (activeId) {
        const org = await fetchOrganization(activeId)
        setName(org.name)
        setRole(org.role)
      }
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Unable to load organizations.') }
  }, [selected])

  useEffect(() => { void load() }, [load])
  useEffect(() => {
    if (!selected) return
    void fetchOrganization(selected).then((org) => { setName(org.name); setRole(org.role) }).catch((error: unknown) => setMessage(error instanceof Error ? error.message : 'Unable to load organization.'))
  }, [selected])

  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      const org = await createOrganization(newName)
      setOrganizations((rows) => [...rows, org])
      setSelected(org.id)
      setNewName('')
      setMessage('Organization created.')
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Create failed.') }
  }

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selected) return
    try {
      await updateOrganization(selected, name)
      setMessage('Organization profile updated.')
      await load()
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Update failed.') }
  }

  async function removeOrg() {
    if (!selected || !window.confirm(`Delete organization "${name}"? Shared org projects will transfer to their owners.`)) return
    try {
      await deleteOrganization(selected)
      setMessage('Organization deleted.')
      setSelected('')
      await load()
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Delete failed.') }
  }

  return <main className="mx-auto max-w-5xl space-y-6 px-4 py-8 text-[var(--text-primary)] sm:px-8"><header><p className="font-mono text-xs uppercase tracking-widest text-[var(--accent-emerald)]">Workspace</p><h1 className="mt-1 text-2xl font-semibold">Organizations</h1><p className="mt-2 text-sm text-[var(--text-muted)]">Manage team access to shared QuantLoom projects.</p></header>{message && <p role="status" className="rounded border border-[var(--border-subtle)] p-3 text-sm">{message}</p>}
    {organizations.length > 0 && <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"><label className="grid max-w-lg gap-2 text-sm">Organization<select value={selected} onChange={(event) => setSelected(event.target.value)} className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2">{organizations.map((org) => <option key={org.id} value={org.id}>{org.name} · {org.role}</option>)}</select></label>{role && <form onSubmit={save} className="mt-5 max-w-lg space-y-3"><label className="grid gap-2 text-sm">Organization name<input value={name} onChange={(event) => setName(event.target.value)} disabled={role === 'QUANT' || role === 'VIEWER'} maxLength={100} className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 disabled:opacity-60" /></label>{(role === 'OWNER' || role === 'ADMIN') && <button className="rounded bg-[var(--accent-blue)] px-4 py-2 text-sm font-semibold text-white">Save profile</button>}<Link href={`/org/members?org=${encodeURIComponent(selected.replace(/[^a-zA-Z0-9_-]/g, ''))}`} className="ml-3 inline-flex rounded border border-[var(--border-subtle)] px-4 py-2 text-sm">Manage members</Link>{role === 'OWNER' && <button type="button" onClick={() => void removeOrg()} className="ml-3 inline-flex rounded border border-rose-500/40 px-4 py-2 text-sm text-rose-400 hover:bg-rose-500/10">Delete organization</button>}</form>}</section>}
    <form onSubmit={create} className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"><h2 className="font-semibold">Create organization</h2><p className="mt-1 text-sm text-[var(--text-muted)]">You become the owner and control role assignments.</p><div className="mt-4 flex max-w-lg gap-2"><input value={newName} onChange={(event) => setNewName(event.target.value)} required maxLength={100} placeholder="Organization name" className="min-w-0 flex-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm" /><button className="rounded bg-[var(--accent-blue)] px-4 py-2 text-sm text-white">Create</button></div></form>
  </main>
}
