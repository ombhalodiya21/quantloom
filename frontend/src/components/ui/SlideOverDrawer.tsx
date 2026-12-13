'use client'

import { useEffect, type ReactNode } from 'react'
import { X } from 'lucide-react'

interface SlideOverDrawerProps {
  open: boolean
  title: string
  subtitle?: string
  onClose: () => void
  width?: 'md' | 'lg' | 'xl'
  headerExtra?: ReactNode
  children: ReactNode
}

const WIDTH_CLASS: Record<NonNullable<SlideOverDrawerProps['width']>, string> = {
  md: 'max-w-md',
  lg: 'max-w-2xl',
  xl: 'max-w-5xl',
}

export function SlideOverDrawer({
  open,
  title,
  subtitle,
  onClose,
  width = 'lg',
  headerExtra,
  children,
}: SlideOverDrawerProps) {
  useEffect(() => {
    if (!open) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-40 flex justify-end bg-[var(--bg-overlay)] backdrop-blur-[2px]"
      onMouseDown={onClose}
    >
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onMouseDown={(event) => event.stopPropagation()}
        className={`flex h-full w-full ${WIDTH_CLASS[width]} flex-col border-l border-[var(--border-subtle)] bg-[var(--bg-surface)]`}
      >
        <header className="flex items-center justify-between gap-4 border-b border-[var(--border-subtle)] px-6 py-4">
          <div className="min-w-0">
            <h2 className="truncate font-display text-sm font-semibold text-[var(--text-primary)]">
              {title}
            </h2>
            {subtitle && (
              <p className="mt-0.5 truncate font-mono text-[11px] text-[var(--text-muted)]">
                {subtitle}
              </p>
            )}
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {headerExtra}
            <button
              type="button"
              onClick={onClose}
              aria-label="Close drawer"
              className="rounded border border-[var(--border-subtle)] p-1.5 text-[var(--text-muted)] transition hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </header>
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto p-6">{children}</div>
      </aside>
    </div>
  )
}
