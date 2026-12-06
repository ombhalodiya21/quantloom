'use client'

import Link from 'next/link'
import { useEffect, useMemo, useState } from 'react'
import { ArrowLeft, ArrowRight, BookOpen, Check, Copy, Search } from 'lucide-react'
import type { DocPage } from '@/lib/docs'

function renderInlineText(text: string): React.ReactNode[] {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g)
  return parts.map((part, idx) => {
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={idx}
          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-1.5 py-0.5 font-mono text-[0.88em] text-[var(--accent-blue)]"
        >
          {part.slice(1, -1)}
        </code>
      )
    }
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-[var(--text-primary)]">
          {part.slice(2, -2)}
        </strong>
      )
    }
    return <span key={idx}>{part}</span>
  })
}

function CodeBlock({ code, lang }: { code: string; lang: string }) {
  const [copied, setCopied] = useState(false)

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // Clipboard blocked in non-HTTPS test context
    }
  }

  return (
    <div className="my-4 overflow-hidden rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
      <div className="flex items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 font-mono text-[11px] text-[var(--text-muted)]">
        <span>{lang || 'code'}</span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-0.5 text-[10px] text-[var(--text-primary)] hover:border-[var(--accent-blue)]"
        >
          {copied ? <Check className="h-3 w-3 text-[var(--accent-emerald)]" /> : <Copy className="h-3 w-3" />}
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="overflow-x-auto p-3.5 font-mono text-xs leading-relaxed text-[var(--text-primary)]">
        <code>{code}</code>
      </pre>
    </div>
  )
}

function MarkdownDocument({ body }: { body: string }) {
  const blocks: React.ReactNode[] = []
  const lines = body.split(/\r?\n/)
  let i = 0

  while (i < lines.length) {
    const line = lines[i]
    if (line.trim().startsWith('```')) {
      const lang = line.trim().slice(3).trim()
      const codeLines: string[] = []
      i += 1
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        codeLines.push(lines[i])
        i += 1
      }
      blocks.push(<CodeBlock key={`code-${i}`} code={codeLines.join('\n')} lang={lang} />)
      i += 1
      continue
    }

    if (line.startsWith('## ')) {
      const text = line.slice(3).trim()
      const id = text
        .toLowerCase()
        .replace(/[`*_~]/g, '')
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-+|-+$/g, '')
      blocks.push(
        <h2
          key={`h2-${i}`}
          id={id}
          className="mt-8 scroll-mt-24 border-b border-[var(--border-subtle)] pb-2 text-xl font-semibold text-[var(--text-primary)]"
        >
          {renderInlineText(text)}
        </h2>,
      )
      i += 1
      continue
    }

    if (line.startsWith('### ')) {
      const text = line.slice(4).trim()
      const id = text
        .toLowerCase()
        .replace(/[`*_~]/g, '')
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-+|-+$/g, '')
      blocks.push(
        <h3
          key={`h3-${i}`}
          id={id}
          className="mt-6 scroll-mt-24 text-base font-semibold text-[var(--text-primary)]"
        >
          {renderInlineText(text)}
        </h3>,
      )
      i += 1
      continue
    }

    if (line.startsWith('|')) {
      const tableLines: string[] = []
      while (i < lines.length && lines[i].startsWith('|')) {
        tableLines.push(lines[i])
        i += 1
      }
      const rows = tableLines
        .filter((l) => !/^\|[\s:|-]+\|$/.test(l.trim()))
        .map((l) =>
          l
            .split('|')
            .slice(1, -1)
            .map((cell) => cell.trim()),
        )
      if (rows.length > 0) {
        const [head, ...bodyRows] = rows
        blocks.push(
          <div
            key={`tbl-${i}`}
            className="my-4 overflow-x-auto rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]"
          >
            <table className="w-full border-collapse text-left text-xs">
              <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] font-mono text-[11px] text-[var(--text-muted)]">
                <tr>
                  {head.map((col, ci) => (
                    <th key={ci} className="px-3 py-2">
                      {renderInlineText(col)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {bodyRows.map((row, ri) => (
                  <tr key={ri}>
                    {row.map((cell, ci) => (
                      <td key={ci} className="px-3 py-2 text-[var(--text-primary)]">
                        {renderInlineText(cell)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>,
        )
      }
      continue
    }

    if (line.startsWith('- ') || /^\d+\.\s/.test(line)) {
      const listItems: string[] = []
      const ordered = /^\d+\.\s/.test(line)
      while (
        i < lines.length &&
        (lines[i].startsWith('- ') || /^\d+\.\s/.test(lines[i]))
      ) {
        listItems.push(lines[i].replace(/^(-\s|\d+\.\s)/, ''))
        i += 1
      }
      const Tag = ordered ? 'ol' : 'ul'
      blocks.push(
        <Tag
          key={`list-${i}`}
          className={`my-3 space-y-1.5 pl-5 text-sm leading-relaxed text-[var(--text-muted)] ${
            ordered ? 'list-decimal' : 'list-disc'
          }`}
        >
          {listItems.map((item, li) => (
            <li key={li}>{renderInlineText(item)}</li>
          ))}
        </Tag>,
      )
      continue
    }

    if (!line.trim()) {
      i += 1
      continue
    }

    blocks.push(
      <p key={`p-${i}`} className="my-3 text-sm leading-relaxed text-[var(--text-muted)]">
        {renderInlineText(line)}
      </p>,
    )
    i += 1
  }

  return <div>{blocks}</div>
}

export function DocsPortalShell({
  docs,
  activeDoc,
}: {
  docs: DocPage[]
  activeDoc: DocPage
}) {
  const [searchOpen, setSearchOpen] = useState(false)
  const [query, setQuery] = useState('')

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setSearchOpen((prev) => !prev)
      } else if (e.key === 'Escape') {
        setSearchOpen(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  const categories = useMemo(() => {
    const groups = new Map<string, DocPage[]>()
    for (const doc of docs) {
      const list = groups.get(doc.category) || []
      list.push(doc)
      groups.set(doc.category, list)
    }
    return Array.from(groups.entries())
  }, [docs])

  const searchResults = useMemo(() => {
    const needle = query.trim().toLowerCase()
    if (!needle) return docs
    return docs.filter(
      (d) =>
        d.title.toLowerCase().includes(needle) ||
        d.summary.toLowerCase().includes(needle) ||
        d.content.toLowerCase().includes(needle),
    )
  }, [docs, query])

  const activeIdx = docs.findIndex((d) => d.slug === activeDoc.slug)
  const prevDoc = activeIdx > 0 ? docs[activeIdx - 1] : null
  const nextDoc = activeIdx >= 0 && activeIdx < docs.length - 1 ? docs[activeIdx + 1] : null

  return (
    <div className="mx-auto max-w-[1440px] px-4 py-8 sm:px-8">
      <div className="grid gap-8 lg:grid-cols-12">
        <aside className="space-y-5 lg:col-span-3">
          <button
            type="button"
            onClick={() => setSearchOpen(true)}
            className="flex w-full items-center justify-between rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-xs text-[var(--text-muted)] hover:border-[var(--accent-blue)]"
          >
            <span className="inline-flex items-center gap-2">
              <Search className="h-3.5 w-3.5" />
              Search documentation…
            </span>
            <kbd className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-1.5 py-0.5 font-mono text-[10px]">
              Ctrl+K
            </kbd>
          </button>

          <nav aria-label="Documentation categories" className="space-y-5">
            {categories.map(([cat, items]) => (
              <div key={cat}>
                <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.2em] text-[var(--text-muted)]">
                  {cat}
                </p>
                <ul className="mt-2 space-y-1">
                  {items.map((doc) => {
                    const active = doc.slug === activeDoc.slug
                    return (
                      <li key={doc.slug}>
                        <Link
                          href={`/docs/${doc.slug}`}
                          className={`block rounded-md px-2.5 py-1.5 text-xs transition ${
                            active
                              ? 'bg-[color-mix(in_srgb,var(--accent-blue)_14%,transparent)] font-semibold text-[var(--accent-blue)]'
                              : 'text-[var(--text-muted)] hover:bg-[var(--bg-surface)] hover:text-[var(--text-primary)]'
                          }`}
                        >
                          {doc.title}
                        </Link>
                      </li>
                    )
                  })}
                </ul>
              </div>
            ))}
          </nav>

          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 text-xs">
            <p className="font-semibold text-[var(--text-primary)]">Explore Hands-On</p>
            <div className="mt-2 flex flex-col gap-1.5">
              <Link href="/samples" className="text-[var(--accent-blue)] hover:underline">
                20+ Verified Strategy Samples →
              </Link>
              <Link href="/learn" className="text-[var(--accent-emerald)] hover:underline">
                Structured Quant Courses →
              </Link>
            </div>
          </div>
        </aside>

        <article className="min-w-0 lg:col-span-7">
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 sm:p-8">
            <div className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-wider text-[var(--accent-emerald)]">
              <BookOpen className="h-3.5 w-3.5" />
              <span>{activeDoc.category}</span>
            </div>
            <h1 className="mt-2 text-3xl font-bold tracking-tight text-[var(--text-primary)]">
              {activeDoc.title}
            </h1>
            {activeDoc.summary && (
              <p className="mt-2 text-sm text-[var(--text-muted)]">{activeDoc.summary}</p>
            )}

            <div className="mt-6 border-t border-[var(--border-subtle)] pt-4">
              <MarkdownDocument body={activeDoc.content} />
            </div>

            <div className="mt-10 grid gap-3 border-t border-[var(--border-subtle)] pt-6 sm:grid-cols-2">
              {prevDoc ? (
                <Link
                  href={`/docs/${prevDoc.slug.split('/').map((s) => encodeURIComponent(s.replace(/[^a-zA-Z0-9_-]/g, ''))).join('/')}`}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 hover:border-[var(--accent-blue)]"
                >
                  <span className="inline-flex items-center gap-1 font-mono text-[10px] uppercase text-[var(--text-muted)]">
                    <ArrowLeft className="h-3 w-3" />
                    Previous
                  </span>
                  <div className="mt-1 text-xs font-semibold text-[var(--text-primary)]">
                    {prevDoc.title}
                  </div>
                </Link>
              ) : (
                <div />
              )}
              {nextDoc && (
                <Link
                  href={`/docs/${nextDoc.slug.split('/').map((s) => encodeURIComponent(s.replace(/[^a-zA-Z0-9_-]/g, ''))).join('/')}`}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 text-right hover:border-[var(--accent-blue)]"
                >
                  <span className="inline-flex items-center justify-end gap-1 font-mono text-[10px] uppercase text-[var(--text-muted)]">
                    Next
                    <ArrowRight className="h-3 w-3" />
                  </span>
                  <div className="mt-1 text-xs font-semibold text-[var(--text-primary)]">
                    {nextDoc.title}
                  </div>
                </Link>
              )}
            </div>
          </div>
        </article>

        <aside className="hidden lg:col-span-2 lg:block">
          <div className="sticky top-24 space-y-2 border-l border-[var(--border-subtle)] pl-4">
            <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.2em] text-[var(--text-muted)]">
              On This Page
            </p>
            <ul className="space-y-1.5 text-xs">
              {activeDoc.headings.map((h) => (
                <li key={h.id} className={h.level === 3 ? 'pl-2.5' : ''}>
                  <a
                    href={`#${h.id}`}
                    className="block text-[var(--text-muted)] transition hover:text-[var(--accent-blue)]"
                  >
                    {h.text}
                  </a>
                </li>
              ))}
            </ul>
          </div>
        </aside>
      </div>

      {searchOpen && (
        <div
          role="presentation"
          onClick={() => setSearchOpen(false)}
          className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 p-4 pt-20"
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Search QuantLoom documentation"
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-xl overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-2xl"
          >
            <div className="flex items-center gap-2 border-b border-[var(--border-subtle)] px-4 py-3">
              <Search className="h-4 w-4 text-[var(--text-muted)]" />
              <input
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search QuantLoom docs (Strategy API, SEBI 2026, Binance WS API)..."
                className="w-full bg-transparent text-sm text-[var(--text-primary)] focus:outline-none"
              />
            </div>
            <div className="max-h-80 divide-y divide-[var(--border-subtle)] overflow-y-auto">
              {searchResults.length === 0 ? (
                <p className="p-6 text-center text-xs text-[var(--text-muted)]">
                  No matching documentation pages found.
                </p>
              ) : (
                searchResults.map((doc) => (
                  <Link
                    key={doc.slug}
                    href={`/docs/${doc.slug}`}
                    onClick={() => setSearchOpen(false)}
                    className="block px-4 py-3 hover:bg-[var(--bg-elevated)]"
                  >
                    <div className="font-mono text-[10px] uppercase text-[var(--accent-blue)]">
                      {doc.category}
                    </div>
                    <div className="text-sm font-semibold text-[var(--text-primary)]">
                      {doc.title}
                    </div>
                    <div className="mt-0.5 line-clamp-1 text-xs text-[var(--text-muted)]">
                      {doc.summary}
                    </div>
                  </Link>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
