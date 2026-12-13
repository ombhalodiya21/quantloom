'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import {
  Activity,
  ChevronDown,
  ChevronRight,
  Copy,
  FolderOpen,
  Globe,
  Link2,
  Lock,
  Pencil,
  Plus,
  Share2,
  Tag,
  Trash2,
  X,
} from 'lucide-react'
import { TopNav } from '@/components/TopNav'
import {
  cloneProject,
  createProject,
  deleteProject,
  fetchOnboardingChecklist,
  fetchProjects,
  fetchRecentActivity,
  updateOnboardingChecklist,
  updateProject,
} from '@/lib/api'
import type {
  ActivityEventItem,
  ManagedProject,
  ProjectMarketPreset,
  ProjectVisibility,
} from '@/lib/types'

const CHECKLIST_LABELS: Array<{ key: string; label: string; hint: string }> = [
  { key: 'create_project', label: 'Create a strategy project', hint: 'Organize folder, tags & market preset' },
  { key: 'run_backtest', label: 'Run sandboxed backtest', hint: 'Evaluate Tear Sheet, Sharpe & DSR' },
  { key: 'validate_4_gate', label: 'Review 4-Gate validation', hint: 'Walk-forward & regime diagnostics' },
  { key: 'deploy_paper_live', label: 'Deploy to Paper or Live', hint: 'Verify risk gates before execution' },
]

function VisibilityBadge({ visibility }: { visibility: ProjectVisibility }) {
  if (visibility === 'PUBLIC') {
    return (
      <span className="inline-flex items-center gap-1 rounded border border-emerald-500/35 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-400">
        <Globe className="h-3 w-3" /> PUBLIC
      </span>
    )
  }
  if (visibility === 'UNLISTED_LINK') {
    return (
      <span className="inline-flex items-center gap-1 rounded border border-cyan-500/35 bg-cyan-500/10 px-2 py-0.5 text-[10px] font-medium text-[var(--accent-cyan)]">
        <Link2 className="h-3 w-3" /> UNLISTED
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 text-[10px] font-medium text-[var(--text-muted)]">
      <Lock className="h-3 w-3" /> PRIVATE
    </span>
  )
}

export default function ProjectsPage() {
  const [projects, setProjects] = useState<ManagedProject[]>([])
  const [activity, setActivity] = useState<ActivityEventItem[]>([])
  const [checklist, setChecklist] = useState<Record<string, boolean>>({})
  const [showChecklist, setShowChecklist] = useState(true)

  const [search, setSearch] = useState('')
  const [sortBy, setSortBy] = useState<'updated' | 'name' | 'sharpe'>('updated')
  const [marketFilter, setMarketFilter] = useState('ALL')
  const [folderFilter, setFolderFilter] = useState('ALL')
  const [tagFilter, setTagFilter] = useState('')

  const [notice, setNotice] = useState('')
  const [showCreateModal, setShowCreateModal] = useState(false)
  const [editingProject, setEditingProject] = useState<ManagedProject | null>(null)
  const [shareModalProject, setShareModalProject] = useState<ManagedProject | null>(null)

  const [formName, setFormName] = useState('')
  const [formDescription, setFormDescription] = useState('')
  const [formFolder, setFormFolder] = useState('alpha')
  const [formTags, setFormTags] = useState('momentum, intraday')
  const [formMarket, setFormMarket] = useState<ProjectMarketPreset>('CRYPTO')
  const [formVisibility, setFormVisibility] = useState<ProjectVisibility>('PRIVATE')

  const loadWorkspaceData = useCallback(async () => {
    try {
      const [projList, actList, chk] = await Promise.all([
        fetchProjects({ sort: sortBy }),
        fetchRecentActivity(20),
        fetchOnboardingChecklist(),
      ])
      setProjects(projList)
      setActivity(actList)
      setChecklist(chk.steps)
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Unable to load workspace data.')
    }
  }, [sortBy])

  useEffect(() => {
    void loadWorkspaceData()
  }, [loadWorkspaceData])

  const allFolders = useMemo(() => {
    const set = new Set<string>()
    for (const p of projects) set.add(p.folder || 'root')
    return Array.from(set).sort()
  }, [projects])

  const allTags = useMemo(() => {
    const set = new Set<string>()
    for (const p of projects) {
      for (const t of p.tags ?? []) set.add(t)
    }
    return Array.from(set).sort()
  }, [projects])

  const visibleProjects = useMemo(() => {
    const q = search.trim().toLowerCase()
    const filtered = projects.filter((p) => {
      if (marketFilter !== 'ALL' && p.market_preset !== marketFilter) return false
      if (folderFilter !== 'ALL' && (p.folder || 'root') !== folderFilter) return false
      if (tagFilter && !(p.tags ?? []).includes(tagFilter)) return false
      if (!q) return true
      return (
        p.name.toLowerCase().includes(q) ||
        p.description.toLowerCase().includes(q) ||
        (p.folder || '').toLowerCase().includes(q) ||
        (p.tags ?? []).some((t) => t.toLowerCase().includes(q))
      )
    })
    return [...filtered].sort((a, b) => {
      if (sortBy === 'name') return a.name.localeCompare(b.name)
      if (sortBy === 'sharpe') return (b.last_sharpe ?? -999) - (a.last_sharpe ?? -999)
      return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()
    })
  }, [folderFilter, marketFilter, projects, search, sortBy, tagFilter])

  const completedSteps = CHECKLIST_LABELS.filter((s) => checklist[s.key]).length

  const parseTags = (raw: string) =>
    raw
      .split(',')
      .map((s) => s.trim().toLowerCase())
      .filter(Boolean)

  const openCreateModal = () => {
    setEditingProject(null)
    setFormName('')
    setFormDescription('')
    setFormFolder('alpha')
    setFormTags('momentum')
    setFormMarket('CRYPTO')
    setFormVisibility('PRIVATE')
    setShowCreateModal(true)
  }

  const openEditModal = (project: ManagedProject) => {
    setEditingProject(project)
    setFormName(project.name)
    setFormDescription(project.description)
    setFormFolder(project.folder || 'root')
    setFormTags((project.tags ?? []).join(', '))
    setFormMarket(project.market_preset)
    setFormVisibility(project.visibility || 'PRIVATE')
    setShowCreateModal(true)
  }

  const handleSaveProjectModal = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!formName.trim()) return
    try {
      if (editingProject) {
        const updated = await updateProject(editingProject.id, {
          name: formName.trim(),
          description: formDescription.trim(),
          folder: formFolder.trim() || 'root',
          tags: parseTags(formTags),
          market_preset: formMarket,
          visibility: formVisibility,
        })
        setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
        setNotice(`Updated "${updated.name}".`)
      } else {
        const created = await createProject({
          name: formName.trim(),
          description: formDescription.trim(),
          folder: formFolder.trim() || 'root',
          tags: parseTags(formTags),
          market_preset: formMarket,
          visibility: formVisibility,
        })
        setProjects((prev) => [created, ...prev])
        const chk = await updateOnboardingChecklist({ ...checklist, create_project: true })
        setChecklist(chk.steps)
        setNotice(`Created "${created.name}".`)
      }
      setShowCreateModal(false)
      setActivity(await fetchRecentActivity(20))
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Unable to save project.')
    }
  }

  const handleToggleChecklist = async (key: string) => {
    try {
      const updated = await updateOnboardingChecklist({ ...checklist, [key]: !checklist[key] })
      setChecklist(updated.steps)
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Checklist update failed.')
    }
  }

  const handleClone = async (projectId: string) => {
    try {
      const cloned = await cloneProject(projectId)
      setProjects((prev) => [cloned, ...prev])
      setActivity(await fetchRecentActivity(20))
      setNotice(`Cloned into "${cloned.name}".`)
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Clone failed.')
    }
  }

  const handleDelete = async (project: ManagedProject) => {
    if (!window.confirm(`Delete project "${project.name}" and all file versions?`)) return
    try {
      await deleteProject(project.id)
      setProjects((prev) => prev.filter((item) => item.id !== project.id))
      setActivity(await fetchRecentActivity(20))
      setNotice(`Deleted "${project.name}".`)
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Delete failed.')
    }
  }

  const handleVisibilityChange = async (project: ManagedProject, visibility: ProjectVisibility) => {
    try {
      const updated = await updateProject(project.id, { visibility })
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
      setShareModalProject(updated)
      setActivity(await fetchRecentActivity(20))
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Failed to update sharing visibility.')
    }
  }

  const copyShareUrl = (token: string) => {
    const shareUrl = `${window.location.origin}/share/project/${token}`
    void navigator.clipboard?.writeText(shareUrl)
    setNotice(`Copied share URL: ${shareUrl}`)
  }

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <TopNav activeWorkspaceSection="projects" environment="backtest" />
      <main className="px-6 py-6 lg:px-8 lg:py-8">
      <div className="mx-auto max-w-[1440px] space-y-6">
        {/* Header */}
        <header className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-[var(--accent-cyan)]">
              QuantLoom Workspace
            </p>
            <h1 className="font-heading text-2xl font-bold">Strategy Projects</h1>
            <p className="text-sm text-[var(--text-muted)]">
              Organize multi-file research strategies, manage version snapshots, and share read-only links.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/org"
              className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-xs font-medium hover:border-[var(--accent-cyan)]"
            >
              Organizations &amp; RBAC
            </Link>
            <button
              type="button"
              onClick={openCreateModal}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent-blue)] px-4 py-2 text-sm font-semibold text-[var(--text-on-accent)]"
            >
              <Plus className="h-4 w-4" />
              <span>New Project</span>
            </button>
          </div>
        </header>

        {notice && (
          <div
            role="status"
            className="flex items-center justify-between rounded-lg border border-[var(--accent-cyan)]/40 bg-[var(--bg-elevated)] px-4 py-2.5 text-xs text-[var(--accent-cyan)]"
          >
            <span>{notice}</span>
            <button type="button" onClick={() => setNotice('')}>
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {/* Collapsible Welcome Checklist */}
        <section className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)]">
          <button
            type="button"
            onClick={() => setShowChecklist((v) => !v)}
            className="flex w-full items-center justify-between px-4 py-3 text-left"
          >
            <div className="flex items-center gap-2 text-sm font-semibold">
              {showChecklist ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
              <span>Operator Onboarding Checklist</span>
            </div>
            <span className="font-mono text-xs tabular-nums text-[var(--accent-cyan)]">
              {completedSteps}/{CHECKLIST_LABELS.length} Complete
            </span>
          </button>
          {showChecklist && (
            <div className="grid gap-2 border-t border-[var(--border-subtle)] p-4 sm:grid-cols-2 lg:grid-cols-4">
              {CHECKLIST_LABELS.map((item) => {
                const done = Boolean(checklist[item.key])
                return (
                  <button
                    key={item.key}
                    type="button"
                    onClick={() => void handleToggleChecklist(item.key)}
                    className={`rounded-lg border p-3 text-left transition ${
                      done
                        ? 'border-emerald-500/40 bg-emerald-500/10'
                        : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)] hover:border-[var(--accent-cyan)]'
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs font-semibold">
                      <span>{item.label}</span>
                      <span className="font-mono text-[10px]">
                        {done ? 'DONE' : 'TODO'}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] text-[var(--text-muted)]">{item.hint}</p>
                  </button>
                )
              })}
            </div>
          )}
        </section>

        {/* Main 2-column Grid: Projects + Recent Activity Sidebar */}
        <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
          <div className="space-y-4">
            {/* Search, Sort & Filters */}
            <div className="space-y-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-4">
              <div className="flex flex-wrap items-center gap-3">
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search by name, folder, tag, or description..."
                  className="min-w-60 flex-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                />
                <select
                  value={marketFilter}
                  onChange={(e) => setMarketFilter(e.target.value)}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs font-medium"
                >
                  <option value="ALL">All Markets</option>
                  <option value="CRYPTO">Crypto Spot/Perp</option>
                  <option value="INDIA_NSE_NFO">India NSE/NFO</option>
                  <option value="US_EQUITIES">US Equities</option>
                </select>
                <select
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as 'updated' | 'name' | 'sharpe')}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs font-medium"
                >
                  <option value="updated">Sort: Recently Updated</option>
                  <option value="name">Sort: Name (A–Z)</option>
                  <option value="sharpe">Sort: Best Sharpe</option>
                </select>
              </div>

              {/* Folder & Tag Pills */}
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="inline-flex items-center gap-1 text-[11px] text-[var(--text-muted)]">
                  <FolderOpen className="h-3.5 w-3.5" /> Folders:
                </span>
                <button
                  type="button"
                  onClick={() => setFolderFilter('ALL')}
                  className={`rounded-full px-2.5 py-0.5 text-[11px] ${
                    folderFilter === 'ALL'
                      ? 'bg-[var(--accent-blue)] text-[var(--text-on-accent)]'
                      : 'border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)]'
                  }`}
                >
                  All
                </button>
                {allFolders.map((folder) => (
                  <button
                    key={folder}
                    type="button"
                    onClick={() => setFolderFilter(folder === folderFilter ? 'ALL' : folder)}
                    className={`rounded-full px-2.5 py-0.5 font-mono text-[11px] ${
                      folderFilter === folder
                        ? 'bg-[var(--accent-cyan)] text-slate-950 font-semibold'
                        : 'border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)]'
                    }`}
                  >
                    /{folder}
                  </button>
                ))}
              </div>

              {allTags.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="inline-flex items-center gap-1 text-[11px] text-[var(--text-muted)]">
                    <Tag className="h-3.5 w-3.5" /> Tags:
                  </span>
                  {allTags.map((tag) => (
                    <button
                      key={tag}
                      type="button"
                      onClick={() => setTagFilter(tagFilter === tag ? '' : tag)}
                      className={`rounded px-2 py-0.5 font-mono text-[10px] ${
                        tagFilter === tag
                          ? 'bg-[var(--accent-blue)] text-[var(--text-on-accent)]'
                          : 'border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)]'
                      }`}
                    >
                      #{tag}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Project Cards Grid */}
            <section className="grid gap-4 md:grid-cols-2">
              {visibleProjects.map((project) => (
                <article
                  key={project.id}
                  className="flex flex-col justify-between rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-4 transition hover:border-[var(--accent-blue)]/50"
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <h2 className="font-heading text-base font-semibold">{project.name}</h2>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          <span className="rounded bg-[var(--bg-canvas)] px-2 py-0.5 font-mono text-[10px] text-[var(--accent-cyan)]">
                            /{project.folder || 'root'}
                          </span>
                          <span className="rounded bg-[var(--bg-canvas)] px-2 py-0.5 font-mono text-[10px] text-[var(--text-muted)]">
                            {project.market_preset}
                          </span>
                          <VisibilityBadge visibility={project.visibility || 'PRIVATE'} />
                        </div>
                      </div>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          title="Edit metadata"
                          onClick={() => openEditModal(project)}
                          className="rounded border border-[var(--border-subtle)] p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          title="Share project"
                          onClick={() => setShareModalProject(project)}
                          className="rounded border border-[var(--border-subtle)] p-1 text-[var(--text-muted)] hover:text-[var(--accent-cyan)]"
                        >
                          <Share2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>

                    <p className="mt-2 line-clamp-2 text-xs text-[var(--text-muted)]">
                      {project.description || 'QuantLoom quantitative research workspace.'}
                    </p>

                    {(project.tags ?? []).length > 0 && (
                      <div className="mt-2.5 flex flex-wrap gap-1">
                        {(project.tags ?? []).map((t) => (
                          <span
                            key={t}
                            className="rounded bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-muted)]"
                          >
                            #{t}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="mt-3 flex items-center justify-between border-t border-[var(--border-subtle)]/70 pt-2.5 font-mono text-xs tabular-nums">
                      <span>
                        Sharpe:{' '}
                        <strong className="text-[var(--accent-cyan)]">
                          {project.last_sharpe !== null ? project.last_sharpe.toFixed(2) : '—'}
                        </strong>
                      </span>
                      <span>
                        Max DD:{' '}
                        <strong className="text-[var(--accent-amber)]">
                          {project.last_max_drawdown !== null
                            ? `${project.last_max_drawdown.toFixed(2)}%`
                            : '—'}
                        </strong>
                      </span>
                    </div>
                  </div>

                  <div className="mt-4 flex flex-wrap gap-1.5 text-xs">
                    <Link
                      href={`/lab/${project.id}`}
                      className="rounded bg-[var(--accent-blue)] px-3 py-1.5 font-semibold text-[var(--text-on-accent)]"
                    >
                      Open in Lab
                    </Link>
                    <Link
                      href={`/research/${project.id}`}
                      className="rounded border border-[var(--border-subtle)] px-2.5 py-1.5 hover:border-[var(--accent-cyan)]"
                    >
                      Notebook
                    </Link>
                    <Link
                      href={`/projects/${project.id}/optimize`}
                      className="rounded border border-[var(--border-subtle)] px-2.5 py-1.5 hover:border-[var(--accent-cyan)]"
                    >
                      Optimize
                    </Link>
                    <button
                      type="button"
                      onClick={() => void handleClone(project.id)}
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1.5"
                    >
                      <Copy className="h-3 w-3" /> Clone
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDelete(project)}
                      className="ml-auto inline-flex items-center gap-1 rounded border border-rose-500/35 px-2.5 py-1.5 text-rose-400 hover:bg-rose-500/10"
                    >
                      <Trash2 className="h-3 w-3" /> Delete
                    </button>
                  </div>
                </article>
              ))}

              {visibleProjects.length === 0 && (
                <div className="col-span-full rounded-xl border border-dashed border-[var(--border-subtle)] p-8 text-center text-sm text-[var(--text-muted)]">
                  No matching projects found. Create a new strategy project or clear your filters.
                </div>
              )}
            </section>
          </div>

          {/* Recent Activity Feed Sidebar */}
          <aside className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-4">
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
              <div className="flex items-center gap-2">
                <Activity className="h-4 w-4 text-[var(--accent-cyan)]" />
                <h2 className="font-heading text-sm font-semibold">Recent Activity</h2>
              </div>
              <span className="font-mono text-[10px] text-[var(--text-muted)]">
                {activity.length} events
              </span>
            </div>
            <div className="mt-3 max-h-[540px] space-y-2.5 overflow-y-auto pr-1">
              {activity.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)]">
                  Saves, backtests, CLI pushes, and clones will appear here.
                </p>
              ) : (
                activity.map((ev) => {
                  const metaName =
                    typeof ev.metadata.project_name === 'string'
                      ? ev.metadata.project_name
                      : typeof ev.metadata.name === 'string'
                        ? ev.metadata.name
                        : ev.target_id.slice(0, 8)
                  return (
                    <div
                      key={ev.id}
                      className="rounded-lg border border-[var(--border-subtle)]/70 bg-[var(--bg-canvas)] px-3 py-2 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2 font-mono text-[10px]">
                        <span className="font-semibold text-[var(--accent-cyan)]">{ev.action}</span>
                        <span className="tabular-nums text-[var(--text-muted)]">
                          {ev.created_at.slice(0, 16).replace('T', ' ')}
                        </span>
                      </div>
                      <p className="mt-1 truncate font-medium text-[var(--text-primary)]">
                        {metaName}
                      </p>
                      {typeof ev.metadata.path === 'string' && (
                        <p className="truncate font-mono text-[10px] text-[var(--text-muted)]">
                          {ev.metadata.path}
                        </p>
                      )}
                    </div>
                  )
                })
              )}
            </div>
          </aside>
        </div>
      </div>

      {/* Create / Edit Project Modal */}
      {showCreateModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--bg-overlay)] p-4 backdrop-blur-xs">
          <form
            onSubmit={handleSaveProjectModal}
            className="w-full max-w-md space-y-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-6 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h2 className="font-heading text-lg font-semibold">
                {editingProject ? 'Edit Strategy Project' : 'New Strategy Project'}
              </h2>
              <button type="button" onClick={() => setShowCreateModal(false)}>
                <X className="h-4 w-4 text-[var(--text-muted)]" />
              </button>
            </div>

            <input
              value={formName}
              onChange={(e) => setFormName(e.target.value)}
              placeholder="Project name"
              required
              className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
            />
            <textarea
              value={formDescription}
              onChange={(e) => setFormDescription(e.target.value)}
              placeholder="Hypothesis or execution notes"
              rows={2}
              className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
            />
            <div className="grid grid-cols-2 gap-3">
              <input
                value={formFolder}
                onChange={(e) => setFormFolder(e.target.value)}
                placeholder="Folder (e.g. alpha)"
                className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-xs"
              />
              <input
                value={formTags}
                onChange={(e) => setFormTags(e.target.value)}
                placeholder="Tags comma-separated"
                className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-xs"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <select
                value={formMarket}
                onChange={(e) => setFormMarket(e.target.value as ProjectMarketPreset)}
                className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs"
              >
                <option value="CRYPTO">Crypto Spot / Perp</option>
                <option value="INDIA_NSE_NFO">India NSE / NFO</option>
                <option value="US_EQUITIES">US Equities</option>
              </select>
              <select
                value={formVisibility}
                onChange={(e) => setFormVisibility(e.target.value as ProjectVisibility)}
                className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs"
              >
                <option value="PRIVATE">Private</option>
                <option value="UNLISTED_LINK">Unlisted Share Link</option>
                <option value="PUBLIC">Public Snapshot</option>
              </select>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowCreateModal(false)}
                className="rounded-lg border border-[var(--border-subtle)] px-3 py-2 text-xs"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-lg bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-[var(--text-on-accent)]"
              >
                {editingProject ? 'Save Changes' : 'Create Project'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Share Visibility Modal */}
      {shareModalProject && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--bg-overlay)] p-4 backdrop-blur-xs">
          <div className="w-full max-w-md space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-6 shadow-2xl">
            <div className="flex items-center justify-between">
              <h2 className="font-heading text-base font-semibold">
                Share &ldquo;{shareModalProject.name}&rdquo;
              </h2>
              <button type="button" onClick={() => setShareModalProject(null)}>
                <X className="h-4 w-4 text-[var(--text-muted)]" />
              </button>
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              Anyone with an Unlisted or Public link can inspect project files read-only and fork a copy into their workspace.
            </p>
            <div className="grid grid-cols-3 gap-2 text-xs">
              {(['PRIVATE', 'UNLISTED_LINK', 'PUBLIC'] as ProjectVisibility[]).map((vis) => (
                <button
                  key={vis}
                  type="button"
                  onClick={() => void handleVisibilityChange(shareModalProject, vis)}
                  className={`rounded-lg border px-2.5 py-2 font-mono text-[11px] font-semibold transition ${
                    (shareModalProject.visibility || 'PRIVATE') === vis
                      ? 'border-[var(--accent-cyan)] bg-[var(--accent-cyan)]/15 text-[var(--accent-cyan)]'
                      : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)]'
                  }`}
                >
                  {vis.replace('_', ' ')}
                </button>
              ))}
            </div>
            {shareModalProject.share_token && shareModalProject.visibility !== 'PRIVATE' ? (
              <div className="flex items-center gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2">
                <span className="min-w-0 flex-1 truncate font-mono text-xs text-[var(--accent-cyan)]">
                  /share/project/{shareModalProject.share_token}
                </span>
                <button
                  type="button"
                  onClick={() => copyShareUrl(shareModalProject.share_token!)}
                  className="inline-flex items-center gap-1 rounded bg-[var(--accent-blue)] px-2.5 py-1 text-xs font-semibold text-[var(--text-on-accent)]"
                >
                  <Copy className="h-3 w-3" /> Copy
                </button>
              </div>
            ) : (
              <p className="rounded-lg border border-dashed border-[var(--border-subtle)] p-3 text-xs text-[var(--text-muted)]">
                Switch visibility to Unlisted or Public to generate a share link.
              </p>
            )}
          </div>
        </div>
      )}
    </main>
    </div>
  )
}
