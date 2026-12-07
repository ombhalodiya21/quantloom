import type { ReactNode } from 'react'
import { EmailVerificationBanner } from '@/components/auth/EmailVerificationBanner'

export default function WorkspaceRouteLayout({ children }: { children: ReactNode }) {
  return (
    <div data-workspace-shell className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <EmailVerificationBanner />
      {children}
    </div>
  )
}
