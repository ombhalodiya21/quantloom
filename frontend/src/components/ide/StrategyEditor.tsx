'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Editor, { DiffEditor, type BeforeMount, type Monaco } from '@monaco-editor/react'
import {
  AlertTriangle,
  CheckCircle2,
  Code2,
  FileCode2,
  FilePlus2,
  Folder,
  FolderOpen,
  FolderTree,
  History,
  Pencil,
  RotateCcw,
  Settings,
  Trash2,
  X,
} from 'lucide-react'
import {
  fetchProjectFileVersions,
  restoreProjectFileVersion,
  validateEditorCode,
} from '@/lib/api'
import type {
  EditorValidationMarker,
  ProjectFileRecord,
  ProjectFileVersion,
} from '@/lib/types'
import { SlideOverDrawer } from '../ui/SlideOverDrawer'
import { defineQuantLoomThemes, registerQuantLoomIntelliSense } from './quantloomIntelliSense'
import { STRATEGY_TEMPLATES, type StrategyTemplateId } from './templates'

interface StrategyEditorProps {
  code: string
  theme: 'dark' | 'light'
  activeTemplateId: StrategyTemplateId
  onChangeCode: (value: string) => void
  onSelectTemplate: (templateId: StrategyTemplateId) => void
  projectId?: string
  projectFiles?: string[]
  projectFileRecords?: ProjectFileRecord[]
  activeProjectFile?: string
  dirtyProjectFiles?: Set<string>
  projectFileNotice?: string
  onSelectProjectFile?: (path: string) => void
  onSaveProjectFile?: () => void
  onCreateProjectFile?: () => void
  onRenameProjectFile?: (oldPath: string) => void
  onDeleteProjectFile?: (path: string) => void
  onRestoreVersionContent?: (saved: ProjectFileRecord) => void
  onMarkersChange?: (markers: EditorValidationMarker[]) => void
  jumpToLocation?: { line: number; col?: number; seq: number } | null
}

type EditorThemeChoice = 'auto' | 'quantloom-dark' | 'quantloom-light' | 'high-contrast'

interface EditorSettings {
  editorTheme: EditorThemeChoice
  fontSize: number
  tabSize: 2 | 4
  wordWrap: 'off' | 'on'
  minimap: boolean
  keybindings: 'standard' | 'compact'
}

const DEFAULT_EDITOR_SETTINGS: EditorSettings = {
  editorTheme: 'auto',
  fontSize: 13,
  tabSize: 4,
  wordWrap: 'off',
  minimap: false,
  keybindings: 'standard',
}

const EDITOR_SETTINGS_KEY = 'quantloom_editor_settings_v1'

function loadEditorSettings(): EditorSettings {
  if (typeof window === 'undefined') return DEFAULT_EDITOR_SETTINGS
  try {
    const raw = window.localStorage.getItem(EDITOR_SETTINGS_KEY)
    if (!raw) return DEFAULT_EDITOR_SETTINGS
    const parsed = JSON.parse(raw) as Partial<EditorSettings>
    return {
      editorTheme:
        parsed.editorTheme === 'quantloom-dark' ||
        parsed.editorTheme === 'quantloom-light' ||
        parsed.editorTheme === 'high-contrast'
          ? parsed.editorTheme
          : 'auto',
      fontSize:
        typeof parsed.fontSize === 'number' && parsed.fontSize >= 11 && parsed.fontSize <= 20
          ? parsed.fontSize
          : 13,
      tabSize: parsed.tabSize === 2 ? 2 : 4,
      wordWrap: parsed.wordWrap === 'on' ? 'on' : 'off',
      minimap: Boolean(parsed.minimap),
      keybindings: parsed.keybindings === 'compact' ? 'compact' : 'standard',
    }
  } catch {
    return DEFAULT_EDITOR_SETTINGS
  }
}

interface TreeNode {
  name: string
  path: string
  isDir: boolean
  children: TreeNode[]
}

function buildFileTree(paths: string[]): TreeNode[] {
  const root: TreeNode[] = []
  for (const fullPath of [...paths].sort()) {
    const parts = fullPath.split('/').filter(Boolean)
    let level = root
    let acc = ''
    for (let i = 0; i < parts.length; i += 1) {
      const part = parts[i]
      acc = acc ? `${acc}/${part}` : part
      const isDir = i < parts.length - 1
      let existing = level.find((node) => node.name === part && node.isDir === isDir)
      if (!existing) {
        existing = { name: part, path: acc, isDir, children: [] }
        level.push(existing)
      }
      level = existing.children
    }
  }
  const sortNodes = (nodes: TreeNode[]): TreeNode[] =>
    nodes
      .sort((a, b) => (a.isDir === b.isDir ? a.name.localeCompare(b.name) : a.isDir ? -1 : 1))
      .map((node) => ({ ...node, children: sortNodes(node.children) }))
  return sortNodes(root)
}

function resolveLanguage(filename: string | undefined): string {
  const lower = (filename || 'strategy.py').toLowerCase()
  if (lower.endsWith('.json')) return 'json'
  if (lower.endsWith('.md')) return 'markdown'
  if (lower.endsWith('.yaml') || lower.endsWith('.yml')) return 'yaml'
  return 'python'
}

export function StrategyEditor({
  code,
  theme,
  activeTemplateId,
  onChangeCode,
  onSelectTemplate,
  projectId,
  projectFiles = [],
  projectFileRecords = [],
  activeProjectFile,
  dirtyProjectFiles = new Set(),
  projectFileNotice,
  onSelectProjectFile,
  onSaveProjectFile,
  onCreateProjectFile,
  onRenameProjectFile,
  onDeleteProjectFile,
  onRestoreVersionContent,
  onMarkersChange,
  jumpToLocation = null,
}: StrategyEditorProps) {
  const activeTemplate =
    STRATEGY_TEMPLATES.find((item) => item.id === activeTemplateId) ?? STRATEGY_TEMPLATES[0]
  const currentFilename = projectId ? activeProjectFile || 'strategy.py' : activeTemplate.filename

  const monacoRef = useRef<Monaco | null>(null)
  const editorHostRef = useRef<HTMLDivElement | null>(null)
  const editorRef = useRef<Parameters<NonNullable<Parameters<typeof Editor>[0]['onMount']>>[0] | null>(
    null,
  )

  useEffect(() => {
    const host = editorHostRef.current
    if (!host || typeof ResizeObserver === 'undefined') return undefined
    const observer = new ResizeObserver(() => {
      editorRef.current?.layout()
    })
    observer.observe(host)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!jumpToLocation || !editorRef.current) return
    const lineNumber = Math.max(1, Math.trunc(jumpToLocation.line))
    const column = Math.max(1, Math.trunc(jumpToLocation.col ?? 1))
    editorRef.current.revealLineInCenter(lineNumber)
    editorRef.current.setPosition({ lineNumber, column })
    editorRef.current.focus()
  }, [jumpToLocation])

  const [settings, setSettings] = useState<EditorSettings>(() => loadEditorSettings())
  const [treeOpen, setTreeOpen] = useState<boolean>(Boolean(projectId))
  const [expandedDirs, setExpandedDirs] = useState<Set<string>>(() => new Set(['strategies', 'indicators']))
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [versions, setVersions] = useState<ProjectFileVersion[]>([])
  const [versionsLoading, setVersionsLoading] = useState(false)
  const [selectedVersion, setSelectedVersion] = useState<ProjectFileVersion | null>(null)
  const [historyNotice, setHistoryNotice] = useState('')
  const [markers, setMarkers] = useState<EditorValidationMarker[]>([])

  const allFilePaths = useMemo(
    () =>
      projectFileRecords.length > 0
        ? projectFileRecords.map((item) => item.path)
        : projectFiles,
    [projectFileRecords, projectFiles],
  )
  const activeFileRecord = useMemo(
    () => projectFileRecords.find((item) => item.path === activeProjectFile),
    [activeProjectFile, projectFileRecords],
  )
  const fileTree = useMemo(() => buildFileTree(allFilePaths), [allFilePaths])

  useEffect(() => {
    try {
      window.localStorage.setItem(EDITOR_SETTINGS_KEY, JSON.stringify(settings))
    } catch {
      // Ignore storage failures in restricted contexts
    }
  }, [settings])

  const effectiveMonacoTheme =
    settings.editorTheme === 'auto'
      ? theme === 'dark'
        ? 'quantloom-dark'
        : 'quantloom-light'
      : settings.editorTheme

  useEffect(() => {
    if (monacoRef.current) {
      defineQuantLoomThemes(monacoRef.current)
      monacoRef.current.editor.setTheme(effectiveMonacoTheme)
    }
  }, [theme, effectiveMonacoTheme])

  const applyMonacoMarkers = useCallback((nextMarkers: EditorValidationMarker[]) => {
    setMarkers(nextMarkers)
    onMarkersChange?.(nextMarkers)
    const monaco = monacoRef.current
    const model = editorRef.current?.getModel()
    if (!monaco || !model) return
    monaco.editor.setModelMarkers(
      model,
      'quantloom-ast',
      nextMarkers.map((m) => ({
        startLineNumber: Math.max(1, m.line),
        startColumn: Math.max(1, m.col),
        endLineNumber: Math.max(1, m.endLine || m.line),
        endColumn: Math.max(2, m.endCol || m.col + 1),
        severity:
          m.severity === 'error'
            ? monaco.MarkerSeverity.Error
            : monaco.MarkerSeverity.Warning,
        message: m.message,
      })),
    )
  }, [onMarkersChange])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      validateEditorCode(code, currentFilename)
        .then((res) => applyMonacoMarkers(res.markers))
        .catch(() => {
          // Leave existing markers unchanged if offline/unauthenticated
        })
    }, 450)
    return () => window.clearTimeout(timer)
  }, [applyMonacoMarkers, code, currentFilename])

  const openVersionHistory = useCallback(async () => {
    setHistoryOpen(true)
    setHistoryNotice('')
    if (!projectId || !activeFileRecord?.id) {
      setVersions([])
      setSelectedVersion(null)
      return
    }
    setVersionsLoading(true)
    try {
      const list = await fetchProjectFileVersions(projectId, activeFileRecord.id)
      setVersions(list)
      setSelectedVersion(list[0] ?? null)
    } catch (error) {
      setHistoryNotice(error instanceof Error ? error.message : 'Unable to load file versions.')
    } finally {
      setVersionsLoading(false)
    }
  }, [activeFileRecord?.id, projectId])

  const handleRestoreVersion = useCallback(async () => {
    if (!projectId || !activeFileRecord?.id || !selectedVersion) return
    setVersionsLoading(true)
    try {
      const restored = await restoreProjectFileVersion(
        projectId,
        activeFileRecord.id,
        selectedVersion.id,
      )
      onRestoreVersionContent?.(restored)
      setHistoryNotice(`Restored v${selectedVersion.version_num} as v${restored.version_num ?? 'latest'}`)
      const refreshed = await fetchProjectFileVersions(projectId, activeFileRecord.id)
      setVersions(refreshed)
      setSelectedVersion(refreshed[0] ?? null)
    } catch (error) {
      setHistoryNotice(error instanceof Error ? error.message : 'Version restore failed.')
    } finally {
      setVersionsLoading(false)
    }
  }, [activeFileRecord?.id, onRestoreVersionContent, projectId, selectedVersion])

  const handleBeforeMount: BeforeMount = (monaco) => {
    monacoRef.current = monaco
    registerQuantLoomIntelliSense(monaco)
  }

  const errorCount = markers.filter((m) => m.severity === 'error').length
  const warningCount = markers.filter((m) => m.severity === 'warning').length

  const renderTreeNodes = (nodes: TreeNode[], depth = 0) =>
    nodes.map((node) => {
      if (node.isDir) {
        const isOpen = expandedDirs.has(node.path)
        return (
          <div key={`dir-${node.path}`}>
            <button
              type="button"
              onClick={() =>
                setExpandedDirs((prev) => {
                  const next = new Set(prev)
                  if (next.has(node.path)) next.delete(node.path)
                  else next.add(node.path)
                  return next
                })
              }
              style={{ paddingLeft: `${8 + depth * 12}px` }}
              className="flex w-full items-center gap-1.5 py-1 pr-2 text-left font-mono text-[11px] text-[var(--ql-muted)] hover:bg-[var(--bg-elevated)] hover:text-[var(--ql-text)]"
            >
              {isOpen ? <FolderOpen className="h-3.5 w-3.5 text-[var(--accent-cyan)]" /> : <Folder className="h-3.5 w-3.5 text-[var(--accent-cyan)]" />}
              <span className="truncate">{node.name}</span>
            </button>
            {isOpen && renderTreeNodes(node.children, depth + 1)}
          </div>
        )
      }

      const active = activeProjectFile === node.path
      const dirty = dirtyProjectFiles.has(node.path)
      return (
        <div
          key={`file-${node.path}`}
          style={{ paddingLeft: `${8 + depth * 12}px` }}
          className={`group flex items-center justify-between gap-1 py-1 pr-1.5 font-mono text-[11px] ${
            active
              ? 'bg-[var(--bg-elevated)] font-semibold text-[var(--text-primary)]'
              : 'text-[var(--text-muted)] hover:bg-[var(--bg-elevated)]/60 hover:text-[var(--text-primary)]'
          }`}
        >
          <button
            type="button"
            onClick={() => onSelectProjectFile?.(node.path)}
            className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
          >
            <FileCode2 className="h-3.5 w-3.5 shrink-0 text-[var(--accent-blue)]" />
            <span className="truncate">{node.name}</span>
            {dirty && <span className="text-[var(--accent-amber)]" aria-label="Unsaved changes">●</span>}
          </button>
          <div className="hidden items-center gap-0.5 group-hover:flex">
            {onRenameProjectFile && (
              <button
                type="button"
                title={`Rename ${node.path}`}
                onClick={() => onRenameProjectFile(node.path)}
                className="rounded p-0.5 text-[var(--ql-muted)] hover:text-[var(--ql-text)]"
              >
                <Pencil className="h-3 w-3" />
              </button>
            )}
            {onDeleteProjectFile && allFilePaths.length > 1 && (
              <button
                type="button"
                title={`Delete ${node.path}`}
                onClick={() => onDeleteProjectFile(node.path)}
                className="rounded p-0.5 text-[var(--ql-muted)] hover:text-rose-400"
              >
                <Trash2 className="h-3 w-3" />
              </button>
            )}
          </div>
        </div>
      )
    })

  return (
    <div className="relative flex h-full min-h-0 min-w-0 flex-col bg-[var(--ql-bg)]">
      {/* Compact Single-Row Editor Toolbar */}
      <div className="flex h-9 min-w-0 shrink-0 items-center justify-between gap-2 overflow-hidden border-b border-[var(--ql-border)] bg-[var(--ql-surface)] px-2.5 text-xs">
        <div className="flex min-w-0 flex-1 items-center gap-2 overflow-hidden whitespace-nowrap">
          {projectId && (
            <button
              type="button"
              onClick={() => setTreeOpen((open) => !open)}
              title="Toggle file tree explorer"
              className={`shrink-0 rounded border px-1.5 py-0.5 transition ${
                treeOpen
                  ? 'border-[var(--accent-cyan)] bg-[var(--ql-bg)] text-[var(--accent-cyan)]'
                  : 'border-[var(--ql-border)] text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
              }`}
            >
              <FolderTree className="h-3.5 w-3.5" />
            </button>
          )}
          <Code2 className="h-3.5 w-3.5 shrink-0 text-[var(--accent-cyan)]" />
          <span className="min-w-0 truncate font-mono text-[var(--ql-text)]">{currentFilename}</span>
          <span
            className={`inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 font-mono text-[10px] ${
              errorCount > 0
                ? 'bg-rose-500/15 text-rose-400'
                : warningCount > 0
                  ? 'bg-amber-500/15 text-[var(--accent-amber)]'
                  : 'bg-emerald-500/15 text-emerald-400'
            }`}
          >
            {errorCount > 0 || warningCount > 0 ? (
              <AlertTriangle className="h-3 w-3" />
            ) : (
              <CheckCircle2 className="h-3 w-3" />
            )}
            <span>
              {errorCount} err · {warningCount} warn
            </span>
          </span>
        </div>

        <div className="flex shrink-0 items-center gap-1 whitespace-nowrap">
          <select
            aria-label="Strategy template"
            value={activeTemplateId}
            onChange={(e) => onSelectTemplate(e.target.value as StrategyTemplateId)}
            className="h-6 max-w-[155px] rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-1.5 font-mono text-[11px] text-[var(--ql-text)] outline-none focus:border-[var(--accent-blue)]"
          >
            {STRATEGY_TEMPLATES.map((tpl) => (
              <option key={tpl.id} value={tpl.id}>
                {tpl.label}
              </option>
            ))}
          </select>
          {projectId && (
            <button
              type="button"
              onClick={() => void openVersionHistory()}
              title="Version History"
              className="inline-flex h-6 items-center gap-1 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-1.5 font-mono text-[11px] text-[var(--ql-muted)] hover:text-[var(--ql-text)]"
            >
              <History className="h-3 w-3 shrink-0" />
              <span className="hidden 2xl:inline">History</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => setSettingsOpen(true)}
            title="Editor preferences"
            className="inline-flex h-6 items-center justify-center rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-1.5 text-[var(--ql-muted)] hover:text-[var(--ql-text)]"
          >
            <Settings className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Horizontal Tab Strip */}
      {projectId && (
        <div className="flex min-h-9 items-center gap-1 overflow-x-auto border-b border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-1">
          {allFilePaths.map((path) => (
            <button
              key={path}
              type="button"
              onClick={() => onSelectProjectFile?.(path)}
              className={`shrink-0 rounded px-2 py-1 font-mono text-[10px] ${
                activeProjectFile === path
                  ? 'bg-[var(--bg-elevated)] text-[var(--text-primary)]'
                  : 'text-[var(--text-muted)] hover:bg-[var(--bg-elevated)]'
              }`}
            >
              {path}
              {dirtyProjectFiles.has(path) && (
                <span className="ml-1 text-[var(--accent-amber)]" aria-label="Unsaved changes">
                  ●
                </span>
              )}
            </button>
          ))}
          <button
            type="button"
            onClick={onCreateProjectFile}
            className="inline-flex shrink-0 items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-[10px] text-[var(--ql-text)]"
          >
            <FilePlus2 className="h-3 w-3" />
            <span>File</span>
          </button>
          <button
            type="button"
            onClick={onSaveProjectFile}
            disabled={!activeProjectFile || !dirtyProjectFiles.has(activeProjectFile)}
            className="ml-auto shrink-0 rounded bg-[var(--accent-blue)] px-2 py-1 text-[10px] font-semibold text-[var(--text-on-accent)] disabled:opacity-45"
          >
            Save · Ctrl+S
          </button>
          {projectFileNotice && (
            <span role="status" className="max-w-44 truncate text-[10px] text-[var(--text-muted)]">
              {projectFileNotice}
            </span>
          )}
        </div>
      )}

      {/* Main Tree + Editor Split */}
      <div className="flex min-h-0 flex-1">
        {projectId && treeOpen && (
          <aside className="flex w-52 shrink-0 flex-col border-r border-[var(--ql-border)] bg-[var(--ql-surface)]">
            <div className="flex items-center justify-between border-b border-[var(--ql-border)] px-2.5 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-[var(--ql-muted)]">
              <span>Explorer</span>
              {onCreateProjectFile && (
                <button
                  type="button"
                  onClick={onCreateProjectFile}
                  title="New file"
                  className="rounded p-0.5 text-[var(--ql-muted)] hover:text-[var(--ql-text)]"
                >
                  <FilePlus2 className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto py-1">
              {fileTree.length === 0 ? (
                <p className="px-3 py-2 text-[11px] text-[var(--ql-muted)]">No files saved yet.</p>
              ) : (
                renderTreeNodes(fileTree)
              )}
            </div>
          </aside>
        )}

        <div ref={editorHostRef} className="min-h-0 min-w-0 flex-1 overflow-hidden">
          <Editor
            height="100%"
            language={resolveLanguage(currentFilename)}
            beforeMount={handleBeforeMount}
            onMount={(editor, monaco) => {
              editorRef.current = editor
              monacoRef.current = monaco
              applyMonacoMarkers(markers)
            }}
            theme={effectiveMonacoTheme}
            value={code}
            onChange={(val) => onChangeCode(val ?? '')}
            options={{
              fontFamily: 'JetBrains Mono, ui-monospace, monospace',
              fontSize: settings.fontSize,
              tabSize: settings.tabSize,
              wordWrap: settings.wordWrap,
              lineHeight: Math.round(settings.fontSize * 1.48),
              minimap: { enabled: settings.minimap },
              scrollBeyondLastLine: false,
              automaticLayout: true,
              quickSuggestions: true,
              parameterHints: { enabled: true },
              padding: { top: 10, bottom: 10 },
            }}
          />
        </div>
      </div>

      {/* Version History & Diff Drawer */}
      <SlideOverDrawer
        open={historyOpen}
        title={`Version History — ${currentFilename}`}
        subtitle="Compare any snapshot against current editor buffer and restore with one click."
        onClose={() => setHistoryOpen(false)}
        width="xl"
      >
        <div className="grid h-full min-h-[420px] grid-cols-1 overflow-hidden rounded-lg border border-[var(--ql-border)] md:grid-cols-[240px_1fr]">
          <div className="overflow-y-auto border-b border-[var(--ql-border)] p-2 md:border-b-0 md:border-r">
            {versionsLoading && (
              <p className="p-2 text-xs text-[var(--ql-muted)]">Loading versions…</p>
            )}
            {!versionsLoading && versions.length === 0 && (
              <p className="p-2 text-xs text-[var(--ql-muted)]">
                Save this file or push via `ql push` to create snapshots.
              </p>
            )}
            <div className="space-y-1">
              {versions.map((ver) => (
                <button
                  key={ver.id}
                  type="button"
                  onClick={() => setSelectedVersion(ver)}
                  className={`w-full rounded border px-2.5 py-2 text-left text-xs transition ${
                    selectedVersion?.id === ver.id
                      ? 'border-[var(--accent-cyan)] bg-[var(--ql-bg)] text-[var(--ql-text)]'
                      : 'border-[var(--ql-border)]/70 bg-transparent text-[var(--ql-muted)] hover:bg-[var(--ql-bg)]'
                  }`}
                >
                  <div className="flex items-center justify-between font-mono text-[11px]">
                    <span className="font-semibold text-[var(--accent-cyan)]">
                      v{ver.version_num}
                    </span>
                    <span>{ver.created_at.slice(0, 16).replace('T', ' ')}</span>
                  </div>
                  <p className="mt-1 truncate text-[11px]">{ver.commit_note}</p>
                </button>
              ))}
            </div>
          </div>

          <div className="flex min-h-0 flex-col bg-[var(--ql-bg)]">
            <div className="flex items-center justify-between border-b border-[var(--ql-border)] px-3 py-2 text-xs">
              <span className="font-mono text-[var(--ql-muted)]">
                {selectedVersion
                  ? `Snapshot v${selectedVersion.version_num} vs Current Buffer`
                  : 'Select a snapshot'}
              </span>
              <div className="flex items-center gap-2">
                {historyNotice && (
                  <span className="text-[11px] text-[var(--accent-cyan)]">{historyNotice}</span>
                )}
                <button
                  type="button"
                  disabled={!selectedVersion || versionsLoading}
                  onClick={() => void handleRestoreVersion()}
                  className="inline-flex items-center gap-1 rounded bg-[var(--accent-blue)] px-2.5 py-1 text-xs font-semibold text-[var(--text-on-accent)] disabled:opacity-45"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  <span>Restore Version</span>
                </button>
              </div>
            </div>
            <div className="min-h-0 flex-1">
              {selectedVersion ? (
                <DiffEditor
                  height="100%"
                  language={resolveLanguage(currentFilename)}
                  theme={effectiveMonacoTheme}
                  original={selectedVersion.content}
                  modified={code}
                  options={{
                    readOnly: true,
                    renderSideBySide: true,
                    minimap: { enabled: false },
                    fontFamily: 'JetBrains Mono, ui-monospace, monospace',
                    fontSize: 12,
                  }}
                />
              ) : (
                <div className="flex h-full items-center justify-center text-xs text-[var(--ql-muted)]">
                  No file snapshot selected.
                </div>
              )}
            </div>
          </div>
        </div>
      </SlideOverDrawer>

      {/* Editor Settings Modal */}
      {settingsOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--bg-overlay)] p-4 backdrop-blur-xs">
          <div className="w-full max-w-md rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface)] p-6">
            <div className="flex items-center justify-between border-b border-[var(--ql-border)] pb-3">
              <h2 className="font-heading text-sm font-semibold text-[var(--ql-text)]">
                Monaco Editor Settings
              </h2>
              <button
                type="button"
                onClick={() => setSettingsOpen(false)}
                className="rounded border border-[var(--ql-border)] p-1 text-[var(--ql-muted)]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-4 space-y-3 text-xs">
              <label className="block">
                <span className="font-medium text-[var(--ql-muted)]">Editor Theme</span>
                <select
                  value={settings.editorTheme}
                  onChange={(e) =>
                    setSettings((prev) => ({
                      ...prev,
                      editorTheme: e.target.value as EditorThemeChoice,
                    }))
                  }
                  className="mt-1 w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 text-[var(--ql-text)]"
                >
                  <option value="auto">Follow Workspace Theme ({theme})</option>
                  <option value="quantloom-dark">QuantLoom Obsidian Dark</option>
                  <option value="quantloom-light">QuantLoom Sunlit Brushed-Aluminum Light</option>
                  <option value="high-contrast">High Contrast Accessibility</option>
                </select>
              </label>

              <div className="grid grid-cols-2 gap-3">
                <label className="block">
                  <span className="font-medium text-[var(--ql-muted)]">Font Size (px)</span>
                  <input
                    type="number"
                    min={11}
                    max={20}
                    value={settings.fontSize}
                    onChange={(e) =>
                      setSettings((prev) => ({
                        ...prev,
                        fontSize: Math.min(20, Math.max(11, Number(e.target.value) || 13)),
                      }))
                    }
                    className="mt-1 w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-[var(--ql-text)]"
                  />
                </label>

                <label className="block">
                  <span className="font-medium text-[var(--ql-muted)]">Tab Indentation</span>
                  <select
                    value={settings.tabSize}
                    onChange={(e) =>
                      setSettings((prev) => ({
                        ...prev,
                        tabSize: Number(e.target.value) === 2 ? 2 : 4,
                      }))
                    }
                    className="mt-1 w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 font-mono text-[var(--ql-text)]"
                  >
                    <option value={4}>4 spaces (PEP 8)</option>
                    <option value={2}>2 spaces</option>
                  </select>
                </label>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <label className="block">
                  <span className="font-medium text-[var(--ql-muted)]">Word Wrap</span>
                  <select
                    value={settings.wordWrap}
                    onChange={(e) =>
                      setSettings((prev) => ({
                        ...prev,
                        wordWrap: e.target.value === 'on' ? 'on' : 'off',
                      }))
                    }
                    className="mt-1 w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 text-[var(--ql-text)]"
                  >
                    <option value="off">Off</option>
                    <option value="on">On (Wrap lines)</option>
                  </select>
                </label>

                <label className="block">
                  <span className="font-medium text-[var(--ql-muted)]">Keybindings</span>
                  <select
                    value={settings.keybindings}
                    onChange={(e) =>
                      setSettings((prev) => ({
                        ...prev,
                        keybindings: e.target.value === 'compact' ? 'compact' : 'standard',
                      }))
                    }
                    className="mt-1 w-full rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2.5 py-1.5 text-[var(--ql-text)]"
                  >
                    <option value="standard">Standard (Ctrl+S Save)</option>
                    <option value="compact">Compact VS Code</option>
                  </select>
                </label>
              </div>

              <label className="flex items-center gap-2 pt-1">
                <input
                  type="checkbox"
                  checked={settings.minimap}
                  onChange={(e) =>
                    setSettings((prev) => ({ ...prev, minimap: e.target.checked }))
                  }
                />
                <span className="text-[var(--ql-text)]">Show code minimap</span>
              </label>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
