'use client'

import Editor, { type BeforeMount } from '@monaco-editor/react'
import { Code2 } from 'lucide-react'
import { STRATEGY_TEMPLATES, type StrategyTemplateId } from './templates'

interface StrategyEditorProps {
  code: string
  theme: 'dark' | 'light'
  activeTemplateId: StrategyTemplateId
  onChangeCode: (value: string) => void
  onSelectTemplate: (templateId: StrategyTemplateId) => void
}

const registerQuantLoomTheme: BeforeMount = (monaco) => {
  const color = (token: string) => getComputedStyle(document.documentElement).getPropertyValue(token).trim().replace(/^#/, '')
  const alpha = (token: string, suffix: string) => `${color(token)}${suffix}`
  const palette = (light: boolean) => ({
    base: light ? 'vs' as const : 'vs-dark' as const,
    inherit: true,
    rules: [
      { token: '', foreground: color('--text-primary'), background: color('--bg-canvas') },
      { token: 'comment', foreground: color('--text-muted'), fontStyle: 'italic' },
      { token: 'keyword', foreground: color('--accent-cyan'), fontStyle: 'bold' },
      { token: 'string', foreground: color('--accent-amber') },
      { token: 'number', foreground: color('--accent-blue') },
      { token: 'type.identifier', foreground: color('--accent-blue') },
      { token: 'identifier', foreground: color('--text-primary') },
    ],
    colors: {
      'editor.background': `#${color('--bg-canvas')}`,
      'editor.foreground': `#${color('--text-primary')}`,
      'editor.selectionBackground': `#${alpha('--accent-blue', '55')}`,
      'editor.inactiveSelectionBackground': `#${alpha('--accent-blue', '33')}`,
      'editor.lineHighlightBackground': `#${color('--bg-elevated')}`,
      'editorGutter.background': `#${color('--bg-canvas')}`,
      'editorLineNumber.foreground': `#${color('--text-muted')}`,
      'editorLineNumber.activeForeground': `#${color('--accent-cyan')}`,
      'editorCursor.foreground': `#${color('--accent-cyan')}`,
      'editorIndentGuide.background': `#${color('--border-subtle')}`,
      'editorIndentGuide.activeBackground': `#${color('--accent-blue')}`,
    },
  })
  monaco.editor.defineTheme('quantloom-dark', palette(false))
  monaco.editor.defineTheme('quantloom-light', palette(true))
}

export function StrategyEditor({
  code,
  theme,
  activeTemplateId,
  onChangeCode,
  onSelectTemplate,
}: StrategyEditorProps) {
  const activeTemplate =
    STRATEGY_TEMPLATES.find((item) => item.id === activeTemplateId) ?? STRATEGY_TEMPLATES[0]

  return (
    <div className="flex h-full min-h-0 flex-col bg-[var(--ql-bg)]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ql-border)] bg-[var(--ql-surface)] px-3 py-1.5 text-xs">
        <div className="flex items-center gap-2">
          <Code2 className="h-3.5 w-3.5 text-[var(--accent-cyan)]" />
          <span className="font-mono text-[var(--ql-text)]">{activeTemplate.filename}</span>
          <span className="hidden font-mono text-[11px] text-[var(--ql-muted)] xl:inline">
            Python 3.11+ • AST Sandboxed
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1">
          {STRATEGY_TEMPLATES.map((tpl) => {
            const active = tpl.id === activeTemplateId
            return (
              <button
                key={tpl.id}
                type="button"
                title={tpl.summary}
                onClick={() => onSelectTemplate(tpl.id)}
                className={`rounded px-2 py-0.5 font-mono text-[11px] transition ${
                  active
                    ? 'bg-[var(--accent-blue)] text-[var(--text-on-accent)]'
                    : 'border border-[var(--ql-border)] bg-[var(--ql-bg)] text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
                }`}
              >
                {tpl.label}
              </button>
            )
          })}
        </div>
      </div>

      <div className="min-h-0 flex-1">
        <Editor
          height="100%"
          defaultLanguage="python"
          beforeMount={registerQuantLoomTheme}
          theme={theme === 'dark' ? 'quantloom-dark' : 'quantloom-light'}
          value={code}
          onChange={(val) => onChangeCode(val ?? '')}
          options={{
            fontFamily: 'JetBrains Mono, ui-monospace, monospace',
            fontSize: 12.5,
            lineHeight: 19,
            minimap: { enabled: false },
            scrollBeyondLastLine: false,
            automaticLayout: true,
            padding: { top: 10, bottom: 10 },
          }}
        />
      </div>
    </div>
  )
}
