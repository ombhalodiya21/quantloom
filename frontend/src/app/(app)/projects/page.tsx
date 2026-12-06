'use client'

import Link from 'next/link'
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  cloneProject,
  createProject,
  deleteProject,
  fetchOnboardingChecklist,
  fetchProjects,
  updateOnboardingChecklist,
} from '@/lib/api'
import type { ManagedProject, ProjectMarketPreset } from '@/lib/types'

const presets: { value: ProjectMarketPreset; label: string }[] = [
  { value: 'CRYPTO', label: 'Crypto' },
  { value: 'INDIA_NSE_NFO', label: 'India NSE / NFO' },
  { value: 'US_EQUITIES', label: 'US Equities' },
]
const checklistItems = [
  ['create_project', 'Create a project', '/projects'],
  ['run_backtest', 'Run a backtest', '/lab'],
  ['validate_4_gate', 'Pass 4-Gate validation', '/lab'],
  ['deploy_paper_live', 'Deploy paper or request live step-up', '/lab'],
] as const

export default function ProjectsPage() {
  const [projects, setProjects] = useState<ManagedProject[]>([])
  const [steps, setSteps] = useState<Record<string, boolean>>({})
  const [search, setSearch] = useState('')
  const [market, setMarket] = useState('ALL')
  const [modal, setModal] = useState(false)
  const [checklistOpen, setChecklistOpen] = useState(true)
  const [message, setMessage] = useState('')
  const load = useCallback(async () => {
    try {
      const [projectRows, checklist] = await Promise.all([fetchProjects(), fetchOnboardingChecklist()])
      setProjects(projectRows)
      setSteps(checklist.steps)
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Unable to load projects.') }
  }, [])
  useEffect(() => { void load() }, [load])

  const filtered = useMemo(() => projects.filter((project) => {
    const matchesText = `${project.name} ${project.description}`.toLowerCase().includes(search.toLowerCase())
    return matchesText && (market === 'ALL' || project.market_preset === market)
  }), [projects, search, market])
  const completeCount = checklistItems.filter(([id]) => steps[id]).length

  async function toggleStep(id: string, checked: boolean) {
    try {
      const result = await updateOnboardingChecklist({ [id]: checked })
      setSteps(result.steps)
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Could not update checklist.') }
  }

  async function submitProject(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    try {
      const project = await createProject({ name: String(data.get('name')), description: String(data.get('description') || ''), market_preset: String(data.get('market_preset')) as ProjectMarketPreset })
      setModal(false)
      await updateOnboardingChecklist({ create_project: true })
      await load()
      window.location.assign(`/lab/${project.id}`)
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Project creation failed.') }
  }

  return <main className="mx-auto max-w-[1440px] space-y-6 px-4 py-7 text-[var(--text-primary)] sm:px-8">
    <header className="flex flex-wrap items-end justify-between gap-4"><div><p className="font-mono text-[10px] uppercase tracking-[.22em] text-[var(--accent-emerald)]">Workspace</p><h1 className="mt-1 text-2xl font-semibold">Projects</h1><p className="mt-1 text-sm text-[var(--text-muted)]">Manage strategies across your markets and teams.</p></div><div className="flex flex-wrap items-center gap-2"><Link href="/org" className="rounded border border-[var(--border-subtle)] px-3 py-2 text-xs">Organizations</Link><Link href="/resources" className="rounded border border-[var(--border-subtle)] px-3 py-2 text-xs">Resources</Link><button onClick={() => setModal(true)} className="rounded-md bg-[var(--accent-blue)] px-4 py-2.5 text-sm font-semibold text-white">New project</button></div></header>
    {message && <p role="status" className="rounded border border-[var(--accent-amber)] p-3 text-sm">{message}</p>}
    <section className="overflow-hidden rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
      <button onClick={() => setChecklistOpen((open) => !open)} aria-expanded={checklistOpen} className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left"><span><span className="block text-sm font-semibold">Getting started</span><span className="mt-1 block text-xs text-[var(--text-muted)]">{completeCount} of {checklistItems.length} steps complete</span></span><span className="font-mono text-sm tabular-nums text-[var(--accent-emerald)]">{Math.round(completeCount / checklistItems.length * 100)}%</span></button>
      <div className="mx-5 h-1.5 overflow-hidden rounded bg-[var(--bg-elevated)]"><div className="h-full rounded bg-[var(--accent-emerald)] transition-all" style={{ width: `${completeCount / checklistItems.length * 100}%` }} /></div>
      {checklistOpen && <div className="grid gap-2 p-5 sm:grid-cols-2">{checklistItems.map(([id, label, href], index) => <div key={id} className="flex items-center gap-3 rounded border border-[var(--border-subtle)] p-3"><input type="checkbox" checked={Boolean(steps[id])} onChange={(event) => void toggleStep(id, event.target.checked)} aria-label={`Mark ${label} complete`} /><span className="font-mono text-xs text-[var(--text-muted)]">0{index + 1}</span><Link className="flex-1 text-sm hover:text-[var(--accent-blue)]" href={href}>{label}</Link></div>)}</div>}
    </section>
    <section className="flex flex-wrap gap-3"><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search projects" className="min-w-52 flex-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-sm" /><select value={market} onChange={(event) => setMarket(event.target.value)} className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-sm"><option value="ALL">All markets</option>{presets.map((preset) => <option key={preset.value} value={preset.value}>{preset.label}</option>)}</select></section>
    <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{filtered.map((project) => <article key={project.id} className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"><div className="flex items-start justify-between gap-3"><div><p className="font-mono text-[10px] uppercase tracking-widest text-[var(--accent-blue)]">{presets.find((item) => item.value === project.market_preset)?.label}</p><h2 className="mt-2 text-lg font-semibold">{project.name}</h2></div><span className="rounded border border-[var(--border-subtle)] px-2 py-1 font-mono text-[10px] text-[var(--text-muted)]">{project.language}</span></div><p className="mt-2 line-clamp-2 min-h-10 text-sm text-[var(--text-muted)]">{project.description || 'No description provided.'}</p><div className="mt-4 flex gap-2 text-xs"><span className="rounded bg-[var(--bg-elevated)] px-2 py-1 font-mono tabular-nums">Sharpe {project.last_sharpe?.toFixed(2) ?? '—'}</span><span className="rounded bg-[var(--bg-elevated)] px-2 py-1 font-mono tabular-nums">Max DD {project.last_max_drawdown?.toFixed(2) ?? '—'}{project.last_max_drawdown === null ? '' : '%'}</span></div><p className="mt-3 text-[10px] text-[var(--text-muted)]">Updated {new Date(project.updated_at).toLocaleString()}</p><div className="mt-4 flex flex-wrap gap-2 border-t border-[var(--border-subtle)] pt-4"><Link href={`/lab/${project.id}`} className="rounded bg-[var(--accent-blue)] px-3 py-2 text-xs font-semibold text-white">Open in Lab</Link><Link href={`/research/${project.id}`} className="rounded border border-[var(--border-subtle)] px-3 py-2 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent-emerald)]">Notebook</Link><Link href={`/projects/${project.id}/optimize`} className="rounded border border-[var(--border-subtle)] px-3 py-2 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent-blue)]">Optimize</Link><button onClick={async () => { try { await cloneProject(project.id); await load() } catch (error) { setMessage(error instanceof Error ? error.message : 'Clone failed.') } }} className="rounded border border-[var(--border-subtle)] px-3 py-2 text-xs">Clone</button><button onClick={async () => { if (!window.confirm(`Delete ${project.name}?`)) return; try { await deleteProject(project.id); await load() } catch (error) { setMessage(error instanceof Error ? error.message : 'Delete failed.') } }} className="rounded border border-[var(--border-subtle)] px-3 py-2 text-xs text-[var(--accent-crimson)]">Delete</button></div></article>)}{filtered.length === 0 && <p className="rounded border border-[var(--border-subtle)] p-6 text-sm text-[var(--text-muted)]">No projects match these filters.</p>}</section>
    {modal && <div role="presentation" className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4"><form role="dialog" aria-modal="true" aria-labelledby="new-project-title" onSubmit={submitProject} className="w-full max-w-lg space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6"><div className="flex justify-between"><h2 id="new-project-title" className="text-lg font-semibold">New project</h2><button type="button" onClick={() => setModal(false)} aria-label="Close">×</button></div><label className="grid gap-1 text-sm">Name<input name="name" required maxLength={120} className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2" /></label><label className="grid gap-1 text-sm">Description<textarea name="description" maxLength={4000} rows={3} className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2" /></label><label className="grid gap-1 text-sm">Market preset<select name="market_preset" className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2">{presets.map((preset) => <option key={preset.value} value={preset.value}>{preset.label}</option>)}</select></label><button className="rounded bg-[var(--accent-blue)] px-4 py-2 text-sm font-semibold text-white">Create and open</button></form></div>}
  </main>
}
