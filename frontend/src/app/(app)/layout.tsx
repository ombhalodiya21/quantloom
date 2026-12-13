import type { ReactNode } from 'react'
import { CommandPaletteProvider } from '@/components/CommandPaletteContext'
import { WorkspaceViewportShell } from '@/components/WorkspaceViewportShell'

export default function WorkspaceRouteLayout({ children }: { children: ReactNode }) {
  return (
    <CommandPaletteProvider>
      <WorkspaceViewportShell>{children}</WorkspaceViewportShell>
    </CommandPaletteProvider>
  )
}
