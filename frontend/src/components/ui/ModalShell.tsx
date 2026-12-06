'use client'

import { X } from 'lucide-react'
import type { ReactNode } from 'react'

export function ModalShell({ open, title, onClose, children, footer }: {
  open: boolean
  title: string
  onClose: () => void
  children: ReactNode
  footer?: ReactNode
}) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-[color-mix(in_srgb,var(--bg-canvas)_72%,transparent)] p-4 backdrop-blur-sm" onMouseDown={onClose}>
      <section role="dialog" aria-modal="true" aria-label={title} className="ql-panel w-full max-w-xl shadow-2xl" onMouseDown={(event) => event.stopPropagation()}>
        <header className="flex items-center justify-between border-b border-[var(--border-subtle)] px-4 py-3"><h2 className="text-sm font-semibold">{title}</h2><button type="button" onClick={onClose} aria-label="Close dialog" className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg-elevated)]"><X className="h-4 w-4" /></button></header>
        <div className="p-4">{children}</div>
        {footer && <footer className="border-t border-[var(--border-subtle)] px-4 py-3">{footer}</footer>}
      </section>
    </div>
  )
}
