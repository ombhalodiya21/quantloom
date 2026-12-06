import type { HTMLAttributes, ReactNode } from 'react'

export function PanelCard({
  title,
  eyebrow,
  action,
  children,
  className = '',
  ...props
}: HTMLAttributes<HTMLElement> & {
  title?: ReactNode
  eyebrow?: ReactNode
  action?: ReactNode
  children: ReactNode
}) {
  return (
    <section className={`ql-panel min-w-0 overflow-hidden ${className}`} {...props}>
      {(title || eyebrow || action) && (
        <header className="flex min-h-10 items-center justify-between gap-3 border-b border-[var(--border-subtle)] px-3 py-2">
          <div className="min-w-0">
            {eyebrow && <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-[var(--text-muted)]">{eyebrow}</p>}
            {title && <h2 className="truncate text-xs font-semibold text-[var(--text-primary)]">{title}</h2>}
          </div>
          {action}
        </header>
      )}
      {children}
    </section>
  )
}
