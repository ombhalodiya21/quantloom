'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useCallback, useEffect, useRef, useState } from 'react'
import Editor, { type BeforeMount } from '@monaco-editor/react'
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  BookOpen,
  Code2,
  Download,
  FileText,
  Play,
  Plus,
  RotateCcw,
  Send,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { TelemetryStatusBar } from '@/components/TelemetryStatusBar'
import { TopNav } from '@/components/TopNav'
import { useTheme } from '@/components/ThemeProvider'
import { WorkspaceLeftRail } from '@/components/WorkspaceLeftRail'
import { NotebookOutputView } from '@/components/research/NotebookOutputView'
import {
  createNotebook,
  createProject,
  executeNotebookCell,
  exportNotebookIpynb,
  fetchProjectBacktests,
  fetchProjectNotebooks,
  fetchProjects,
  importNotebookIpynb,
  publishNotebookAsResearchPost,
  restartNotebookKernel,
  updateNotebook,
} from '@/lib/api'
import { THEME_PALETTES } from '@/lib/themePalette'
import type {
  BacktestRunSummary,
  MarketProviderName,
  MarketTimeframe,
  NotebookCell,
  ResearchNotebook,
} from '@/lib/types'

const defineNotebookThemes: BeforeMount = (monaco) => {
  const make = (light: boolean) => {
    const p = light ? THEME_PALETTES.light : THEME_PALETTES.dark
    const hex = (val: string) => val.replace(/^#/, '')
    return {
      base: light ? ('vs' as const) : ('vs-dark' as const),
      inherit: true,
      rules: [
        {
          token: '',
          foreground: hex(p.textPrimary),
          background: hex(light ? p.surface : p.well),
        },
        { token: 'comment', foreground: hex(p.textMuted), fontStyle: 'italic' },
        { token: 'keyword', foreground: hex(p.brand), fontStyle: 'bold' },
        { token: 'string', foreground: hex(p.emerald) },
        { token: 'number', foreground: hex(p.amber) },
      ],
      colors: {
        'editor.background': light ? p.surface : p.well,
        'editor.foreground': p.textPrimary,
        'editor.lineHighlightBackground': p.elevated,
        'editorGutter.background': light ? p.surface : p.well,
        'editorLineNumber.foreground': p.textMuted,
      },
    }
  }
  monaco.editor.defineTheme('quantloom-nb-dark', make(false))
  monaco.editor.defineTheme('quantloom-nb-light', make(true))
}

function MarkdownPreview({ source }: { source: string }) {
  const lines = source.split(/\r?\n/)
  return (
    <div className="space-y-1.5 px-4 py-3 text-sm leading-relaxed text-[var(--text-primary)]">
      {lines.map((line, i) => {
        if (line.startsWith('### ')) {
          return (
            <h3 key={i} className="text-base font-semibold">
              {line.slice(4)}
            </h3>
          )
        }
        if (line.startsWith('## ')) {
          return (
            <h2 key={i} className="text-lg font-semibold">
              {line.slice(3)}
            </h2>
          )
        }
        if (line.startsWith('# ')) {
          return (
            <h1 key={i} className="text-xl font-bold">
              {line.slice(2)}
            </h1>
          )
        }
        if (line.startsWith('- ') || line.startsWith('* ')) {
          return (
            <div key={i} className="flex gap-2 pl-2">
              <span className="text-[var(--accent-blue)]">•</span>
              <span>{line.slice(2)}</span>
            </div>
          )
        }
        if (!line.trim()) return <div key={i} className="h-1.5" />
        return (
          <p key={i} className="text-[var(--text-muted)]">
            {line}
          </p>
        )
      })}
    </div>
  )
}

function CodeCellEditor({
  cell,
  theme,
  running,
  onChange,
  onRun,
}: {
  cell: NotebookCell
  theme: 'dark' | 'light'
  running: boolean
  onChange: (nextSource: string) => void
  onRun: () => void
}) {
  const onRunRef = useRef(onRun)
  useEffect(() => {
    onRunRef.current = onRun
  }, [onRun])

  const lineCount = Math.max(4, Math.min(18, cell.source.split(/\r?\n/).length + 1))
  const editorHeight = lineCount * 20 + 16

  return (
    <div className="relative">
      <Editor
        height={editorHeight}
        defaultLanguage="python"
        value={cell.source}
        theme={theme === 'dark' ? 'quantloom-nb-dark' : 'quantloom-nb-light'}
        beforeMount={defineNotebookThemes}
        onChange={(val) => onChange(val ?? '')}
        onMount={(editor, monaco) => {
          editor.addCommand(monaco.KeyMod.Shift | monaco.KeyCode.Enter, () => {
            onRunRef.current()
          })
        }}
        options={{
          minimap: { enabled: false },
          scrollBeyondLastLine: false,
          fontSize: 13,
          lineNumbersMinChars: 3,
          padding: { top: 8, bottom: 8 },
          automaticLayout: true,
        }}
      />
      {running && (
        <div className="border-t border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1 font-mono text-[11px] text-[var(--accent-blue)]">
          Executing inside AST sandbox…
        </div>
      )}
    </div>
  )
}

export default function ProjectNotebookPage() {
  const params = useParams<{ projectId: string }>()
  const rawProjectId = String(params?.projectId || '')
  const [resolvedProjectId, setResolvedProjectId] = useState(
    rawProjectId && rawProjectId !== 'default' ? rawProjectId : '',
  )
  const projectId = resolvedProjectId || (rawProjectId !== 'default' ? rawProjectId : '')
  const { theme } = useTheme()

  const [notebooks, setNotebooks] = useState<ResearchNotebook[]>([])
  const [activeNb, setActiveNb] = useState<ResearchNotebook | null>(null)
  const [cells, setCells] = useState<NotebookCell[]>([])
  const [title, setTitle] = useState('Research Notebook')
  const [symbol, setSymbol] = useState('BTCUSDT')
  const [timeframe, setTimeframe] = useState<MarketTimeframe>('1h')
  const [dataSource, setDataSource] = useState<MarketProviderName | 'synthetic'>('auto')
  const [runningCellIds, setRunningCellIds] = useState<Set<string>>(new Set())
  const [editingMarkdownIds, setEditingMarkdownIds] = useState<Set<string>>(new Set())
  const [loading, setLoading] = useState(true)
  const [statusNotice, setStatusNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const syncNotebookState = useCallback((nb: ResearchNotebook) => {
    setActiveNb(nb)
    setTitle(nb.title)
    setCells(nb.cells || [])
  }, [])

  useEffect(() => {
    if (!rawProjectId) return
    let active = true
    setLoading(true)
    const resolveTargetProjectId = async () => {
      if (rawProjectId !== 'default') return rawProjectId
      const existing = await fetchProjects({ sort: 'updated' })
      if (existing[0]?.id) return existing[0].id
      const created = await createProject({
        name: 'Primary Research Project',
        description: 'Auto-created starter research workspace',
        market_preset: 'CRYPTO',
      })
      return created.id
    }
    void resolveTargetProjectId()
      .then((targetId) => {
        if (!active) return null
        setResolvedProjectId(targetId)
        return fetchProjectNotebooks(targetId)
      })
      .then((list) => {
        if (!active || !list) return
        setNotebooks(list)
        if (list[0]) syncNotebookState(list[0])
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : 'Unable to load project notebook.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [rawProjectId, syncNotebookState])

  async function persistCells(nextCells: NotebookCell[], nextTitle = title) {
    if (!activeNb) return
    setCells(nextCells)
    try {
      const saved = await updateNotebook(activeNb.id, { title: nextTitle, cells: nextCells })
      setActiveNb(saved)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save notebook changes.')
    }
  }

  async function handleRunCell(cellId: string) {
    if (!activeNb) return
    const target = cells.find((c) => c.id === cellId)
    if (!target) return
    if (target.cell_type === 'markdown') {
      setEditingMarkdownIds((prev) => {
        const next = new Set(prev)
        next.delete(cellId)
        return next
      })
      void persistCells(cells)
      return
    }

    setError(null)
    setRunningCellIds((prev) => new Set(prev).add(cellId))
    try {
      const res = await executeNotebookCell(activeNb.id, {
        cell_id: cellId,
        code: target.source,
        symbol,
        timeframe,
        source: dataSource,
      })
      setCells((prev) =>
        prev.map((c) =>
          c.id === cellId
            ? { ...c, execution_count: res.execution_count, outputs: res.outputs }
            : c,
        ),
      )
      setStatusNotice(`Cell executed in ${res.duration_ms.toFixed(1)} ms`)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Cell execution failed.'
      setCells((prev) =>
        prev.map((c) =>
          c.id === cellId
            ? { ...c, outputs: [{ output_type: 'error', text: msg }] }
            : c,
        ),
      )
    } finally {
      setRunningCellIds((prev) => {
        const next = new Set(prev)
        next.delete(cellId)
        return next
      })
    }
  }

  async function handleRunAll() {
    if (!activeNb) return
    for (const cell of cells) {
      if (cell.cell_type === 'code') {
        await handleRunCell(cell.id)
      }
    }
  }

  async function handleRestartKernel() {
    if (!activeNb) return
    setError(null)
    try {
      const res = await restartNotebookKernel(activeNb.id)
      syncNotebookState(res.notebook)
      setStatusNotice('Kernel state cleared and execution counters reset.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Kernel restart failed.')
    }
  }

  function addCell(kind: 'code' | 'markdown', initialSource?: string) {
    const id = `cell-${Date.now().toString(36)}`
    const newCell: NotebookCell = {
      id,
      cell_type: kind,
      source:
        initialSource ??
        (kind === 'code' ? '# Write AST-sandboxed NumPy / Pandas analysis\n' : '## Notes\n'),
      outputs: [],
      execution_count: null,
    }
    if (kind === 'markdown') {
      setEditingMarkdownIds((prev) => new Set(prev).add(id))
    }
    void persistCells([...cells, newCell])
  }

  const [publishOpen, setPublishOpen] = useState(false)
  const [publishTitle, setPublishTitle] = useState('')
  const [publishSummary, setPublishSummary] = useState('')
  const [publishTags, setPublishTags] = useState('research, notebook')
  const [publishBacktestId, setPublishBacktestId] = useState('')
  const [projectBacktests, setProjectBacktests] = useState<BacktestRunSummary[]>([])
  const [publishing, setPublishing] = useState(false)
  const [publishedPostId, setPublishedPostId] = useState<string | null>(null)

  async function openPublishModal() {
    if (!activeNb) return
    setPublishTitle(title || activeNb.title)
    setPublishSummary('')
    setPublishedPostId(null)
    setPublishOpen(true)
    try {
      const runs = await fetchProjectBacktests(projectId, 20)
      setProjectBacktests(runs)
      if (runs[0] && !publishBacktestId) setPublishBacktestId(runs[0].id)
    } catch {
      // Optional backtest attachment
    }
  }

  async function handlePublishSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!activeNb) return
    setPublishing(true)
    setError(null)
    try {
      const post = await publishNotebookAsResearchPost(activeNb.id, {
        title: publishTitle.trim() || title,
        summary: publishSummary.trim(),
        tags: publishTags
          .split(',')
          .map((t) => t.trim())
          .filter(Boolean),
        linked_backtest_id: publishBacktestId || null,
      })
      setPublishedPostId(post.id)
      setStatusNotice(`Published research post "${post.title}" to /community/research.`)
      setPublishOpen(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Publishing failed.')
    } finally {
      setPublishing(false)
    }
  }

  function moveCell(index: number, delta: -1 | 1) {
    const nextIdx = index + delta
    if (nextIdx < 0 || nextIdx >= cells.length) return
    const copy = [...cells]
    const [removed] = copy.splice(index, 1)
    copy.splice(nextIdx, 0, removed)
    void persistCells(copy)
  }

  function deleteCell(cellId: string) {
    if (cells.length <= 1) return
    void persistCells(cells.filter((c) => c.id !== cellId))
  }

  async function handleExportIpynb() {
    if (!activeNb) return
    try {
      const ipynb = await exportNotebookIpynb(activeNb.id)
      const blob = new Blob([JSON.stringify(ipynb, null, 2)], { type: 'application/x-ipynb+json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${title.toLowerCase().replace(/[^a-z0-9]+/g, '-') || 'notebook'}.ipynb`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
      setStatusNotice('Exported valid nbformat v4 .ipynb notebook.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Export failed.')
    }
  }

  async function handleImportFile(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file || !activeNb) return
    try {
      const parsed = JSON.parse(await file.text()) as Record<string, unknown>
      const updated = await importNotebookIpynb(activeNb.id, parsed, file.name.replace(/\.ipynb$/i, ''))
      syncNotebookState(updated)
      setStatusNotice(`Imported ${file.name} into notebook workspace.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid .ipynb v4 file.')
    }
  }

  return (
    <div className="grid h-full min-h-0 w-full grid-cols-[minmax(0,1fr)] grid-rows-[48px_minmax(0,1fr)_28px] overflow-hidden bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <TopNav activeWorkspaceSection="research" environment="backtest" />

      <div className="flex min-h-0 min-w-0 overflow-hidden">
        <WorkspaceLeftRail />
        <main className="min-h-0 min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
          <div className="mx-auto max-w-[1320px] space-y-4 px-4 py-5 sm:px-8">
        <header className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-3 text-xs text-[var(--text-muted)]">
              <Link href="/projects" className="inline-flex items-center gap-1 hover:text-[var(--accent-blue)]">
                <ArrowLeft className="h-3.5 w-3.5" />
                Projects
              </Link>
              <span>/</span>
              <Link href={`/lab/${projectId}`} className="hover:text-[var(--accent-blue)]">
                Strategy Lab
              </Link>
              <span>/</span>
              <Link href="/pipeline" className="hover:text-[var(--accent-blue)]">
                Pipeline
              </Link>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <BookOpen className="h-5 w-5 text-[var(--accent-emerald)]" />
              <input
                aria-label="Notebook title"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                onBlur={() => void persistCells(cells, title)}
                className="min-w-[280px] rounded border border-transparent bg-transparent px-1 py-0.5 text-lg font-semibold focus:border-[var(--border-subtle)] focus:bg-[var(--bg-canvas)] focus:outline-none sm:min-w-[420px]"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            {notebooks.length > 1 && (
              <select
                aria-label="Switch notebook"
                value={activeNb?.id || ''}
                onChange={(e) => {
                  const found = notebooks.find((n) => n.id === e.target.value)
                  if (found) syncNotebookState(found)
                }}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
              >
                {notebooks.map((nb) => (
                  <option key={nb.id} value={nb.id}>
                    {nb.title}
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              onClick={async () => {
                const created = await createNotebook(projectId, `Notebook ${notebooks.length + 1}`)
                setNotebooks((prev) => [created, ...prev])
                syncNotebookState(created)
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 hover:border-[var(--accent-blue)]"
            >
              + New Notebook
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".ipynb,.json"
              className="hidden"
              onChange={(e) => void handleImportFile(e)}
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 hover:border-[var(--accent-blue)]"
            >
              <Upload className="h-3.5 w-3.5" />
              Import .ipynb
            </button>
            <button
              type="button"
              onClick={() => void handleExportIpynb()}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 hover:border-[var(--accent-emerald)]"
            >
              <Download className="h-3.5 w-3.5" />
              Export .ipynb
            </button>
            <button
              type="button"
              onClick={() => void openPublishModal()}
              className="inline-flex items-center gap-1 rounded bg-[var(--accent-emerald)] px-3 py-1.5 font-semibold text-white hover:opacity-90"
            >
              <Send className="h-3.5 w-3.5" />
              Publish Research Post
            </button>
          </div>
        </header>

        <section className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void handleRunAll()}
              className="inline-flex items-center gap-1 rounded bg-[var(--accent-blue)] px-3 py-1.5 font-semibold text-[var(--text-on-accent)] hover:opacity-90"
            >
              <Play className="h-3.5 w-3.5" />
              Run All
            </button>
            <button
              type="button"
              onClick={() => void handleRestartKernel()}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 hover:border-[var(--accent-amber)]"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Restart Kernel
            </button>
            <button
              type="button"
              onClick={() => addCell('code')}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 hover:border-[var(--accent-blue)]"
            >
              <Plus className="h-3.5 w-3.5" />
              Code
            </button>
            <button
              type="button"
              onClick={() => addCell('markdown')}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 hover:border-[var(--accent-blue)]"
            >
              <Plus className="h-3.5 w-3.5" />
              Markdown
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-[11px] text-[var(--text-muted)]">ql_data defaults:</span>
            <input
              aria-label="Default OHLCV symbol"
              value={symbol}
              onChange={(e) => setSymbol(e.target.value.toUpperCase())}
              className="w-28 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-mono"
            />
            <select
              aria-label="Default OHLCV timeframe"
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value as MarketTimeframe)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-mono"
            >
              {(['1m', '5m', '15m', '1h', '1d'] as const).map((tf) => (
                <option key={tf} value={tf}>
                  {tf}
                </option>
              ))}
            </select>
            <select
              aria-label="Default OHLCV source"
              value={dataSource}
              onChange={(e) => setDataSource(e.target.value as MarketProviderName | 'synthetic')}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-mono"
            >
              <option value="auto">auto</option>
              <option value="binance">binance</option>
              <option value="kotak_neo">kotak_neo</option>
              <option value="alpaca">alpaca</option>
              <option value="synthetic">synthetic</option>
            </select>
          </div>
        </section>

        {(error || statusNotice) && (
          <div
            className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-4 py-2 text-xs ${
              error
                ? 'border-[var(--accent-crimson)] bg-[var(--bg-surface)] text-[var(--accent-crimson)]'
                : 'border-[var(--accent-emerald)] bg-[var(--bg-surface)] text-[var(--accent-emerald)]'
            }`}
          >
            <span>{error || statusNotice}</span>
            {publishedPostId && (
              <Link href="/community/research" className="font-semibold underline">
                View in Research Feed →
              </Link>
            )}
          </div>
        )}

        {/* ql_data Quick Snippet Bar */}
        <section className="flex flex-wrap items-center gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2 text-xs">
          <span className="font-mono text-[11px] font-semibold text-[var(--accent-cyan)]">
            ql_data Snippets:
          </span>
          <button
            type="button"
            onClick={() =>
              addCell(
                'code',
                `df = ql_data.history("${symbol}", timeframe="${timeframe}", bars=120)\ndf.tail(8)`,
              )
            }
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 font-mono text-[11px] hover:border-[var(--accent-cyan)]"
          >
            + ql_data.history(...)
          </button>
          <button
            type="button"
            onClick={() => addCell('code', 'syms = ql_data.symbols()\nprint("Universe:", syms)\nsyms')}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 font-mono text-[11px] hover:border-[var(--accent-cyan)]"
          >
            + ql_data.symbols()
          </button>
          <button
            type="button"
            onClick={() =>
              addCell('code', `meta = ql_data.fundamentals("${symbol}")\nprint(meta)\nmeta`)
            }
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 font-mono text-[11px] hover:border-[var(--accent-cyan)]"
          >
            + ql_data.fundamentals(...)
          </button>
        </section>

        {loading ? (
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
            Booting sandboxed research notebook…
          </div>
        ) : (
          <section className="space-y-4">
            {cells.map((cell, idx) => {
              const isRunning = runningCellIds.has(cell.id)
              const isEditingMd = editingMarkdownIds.has(cell.id)
              return (
                <article
                  key={cell.id}
                  className="overflow-hidden rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-[11px]">
                    <div className="flex items-center gap-2 font-mono">
                      {cell.cell_type === 'code' ? (
                        <>
                          <Code2 className="h-3.5 w-3.5 text-[var(--accent-blue)]" />
                          <span className="tabular-nums text-[var(--text-muted)]">
                            In [{isRunning ? '*' : cell.execution_count ?? ' '}]
                          </span>
                        </>
                      ) : (
                        <>
                          <FileText className="h-3.5 w-3.5 text-[var(--accent-emerald)]" />
                          <span className="text-[var(--text-muted)]">Markdown</span>
                        </>
                      )}
                    </div>

                    <div className="flex items-center gap-1">
                      {cell.cell_type === 'code' ? (
                        <button
                          type="button"
                          disabled={isRunning}
                          onClick={() => void handleRunCell(cell.id)}
                          className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-0.5 font-medium hover:border-[var(--accent-emerald)] disabled:opacity-50"
                        >
                          <Play className="h-3 w-3" />
                          Run (Shift+Enter)
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => {
                            setEditingMarkdownIds((prev) => {
                              const next = new Set(prev)
                              if (next.has(cell.id)) next.delete(cell.id)
                              else next.add(cell.id)
                              return next
                            })
                          }}
                          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-0.5 font-medium"
                        >
                          {isEditingMd ? 'Preview' : 'Edit'}
                        </button>
                      )}
                      <button
                        type="button"
                        disabled={idx === 0}
                        onClick={() => moveCell(idx, -1)}
                        aria-label="Move cell up"
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-1 disabled:opacity-30"
                      >
                        <ArrowUp className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        disabled={idx === cells.length - 1}
                        onClick={() => moveCell(idx, 1)}
                        aria-label="Move cell down"
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-1 disabled:opacity-30"
                      >
                        <ArrowDown className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        disabled={cells.length <= 1}
                        onClick={() => deleteCell(cell.id)}
                        aria-label="Delete cell"
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-1 text-[var(--accent-crimson)] disabled:opacity-30"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  </div>

                  {cell.cell_type === 'markdown' ? (
                    isEditingMd ? (
                      <div className="p-3">
                        <textarea
                          rows={4}
                          value={cell.source}
                          onChange={(e) => {
                            const val = e.target.value
                            setCells((prev) =>
                              prev.map((c) => (c.id === cell.id ? { ...c, source: val } : c)),
                            )
                          }}
                          onBlur={() => void persistCells(cells)}
                          className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 font-mono text-xs focus:border-[var(--accent-blue)] focus:outline-none"
                        />
                      </div>
                    ) : (
                      <MarkdownPreview source={cell.source} />
                    )
                  ) : (
                    <>
                      <CodeCellEditor
                        cell={cell}
                        theme={theme}
                        running={isRunning}
                        onChange={(nextSource) => {
                          setCells((prev) =>
                            prev.map((c) => (c.id === cell.id ? { ...c, source: nextSource } : c)),
                          )
                        }}
                        onRun={() => void handleRunCell(cell.id)}
                      />
                      <NotebookOutputView outputs={cell.outputs} />
                    </>
                  )}
                </article>
              )
            })}
          </section>
        )}

        {publishOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
            <form
              onSubmit={handlePublishSubmit}
              className="w-full max-w-md space-y-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-6 shadow-2xl"
            >
              <div className="flex items-center justify-between">
                <h2 className="font-heading text-base font-semibold">Publish Research Post</h2>
                <button type="button" onClick={() => setPublishOpen(false)}>
                  <X className="h-4 w-4 text-[var(--text-muted)]" />
                </button>
              </div>
              <label className="block text-xs">
                <span className="text-[var(--text-muted)]">Post Title</span>
                <input
                  value={publishTitle}
                  onChange={(e) => setPublishTitle(e.target.value)}
                  required
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                />
              </label>
              <label className="block text-xs">
                <span className="text-[var(--text-muted)]">Summary</span>
                <textarea
                  value={publishSummary}
                  onChange={(e) => setPublishSummary(e.target.value)}
                  rows={2}
                  placeholder="Key finding or statistical conclusion..."
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-xs"
                />
              </label>
              <label className="block text-xs">
                <span className="text-[var(--text-muted)]">Tags (comma-separated)</span>
                <input
                  value={publishTags}
                  onChange={(e) => setPublishTags(e.target.value)}
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-mono text-xs"
                />
              </label>
              <label className="block text-xs">
                <span className="text-[var(--text-muted)]">Attach Backtest Snapshot (Optional)</span>
                <select
                  value={publishBacktestId}
                  onChange={(e) => setPublishBacktestId(e.target.value)}
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-mono text-xs"
                >
                  <option value="">None</option>
                  {projectBacktests.map((run) => (
                    <option key={run.id} value={run.id}>
                      {run.name || run.symbol} — Sharpe {typeof run.sharpe === 'number' ? run.sharpe.toFixed(2) : '—'}
                    </option>
                  ))}
                </select>
              </label>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setPublishOpen(false)}
                  className="rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={publishing}
                  className="rounded bg-[var(--accent-emerald)] px-4 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                >
                  {publishing ? 'Publishing…' : 'Publish to Research Feed'}
                </button>
              </div>
            </form>
          </div>
        )}
          </div>
      </main>
      </div>

      <TelemetryStatusBar
        indexTicks={[]}
        wsStatus="connected"
        wsLatencyMs={null}
        providerStatus={null}
        telemetry={null}
        refreshingIp={false}
        onRefreshIp={() => {}}
      />
    </div>
  )
}
