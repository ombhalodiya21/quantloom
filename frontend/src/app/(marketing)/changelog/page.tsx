'use client'

import { useEffect, useState } from 'react'
import { History } from 'lucide-react'
import { fetchPublicChangelog } from '@/lib/api'
import type { ChangelogRelease } from '@/lib/types'

const FILTERS = ['All', 'Features', 'Security', 'Brokers', 'UI/UX'] as const

export default function ChangelogPage() {
  const [releases, setReleases] = useState<ChangelogRelease[]>([])
  const [category, setCategory] = useState<(typeof FILTERS)[number]>('All')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    void fetchPublicChangelog(category)
      .then((res) => setReleases(res.releases))
      .catch(() => setReleases([]))
      .finally(() => setLoading(false))
  }, [category])

  return (
    <div className="mx-auto max-w-4xl space-y-6 px-5 py-14 sm:px-8">
      <header>
        <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
          Release History
        </p>
        <h1 className="mt-2 flex items-center gap-2 font-display text-4xl font-semibold">
          <History className="h-8 w-8 text-[var(--accent-blue)]" />
          QuantLoom Changelog
        </h1>
        <p className="mt-2 text-sm text-[var(--text-muted)]">
          Live release timeline parsed from repository CHANGELOG.md across features, security,
          broker integrations, and UX refinements.
        </p>
      </header>

      <div className="flex flex-wrap gap-2">
        {FILTERS.map((f) => (
          <button
            key={f}
            type="button"
            onClick={() => setCategory(f)}
            className={`rounded-md px-3 py-1.5 font-mono text-xs transition ${
              category === f
                ? 'bg-[var(--accent-blue)] text-white'
                : 'border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
            }`}
          >
            {f}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-8 text-center text-sm text-[var(--text-muted)]">
          Loading release history…
        </div>
      ) : releases.length === 0 ? (
        <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-8 text-center text-sm text-[var(--text-muted)]">
          No changelog entries matched this filter.
        </div>
      ) : (
        <div className="space-y-6">
          {releases.map((rel) => (
            <article
              key={`${rel.version}-${rel.date}`}
              className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] pb-3">
                <h2 className="font-mono text-lg font-bold text-[var(--accent-blue)]">
                  v{rel.version}
                </h2>
                <span className="font-mono text-xs text-[var(--text-muted)]">{rel.date}</span>
              </div>
              <ul className="mt-4 space-y-2.5 text-sm">
                {rel.entries.map((entry, idx) => (
                  <li key={`${entry.category}-${idx}`} className="flex items-start gap-2.5">
                    <span className="mt-0.5 shrink-0 rounded bg-[color-mix(in_srgb,var(--accent-blue)_14%,transparent)] px-2 py-0.5 font-mono text-[10px] font-semibold text-[var(--accent-blue)]">
                      {entry.category}
                    </span>
                    <span className="text-xs leading-relaxed text-[var(--text-primary)]">
                      {entry.text}
                    </span>
                  </li>
                ))}
              </ul>
            </article>
          ))}
        </div>
      )}
    </div>
  )
}
