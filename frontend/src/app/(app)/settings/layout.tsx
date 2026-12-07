import Link from 'next/link'
import type { ReactNode } from 'react'

const links = [['profile', 'Profile'], ['tokens', 'API tokens'], ['billing', 'Billing'], ['brokers', 'Brokers'], ['notifications', 'Notifications']]

export default function SettingsLayout({ children }: { children: ReactNode }) {
  return <main className="mx-auto grid max-w-7xl gap-6 px-4 py-8 text-[var(--text-primary)] md:grid-cols-[210px_1fr] md:px-8"><aside><p className="mb-4 font-mono text-xs uppercase tracking-widest text-[var(--text-muted)]">Settings</p><nav className="grid gap-1">{links.map(([path, label]) => <Link key={path} href={`/settings/${path}`} className="rounded-md border border-transparent px-3 py-2 text-sm hover:border-[var(--border-subtle)] hover:bg-[var(--bg-surface)]">{label}</Link>)}</nav></aside><section className="min-w-0">{children}</section></main>
}
