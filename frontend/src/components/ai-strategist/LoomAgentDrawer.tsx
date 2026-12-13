'use client'

import Link from 'next/link'
import { useState } from 'react'
import { DiffEditor } from '@monaco-editor/react'
import {
  Bot,
  Check,
  CheckCircle2,
  Play,
  Rocket,
  ShieldAlert,
  Sparkles,
  Wrench,
  X,
} from 'lucide-react'
import { runLoomAgent } from '@/lib/api'
import type { LoomAgentAction, LoomAgentResponse, MarketTimeframe } from '@/lib/types'

interface LoomAgentDrawerProps {
  open: boolean
  onClose: () => void
  projectId?: string
  symbol: string
  timeframe: MarketTimeframe
  code: string
  theme: 'dark' | 'light'
  lastTraceback?: string | null
  onApplyCode: (nextCode: string) => void
  onOpen4Gate?: () => void
  onPaperDeployed?: () => void
}

export function LoomAgentDrawer({
  open,
  onClose,
  projectId,
  symbol,
  timeframe,
  code,
  theme,
  lastTraceback,
  onApplyCode,
  onOpen4Gate,
  onPaperDeployed,
}: LoomAgentDrawerProps) {
  const [prompt, setPrompt] = useState('')
  const [provider, setProvider] = useState<'offline' | 'gemini' | 'ollama'>('offline')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<LoomAgentResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  if (!open) return null

  async function invokeAgent(action: LoomAgentAction, customPrompt?: string) {
    setBusy(true)
    setError(null)
    try {
      const res = await runLoomAgent({
        project_id: projectId ?? null,
        action,
        prompt: customPrompt ?? prompt,
        code,
        symbol,
        timeframe,
        traceback_text: lastTraceback || '',
        provider,
      })
      setResult(res)
      if (res.paper_run_id) {
        onPaperDeployed?.()
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'LoomAgent request failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <aside
      aria-label="LoomAgent AI Copilot"
      className="z-40 flex min-h-0 w-full shrink-0 flex-col overflow-hidden border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] max-lg:fixed max-lg:inset-y-12 max-lg:right-0 max-lg:max-w-[430px] max-lg:border-l lg:w-[400px] lg:border-l lg:border-t-0"
    >
      <header className="flex items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2">
        <div className="flex items-center gap-2">
          <Bot className="h-4 w-4 text-[var(--accent-blue)]" />
          <span className="text-xs font-semibold">LoomAgent Copilot</span>
          <span className="rounded border border-[var(--border-subtle)] px-1.5 py-0.5 font-mono text-[9px] text-[var(--accent-emerald)]">
            PAPER-SAFE
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <select
            aria-label="LoomAgent provider"
            value={provider}
            onChange={(e) => setProvider(e.target.value as 'offline' | 'gemini' | 'ollama')}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-1.5 py-0.5 font-mono text-[10px]"
          >
            <option value="offline">$0 Local</option>
            <option value="gemini">Gemini BYOK</option>
            <option value="ollama">Ollama</option>
          </select>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close LoomAgent drawer"
            className="rounded p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)]"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </header>

      <div className="border-b border-[var(--border-subtle)] p-2.5">
        <p className="mb-1.5 font-mono text-[9px] uppercase tracking-wider text-[var(--text-muted)]">
          1-Click Quant Actions
        </p>
        <div className="grid grid-cols-2 gap-1.5 text-[11px]">
          <button
            type="button"
            disabled={busy}
            onClick={() => void invokeAgent('fix_traceback', 'Fix last traceback or context error')}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 font-medium hover:border-[var(--accent-blue)] disabled:opacity-50"
          >
            <Wrench className="h-3 w-3 text-[var(--accent-amber)]" />
            Fix Last Traceback
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void invokeAgent('optimize', 'Run parameter optimization')}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 font-medium hover:border-[var(--accent-blue)] disabled:opacity-50"
          >
            <Sparkles className="h-3 w-3 text-[var(--accent-blue)]" />
            Optimize Params
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              onOpen4Gate?.()
              void invokeAgent('run_backtest', 'Run 4-Gate validation backtest')
            }}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 font-medium hover:border-[var(--accent-emerald)] disabled:opacity-50"
          >
            <Play className="h-3 w-3 text-[var(--accent-emerald)]" />
            Run 4-Gate Check
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void invokeAgent('deploy_paper', 'Deploy validated strategy to PAPER')}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 font-medium hover:border-[var(--accent-cyan)] disabled:opacity-50"
          >
            <Rocket className="h-3 w-3 text-[var(--accent-cyan)]" />
            Deploy to Paper
          </button>
        </div>
      </div>

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3 text-xs">
        {error && (
          <div className="rounded border border-[var(--accent-crimson)] bg-[color-mix(in_srgb,var(--accent-crimson)_10%,transparent)] p-2.5 text-[var(--accent-crimson)]">
            {error}
          </div>
        )}

        {result?.live_blocked && (
          <div className="flex items-start gap-2 rounded border border-[var(--accent-amber)] bg-[color-mix(in_srgb,var(--accent-amber)_12%,transparent)] p-2.5 text-[11px] text-[var(--accent-amber)]">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              Auto-live execution refused. Human Step-Up Confirmation is strictly required for live capital.
            </span>
          </div>
        )}

        {result && (
          <>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 leading-relaxed">
              {result.reply}
            </div>

            {result.steps.length > 0 && (
              <div className="space-y-1.5">
                <p className="font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                  Tool Execution Timeline
                </p>
                {result.steps.map((st, idx) => (
                  <div
                    key={idx}
                    className="flex items-start gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono text-[11px]"
                  >
                    <CheckCircle2
                      className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${
                        st.status === 'BLOCKED_AUTO_LIVE' || st.status === 'FAILED'
                          ? 'text-[var(--accent-amber)]'
                          : 'text-[var(--accent-emerald)]'
                      }`}
                    />
                    <div>
                      <div className="font-semibold">
                        {st.tool} ({st.status})
                      </div>
                      <div className="text-[10px] text-[var(--text-muted)]">{st.detail}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {result.proposed_code && result.original_code && (
              <div className="overflow-hidden rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)]">
                <div className="flex items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-[11px]">
                  <span className="font-mono font-semibold">Proposed Monaco Diff</span>
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        if (result.proposed_code) onApplyCode(result.proposed_code)
                        setResult((prev) =>
                          prev ? { ...prev, proposed_code: null, proposed_diff: null } : prev,
                        )
                      }}
                      className="inline-flex items-center gap-1 rounded bg-[var(--accent-emerald)] px-2 py-0.5 text-[10px] font-semibold text-white"
                    >
                      <Check className="h-3 w-3" />
                      Accept Edit
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setResult((prev) =>
                          prev ? { ...prev, proposed_code: null, proposed_diff: null } : prev,
                        )
                      }
                      className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[10px]"
                    >
                      Reject
                    </button>
                  </div>
                </div>
                <DiffEditor
                  height={220}
                  language="python"
                  original={result.original_code}
                  modified={result.proposed_code}
                  theme={theme === 'dark' ? 'vs-dark' : 'vs'}
                  options={{
                    readOnly: true,
                    renderSideBySide: false,
                    minimap: { enabled: false },
                    fontSize: 11,
                  }}
                />
              </div>
            )}

            <div className="flex flex-wrap gap-2 text-[11px]">
              {result.optimization_job_id && projectId && (
                <Link
                  href={`/projects/${projectId}/optimize`}
                  className="text-[var(--accent-blue)] underline"
                >
                  Inspect Optimization Sweep →
                </Link>
              )}
              {result.paper_run_id && (
                <Link href={`/live/${result.paper_run_id}`} className="text-[var(--accent-emerald)] underline">
                  Monitor Paper Deployment →
                </Link>
              )}
            </div>
          </>
        )}
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault()
          void invokeAgent('chat', prompt)
        }}
        className="flex gap-2 border-t border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-2.5"
      >
        <input
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="Ask LoomAgent to refactor, debug, or optimize..."
          className="flex-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs focus:border-[var(--accent-blue)] focus:outline-none"
        />
        <button
          type="submit"
          disabled={busy}
          className="rounded bg-[var(--accent-blue)] px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
        >
          {busy ? '…' : 'Send'}
        </button>
      </form>
    </aside>
  )
}
