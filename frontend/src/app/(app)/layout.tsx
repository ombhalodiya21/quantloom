import type { ReactNode } from 'react'

export default function WorkspaceRouteLayout({ children }: { children: ReactNode }) {
  return (
    <div data-workspace-shell className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      {children}
    </div>
  )
}
