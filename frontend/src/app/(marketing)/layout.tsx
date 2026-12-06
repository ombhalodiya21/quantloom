import type { ReactNode } from 'react'
import { MarketingFooter } from '@/components/marketing/MarketingFooter'
import { MarketingNav } from '@/components/marketing/MarketingNav'

export default function MarketingLayout({ children }: { children: ReactNode }) {
  return <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]"><MarketingNav /><main className="min-h-[65vh]">{children}</main><MarketingFooter /></div>
}
