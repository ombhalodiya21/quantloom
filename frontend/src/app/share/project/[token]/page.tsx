'use client'

import { use, useEffect, useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import Editor from '@monaco-editor/react'
import { CopyPlus, FileCode2, Globe, ArrowLeft } from 'lucide-react'
import { cloneSharedProject, fetchSharedProject } from '@/lib/api'
import type { ManagedProject, ProjectFileRecord } from '@/lib/types'
import { useTheme } from '@/components/ThemeProvider'

export default function SharedProjectViewerPage({
  params,
}: {
  params: Promise<{ token: string }>
}) {
  const { token } = use(params)
  const router = useRouter()
  const { theme } = useTheme()

  const [project, setProject] = useState<ManagedProject | null>(null)
  const [files, setFiles] = useState<ProjectFileRecord[]>([])
  const [activePath, setActivePath] = useState<string>('')
  const [error, setError] = useState('')
  const [cloning, setCloning] = useState(false)

  useEffect(() => {
    let mounted = true
    fetchSharedProject(token)
      .then((res) => {
        if (!mounted) return
        setProject(res.project)
        setFiles(res.files)
        const entry =
          res.files.find((f) => f.path === 'strategy.py') ?? res.files[0]
        setActivePath(entry?.path ?? '')
      })
      .catch((err: unknown) => {
        if (mounted) {
          setError(err instanceof Error ? err.message : 'Shared project could not be loaded.')
        }
      })
    return () => {
      mounted = false
    }
  }, [token])

  const activeFile = files.find((f) => f.path === activePath) ?? files[0]

  const handleCloneToWorkspace = async () => {
    setCloning(true)
    setError('')
    try {
      const forked = await cloneSharedProject(token)
      router.push(`/lab/${forked.id}`)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to clone project.'
      if (msg.includes('401') || msg.toLowerCase().includes('sign in')) {
        router.push(`/login?next=${encodeURIComponent(`/share/project/${token}`)}`)
        return
      }
      setError(msg)
      setCloning(false)
    }
  }

  return (
    <main className="min-h-screen bg-[var(--bg-canvas)] px-6 py-8 text-[var(--text-primary)]">
      <div className="mx-auto max-w-6xl space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-xs text-[var(--accent-cyan)]">
              <Link href="/projects" className="inline-flex items-center gap-1 hover:underline">
                <ArrowLeft className="h-3.5 w-3.5" /> Workspace
              </Link>
              <span>•</span>
              <span className="inline-flex items-center gap-1 font-mono uppercase">
                <Globe className="h-3.5 w-3.5" /> Read-Only Snapshot
              </span>
            </div>
            <h1 className="font-heading text-2xl font-bold">
              {project ? project.name : 'Shared QuantLoom Strategy'}
            </h1>
            {project?.description && (
              <p className="text-sm text-[var(--text-muted)]">{project.description}</p>
            )}
          </div>

          <button
            type="button"
            disabled={!project || cloning}
            onClick={() => void handleCloneToWorkspace()}
            className="inline-flex items-center gap-2 rounded-lg bg-[var(--accent-blue)] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-50"
          >
            <CopyPlus className="h-4 w-4" />
            <span>{cloning ? 'Cloning...' : 'Clone to My Projects'}</span>
          </button>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-300">
            {error}
          </div>
        )}

        {project && (
          <>
            <div className="flex flex-wrap items-center gap-3 font-mono text-xs tabular-nums">
              <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1 text-[var(--accent-cyan)]">
                Folder: /{project.folder || 'root'}
              </span>
              <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1">
                Market: {project.market_preset}
              </span>
              <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1">
                Sharpe: {project.last_sharpe !== null ? project.last_sharpe.toFixed(2) : '—'}
              </span>
              <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1">
                Max DD:{' '}
                {project.last_max_drawdown !== null
                  ? `${project.last_max_drawdown.toFixed(2)}%`
                  : '—'}
              </span>
            </div>

            <div className="grid h-[560px] overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] md:grid-cols-[240px_1fr]">
              <aside className="overflow-y-auto border-b border-[var(--border-subtle)] p-2 md:border-b-0 md:border-r">
                <p className="px-2 py-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  Project Files ({files.length})
                </p>
                <div className="mt-1 space-y-1">
                  {files.map((file) => (
                    <button
                      key={file.path}
                      type="button"
                      onClick={() => setActivePath(file.path)}
                      className={`flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left font-mono text-xs ${
                        activeFile?.path === file.path
                          ? 'bg-[var(--bg-canvas)] font-semibold text-[var(--accent-cyan)]'
                          : 'text-[var(--text-muted)] hover:bg-[var(--bg-canvas)]'
                      }`}
                    >
                      <FileCode2 className="h-3.5 w-3.5 shrink-0" />
                      <span className="truncate">{file.path}</span>
                    </button>
                  ))}
                  {files.length === 0 && (
                    <p className="px-2 py-2 text-xs text-[var(--text-muted)]">
                      No files committed to this snapshot yet.
                    </p>
                  )}
                </div>
              </aside>

              <div className="min-h-0 flex-1 bg-[var(--bg-canvas)]">
                <Editor
                  height="100%"
                  language={activeFile?.path.endsWith('.json') ? 'json' : 'python'}
                  theme={theme === 'dark' ? 'vs-dark' : 'vs'}
                  value={activeFile?.content ?? '# Empty file'}
                  options={{
                    readOnly: true,
                    minimap: { enabled: false },
                    fontFamily: 'JetBrains Mono, ui-monospace, monospace',
                    fontSize: 13,
                    scrollBeyondLastLine: false,
                    automaticLayout: true,
                  }}
                />
              </div>
            </div>
          </>
        )}
      </div>
    </main>
  )
}
