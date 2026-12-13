'use client'

import Link from 'next/link'
import { useState } from 'react'
import { Menu, X } from 'lucide-react'
import { QuantLoomLockup } from '@/components/brand/QuantLoomLockup'
import { ThemeToggle } from '@/components/ui/ThemeToggle'

const LINKS: Array<{ label: string; href: string; external?: boolean }> = [
  { label: 'Datasets', href: '/data' },
  { label: 'Strategies', href: '/strategies' },
  { label: 'Samples', href: '/samples' },
  { label: 'Learn', href: '/learn' },
  { label: 'Docs', href: '/docs' },
  { label: 'Community', href: '/community/forum' },
  { label: 'Pricing', href: '/pricing' },
  { label: 'Lab', href: '/lab' },
]

export function MarketingNav() {
  const [open, setOpen] = useState(false)
  return (
    <header className="sticky top-0 z-40 border-b border-[var(--border-subtle)] bg-[color-mix(in_srgb,var(--bg-canvas)_88%,transparent)] backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-8">
        <Link href="/" aria-label="QuantLoom home"><QuantLoomLockup size={31} /></Link>
        <nav aria-label="Main navigation" className="hidden items-center gap-5 lg:flex">
          {LINKS.map((link) => <Link key={link.label} href={link.href} target={link.external ? '_blank' : undefined} rel={link.external ? 'noreferrer' : undefined} className="text-xs text-[var(--text-muted)] transition hover:text-[var(--text-primary)]">{link.label}</Link>)}
        </nav>
        <div className="hidden items-center gap-3 lg:flex"><ThemeToggle compact /><Link href="/login" className="text-xs text-[var(--text-muted)] hover:text-[var(--text-primary)]">Sign In</Link><Link href="/lab" className="rounded-md bg-[var(--accent-brand)] px-3 py-2 text-xs font-semibold text-[var(--text-on-brand)] transition hover:bg-[var(--accent-brand-hover)]">Launch Lab</Link></div>
        <button type="button" aria-label={open ? 'Close navigation' : 'Open navigation'} aria-expanded={open} onClick={() => setOpen((value) => !value)} className="rounded border border-[var(--border-subtle)] p-2 text-[var(--text-primary)] lg:hidden">{open ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}</button>
      </div>
      {open && <nav aria-label="Mobile navigation" className="grid gap-1 border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 lg:hidden">{LINKS.map((link) => <Link key={link.label} href={link.href} target={link.external ? '_blank' : undefined} rel={link.external ? 'noreferrer' : undefined} onClick={() => setOpen(false)} className="rounded px-3 py-2 text-sm text-[var(--text-primary)] hover:bg-[var(--bg-elevated)]">{link.label}</Link>)}<div className="flex items-center justify-between border-t border-[var(--border-subtle)] pt-3"><ThemeToggle compact /><Link href="/login" onClick={() => setOpen(false)} className="text-xs text-[var(--text-muted)]">Sign In</Link><Link href="/lab" onClick={() => setOpen(false)} className="rounded bg-[var(--accent-brand)] px-3 py-2 text-xs font-semibold text-[var(--text-on-brand)]">Launch Lab</Link></div></nav>}
    </header>
  )
}
