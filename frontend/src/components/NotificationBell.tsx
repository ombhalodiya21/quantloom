'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { Bell, CheckCheck, ExternalLink, Settings } from 'lucide-react'
import {
  fetchNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from '@/lib/api'
import type { NotificationItem } from '@/lib/types'

export function NotificationBell() {
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<NotificationItem[]>([])
  const [unreadCount, setUnreadCount] = useState(0)

  const refresh = useCallback(async () => {
    try {
      const data = await fetchNotifications()
      setItems(data.items)
      setUnreadCount(data.unread_count)
    } catch {
      // Ignore unauthenticated state silently
    }
  }, [])

  useEffect(() => {
    void refresh()
    const id = window.setInterval(() => {
      void refresh()
    }, 15000)
    return () => window.clearInterval(id)
  }, [refresh])

  async function handleReadAll() {
    try {
      await markAllNotificationsRead()
      setUnreadCount(0)
      const nowIso = new Date().toISOString()
      setItems((prev) => prev.map((it) => ({ ...it, read_at: it.read_at ?? nowIso })))
    } catch {
      // Ignore error
    }
  }

  async function handleItemClick(item: NotificationItem) {
    if (!item.read_at) {
      try {
        const res = await markNotificationRead(item.id)
        setItems((prev) =>
          prev.map((it) => (it.id === item.id ? { ...it, read_at: res.read_at } : it)),
        )
        setUnreadCount((c) => Math.max(0, c - 1))
      } catch {
        // Ignore error
      }
    }
    setOpen(false)
  }

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => {
          setOpen((v) => !v)
          if (!open) void refresh()
        }}
        aria-label="Notification Center"
        className="relative inline-flex items-center justify-center rounded-md border border-[var(--ql-border)] bg-[var(--ql-bg)] p-1.5 text-[var(--ql-muted)] transition hover:border-[var(--accent-cyan)] hover:text-[var(--ql-text)]"
      >
        <Bell className="h-4 w-4" />
        {unreadCount > 0 && (
          <span className="absolute -right-1 -top-1 inline-flex min-w-4 items-center justify-center rounded-full bg-[var(--accent-amber)] px-1 font-mono text-[9px] font-bold tabular-nums text-slate-950">
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 z-50 mt-2 w-80 overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-2xl sm:w-96">
          <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-3.5 py-2.5">
            <div className="flex items-center gap-2">
              <span className="font-heading text-xs font-semibold text-[var(--text-primary)]">
                Alerts &amp; Notifications
              </span>
              <span className="rounded bg-[var(--bg-elevated)] px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-[var(--accent-cyan)]">
                {unreadCount} unread
              </span>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => void handleReadAll()}
                title="Mark all read"
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[10px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
              >
                <CheckCheck className="h-3 w-3" /> Read all
              </button>
              <Link
                href="/settings/notifications"
                onClick={() => setOpen(false)}
                title="Alert Settings"
                className="rounded border border-[var(--border-subtle)] p-1 text-[var(--text-muted)] hover:text-[var(--accent-cyan)]"
              >
                <Settings className="h-3 w-3" />
              </Link>
            </div>
          </div>

          <div className="max-h-80 divide-y divide-[var(--border-subtle)] overflow-y-auto">
            {items.length === 0 ? (
              <div className="p-6 text-center text-xs text-[var(--text-muted)]">
                All clear. Order fills, crashes, reconciler alerts, and kill-switch events will appear here.
              </div>
            ) : (
              items.slice(0, 20).map((item) => {
                const unread = !item.read_at
                const sevClass =
                  item.severity === 'CRITICAL'
                    ? 'text-rose-400'
                    : item.severity === 'HIGH' || item.severity === 'WARN'
                      ? 'text-[var(--accent-amber)]'
                      : 'text-[var(--accent-cyan)]'
                return (
                  <div
                    key={item.id}
                    className={`px-3.5 py-2.5 text-xs transition hover:bg-[var(--bg-elevated)] ${
                      unread ? 'bg-[color-mix(in_srgb,var(--accent-blue)_7%,transparent)]' : ''
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 font-mono text-[10px]">
                      <span className={`font-semibold ${sevClass}`}>
                        {item.category} · {item.severity}
                      </span>
                      <span className="tabular-nums text-[var(--text-muted)]">
                        {item.created_at.slice(11, 19)} UTC
                      </span>
                    </div>
                    <p className="mt-1 font-medium text-[var(--text-primary)]">{item.title}</p>
                    <p className="mt-0.5 line-clamp-2 text-[11px] text-[var(--text-muted)]">
                      {item.body}
                    </p>
                    <div className="mt-1.5 flex items-center justify-between">
                      {item.action_url ? (
                        <Link
                          href={item.action_url}
                          onClick={() => void handleItemClick(item)}
                          className="inline-flex items-center gap-1 font-mono text-[10px] text-[var(--accent-blue)] hover:underline"
                        >
                          Inspect <ExternalLink className="h-2.5 w-2.5" />
                        </Link>
                      ) : (
                        <span />
                      )}
                      {unread && (
                        <button
                          type="button"
                          onClick={() => void handleItemClick(item)}
                          className="font-mono text-[10px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                        >
                          Mark read
                        </button>
                      )}
                    </div>
                  </div>
                )
              })
            )}
          </div>
        </div>
      )}
    </div>
  )
}
