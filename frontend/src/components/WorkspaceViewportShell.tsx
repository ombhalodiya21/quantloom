'use client'

import { usePathname } from 'next/navigation'
import type { ReactNode } from 'react'
import { EmailVerificationBanner } from './auth/EmailVerificationBanner'

export function WorkspaceViewportShell({ children }: { children: ReactNode }) {
  const pathname = usePathname() || ''
  const isLockedWorkspace =
    pathname === '/lab' ||
    pathname.startsWith('/lab/') ||
    pathname === '/live' ||
    pathname.startsWith('/live/') ||
    pathname === '/research' ||
    pathname.startsWith('/research/')

  if (isLockedWorkspace) {
    return (
      <div
        data-workspace-shell
        className="flex h-[100dvh] w-full flex-col overflow-hidden bg-[var(--bg-canvas)] text-[var(--text-primary)]"
      >
        <EmailVerificationBanner />
        <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
          {children}
        </div>
      </div>
    )
  }

  return (
    <div
      data-workspace-shell
      className="min-h-screen w-full overflow-x-clip bg-[var(--bg-canvas)] text-[var(--text-primary)]"
    >
      <EmailVerificationBanner />
      {children}
    </div>
  )
}
