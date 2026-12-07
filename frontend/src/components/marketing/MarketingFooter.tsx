'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { QuantLoomMark } from '@/components/brand/QuantLoomMark'
import { resolveApiBaseUrl } from '@/lib/api'

export function MarketingFooter() {
  const [healthy, setHealthy] = useState<boolean | null>(null)
  useEffect(() => {
    let active = true
    const refresh = () =>
      fetch(`${resolveApiBaseUrl()}/api/public/status`, { cache: 'no-store' })
        .then((response) =>
          response.ok ? response.json() : Promise.reject(new Error('status unavailable')),
        )
        .then((body: { api?: { status?: string }; database?: { status?: string } }) => {
          if (active) {
            setHealthy(body.api?.status === 'operational' && body.database?.status === 'operational')
          }
        })
        .catch(() => {
          if (active) setHealthy(false)
        })
    void refresh()
    const interval = window.setInterval(() => void refresh(), 30_000)
    return () => {
      active = false
      window.clearInterval(interval)
    }
  }, [])

  const groups = [
    {
      title: 'Product',
      links: [
        ['Datasets', '/data'],
        ['Pricing', '/pricing'],
        ['Compare', '/compare'],
        ['System Status', '/status'],
      ],
    },
    {
      title: 'Research & Learn',
      links: [
        ['21 Sample Strategies', '/samples'],
        ['Quant Courses', '/learn'],
        ['Documentation', '/docs'],
        ['Changelog', '/changelog'],
      ],
    },
    {
      title: 'Community',
      links: [
        ['DSR Leaderboard', '/strategies'],
        ['Q&A Forum', '/community/forum'],
        ['Shared Research', '/community/research'],
        ['Blog & Contact', '/blog'],
      ],
    },
    {
      title: 'Legal & Compliance',
      links: [
        ['Terms of Service', '/legal/terms'],
        ['Privacy Policy', '/legal/privacy'],
        ['Risk Disclaimer', '/legal/disclaimer'],
        ['Contact Us', '/contact'],
      ],
    },
  ]

  return (
    <footer className="border-t border-[var(--border-subtle)] bg-[var(--bg-surface)]">
      <div className="mx-auto grid max-w-[1440px] gap-8 px-5 py-10 sm:px-8 md:grid-cols-[1.4fr_repeat(4,1fr)]">
        <div>
          <QuantLoomMark size={38} />
          <p className="mt-3 max-w-xs text-xs leading-5 text-[var(--text-muted)]">
            A self-hostable research and execution workspace. Trading involves risk; this software
            is not investment advice.
          </p>
          <Link
            href="/status"
            className="mt-4 inline-flex items-center gap-2 rounded-full border border-[var(--border-subtle)] px-2.5 py-1.5 font-mono text-[10px] text-[var(--text-muted)]"
          >
            <span
              className={`h-2 w-2 rounded-full ${
                healthy === null
                  ? 'bg-[var(--accent-amber)]'
                  : healthy
                    ? 'bg-[var(--accent-emerald)]'
                    : 'bg-[var(--accent-crimson)]'
              }`}
            />
            {healthy === null
              ? 'Checking system status'
              : healthy
                ? 'Systems operational'
                : 'Status unavailable'}
          </Link>
        </div>
        {groups.map((group) => (
          <div key={group.title}>
            <h2 className="mb-3 font-mono text-[10px] uppercase tracking-widest text-[var(--text-muted)]">
              {group.title}
            </h2>
            <ul className="space-y-2">
              {group.links.map(([label, href]) => (
                <li key={label}>
                  <Link
                    href={href}
                    className="text-xs text-[var(--text-primary)] hover:text-[var(--accent-blue)]"
                  >
                    {label}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="border-t border-[var(--border-subtle)] px-5 py-4 text-center font-mono text-[10px] text-[var(--text-muted)]">
        © {new Date().getFullYear()} Om Bhalodiya ·{' '}
        <a href="https://github.com/ombhalodiya21/quantloom" className="hover:underline">
          ombhalodiya21/quantloom
        </a>{' '}
        · MIT License
      </div>
    </footer>
  )
}
