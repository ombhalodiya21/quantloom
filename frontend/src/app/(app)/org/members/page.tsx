'use client'

import { useEffect, useState } from 'react'
import {
  addOrganizationMember,
  changeOrganizationMemberRole,
  fetchOrganizationMembers,
  fetchOrganizations,
  removeOrganizationMember,
  type OrganizationMember,
} from '@/lib/api'
import type { OrganizationSummary } from '@/lib/types'

export default function OrganizationMembersPage() {
  const [organizations, setOrganizations] = useState<OrganizationSummary[]>([])
  const [orgId, setOrgId] = useState('')
  const [members, setMembers] = useState<OrganizationMember[]>([])
  const [inviteOpen, setInviteOpen] = useState(false)
  const [message, setMessage] = useState('')
  const org = organizations.find((item) => item.id === orgId)
  const canManage = org?.role === 'OWNER' || org?.role === 'ADMIN'

  useEffect(() => {
    void fetchOrganizations().then((rows) => {
      setOrganizations(rows)
      const requested = new URLSearchParams(window.location.search).get('org')
      setOrgId(rows.find((row) => row.id === requested)?.id || rows[0]?.id || '')
    }).catch((error: unknown) => setMessage(error instanceof Error ? error.message : 'Unable to load organizations.'))
  }, [])

  useEffect(() => {
    if (!orgId) { setMembers([]); return }
    void fetchOrganizationMembers(orgId).then(setMembers).catch((error: unknown) => setMessage(error instanceof Error ? error.message : 'Unable to load members.'))
  }, [orgId])

  async function invite(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    try {
      await addOrganizationMember(orgId, String(data.get('email')), String(data.get('role')) as 'ADMIN' | 'QUANT' | 'VIEWER')
      setMembers(await fetchOrganizationMembers(orgId))
      setInviteOpen(false)
      setMessage('Member added to the organization.')
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Could not add member.') }
  }

  async function updateRole(member: OrganizationMember, role: OrganizationMember['role']) {
    try {
      await changeOrganizationMemberRole(orgId, member.user_id, role)
      setMembers(await fetchOrganizationMembers(orgId))
      setMessage('Member role updated.')
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Could not change role.') }
  }

  async function remove(member: OrganizationMember) {
    if (!window.confirm(`Remove ${member.email} from this organization?`)) return
    try {
      await removeOrganizationMember(orgId, member.user_id)
      setMembers(await fetchOrganizationMembers(orgId))
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Could not remove member.') }
  }

  return <main className="mx-auto max-w-6xl space-y-6 px-4 py-8 text-[var(--text-primary)] sm:px-8"><header className="flex flex-wrap items-end justify-between gap-4"><div><p className="font-mono text-xs uppercase tracking-widest text-[var(--accent-emerald)]">Organization access</p><h1 className="mt-1 text-2xl font-semibold">Members</h1><p className="mt-2 text-sm text-[var(--text-muted)]">Roles control access on the server for shared projects.</p></div>{canManage && <button onClick={() => setInviteOpen(true)} className="rounded bg-[var(--accent-blue)] px-4 py-2 text-sm font-semibold text-white">Add member</button>}</header>
    {organizations.length > 1 && <select value={orgId} onChange={(event) => setOrgId(event.target.value)} aria-label="Select organization" className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-sm">{organizations.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select>}
    {message && <p role="status" className="rounded border border-[var(--border-subtle)] p-3 text-sm">{message}</p>}
    {!orgId ? <p className="rounded border border-[var(--border-subtle)] p-5 text-sm text-[var(--text-muted)]">You do not belong to an organization yet. Create one on the organization page.</p> : <div className="overflow-x-auto rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]"><table className="w-full min-w-[650px] text-left text-sm"><thead className="bg-[var(--bg-elevated)] text-xs uppercase text-[var(--text-muted)]"><tr><th className="p-3">Member</th><th className="p-3">Role</th><th className="p-3">Joined</th><th className="p-3">Actions</th></tr></thead><tbody>{members.map((member) => <tr key={member.user_id} className="border-t border-[var(--border-subtle)]"><td className="p-3"><span className="block font-medium">{member.full_name}</span><span className="text-xs text-[var(--text-muted)]">{member.email}</span></td><td className="p-3">{canManage && member.role !== 'OWNER' ? <select value={member.role} onChange={(event) => void updateRole(member, event.target.value as OrganizationMember['role'])} className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"><option value="VIEWER">VIEWER</option><option value="QUANT">QUANT</option>{org?.role === 'OWNER' && <option value="ADMIN">ADMIN</option>}</select> : <span className="rounded bg-[var(--bg-elevated)] px-2 py-1 font-mono text-xs">{member.role}</span>}</td><td className="p-3 font-mono tabular-nums text-xs text-[var(--text-muted)]">{new Date(member.joined_at).toLocaleDateString()}</td><td className="p-3">{canManage && member.role !== 'OWNER' && <button onClick={() => void remove(member)} className="text-xs text-[var(--accent-crimson)]">Remove</button>}</td></tr>)}</tbody></table></div>}
    {inviteOpen && <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4"><form role="dialog" aria-modal="true" aria-labelledby="invite-title" onSubmit={invite} className="w-full max-w-md space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6"><div className="flex justify-between"><h2 id="invite-title" className="text-lg font-semibold">Add a member</h2><button type="button" onClick={() => setInviteOpen(false)} aria-label="Close">×</button></div><p className="text-sm text-[var(--text-muted)]">The person must have a verified QuantLoom account.</p><label className="grid gap-1 text-sm">Account email<input name="email" type="email" required className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2" /></label><label className="grid gap-1 text-sm">Role<select name="role" className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2"><option value="VIEWER">VIEWER · view projects</option><option value="QUANT">QUANT · edit projects</option>{org?.role === 'OWNER' && <option value="ADMIN">ADMIN · manage team</option>}</select></label><button className="rounded bg-[var(--accent-blue)] px-4 py-2 text-sm font-semibold text-white">Add member</button></form></div>}
  </main>
}
