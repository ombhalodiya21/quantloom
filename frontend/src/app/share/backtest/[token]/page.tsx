'use client'

import { use, useEffect, useState } from 'react'
import Link from 'next/link'
import { Globe, ArrowLeft } from 'lucide-react'
import { TearSheetView, detailToRunResponse } from '@/components/ide/TearSheetView'
import { fetchSharedBacktest } from '@/lib/api'
import type { BacktestRunDetail } from '@/lib/types'

export default function SharedBacktestViewerPage({
  params,
}: {
  params: Promise<{ token: string }>
}) {
  const { token } = use(params)
  const [detail, setDetail] = useState<BacktestRunDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let mounted = true
    setLoading(true)
    fetchSharedBacktest(token)
      .then((res) => {
        if (mounted) setDetail(res)
      })
      .catch((err: unknown) => {
        if (mounted) {
          setError(err instanceof Error ? err.message : 'Shared backtest not found or link revoked.')
        }
      })
      .finally(() => {
        if (mounted) setLoading(false)
      })
    return () => {
      mounted = false
    }
  }, [token])

  return (
    <main className="min-h-screen bg-[var(--bg-canvas)] px-6 py-8 text-[var(--text-primary)]">
      <div className="mx-auto max-w-6xl space-y-5">
        <header className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2 font-mono text-xs text-[var(--accent-cyan)]">
              <Link href="/backtests" className="inline-flex items-center gap-1 hover:underline">
                <ArrowLeft className="h-3.5 w-3.5" /> Backtests
              </Link>
              <span>•</span>
              <span className="inline-flex items-center gap-1 uppercase">
                <Globe className="h-3.5 w-3.5" /> Public Read-Only Tear Sheet
              </span>
            </div>
            <h1 className="font-heading text-2xl font-bold">
              {detail?.name || 'QuantLoom Shared Backtest'}
            </h1>
          </div>
        </header>

        <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <TearSheetView
            result={detail ? detailToRunResponse(detail) : null}
            loading={loading}
            error={error}
            readOnly
            initialName={detail?.name || ''}
            initialNotes={detail?.notes || ''}
            initialShareToken={token}
          />
        </div>
      </div>
    </main>
  )
}
